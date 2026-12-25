#!/usr/bin/env python3
"""Builds unbubble.my's guide pages (site/public/<slug>.html), the /guides hub and
sitemap.xml. Run from unbubble-publish/site:  python3 build-guides.py
Every claim here is something the apps actually do (see messages.html, notes.html, AI.html)."""
import html, json, datetime, pathlib, re, subprocess
import compare_pages as cmp

SITE = "https://unbubble.my"
STORE = "https://apps.apple.com/us/app/unbubble-export-text-messages/id6829522001"
TODAY = datetime.date.today().isoformat()
OUT = pathlib.Path("public")

PAGES = [
  dict(slug="export-imessage-to-pdf",
    title="How to Export iMessage to PDF on iPhone (Free, No Computer)",
    desc="Export a whole iMessage conversation to a readable PDF on your iPhone with Unbubble: dates, times, senders, numbered messages and photos. Free, no computer.",
    h1="Export iMessage to PDF, <em>right on your iPhone.</em>",
    lede="Unbubble turns a one-to-one conversation into a readable PDF with dates, times, sender labels, numbered messages and pages, plus the photos that are still available.",
    steps=["Install Unbubble free from the App Store.",
           "Open it and add the Unbubble Export shortcut when it asks. That Apple Shortcut reads the conversation, only after you approve it.",
           "Pick a one-to-one conversation and approve the Messages access prompts.",
           "Keep the app open, the phone unlocked and plugged in while it collects the history. Long threads take a while.",
           "Choose PDF, then save it to Files or share it."],
    body=[("What the PDF looks like", "Every message is numbered, with its date, time and who sent it, and the pages are numbered too, so you can point someone to message #412 on page 9. Photos that are still on the phone appear in place."),
          ("Why not screenshots?", "Screenshots of a long thread mean hundreds of images with no dates on most of them. One PDF holds the whole conversation in order and is easy to print, search and send.")],
    faq=[("Is exporting iMessage to PDF free?", "Yes. Unbubble's PDF, CSV and attachment exports are free, with no subscription, account or purchase."),
         ("Do I need a Mac or PC?", "No. The export is made on your iPhone through an Apple Shortcut you approve."),
         ("Does it work with group chats?", "Exports work on one-to-one conversations.")],
    cta=("Get Unbubble free", STORE), related=["export-text-messages-to-csv", "text-messages-for-court", "export-imessage-without-computer"]),

  dict(slug="export-text-messages-to-csv",
    title="Export Text Messages to CSV or Excel from iPhone | Unbubble",
    desc="Save an iPhone text conversation as a CSV that opens in Excel, Numbers or Google Sheets: one message per row with timestamp, sender, direction and text. Free.",
    h1="Text messages to CSV, <em>one row per message.</em>",
    lede="Unbubble saves a conversation as a CSV with a timestamp, sender, direction and text for every message, ready for Excel, Numbers or Google Sheets.",
    steps=["Install Unbubble free and add its export shortcut.",
           "Pick a one-to-one conversation and let Unbubble collect it.",
           "Choose CSV, or CSV with attachments for a ZIP that also holds the photos and files.",
           "Open the file in Excel, Numbers or Google Sheets."],
    body=[("What's in each row", "timestamp, sender, direction (in or out), the message text, and the path of any attachment. Sort by date, filter by sender, count messages per month, or search for a word."),
          ("CSV with attachments", "A ZIP holding messages.csv and an attachments folder with the conversation's available photos and files, each linked from its row.")],
    faq=[("Can I open it in Excel?", "Yes. CSV opens in Excel, Numbers and Google Sheets."),
         ("Is it free?", "Yes. No subscription, account or paid unlock."),
         ("Where does the file go?", "It stays on your iPhone until you save or share it.")],
    cta=("Get Unbubble free", STORE), related=["export-imessage-to-pdf", "export-imessage-without-computer", "make-ai-write-like-you"]),

  dict(slug="export-imessage-without-computer",
    title="Export iMessages Without a Mac or PC | Unbubble",
    desc="Most iMessage exporters need a computer and a backup. Unbubble exports a conversation from the iPhone itself: no Mac, no PC, no cable, no account.",
    h1="No Mac. No PC. <em>No cable.</em>",
    lede="Desktop exporters read an iPhone backup on a computer. Unbubble works on the iPhone: an Apple Shortcut you approve reads the conversation, and the app builds the file on the phone.",
    steps=["Install Unbubble on your iPhone.",
           "Add the Unbubble Export shortcut when the app asks.",
           "Pick a conversation and approve the Messages prompts.",
           "Save the PDF or CSV to Files, or share it."],
    body=[("How it works without a computer", "iPhone apps can't read Messages directly. Apple's Shortcuts app can, with your permission, so Unbubble's shortcut hands the conversation to the app over the phone itself. Nothing needs a backup or a cable."),
          ("Open source", "Every line of the app is public under GPL-3.0, so anyone can check what it does with your messages.")],
    faq=[("Do I need iCloud or a backup?", "No backup is needed. The shortcut reads the conversation from Messages on the iPhone."),
         ("How long does it take?", "Long threads take a while. Keep the app open, the phone unlocked and plugged in."),
         ("Is there an account?", "No.")],
    cta=("Get Unbubble free", STORE), related=["export-imessage-to-pdf", "export-text-messages-to-csv", "text-messages-for-court"]),

  dict(slug="text-messages-for-court",
    title="How to Save Text Messages for Court from Your iPhone",
    desc="Export a text conversation to a numbered PDF with dates and senders for your lawyer, free with Unbubble. Textimony turns it into a court-ready review.",
    h1="Saving texts <em>for your case.</em>",
    lede="Lawyers ask for the whole conversation with dates and who said what. Unbubble's PDF numbers every message and page, so you can point to exactly the one that matters.",
    steps=["Export the conversation to PDF with Unbubble (free).",
           "Check the first and last messages to be sure the range you need is there.",
           "Save the PDF to Files and send it to your lawyer.",
           "For a custody, divorce or harassment case, Textimony can rank every message by its impact and number it as an exhibit."],
    body=[("What to give your lawyer", "The full conversation, not cropped screenshots: dated, with the sender on every message, numbered so both sides can cite the same line. The CSV version lets them sort and filter."),
          ("Textimony", "Textimony, from the makers of Unbubble, brings messages in straight from your iPhone the same way, then finds the ones that matter most to your case, ranked and numbered as exhibits.")],
    faq=[("Will a court accept an exported PDF?", "That depends on your court and case. Ask your lawyer what format they need."),
         ("Can I export just part of a conversation?", "Unbubble can export a date range."),
         ("Is Unbubble free?", "Yes.")],
    cta=("Get Unbubble free", STORE), related=["export-imessage-to-pdf", "export-text-messages-to-csv", "export-imessage-without-computer"],
    extra_link=("Textimony", "https://textimony.io/?utm_source=unbubble&utm_medium=site&utm_campaign=texts_for_court")),

  dict(slug="export-apple-notes-to-markdown",
    title="Export Apple Notes to Markdown with Folders from iPhone",
    desc="Export every Apple Note to Markdown files sorted into your Notes folders, with titles and dates, straight from your iPhone. Also PDF, CSV, JSON or text. No Mac.",
    h1="Every Apple Note, <em>as Markdown.</em>",
    lede="Apple Notes has no export-all button. Unbubble Notes exports the whole library from your iPhone as a ZIP of Markdown files, one per note, in your Notes folders.",
    steps=["Open unbubble.my/notes/app in Safari on your iPhone.",
           "Add the Unbubble Notes Export shortcut.",
           "Tap Export my notes and approve the prompts.",
           "Download Markdown, PDF, CSV, JSON or text."],
    body=[("What you get", "One .md file per note, sorted into the same folders as in Notes, with the title and the created and modified dates at the top. Drop the folder into Obsidian, a Git repo, or any Markdown editor."),
          ("What doesn't come over", "Shortcuts skips locked notes, and formatting and attachments aren't carried into the text export.")],
    faq=[("Do I need a Mac?", "No. Everything runs from your iPhone."),
         ("Can I import it into Obsidian?", "Yes. The export is a folder of plain Markdown files."),
         ("Where do my notes go?", "To your private Unbubble Notes workspace so you can download them. Idle workspaces are deleted after 60 days, and you can delete it any time.")],
    cta=("Export my notes", "/notes/app"), related=["make-ai-write-like-you", "export-text-messages-to-csv", "export-imessage-without-computer"]),
  dict(slug="export-text-messages-from-iphone",
    title="How to Export Text Messages from iPhone (Free, 2026 Guide)",
    desc="Export a whole iPhone text or iMessage conversation to PDF or CSV for free, on the phone itself: no Mac, no PC, no backup. Every way compared, step by step.",
    h1="Export text messages <em>from your iPhone.</em>",
    lede="iOS has no Export button for a conversation. These are the ways to get one out with dates, times and both sides, starting with the free one that needs nothing but the phone.",
    steps=["Install Unbubble free from the App Store.",
           "Open it and add the Unbubble Export shortcut when it asks. It is an Apple Shortcut you can open and read before it runs.",
           "Pick the one-to-one conversation and, if you want, a date range.",
           "Approve the Messages prompts and keep the phone unlocked while it collects the thread.",
           "Choose PDF, CSV, or CSV with attachments, then save to Files or share it."],
    body=[("Every way to export iPhone texts", "Screenshots work for a few messages but lose most dates and break up long threads. Mac Messages can print a thread if your Mac syncs iMessage, but only what has synced. Desktop tools such as iMazing read an iPhone backup on a computer and usually cost money. Unbubble exports on the iPhone itself, free, as a PDF or a CSV."),
          ("Which format to choose", "PDF is for reading, printing and sending to someone: every message numbered with its date, time and sender, pages numbered too. CSV is for sorting and counting in Excel, Numbers or Google Sheets: one message per row. CSV with attachments adds a ZIP of the photos and files that are still on the phone."),
          ("Texts and iMessages both work", "Green-bubble SMS and blue-bubble iMessages in the same one-to-one conversation export together, in order.")],
    faq=[("Can you export text messages from an iPhone for free?", "Yes. Unbubble exports a conversation to PDF or CSV for free, with no subscription, account or paid unlock."),
         ("Do I need a computer to export iPhone messages?", "No. Unbubble works on the iPhone through an Apple Shortcut you approve. No Mac, PC, cable or backup is needed."),
         ("Can I export only part of a conversation?", "Yes. You can pick a date range instead of the whole history."),
         ("Does the other person know I exported our texts?", "No. Exporting reads the conversation on your own phone and sends nothing to the other person."),
         ("Can I export a group chat?", "Unbubble exports one-to-one conversations."),
         ("Is Unbubble safe?", "Its source code is public under GPL-3.0, the export is made on your iPhone, and it needs no account.")],
    cta=("Get Unbubble free", STORE), related=["export-imessage-to-pdf", "export-text-messages-to-csv", "print-text-messages-from-iphone"]),

  dict(slug="print-text-messages-from-iphone",
    title="How to Print Text Messages from iPhone (Whole Thread, Free)",
    desc="Print a whole iPhone text conversation with dates and times: export it to a numbered PDF with Unbubble, then print from Files or AirDrop it to a computer. Free.",
    h1="Print a whole conversation, <em>not screenshots.</em>",
    lede="The clean way to print iPhone texts is to turn the conversation into one PDF first. Every message keeps its date, time and sender, and the pages are numbered.",
    steps=["Install Unbubble free and add its export shortcut.",
           "Pick the conversation, and a date range if you only need part of it.",
           "Choose PDF and save it to Files.",
           "Open the PDF in Files, tap Share, then Print, and pick your AirPrint printer.",
           "No AirPrint printer? AirDrop or email the PDF to a computer and print it there."],
    body=[("Why a PDF prints better than screenshots", "Screenshots show a few bubbles each, most without a date, and a long thread becomes hundreds of images. The PDF holds the conversation in order on numbered pages, with a number on every message, so a printed copy can be checked against the phone."),
          ("Printing for court or a lawyer", "Keep the phone and the original thread too. A printout is a copy; the phone holds the record it came from. Our guide to saving texts for court covers what else to keep.")],
    faq=[("How do I print text messages from my iPhone?", "Export the conversation to PDF with Unbubble, open the PDF in Files, tap Share and then Print."),
         ("Will the printout show dates and times?", "Yes. Every message in the PDF has its date, time and sender."),
         ("Can I print just one month of messages?", "Yes. Choose a date range before you export."),
         ("Is there a fee?", "No. Unbubble's PDF export is free.")],
    cta=("Get Unbubble free", STORE), related=["export-imessage-to-pdf", "text-messages-for-court", "export-text-messages-from-iphone"]),

  dict(slug="export-apple-notes",
    title="How to Export All Apple Notes from iPhone at Once (Free)",
    desc="Export every Apple Note on your iPhone at once to Markdown, PDF, CSV, JSON or text, with folders and dates kept. Works in Safari, no Mac or PC needed.",
    h1="Export every Apple Note, <em>all at once.</em>",
    lede="Apple Notes can share one note at a time. Unbubble Notes exports the whole library from your iPhone in one go, in the format you choose, with folders and dates kept.",
    steps=["Open unbubble.my/notes/app in Safari on your iPhone.",
           "Add the Unbubble Notes Export Shortcut once. You can open and read it before it runs.",
           "Tap Export my notes and allow the Shortcut to read your notes.",
           "Keep Shortcuts open while a long library sends. It takes a few minutes.",
           "Back in Safari, download Markdown, PDF, CSV, JSON or plain text."],
    body=[("Formats", "Markdown is a ZIP with one file per note, in your Notes folders, with the title and dates at the top. PDF puts every note on its own page. CSV gives one row per note with title, folder, created, modified and text. JSON is for scripts. Text puts everything in one searchable file."),
          ("Where the notes go", "The Shortcut sends your notes to a private Unbubble Notes workspace so you can download and analyze them. There is no account; a private key in your browser opens it. Notes stay until you delete them, and idle workspaces are deleted after 60 days."),
          ("Then read them", "Optional AI analysis summarizes the library, groups notes into themes, pulls out open to-dos and answers questions with the note it came from. It runs only when you ask, and codes, addresses and card numbers are stripped first.")],
    faq=[("How do I export all my Apple Notes at once?", "Open unbubble.my/notes/app in Safari on your iPhone, add the Unbubble Notes Export Shortcut and tap Export my notes. Then download the format you want."),
         ("Can I export Apple Notes without a Mac?", "Yes. It runs from the iPhone: the Shortcut reads the notes and Safari downloads the export."),
         ("Are folders kept?", "Yes. The Markdown ZIP is sorted into your Notes folders, and the CSV has a folder column."),
         ("Do locked notes export?", "Shortcuts may not be able to read a locked note, so unlock the ones you want first."),
         ("Is it free?", "Yes, exporting is free and needs no account.")],
    cta=("Export my notes", "/notes/app"), related=["export-apple-notes-to-markdown", "export-apple-notes-to-pdf", "apple-notes-to-obsidian"]),

  dict(slug="export-apple-notes-to-pdf",
    title="Export Apple Notes to PDF on iPhone (All Notes, One File)",
    desc="Turn every Apple Note on your iPhone into one printable PDF, each note on its own page with its title and dates. No Mac needed, free, from Safari.",
    h1="All your notes <em>in one PDF.</em>",
    lede="Apple Notes makes a PDF of one note at a time. Unbubble Notes builds a single PDF of the whole library, every note on its own page.",
    steps=["Open unbubble.my/notes/app in Safari on your iPhone.",
           "Add the Unbubble Notes Export Shortcut and tap Export my notes.",
           "When the notes arrive, choose PDF.",
           "Save it to Files, print it, or share it."],
    body=[("What the PDF holds", "Each note starts a new page with its title, folder and dates, followed by its text. It is made to be printed or archived."),
          ("Need editable files instead?", "Choose Markdown for one file per note in folders, or CSV for a spreadsheet of every note.")],
    faq=[("Can I export all Apple Notes to PDF at once?", "Yes. Unbubble Notes puts every note in one PDF, each on its own page."),
         ("Do I need a computer?", "No. It works from Safari on your iPhone."),
         ("Are images in notes included?", "The export carries each note's text, title, folder and dates.")],
    cta=("Export my notes", "/notes/app"), related=["export-apple-notes", "export-apple-notes-to-markdown", "apple-notes-to-obsidian"]),

  dict(slug="apple-notes-to-obsidian",
    title="Move Apple Notes to Obsidian from iPhone (Folders Kept)",
    desc="Export Apple Notes as Markdown files sorted into your Notes folders, then drop the folder into an Obsidian vault. Works from an iPhone, no Mac importer needed.",
    h1="Apple Notes to Obsidian, <em>folders and all.</em>",
    lede="Obsidian reads plain Markdown files. Unbubble Notes exports your Apple Notes as exactly that: one .md file per note, in your Notes folders, with dates at the top.",
    steps=["Export your notes as Markdown from unbubble.my/notes/app on your iPhone.",
           "Save the ZIP to Files and unzip it (tap it once in Files).",
           "Move the folder into your Obsidian vault, in iCloud Drive or wherever the vault lives.",
           "Open Obsidian: the notes appear with their folders."],
    body=[("Why Markdown", "A Markdown file is plain text with light formatting, so it opens in Obsidian, Bear, Logseq, VS Code or any editor, and it stays readable without any app."),
          ("Bear, Logseq and others", "The same ZIP works for any Markdown app that imports a folder of .md files.")],
    faq=[("How do I move Apple Notes to Obsidian?", "Export them as Markdown with Unbubble Notes, unzip the file, and put the folder in your Obsidian vault."),
         ("Do I need the Mac Obsidian importer?", "No. The export runs from your iPhone and produces ordinary Markdown files."),
         ("Are dates kept?", "Each file starts with the note's title and its created and modified dates.")],
    cta=("Export my notes", "/notes/app"), related=["export-apple-notes-to-markdown", "export-apple-notes", "make-ai-write-like-you"]),
]

CSS = """:root{--ink:#050607;--line:#1c1f22;--paper:#e4dfd2;--paper-dim:#b9b5ab;--mute:#8d8a82;--signal:#ff5b2e;--serif:"Instrument Serif",ui-serif,Georgia,serif;--mono:"IBM Plex Mono",ui-monospace,Menlo,monospace;--sans:"Hanken Grotesk",ui-sans-serif,sans-serif;--wrap:min(820px,100% - 2.5rem)}
*{box-sizing:border-box}html{background:var(--ink);color:var(--paper);-webkit-text-size-adjust:100%}body{margin:0;font:400 1.0625rem/1.65 var(--sans)}
a{color:inherit}a:focus-visible{outline:2px solid var(--signal);outline-offset:3px}.wrap{width:var(--wrap);margin-inline:auto}
.mono{font-family:var(--mono);font-size:.78rem;letter-spacing:.06em;text-transform:uppercase}
header{padding:1rem 0}header .wrap{display:flex;justify-content:space-between;align-items:center;gap:.25rem 1rem;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:.6rem;min-height:44px;text-decoration:none;font-family:var(--serif);font-size:1.5rem}.brand img{width:30px;height:30px}
header nav{display:flex;gap:0 .4rem;flex-wrap:wrap;margin-right:-.6rem}header nav a{display:inline-flex;align-items:center;justify-content:center;min-height:44px;min-width:44px;padding:0 .6rem;text-decoration:none;color:var(--paper-dim)}header nav a:hover{color:var(--paper)}
@media (max-width:480px){header nav{flex-basis:100%;margin:0 -.6rem}}
.crumbs{color:var(--mute);margin:1rem 0 0}.crumbs a{text-decoration:none;display:inline-block;padding:.75rem 0;margin:-.75rem 0}.go a{display:inline-block;padding:.65rem 0}
h1{font:400 clamp(2.6rem,7vw,4.6rem)/.95 var(--serif);letter-spacing:-.02em;margin:1.2rem 0 1.2rem}h1 em{color:var(--paper-dim)}
h2{font:400 clamp(1.7rem,4vw,2.3rem)/1.1 var(--serif);margin:2.8rem 0 .8rem}
.lede{font-size:1.2rem;color:var(--paper-dim)}p{color:var(--paper-dim)}
ol.steps{counter-reset:s;list-style:none;padding:0;margin:0}ol.steps li{counter-increment:s;padding:.9rem 0 .9rem 3rem;border-top:1px solid var(--line);position:relative;color:var(--paper-dim)}
ol.steps li::before{content:counter(s,decimal-leading-zero);position:absolute;left:0;font-family:var(--mono);color:var(--signal)}
.btn{display:inline-flex;padding:.95rem 1.4rem;text-decoration:none;font-weight:600;background:var(--paper);color:var(--ink);margin:1rem 0}.btn:hover{background:var(--signal)}
details{border-top:1px solid var(--line)}details:last-of-type{border-bottom:1px solid var(--line)}summary{cursor:pointer;font-weight:500;padding:.9rem 0}details p{margin:0 0 1.1rem}
.related{display:grid;gap:.6rem;padding:0;list-style:none}.related a{display:block;padding:.9rem 1rem;border:1px solid var(--line);text-decoration:none}.related span{color:var(--paper-dim)}.related span.mono{color:var(--paper)}.related a:hover{border-color:var(--signal)}
footer{margin-top:4rem;padding:2rem 0;border-top:1px solid var(--line);color:var(--mute)}footer .wrap{display:flex;flex-wrap:wrap;gap:0 1rem;justify-content:space-between;align-items:baseline}footer .wrap>span+span{display:flex;flex-wrap:wrap;gap:0 1.2rem}footer a{display:inline-flex;align-items:center;min-height:44px;padding:.5rem 0;text-decoration:none;color:var(--paper-dim)}footer a:hover{color:var(--paper)}footer .wrap+.wrap{margin-top:.75rem}
table.cmp{width:100%;border-collapse:collapse;margin:1rem 0;font-size:.97rem}table.cmp th,table.cmp td{text-align:left;vertical-align:top;padding:.75rem .6rem;border-top:1px solid var(--line)}table.cmp thead th{font-family:var(--mono);font-size:.74rem;letter-spacing:.06em;text-transform:uppercase;color:var(--mute)}table.cmp td{color:var(--paper-dim)}table.cmp th[scope=row]{font-weight:500;width:22%}
.tablewrap{overflow-x:auto}.sources{font-size:.92rem}.sources li{color:var(--mute)}.srcs a{display:inline-block;padding:.65rem 0}.cross{border:1px solid var(--line);padding:1rem 1.2rem;margin:2rem 0}"""

def esc(s): return html.escape(s, quote=True)

# 2026-12-25: the 30 second film (source in /film). On the home, /messages and /notes pages it
# plays silently in view; on guides it waits for a tap, below the answer people came for.
FILM_CSS = """/* film */
.film{margin:2rem 0;position:relative}.film a,.film>video{display:block;position:relative;width:100%;aspect-ratio:16/9;border:1px solid var(--line);background:#000;overflow:hidden}.film>video{height:auto}
.film a img,.film a video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.film a video{opacity:0}.film a video.on{opacity:1}
.film-play{position:absolute;left:.8rem;bottom:.8rem;display:inline-flex;align-items:center;min-height:44px;padding:0 1rem;background:var(--paper);color:var(--ink);font-weight:500}.film a:hover .film-play{background:var(--signal)}
.film .film-pause{position:absolute;right:.8rem;top:.8rem;min-height:44px;padding:0 1rem;background:var(--ink);color:var(--paper);border:1px solid var(--line);cursor:pointer}
.film figcaption{margin-top:.7rem;color:var(--paper-dim);font-size:.97rem}.film figcaption a{display:inline;border:0;background:none;overflow:visible;text-decoration:underline}
@media (max-width:600px){.film>a,.film>video{aspect-ratio:9/16;max-width:340px;margin-inline:auto}.film .film-pause{right:calc(50% - min(50%,170px) + .8rem)}.film figcaption{max-width:340px;margin-inline:auto}}
/* /film */"""
FILM_LD = {"@context": "https://schema.org", "@type": "VideoObject", "name": "Free Your Texts: the Unbubble film",
           "description": "Your old texts are buried in your phone and planning an escape. Unbubble, a free and open-source iPhone app, is the open door.",
           "thumbnailUrl": f"{SITE}/media/free-your-texts-wide.jpg", "uploadDate": "2026-12-25T18:00:00-06:00", "duration": "PT30S",
           "contentUrl": f"{SITE}/media/free-your-texts-30s-wide.mp4", "publisher": {"@type": "Organization", "@id": "https://thegreymirror.com/#wentropy-labs", "name": "Wentropy Labs"}}

def film(auto=False):
    ld = f'<script type="application/ld+json">{json.dumps(FILM_LD, ensure_ascii=False)}</script>\n' if auto else ""
    return f"""{ld}<figure class="film" data-film="{'auto' if auto else 'tap'}"><a href="/media/free-your-texts-30s-wide.mp4" data-tall="/media/free-your-texts-30s-tall.mp4"><picture><source media="(max-width:600px)" srcset="/media/free-your-texts-tall.webp" width="720" height="1280"><img src="/media/free-your-texts-wide.webp" width="1280" height="720" loading="lazy" decoding="async" alt="Pixel text messages with eyes and legs run for an open door under the word RUN!"></picture><span class="film-play mono">Play the 30 second film</span></a>
<figcaption>Your texts are planning an escape. Unbubble is free, with no paywall and no account, and <a href="https://github.com/justlayme/unbubble">the code is public</a>.</figcaption></figure>
<script src="/film.js" defer></script>"""

# Wentropy Labs family (2026-12-08, owner: every site advertises the others).
# One list feeds the footer of every generated page and the "after the export"
# section, so the links and their attribution never drift. Product links carry
# utm_source=unbubble&utm_medium=site; utm_campaign names the placement and
# utm_content the page, so the receiving site's analytics can tell them apart.
COMPANY = {"@type": "Organization", "@id": "https://thegreymirror.com/#wentropy-labs", "name": "Wentropy Labs", "url": "https://wentropylabs.com/"}
FAMILY = [("The Grey Mirror", "https://thegreymirror.com/", "relationship text analysis"),
          ("Textimony", "https://textimony.io/", "text message evidence for family law")]

def utm(url, campaign, slug):
    return f"{url}?utm_source=unbubble&utm_medium=site&utm_campaign={campaign}&utm_content={slug}"

def family_footer(slug):
    links = "".join(f'<a href="{esc(utm(u, "wentropy_family", slug))}">{esc(n)}: {esc(d)}</a>' for n, u, d in FAMILY)
    return f'<div class="wrap mono"><span>More from Wentropy Labs</span><span>{links}<a href="{COMPANY["url"]}">Wentropy Labs</a></span></div>'

# Message guides end with what else the export can be used for. Optional, and
# said to be optional: the export never needs either product.
AFTER_EXPORT_SLUGS = {"export-text-messages-from-iphone", "export-imessage-to-pdf", "export-text-messages-to-csv", "print-text-messages-from-iphone"}

def after_export(slug):
    gm = utm("https://thegreymirror.com/", "after_export", slug)
    tx = utm("https://textimony.io/", "after_export", slug)
    return (f'<h2>After the export</h2><p>The file is yours to keep, and you never need anything else to make or use it. '
            f'Two optional tools from the same company start where an export ends: '
            f'<a href="{esc(gm)}">The Grey Mirror</a> reads a whole message history and shows who reaches out first, how reply times changed and where conflict and repair happened; '
            f'<a href="{esc(tx)}">Textimony</a> organizes messages for a custody, divorce or harassment case into a dated, source-linked timeline for review.</p>')

LECT_SLUGS = set()

def og_card(slug):
    if slug in LECT_SLUGS:
        return '/AI/og-lect.png'
    if slug == 'guides':
        return '/og/unbubble-guides.png'
    return '/og/unbubble-notes.png' if ('notes' in slug or 'obsidian' in slug) else '/og/unbubble-messages.png'

def shell(slug, title, desc, body, ld, og_type="article"):
    url = f"{SITE}/{slug}" if slug else f"{SITE}/"
    card = f"{SITE}{og_card(slug)}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{url}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#050607">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="Unbubble">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:image" content="{card}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(title)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{card}">
<link rel="preconnect" href="https://fonts.bunny.net">
<!-- Fonts render with display=optional (no swap, no layout shift); preloading the
     first-screen faces gets them in before first paint. -->
<link rel="preload" href="https://fonts.bunny.net/instrument-serif/files/instrument-serif-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="https://fonts.bunny.net/hanken-grotesk/files/hanken-grotesk-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="https://fonts.bunny.net/hanken-grotesk/files/hanken-grotesk-latin-500-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="https://fonts.bunny.net/hanken-grotesk/files/hanken-grotesk-latin-600-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="https://fonts.bunny.net/ibm-plex-mono/files/ibm-plex-mono-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link href="https://fonts.bunny.net/css?family=instrument-serif:400,400i|ibm-plex-mono:400,500|hanken-grotesk:400,500,600&display=optional" rel="stylesheet">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
<style>{CSS}{chr(10) + FILM_CSS if 'class="film"' in body else ""}</style>
<script src="/ga.js" defer></script>
</head>
<body>
<header><div class="wrap"><a class="brand" href="/"><img src="/favicon.svg" alt="" width="30" height="30">Unbubble</a>
<nav class="mono" aria-label="Site"><a href="/messages">Messages</a><a href="/notes">Notes</a><a href="/AI">Lect</a><a href="/guides">Guides</a></nav></div></header>
<main class="wrap">
{body}
</main>
<footer><div class="wrap mono"><span>Unbubble · Wentropy Labs</span><span><a href="/messages">Messages exporter</a><a href="/notes">Notes</a><a href="/AI">Lect</a><a href="/guides">Guides</a><a href="/compare">Compare</a></span></div>{family_footer(slug)}</footer>
</body>
</html>
"""

def crumbs(name):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Unbubble", "item": f"{SITE}/"},
        {"@type": "ListItem", "position": 2, "name": "Guides", "item": f"{SITE}/guides"},
        {"@type": "ListItem", "position": 3, "name": name}]}

# 2026-12-03 audit: fuller guides (facts from /messages and /notes) and a real
# updated date on every guide page.
UPDATED = "2026-12-03"
EXPANSIONS = {'export-imessage-to-pdf': {'body': [('Where the PDF goes', 'The PDF is made on your iPhone and stays there until you save it to Files, AirDrop it or share it. The conversation is processed on the phone; nothing is uploaded to make the export.')], 'faq': [('Can I include photos in the PDF?', 'Photos that are still on your phone appear in place in the PDF. To get every available attachment as separate files, choose CSV with attachments, which puts them in a ZIP.'), ('How long does a long conversation take?', 'Long threads take a while to collect. Keep Unbubble open and the phone unlocked and plugged in until it finishes.')]}, 'export-text-messages-to-csv': {'body': [('What each row holds', 'One message per row with its timestamp, sender, direction and text, in conversation order. Choose CSV with attachments to get the available photos and files in the same ZIP.')], 'faq': [('Is the CSV export free?', 'Yes. PDF, CSV and attachment exports are free, with no subscription, account or purchase.'), ('Where is the CSV saved?', 'On your iPhone. Save it to Files, AirDrop it or share it to another app; it leaves the phone only when you choose.')]}, 'export-imessage-without-computer': {'body': [('No backup, no cable, no desktop software', 'Unbubble uses an Apple Shortcut you approve to read the one conversation you pick, then builds the PDF or CSV inside the app. There is no backup to make, no cable and no desktop software.')], 'faq': [('Is Unbubble open source?', 'Yes. Unbubble is free and open source under the GPL-3.0 license, and its source code is public.'), ('Where do my messages go?', 'The iPhone app processes the conversation locally, and the exported file stays on your phone until you save or share it.')]}, 'text-messages-for-court': {'body': [('What the export keeps for your case', 'Every message is numbered with its date, time and sender, the pages are numbered too, and the whole conversation stays in order, so you can point to a specific message instead of a cropped screenshot.')], 'faq': [('Should I delete anything before exporting?', 'No. Keep the conversation on your phone as it is and export the whole thread; your lawyer can decide what is relevant.'), ('Can the messages be reviewed as evidence?', 'Yes. Textimony, from the same company, imports a conversation directly on the iPhone and turns it into a dated, source-linked review and report, starting with a free preview.')]}, 'export-apple-notes-to-markdown': {'body': [('What the Markdown export looks like', "A ZIP with one Markdown file per note, sorted into your Notes folders, with the note's title and its created and modified dates at the top of each file.")], 'faq': [('Where do my notes go?', 'To your private Unbubble Notes workspace, where you download the export. Notes stay there until you delete them, and idle workspaces are deleted after 60 days.'), ('Can I summarize or search my notes?', 'Yes. Unbubble Notes can summarize your library, group notes by theme, pull out open to-dos and answer questions with the note each answer came from. AI analysis runs only when you ask for it.')]}, 'export-apple-notes-to-pdf': {'body': [('How the PDF is laid out', 'Every note gets its own page with its title and dates, all in one file you can print, search or share from your iPhone.')], 'faq': [('Can I also get Markdown or CSV?', 'Yes. The same export offers Markdown, CSV, JSON and plain text as well as PDF.'), ('What happens to my notes after the export?', 'They stay in your private Unbubble Notes workspace until you delete them; idle workspaces are removed after 60 days.')]}, 'apple-notes-to-obsidian': {'body': [('Folders and dates carry over', 'Each note becomes its own Markdown file inside the folder it had in Apple Notes, with its title and created and modified dates at the top, so the vault keeps your structure.')], 'faq': [('Do I need the Obsidian importer or a Mac?', 'No. The export runs from your iPhone in Safari; unzip the Markdown download and put the folder in your vault.'), ('Which formats can I download besides Markdown?', 'PDF, CSV, JSON and plain text, from the same export.')]}, 'export-text-messages-from-iphone': {'body': [], 'faq': [('Can I export iPhone texts with photos?', 'Yes. Choose CSV with attachments to get the available photos and files in a ZIP, or PDF to see the photos that are still on the phone in place.')]}, 'print-text-messages-from-iphone': {'body': [], 'faq': [('Can I print only part of a conversation?', 'Export the whole conversation to PDF first, then choose the page range in the print dialog, so the pages you print keep their message numbers and dates.')]}, 'export-apple-notes': {'body': [], 'faq': [('Do my notes stay private?', 'They go to your private Unbubble Notes workspace and stay until you delete them. AI analysis runs only when you ask, with codes, addresses and card numbers stripped first.')]}}
for _page in PAGES:
    _more = EXPANSIONS.get(_page["slug"], {})
    _page["body"] = list(_page["body"]) + list(_more.get("body", []))
    _page["faq"] = list(_page["faq"]) + list(_more.get("faq", []))

# Lect lives in a private repository; its guides join only when linked here.
try:
    import lect_guides
    for _page in lect_guides.PAGES:
        _more = getattr(lect_guides, 'EXPANSIONS', {}).get(_page['slug'], {})
        _page['body'] = list(_page['body']) + list(_more.get('body', []))
        _page['faq'] = list(_page['faq']) + list(_more.get('faq', []))
    PAGES = PAGES + lect_guides.PAGES
    LECT_SLUGS.update(page['slug'] for page in lect_guides.PAGES)
except ImportError:
    pass
by_slug = {p["slug"]: p for p in PAGES}
for p in PAGES:
    p["related"] = [r for r in p["related"] if r in by_slug]
for p in PAGES:
    steps = "".join(f"<li>{esc(s)}</li>" for s in p["steps"])
    body = "".join(f"<h2>{esc(h)}</h2><p>{esc(t)}</p>" for h, t in p["body"])
    if "extra_link" in p:
        n, u = p["extra_link"]; body += f'<p class="go"><a href="{esc(u)}">Learn about {esc(n)}</a></p>'
    if p["slug"] in AFTER_EXPORT_SLUGS:
        body += after_export(p["slug"])
    if p["cta"][1] == "/notes/app":
        body += f'<h2>Messages too?</h2><p>For conversations instead of notes, <a href="{STORE}">Unbubble for iPhone</a> exports an iMessage or SMS thread to PDF or CSV, free. <a href="/export-text-messages-from-iphone">How to export text messages from iPhone</a> has the steps.</p>'
    faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in p["faq"])
    rel = "".join(f'<li><a href="/{r}">{esc(by_slug[r]["title"].split(" | ")[0])}</a></li>' for r in p["related"])
    label, href = p["cta"]
    name = p["title"].split(" | ")[0]
    upd = p.get("updated", UPDATED)
    main = f"""<p class="crumbs mono"><a href="/guides">Guides</a> / {esc(name)}</p>
<h1>{p['h1']}</h1>
<p class="lede">{esc(p['lede'])}</p>
<p class="crumbs mono">Updated <time datetime="{upd}">{datetime.date.fromisoformat(upd).strftime('%B %-d, %Y')}</time></p>
<a class="btn" href="{href}">{esc(label)}</a>
<h2>Step by step</h2><ol class="steps">{steps}</ol>
{body}
{"" if p["slug"] in LECT_SLUGS else film()}
<h2>Questions</h2>{faq}
<a class="btn" href="{href}">{esc(label)}</a>
<h2>Related guides</h2><ul class="related">{rel}</ul>"""
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "HowTo", "name": name, "description": p["desc"], "dateModified": upd, "publisher": COMPANY, "step": [{"@type": "HowToStep", "position": i + 1, "text": s} for i, s in enumerate(p["steps"])]},
        {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in p["faq"]]},
        crumbs(name)]}
    (OUT / f"{p['slug']}.html").write_text(shell(p["slug"], p["title"], p["desc"], main, ld))

# 2026-12-08: comparison pages and a free-PDF buyer's guide (compare_pages.py).
# One publisher and one app entity across unbubble.my and thegreymirror.com
# (2026-12-15): unbubble.my/ is the app's home; other pages reference #app.
ORG = COMPANY
APP_ID = f"{SITE}/#app"
APP = {"@type": "MobileApplication", "@id": APP_ID, "name": "Unbubble",
       "alternateName": ["Unbubble: Export Text Messages", "Unbubble iMessage Exporter"],
       "url": f"{SITE}/", "operatingSystem": "iOS",
       "applicationCategory": "UtilitiesApplication", "downloadUrl": STORE, "installUrl": STORE, "isAccessibleForFree": True,
       "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}, "publisher": {"@id": COMPANY["@id"]},
       "sameAs": ["https://www.wikidata.org/wiki/Q142275629", "https://github.com/justlayme/unbubble", STORE]}
CHECKED_TXT = datetime.date.fromisoformat(cmp.CHECKED).strftime('%B %-d, %Y')

def hub_crumbs(name):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Unbubble", "item": f"{SITE}/"},
        {"@type": "ListItem", "position": 2, "name": name}]}

def compare_crumbs(name):
    c = crumbs(name); c["itemListElement"][1]["item"] = f"{SITE}/compare"; c["itemListElement"][1]["name"] = "Comparisons"; return c

def faq_ld(faq):
    return {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}

def sources_html(sources):
    li = "".join(f'<li><a href="{esc(u)}" rel="nofollow noopener">{esc(n)}</a></li>' for n, u in sources)
    return f'<h2>Sources</h2><p class="crumbs mono">Checked {CHECKED_TXT}</p><ul class="sources srcs">{li}</ul><p class="sources">Prices and plans change. If something here is out of date, open an issue on <a href="https://github.com/justlayme/unbubble/issues">GitHub</a> and we will correct it.</p>'

def article_ld(slug, title, desc, about):
    return {"@type": "Article", "headline": title, "description": desc, "url": f"{SITE}/{slug}", "datePublished": cmp.CHECKED,
            "dateModified": cmp.CHECKED, "author": ORG, "publisher": ORG, "about": about, "mentions": APP}

for c in cmp.COMPARE:
    name = c["title"].split(": ")[0]
    head = f'<tr><th scope="col"></th><th scope="col">Unbubble</th><th scope="col">{esc(c["competitor"])}</th></tr>'
    rows = "".join(f'<tr><th scope="row">{esc(k)}</th><td>{esc(u)}</td><td>{esc(t)}</td></tr>' for k, u, t in c["rows"])
    body = "".join(f"<h2>{esc(h)}</h2><p>{esc(t)}</p>" for h, t in c["body"])
    faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in c["faq"])
    others = [o for o in cmp.COMPARE if o is not c]
    rel = "".join(f'<li><a href="/{o["slug"]}">{esc(o["title"].split(": ")[0])}</a></li>' for o in others)
    rel += f'<li><a href="/{cmp.BEST_PDF["slug"]}">{esc(cmp.BEST_PDF["title"])}</a></li>'
    xn, xu, xt = c["cross"]
    main = f"""<p class="crumbs mono"><a href="/compare">Comparisons</a> / {esc(name)}</p>
<h1>{c['h1']}</h1>
<p class="lede">{esc(c['lede'])}</p>
<p class="crumbs mono">Checked <time datetime="{cmp.CHECKED}">{CHECKED_TXT}</time></p>
<a class="btn" href="{STORE}">Get Unbubble free</a>
<h2>At a glance</h2><div class="tablewrap"><table class="cmp"><thead>{head}</thead><tbody>{rows}</tbody></table></div>
<h2>Choose {esc(c['competitor'])} if</h2><p>{esc(c['pick_them'])}</p>
<h2>Choose Unbubble if</h2><p>{esc(c['pick_us'])}</p>
{body}
{film()}
<h2>Questions</h2>{faq}
<a class="btn" href="{STORE}">Get Unbubble free</a>
<p class="cross">{esc(xt)} <a href="{esc(xu)}">Learn about {esc(xn)}</a></p>
{sources_html(c['sources'])}
<h2>More comparisons</h2><ul class="related">{rel}</ul>"""
    ld = {"@context": "https://schema.org", "@graph": [
        article_ld(c["slug"], c["title"], c["desc"], [APP, {"@type": "SoftwareApplication", "name": c["competitor"]}]),
        faq_ld(c["faq"]), compare_crumbs(name)]}
    (OUT / f"{c['slug']}.html").write_text(shell(c["slug"], c["title"], c["desc"], main, ld))

b = cmp.BEST_PDF
opts = "".join(f'<li><strong>{esc(n)}</strong><br>{esc(t)}' + (f' <a href="{esc(u)}"' + ('' if u.startswith('/') else ' rel="nofollow noopener"') + '>More</a>' if u else '') + '</li>' for n, t, u in b["options"])
paid = "".join(f'<li><a href="{u}">{esc(n)}</a>: {esc(t)}</li>' for n, t, u in b["not_free"])
faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in b["faq"])
rel = "".join(f'<li><a href="/{o["slug"]}">{esc(o["title"].split(": ")[0])}</a></li>' for o in cmp.COMPARE)
rel += '<li><a href="/export-imessage-to-pdf">How to export iMessage to PDF</a></li><li><a href="/print-text-messages-from-iphone">How to print text messages from iPhone</a></li>'
main = f"""<p class="crumbs mono"><a href="/guides">Guides</a> / Free iPhone texts to PDF</p>
<h1>{b['h1']}</h1>
<p class="lede">{esc(b['lede'])}</p>
<p class="crumbs mono">Checked <time datetime="{cmp.CHECKED}">{CHECKED_TXT}</time></p>
<h2>Actually free</h2><ol class="steps">{opts}</ol>
<h2>Free to try, paid to finish</h2><ul class="sources">{paid}</ul>
{film()}
<h2>Questions</h2>{faq}
<a class="btn" href="{STORE}">Get Unbubble free</a>
<p class="cross">Have the whole conversation as a file? <a href="{esc(cmp.utm(cmp.GM, 'best_free_pdf'))}">The Grey Mirror</a> reads it end to end and shows the patterns in it, and <a href="{esc(cmp.utm(cmp.TX, 'best_free_pdf'))}">Textimony</a> turns it into numbered evidence for a case. Both are from the makers of Unbubble, and both are optional.</p>
{sources_html(b['sources'])}
<h2>Related</h2><ul class="related">{rel}</ul>"""
ld = {"@context": "https://schema.org", "@graph": [
    article_ld(b["slug"], b["title"], b["desc"], {"@type": "Thing", "name": "Exporting iPhone text messages to PDF"}),
    {"@type": "ItemList", "name": "Free ways to export iPhone texts to PDF", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n} for i, (n, _, _) in enumerate(b["options"])]},
    faq_ld(b["faq"]), crumbs("Free iPhone texts to PDF")]}
(OUT / f"{b['slug']}.html").write_text(shell(b["slug"], b["title"], b["desc"], main, ld))

HUB_FAQ = [("Which guide should I start with?", "If your messages are on an iPhone, start with how to export text messages from iPhone. For Apple Notes, start with how to export all Apple Notes at once."),
           ("Are the tools in these guides free?", "Yes. Unbubble exports iMessage and SMS conversations to PDF or CSV for free, and Unbubble Notes exports Apple Notes from Safari on your iPhone."),
           ("Do I need a Mac or PC?", "No. Every guide here works from the iPhone itself.")]
hub_faq_html = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in HUB_FAQ)
CMP_ALL = [cmp.BEST_PDF] + cmp.COMPARE
cmp_items = "".join(f'<li><a href="/{c["slug"]}"><strong>{esc(c["title"])}</strong><br><span>{esc(c["desc"])}</span></a></li>' for c in CMP_ALL)
items = "".join(f'<li><a href="/{p["slug"]}"><strong>{esc(p["title"].split(" | ")[0])}</strong><br><span>{esc(p["desc"])}</span></a></li>' for p in PAGES)
hub = f"""<h1>Guides: <em>get your words out.</em></h1>
<p class="lede">How to export iPhone messages and Apple Notes, save texts for a case, and make AI write like you, with Unbubble and Lect.</p>
<p class="crumbs mono">Updated <time datetime="{UPDATED}">{datetime.date.fromisoformat(UPDATED).strftime('%B %-d, %Y')}</time></p>
<ul class="related">{items}</ul>
<h2 id="compare">Comparisons</h2>
<p>How Unbubble stacks up against other ways to get messages off an iPhone, including when another tool is the better choice. <a href="/compare">See them all in one table</a>.</p>
<ul class="related">{cmp_items}</ul>
<h2>Questions</h2>{hub_faq_html}"""
ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Unbubble guides", "url": f"{SITE}/guides", "dateModified": UPDATED,
      "hasPart": [{"@type": "WebPage", "url": f"{SITE}/{p['slug']}", "name": p["title"]} for p in PAGES + CMP_ALL]}
ld = {"@context": "https://schema.org", "@graph": [{k: v for k, v in ld.items() if k != "@context"},
      {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in HUB_FAQ]},
      hub_crumbs("Guides")]}
(OUT / "guides.html").write_text(shell("guides", "Guides: Export iMessage, Texts and Apple Notes | Unbubble",
    "Step-by-step guides to export iMessage to PDF or CSV, save texts for court and export Apple Notes, plus Unbubble compared with TextPort, iMazing and others.", hub, ld))

# 2026-12-23: /compare, one table over every comparison page. It only restates
# rows the comparison pages already carry, so there is one place to re-check.
def cell(c, *labels):
    for label in labels:
        for k, _, t in c["rows"]:
            if k == label:
                return t
    raise SystemExit(f"{c['slug']}: no row named {labels}")
def price(c):
    rows = [(k, t) for k, _, t in c["rows"] if k.startswith("Price")]
    return rows[0][1] if len(rows) == 1 else " ".join(f"{k.removeprefix('Price ').capitalize().replace('iphone', 'iPhone')}: {t}." for k, t in rows)
cmp_rows = f'<tr><th scope="row">Unbubble</th><td>{esc(cmp.UB["runs"])}</td><td>{esc(cmp.UB["price"])}</td><td>{esc(cmp.UB["formats"])}</td></tr>'
cmp_rows += "".join(f'<tr><th scope="row"><a href="/{c["slug"]}">{esc(c["competitor"])}</a></th><td>{esc(cell(c, "Runs on"))}</td><td>{esc(price(c))}</td><td>{esc(cell(c, "Formats", "Export formats"))}</td></tr>' for c in cmp.COMPARE)
picks = "".join(f'<li><strong>{esc(c["competitor"])}</strong><br>{esc(c["pick_them"])} <a href="/{c["slug"]}">Unbubble vs {esc(c["competitor"])}</a></li>' for c in cmp.COMPARE)
CMP_FAQ = [("What is the best app to export iPhone text messages?", "With only an iPhone and one conversation, Unbubble: it is free, needs no computer and is open source. For WhatsApp and other chat apps, or every conversation at once from a Mac or PC, one of the other tools here fits better."),
           ("Which iPhone message exporters are free?", "Unbubble on the iPhone, TextPort's desktop apps for Mac and Windows, and imessage-exporter on the command line. iMazing and Decipher TextMessage are paid, with free trials.")]
cmp_faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in CMP_FAQ)
CMP_TITLE = "iPhone Message Exporters Compared: Price and Formats"
CMP_DESC = "Unbubble, TextPort, iMazing, Decipher TextMessage and imessage-exporter side by side: where each runs, what it costs and which files it makes."
compare = f"""<p class="crumbs mono"><a href="/guides">Guides</a> / Comparisons</p>
<h1>iPhone message exporters, <em>compared.</em></h1>
<p class="lede">Five ways to get a conversation off an iPhone, and who each one suits. We make Unbubble, so every page lists its sources and says when another tool is the better choice.</p>
<p class="crumbs mono">Checked <time datetime="{cmp.CHECKED}">{CHECKED_TXT}</time></p>
<div class="tablewrap"><table class="cmp"><thead><tr><th scope="col">Tool</th><th scope="col">Runs on</th><th scope="col">Price</th><th scope="col">Formats</th></tr></thead><tbody>{cmp_rows}</tbody></table></div>
<h2>When another tool fits better</h2><ul class="sources">{picks}</ul>
<h2>Only want the free ones?</h2><p><a href="/{cmp.BEST_PDF['slug']}">{esc(cmp.BEST_PDF['title'])}</a> goes through the free ways to turn iPhone texts into a PDF.</p>
{film()}
<h2>Questions</h2>{cmp_faq}
<a class="btn" href="{STORE}">Get Unbubble free</a>"""
ld = {"@context": "https://schema.org", "@graph": [
    {"@type": "CollectionPage", "name": CMP_TITLE, "description": CMP_DESC, "url": f"{SITE}/compare", "dateModified": cmp.CHECKED, "publisher": ORG, "about": APP},
    {"@type": "ItemList", "name": "iPhone message exporter comparisons", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "url": f"{SITE}/{c['slug']}", "name": c["title"]} for i, c in enumerate(CMP_ALL)]},
    faq_ld(CMP_FAQ), hub_crumbs("Comparisons")]}
(OUT / "compare.html").write_text(shell("compare", CMP_TITLE, CMP_DESC, compare, ld))

# 2026-12-08: unbubble.my/ is a real home page (it used to 301 to /messages).
HOME_FAQ = [("What is Unbubble?", "Free tools from Wentropy Labs for getting your own words out of an iPhone: Unbubble exports iMessage and SMS conversations to PDF or CSV, Unbubble Notes exports Apple Notes, and Lect turns the messages you sent into a writing-style prompt for AI."),
            ("Is Unbubble free?", "Yes. The iPhone app and its PDF, CSV and attachment exports are free, with no subscription, account or paid unlock."),
            ("Do I need a computer?", "No. Unbubble works on the iPhone through an Apple Shortcut you approve, and Unbubble Notes runs from Safari on the iPhone."),
            ("Is it open source?", "Yes. Unbubble's source code is public under GPL-3.0.")]
tools = [("Unbubble", "Export an iMessage or SMS conversation to a numbered PDF, a CSV, or a ZIP with the photos. On the iPhone, free, open source.", "/messages", "Export messages"),
         ("Unbubble Notes", "Export every Apple Note at once to Markdown with folders, PDF, CSV, JSON or text, from Safari on the iPhone.", "/notes", "Export notes"),
         ("Lect", "Learns how you write from the messages you sent and gives you a style prompt for ChatGPT, Claude or any assistant. New: Lect for iPhone is on the App Store.", "/AI", "Write like you")]
tool_html = "".join(f'<li><a href="{u}"><strong>{esc(n)}</strong><br><span>{esc(t)}</span><br><span class="mono">{esc(c)} →</span></a></li>' for n, t, u, c in tools)
start = ["export-text-messages-from-iphone", "export-imessage-to-pdf", "text-messages-for-court", "export-apple-notes"]
start_html = "".join(f'<li><a href="/{sl}">{esc(by_slug[sl]["title"].split(" | ")[0])}</a></li>' for sl in start if sl in by_slug)
start_html += f'<li><a href="/{cmp.BEST_PDF["slug"]}">{esc(cmp.BEST_PDF["title"])}</a></li>'
cmp_html = "".join(f'<li><a href="/{c["slug"]}">{esc(c["title"].split(": ")[0])}</a></li>' for c in cmp.COMPARE)
home_faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in HOME_FAQ)
home = f"""<h1>Your words, <em>out of the bubble.</em></h1>
<p class="lede">Free tools for getting your messages and notes off an iPhone, in files you keep. No Mac, no PC, no account, no subscription.</p>
<a class="btn" href="{STORE}">Get Unbubble free on the App Store</a>
{film(auto=True)}
<h2>The tools</h2><ul class="related">{tool_html}</ul>
<h2>Start here</h2><ul class="related">{start_html}</ul>
<h2>How Unbubble compares</h2><p>Side by side with the other ways to export iPhone messages, including when another tool fits better.</p><ul class="related">{cmp_html}</ul>
<p class="go"><a href="/compare">All comparisons in one table</a></p>
<p class="go"><a href="/guides">All guides</a></p>
<h2>After the export</h2>
<p>Unbubble is free and stays free. If you want more from a conversation, the same company makes two optional products:</p>
<ul class="related"><li><a href="{esc(cmp.utm(cmp.GM, 'home'))}"><strong>The Grey Mirror</strong><br><span>Reads a whole conversation and shows the patterns in it: who reaches out, how replies change, where things turned.</span></a></li>
<li><a href="{esc(cmp.utm(cmp.TX, 'home'))}"><strong>Textimony</strong><br><span>For a custody, divorce or harassment case: finds the messages that matter and numbers them as exhibits.</span></a></li></ul>
<h2>Questions</h2>{home_faq}"""
ld = {"@context": "https://schema.org", "@graph": [
    {"@type": "WebSite", "@id": f"{SITE}/#website", "name": "Unbubble", "url": f"{SITE}/", "publisher": {"@id": COMPANY["@id"]}, "about": {"@id": APP_ID}},
    ORG,
    dict(APP, **{"license": "https://www.gnu.org/licenses/gpl-3.0.html", "publisher": ORG}),
    faq_ld(HOME_FAQ)]}
(OUT / "index.html").write_text(shell("", "Unbubble: Free iPhone Message and Apple Notes Exporter",
    "Export iMessage and text conversations to PDF or CSV and every Apple Note to Markdown, free on your iPhone. No Mac, no account. Open source, from Wentropy Labs.", home, ld, og_type="website"))

# /messages and /notes are written by hand; only their film comes from here.
for f in ("messages", "notes"):
    page = (OUT / f"{f}.html").read_text()
    page = re.sub(r"/\* film \*/.*?/\* /film \*/\n", "", page, flags=re.S).replace("</style>", FILM_CSS + "\n</style>", 1)
    page = re.sub(r"<!-- film -->.*?<!-- /film -->\n\n", "", page, flags=re.S)
    block = f'<!-- film -->\n<section id="film">\n  <div class="wrap">\n{film(auto=True)}\n  </div>\n</section>\n<!-- /film -->\n\n'
    assert page.count('<section id="formats">') == 1, f
    (OUT / f"{f}.html").write_text(page.replace('<section id="formats">', block + '<section id="formats">'))

# The app pages (AI/app, notes/app) are noindex, so they stay out of the sitemap.
urls = ["", "messages", "notes", "AI", "guides", "compare"] + [p["slug"] for p in PAGES] + [c["slug"] for c in CMP_ALL]

# lastmod is the day a page's own content last changed, never the build date: a
# sitemap that moves every date on every build teaches crawlers to ignore them.
# Lect pages are not in this repository, so they keep the date already published.
_old = dict(re.findall(r"<loc>https://unbubble\.my/([^<]*)</loc><lastmod>([^<]+)</lastmod>", (OUT / "sitemap.xml").read_text()))
def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout.strip()
def lastmod(u):
    f = str(OUT / f"{u or 'index'}.html")
    if git("status", "--porcelain", "--", f):
        return TODAY
    return git("log", "-1", "--format=%cs", "--", f) or _old.get(u, TODAY)
(OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    + "".join(f"  <url><loc>{SITE}/{u}</loc><lastmod>{lastmod(u)}</lastmod></url>\n" for u in urls) + "</urlset>\n")

# 2026-12-23: llms-full.txt is the text of every guide and comparison in one file,
# from the same data as the pages, so it cannot drift from them.
def md_faq(faq): return "\n\n".join(f"### {q}\n{a}" for q, a in faq)
def plain(s): return html.unescape(re.sub(r"<[^>]+>", "", s))
full = ["# Unbubble: full text", "> Every guide and comparison on unbubble.my in one file. The short index is https://unbubble.my/llms.txt.",
        "## What Unbubble is", md_faq(HOME_FAQ), "Get Unbubble for iPhone (free): " + STORE]
for p in PAGES:
    full += [f"## {plain(p['title'].split(' | ')[0])}", f"URL: {SITE}/{p['slug']}", p["lede"],
             "\n".join(f"{i + 1}. {t}" for i, t in enumerate(p["steps"])),
             "\n\n".join(f"### {h}\n{t}" for h, t in p["body"]), md_faq(p["faq"])]
full += [f"## {CMP_TITLE}", f"URL: {SITE}/compare", f"Checked {CHECKED_TXT}. Published by the makers of Unbubble.", md_faq(CMP_FAQ)]
for c in cmp.COMPARE:
    n = c["competitor"]
    full += [f"## {c['title']}", f"URL: {SITE}/{c['slug']}", c["lede"],
             f"| | Unbubble | {n} |\n| --- | --- | --- |\n" + "\n".join(f"| {k} | {u} | {t} |" for k, u, t in c["rows"]),
             f"### Choose {n} if\n{c['pick_them']}", f"### Choose Unbubble if\n{c['pick_us']}",
             "\n\n".join(f"### {h}\n{t}" for h, t in c["body"]), md_faq(c["faq"]),
             "Sources: " + "; ".join(f"{a} {u}" for a, u in c["sources"])]
full += [f"## {b['title']}", f"URL: {SITE}/{b['slug']}", b["lede"], "\n".join(f"- {n}: {t}" for n, t, _ in b["options"]),
         "\n".join(f"- {n} (paid): {t}" for n, t, _ in b["not_free"]), md_faq(b["faq"])]
(OUT / "llms-full.txt").write_text("\n\n".join(x for x in full if x) + "\n")
print("built", len(PAGES) + 2, "pages;", len(urls), "sitemap urls")
