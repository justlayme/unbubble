# Unbubble for iPhone: privacy policy

Last updated: December 13, 2026

Unbubble exports a conversation from Messages, or your notes from Notes, on your iPhone into files you control.

**What Unbubble reads.** You run the Unbubble Export 5 Shortcut, which you add to Apple's Shortcuts app. Apple shows you each permission. The Shortcut reads messages on your iPhone and passes them to the Unbubble app over the iPhone's own internal loopback address. To find the conversation you picked, it reads through your messages in date order, and Unbubble keeps only that conversation. The text of everything else is dropped as it arrives and is never written anywhere. If you tap Add photos and files, the Shortcut also passes over that conversation's photos, videos and files, and Unbubble keeps copies with the export on your iPhone.

**What it notes about your other conversations.** Two things, both on your iPhone only. While it reads, Unbubble keeps in memory the name of each conversation that goes past, who wrote in it, and how many messages there were and when, to work out which sender is you and whether part of the conversation you picked is filed under another number or name. That is gone when the app closes. With the export it saves how many messages the iPhone had on each day, as numbers only, to tell you when iPhone itself hasn't finished indexing older messages; any other number or name that belongs to the same person, because you said so or because iPhone signs its messages with that person's name; and, for one you said is someone else, a short code made from the name in place of the name.

**What Unbubble reads from Notes.** Only if you choose Notes and run the Unbubble Notes Export 2 Shortcut. Apple shows you each permission. The Shortcut reads each note's title, text, folder name and the dates it was made and last changed, and passes them to the Unbubble app over the same internal loopback address (127.0.0.1). It does not read photos, drawings or files inside notes. A locked note comes through as its title, without its text. Run from Unbubble, the Shortcut sends notes to nothing but this address on your iPhone. (The same Shortcut, started from the unbubble.my Notes web page instead, sends to that web service; that is a separate choice, made on that page, and covered by its own policy.)

**Where your messages and notes go.** Nowhere. Unbubble has no server and no account. It does not collect, send or sell anything, and it contains no analytics, advertising or tracking code. Each export stays in the app's private storage on your iPhone and is left out of iCloud and computer backups.

**Sharing a file.** A PDF, CSV, zip or Markdown zip leaves the app only when you choose where to send it, using Apple's share sheet. What happens to it after that is up to you and wherever you send it.

**Deleting.** "Delete this export and start over" and "Delete this notes export and start over" remove that export and every file made from it from the app. Deleting the app removes everything it stored.

**Links.** The first screen links to a help page and to this policy. The finished screen links to three other products from the same developer: The Grey Mirror and Lect, on the App Store, and Textimony, on its website or the App Store. Unbubble passes them nothing. Tapping one only opens that page, which then follows its own policy. If The Grey Mirror is on your iPhone, "Open in The Grey Mirror" makes a CSV and opens Apple's share sheet; it is sent only if you choose The Grey Mirror there, and The Grey Mirror reads it on its servers.

**Children.** Unbubble is not directed at children and collects nothing from anyone.

**Changes and questions.** Changes to this policy are published here, and its history is in this repository. Open an issue at https://github.com/justlayme/unbubble/issues with any questions.
