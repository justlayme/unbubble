"""Entry point.

    unbubble                       run the helper and open the app
    unbubble --background          run the helper only (used at login)
    unbubble unbubble://pair?... hand a link to the running helper (or start and use it)
    unbubble import-db <sms.db|chat.db> [--contacts AddressBook.sqlitedb] [--media DIR]
    unbubble import-recording <screen-recording.mp4|.mov> [--recorded-at 2026-10-16T21:30]
    unbubble list
    unbubble export <archive-id> [--formats html,pdf,json,csv] [--out DIR] [filters] [--dry-run] [--json]
    unbubble search <archive-id> "dinner NEAR/5 friday" [filters] [--json]
    unbubble conversations <archive-id> [text] [--sort name] [--counts] [--json]
    unbubble numbers <archive-id> [--json]
    unbubble verify <export folder | evidence ZIP> [--expect SHA256] [--json]

The last five are in cli.py, with their exit codes; `unbubble export --help` lists every filter.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path


def _run_helper(initial_url: str | None, open_ui: bool = False) -> None:
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        # A second launch (e.g. an unbubble:// link) hands off to the running helper and exits.
        running = asyncio.run(_handoff(initial_url, open_ui))
        if running:
            return
        from .windows_app import run_windows_app

        run_windows_app(initial_url, open_ui)
        return
    asyncio.run(_serve(initial_url, open_ui))


async def _handoff(initial_url: str | None, open_ui: bool) -> bool:
    from .server import find_running_instance, forward_url

    port = await find_running_instance()
    if not port:
        return False
    if initial_url:
        await forward_url(port, initial_url)
    elif open_ui:
        open_app_ui(port)
    return True


def open_app_ui(port: int) -> None:
    import webbrowser

    webbrowser.open(f"http://127.0.0.1:{port}/")


async def _serve(initial_url: str | None, open_ui: bool = False) -> None:
    from .archive import Archive
    from .relay_client import handle_pair_url
    from .server import find_running_instance, forward_url, start

    running = await find_running_instance()
    if running:
        if initial_url:
            await forward_url(running, initial_url)
        elif open_ui:
            open_app_ui(running)
        return
    Archive.discard_incomplete()
    port = await start()
    if port is None:
        print("No free port for Unbubble", file=sys.stderr)
        return
    if initial_url:
        handle_pair_url(initial_url)
    elif open_ui:
        open_app_ui(port)
    await asyncio.Event().wait()


def _cli_import(args: argparse.Namespace) -> None:
    from .archive import Archive
    from .contacts import ContactBook
    from .normalize import normalize

    src = Path(args.db).expanduser()
    contacts = ContactBook.from_ios(Path(args.contacts)) if args.contacts else ContactBook()
    media = Path(args.media).expanduser() if args.media else None

    def resolve(filename: str):
        if media is None:
            return Path(filename).expanduser()
        rel = filename
        for prefix in ("~/", "/var/mobile/", "/private/var/mobile/"):
            if rel.startswith(prefix):
                rel = rel[len(prefix):]
        return media / rel

    directory = Archive.create("import", src.name, {"device_name": args.label or src.stem})

    def progress(f: float, msg: str) -> None:
        print(f"\r{int(f * 100):3d}%  {msg:<60}", end="", file=sys.stderr)

    result = normalize(src, directory / "archive.db", contacts, resolve, source_label="import", progress=progress,
                       acquisition={"method": "database_file", "device": {"device_name": args.label} if args.label else {}})
    Archive.finalize(directory, threads=result.threads, messages=result.messages, attachments=result.attachments,
                     missing_attachments=result.missing_attachments, first_ts=result.first_ts, last_ts=result.last_ts)
    print(f"\nArchive {directory.name}: {result.threads} conversations, {result.messages} messages, "
          f"{result.attachments} attachments ({result.missing_attachments} not on device), {result.reactions} reactions")


def _cli_import_recording(args) -> None:
    from datetime import datetime

    from .recording import RecordingError, read_recording, write_archive

    def progress(fraction: float, message: str) -> None:
        print(f"\r{fraction * 100:5.1f}%  {message:<60}", end="", flush=True)

    try:
        when = datetime.fromisoformat(args.recorded_at) if args.recorded_at else None
        result = read_recording(Path(args.video), progress=progress, recorded_at=when)
    except RecordingError as e:
        print(f"\n{e}")
        raise SystemExit(1) from e
    archive_id = write_archive(result, Path(args.video).name, Path(args.video))
    print(f"\n{archive_id}  {result.title}: {len(result.messages)} messages"
          f"{' (group)' if result.is_group else ''}, recorded {result.recorded_at:%Y-%m-%d %H:%M}")
    for w in result.warnings:
        print(f"  note: {w}")


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:  # opened by the person: show the app
        _run_helper(None, open_ui=True)
        return
    if argv[0].startswith("unbubble:"):
        _run_helper(argv[0])
        return
    if argv[0] == "--background":
        _run_helper(None)
        return

    from . import cli

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # a console that can't show an emoji shows a question mark
    cli._Parser.as_json = "--json" in argv
    parser = cli._Parser(prog="unbubble")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("import-db")
    p.add_argument("db")
    p.add_argument("--contacts")
    p.add_argument("--media")
    p.add_argument("--label")
    p = sub.add_parser("import-recording")
    p.add_argument("video")
    p.add_argument("--recorded-at", help="when it was recorded, e.g. 2026-10-16T21:30 (default: from the video)")
    # Its help lists every format's settings, which means loading them all; other commands needn't wait.
    if argv[0] in cli.COMMANDS or argv[0] in ("-h", "--help"):
        cli.add_commands(sub)
    sub.add_parser("list")
    sub.add_parser("serve")
    args = parser.parse_args(argv)

    if args.cmd == "import-db":
        _cli_import(args)
    elif args.cmd == "import-recording":
        _cli_import_recording(args)
    elif args.cmd in cli.COMMANDS:
        raise SystemExit(cli.run(args))
    elif args.cmd == "list":
        from .archive import Archive

        for a in Archive.list_all():
            print(f"{a['id']}  {a.get('device_name') or a['label']}  {a.get('messages', 0):,} messages")
    elif args.cmd == "serve":
        asyncio.run(_serve(None))


if __name__ == "__main__":
    main()
