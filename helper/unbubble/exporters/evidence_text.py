"""The texts of the evidence record, written from its facts (see evidence.py).

Wording matters more here than anywhere else: say what was measured, say what isn't known, and never
that an export is certified, admissible or can't be tampered with.
"""

from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Any, Optional

from .. import describe
from ..clock import Clock, to_ms
from ..provenance import DEVICE_FIELDS, ROLES
from ..describe import page, quoted, visible
from ..record import MANIFEST, SUMS, format_line

WHAT_IT_SHOWS = ("The hashes show whether a file is still the one this record was made from. They don't show who made the record, that the "
                 "messages are genuine or complete, or that a court will accept them.")
METHODS = {
    "iphone_usb": "From an iPhone connected over USB, through the phone's own backup service",
    "database_file": "From a Messages database file",
    "screen_recording": "From a screen recording, by text recognition. The words were read from pictures and can have mistakes. "
                        "They don't come from the Messages database",
}
UNKNOWN = "not known"
BLANK = "_" * 44


def _moment(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def when(iso: Optional[str], clock: Clock) -> str:
    """A time in the export's zone and in UTC, so that nobody has to convert it."""
    if not iso:
        return UNKNOWN
    moment = _moment(iso)
    return f"{clock.stamp(to_ms(moment))} ({moment:{'%Y-%m-%d %H:%M:%S' if clock.seconds else '%Y-%m-%d %H:%M'}} UTC)"


def _size(n: Optional[int]) -> str:
    return UNKNOWN if n is None else describe.counted(n, "byte")


def _row(label: str, value: Any, given: bool = False) -> str:
    """A fact on a line of its own. `given` for a value in somebody else's words, which is then quoted:
    a name can hold anything, also text that looks like a line of this record."""
    return f"  {label}: {UNKNOWN if value in (None, '') else quoted(value) if given else value}"


def _given(value: Optional[str], otherwise: str = BLANK) -> str:
    return f"{quoted(value)} (as given when exporting)" if value else otherwise


def _not_written(problems: list[dict]) -> list[str]:
    return [f"    {quoted(p['what'])}{' (' + p['format'].upper() + ')' if p['format'] else ''}: {p['reason']}" for p in problems]


def _yes_no(value: Optional[bool]) -> Optional[str]:
    return None if value is None else "yes" if value else "no"


def warnings(facts: dict) -> list[str]:
    """What a careful reader of this export has to know, most important first."""
    out = []
    sources, read = facts["sources"], facts["acquisition"]
    files = sources["files"]
    if not sources["recorded"]:
        out.append("This archive was made by a version of Unbubble that didn't record the hashes of the files it read, so those are not known.")
    elif not_hashed := sum(not f["sha256"] for f in files):
        out.append(f"{describe.counted(not_hashed, 'source file')} {'has' if not_hashed == 1 else 'have'} no hash. The list of source files says why.")
    if facts["archive"]["unchanged_since_written"] is False:
        out.append("Unbubble's own copy of the messages isn't the same file any more as when Unbubble last wrote it. What changed isn't known.")
    out += read["about"]
    out += [str(w) for w in read["warnings"]]
    different = [p for p in facts["export"]["problems"] if p["kind"] == "attachment" and p["format"] == "evidence"]
    if different:
        out.append(f"{describe.counted(len(different), 'file')} in this export {'is' if len(different) == 1 else 'are'} no longer the same as when the "
                   "messages were read. The section on what wasn't written names each one.")
    if other := len(facts["export"]["problems"]) - len(different):
        out.append(f"{describe.counted(other, 'item')} couldn't be written, copied or signed. The section on what wasn't written names each one.")
    export = facts["export"]
    if export["incomplete"]:
        out.append(f"Not every format has all of the messages that were chosen. {'; '.join(export['incomplete'])}.")
    if export["messages_left_out"]:
        out.append(f"This export isn't everything that was read. The filter left out {describe.counted(export['messages_left_out'], 'message')}.")
    rows = facts["rows_read"] or {}
    if skipped := sum(rows.get("skipped", {}).values()):
        out.append(f"Rows of the Messages database that were skipped: {skipped:,}. Section 3 has the reasons.")
    if unreadable := sum(rows.get("unreadable", {}).values()):
        out.append(f"Cases in which something in a message was empty, damaged or couldn't be read: {unreadable:,}. Section 3 has the kinds.")
    if absent := export["attachments_missing"]:
        out.append(f"Photos and files that belong to messages in this export, but weren't in the source: {absent:,}.")
    signed = facts["signatures"]
    if signed and not signed["valid_when_signed"]:
        out.append("The certificate used for signing wasn't valid on the day of signing, by this computer's clock.")
    carried = [f for f in files if f["role"] == "attachment" and f["hashed"] and read["started"] and _moment(f["hashed"]) < _moment(read["started"])]
    if carried:
        out.append(f"Hashes of photos and files made when this phone was read before, and used again because size and date of the file hadn't changed: "
                   f"{len(carried):,}. {MANIFEST} has the date of each.")
    if facts["device_withheld"]:
        out.append("Details that identify the phone and its owner were left out of this record by choice.")
    return out


# ---- the log ------------------------------------------------------------------------------------


def log(facts: dict, clock: Clock, sent: Clock) -> str:
    read, export, given = facts["acquisition"], facts["export"], facts["given"]
    lines = [
        "ACQUISITION AND EXPORT LOG", f"Written by Unbubble {export['app_version']}. Every time is from the clock of the computer, which wasn't compared with another.",
        f"{describe.time_zone(export['time_zone'])}, and in UTC.", "",
        "TO FILL IN BY A PERSON",
        "Unbubble doesn't know these. Write them on a printed copy, or in a copy saved outside this folder: a change to this file shows up as a difference.",
        "", f"  Person who read the messages from the phone:  {BLANK}",
        f"  Person who made this export:                  {_given(given['prepared_by'])}",
        f"  Who gave the phone, when and where:           {BLANK}",
        f"  Where the phone and this export were kept:    {BLANK}",
        f"  Case or matter:                               {_given(given['reference'])}",
        *([f"  Note (as given when exporting):               {quoted(given['note'])}"] if given["note"] else []), "",
        "WHAT TO KNOW", *(f"  - {w}" for w in facts["warnings"]), f"  - {WHAT_IT_SHOWS}", "",
        "1. READING THE MESSAGES",
    ]
    if not read["recorded"]:
        lines.append("  This archive was made by an older Unbubble, which recorded only what is listed here.")
    lines += [
        _row("How", METHODS.get(read["method"] or "")), _row("Name of the archive in Unbubble", read["archive_name"], given=True),
        _row("Started", when(read["started"], clock)), _row("Finished", when(read["finished"], clock)),
        *([] if read["recorded"] else [_row("Archive made", when(read["archive_created"], clock))]),
        _row("Unbubble version", read["app_version"]), _row("Computer", (read["computer"] or {}).get("system")),
        _row("Time zone of the computer", read["computer_time_zone"]),
    ]
    if read["method"] == "iphone_usb":
        lines += [_row("The phone encrypts its backups", _yes_no(read["encrypted_backup"])
                       and _yes_no(read["encrypted_backup"]) + (". The hashes are of the files after decryption" if read["encrypted_backup"] else "")),
                  _row("Only what was new since an earlier reading was sent by the phone", _yes_no(read["incremental"])),
                  _row("Messages database last changed, as the phone's list of files says", when(read["database_modified"], clock))]
    lines += ["", "2. THE PHONE", *_device_rows(facts), "", "3. FILES THAT WERE READ"]
    sources = facts["sources"]
    if not sources["recorded"]:
        lines.append("  Not known. This archive doesn't say which files it was made from, or their hashes.")
    main = [f for f in sources["files"] if f["role"] != "attachment"]
    for f in main:
        lines += [f"  {ROLES.get(f['role'], f['role'])}: {quoted(f['name'])}", f"    {_size(f['bytes'])}, file date on the computer {when(f['modified'], clock)}",
                  f"    SHA-256 {f['sha256'] or UNKNOWN}", *([f"    {f['note']}"] if f["note"] else [])]
    files = [f for f in sources["files"] if f["role"] == "attachment"]
    if sources["recorded"]:
        lines.append(f"  Photos and files sent with the messages in this export, and found in the source: {len(files):,}. Their hashes are in "
                     f"“Source files SHA256SUMS.txt” and in {MANIFEST}.")
        lines += [f"    {quoted(f['name'])}: {f['note']}" for f in files if f["note"]]
        if n := sources["attachments_not_in_this_export"]:
            lines.append(f"  {n:,} more photos and files belong to messages that aren't in this export, and aren't listed.")
    lines += ["", "  What became of the rows of the Messages database (all conversations)"]
    rows = facts["rows_read"]
    if read["method"] == "screen_recording":
        lines.append("    There was no database: the messages were read from a video.")
    elif rows is None:
        lines.append("    Not counted.")
    else:
        lines.append(f"    {rows['source_rows']:,} rows: {rows['messages']:,} messages, {rows['reaction_rows']:,} reactions added or removed, "
                     f"{sum(rows['skipped'].values()):,} skipped")
        for counts, words in ((rows["skipped"], describe.SKIPPED), (rows["unreadable"], describe.UNREADABLE),
                              ({k: rows.get(k) for k in describe.OTHER_COUNTS}, describe.OTHER_COUNTS)):
            lines += [f"    {words.get(k, k)}: {n:,}" for k, n in counts.items() if n]
    archive = facts["archive"]
    lines += ["", "  Unbubble's own copy of the messages (archive.db), from which this export was made",
              f"    SHA-256 {archive['sha256']}",
              f"    The same as when the messages were read: {_same_as_read(archive)}", "",
              "4. THIS EXPORT", _row("Folder", export["folder"], given=True), _row("Started", when(export["started"], clock)),
              _row("This record made", when(export["record_made"], clock)), _row("Unbubble version", export["app_version"]),
              _row("Computer", export["computer"]["system"]), _row("Formats", ", ".join(export["options"]["formats"])),
              _row("Photos and files saved", _yes_no(export["options"]["include_attachments"])),
              _row("Messages chosen" if export["incomplete"] else "Messages",
                   f"{export['messages']:,} in {describe.counted(len(export['conversations']), 'conversation')}"),
              *(_row("Not all of them written", x) for x in export["incomplete"]),
              _row("Messages left out by the filter", f"{export['messages_left_out']:,}"), "", "  Filter"]
    lines += [f"    {x}" for x in [*export["filter"], *export["filter_counts"]] or ["None: every message in the archive is included."]]
    lines += ["", "  Settings of each format"]
    for name, settings in export["options"]["settings"].items():
        lines.append(f"    {name}: " + (", ".join(f"{k} = {_shown(v)}" for k, v in settings.items()) or "nothing to choose"))
    lines += ["", "  Conversations"]
    for c in export["conversations"]:
        dates = f"{when(c['first'], sent)} to {when(c['last'], sent)}" if c["first"] else "no dates"
        lines += [f"    {quoted(c['title'])}", f"      {describe.counted(c['messages'], 'message')}, {c['left_out']:,} left out, "
                                      f"{describe.counted(c['attachments'], 'attachment')}", f"      {dates}"]
    lines += ["", "  Not written"]
    lines += _not_written(export["problems"]) or ["    Nothing failed."]
    if export["limits"]:
        lines += ["", "  Written, but not as the phone shows it"]
        lines += _not_written(export["limits"])
    lines += ["", "5. SIGNATURES", *_signature_rows(facts, clock), "", "6. HASHES",
              f"  {SUMS} lists every file in this folder except itself. {MANIFEST} has the same hashes and all of the facts above.",
              f"  The SHA-256 of {SUMS} is shown when the export finishes. Note it somewhere else, with the date:", f"  {BLANK}{BLANK[:20]}", ""]
    return page(lines)


def _same_as_read(archive: dict) -> str:
    if archive["unchanged_since_read"] is not False:
        return _yes_no(archive["unchanged_since_read"]) or UNKNOWN
    why = ("Messages, names or dates were corrected by hand in Unbubble after the reading, and it was written again"
           if archive["written_again_after_corrections"] else "What changed it isn't known")
    then = ". It was changed once more after that, and by what isn't known" if archive["written_again_after_corrections"] and not archive[
        "unchanged_since_written"] else ""
    return f"no. {why}{then}. When they were read, it had the SHA-256 {archive['sha256_when_read']}"


def _shown(value: Any) -> str:
    return "none" if value in ("", None) else _yes_no(value) or "" if isinstance(value, bool) else ", ".join(map(str, value)) if isinstance(value, (list, tuple)) else (
        str(value) if not isinstance(value, str) or re.fullmatch(r"[\w-]+", value, re.A) else quoted(value))


def _signature_rows(facts: dict, clock: Clock) -> list[str]:
    signed = facts["signatures"]
    if not signed:
        return ["  The PDFs weren't signed."]
    c = signed["certificate"]
    out = [_row("Certificate of", c["subject"], given=True), _row("Issued by", "itself. Nobody else confirms who this is" if c["self_issued"] else quoted(c["issuer"])),
           _row("SHA-256 of the certificate", c["certificate_sha256"]), _row("Valid", f"{when(c['valid_from'], clock)} to {when(c['valid_to'], clock)}"),
           "  A signature shows that the file wasn't changed after signing, and which certificate was used. Whether that identifies a person depends on who issued it.",
           f"  {describe.counted(len(signed['signed']), 'PDF')} signed:"]
    out += [f"    {quoted(s['path'])}, {when(s['time'], clock)}" for s in signed["signed"]]
    return out + [f"    Not signed: {quoted(s['path'])}: {s['reason']}" for s in signed["not_signed"]]


def _device_rows(facts: dict) -> list[str]:
    device = facts["device"]
    shown = [_row(label, f"{device[key]:,}" if isinstance(device[key], int) else device[key], given=key == "device_name") for key, label, _ in DEVICE_FIELDS if key in device]
    unknown = [label for key, label, _ in DEVICE_FIELDS if key not in device and key not in facts["device_withheld"]]
    withheld = [label for key, label, _ in DEVICE_FIELDS if key in facts["device_withheld"]]
    return [*shown, *(["  Left out by choice: " + ", ".join(withheld)] if withheld else []), *(["  Not known: " + ", ".join(unknown)] if unknown else [])]


def device(facts: dict, clock: Clock) -> str:
    read = facts["acquisition"]
    return page([
        "DEVICE INFORMATION", "What the phone said about itself when its messages were read. Nothing here was checked in another way."
        if read["method"] == "iphone_usb" else "The messages weren't read from a phone, so no phone was asked for these details.", "",
        _row("Read", when(read["finished"] or read["archive_created"], clock)), _row("How", METHODS.get(read["method"] or "")), "", *_device_rows(facts), ""])


def source_sums(facts: dict) -> str:
    """Only lines that sha256sum understands, so it can be used on the original files."""
    seen = dict.fromkeys((f["sha256"], f["name"]) for f in facts["sources"]["files"] if f["sha256"])
    return "".join(format_line(sha, name) for sha, name in seen)


# ---- how to check -------------------------------------------------------------------------------


def how_to_check(facts: dict) -> str:
    folder = html.escape(facts["export"]["folder"])
    source = ("<p>The files that were read from the phone or computer have hashes too, in <code>Evidence/Source files SHA256SUMS.txt</code>. If the "
              "originals still exist, for example in a phone backup, make their hashes in the same way and compare. A backup made later has "
              "different databases, because the phone keeps changing them.</p>") if facts["sources"]["recorded"] else (
              "<p>The hashes of the files that were read from the phone or computer aren't known, because an older version of Unbubble read them.</p>")
    signed = ("<p>The PDFs are signed. A PDF reader such as Adobe Acrobat shows whether a PDF changed after signing and which certificate was used. It may "
              "say that the signer isn't trusted. That is about who issued the certificate, not about a change in the file.</p>") if (
              facts["signatures"] and facts["signatures"]["signed"]) else ""
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>How to check these files</title>
<style>
:root {{ color-scheme: light dark }}
body {{ font: 17px/1.55 system-ui, sans-serif; max-width: 44rem; margin: 3rem auto; padding: 0 1.25rem }}
h1 {{ font-size: 1.9rem; line-height: 1.2 }} h2 {{ margin-top: 2.2rem; font-size: 1.25rem }}
pre {{ background: color-mix(in srgb, currentColor 8%, transparent); padding: .8rem 1rem; border-radius: .5rem; font-size: .85rem; white-space: pre-wrap; overflow-wrap: anywhere }}
pre, code {{ font-family: ui-monospace, Menlo, Consolas, monospace }}
code {{ font-size: .9em; overflow-wrap: anywhere }} li {{ margin: .35rem 0 }}
@media print {{ body {{ margin: 0; font-size: 11pt }} pre {{ border: 1px solid #999 }} }}
</style>
<h1>How to check these files</h1>
<p>This is about the export <b>{folder}</b>. When it was made, Unbubble worked out a SHA-256 hash of every file in it. A hash is a
number of 64 digits made from the content of a file. If one letter of the file changes, the hash is a different one.</p>
<p>The hashes are in <code>{SUMS}</code>. That list doesn't contain itself.</p>

<h2>First, check the list</h2>
<p>Somebody who changes a file can also change the list. So start with the hash of the list itself. It was shown when the export finished.
Compare it with the one that was noted then, or that was sent to you separately. If nobody kept it, a match below only shows that
the files and the list fit together.</p>

<h2>With Unbubble</h2>
<p>This finds changed, missing, added and renamed files. It also works on the ZIP, without unpacking it. It needs
Unbubble's command line, which comes with the source code. The installed Windows app doesn't have one.</p>
<p>Go to the export folder in Terminal, as described below for your computer. Then:</p>
<pre>unbubble verify . --expect THE-HASH-YOU-NOTED</pre>
<p>The dot stands for the folder you are in. For the ZIP, go to the folder it is in, and in place of the dot type the first letters of its
name and press Tab: that fills in the rest as your computer needs it.</p>

<h2>On a Mac or Linux, without Unbubble</h2>
<p>Open Terminal, type <code>cd</code> and a space, drag the export folder into the window and press Return. Then:</p>
<pre>shasum -a 256 {SUMS}
shasum -a 256 -c {SUMS} | grep -v ': OK$'</pre>
<p>The first line shows the hash of the list. The second names every file that is changed or missing, and nothing if there is none.</p>

<h2>On Windows, without Unbubble</h2>
<p>Open the export folder, right-click an empty place in it and choose “Open in Terminal”. Then:</p>
<pre>(Get-FileHash {SUMS}).Hash
Get-Content {SUMS} -Encoding utf8 | ForEach-Object {{
  $hash, $name = $_ -split '  ', 2
  if (-not (Test-Path -LiteralPath $name)) {{ "MISSING $name" }}
  elseif ((Get-FileHash -LiteralPath $name).Hash -ne $hash) {{ "CHANGED $name" }}
}}</pre>
<p>The first line shows the hash of the list. The rest names every file that is changed or missing, and nothing if there is none.</p>
<p>These two ways don't notice a file that was added. When it was made, the export had the files in the list,
{SUMS} and nothing else. Computers add files of their own when a folder is opened, such as <code>.DS_Store</code> or <code>Thumbs.db</code>.</p>

<h2>What a match shows</h2>
<ul>
<li>The file is, byte for byte, the one the list was made from.</li>
<li>If the hash of the list is the one noted when the export was made, none of the listed files has changed since then.</li>
</ul>
<h2>What it doesn't show</h2>
<ul>
<li>Who made the export, or when. The date and the names in it are what the computer and its user said.</li>
<li>That the messages are genuine. The export shows what the source held when it was read. Messages can have been deleted or changed before that.</li>
<li>That the export is complete. The log lists the filter that was used, and what was skipped or couldn't be read.</li>
<li>Who was holding the phone when a message was written.</li>
<li>That a court will accept it. That is for the court, and rules differ. Ask a lawyer.</li>
</ul>

<h2>The files it was made from</h2>
{source}
{signed}
<h2>Keep the folder as it is</h2>
<p>Opening files doesn't change them, but saving, renaming or adding one does, and also filling in the log or the draft declaration. Work on a copy.</p>
</html>
"""


# ---- the draft declaration ----------------------------------------------------------------------


def declaration(facts: dict, clock: Clock) -> str:
    read, export, given = facts["acquisition"], facts["export"], facts["given"]
    device = "; ".join(f"{label}: {facts['device'][key]}" for key, label, _ in DEVICE_FIELDS
                       if key in ("device_name", "model", "ios", "serial", "phone_number") and key in facts["device"])
    how = {"iphone_usb": "the messages were read from the phone, connected to a computer with a cable",
           "database_file": "the messages were read from a copy of a Messages database file. [Say where that file came from, who copied it and when.]",
           "screen_recording": "the messages were read by text recognition from a screen recording. [Say who made the recording, when, and that you compared the text with it.]"
           }.get(read["method"] or "", "the messages were read. [Say how.]")
    skipped = sum((facts["rows_read"] or {}).get("skipped", {}).values())
    left_out = ((f"{export['messages']:,} messages in {describe.counted(len(export['conversations']), 'conversation')} were chosen for the export, but not every "
                 f"format in it has all of them: {'; '.join(export['incomplete'])}. ") if export["incomplete"] else
                f"The export has {describe.counted(export['messages'], 'message')} in {describe.counted(len(export['conversations']), 'conversation')}. "
                + (f"A filter was used, which left out {export['messages_left_out']:,}. The filter was “{'; '.join(export['filter'])}”. [Say why these messages were chosen.] "
                   if export["filter"] else "No filter was used. ")
                + (f"{skipped:,} rows of the source were skipped, for the reasons in the log. " if skipped else "")
                + (f"{describe.counted(len(export['problems']), 'item')} couldn't be written or copied, as the log says. " if export["problems"] else ""))
    return _rtf([
        ("title", "DRAFT: declaration about exported messages"),
        ("box", "This is a template. A lawyer has to review and change it before anybody signs it. Software filled it in from the record of the export. It "
                "isn't legal advice, courts and countries have different rules, and nothing in it means that a court will accept these messages."),
        ("box", "Complete, confirm or delete every blank and everything in [brackets]. Sign only what you know yourself to be true. Save a copy outside the "
                "export folder and work on that, because a change to this file shows up when the folder is checked."),
        ("p", f"Court: {BLANK}"), ("p", f"Case or matter: {given['reference'] or BLANK}"),
        ("h", f"Declaration of {given['prepared_by'] or '[full name]'}"),
        ("n", f"My name is {given['prepared_by'] or BLANK}. My address is {BLANK}. I am [your part in this case, or your relation to the owner of the phone]."),
        ("n", "[Choose one: The phone described below is mine. / The phone described below belongs to [name], who allowed me to read it on [date]. / Other: describe.]"),
        ("n", f"The record of the export describes the phone like this: {device}. [I compared these details with the phone itself on [date].]"
              if device else "The record of the export has no details about the phone. [Describe it: model, number, serial number.]"),
        ("n", f"The record says that on {when(read['started'] or read['archive_created'], clock)} {how}{'' if how.endswith(']') else '.'} "
              f"This was done with Unbubble{' ' + read['app_version'] if read['app_version'] else ''}, a free open source program. "
              "[I did this myself. / [Name] did this, and I was present.] [Say where the phone was before and after.]"),
        ("n", f"The record says that on {when(export['started'], clock)} the export “{export['folder']}” was made from what had been read, with Unbubble "
              f"{export['app_version']}. [I did this myself. / [Name] did this.] Times in it are shown in the time zone {export['time_zone']}."),
        ("n", left_out.strip()),
        ("n", f"The export has a list of SHA-256 hashes of its files, {SUMS}. The SHA-256 of that list is [copy the 64 digits that were shown when the export "
              f"finished]: {BLANK}{BLANK[:24]}. [On [date] I checked the files against the list with [program], and the result was [result].]"),
        ("n", "[I compared the exported messages with the messages on the phone on [date], and found: [what you found].]"),
        ("n", "[I haven't changed any file of the export since it was made. / I made these changes: [describe].]"),
        ("n", "The export shows what the source held when it was read. I don't know [for example, whether messages had been deleted before, or who was "
              "using the phone when a message was written]."),
        ("p", "[For a lawyer in the United States: check whether Federal Rules of Evidence 901, 902(11), 902(13) and 902(14), or the rules of the state, "
              "matter here, whether a qualified person has to make this declaration, and the wording of 28 U.S.C. § 1746. Other countries have their own rules.]"),
        ("p", "[Add the closing words your court requires, such as a statement under penalty of perjury or a statement of truth.]"),
        ("p", f"Signature: {BLANK}"), ("p", f"Date and place: {BLANK}"),
    ])


def _rtf(paragraphs: list[tuple[str, str]]) -> str:
    """Rich text, which Word, Pages, TextEdit, WordPad and LibreOffice all open for editing."""
    def plain(text: str) -> str:
        out = []
        for c in text:
            if c in "\\{}":
                out.append("\\" + c)
            elif c == "\n":
                out.append("\\line ")
            elif c == "\t" or " " <= c < "\x7f":
                out.append(c)
            elif c >= "\x80":
                units = c.encode("utf-16-le", "replace")
                out += [f"\\u{int.from_bytes(units[i:i + 2], 'little', signed=True)}?" for i in range(0, len(units), 2)]
        return "".join(out)

    def with_brackets(text: str) -> str:
        """What still has to be decided is highlighted, nested brackets included."""
        out, depth = [], 0
        for piece in re.split(r"([\[\]])", text):
            if piece == "[":
                depth += 1
                out.append("{\\highlight1\\cb1 [" if depth == 1 else "[")
            elif piece == "]" and depth:
                depth -= 1
                out.append("]}" if depth == 0 else "]")
            else:
                out.append(plain(piece))
        return "".join(out) + "}" * (depth > 0)  # however many brackets stay open, they are in one group

    body, n = [], 0
    for style, text in ((style, visible(text)) for style, text in paragraphs):
        if style == "title":
            body.append(f"\\pard\\sa200\\b\\fs32 {plain(text)}\\b0\\fs22\\par")
        elif style == "h":
            body.append(f"\\pard\\sb200\\sa160\\b\\fs26 {with_brackets(text)}\\b0\\fs22\\par")
        elif style == "box":
            body.append(f"\\pard\\brdrl\\brdrs\\brdrw40\\brsp120\\li200\\sa140 {plain(text)}\\par")
        elif style == "n":
            n += 1
            body.append(f"\\pard\\fi-440\\li440\\tx440\\sa160 {n}.\\tab {with_brackets(text)}\\par")
        else:
            body.append(f"\\pard\\sa200 {with_brackets(text)}\\par")
    return ("{\\rtf1\\ansi\\ansicpg1252\\deff0{\\fonttbl{\\f0\\fswiss Arial;}}{\\colortbl;\\red255\\green240\\blue160;}\\f0\\fs22\n"
            + "\n".join(body) + "\n}\n")
