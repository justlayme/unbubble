"""`unbubble export` and the commands that look into an archive.

Results go to standard output and progress to standard error, so `--json` can be piped. Exit codes:

    0  done
    1  it failed
    2  an option isn't valid, or names something the archive doesn't have
    3  no message matches
    4  the export was saved, but some items couldn't be written (they are in Export report.txt)
    5  there is no such archive, or it was made by a newer version
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, NoReturn, Optional

from .describe import counted
from .query import QueryError
from .selection import ATTACHMENT_TYPES, NothingSelected, Selection, SelectionError
from .settings import OptionsError

OK, FAILED, BAD_OPTIONS, NOTHING, INCOMPLETE, NO_ARCHIVE = range(6)
COMMANDS = ("export", "conversations", "numbers", "search")

SEARCH_HELP = """search language:
  dinner friday          both words              "on friday"            exactly these words in a row
  dinner OR lunch        either word             din*                   words that begin like this
  dinner NOT friday      one without the other   dinner NEAR/5 friday   at most 5 words apart
  (a OR b) AND c         grouping                ^hello                 at the start of the message
  Capitals, accents and punctuation don't matter. Chinese, Japanese, Korean and Thai words are found
  inside a line of text."""


class _Parser(argparse.ArgumentParser):
    """Reports a mistake as JSON too, when that was asked for."""

    as_json = False

    def error(self, message: str) -> NoReturn:
        if self.as_json:
            _fail(True, "bad_options", message, BAD_OPTIONS)
        super().error(message)


def _fail(as_json: bool, code: str, message: str, status: int, where: str = "") -> NoReturn:
    if as_json:
        print(json.dumps({"error": {"code": code, "message": message, "where": where}}))
    else:
        print(f"{where}: {message}" if where else message, file=sys.stderr)
    raise SystemExit(status)


def add_commands(sub: Any) -> None:
    def command(name: str, help: str, **kw: Any) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help, description=help, formatter_class=argparse.RawDescriptionHelpFormatter, **kw)
        p.add_argument("archive", help="the archive's id, from `unbubble list`")
        p.add_argument("--json", action="store_true", help="print the result as JSON")
        return p

    p = command("export", "Save messages in a new folder.",
                epilog="settings of the formats (--set NAME=VALUE):\n" + _settings_help() + "\n\n" + SEARCH_HELP + "\n\nexit codes:\n"
                + (__doc__ or "").partition("Exit codes:")[2].strip("\n"))
    p.add_argument("--formats", metavar="A,B", help="what to write (default: html,pdf,json,csv)")
    p.add_argument("--out", metavar="DIR", help="where the new folder goes (default: Unbubble Exports in your documents)")
    p.add_argument("--options", metavar="FILE", help="a JSON file with export options, as printed by --dry-run --json. Other options replace what it says")
    p.add_argument("--no-attachments", action="store_true", help="leave the original photos and files out")
    p.add_argument("--clock", type=int, choices=(12, 24), help="12 or 24 hour clock (default: 12)")
    p.add_argument("--set", metavar="FORMAT.NAME=VALUE", action="append", default=[], help="a setting of one format, e.g. pdf.page_size=a4")
    p.add_argument("--dry-run", action="store_true", help="only say what would be saved")
    _add_filters(p)
    p.add_argument("--search", metavar="QUERY", help="only messages this search finds")

    p = command("search", "Find messages.", epilog=SEARCH_HELP)
    p.add_argument("search", metavar="query", nargs="?", help="what to search for; leave it out to list what the filters let through")
    _add_filters(p)
    p.add_argument("--sort", choices=("newest", "oldest"), default="newest")
    p.add_argument("--limit", type=int, default=50, help="results on a page, at most 500 (default: 50)")
    p.add_argument("--after", metavar="CURSOR", help="the page after this one: the `next` of the page before")

    p = command("conversations", "List the conversations.")
    p.add_argument("text", nargs="?", default="", help="only those with this in the title, or in a name or address of somebody who is or was in it")
    p.add_argument("--sort", choices=("recent", "oldest", "name", "messages"), default="recent")
    p.add_argument("--kind", choices=("group", "one_to_one"))
    p.add_argument("--service", help="iMessage, SMS or RCS")
    p.add_argument("--with-attachments", action="store_true")
    p.add_argument("--counts", action="store_true", help="also count each person's messages")

    command("numbers", "List every phone number and address with messages.")


def _add_filters(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("which messages (everything given has to match; repeat an option for more than one)")
    g.add_argument("--conversation", metavar="ID|TITLE", action="append", help="only this conversation")
    g.add_argument("--from", dest="start", metavar="DATE", help="from this day or time on: 2024-03-01 or 2024-03-01T09:30")
    g.add_argument("--to", dest="end", metavar="DATE", help="up to and including this day, minute or second")
    g.add_argument("--time-zone", metavar="ZONE", help="for the dates and every time shown, e.g. Europe/London (default: this computer's)")
    g.add_argument("--person", metavar="ID|NAME|NUMBER", action="append", help='only messages sent by this person; "me" is you')
    g.add_argument("--with", dest="attachments", metavar="TYPE", action="append", choices=("any", *ATTACHMENT_TYPES),
                   help=f"only messages with an attachment of this type: any, {', '.join(ATTACHMENT_TYPES)}")
    g.add_argument("--line", metavar="NUMBER", action="append", help="only messages sent from or received on this number or address of yours")
    g.add_argument("--service", metavar="NAME", action="append", help="only iMessage, SMS or RCS")
    g.add_argument("--message", metavar="ID", type=int, action="append", help="only this message")
    g.add_argument("--search-in", metavar="PLACE", action="append", choices=("text", "subject", "event", "earlier", "files"),
                   help="where to search: text, subject, event, earlier (wordings before an edit), files (default: all)")


def _settings_help() -> str:
    from .exporters.registry import exporters

    lines = []
    for x in exporters().values():
        for s in x.settings.describe() if x.available else ():
            allowed = f" ({', '.join(map(str, s['choices']))})" if s["choices"] else " (true, false)" if s["type"] == "bool" else ""
            default = ",".join(map(str, s["default"])) if isinstance(s["default"], list) else s["default"]
            default = str(default).lower() if isinstance(default, bool) else default
            lines.append(f"  {x.name}.{s['name']}{allowed}\n      {s['help']}. Default: {default if default not in (None, '') else 'none'}")
    return "\n".join(lines)


def run(args: argparse.Namespace) -> int:
    from .archive import Archive, ArchiveTooNew

    as_json = args.json
    try:
        archive = Archive(args.archive)
        archive.con  # noqa: B018 - opening checks the version
    except ArchiveTooNew as e:
        _fail(as_json, "archive_too_new", str(e), NO_ARCHIVE)
    except (FileNotFoundError, ValueError) as e:
        _fail(as_json, "not_found", str(e), NO_ARCHIVE)
    try:
        return {"export": _export, "search": _search, "conversations": _conversations, "numbers": _numbers}[args.cmd](archive, args)
    except NothingSelected as e:
        _fail(as_json, "nothing_selected", e.message, NOTHING)
    except OptionsError as e:
        _fail(as_json, "bad_query" if isinstance(e, QueryError) else "bad_selection" if isinstance(e, SelectionError) else "bad_options", e.message, BAD_OPTIONS, e.where)
    except Exception as e:
        _fail(as_json, "failed", f"{type(e).__name__}: {e}", FAILED)
    finally:
        archive.close()


# ---- from words to options ----------------------------------------------------------------------


def _conversation(archive: Any, text: str) -> int:
    threads = archive.threads()
    if text.isdecimal() and int(text) in {t["id"] for t in threads}:
        return int(text)
    found = [t for t in threads if t["title"].casefold() == text.casefold()] or archive.threads(text)
    return _only(found, text, "conversation", lambda t: f"{t['id']}  {t['title']}")


def _person(archive: Any, text: str) -> int | str:
    from .util import address_key

    if text.casefold() == "me":
        return "me"
    people = list(archive.people().values())
    if text.isdecimal() and int(text) in {p["id"] for p in people}:
        return int(text)
    found = [p for p in people if p["name"].casefold() == text.casefold() or address_key(text) in map(address_key, p["addresses"])]
    return _only(found or [p for p in people if text.casefold() in p["name"].casefold()], text, "person",
                 lambda p: f"{p['id']}  {p['name']} ({', '.join(p['addresses'])})")


def _only(found: list[dict], text: str, what: str, show: Any) -> int:
    """A name can stand for one thing only: guessing would save somebody else's messages."""
    if len(found) == 1:
        return found[0]["id"]
    if not found:
        raise SelectionError(f"there is no {what} {text!r} in this archive", what)
    listed = "".join(f"\n  {show(x)}" for x in found[:20])
    raise SelectionError(f"{text!r} can be {len(found)} different ones. Use the id:{listed}", what)


def _selection(archive: Any, args: argparse.Namespace, base: Optional[dict] = None) -> Selection:
    given = {
        "threads": [_conversation(archive, x) for x in args.conversation] if args.conversation else None,
        "people": [_person(archive, x) for x in args.person] if args.person else None,
        "start": args.start, "end": args.end, "attachments": args.attachments, "lines": args.line, "services": args.service,
        "messages": args.message, "search": args.search, "search_in": args.search_in,
    }
    if base is not None and not isinstance(base, dict):
        raise SelectionError(f"must be a group of settings, not {base!r}", "selection")
    return Selection.from_dict({**(base or {}), **{k: v for k, v in given.items() if v is not None}})


def _export_options(archive: Any, args: argparse.Namespace) -> Any:
    from .exporters.registry import exporters
    from .options import ExportOptions

    data: dict = {"formats": ["html", "pdf", "json", "csv"]}
    if args.options:
        try:
            saved = json.loads(Path(args.options).expanduser().read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            raise OptionsError(f"can't read {args.options}: {e}", "--options") from e
        if not isinstance(saved, dict):
            raise OptionsError("the file has to hold one group of options", "--options")
        data.update(saved)
    if args.formats is not None:
        data["formats"] = [f.strip() for f in args.formats.split(",") if f.strip()]
    if args.no_attachments:
        data["include_attachments"] = False
    if args.clock:
        data["clock"] = args.clock
    if args.time_zone:
        data["time_zone"] = args.time_zone
    data["selection"] = _selection(archive, args, data.get("selection"))
    blocks = data.get("settings", {})
    if args.set and isinstance(blocks, dict):
        blocks = {k: dict(v) if isinstance(v, dict) else v for k, v in blocks.items()}
        for item in args.set:
            name, equals, value = item.partition("=")
            exporter, dot, setting = name.strip().partition(".")
            if not equals or not dot:
                raise OptionsError(f"write it as FORMAT.NAME=VALUE, for example pdf.page_size=a4, not {item!r}", "--set")
            if exporter not in exporters():
                raise OptionsError(f"{exporter!r} isn't a format", "--set")
            try:
                blocks.setdefault(exporter, {})[setting] = exporters()[exporter].settings.read_text(setting, value)
            except OptionsError as e:
                raise e.inside(f"settings.{exporter}") from None
        data["settings"] = blocks
    return ExportOptions.from_dict(data)


# ---- the commands -------------------------------------------------------------------------------


def _progress(args: argparse.Namespace) -> Any:
    if args.json or not sys.stderr or not sys.stderr.isatty():
        return lambda f, msg: None
    return lambda f, msg: print(f"\r{int(f * 100):3d}%  {msg[:70]:<70}", end="", file=sys.stderr)


def _export(archive: Any, args: argparse.Namespace) -> int:
    from .exporters import export, plan
    from .util import default_export_dir

    options = _export_options(archive, args)
    if args.dry_run:
        found = plan(archive, options)
        if args.json:
            print(json.dumps({"dry_run": True, **found, "options": options.to_dict(secrets=False)}))
        else:
            _print_plan(found)
        return OK if found["messages"] else NOTHING
    progress = _progress(args)
    result = export(archive, Path(args.out).expanduser() if args.out else default_export_dir(), options, progress)
    if args.json:
        print(json.dumps({"path": str(result.root), "conversations": result.threads, "messages": result.messages, "left_out": result.left_out,
                          "problems": result.problem_dicts(), "limits": [p.__dict__ for p in result.limits],
                          "options": options.to_dict(secrets=False)}))
    else:
        progress(1.0, "Done")
        print(f"{chr(10) if sys.stderr and sys.stderr.isatty() else ''}Saved {counted(result.messages, 'message')} in {counted(result.threads, 'conversation')} to {result.root}")
        if result.left_out:
            print(f"The filter left out {counted(result.left_out, 'message')}")
        if result.problems:
            print(f"{counted(len(result.problems), 'problem')}, listed in {result.root / 'Export report.txt'}")
    return INCOMPLETE if result.problems else OK


def _print_plan(found: dict) -> None:
    files = found["attachments"]
    print(f"This would save {counted(found['messages'], 'message')} in {counted(found['conversations'], 'conversation')} as {', '.join(found['formats'])}")
    print(f"Left out by the filter: {counted(found['left_out'], 'message')}"
          + (f" ({found['undated_left_out']:,} of them have no date stored)" if found["undated_left_out"] else ""))
    print(f"Attachments: {counted(files['on_device'], 'file')}, {files['bytes'] / 1e6:,.1f} MB"
          + ("" if files["included"] else ", left out by choice") + (f"; {files['missing']:,} more aren't on this device" if files["missing"] else ""))
    print(f"Time zone: {found['time_zone']}")
    for line in found["filter"] or ["No filter: every message in the archive"]:
        print(f"  {line}")
    for t in found["threads"]:
        print(f"{t['message_count']:>9,}  {t['title']}" + (f"  ({t['left_out']:,} left out)" if t["left_out"] else ""))
    print("Nothing was written.")


def _clock(args: argparse.Namespace) -> Any:
    from .clock import Clock, computer_zone, zone_name

    return Clock(zone_name(args.time_zone) if getattr(args, "time_zone", None) else computer_zone())


def _search(archive: Any, args: argparse.Namespace) -> int:
    clock = _clock(args)
    after = None
    if args.after:
        ts, _, mid = args.after.partition(",")
        try:
            after = (int(ts), int(mid))
        except ValueError:
            raise OptionsError(f"isn't a page: {args.after!r}. Use the `next` of the page before", "--after") from None
    if not 1 <= args.limit <= 500:
        raise OptionsError("must be 1 to 500", "--limit")
    page = archive.find(_selection(archive, args), clock, sort=args.sort, limit=args.limit, after=after)
    if args.json:
        print(json.dumps({**page, "time_zone": clock.zone_name}))
        return OK if page["total"] else NOTHING
    print(counted(page["total"], "message") + (f" for {page['understood_as']}" if page["understood_as"] else "") + f", times in {clock.zone_name}")
    for h in page["hits"]:
        text = h["snippet"].replace("\u0002", "[").replace("\u0003", "]") or (counted(h["attachments"], "attachment") if h["attachments"] else "")
        where = f" (in {', '.join(h['found_in'])})" if h["found_in"] and h["found_in"] != ["text"] else ""
        print(f"{h['id']:>8}  {clock.stamp(h['ts'])}  {h['thread_title']}  {h['sender']}: {text}{where}")
    if page["next"]:
        print(f"More: --after={page['next'][0]},{page['next'][1]}")
    return OK if page["total"] else NOTHING


def _conversations(archive: Any, args: argparse.Namespace) -> int:
    threads = archive.threads(args.text, sort=args.sort, kind=args.kind, service=args.service, with_attachments=args.with_attachments)
    if args.counts:
        threads = [{**t, "counts": archive.counts(t["id"])} for t in threads]
    if args.json:
        print(json.dumps(threads))
        return OK if threads else NOTHING
    clock = _clock(args)
    for t in threads:
        dates = " to ".join(clock.iso(x)[:10] for x in (t["first_ts"], t["last_ts"]) if clock.iso(x))
        print(f"{t['id']:>6}  {t['message_count']:>9,}  {dates:<24}  {t['title']}")
        if args.counts:
            c = t["counts"]
            rows = [("You", c["you"]), *((p["name"], p["messages"]) for p in c["people"]), ("Unknown sender", c["unknown_sender"]),
                    ("Conversation updates", c["updates"]), ("Not sent", c["not_sent"])]
            for name, n in rows:
                if n:
                    print(f"        {n:>9,}  {name}")
    return OK if threads else NOTHING


def _numbers(archive: Any, args: argparse.Namespace) -> int:
    numbers = archive.numbers()
    if args.json:
        print(json.dumps(numbers))
        return OK if numbers else NOTHING
    clock = _clock(args)
    print(f"{'from':>9}  {'to':>9}  {'first and last':<24}  number or address")
    for n in numbers:
        dates = " to ".join(clock.iso(x)[:10] for x in (n["first_ts"], n["last_ts"]) if clock.iso(x))
        address = n["address"] or "one of " + ", ".join(n["possible_addresses"] or ["unknown"])
        print(f"{n['received']:>9,}  {n['sent']:>9,}  {dates:<24}  {address}" + (f"  {n['name']}" if n["name"] != address else ""))
    return OK if numbers else NOTHING
