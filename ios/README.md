# Unbubble for iPhone

**Export iMessage to PDF free or save iMessage to CSV directly on your iPhone. No Mac or PC required.** Free and open source, with no subscription, account or paid export unlock. Include available photos and files when you choose. Or export every note in Notes as Markdown files in their folders, a PDF or a CSV.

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

### When a run stops

Shortcuts ends a run whose action takes too long, and can't catch an error. The app then asks for the same stretch in smaller pieces, down to the one it can't get past, and says in the export which stretch that was. Photos and files work the same way: one that iPhone can't hand over costs only itself.

### Notes

Notes works the same way, simpler: the app listens on `127.0.0.1:47822` and runs **Unbubble Notes Export 2** (built by `../notes-shortcut/build-notes-export-2.py`), which can also send to the unbubble.my Notes page when it is started from there. It finds every note, newest change first, and posts each one (title, text, folder, created and modified dates, and how many there are in all) to the app. The app's run link gives it a second input line, which points it at the loopback address instead of the web. The app keeps each note once, however often a run sends it, and its reply can tell the Shortcut to stop, which is how "Stop and use what arrived" ends a run. iPhone stops any Shortcut that reads more than a few notes until **Settings > Apps > Shortcuts > Advanced > Allow Sharing Large Amounts of Data** is on.

**Needs iOS 26 or later**, where Apple added the Messages actions. On iOS 26 Shortcuts stops with "There was a problem running" when it reads a conversation's recipients, so there the Shortcut skips them, and the app tells a group chat apart by its senders instead: three or more named people.

## Output

- **PDF:** a printable record with a cover page, dates, times, senders, numbered messages and pages, and photos. The cover also says what is not in it, and prints the SHA-256 of the CSV of the same messages, so anyone with that file can check it.
- **CSV:** timestamp with zone, date, time, sender, direction (Sent, Received or Unknown), type, text and attachment paths. Cells a spreadsheet would run as formulas are escaped.
- **CSV with attachments:** a zip of the CSV and a folder of the conversation's files.
- **Notes:** a zip of Markdown files, one per note in a folder per Notes folder, with title and dates in front matter; a PDF with a cover page and the SHA-256 of the CSV; or a CSV with one row per note. Photos, drawings and files inside notes stay in Notes.

## Building

Needs Xcode and [XcodeGen](https://github.com/yonaskolb/XcodeGen). The app needs iOS 26 or later.

```bash
xcodegen generate
open Unbubble.xcodeproj
```

Debug builds accept `-ub-token <token>` (Messages) and `-ub-notes-token <token>` (Notes; `dev/notes-e2e.sh` plays a run), which drives the receiver with scripted requests and no Shortcut behind it. The Simulator shares the Mac's loopback address, so a script on the Mac can play the part of the Shortcut. `dev/shortcut-e2e.py <simulator>` plays whole phones that way: chats split over two names, a message that ends every run, repeated deliveries, years of silence, photos iPhone can't hand over.
