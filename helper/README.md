# Unbubble helper source

For the free iPhone-only iMessage exporter, use the [Unbubble iPhone app](https://apps.apple.com/us/app/unbubble-imessage-exporter/id6829522001) and the [official export guide](https://thegreymirror.com/grey-mirror/unbubble). Export PDF or CSV directly on your iPhone, with no Mac or PC required, subscription, account or paid export unlock.

This directory contains the separate legacy helper implementation for developers maintaining existing integrations. It is not a requirement for the iPhone app. See the [main project README](https://github.com/justlayme/unbubble#readme) for the current product and [iPhone source](https://github.com/justlayme/unbubble/tree/main/ios) for app development.

Licensed GPL-3.0-or-later.

## Archives and exports

`normalize.py` turns an Apple Messages database into an archive (`archive.db`). Its layout has a version, `ARCHIVE_FORMAT`, stored as the database's `user_version` and as `format_version` in `manifest.json`. Older archives keep opening: whatever they never recorded reads as `null`, which means unknown. An archive from a newer version is refused instead of being read wrongly. Unbubble 1.2 and earlier don't have that check: after going back to one, it shows scheduled and failed messages as sent, as it does with those that it reads itself.

Every row of the source `message` table becomes a message, a reaction, or a counted skip with a reason (`meta.accounting`). Each export writes these counts, and anything it couldn't write, to `Export report.txt`.

In the CSV files, a cell that a spreadsheet would run as a formula (it starts with `=`, `+`, `-` or `@`) has an apostrophe in front, phone numbers included. The JSON files hold the text unchanged, with `raw_text` exactly as Messages stored it.

What an export says about a message comes from what Messages stored, and a code the app doesn't know gives a neutral line with that code, never a guess. `send_state` marks messages of yours that may not have gone out: `failed`, `failed_but_delivered`, `scheduled` (Send Later, not sent when the messages were read) or `unconfirmed` (Messages hasn't marked it as sent, which is common for old messages that did go out). `sent_to` is the address you used, and `edited_ts` the time of an edit, also when no earlier wording is stored.

Web pages, SVG images and similar files that somebody sent are saved with `.txt` added to their names. A browser would run them, and from the export folder they could read the exported messages.

The PDF puts Hebrew and Arabic in reading order and joins Arabic letters. Writing that needs more shaping (Devanagari and related scripts, Khmer, Burmese, Syriac and others) is drawn letter by letter. The first page and `Export report.txt` say so, and also count characters no font on the computer could draw.

### PDFs for court and for records

`--set pdf.preset=court` gives a numbered transcript in black and white: a cover page (participants with their numbers, counts, period, device, source, time zone, filter), and on every message the full name, the number or address, and the date and time with seconds and distance from UTC. Every setting can be changed on top of it:

    unbubble export <archive> --formats pdf,csv --set pdf.preset=court --set pdf.exhibit="Exhibit A" --set pdf.bates=true --set pdf.bates_prefix=SMITH-

- **Message numbers** are the `message_id` of the CSV and the `id` of the JSON. A filter or a split never changes them.
- **Bates numbers** run through all files of an export. `PDF/Index of PDF files.csv` lists which numbers, conversations and messages each file has. It is also written when files are split.
- **Several files** come from `by_month`, `max_pages` or `max_mb` (1 MB is 1,000,000 bytes), and go into a folder with the name of the conversation. `files=combined` puts all conversations in one PDF, with a list of them at the front.
- **Photos** are in their place, `large`, in an `appendix` with the number of their message, or left out (`none`).
- What a setting leaves out is counted on the first page. A PDF from Unbubble is a readable copy. It isn't a certified one, and Unbubble makes no claim that a court will accept it.

`exporters/pdf.py` has the settings and what is said, `pdf_layout.py` the pieces of a page, `pdf_text.py` the fonts, and `pdf_file.py` writes each page to the disk as soon as it is full, so that long conversations need no more memory than short ones.

## What an export is for

`PURPOSES` in `options.py` holds the four starting points that the app shows as cards and the command line knows as `--for`:

| `--for` | In the app | Writes |
| --- | --- | --- |
| `court` | For court | PDF with the `court` preset, attachments with an index, evidence record |
| `keep` | Keep a copy | browsable archive, PDF |
| `spreadsheet` | For a spreadsheet | Excel workbook |
| `ediscovery` | For e-discovery | RSMF, evidence record |

    unbubble export <archive> --for court --set pdf.exhibit="Exhibit A"

Other options add to a purpose or replace what it says. All formats share the filter, the time zone sentence (`describe.time_zone`), and the number of a message (`describe.MESSAGE_NUMBERS`): `No.` in documents, `message_id` in tables, `id` in the JSON.

When a format lacks some of the messages that were chosen, the result, `Export report.txt` and the evidence record say how many it has (`ExportContext.incomplete`).

An export that is stopped removes its folder. One that fails as a whole, such as on a full disk, is renamed to end in `(not complete)`, and the error says where it is.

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

## Documents

Each format has its own settings, shown by `unbubble export --help` and set with `--set`, for example `--set rsmf.split=week`.

**Excel** (`xlsx`): one workbook, with all messages on one sheet or a sheet for each conversation (`sheets`), or a workbook for each conversation (`files`). It has a summary, conversations, attachments with links to the saved files, and numbers. Times are real dates in the export's time zone, with the difference from UTC and the UTC time in columns of their own. Text is never a formula. A text longer than a cell can hold (32,767 characters or 253 line breaks) goes on in the next rows, and a sheet that is full (1,048,576 rows) goes on in another. `pictures` puts small pictures of the photos on the sheet of attachments. Line breaks become the one kind Excel has; the JSON has them as stored.

**Plain text** (`txt`): `files` and `fields` choose the files and what to write about each message; the file names what was left out. What somebody wrote is always set in by four spaces, so a message can't look like another message or like a remark of Unbubble's.

**CSV** (`csv`): `delimiter`, `header`, `columns` (in the order given), `files`, `quote_all`. Every cell with a comma, semicolon, tab or line break is quoted, whichever separator the file uses. An apostrophe is put before text that a spreadsheet could take for a formula, also after a separator inside a cell, because a spreadsheet that splits on another one would make a cell of what follows. `about.csv` counts the cells this changed; the JSON has every text as stored. `unsent_utc` and `reactions_utc` have the times of those, where Messages kept them.

**Attachments** (`attachments`): the files in a folder for each conversation, with date (24 hour clock, in the export's time zone) and sender in front of the names, and `Attachments index.csv` with the message, times, sender, type, size, SHA-256 and, for a file that isn't there, the reason. Other formats in the same export link to the same files. The index follows the CSV settings. A file in two conversations is saved once and listed in both.

**RSMF** (`rsmf`): Relativity's short message format 2.0, a file for each conversation and day (or week, month, or the whole). Days follow the export's time zone, times are in UTC. A file has at most 10,000 messages and 140 MB of attachments, then a second part begins. What to know when loading it:

- Reactions, edits with earlier wordings, replies, and delivered and read marks are in the fields the format has for them. In a group Messages doesn't store who a mark is from, so there it is a custom value that names nobody. Times of reactions are custom values too, because the format has no place for them.
- A reply has a `parent` only when the message it answers is in the same file. Otherwise its id and text are custom values.
- "Left the conversation" is a `leave` event. Other updates, such as a new name or somebody being added, are of the type `unknown`, because the archive holds who was added only as text.
- An unsent message is marked `deleted`. A body in square brackets was written by Unbubble, and the event says so.
- The owner of the messages is called what `custodian` says, or "Owner of the messages". An e-mail needs addresses, so phone numbers appear in From and To as `+1555...@phone.invalid`, an ending that can't exist on the internet.
- `rsmf_check.py` checks each manifest before it is written, by [Relativity's public description](https://help.relativity.com/RelativityOne/Content/System_Guides/Relativity_Short_Message_Format/Relativity_short_message_format.htm). The files haven't been run through Relativity's own validator or loaded into a review system, so test a sample first.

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

finds changed, missing, added and renamed files (`record.py`), and also a list that disagrees with `manifest.json`. Files that computers add by themselves, such as `.DS_Store` and the `._` files of a Mac, are named, but aren't counted as a difference. `Verification.headline` is the result in a sentence; show that and `about_hash`, not words of your own. `fits` says whether the noted hash is the one of the list, of the ZIP, or of neither. A ZIP is hashed and read through one open file, and there is no result when it was changed or replaced meanwhile. The app has the same as `export.verify`.

A **screen recording** is read by text recognition, and people correct it. Every export says so, says how many messages were corrected, confirmed or removed by hand, and shows with each corrected message what was read first. `recording.json`, in the folder of the archive, keeps both, and the hash of the archive as it was first read stays in the evidence record.

To sign the PDFs, set `evidence.sign_certificate` to a `.p12` or `.pfx` file of yours. The password is asked for, or read from `UNBUBBLE_EVIDENCE_SIGN_PASSWORD`. It isn't accepted on the command line or in an options file, and is never saved. `signing.py` uses pyHanko and nothing is sent over the internet, so there is no trusted timestamp. PDFs that somebody sent as attachments aren't signed.

## The app's screens

The interface is in `../web`. `cd web && npm run build:app` builds it into `unbubble/ui`, which isn't committed. It asks the helper for everything it shows (`rpc.py`; the types are in `web/src/connect/protocol.ts`):

| Method | For |
| --- | --- |
| `hello` | `features` has `export-options` when the methods below exist. Without it the page shows its older, simple dialog. `last-export` and `verify-cancel` stand for `export.acknowledge` and `export.verify_cancel`, `ended-exports` for the list of that name |
| `archive.find`, `archive.facets`, `archive.counts` | search and filters |
| `export.formats` | the purposes, formats, and every setting with its type, choices, limits and default |
| `export.preview` | what an export would save, counted, or an error with `where` it is |
| `export.preview_pages` | the first pages of the PDF, from the code that writes it (`preview_pdf`). Totals that are only known at the end show as "…" |
| `export.start`, `job.cancel` | `export.progress`, then `export.saved`, `export.failed` or `export.cancelled`. The last comes when the files are gone, and `export.failed` instead when some of them can't be deleted: it says which. Asking twice does nothing more, and an export that was complete before it heard of it is reported as saved |
| `export.acknowledge` | somebody has seen how the export with this `export_id` ended. Until then `hello` has it in `ended_exports`, oldest first, for a page that was closed meanwhile or while another page started the next. `last_export` is the newest of them |
| `export.check_folder`, `export.choose_folder`, `export.choose_file` | whether a folder syncs to a cloud, the free space, and the system's own choosers |
| `export.verify`, `export.verify_cancel` | checks an export against its evidence record |

- `web/src/exportCopy.ts` has the words for every setting. A test fails when a new setting has none.
- `web/src/exportChoices.ts` keeps only what differs from the purpose, and remembers it in the browser. Case details, dates, people and chosen messages are never remembered.
- Errors have a code that `web/src/copy.ts` explains: `bad_destination` (the folder can't be used, found out before the export starts), `archive_in_use` (it is being exported, so it can't be deleted), `archive_too_new`, `archive_damaged`.
- Each thread has its own connection to an archive (`Archive.con`). With a shared one, two requests at once could block each other for ever.
- A site that embeds the interface needs `frame-src blob:` in its own Content-Security-Policy for the PDF preview.

To see it with made-up messages:

    python tests/make_fixture.py /tmp/fixture 2000 --edge-cases
    GM_MOCK_DEVICE=1 GM_MOCK_FIXTURE=/tmp/fixture GM_DATA_DIR=/tmp/data python -m unbubble serve

## Adding a format

Put a module in `exporters/` that calls `register`. `exporters/registry.py` explains the rest. No list has to be edited, except the words for its settings in `web/src/exportCopy.ts`.

## Command line

    unbubble list
    unbubble conversations <archive> [text] [--sort name] [--counts]
    unbubble numbers <archive>
    unbubble search <archive> 'dinner NEAR/5 friday' --from 2024-01-01
    unbubble export <archive> --formats pdf,csv --conversation "Trip" --person me --to 2024-06-30 --time-zone Europe/London --dry-run

`unbubble export --help` lists every filter and every setting. `conversations`, `numbers`, `search`, `export` and `verify` take `--json`. `--dry-run` prints the counts and writes nothing; with `--json` it also prints the options, and `--options FILE` reads what was printed back.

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
