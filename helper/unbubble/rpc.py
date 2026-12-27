"""The command set the website can call, independent of how the bytes travel.

Messages are JSON: requests `{"id", "method", "params"}`, replies `{"id", "result"}` or
`{"id", "error": {"code", "message", ...}}`, and push events `{"event", "data"}`. The same `Rpc`
object is driven by the direct localhost WebSocket and by the encrypted relay.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import os
import platform
import shutil
import sqlite3
import sys
import threading
import traceback
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, Awaitable, Callable, Coroutine, Iterator, Optional

from . import PROTOCOL_VERSION, __version__, device_store, search_index
from .archive import Archive, ArchiveTooNew, NotDeleted, is_damaged
from .capture import CaptureError, capture_device, list_devices
from .clock import Clock, computer_zone, zone_name
from .query import QueryError
from .recording import RecordingError
from . import mock
from . import windows_support as win
from .media import browser_image, guess_mime
from .selection import NothingSelected, Selection, SelectionError
from .settings import OptionsError
from .util import BadDestination, default_export_dir, prepare_folder

Send = Callable[[dict], Awaitable[None]]

_ABSENT: Any = object()  # a parameter that was not sent at all, as opposed to null

# About the phone's owner rather than the conversation, so it stays on this computer when a
# conversation is handed to the website for analysis.
_OWNER_FIELDS = ("account", "line", "chat_guids", "also_in_threads")


class Hub:
    """Process-wide state shared by every connected page: one capture or export at a time."""

    def __init__(self) -> None:
        self.sessions: set["Rpc"] = set()
        self.job: Optional[asyncio.Task] = None
        self.job_kind: Optional[str] = None
        self.last_job_event: Optional[dict] = None
        self.job_archive: Optional[str] = None  # the archive it reads from
        self.stopping = False  # it was asked to stop, and is still clearing up
        # How exports ended, oldest first, each until a page says that the person has seen it: they may
        # have closed the page, or the computer slept, while it ran. Another page can have started the next.
        self.ended_exports: list[dict] = []
        self.archives: dict[str, Archive] = {}
        self._opening = threading.Lock()
        self._closed: set[str] = set()  # archives being deleted
        self.exported: set[str] = set()
        self.indexing: set[asyncio.Task] = set()

    @property
    def running(self) -> bool:
        return self.job is not None and not self.job.done()

    def archive(self, archive_id: str) -> Archive:
        with self._opening:
            if archive_id in self._closed:
                raise RpcError("not_found", "These messages are being deleted")
            a = self.archives.get(archive_id)
            if a is None:
                a = Archive(archive_id)
                self.archives[archive_id] = a
            return a

    @contextlib.contextmanager
    def closed(self, archive_id: str) -> Iterator[None]:
        """Let nobody open an archive that is being deleted."""
        with self._opening:
            self._closed.add(archive_id)
        try:
            yield
        finally:
            with self._opening:
                self._closed.discard(archive_id)

    def forget(self, archive_id: str) -> None:
        """Close an archive that is being rewritten. Whoever asks for it next opens it again."""
        with self._opening:
            a = self.archives.pop(archive_id, None)
        if a is not None:
            a.close()

    def prepare_search(self, archive_id: str) -> None:
        """Make the search index of an archive that has just been opened, if it has none yet, so that
        the first search doesn't have to wait for it."""
        async def run() -> None:
            try:
                await asyncio.to_thread(self.archive(archive_id).open_index)
            except Exception:
                traceback.print_exc()  # a search will try again, and report it

        task = asyncio.get_running_loop().create_task(run())
        self.indexing.add(task)
        task.add_done_callback(self.indexing.discard)

    def broadcast(self, event: str, data: dict) -> None:
        msg = {"event": event, "data": data}
        if event.startswith(("capture.", "export.", "recording.")):
            self.last_job_event = msg
        if event in ("export.saved", "export.failed", "export.cancelled"):
            self.ended_exports = [*self.ended_exports[-49:], {"id": uuid.uuid4().hex, **msg}]  # a page that never says so mustn't fill the memory
            msg = {**msg, "data": {**data, "export_id": self.ended_exports[-1]["id"]}}
        for s in list(self.sessions):
            s.push(msg)


HUB = Hub()


class RpcError(Exception):
    def __init__(self, code: str, message: str, **data: Any) -> None:
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


class Rpc:
    def __init__(self, send: Send, transport: str) -> None:
        self._send = send
        self.transport = transport
        self._queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=2000)
        self._pump = asyncio.create_task(self._drain())
        self.verify_stop = threading.Event()
        HUB.sessions.add(self)

    def close(self) -> None:
        HUB.sessions.discard(self)
        self.verify_stop.set()
        self._pump.cancel()

    def push(self, msg: dict) -> None:
        try:
            self._queue.put_nowait(msg)
        except asyncio.QueueFull:
            pass  # a stalled page should not stall the capture

    async def _drain(self) -> None:
        while True:
            msg = await self._queue.get()
            try:
                await self._send(msg)
            except Exception:
                return

    async def handle(self, msg: dict) -> None:
        mid = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params") or {}
        handler = getattr(self, "m_" + method.replace(".", "_"), None)
        try:
            if handler is None:
                raise RpcError("unknown_method", f"Unknown method {method}")
            result = await handler(**params)
            self.push({"id": mid, "result": result})
        except RpcError as e:
            self.push({"id": mid, "error": {"code": e.code, "message": e.message, **e.data}})
        except CaptureError as e:
            self.push({"id": mid, "error": {"code": e.code, "message": str(e), **e.data}})
        except ArchiveTooNew as e:
            self.push({"id": mid, "error": {"code": "archive_too_new", "message": str(e)}})
        except OptionsError as e:
            code = ("bad_query" if isinstance(e, QueryError) else "nothing_selected" if isinstance(e, NothingSelected)
                    else "bad_selection" if isinstance(e, SelectionError) else "bad_options")
            self.push({"id": mid, "error": {"code": code, "message": e.message, "where": e.where}})
        except TypeError as e:
            self.push({"id": mid, "error": {"code": "bad_params", "message": str(e)}})
        except sqlite3.DatabaseError as e:
            traceback.print_exc()
            if is_damaged(e):
                self.push({"id": mid, "error": {"code": "archive_damaged", "message": f"The copy of these messages on this computer is damaged ({e})"}})
            else:
                self.push({"id": mid, "error": {"code": "internal", "message": str(e)}})
        except FileNotFoundError as e:
            self.push({"id": mid, "error": {"code": "not_found", "message": str(e)}})
        except Exception as e:  # never crash the helper on one bad call
            traceback.print_exc()
            self.push({"id": mid, "error": {"code": "internal", "message": str(e)}})

    # ---- handshake ------------------------------------------------------------------------

    async def m_hello(self, client: str = "web", **_: Any) -> dict:
        return {
            "app": "Unbubble",
            "version": __version__,
            "protocol": PROTOCOL_VERSION,
            # What a page can count on beyond the protocol's first version, so that it never has to guess from `version`.
            "features": ["export-options", "last-export", "ended-exports", "verify-cancel"],
            "platform": mock.platform_override() or {"darwin": "mac", "win32": "windows"}.get(sys.platform, "linux"),
            "os_version": platform.release(),
            "transport": self.transport,
            "drivers": mock.driver_status() if mock.enabled() else await asyncio.to_thread(win.driver_status),
            "export_dir": str(default_export_dir()),
            "job": {"kind": HUB.job_kind, "last": HUB.last_job_event, "stopping": HUB.stopping} if HUB.running else None,
            "last_export": HUB.ended_exports[-1] if HUB.ended_exports else None,  # for pages that know of one only
            "ended_exports": HUB.ended_exports,
        }

    # ---- devices --------------------------------------------------------------------------

    async def m_devices_list(self) -> list[dict]:
        devices = mock.devices() if mock.enabled() else await list_devices()
        known = {d["udid"]: d for d in device_store.list_devices()}
        for d in devices:
            k = known.get(d["udid"], {})
            d["synced"] = bool(k.get("synced"))
            d["last_sync"] = k.get("last_sync")
        return devices

    async def m_devices_known(self) -> list[dict]:
        return device_store.list_devices()

    async def m_devices_forget(self, udid: str) -> dict:
        if HUB.running:
            raise RpcError("busy", "Wait for the current export to finish")
        await asyncio.to_thread(device_store.forget_device, udid)
        return {"forgotten": True}

    # ---- capture --------------------------------------------------------------------------

    def _start_job(self, kind: str, coro: Coroutine[Any, Any, str], archive_id: Optional[str] = None) -> None:
        if HUB.running:
            coro.close()
            raise RpcError("busy", f"A {HUB.job_kind} is already running")

        async def runner() -> None:
            try:
                archive_id = await coro
                HUB.broadcast(f"{kind}.done", {"archive_id": archive_id, "summary": HUB.archive(archive_id).summary()})
            except asyncio.CancelledError:
                HUB.broadcast(f"{kind}.cancelled", {})
                raise
            except CaptureError as e:
                HUB.broadcast(f"{kind}.failed", {"code": e.code, "message": str(e), **e.data})
            except RecordingError as e:
                HUB.broadcast(f"{kind}.failed", {"code": "recording", "message": str(e)})
            except Exception as e:
                traceback.print_exc()
                HUB.broadcast(f"{kind}.failed", {"code": "internal", "message": str(e)})

        HUB.job_kind, HUB.job_archive, HUB.stopping, HUB.last_job_event = kind, archive_id, False, None
        HUB.job = asyncio.create_task(runner())

    async def m_capture_start(self, udid: str, password: str = "") -> dict:
        if mock.enabled() and udid == mock.MOCK_UDID:
            self._start_job("capture", mock.capture(HUB.broadcast))
            return {"started": True}
        self._start_job("capture", capture_device(udid, password, HUB.broadcast))
        return {"started": True}

    async def m_job_cancel(self) -> dict:
        if HUB.running:
            # Once: a job that is clearing up must be left to it. Asking again would break off the
            # clearing up, and announce that it stopped while it still writes.
            if not HUB.stopping:
                HUB.stopping = True
                HUB.job.cancel()
            return {"cancelled": True}
        return {"cancelled": False}

    # ---- screen recordings ------------------------------------------------------------------
    # Someone records their Messages thread on the iPhone while scrolling; the app reads the video
    # on this PC (nothing leaves it) and saves the conversation like any other export.

    async def m_recording_upload_ticket(self, name: str, bytes: int) -> dict:
        """A one-time address to stream a dropped video to (direct connections only: the relay
        carries messages, not gigabytes)."""
        from . import server, uploads

        if self.transport != "direct" or not server.BOUND_PORT:
            raise RpcError("upload_unavailable", "Choose the video with the button instead")
        try:
            up = uploads.new_ticket(name, int(bytes))
        except ValueError as e:
            raise RpcError("recording", str(e)) from e
        return {"upload_id": up.token, "url": f"http://127.0.0.1:{server.BOUND_PORT}/recording/upload?t={up.token}"}

    async def m_recording_choose(self) -> dict:
        chosen = await asyncio.to_thread(win.choose_video, win.videos_dir())
        if not chosen:
            return {"path": None}
        p = Path(chosen)
        return {"path": str(p), "name": p.name, "bytes": p.stat().st_size if p.exists() else 0}

    async def m_recording_device_videos(self, udid: str) -> list[dict]:
        from .recording import list_device_videos

        if mock.enabled() and udid == mock.MOCK_UDID:
            return mock.device_videos()
        try:
            return await list_device_videos(udid)
        except RecordingError:
            raise
        except Exception as e:
            raise RpcError("device", "Couldn't read the iPhone's videos. Unlock it and make sure it trusts this PC.",
                           detail=type(e).__name__) from e

    async def m_recording_start(
        self, path: Optional[str] = None, udid: Optional[str] = None, device_path: Optional[str] = None,
        recorded_at: Optional[str] = None, upload_id: Optional[str] = None,
    ) -> dict:
        from datetime import datetime

        from .recording import pull_device_video, read_recording, recording_created_at, write_archive
        from .util import data_dir

        from . import uploads

        dropped = None
        if upload_id:
            dropped = uploads.finished(upload_id)
            if dropped is None:
                raise RpcError("recording", "That upload didn't finish. Drop the video again.")
            path = str(dropped)
        if not path and not (udid and device_path):
            raise RpcError("bad_request", "Choose a screen recording first")
        loop = asyncio.get_running_loop()
        stop = threading.Event()

        def progress(fraction: float, message: str) -> None:
            loop.call_soon_threadsafe(HUB.broadcast, "recording.progress",
                                      {"fraction": round(fraction, 4), "message": message})

        def on_event(event: dict) -> None:           # messages as they're found, time left
            loop.call_soon_threadsafe(HUB.broadcast, "recording.event", event)

        async def job() -> str:
            temp: Optional[Path] = None
            try:
                if path:
                    video = Path(path)
                    if not video.is_file():
                        raise RecordingError("That video is no longer there.")
                elif mock.enabled() and udid == mock.MOCK_UDID:
                    video = mock.device_video_path(device_path)
                else:
                    name = Path(device_path).name
                    temp = data_dir() / "tmp" / f"rec-{os.getpid()}-{name}"
                    await pull_device_video(udid, device_path, temp,
                                            lambda f, m: progress(f * 0.15, m))
                    video = temp
                when = datetime.fromisoformat(recorded_at) if recorded_at else None
                if when is None and temp is not None:
                    when = recording_created_at(temp)

                def scaled(f: float, m: str) -> None:
                    progress((0.15 + 0.85 * f) if temp else f, m)

                result = await asyncio.to_thread(read_recording, video, progress=scaled, cancel=stop,
                                                 recorded_at=when, on_event=on_event)
                name = dropped_name or Path(device_path or path).name
                return await asyncio.to_thread(write_archive, result, name, video)
            except asyncio.CancelledError:
                stop.set()
                raise
            finally:
                if temp is not None:
                    temp.unlink(missing_ok=True)
                if upload_id:
                    uploads.forget(upload_id)

        dropped_name = None
        if upload_id:
            up = uploads._UPLOADS.get(upload_id)
            dropped_name = up.name if up else None
        self._start_job("recording", job())
        return {"started": True}

    async def m_recording_info(self, archive_id: str) -> dict:
        """What the confirm screen shows: the people found, the recording date, anything unsure."""
        import json

        a = HUB.archive(archive_id)
        side = a.dir / "recording.json"
        if not side.exists():
            raise RpcError("not_found", "This conversation wasn't made from a screen recording")
        data = json.loads(side.read_text(encoding="utf-8"))
        senders: dict[str, int] = {}
        for m in data["messages"]:
            if not m["from_me"]:
                key = data["title"] if not data["is_group"] else m["sender"]
                senders[key] = senders.get(key, 0) + 1
        unsure = sum(1 for m in data["messages"] if m.get("review"))
        return {
            "title": data.get("title_override") or data["title"], "is_group": data["is_group"],
            "recorded_at": data["recorded_at"], "video": data["video"], "names": data.get("names", {}),
            "people": [{"name": k, "messages": v} for k, v in sorted(senders.items(), key=lambda kv: -kv[1])],
            "messages": len(data["messages"]), "unsure": unsure,
            "preview": [{"text": m["text"], "from_me": m["from_me"]} for m in data["messages"][-6:]],
            "warnings": a.manifest.get("warnings", []),
        }

    async def m_recording_review(self, archive_id: str) -> list[dict]:
        """Messages worth a glance (emoji, unreadable, low confidence), each with how it looked."""
        import json

        a = HUB.archive(archive_id)
        side = a.dir / "recording.json"
        if not side.exists():
            raise RpcError("not_found", "This conversation wasn't made from a screen recording")
        data = json.loads(side.read_text(encoding="utf-8"))
        out = []
        for i, m in enumerate(data["messages"]):
            if not m.get("review"):
                continue
            img = a.dir / "review" / f"{m.get('crop_id', i)}.jpg"
            out.append({
                "index": i, "text": m["text"], "from_me": m["from_me"], "sender": m["sender"],
                "image": base64.b64encode(img.read_bytes()).decode("ascii") if img.exists() else None,
                "before": data["messages"][i - 1]["text"] if i > 0 else None,
                "after": data["messages"][i + 1]["text"] if i + 1 < len(data["messages"]) else None,
            })
        return out

    async def m_recording_update(
        self, archive_id: str, recorded_at: Optional[str] = None, names: Optional[dict] = None,
        title: Optional[str] = None, edits: Optional[dict] = None,
    ) -> dict:
        from .recording import update_archive

        if HUB.running:
            raise RpcError("busy", f"Wait for the current {HUB.job_kind} to finish")
        directory = Archive(archive_id).dir

        def correct() -> None:
            # An index being made keeps the archive open, and Windows doesn't replace a file that is.
            with search_index.lock(directory):
                HUB.forget(archive_id)
                try:
                    update_archive(directory, recorded_at=recorded_at, names=names, title=title, edits=edits)
                finally:
                    HUB.forget(archive_id)  # the page may have opened it meanwhile, and that one still has the old messages

        try:
            await asyncio.to_thread(correct)
        except RecordingError as e:
            raise RpcError("recording", str(e)) from e
        return {"summary": HUB.archive(archive_id).summary()}

    # ---- Windows: Apple's iPhone driver --------------------------------------------------------

    async def m_drivers_status(self) -> dict:
        if mock.enabled():
            return mock.driver_status()
        return await asyncio.to_thread(win.driver_status)

    async def m_drivers_install(self) -> dict:
        if HUB.running:
            raise RpcError("busy", "Wait for the current export to finish")
        installer = mock.install_driver if mock.enabled() else win.install_driver
        return await installer(lambda phase, msg: HUB.broadcast("drivers.progress", {"phase": phase, "message": msg}))

    # ---- archives -------------------------------------------------------------------------

    async def m_archives_list(self) -> list[dict]:
        return Archive.list_all()

    async def m_archive_summary(self, archive_id: str) -> dict:
        summary = await asyncio.to_thread(lambda: HUB.archive(archive_id).summary())
        HUB.prepare_search(archive_id)
        return summary

    async def m_archive_threads(
        self, archive_id: str, query: str = "", sort: str = "recent", kind: Optional[str] = None,
        service: Optional[str] = None, person: Optional[int] = None, with_attachments: bool = False,
    ) -> list[dict]:
        return await asyncio.to_thread(lambda: HUB.archive(archive_id).threads(
            query, sort=sort, kind=kind, service=service, person=person, with_attachments=with_attachments))

    async def m_archive_counts(self, archive_id: str, thread_id: Optional[int] = None) -> dict:
        """Messages per person and in total, in one conversation or in all."""
        return await asyncio.to_thread(lambda: HUB.archive(archive_id).counts(thread_id))

    async def m_archive_numbers(self, archive_id: str) -> list[dict]:
        """Every phone number and address with messages."""
        return await asyncio.to_thread(lambda: HUB.archive(archive_id).numbers())

    async def m_archive_facets(self, archive_id: str) -> dict:
        """What there is to filter by: services, your own numbers and types of attachments."""
        return await asyncio.to_thread(lambda: HUB.archive(archive_id).facets())

    async def m_archive_messages(self, archive_id: str, thread_id: int, before: Optional[list] = None, limit: int = 200) -> dict:
        cursor = (int(before[0]), int(before[1])) if before else None
        return await asyncio.to_thread(lambda: HUB.archive(archive_id).messages(int(thread_id), cursor, limit))

    async def m_archive_locate(self, archive_id: str, thread_id: int, message_id: int) -> dict:
        return await asyncio.to_thread(lambda: HUB.archive(archive_id).locate(int(thread_id), int(message_id)))

    async def m_archive_search(self, archive_id: str, query: str, thread_id: Optional[int] = None) -> list[dict]:
        return await asyncio.to_thread(lambda: HUB.archive(archive_id).search(query, thread_id))

    async def m_archive_find(
        self, archive_id: str, selection: Optional[dict] = None, time_zone: Optional[str] = None,
        sort: str = "newest", limit: int = 100, after: Optional[list] = None, typing: bool = False,
    ) -> dict:
        """The full search (see query.py and selection.py). Pass the reply's `selection` and
        `time_zone` to `export.start` to save exactly these results. With `typing`, the last word of
        the search may be unfinished; the returned selection then has it as the beginning of a word."""
        from . import query

        wanted = dict(selection or {})
        if typing and isinstance(wanted.get("search"), str):
            wanted["search"] = str(query.parse(wanted["search"], typing=True))
        chosen = Selection.from_dict(wanted)
        clock = Clock(zone_name(time_zone) if time_zone else computer_zone())
        cursor = (int(after[0]), int(after[1])) if after else None
        page = await asyncio.to_thread(lambda: HUB.archive(archive_id).find(chosen, clock, sort=sort, limit=limit, after=cursor))
        return {**page, "selection": {k: v for k, v in chosen.to_dict().items() if v is not None}, "time_zone": clock.zone_name}

    async def m_archive_delete(self, archive_id: str) -> dict:
        if HUB.running and HUB.job_archive == archive_id:
            raise RpcError("archive_in_use", "An export is reading these messages. Wait for it to finish, or stop it, and then delete them")
        a = Archive(archive_id)

        def delete() -> None:
            # The page's own copy is closed once no index is being made, and none is opened until the files are gone.
            with HUB.closed(archive_id):
                a.delete(once_locked=lambda: HUB.forget(archive_id))

        try:
            await asyncio.to_thread(delete)
        except NotDeleted as e:
            raise RpcError("not_deleted", str(e)) from e
        return {"deleted": True}

    async def m_archive_thread_dump(self, archive_id: str, thread_id: int) -> dict:
        """The whole conversation as JSON — what thegreymirror.com analyses when the user chooses to."""
        a = HUB.archive(archive_id)
        thread = next((t for t in await asyncio.to_thread(a.threads) if t["id"] == int(thread_id)), None)
        if thread is None:
            raise RpcError("not_found", "No such conversation")
        messages = await asyncio.to_thread(lambda: list(a.iter_thread(int(thread_id))))
        return {"thread": thread,
                "messages": [{k: v for k, v in m.items() if k not in _OWNER_FIELDS} for m in messages]}

    async def m_attachment_get(self, archive_id: str, attachment_id: int, size: str = "preview") -> dict:
        """Return an attachment as base64. Images are converted to JPEG (HEIC included) and capped
        at 1600px for `preview` or 480px for `thumb`, so they render in every browser."""
        a = HUB.archive(archive_id)
        found = await asyncio.to_thread(a.attachment_path, int(attachment_id))
        if not found:
            raise RpcError("not_found", "Attachment isn't stored on this device")
        path, mime, name = found
        edge = 480 if size == "thumb" else 1600
        try:
            img = await asyncio.to_thread(browser_image, path, mime, a.dir / "cache" / "web", edge)
        except OSError:  # a full disk has no room for a smaller copy, but the file itself can be shown
            img = None
        if img:
            data, out_mime = img[0].read_bytes(), img[1]
        else:
            if path.stat().st_size > 25 * 1024 * 1024:
                raise RpcError("too_large", "Too large to preview here; it's included in exports", bytes=path.stat().st_size)
            data, out_mime = path.read_bytes(), guess_mime(path, mime)
        return {"mime": out_mime, "name": name, "data": base64.b64encode(data).decode("ascii")}

    # ---- export ---------------------------------------------------------------------------

    async def m_export_formats(self) -> dict:
        """The formats and everything that can be chosen, with defaults and limits."""
        from .options import describe_options

        return await asyncio.to_thread(describe_options)

    async def m_export_preview(self, archive_id: str, options: Optional[dict] = None) -> dict:
        """What an export with these options would hold; nothing is written."""
        from .exporters import plan
        from .options import ExportOptions

        chosen = ExportOptions.from_dict({} if options is None else options)
        return await asyncio.to_thread(lambda: plan(HUB.archive(archive_id), chosen))

    async def m_export_preview_pages(self, archive_id: str, options: Optional[dict] = None, pages: int = 4,
                                     thread_id: Optional[int] = None) -> dict:
        """The first pages of the PDF with these options, as a PDF in base64; nothing is saved."""
        from .exporters import preview_pdf
        from .options import ExportOptions

        chosen = ExportOptions.from_dict({} if options is None else options)
        if HUB.job_kind == "export" and HUB.running:
            raise RpcError("busy", "An export is running")

        def make() -> dict:
            worker = Archive(archive_id)  # its own connection, so that the page can go on browsing
            try:
                return preview_pdf(worker, chosen, max(1, min(int(pages), 12)), thread_id)
            finally:
                worker.close()

        found = await asyncio.to_thread(make)
        return {**found, "pdf": base64.b64encode(found["pdf"]).decode("ascii")}

    async def m_export_start(
        self, archive_id: str, options: Any = _ABSENT, destination: Optional[str] = None,
        formats: Any = _ABSENT, thread_ids: Any = _ABSENT, include_attachments: Any = _ABSENT,
    ) -> dict:
        """`options` is an `ExportOptions` as JSON. Pages made for Unbubble 1.2 send `formats`,
        `thread_ids` and `include_attachments` instead: there too, leaving `thread_ids` out saves
        every conversation, and an empty list or null is an error."""
        from .exporters import NOTHING, Stopped, check, export, plan
        from .options import ExportOptions

        older = {k: v for k, v in (("formats", formats), ("include_attachments", include_attachments)) if v is not _ABSENT}
        if thread_ids is not _ABSENT:
            older["selection"] = Selection(threads=[] if thread_ids is None else thread_ids)
        if options is not _ABSENT and older:
            raise RpcError("bad_options", "Put the formats and conversations inside options")
        chosen = ExportOptions.from_dict(older if options is _ABSENT else options)
        archive = HUB.archive(archive_id)
        # Say what is wrong now, not after the page has shown a progress bar.
        await asyncio.to_thread(check, chosen)
        expected = await asyncio.to_thread(plan, archive, chosen)
        if not expected["messages"]:
            raise NothingSelected(NOTHING)
        dest = Path(destination).expanduser() if destination else default_export_dir()
        if HUB.running:
            raise RpcError("busy", f"A {HUB.job_kind} is already running")
        try:
            await asyncio.to_thread(prepare_folder, dest)
        except BadDestination as e:
            raise RpcError("bad_destination", str(e)) from e
        loop = asyncio.get_running_loop()
        stop = threading.Event()

        def progress(fraction: float, message: str) -> None:
            loop.call_soon_threadsafe(HUB.broadcast, "export.progress", {"fraction": round(fraction, 4), "message": message})

        def work() -> Any:
            # Exporters use their own connection so the UI can keep browsing while they run.
            worker = Archive(archive_id)
            try:
                return export(worker, dest, chosen, progress, stop.is_set)
            except Stopped:
                return None
            finally:
                worker.close()

        async def job() -> str:
            working = asyncio.ensure_future(asyncio.to_thread(work))
            try:
                result = await asyncio.shield(working)
            except asyncio.CancelledError:
                stop.set()
                # Only when it has really stopped, and removed its folder, is there room for another export.
                await asyncio.wait([working])
                result = working.result()
                if result is None:
                    raise
                # It was finished before it heard of that. Everything is there, and is reported.
            HUB.exported.add(str(result.root.resolve()))
            problems, limits = result.problem_dicts(), [asdict(x) for x in result.limits]
            HUB.broadcast("export.saved", {
                "archive_id": archive_id, "incomplete": result.incomplete,
                "path": str(result.root), "formats": list(chosen.formats), "messages": result.messages, "conversations": result.threads,
                "left_out": result.left_out, "problems": problems[:50], "problem_count": len(problems), "limits": limits[:50],
                "limit_count": len(limits), "missing_attachments": expected["attachments"]["missing"], "record": result.record or None})
            return archive_id

        self._start_job("export", job(), archive_id)
        return {"started": True, "destination": str(dest)}

    async def m_export_acknowledge(self, export_id: str) -> dict:
        """The person has seen how this export ended, so no page has to show it again."""
        HUB.ended_exports = [e for e in HUB.ended_exports if e["id"] != export_id]
        return {"ok": True}

    async def m_export_choose_folder(self, initial: Optional[str] = None) -> dict:
        start = Path(initial).expanduser() if initial else default_export_dir().parent
        chosen = await asyncio.to_thread(win.choose_folder, start)
        if not chosen:
            return {"path": None}
        return {"path": chosen, "cloud_synced": win.is_cloud_synced(Path(chosen))}

    async def m_export_check_folder(self, path: str) -> dict:
        p = Path(path).expanduser()
        there = next((x for x in (p, *p.parents) if x.exists()), None)
        try:
            free = await asyncio.to_thread(lambda: shutil.disk_usage(there).free) if there else None
        except OSError:
            free = None
        return {"path": str(p), "cloud_synced": win.is_cloud_synced(p), "exists": p.exists(), "free": free}

    async def m_export_choose_file(self, kind: str) -> dict:
        """The person picks a file on this computer. The page only learns where it is."""
        wanted = {"certificate": ("Choose your certificate", "Certificates", ("p12", "pfx")), "zip": ("Choose an exported ZIP", "ZIP files", ("zip",))}
        if kind not in wanted:
            raise RpcError("bad_params", f"There is no such kind of file: {kind!r}")
        return {"path": await asyncio.to_thread(win.choose_file, default_export_dir(), *wanted[kind])}

    async def m_export_verify(self, path: str, expect: Optional[str] = None) -> dict:
        """Compare an export, or its ZIP, with its evidence record (record.py). Only a folder with such
        a record gets an answer, so a page can't use this to look into other folders."""
        from .record import ChangedMeanwhile, NoRecord, verify

        loop = asyncio.get_running_loop()
        self.verify_stop.set()  # one at a time for each page
        self.verify_stop = stop = threading.Event()

        def check_stop() -> None:
            if stop.is_set():
                raise RpcError("cancelled", "The check was stopped")

        def show(fraction: float, message: str) -> None:
            if not stop.is_set():  # once it is stopped, the page takes what comes for the progress of its next check
                self.push({"event": "verify.progress", "data": {"fraction": round(fraction, 4), "message": message}})

        def progress(fraction: float, message: str) -> None:
            loop.call_soon_threadsafe(show, fraction, message)

        try:
            found = (await asyncio.to_thread(verify, Path(path).expanduser(), expect, progress, check_stop)).to_dict()
        except ChangedMeanwhile as e:
            raise RpcError("changed_meanwhile", str(e)) from e
        except NoRecord as e:
            raise RpcError("no_record", str(e)) from e
        counts = {k: len(v) for k, v in found.items() if isinstance(v, list)}
        return {**{k: v[:200] if isinstance(v, list) else v for k, v in found.items()}, "counts": counts}

    async def m_export_verify_cancel(self) -> dict:
        self.verify_stop.set()
        return {"ok": True}

    async def m_export_reveal(self, path: str) -> dict:
        target = Path(path)
        if str(target.resolve()) not in HUB.exported or not target.exists():
            raise RpcError("not_found", "That export folder no longer exists")
        win.reveal(target)
        return {"ok": True}
