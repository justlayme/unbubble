# Unbubble for iPhone

**Export iMessage to PDF free or save iMessage to CSV directly on your iPhone. No Mac or PC required.** Free and open source, with no subscription, account or paid export unlock. Text, web page, JSON and an evidence package with a SHA-256 of every file too, with photos and files when you choose. Or export every note in Notes as Markdown files in their folders, a PDF or a CSV.

[Download Unbubble free on the App Store](https://apps.apple.com/us/app/unbubble-imessage-exporter/id6829522001) · [Official iPhone export guides and current compatibility](https://thegreymirror.com/grey-mirror/unbubble)

## How it works

Apple doesn't let apps read Messages, but it does let a Shortcut you approve. So Unbubble has two parts:

- **The app** (`Sources/`) listens on the iPhone's loopback address, `127.0.0.1:47821`, for the current export only, using a random token it hands the Shortcut.
- **The Shortcut** (`Shortcut/published/unbubble-export-5.build.plist`, built by `Shortcut/build-export-5.py`, or [add it from iCloud](https://www.icloud.com/shortcuts/79bb3aad7c0d4dcc9445ef6b76145375)) is a plain loop. It asks the app which stretch of time to read, runs Find Messages over it and hands back what it found.

Find Messages can't filter by conversation and stops at about 500 results, so the app steers: it sizes each stretch from how busy the last one was, narrows and rereads one that comes back near the limit, and keeps only the chosen conversation. Everything else is dropped on arrival. A Shortcut run's memory only grows, so the app also tells it when to restart itself and carry on from the same place.

Nothing leaves the phone. See [PRIVACY.md](PRIVACY.md).

### Who sent what

Apple's messages don't say which ones are yours. What they carry is a sender's name and a conversation's name, both made from your contacts, so the app works it out (`Sides.swift`):

- The person the conversation is named after is them. Your own name is whoever else writes in your other one-to-one chats (`OtherChats.swift`).
- A name left over, such as an email address missing from a card, is placed by whose messages it sits between. When nothing tells two names apart, the app asks which one is you.
- A person who writes from a number or email that isn't on their card lands in a conversation of their own, while your side stays under their name. The app notices the missing half. It adds it by itself only when iPhone signs it with the contact's own name, and asks otherwise.
- What can't be told is written down as Unknown, never guessed. Reactions quote the message they answer, so the app also checks that the quoted messages are there, and on the right side.

Every message in an export knows how its side is known: a contact match, picked in the app, inferred, or unknown (`Sides.Basis`).

### How a file is made

A finished read becomes one `ExportDocument`: the messages with their numbers, who sent each and how that is known, the people, what is missing, and how the file is wanted (`ExportOptions`). Every exporter reads that and nothing else. While the export screen is open the messages are read from disk once and measured once for each layout (`ExportEngine.Sitting`, `Measurements`): a case name or a label redraws the pages in sight, a long chat shows its first pages while the rest is measured, and the file that is made goes on from there. `TranscriptPDF` measures, breaks into pages and draws in three separate steps, in two layouts, with the cover, volume and last pages in `RecordPages`. `TextFiles` writes the text, web page, JSON and Copy. What a file says about itself (counts, gaps, people, what a SHA-256 can and can't show) is written once, in `RecordFacts`.

`FileMaker` makes one file at a time, each in a folder of its own that only its own job deletes. Every kind can be cancelled at any moment, and a file is written down as made only once it is there to be handed over. Which photos a chat still has to be asked for is worked out from its messages (`photosOwed`), so whatever is read or skipped later can always be fetched.

An untouched `ExportOptions` gives the same files the app has always made. The Grey Mirror knows Unbubble's CSV by its exact eight columns, and the PDF by the wording of its cover and message lines, so anything new is off until someone picks it. The one exception is the paper: until one is picked, a PDF is Letter where that is what printers hold, and A4 elsewhere (`ExportOptions.first`). "Open in The Grey Mirror" always makes the usual CSV.

Every PDF also has an outline by month, and its web and email addresses can be tapped. iOS writes Arabic, Persian, Urdu, Hindi, Thai and similar scripts into a PDF as parts of letters, which can't be searched; `PDFText` draws those as shapes, each stored once, with the real letters over them, transparent. An emoji with a skin tone, or one made of several, is found by its first part only.

`ExportLog` writes down how an export was made, beside it and on the phone only: versions, each stretch read, what was asked for again or passed over, names joined, and files made with their SHA-256. It has names in it and no message text. An export begun before 1.4 says that its log starts later.

### The evidence package and its check

`Exporter.package` writes one zip: the PDF, the CSV, JSON, a column guide, the attachments, the export log, a page on what is there and how to check it, `manifest.json` (what each file is) and, last, `manifest.sha256`, which lists every other file as `sha256sum -c` and `shasum -a 256 -c` read it. `ZipFile` writes and reads zips a piece at a time, with sizes past 4 GB, and works out each SHA-256 from the bytes as they go in, so a package takes no more memory than its largest page. The app shows the SHA-256 of `manifest.sha256` itself, to be written down apart from the package: whoever changes a file can make a new list to go with it, but not one with the old number. The result also says how many photos and files went in, and how many the messages show that did not. A PDF zipped with its CSV and `Manifest.txt` gives the SHA-256 of that list the same way.

**Check an export** (`PackageCheck`) reads a zip, its folder, or single files, offline, and says which match, changed, are missing, were renamed, or were added. A list speaks only for what is under it; a name that is there twice, a zip that contradicts itself, bytes no list speaks for (between the files, in a folder's entry, in a remark or an unknown field), a folder that can't be opened, a file only named like one a Mac leaves behind, and links are all reported and never pass as a match. It can only compare files with the list they came with. It says so, and asks for the number that was written down.

`Declaration` drafts a statement about an export, for the person who made it or, in the United States, for a qualified person under Rules 902(13) and 902(14), with blanks for what only they know. It is switched off (`Declaration.isReviewed`) until a lawyer has read the words, and the app shows no sign of it.

`ExhibitList` keeps a list of the files made for one matter, from one chat or several, and writes it as a PDF or a CSV. Any file made from the chat that is open can go on it, not only the last one. It is kept apart from the exports and outlives them. It holds no messages.

### The screens

The short way is one tap: a row on the finished screen makes the usual file and opens the share sheet. Those rows never pick up what was chosen elsewhere, except the paper and the dates.

**See it first, and choose more** (`ExportView`) has every choice there is, kept for the next time, and four sets to start from: Simple, For court, For a spreadsheet, Everything (`ExportOptions.Preset`). Its preview (`ExportPreview`) comes out of the same code as the file: a PDF's first and last pages and its page count, a spreadsheet's first rows, the top of a text file or web page. It is made off the main thread and starts over when a choice changes. A PDF can go straight to a printer, and the messages can be copied as text.

**People** says who is who and how that is known, lets the reader say which one they are, and takes a number or email, typed or from Apple's own contact picker, which needs no access to Contacts. Each keeps where it came from (`PersonEntry`). **Storage** (`StorageUse`) shows what each kind of thing takes up and deletes it. A zip opened from Files goes to **Check an export**.

`Pages` holds the one sheet all of these share, since two that come up at once cancel each other.

### Scheduled messages and stickers

iOS gives each message a type, one of Unspecified, Reaction, Sticker or Scheduled, in English whatever the phone's language, and Unbubble Export 5 already passes it on. A scheduled message whose time had not come when the chat was read is kept, left out of files and counts, and mentioned on the cover; it can be put in, marked as not sent yet. One whose time had passed is a message like any other, as iOS doesn't say whether it went. The type is what Apple's Shortcuts action declares; it has not yet been seen on a real phone for these two.

What needs a new Shortcut, because Export 5 doesn't send it: whether a scheduled message was sent or cancelled, and whatever else iOS may offer about one, such as which message a sticker was put on.

### When a run stops

Shortcuts ends a run whose action takes too long, and can't catch an error. The app then asks for the same stretch in smaller pieces, down to the one it can't get past, and says in the export which stretch that was. Photos and files work the same way: one that iPhone can't hand over costs only itself.

### How far back, pausing and skipping

A read goes back over everything unless the reader picks a month, three months, a year or a day. It then stops there, the first page says so, and the finished screen can read further back. Pause ends the run at its next request and keeps the place. When one stretch keeps ending runs, the reader can skip it. The first page of a PDF, a text file or a web page says what was left out and by whose choice, and so do the JSON and the column guide in a zip; a plain CSV has only its eight columns and no room for it. "Try the skipped parts again" goes back for those stretches and nothing else (`ReadPlan.swift`). Numbers counted through the whole chat are true as far as the chat has been read: a part that is filled in later gives the messages after it new ones, and the app says so before it goes back.

### Notes

Notes works the same way: the app listens on `127.0.0.1:47822` and runs **Unbubble Notes Export 3** (built by `Shortcut/build-notes-export-3.py`), which talks to nothing else. The Shortcut asks the app what to look for, finds up to 20 notes by the day they were made, newest first, posts each one (title, text, folder, created and modified dates) and asks again. iOS stops Notes when a single note holds more than about 10 MB of photos or files, and the Shortcut with it, so the app (`NotesPlan.swift`) then starts it again with smaller pages, reads up to that note from both sides, leaves it out and says which days it was made between. The app keeps each note once, however often a run sends it, and its reply can tell the Shortcut to stop, which is how "Stop and use what arrived" ends a run. iPhone stops any Shortcut that reads more than a few notes until **Settings > Apps > Shortcuts > Advanced > Allow Sharing Large Amounts of Data** is on.

**Needs iOS 26 or later**, where Apple added the Messages actions. On iOS 26 Shortcuts stops with "There was a problem running" when it reads a conversation's recipients, so there the Shortcut skips them, and the app tells a group chat apart by its senders instead: three or more named people.

## Output

- **PDF:** a printable record with a cover page, dates, times, senders, numbered messages and pages, and photos. The cover also says what is not in it, and prints the SHA-256 of the CSV of the same messages, so anyone with that file can check it. `ExportOptions` also has a bubbles layout; Letter, A4 and Legal; black and white; four text sizes; a table of the people; who prepared it, the case and the exhibit; Bates labels; a short document ID on each page and a last page on how to check the file; photos at the end, tied to their message numbers; and long records in volumes, zipped with their CSV and a `Manifest.txt` of SHA-256 sums that `shasum -a 256 -c` reads.
- **Text, web page, JSON:** the same facts and messages. The web page is one file with its photos inside, and is told to fetch nothing; with more than 300 photos it is a zip with a folder of them. JSON is `unbubble.messages`, version 1. **Copy as text** puts the messages on this iPhone's own clipboard.
- **CSV:** timestamp with zone, date, time, sender, direction (Sent, Received or Unknown), type, text and attachment paths. Cells a spreadsheet would run as formulas are escaped. `ExportOptions.moreColumns` adds, after those: message number, sender as given, side basis, contact detail and where it came from, type as given, and attachment names, with stricter escaping, and a column guide in the zip.
- **CSV with attachments:** a zip of the CSV and a folder of the conversation's files.
- **Evidence package:** all of these in one zip, with a list of SHA-256 sums to check it by.
- **Notes:** a zip of Markdown files, one per note in a folder per Notes folder, with title and dates in front matter; a PDF with a cover page and the SHA-256 of the CSV; or a CSV with one row per note. Photos, drawings and files inside notes stay in Notes.

## Building

Needs Xcode and [XcodeGen](https://github.com/yonaskolb/XcodeGen). The app needs iOS 26 or later.

```bash
xcodegen generate
open Unbubble.xcodeproj
```

`dev/unit-tests-on-mac.sh` runs the unit tests on the Mac itself, with no project and no Simulator.

The UI tests in `UITests/` need a Simulator: every screen goes through XCUITest's accessibility audit at the usual and the largest text size.

Debug builds accept `-ub-token <token>` (Messages) and `-ub-notes-token <token>` (Notes; `dev/notes-e2e.sh` plays a run), which drives the receiver with scripted requests and no Shortcut behind it. The Simulator shares the Mac's loopback address, so a script on the Mac can play the part of the Shortcut. `dev/shortcut-e2e.py <simulator>` plays whole phones that way: chats split over two names, a message that ends every run, repeated deliveries, years of silence, photos iPhone can't hand over.
