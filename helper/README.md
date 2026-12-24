# Unbubble helper source

For the free iPhone-only iMessage exporter, use the [Unbubble iPhone app](https://apps.apple.com/us/app/unbubble-imessage-exporter/id6829522001) and the [official export guide](https://thegreymirror.com/grey-mirror/unbubble). Export PDF or CSV directly on your iPhone, with no Mac or PC required, subscription, account or paid export unlock.

This directory contains the separate legacy helper implementation for developers maintaining existing integrations. It is not a requirement for the iPhone app. See the [main project README](https://github.com/justlayme/unbubble#readme) for the current product and [iPhone source](https://github.com/justlayme/unbubble/tree/main/ios) for app development.

Licensed GPL-3.0-or-later.

## Archives and exports

`normalize.py` turns an Apple Messages database into an archive (`archive.db`). Its layout has a version, `ARCHIVE_FORMAT`, stored as the database's `user_version` and as `format_version` in `manifest.json`. Older archives keep opening: whatever they never recorded reads as `null`, which means unknown. An archive from a newer version is refused instead of being read wrongly.

Every row of the source `message` table becomes a message, a reaction, or a counted skip with a reason (`meta.accounting`). Each export writes these counts, and anything it couldn't write, to `Export report.txt`.

In the CSV files, a cell that a spreadsheet would run as a formula (it starts with `=`, `+`, `-` or `@`) has an apostrophe in front, phone numbers included. The JSON files hold the text unchanged, with `raw_text` exactly as Messages stored it.

What an export says about a message comes from what Messages stored, and a code the app doesn't know gives a neutral line with that code, never a guess. `send_state` marks messages of yours that may not have gone out: `failed`, `failed_but_delivered`, `scheduled` (Send Later, not sent when the messages were read) or `unconfirmed` (Messages hasn't marked it as sent, which is common for old messages that did go out). `sent_to` is the address you used, and `edited_ts` the time of an edit, also when no earlier wording is stored.

Web pages, SVG images and similar files that somebody sent are saved with `.txt` added to their names. A browser would run them, and from the export folder they could read the exported messages.

The PDF puts Hebrew and Arabic in reading order and joins Arabic letters. Writing that needs more shaping (Devanagari and related scripts, Khmer, Burmese, Syriac and others) is drawn letter by letter. The first page and `Export report.txt` say so, and also count characters no font on the computer could draw.

## Choosing what to export

`options.py` has `ExportOptions`: formats, `selection`, attachments, time zone, 12 or 24 hour clock, and a block of settings for each format. The app, the command line and the exporters all use it. It is checked when it is made, and a name or value it doesn't know is an error, never ignored. The time zone is this computer's unless another is chosen, and every export names it.

`selection.py` has the filter. Everything given has to match, and an item of a list is enough for that list:

| Field | Keeps |
| --- | --- |
| `threads` | these conversations (left out: all of them; an empty list is an error) |
| `start`, `end` | from the first through the last day, minute or second given, both included, in the chosen time zone. Messages without a stored date are left out, and counted |
| `people` | messages sent by these people (ids) or by `"me"` |
| `attachments` | messages with `"any"` attachment, or a `photo`, `video`, `audio`, `document`, `contact`, `location`, `sticker` or `other` |
| `lines` | messages sent from or received on these numbers or addresses of yours |
| `services` | iMessage, SMS or RCS |
| `messages` | these messages, by id |
| `search`, `search_in` | what a search finds |

Exporters read a `SelectedArchive`, which holds nothing else, so a format can't forget the filter. Every format and `Export report.txt` name the filter and how many messages it left out, and a conversation that isn't whole says that it is an excerpt. A reply to a message that was left out says so and doesn't quote it. Reactions and edits stay with their message, also when they came later than the dates chosen.

## Search

    dinner friday          both words              "on friday"            exactly these words in a row
    dinner OR lunch        either word             din*                   words that begin like this
    dinner NOT friday      one without the other   dinner NEAR/5 friday   at most 5 words apart
    (a OR b) AND c         grouping                ^hello                 at the start of the message

Operators are in capitals. Capitals, accents and punctuation in the words don't matter. Text in scripts without spaces (Chinese, Japanese, Thai and others) and Korean is searched by character, so a word is found inside a line. The search covers text, subject lines, conversation updates, the wordings before an edit, and names of attachments. `archive.find` gives the total and pages that stay in place.

The index is a file of its own next to the archive, `search-<build>-<version>.db`, made by `search_index.py`. An archive from an older version gets one when it is opened, and `archive.db` isn't changed. The index can be deleted at any time; it is made again.

## Evidence record

The format `evidence` runs after the others and describes the finished files. Choose it together with at least one of them:

    unbubble export <archive> --formats pdf,csv,evidence --set evidence.reference="24-CV-118"

| File | What it has |
| --- | --- |
| `SHA256SUMS.txt` | the SHA-256 of every other file in the export, as `sha256sum -c` and `shasum -c` read it |
| `How to check these files.html` | how to check on Mac, Linux and Windows, and what a match shows and doesn't show |
| `Evidence/Acquisition and export log.txt` | times with zone, versions, computer, options, filter, counts, skipped rows and problems. Who did it is left to fill in |
| `Evidence/Device information.txt` | model, iOS version, serial number and the like, as far as the phone said |
| `Evidence/Source files SHA256SUMS.txt` | the SHA-256 of the files that were read |
| `Evidence/Declaration (draft for a lawyer).rtf` | a template with blanks. It has to be reviewed by a lawyer |
| `Evidence/manifest.json` | all of this for machines |
| `<export>.zip`, `<export>.zip.sha256` | next to the folder: the whole export as one file, with its hash |

The hash of `SHA256SUMS.txt` is shown at the end. Noted somewhere else, it stands for all the others. Without that, a match only shows that the files and the list fit together. Nothing in the record says that an export is certified or that a court will accept it, and nothing should.

`provenance.py` hashes the sources while the messages are read and stores the result in the archive (tables `sources` and `acquisition`). A database is copied, hashed while it is copied, and read from that copy. If another program keeps writing to it, SQLite makes the copy and the hash of the file is recorded as unknown. Hashes of photos of an iPhone that was read before are used again if size and date are the same, and keep the date on which they were made. Archives from older versions have none of this, and the record says that it isn't known.

Serial number, UDID, phone number and similar details appear only in the evidence files. `personal_details=false` leaves them out there too. They aren't in `archive.summary`, so a connected page doesn't get them.

    unbubble verify <export folder | ZIP> [--expect <the hash you noted>] [--json]

finds changed, missing, added and renamed files (`record.py`), and also a list that disagrees with `manifest.json`. Files such as `.DS_Store` are named, but aren't counted as a difference. The app has the same as `export.verify`.

To sign the PDFs, set `evidence.sign_certificate` to a `.p12` or `.pfx` file of yours. The password is asked for, or read from `UNBUBBLE_EVIDENCE_SIGN_PASSWORD`. It isn't accepted on the command line or in an options file, and is never saved. `signing.py` uses pyHanko and nothing is sent over the internet, so there is no trusted timestamp. PDFs that somebody sent as attachments aren't signed.

## Adding a format

Put a module in `exporters/` that calls `register`. `exporters/registry.py` explains the rest. No list has to be edited.

## Command line

    unbubble list
    unbubble conversations <archive> [text] [--sort name] [--counts]
    unbubble numbers <archive>
    unbubble search <archive> 'dinner NEAR/5 friday' --from 2024-01-01
    unbubble export <archive> --formats pdf,csv --conversation "Trip" --person me --to 2024-06-30 --time-zone Europe/London --dry-run

`unbubble export --help` lists every filter and every setting. `conversations`, `numbers`, `search`, `export` and `verify` take `--json`. `--dry-run` prints the counts and writes nothing; with `--json` it also prints the options, which `--options FILE` reads back.

| Exit code | Meaning |
| --- | --- |
| 0 | done |
| 1 | it failed |
| 2 | an option isn't valid, or names something the archive doesn't have |
| 3 | no message matches |
| 4 | saved, but some items couldn't be written; they are in `Export report.txt` |
| 5 | there is no such archive, or a newer version made it. For `verify`: there is no list of hashes there |
| 6 | `verify` found a difference |

The Windows app is built without a console, so its `.exe` shows no output; run the commands from the source there.
