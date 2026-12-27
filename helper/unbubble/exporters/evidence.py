"""The evidence record: what the export was made from, how, and the hash of every file in it.

    SHA256SUMS.txt                      every file but itself, in the format of sha256sum
    How to check these files.html       how, and what a match shows and doesn't show
    Evidence/
      Acquisition and export log.txt    who, when, with what, which filter, what was skipped
      Device information.txt
      Source files SHA256SUMS.txt       the files that were read from the phone or computer
      Declaration (draft for a lawyer).rtf
      manifest.json                     all of it for machines, with a second copy of the hashes
    <export>.zip, <export>.zip.sha256   next to the export folder: all of it as one file

It states what was measured and names what isn't known. A hash shows whether a file changed after the
record was made. It doesn't show who made it, or that a court will accept it, and nothing here says so.
The hash of SHA256SUMS.txt is the one to note down elsewhere: it stands for all the others.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import asdict, dataclass
from typing import Any, Optional

from .. import __version__, describe, provenance, record, signing
from ..settings import Block, OptionsError, option
from ..util import iso_from_ms
from ..windows_support import longpath
from . import evidence_text as text
from .registry import Exporter, register

LOG, DEVICE, SOURCES = "Evidence/Acquisition and export log.txt", "Evidence/Device information.txt", "Evidence/Source files SHA256SUMS.txt"
DECLARATION, HOW_TO = "Evidence/Declaration (draft for a lawyer).rtf", "How to check these files.html"


@dataclass(frozen=True)
class Settings(Block):
    prepared_by: str = option("", "Name to put on the record as the person who made the export. Left out, there is a line to fill in by hand")
    reference: str = option("", "Case or matter number to put on the record, as given")
    note: str = option("", "A remark to put on the record, as given")
    personal_details: bool = option(True, "Include what identifies the phone and its owner: serial number, UDID, phone number, IMEI and "
                                          "the folder a source file was in. They are only ever shown in the evidence files")
    declaration: bool = option(True, "Add a draft declaration with blanks, for a lawyer to review")
    package: bool = option(True, "Also save the whole export as one ZIP with its own hash. It takes as much space again")
    sign_certificate: str = option("", "A certificate of yours (.p12 or .pfx file) to sign the PDFs with")
    sign_password: str = option("", "The certificate's password. It is used once and never saved", secret=True)

    def check(self) -> None:
        if self.sign_password and not self.sign_certificate:
            raise OptionsError("there is a password but no certificate to open with it", "sign_password")


def prepare(settings: Settings) -> None:
    if settings.sign_certificate:
        signing.open_certificate(settings.sign_certificate, settings.sign_password)


def write(ctx, settings: Settings, progress) -> None:
    from . import Problem, write_report

    root = ctx.root
    (root / "Evidence").mkdir()
    problems_before = len(ctx.problems)
    signatures = _sign(ctx, settings, lambda f, s: progress(0.15 * f, s))
    if len(ctx.problems) != problems_before:
        write_report(ctx)

    hashes = record.hash_files(root, record.list_files(root), lambda n, of: progress(
        0.15 + 0.35 * n / of, f"Making the hash of each file ({n:,} of {of:,})"), ctx.check_stop)
    sources = _sources(ctx, settings)
    if changed := _changed_since_read(ctx, sources, hashes):
        ctx.problems += [Problem("attachment", name, "the file isn't the same any more as when the messages were read", "evidence") for name in changed]
        write_report(ctx)
        hashes |= record.hash_files(root, ["Export report.txt"])

    facts = _facts(ctx, settings, sources, signatures, hashes)
    written = {LOG: text.log(facts, ctx.clock.of_the_computer(), ctx.clock), DEVICE: text.device(facts, ctx.clock.of_the_computer()), SOURCES: text.source_sums(facts), HOW_TO: text.how_to_check(facts)}
    if settings.declaration:
        written[DECLARATION] = text.declaration(facts, ctx.clock.of_the_computer())
    for name, content in written.items():
        with open(longpath(root / name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
    hashes |= record.hash_files(root, written)

    copies = {path: aid for aid, path in ctx.copied.items()}
    by_attachment = {s.attachment_id: s for s in sources.attachments}
    signed = {s["path"] for s in signatures["signed"]} if signatures else set()
    facts["files"] = []
    for name in sorted(hashes):
        entry: dict[str, Any] = {"path": name, "bytes": hashes[name][1], "sha256": hashes[name][0]}
        if name in signed:
            entry["signed"] = True
        if name in copies:
            entry["copy_of"] = {"attachment_id": copies[name], "sha256_when_read": getattr(by_attachment.get(copies[name]), "sha256", None)}
        facts["files"].append(entry)
    with open(longpath(root / record.MANIFEST), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(facts, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    hashes |= record.hash_files(root, [record.MANIFEST])
    sums = {name: hashes[name][0] for name in sorted(hashes)}
    with open(longpath(root / record.SUMS), "w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(record.format_line(sha, name) for name, sha in sums.items())
    sums_sha = record.hash_files(root, [record.SUMS])[record.SUMS][0]
    ctx.record.update({"files": len(sums), "sha256": sums_sha, "package": None, "package_sha256": None})
    if settings.package:
        _package(ctx, {**sums, record.SUMS: sums_sha}, lambda f, s: progress(0.55 + 0.45 * f, s))


# ---- the steps ----------------------------------------------------------------------------------


def _sign(ctx, settings: Settings, progress) -> Optional[dict]:
    """Sign the PDFs that Unbubble wrote. PDFs somebody sent stay exactly as they were."""
    from . import _FATAL, Problem

    if not settings.sign_certificate:
        return None
    certificate = signing.open_certificate(settings.sign_certificate, settings.sign_password)
    pdfs = [n for n in record.list_files(ctx.root) if n.lower().endswith(".pdf") and not n.startswith("Attachments/")]
    out: dict = {"certificate": certificate.about(), "valid_when_signed": certificate.valid_now, "signed": [], "not_signed": []}
    for i, name in enumerate(pdfs):
        progress(i / len(pdfs), f"Signing · {name.rpartition('/')[2]}")
        try:
            signing.sign_pdf(ctx.root / name, certificate)
            out["signed"].append({"path": name, "time": iso_from_ms(provenance.now())})
        except Exception as e:
            if isinstance(e, OSError) and e.errno in _FATAL:
                raise
            reason = f"it couldn't be signed: {type(e).__name__}: {' '.join(str(e).split())[:200]}"
            out["not_signed"].append({"path": name, "reason": reason})
            ctx.problems.append(Problem("signature", name, reason, "evidence"))
    if not pdfs:
        ctx.problems.append(Problem("signature", "Signing", "a certificate was given, but this export has no PDF to sign", "evidence"))
    return out


@dataclass
class _Sources:
    known: bool  # whether the archive recorded its sources at all
    main: list[provenance.SourceFile]  # databases and the like
    attachments: list[provenance.SourceFile]  # those of the messages in this export
    not_in_export: int  # attachments of messages that aren't in it: counted, never named


# A path as Python writes it in the text of an error: 'C:\\Users\\jo\\a.db'. The apostrophe of "couldn't" begins none.
_QUOTED = re.compile(r"""(?<!\w)(?:'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")""")


def _without_folders(note: str) -> str:
    """A remark on a source file, with only the names of the files in it. Archives keep what the system
    said when a file couldn't be read, and older ones with the whole path."""
    return _QUOTED.sub(lambda m: m[0][0] + re.split(r"[\\/]+", m[0][1:-1])[-1] + m[0][-1], note)


def _sources(ctx, settings: Settings) -> _Sources:
    found = ctx.archive.sources()
    here = {row["id"] for t in ctx.threads if t["attachment_count"] for row in ctx.archive.thread_attachments(t["id"])}
    for f in found or []:
        if not settings.personal_details and provenance.is_private(f.name):
            f.name = f.name.rpartition("/")[2]
        if not settings.personal_details and f.note:
            f.note = _without_folders(f.note)
    attachments = [f for f in found or [] if f.role == "attachment"]
    return _Sources(found is not None, [f for f in found or [] if f.role != "attachment"],
                    [f for f in attachments if f.attachment_id in here], sum(f.attachment_id not in here for f in attachments))


def _changed_since_read(ctx, sources: _Sources, hashes: dict) -> list[str]:
    """Copies in the export that differ from the file as it was when the messages were read."""
    return [ctx.copied[f.attachment_id] for f in sources.attachments
            if f.sha256 and f.attachment_id in ctx.copied and hashes[ctx.copied[f.attachment_id]][0] != f.sha256]


def _facts(ctx, settings: Settings, sources: _Sources, signatures: Optional[dict], hashes: dict) -> dict:
    """Everything the record says, as data. The texts are written from this, so they can't disagree with it."""
    archive, manifest = ctx.archive, ctx.archive.manifest
    read = archive.acquisition()
    missing = {row["id"] for t in ctx.threads if t["attachment_count"] for row in archive.thread_attachments(t["id"]) if row["missing"]}
    personal = {key for key, _, private in provenance.DEVICE_FIELDS if private}
    device = {**{k: manifest.get(k) for k in ("device_name", "model", "ios", "udid") if manifest.get(k)}, **read.get("device", {})}
    method = read.get("method") or {"iphone": "iphone_usb", "screen_recording": "screen_recording"}.get(manifest.get("source"))
    if method != "iphone_usb":
        device.pop("device_name", None)  # then it is what somebody called the archive, not what a phone said
    withheld = [] if settings.personal_details else sorted(personal & device.keys())
    device = {k: v for k, v in device.items() if k not in withheld}
    now_sha, recorded_sha = provenance.hash_file(archive.dir / "archive.db")[0], manifest.get("archive_sha256")
    first_sha = manifest.get("first_archive_sha256") or recorded_sha
    options = ctx.options.to_dict(secrets=False)
    options["settings"] = {name: options["settings"][name] for name in ctx.options.formats}
    options["settings"]["evidence"].pop("sign_certificate")  # where it is on the computer; `signatures` says which one it was
    accounting = archive.summary()["stats"].get("accounting")
    facts = {
        "format": "unbubble-evidence-record", "version": 1,
        "about": text.WHAT_IT_SHOWS,
        "given": {"prepared_by": settings.prepared_by or None, "reference": settings.reference or None, "note": settings.note or None},
        "acquisition": {
            "recorded": bool(read), "method": method, "archive_name": manifest.get("device_name") or manifest.get("label"),
            "started": iso_from_ms(read.get("capture_started") or read.get("started")), "finished": iso_from_ms(read.get("finished")),
            "archive_created": iso_from_ms(manifest.get("created")), "computer_time_zone": read.get("computer_time_zone"),
            "app_version": read.get("app_version"), "computer": read.get("computer"), "encrypted_backup": read.get("encrypted_backup"),
            "incremental": read.get("incremental"), "database_modified": iso_from_ms(read.get("database_modified")),
            "changed_by_hand": read.get("changed_by_hand") or archive.changed_by_hand(), "about": ctx.source_lines(),
            "warnings": manifest.get("warnings") or [],
        },
        "device": device, "device_withheld": withheld,
        "archive": {"format_version": archive.format_version, "sha256": now_sha,
                    "sha256_when_read": first_sha, "unchanged_since_read": now_sha == first_sha if first_sha else None,
                    # Unbubble writes it again when somebody corrects a recording. Any other change isn't Unbubble's.
                    "written_again_after_corrections": first_sha != recorded_sha,
                    "unchanged_since_written": now_sha == recorded_sha if recorded_sha else None},
        "sources": {"recorded": sources.known,
                    "files": [{k: v for k, v in {**asdict(f), "modified": iso_from_ms(f.modified), "hashed": iso_from_ms(f.hashed)}.items()
                               if k != "attachment_id" or v is not None} for f in [*sources.main, *sources.attachments]],
                    "attachments_not_in_this_export": sources.not_in_export},
        "rows_read": accounting,
        "export": {
            "folder": ctx.root.name, "started": iso_from_ms(ctx.exported_at), "record_made": iso_from_ms(provenance.now()),
            "app_version": __version__, "computer": provenance.computer(), "time_zone": ctx.clock.zone_name,
            "options": options, "filter": ctx.filter_lines(),
            "filter_counts": describe.left_out_lines(archive.totals, archive.left_out_of([t["id"] for t in ctx.threads])) if ctx.filter_lines() else [],
            "messages": archive.totals["messages"], "messages_left_out": archive.totals["left_out"], "messages_not_judged": archive.totals["unjudged"],
            "written": ctx.written_counts(), "incomplete": ctx.incomplete(),
            "conversations": [{"id": t["id"], "title": t["title"], "messages": t["message_count"], "left_out": t["left_out"],
                               "attachments": t["attachment_count"], "first": iso_from_ms(t["first_ts"]), "last": iso_from_ms(t["last_ts"])}
                              for t in ctx.threads],
            "attachments_copied": len(ctx.copied), "attachments_missing": len(missing), "files_with_txt_added": len(ctx.made_inert),
            "problems": [asdict(p) for p in ctx.problems], "limits": [asdict(p) for p in ctx.limits],
        },
        "signatures": signatures,
        "not_listed": [record.SUMS, record.MANIFEST],
    }
    facts["warnings"] = text.warnings(facts)
    return facts


def _package(ctx, sums: dict[str, str], progress) -> None:
    from . import Problem

    needed = sum(os.path.getsize(longpath(ctx.root / name)) for name in sums)
    try:
        free = shutil.disk_usage(ctx.root).free
        if free < needed * 1.02 + 50_000_000:
            raise OSError(f"it needs up to {needed / 1e9:,.1f} GB and the disk has {free / 1e9:,.1f} GB free")
        path, sha = record.write_package(ctx.root, sums, lambda n, of: progress(n / of, f"Making the ZIP ({n:,} of {of:,})"), ctx.check_stop)
        ctx.record.update({"package": str(path), "package_sha256": sha})
    except OSError as e:
        # The folder is complete and its record is closed, so this is told to the person only.
        reason = f"The ZIP wasn't made: {e.strerror or e}"
        ctx.record["package_error"] = reason
        ctx.problems.append(Problem("package", "Evidence ZIP", reason, "evidence"))


register(Exporter("evidence", "Evidence record", write, Settings, order=90, needs_others=True, prepare=prepare,
                  detail="SHA-256 of every file, a log of how the export was made, and one ZIP with all of it."))
