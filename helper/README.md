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
