#!/usr/bin/env python3
"""Builds unbubble.my's guide pages (site/public/<slug>.html), the /guides hub, sitemap.xml,
llms-full.txt and ai.txt. Run from unbubble-publish/site:  python3 build-guides.py
Every claim here is something the apps actually do (see messages.html, notes.html, AI.html).

tutorials.py       the four long message guides
compare_pages.py   the comparison pages
appstore.py        App Store links with campaign tokens, version facts, the rating line
content_dates.py   the date each page's own words last changed"""
import html, json, datetime, pathlib, re, sys
import appstore, compare_pages as cmp, content_dates, tutorials
from appstore import APP_URL, SOURCE, WINDOWS, day, store
from tutorials import fig, img, pair, SHOTS

SITE = "https://unbubble.my"
STORE = "app-store"  # a guide's button target; becomes store(<its slug>) when the page is built
OUT = pathlib.Path("public")

PAGES = [
  dict(slug="export-text-messages-to-csv",
    title="Export Text Messages to CSV or Excel from iPhone | Unbubble",
    desc="Save an iPhone text conversation as a CSV that opens in Excel, Numbers or Google Sheets: one message per row with timestamp, sender, direction and text. Free.",
    h1="Export text messages to CSV or Excel from an iPhone", tagline="One row per message.",
    lede="Unbubble saves a conversation as a CSV file with the time, sender, direction and text of every message, ready for Excel, Numbers or Google Sheets. It is free and works on the iPhone itself.",
    steps=["Install Unbubble free. It needs iOS 26 or later.",
           "Tap Start export and add its Shortcut the first time.",
           "Pick a conversation with one other person and leave the app open while it reads.",
           "If you want the photos and files as well, tap Add photos and files.",
           "Tap CSV, or CSV with attachments for a ZIP that also holds the files.",
           "Save it to Files, AirDrop it or email it, then open it in your spreadsheet app."],
    sections=[("What each column holds",
        tutorials.table(["Column", "What it holds", "Example"], [
            ["Timestamp", "Date, time and time zone together", "2016-01-01T10:30:29-06:00"],
            ["Date", "The day on its own, for sorting and grouping", "2016-01-01"],
            ["Time", "24-hour time, to the second", "10:30:29"],
            ["Sender", "The name from your contacts", "Sam Rivera"],
            ["Direction", "Sent, Received or Unknown", "Received"],
            ["Type", "Message or Reaction", "Message"],
            ["Message", "The text", "How did the interview go?"],
            ["Attachments", "The file's path inside the ZIP", "attachments/2016-01-01 13.30.35 IMG_2174.png"]])
        + f'<p><a href="{tutorials.SAMPLE_CSV}" download>Download a sample CSV</a> (2.3 MB, 20,049 made-up messages) to see how your spreadsheet app handles a long one.</p>'),
      ("Things you can do with it", tutorials.ul(
            "Filter by Sender or Direction to see one side of the conversation.",
            "Make a pivot table of Date by Direction to count messages per day or month.",
            "Search the Message column for a word, a place or an amount.",
            "Filter Type to Message to leave reactions out of a count.")),
      ("Opening the file", "<p>The CSV is saved as UTF-8 with a marker at the start, so accents and emoji open correctly in Excel. A message that begins with a sign such as = or + gets an apostrophe in front, so a spreadsheet shows it as text and never runs it as a formula.</p>"),
      ("CSV with attachments", "<p>This is a ZIP holding Messages.csv and an attachments folder with the photos, videos and files that are still on the phone. Each row names its own file.</p>")],
    faq=[("Can I open it in Excel?", "Yes. CSV opens in Excel, Numbers and Google Sheets."),
         ("Is the CSV export free?", "Yes. PDF, CSV and attachment exports are free, with no subscription, account or purchase."),
         ("Where is the CSV saved?", "On your iPhone. It leaves the phone only when you save it elsewhere or share it."),
         ("Can I export only some dates?", "Yes. Turn on Only export some dates when the reading is done.")],
    cta=("Get Unbubble free", STORE), related=["export-text-messages-from-iphone", "export-imessage-to-pdf", "export-imessage-without-computer", "print-text-messages-from-iphone", "text-messages-for-court"]),

  dict(slug="export-imessage-without-computer",
    title="Export iMessages Without a Mac or PC | Unbubble",
    desc="Most iMessage exporters need a computer and a backup. Unbubble exports a conversation from the iPhone itself: no Mac, no PC, no cable, no account.",
    h1="How to export iMessages without a Mac or PC", tagline="No cable. No backup. No account.",
    lede="Desktop exporters read an iPhone backup on a computer. Unbubble works on the iPhone or iPad: an Apple Shortcut you approve reads the conversation, and the app builds a PDF or CSV on the phone.",
    steps=["Install Unbubble on your iPhone or iPad. It needs iOS 26 or later.",
           "Tap Start export and add the Shortcut from Apple's page the first time.",
           "Pick a conversation with one other person and tap Always Allow when iPhone asks.",
           "Leave the app open, unlocked and plugged in while it reads.",
           "Tap PDF or CSV, then save the file or share it."],
    sections=[("How it works with no computer",
        "<p>iPhone apps can't read Messages. Apple's Shortcuts app can, with your permission. Unbubble asks its Shortcut for one stretch of time after another, and the Shortcut hands back what it finds. The app keeps only the conversation you picked and drops the rest as it arrives.</p>"
        "<p>The two talk over 127.0.0.1, the address a device uses for itself, so the messages never leave the phone. That is also why iPhone asks to allow a connection to 127.0.0.1 the first time.</p>" + fig("app-reading", "Unbubble reading a made-up conversation back to 2020.")),
      ("Phone or computer: which suits you?", tutorials.table(["", "On the iPhone", "With a computer"], [
            ["You need", "The phone and time to leave it open", "A Mac or PC, often a cable, often a backup first"],
            ["What you can export", "One conversation at a time, with one other person", "Usually every conversation, group chats included"],
            ["Good when", "You need one conversation today", "You want an archive of everything"]])
        + f'<p>If a computer suits you better, <a href="{WINDOWS}">Unbubble for Windows</a> is free and open source too, and <a href="/compare">the comparison table</a> covers the other tools.</p>')],
    faq=[("Do I need iCloud or a backup?", "No. The Shortcut reads the conversation from Messages on the iPhone."),
         ("Is Unbubble open source?", "Yes. It is under the GPL-3.0 license and its source code is public, so anyone can check what it does with your messages."),
         ("Where do my messages go?", "Nowhere. The app has no server. The exported file stays on your phone until you save or share it."),
         ("What if my iPhone can't run iOS 26?", "The iPhone app can't export on an earlier version. On a Windows PC you can use the free Unbubble app for Windows instead.")],
    cta=("Get Unbubble free", STORE), related=["export-imessage-to-pdf", "export-text-messages-from-iphone", "export-text-messages-to-csv", "print-text-messages-from-iphone", "text-messages-for-court"]),

  dict(slug="export-apple-notes-to-markdown",
    title="Export Apple Notes to Markdown with Folders from iPhone",
    desc="Export every Apple Note to Markdown files sorted into your Notes folders, with titles and dates, straight from your iPhone. Also PDF, CSV, JSON or text. No Mac.",
    h1="Export Apple Notes to Markdown from an iPhone", tagline="Every note, in its folder.",
    lede="Apple Notes has no export-all button. Unbubble Notes exports the whole library from your iPhone as a ZIP of Markdown files, one per note, in your Notes folders.",
    steps=["Open unbubble.my/notes/app in Safari on your iPhone.",
           "Add the Unbubble Notes Export shortcut.",
           "Tap Export my notes and approve the prompts.",
           "Download Markdown, PDF, CSV, JSON or text."],
    body=[("What you get", "One .md file per note, sorted into the same folders as in Notes, with the title and the created and modified dates at the top. Drop the folder into Obsidian, a Git repo, or any Markdown editor."),
          ("What doesn't come over", "Shortcuts skips locked notes, and formatting and attachments aren't carried into the text export. iOS won't hand over a note with more than 10 MB of photos or files in it; the export goes around it and tells you the day it was made.")],
    faq=[("Do I need a Mac?", "No. Everything runs from your iPhone."),
         ("Can I import it into Obsidian?", "Yes. The export is a folder of plain Markdown files."),
         ("Where do my notes go?", "To your private Unbubble Notes workspace so you can download them. Idle workspaces are deleted after 60 days, and you can delete it any time.")],
    cta=("Export my notes", "/notes/app"), related=["export-apple-notes", "apple-notes-to-obsidian", "export-apple-notes-to-pdf"]),
  dict(slug="export-apple-notes",
    title="How to Export All Apple Notes from iPhone at Once (Free)",
    desc="Export every Apple Note on your iPhone at once to Markdown, PDF, CSV, JSON or text, with folders and dates kept. Works in Safari, no Mac or PC needed.",
    h1="How to export all Apple Notes from an iPhone", tagline="Every note, all at once.",
    lede="Apple Notes can share one note at a time. Unbubble Notes exports the whole library from your iPhone in one go, in the format you choose, with folders and dates kept.",
    steps=["Open unbubble.my/notes/app in Safari on your iPhone.",
           "Add the Unbubble Notes Export Shortcut once. You can open and read it before it runs.",
           "Tap Export my notes and allow the Shortcut to read your notes.",
           "Keep Shortcuts open while a long library sends. It takes a few minutes.",
           "Back in Safari, download Markdown, PDF, CSV, JSON or plain text."],
    body=[("How to copy all notes from an iPhone", "Notes has no select-all for sharing, so copying every note by hand means opening each one. The Shortcut below does it in one run: it reads every note iOS will hand it, in every folder, and the text export puts them all in one file you can copy from."),
          ("Formats", "Markdown is a ZIP with one file per note, in your Notes folders, with the title and dates at the top. PDF puts every note on its own page. CSV gives one row per note with title, folder, created, modified and text. JSON is for scripts. Text puts everything in one searchable file."),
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
    h1="Export Apple Notes to PDF on an iPhone", tagline="All your notes in one file.",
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
    h1="Move Apple Notes to Obsidian from an iPhone", tagline="Folders and all.",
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
@media (max-width:480px){header nav{flex-basis:100%;margin:0 -.4rem;gap:0;justify-content:space-between}header nav a{padding:0 .4rem}}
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
# Everything newer than the Lect guides, which keep the sheet above.
GUIDE_CSS = """
.tagline{font:400 clamp(1.4rem,3.4vw,1.9rem)/1.2 var(--serif);color:var(--paper-dim);margin:-.4rem 0 1.4rem}
.answer{font-size:1.15rem;color:var(--paper);border-left:3px solid var(--signal);padding-left:1rem;margin:0 0 1.4rem}
main p a,main li a{text-underline-offset:3px}ul.plain{padding-left:1.2rem;color:var(--paper-dim)}ul.plain li{margin:.55rem 0}ul.plain strong,p strong{color:var(--paper);font-weight:600}
code{font-family:var(--mono);font-size:.86em;background:#0d0f11;border:1px solid var(--line);padding:.1em .35em;overflow-wrap:anywhere}
ol.steps strong{display:block;color:var(--paper);font-weight:600}ol.steps li.shot{display:grid;grid-template-columns:minmax(0,1fr) 190px;gap:1.5rem;align-items:start}ol.steps li.shot img{width:100%;height:auto;border:1px solid var(--line);border-radius:18px}
.paper{margin:1.6rem 0}.paper img{display:block;width:100%;max-width:520px;height:auto;border:1px solid var(--line)}.paper.two div{display:grid;grid-template-columns:1fr 1fr;gap:1rem}.paper img[src*="/app-"]{max-width:240px;border-radius:18px}.paper figcaption{margin-top:.7rem;color:var(--mute);font-size:.94rem}
.links{display:flex;flex-wrap:wrap;gap:0 1.4rem;margin:0 0 1rem;color:var(--paper-dim)}.links a{display:inline-flex;align-items:center;min-height:44px}.rating{color:var(--mute);font-size:.94rem}
.glance{border:1px solid var(--line);padding:.4rem 1.2rem 1rem;margin:2rem 0}.glance h2{margin:1rem 0 .6rem}.glance dl{display:grid;grid-template-columns:8.5rem minmax(0,1fr);gap:.55rem 1rem;margin:0}.glance dt{color:var(--mute)}.glance dd{margin:0;color:var(--paper-dim)}
@media (min-width:640px){.related.tight{grid-template-columns:1fr 1fr}}
@media (max-width:560px){ol.steps li{padding-left:2.4rem}ol.steps li.shot{grid-template-columns:1fr}ol.steps li.shot img{max-width:210px}.paper.two div{gap:.5rem}.glance dl{grid-template-columns:1fr;gap:.1rem}.glance dd{margin-bottom:.6rem}table.cmp{min-width:34rem}}"""

def esc(s): return html.escape(s, quote=True)

# 2026-12-25: the 30 second film (source in /film). On the home and /messages pages it plays
# silently in view, on computers only: a phone never fetches the video before a tap, because a
# browser can't be relied on to say it is on a cellular plan. Elsewhere it always waits for a tap.
# The page about the film, and the only one with VideoObject markup, is /film.
FILM_CSS = """/* film */
.film{margin:2rem 0;position:relative}.film a,.film>video{display:block;position:relative;width:100%;aspect-ratio:16/9;border:1px solid var(--line);background:#000;overflow:hidden}.film>video{height:auto}
.film a img,.film a video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.film a video{opacity:0}.film a video.on{opacity:1}
.film-play{position:absolute;left:.8rem;bottom:.8rem;display:inline-flex;align-items:center;min-height:44px;padding:0 1rem;background:var(--paper);color:var(--ink);font-weight:500}.film a:hover .film-play{background:var(--signal)}
.film .film-pause{position:absolute;right:.8rem;top:.8rem;min-height:44px;padding:0 1rem;background:var(--ink);color:var(--paper);border:1px solid var(--line);cursor:pointer}
.film figcaption{margin-top:.7rem;color:var(--paper-dim);font-size:.97rem}.film figcaption a{display:inline;border:0;background:none;overflow:visible;text-decoration:underline}.film.watch>video{height:auto;object-fit:contain}
@media (max-width:600px){.film>a,.film:not(.watch)>video{aspect-ratio:9/16;max-width:340px;margin-inline:auto}.film .film-pause{right:calc(50% - min(50%,170px) + .8rem)}.film figcaption{max-width:340px;margin-inline:auto}}
/* /film */"""
FILM_LD = {"@type": "VideoObject", "name": "Free Your Texts: the Unbubble film",
           "description": "Your old texts are buried in your phone and planning an escape. Unbubble, a free and open-source iPhone app, is the open door.",
           "thumbnailUrl": f"{SITE}/media/free-your-texts-wide.jpg", "uploadDate": "2026-12-25T18:00:00-06:00", "duration": "PT30S",
           "contentUrl": f"{SITE}/media/free-your-texts-30s-wide.mp4", "url": f"{SITE}/film", "publisher": {"@type": "Organization", "@id": "https://thegreymirror.com/#wentropy-labs", "name": "Wentropy Labs"}}
FILM_ALT = "Pixel text messages with eyes and legs run for an open door under the word RUN!"

def film(auto=False, first=False):
    """first: the poster is on the first screen, so it loads at once instead of lazily."""
    load = 'fetchpriority="high"' if first else 'loading="lazy"'
    return f"""<!-- film --><figure class="film" data-film="{'auto' if auto else 'tap'}"><a href="/media/free-your-texts-30s-wide.mp4" data-tall="/media/free-your-texts-30s-tall.mp4"><picture><source media="(max-width:600px)" srcset="/media/free-your-texts-tall.webp" width="720" height="1280"><img src="/media/free-your-texts-wide.webp" width="1280" height="720" {load} decoding="async" alt="{FILM_ALT}"></picture><span class="film-play mono">Play the 30 second film</span></a>
<figcaption>Your texts are planning an escape. Unbubble is free, with no paywall and no account, and <a href="{SOURCE}">the code is public</a>. <a href="/film">About the film</a>.</figcaption></figure>
<script src="/film.js" defer></script><!-- /film -->"""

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

def shared(s):
    """Marks a block many pages carry, so editing it moves no page's date (content_dates.py)."""
    return f"<!--shared-->{s}<!--/shared-->"

def after_export(slug):
    gm = utm("https://thegreymirror.com/", "after_export", slug)
    tx = utm("https://textimony.io/", "after_export", slug)
    return shared(f'<h2>After the export</h2><p>The file is yours to keep, and you never need anything else to make or use it. '
            f'Two optional tools from the same company start where an export ends: '
            f'<a href="{esc(gm)}">The Grey Mirror</a> reads a whole message history and shows who reaches out first, how reply times changed and where conflict and repair happened; '
            f'<a href="{esc(tx)}">Textimony</a> organizes messages for a custody, divorce or harassment case into a dated, source-linked timeline for review.</p>')

def links(slugs, tight=True):
    return f'<ul class="related{" tight" if tight else ""}">' + "".join(f'<li><a href="/{s}">{esc(short_title(s))}</a></li>' for s in slugs) + "</ul>"

LECT_SLUGS = set()

def og_card(slug):
    """Path, width and height of a page's social card."""
    if slug == "film":
        return "/media/free-your-texts-wide.jpg", 1280, 720
    if slug in LECT_SLUGS:
        return "/AI/og-lect.png", 1200, 630
    if slug == "guides":
        return "/og/unbubble-guides.png", 1200, 630
    return ("/og/unbubble-notes.png" if ("notes" in slug or "obsidian" in slug) else "/og/unbubble-messages.png"), 1200, 630

NAV = '<a href="/messages">Messages</a><a href="/notes">Notes</a><a href="/AI">Lect</a><a href="/guides">Guides</a><a href="/compare">Compare</a>'
# Safari on an iPhone shows its own install bar for the app named here.
BANNER = f'<meta name="apple-itunes-app" content="app-id={appstore.APP_NUMBER}">\n<meta name="robots" content="max-image-preview:large">\n'

def shell(slug, title, desc, body, ld, og_type="article"):
    url = f"{SITE}/{slug}" if slug else f"{SITE}/"
    path, width, height = og_card(slug)
    card = f"{SITE}{path}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{url}">
{'' if slug in LECT_SLUGS else BANNER}<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#050607">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="Unbubble">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:image" content="{card}">
<meta property="og:image:width" content="{width}">
<meta property="og:image:height" content="{height}">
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
<style>{CSS}{"" if slug in LECT_SLUGS else GUIDE_CSS}{chr(10) + FILM_CSS if 'class="film' in body else ""}</style>
<script src="/ga.js" defer></script>
</head>
<body>
<header><div class="wrap"><a class="brand" href="/"><img src="/favicon.svg" alt="" width="30" height="30">Unbubble</a>
<nav class="mono" aria-label="Site">{NAV}</nav></div></header>
<main class="wrap">
{re.sub(r"<!--/?(?:shared|rating|date)-->|<!-- /?film -->", "", body)}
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

def hub_crumbs(name):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Unbubble", "item": f"{SITE}/"},
        {"@type": "ListItem", "position": 2, "name": name}]}

def compare_crumbs(name):
    c = crumbs(name); c["itemListElement"][1]["item"] = f"{SITE}/compare"; c["itemListElement"][1]["name"] = "Comparisons"; return c

def faq_ld(faq):
    return {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}

def faq_html(faq):
    return "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)

# One publisher and one app entity across unbubble.my and thegreymirror.com
# (2026-12-15): unbubble.my/ is the app's home; other pages reference #app.
ORG = COMPANY
APP_ID = f"{SITE}/#app"
APP = {"@type": "MobileApplication", "@id": APP_ID, "name": "Unbubble",
       "alternateName": ["Unbubble: Export Text Messages", "Unbubble iMessage Exporter"],
       "url": f"{SITE}/", "operatingSystem": f"iOS {appstore.MIN_IOS} or later, iPadOS {appstore.MIN_IOS} or later", "softwareVersion": appstore.VERSION,
       "applicationCategory": "UtilitiesApplication", "downloadUrl": APP_URL, "installUrl": APP_URL, "isAccessibleForFree": True,
       "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}, "publisher": {"@id": COMPANY["@id"]},
       "sameAs": ["https://www.wikidata.org/wiki/Q142275629", SOURCE, APP_URL]}
# Named without its details where a page only mentions it.
APP_REF = {"@type": "MobileApplication", "@id": APP_ID, "name": "Unbubble", "url": f"{SITE}/", "operatingSystem": "iOS", "applicationCategory": "UtilitiesApplication",
           "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}}

def page_images(body):
    return [f"{SITE}{u}" for u in dict.fromkeys(re.findall(r'<img src="(/img/[^"]+)"', body))]

def article_ld(slug, title, desc, body, first, date, **more):
    images = page_images(body) or [SITE + og_card(slug)[0]]
    return {"@type": "Article", "headline": title, "description": desc, "url": f"{SITE}/{slug}", "mainEntityOfPage": f"{SITE}/{slug}", "image": images,
            "datePublished": first, "dateModified": date, "author": ORG, "publisher": ORG, **more}

def date_line(label, iso):
    return f'<!--date--><p class="crumbs mono">{label} <time datetime="{iso}">{day(iso)}</time></p><!--/date-->'

DATE = "%%DATE%%"
def dated(slug, title, desc, main):
    """The page's date, and its body with that date written in."""
    date = content_dates.date_for(slug, title, desc, main)
    return date, main.replace(DATE, date_line("Updated", date))

def sources_html(sources, checked):
    li = "".join(f'<li><a href="{esc(u)}" rel="nofollow noopener">{esc(n)}</a></li>' for n, u in sources)
    return f'<h2>Sources</h2><p class="crumbs mono">Read {day(checked)}</p><ul class="sources srcs">{li}</ul><p class="sources">Prices and plans change. If something here is out of date, open an issue on <a href="{SOURCE}/issues">GitHub</a> and we will correct it.</p>'

def step_parts(step):
    return step if isinstance(step, tuple) else ("", step, None)

def step_html(step):
    name, text, shot = step_parts(step)
    words = (f"<strong>{esc(name)}</strong>" if name else "") + esc(text)
    return f'<li class="shot"><div>{words}</div>{img(shot)}</li>' if shot else f"<li>{words}</li>"

def step_ld(i, step):
    name, text, shot = step_parts(step)
    return {"@type": "HowToStep", "position": i + 1, **({"name": name} if name else {}), "text": text, **({"image": f"{SITE}/img/{shot}.webp"} if shot else {})}

# The long tutorials come first: they are what most people arrive for.
_order = ["export-text-messages-from-iphone", "export-imessage-to-pdf", "print-text-messages-from-iphone", "text-messages-for-court"]
_tutorials = {t["slug"]: dict(t, cta=("Get Unbubble free", STORE), body=[], lede=t["answer"]) for t in tutorials.TUTORIALS}
PAGES = [_tutorials[s] for s in _order] + PAGES
MESSAGE_SLUGS = {p["slug"] for p in PAGES if p["cta"][1] == STORE}
PUBLISHED = "2026-12-03"  # every guide here was first published that day

# 2026-12-03 audit: fuller guides (facts from /messages and /notes).
LECT_UPDATED = "2026-12-03"
EXPANSIONS = {'export-apple-notes-to-markdown': {'body': [('What the Markdown export looks like',
                                              "A ZIP with one Markdown file per note, sorted into your Notes folders, with the note's title and its created and modified "
                                              'dates at the top of each file.')],
                                    'faq': [('Where do my notes go?',
                                             'To your private Unbubble Notes workspace, where you download the export. Notes stay there until you delete them, and idle '
                                             'workspaces are deleted after 60 days.'),
                                            ('Can I summarize or search my notes?',
                                             'Yes. Unbubble Notes can summarize your library, group notes by theme, pull out open to-dos and answer questions with the '
                                             'note each answer came from. AI analysis runs only when you ask for it.')]},
 'export-apple-notes-to-pdf': {'body': [('How the PDF is laid out',
                                         'Every note gets its own page with its title and dates, all in one file you can print, search or share from your iPhone.')],
                               'faq': [('Can I also get Markdown or CSV?', 'Yes. The same export offers Markdown, CSV, JSON and plain text as well as PDF.'),
                                       ('What happens to my notes after the export?',
                                        'They stay in your private Unbubble Notes workspace until you delete them; idle workspaces are removed after 60 days.')]},
 'apple-notes-to-obsidian': {'body': [('Folders and dates carry over',
                                       'Each note becomes its own Markdown file inside the folder it had in Apple Notes, with its title and created and modified dates '
                                       'at the top, so the vault keeps your structure.')],
                             'faq': [('Do I need the Obsidian importer or a Mac?',
                                      'No. The export runs from your iPhone in Safari; unzip the Markdown download and put the folder in your vault.'),
                                     ('Which formats can I download besides Markdown?', 'PDF, CSV, JSON and plain text, from the same export.')]},
 'export-apple-notes': {'body': [],
                        'faq': [('Do my notes stay private?',
                                 'They go to your private Unbubble Notes workspace and stay until you delete them. AI analysis runs only when you ask, with codes, '
                                 'addresses and card numbers stripped first.')]}}
for _page in PAGES:
    _more = EXPANSIONS.get(_page["slug"], {})
    _page["body"] = list(_page.get("body", [])) + list(_more.get("body", []))
    _page["faq"] = list(_page["faq"]) + list(_more.get("faq", []))

# Lect lives in a private repository; its guides join only when linked here. A build without them
# would take three live pages out of the sitemap and llms-full.txt, so it has to be asked for.
try:
    import lect_guides
    for _page in lect_guides.PAGES:
        _more = getattr(lect_guides, 'EXPANSIONS', {}).get(_page['slug'], {})
        _page['body'] = list(_page['body']) + list(_more.get('body', []))
        _page['faq'] = list(_page['faq']) + list(_more.get('faq', []))
    PAGES = PAGES + lect_guides.PAGES
    LECT_SLUGS.update(page['slug'] for page in lect_guides.PAGES)
except ImportError:
    if "--without-lect" not in sys.argv:
        sys.exit("lect_guides.py is not linked here (see .gitignore). Link it, or pass --without-lect for a build that is not published.")
by_slug = {p["slug"]: p for p in PAGES}
CMP_ALL = [cmp.BEST_PDF] + cmp.COMPARE
_names = {**{p["slug"]: p["title"].split(" | ")[0] for p in PAGES}, **{c["slug"]: c["title"].split(": ")[0] for c in CMP_ALL}, "compare": "All exporters in one table"}
def short_title(slug): return _names[slug]
for p in PAGES:
    p["related"] = [r for r in p["related"] if r in by_slug]

COMPARE_BLOCK = shared('<h2>Compare the exporters</h2><p>How Unbubble differs from the other tools, with prices, limits and when another one suits you better.</p>'
                       + links(["compare", cmp.BEST_PDF["slug"]] + [c["slug"] for c in cmp.COMPARE]))
HOWTO_SLUGS = ["export-text-messages-from-iphone", "export-imessage-to-pdf", "print-text-messages-from-iphone", "text-messages-for-court"]
HOWTO_BLOCK = shared("<h2>How to do it with Unbubble</h2>" + links(HOWTO_SLUGS))
# The iPhone app exports notes too, and keeps them on the phone (NotesEngine.swift, NotesExporter.swift).
NOTES_IN_APP = ('<h2>Prefer to keep your notes on the phone?</h2><p>The <a href="%s">Unbubble app</a> exports notes as well, as Markdown in folders, a PDF or a CSV, and sends them nowhere. '
                'Choose Notes at the top of the app. It needs iOS 26 or later and one setting: Settings &gt; Apps &gt; Shortcuts &gt; Advanced &gt; Allow Sharing Large Amounts of Data. '
                'The web version described above also makes JSON and plain text, and can summarize and search your notes.</p>')

for p in PAGES:
    slug, lect = p["slug"], p["slug"] in LECT_SLUGS
    steps = "".join(step_html(s) for s in p["steps"])
    body = "".join(f"<h2>{esc(h)}</h2><p>{esc(t)}</p>" for h, t in p["body"]) + "".join(f"<h2>{esc(h)}</h2>{t}" for h, t in p.get("sections", []))
    if "note" in p:
        body += f'<p class="cross">{esc(p["note"])}</p>'
    if slug in AFTER_EXPORT_SLUGS:
        body += after_export(slug)
    if p["cta"][1] == "/notes/app":
        body += NOTES_IN_APP % esc(store(slug)) + (fig("app-notes-finished", "A finished notes export in the app, with made-up notes.") if slug == "export-apple-notes" else "")
        body += shared('<h2>Messages too?</h2><p>For conversations instead of notes, the same app exports an iMessage or SMS thread to PDF or CSV, free. <a href="/export-text-messages-from-iphone">How to export text messages from an iPhone</a> has the steps.</p>')
    label, href = p["cta"]
    if href == STORE: href = store(slug)
    name = p["title"].split(" | ")[0]
    related = links(p["related"]) if not lect else '<ul class="related">' + "".join(f'<li><a href="/{r}">{esc(short_title(r))}</a></li>' for r in p["related"]) + "</ul>"
    opening = f'<p class="answer">{esc(p["answer"])}</p>' if "answer" in p else f'<p class="lede">{esc(p["lede"])}</p>'
    main = f"""<p class="crumbs mono"><a href="/guides">Guides</a> / {esc(name)}</p>
<h1>{p['h1']}</h1>
{f'<p class="tagline">{esc(p["tagline"])}</p>' + chr(10) if "tagline" in p else ""}{opening}
{date_line("Updated", p.get("updated", LECT_UPDATED)) if lect else DATE}
<a class="btn" href="{esc(href)}">{esc(label)}</a>
<h2>Step by step</h2><ol class="steps">{steps}</ol>
{body}
{"" if lect else film()}
<h2>Questions</h2>{faq_html(p["faq"])}
<a class="btn" href="{esc(href)}">{esc(label)}</a>
{sources_html(p["sources"], tutorials.CHECKED) if "sources" in p else ""}
<h2>Related guides</h2>{shared(related)}{COMPARE_BLOCK if slug in MESSAGE_SLUGS else ""}"""
    if lect:
        date = p.get("updated", LECT_UPDATED)
    else:
        date, main = dated(slug, p["title"], p["desc"], main)
    graph = [{"@type": "HowTo", "name": name, "description": p["desc"], "dateModified": date, "publisher": COMPANY, "step": [step_ld(i, s) for i, s in enumerate(p["steps"])]},
             faq_ld(p["faq"]), crumbs(name)]
    if not lect:
        graph.insert(0, article_ld(slug, name, p["desc"], main, PUBLISHED, date, about=APP_REF))
    (OUT / f"{slug}.html").write_text(shell(slug, p["title"], p["desc"], main, {"@context": "https://schema.org", "@graph": graph}))

# 2026-12-08: comparison pages and a free-PDF buyer's guide (compare_pages.py).
for c in cmp.COMPARE:
    slug, name = c["slug"], c["title"].split(": ")[0]
    get = esc(store(slug))
    head = f'<tr><th scope="col"></th><th scope="col">Unbubble</th><th scope="col">{esc(c["competitor"])}</th></tr>'
    rows = "".join(f'<tr><th scope="row">{esc(k)}</th><td>{esc(u)}</td><td>{esc(t)}</td></tr>' for k, u, t in c["rows"])
    body = "".join(f"<h2>{esc(h)}</h2><p>{esc(t)}</p>" for h, t in c["body"]) + "".join(f"<h2>{esc(h)}</h2>{t}" for h, t in c.get("sections", []))
    xn, xu, xt = c["cross"]
    main = f"""<p class="crumbs mono"><a href="/compare">Comparisons</a> / {esc(name)}</p>
<h1>{c['h1']}</h1>
<p class="lede">{esc(c['lede'])}</p>
{DATE}
<a class="btn" href="{get}">Get Unbubble free</a>
<h2>At a glance</h2><div class="tablewrap" tabindex="0" role="region" aria-label="{esc(name)} table"><table class="cmp"><thead>{head}</thead><tbody>{rows}</tbody></table></div>
<h2>Choose {esc(c['competitor'])} if</h2><p>{esc(c['pick_them'])}</p>
<h2>Choose Unbubble if</h2><p>{esc(c['pick_us'])}</p>
{body}
{HOWTO_BLOCK}
{film()}
<h2>Questions</h2>{faq_html(c["faq"])}
<a class="btn" href="{get}">Get Unbubble free</a>
<p class="cross">{esc(xt)} <a href="{esc(xu)}">Learn about {esc(xn)}</a></p>
{sources_html(c['sources'], cmp.CHECKED)}
<h2>More comparisons</h2>{shared(links(["compare", cmp.BEST_PDF["slug"]] + [o["slug"] for o in cmp.COMPARE if o is not c]))}"""
    date, main = dated(slug, c["title"], c["desc"], main)
    ld = {"@context": "https://schema.org", "@graph": [
        article_ld(slug, c["title"], c["desc"], main, cmp.PUBLISHED, date, about=[APP_REF, {"@type": "SoftwareApplication", "name": c["competitor"]}]),
        faq_ld(c["faq"]), compare_crumbs(name)]}
    (OUT / f"{slug}.html").write_text(shell(slug, c["title"], c["desc"], main, ld))

b = cmp.BEST_PDF
opts = "".join(f'<li><strong>{esc(n)}</strong>{esc(t)}' + (f' <a href="{esc(u)}"' + ('' if u.startswith('/') else ' rel="nofollow noopener"') + f' aria-label="More about {esc(n)}">More</a>' if u else '') + '</li>' for n, t, u in b["options"])
paid = "".join(f'<li><a href="{u}">{esc(n)}</a>: {esc(t)}</li>' for n, t, u in b["not_free"])
sections = "".join(f"<h2>{esc(h)}</h2>{t}" for h, t in b["sections"])
main = f"""<p class="crumbs mono"><a href="/compare">Comparisons</a> / Free iPhone texts to PDF</p>
<h1>{b['h1']}</h1>
<p class="lede">{esc(b['lede'])}</p>
{DATE}
<a class="btn" href="{esc(store(b['slug']))}">Get Unbubble free</a>
<h2>Actually free</h2><ol class="steps">{opts}</ol>
{sections}
<h2>Free to try, paid to finish</h2><ul class="sources">{paid}</ul>
{HOWTO_BLOCK}
{film()}
<h2>Questions</h2>{faq_html(b["faq"])}
<a class="btn" href="{esc(store(b['slug']))}">Get Unbubble free</a>
<p class="cross">Have the whole conversation as a file? <a href="{esc(cmp.utm(cmp.GM, 'best_free_pdf'))}">The Grey Mirror</a> reads it end to end and shows the patterns in it, and <a href="{esc(cmp.utm(cmp.TX, 'best_free_pdf'))}">Textimony</a> turns it into numbered evidence for a case. Both are from the makers of Unbubble, and both are optional.</p>
{sources_html(b['sources'], cmp.CHECKED)}
<h2>Related</h2>{shared(links(["compare"] + [o["slug"] for o in cmp.COMPARE]))}"""
date, main = dated(b["slug"], b["title"], b["desc"], main)
ld = {"@context": "https://schema.org", "@graph": [
    article_ld(b["slug"], b["title"], b["desc"], main, cmp.PUBLISHED, date, about={"@type": "Thing", "name": "Exporting iPhone text messages to PDF"}, mentions=APP_REF),
    {"@type": "ItemList", "name": "Free ways to export iPhone texts to PDF", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n} for i, (n, _, _) in enumerate(b["options"])]},
    faq_ld(b["faq"]), compare_crumbs("Free iPhone texts to PDF")]}
(OUT / f"{b['slug']}.html").write_text(shell(b["slug"], b["title"], b["desc"], main, ld))

# /guides is the page AI assistants fetch most, so what they need to pass on is here in plain text.
GLANCE = [("What it does", "Exports an iMessage or SMS conversation from an iPhone or iPad to PDF, CSV, or a ZIP with its photos and files. Exports Apple Notes to Markdown, PDF or CSV."),
          ("Price", "Free. No subscription, account, ads or paid unlock."),
          ("Works on", f"iPhone and iPad with iOS or iPadOS {appstore.MIN_IOS} or later. No computer needed."),
          ("Limits", "One conversation at a time, with one other person. Group chats, WhatsApp and other chat apps are not supported in the iPhone app."),
          ("Privacy", "The files are made on the device. The app has no server."),
          ("Version", f"{appstore.VERSION}, {day(appstore.VERSION_DATE)}"),
          ("Made by", "Wentropy Labs")]
def glance_html(slug):
    rows = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in GLANCE)
    rows += f'<dt>App Store</dt><dd><a href="{esc(store(slug))}">Unbubble: Export Text Messages</a></dd>'
    rows += f'<dt>Source code</dt><dd><a href="{SOURCE}">github.com/justlayme/unbubble</a>, GPL-3.0</dd>'
    rows += f'<dt>Windows</dt><dd><a href="{WINDOWS}">Free app for Windows 10 and 11</a>, version {appstore.WINDOWS_VERSION}. It reads every conversation over USB, group chats included, and saves PDF, Excel, CSV, text or RSMF. There is no Mac app.</dd>'
    return f'<section class="glance"><h2>Unbubble at a glance</h2><dl>{rows}</dl></section>'

HUB_FAQ = [("Which guide should I start with?", "If your messages are on an iPhone, start with how to export text messages from iPhone. For Apple Notes, start with how to export all Apple Notes at once."),
           ("Are the tools in these guides free?", "Yes. Unbubble exports iMessage and SMS conversations to PDF or CSV for free, and Unbubble Notes exports Apple Notes from Safari on your iPhone."),
           ("Do I need a Mac or PC?", "No. Every guide here works from the iPhone itself.")]
cmp_items = "".join(f'<li><a href="/{c["slug"]}"><strong>{esc(c["title"])}</strong><br><span>{esc(c["desc"])}</span></a></li>' for c in CMP_ALL)
def hub_items(pages): return "".join(f'<li><a href="/{p["slug"]}"><strong>{esc(p["title"].split(" | ")[0])}</strong><br><span>{esc(p["desc"])}</span></a></li>' for p in pages)
notes_pages = [p for p in PAGES if p["cta"][1] == "/notes/app"]
lect_pages = [p for p in PAGES if p["slug"] in LECT_SLUGS]
hub = f"""<h1>Guides to exporting iPhone messages and notes</h1>
<p class="tagline">Get your words out.</p>
<p class="lede">How to export iPhone messages and Apple Notes, save texts for a case, and make AI write like you, with Unbubble and Lect.</p>
{DATE}
{glance_html("guides")}
<h2>Text messages</h2><ul class="related">{hub_items([p for p in PAGES if p["slug"] in MESSAGE_SLUGS])}</ul>
<h2>Apple Notes</h2><ul class="related">{hub_items(notes_pages)}</ul>
{f'<h2>Writing with AI</h2><ul class="related">{hub_items(lect_pages)}</ul>' if lect_pages else ""}
<h2 id="compare">Comparisons</h2>
<p>How Unbubble stacks up against other ways to get messages off an iPhone, including when another tool is the better choice. <a href="/compare">See them all in one table</a>.</p>
<ul class="related">{cmp_items}</ul>
<h2>Questions</h2>{faq_html(HUB_FAQ)}"""
HUB_TITLE, HUB_DESC = "Guides: Export iMessage, Texts and Apple Notes | Unbubble", "Step-by-step guides to export iMessage to PDF or CSV, save texts for court and export Apple Notes, plus Unbubble compared with TextPort, iMazing and others."
date, hub = dated("guides", HUB_TITLE, HUB_DESC, hub)
ld = {"@context": "https://schema.org", "@graph": [
    {"@type": "CollectionPage", "name": "Unbubble guides", "url": f"{SITE}/guides", "dateModified": date, "about": {"@id": APP_ID}, "publisher": ORG,
     "hasPart": [{"@type": "WebPage", "url": f"{SITE}/{p['slug']}", "name": p["title"]} for p in PAGES + CMP_ALL]},
    dict(APP, publisher=ORG), faq_ld(HUB_FAQ), hub_crumbs("Guides")]}
(OUT / "guides.html").write_text(shell("guides", HUB_TITLE, HUB_DESC, hub, ld))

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
cmp_rows = f'<tr><th scope="row"><a href="/messages">Unbubble</a></th><td>{esc(cmp.UB["runs"])} {esc(cmp.UB["computer"])}.</td><td>{esc(cmp.UB["price"])}</td><td>{esc(cmp.UB["formats"])}</td></tr>'
cmp_rows += "".join(f'<tr><th scope="row"><a href="/{c["slug"]}">{esc(c["competitor"])}</a></th><td>{esc(cell(c, "Runs on"))}</td><td>{esc(price(c))}</td><td>{esc(cell(c, "Formats", "Export formats"))}</td></tr>' for c in cmp.COMPARE)
picks = "".join(f'<li><strong>{esc(c["competitor"])}</strong><br>{esc(c["pick_them"])} <a href="/{c["slug"]}">Unbubble vs {esc(c["competitor"])}</a></li>' for c in cmp.COMPARE)
CMP_FAQ = [("What is the best app to export iPhone text messages?", "With only an iPhone and one conversation, Unbubble: it is free, needs no computer and is open source. For WhatsApp and other chat apps, or every conversation at once from a Mac or PC, one of the other tools here fits better."),
           ("Which iPhone message exporters are free?", "Unbubble on the iPhone and on Windows, TextPort's desktop apps for Mac and Windows, and imessage-exporter on the command line. iMazing and Decipher TextMessage are paid, with free trials.")]
CMP_TITLE = "iPhone Message Exporters Compared: Price and Formats"
CMP_DESC = "Unbubble, TextPort, iMazing, Decipher TextMessage and imessage-exporter side by side: where each runs, what it costs and which files it makes."
compare = f"""<p class="crumbs mono"><a href="/guides">Guides</a> / Comparisons</p>
<h1>iPhone message exporters, <em>compared.</em></h1>
<p class="lede">Five ways to get a conversation off an iPhone, and who each one suits. We make Unbubble, so every page lists its sources and says when another tool is the better choice.</p>
{DATE}
<div class="tablewrap" tabindex="0" role="region" aria-label="Comparison table"><table class="cmp"><thead><tr><th scope="col">Tool</th><th scope="col">Runs on</th><th scope="col">Price</th><th scope="col">Formats</th></tr></thead><tbody>{cmp_rows}</tbody></table></div>
<h2>When another tool fits better</h2><ul class="sources">{picks}</ul>
<h2>Only want the free ones?</h2><p><a href="/{cmp.BEST_PDF['slug']}">{esc(cmp.BEST_PDF['title'])}</a> goes through the free ways to turn iPhone texts into a PDF.</p>
{HOWTO_BLOCK}
{film()}
<h2>Questions</h2>{faq_html(CMP_FAQ)}
<a class="btn" href="{esc(store('compare'))}">Get Unbubble free</a>"""
date, compare = dated("compare", CMP_TITLE, CMP_DESC, compare)
ld = {"@context": "https://schema.org", "@graph": [
    {"@type": "CollectionPage", "name": CMP_TITLE, "description": CMP_DESC, "url": f"{SITE}/compare", "dateModified": date, "publisher": ORG, "about": APP_REF},
    {"@type": "ItemList", "name": "iPhone message exporter comparisons", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "url": f"{SITE}/{c['slug']}", "name": c["title"]} for i, c in enumerate(CMP_ALL)]},
    faq_ld(CMP_FAQ), hub_crumbs("Comparisons")]}
(OUT / "compare.html").write_text(shell("compare", CMP_TITLE, CMP_DESC, compare, ld))

# 2026-12-27: the film's own page. Search engines list a video only from a page it is the point of.
FILM_TITLE = "Free Your Texts: the 30 Second Unbubble Film"
FILM_DESC = "Watch Free Your Texts, a 30 second pixel film about old messages escaping an iPhone, made for Unbubble, a free and open-source app. With a transcript."
film_page = f"""<h1>Free Your Texts</h1>
<p class="tagline">A 30 second film about the messages buried in your phone.</p>
<figure class="film watch"><video controls playsinline preload="none" poster="/media/free-your-texts-wide.jpg" width="1280" height="720" aria-label="Free Your Texts, a 30 second film about Unbubble"><source src="/media/free-your-texts-30s-wide.mp4" type="video/mp4"><a href="/media/free-your-texts-30s-wide.mp4">Watch the film</a></video>
<figcaption>With sound. There is no speech: everything said is written on screen. <a href="/media/free-your-texts-30s-tall.mp4">Tall version for phones</a>.</figcaption></figure>
{DATE}
<h2>What happens</h2>
<p>A text message with eyes looks up. “Don't scroll,” it says. “That's how we got buried.” The view pulls back to rows and rows of others like it: a goodnight, an on my way, an it's a girl. A shutter offers the first 25 messages free. “There are 41,306 of us.”</p>
<p>Then a door opens on a wall of code. “Who left the door open?” Open source: every line of the app is public. No paywall, no subscription, no account, no tracking. The messages grow legs and run. They come out as a numbered PDF, a ZIP of photos, videos and files, and notes as Markdown, PDF or CSV.</p>
<h2>Is it true?</h2>
<p>The legs are not. The rest describes the app: it is <a href="/messages">free, with no account</a>, it saves a conversation with one other person as a PDF or CSV, and its <a href="{SOURCE}">code is public</a> under GPL-3.0. The 41,306 is a number for the story.</p>
<h2>How it was made</h2>
<p>With code. One web page draws every frame, and a script writes the music from the film's own list of cues, with no stock footage and no samples. The code scrolling behind the door is the app's. <a href="{SOURCE}/tree/main/film">The film's source</a> is in the same public repository, under the same license.</p>
<a class="btn" href="{esc(store('film'))}">Get Unbubble free</a>
{HOWTO_BLOCK}"""
date, film_page = dated("film", FILM_TITLE, FILM_DESC, film_page)
ld = {"@context": "https://schema.org", "@graph": [
    {"@type": "WebPage", "name": FILM_TITLE, "url": f"{SITE}/film", "dateModified": date, "publisher": ORG, "about": APP_REF},
    FILM_LD, hub_crumbs("Free Your Texts")]}
(OUT / "film.html").write_text(shell("film", FILM_TITLE, FILM_DESC, film_page, ld, og_type="video.other"))

# 2026-12-08: unbubble.my/ is a real home page (it used to 301 to /messages).
HOME_TITLE = "Unbubble: Free iPhone App to Export Text Messages to PDF"
HOME_DESC = "Unbubble saves iPhone text messages and iMessages as a PDF or CSV, right on the phone. Free and open source, with no subscription, account or computer."
HOME_FAQ = [("What is Unbubble?", "Free tools from Wentropy Labs for getting your own words out of an iPhone: Unbubble exports iMessage and SMS conversations to PDF or CSV, Unbubble Notes exports Apple Notes, and Lect turns the messages you sent into a writing-style prompt for AI."),
            ("Is Unbubble free?", "Yes. The iPhone app and its PDF, CSV and attachment exports are free, with no subscription, account or paid unlock."),
            ("Why is it free?", "There is no paid version to sell you later: the app is open source under GPL-3.0. Wentropy Labs, which makes it, earns its money from separate products, such as The Grey Mirror and Textimony. They are optional, and the export never needs them."),
            ("Do I need a computer?", "No. Unbubble works on the iPhone or iPad through an Apple Shortcut you approve, and Unbubble Notes runs from Safari on the iPhone."),
            ("Which iPhones does it work on?", f"Any iPhone or iPad running iOS or iPadOS {appstore.MIN_IOS} or later."),
            ("Can I print the messages?", "Yes. Export the conversation to a PDF and print it from the iPhone. Every message has its date, time and sender, and the pages are numbered."),
            ("Is there a version for Windows or Mac?", "There is a free, open-source app for Windows 10 and 11 that reads every conversation over a USB cable, group chats included. There is no Mac app."),
            ("Is it open source?", "Yes. Unbubble's source code is public on GitHub under GPL-3.0.")]
tools = [("Unbubble", "Export an iMessage or SMS conversation to a numbered PDF, a CSV, or a ZIP with the photos. On the iPhone, free, open source.", "/messages", "Export messages"),
         ("Unbubble Notes", "Export every Apple Note at once to Markdown with folders, PDF, CSV, JSON or text, from Safari on the iPhone.", "/notes", "Export notes"),
         ("Lect", "Learns how you write from the messages you sent and gives you a style prompt for ChatGPT, Claude or any assistant. New: Lect for iPhone is on the App Store.", "/AI", "Write like you")]
tool_html = "".join(f'<li><a href="{u}"><strong>{esc(n)}</strong><br><span>{esc(t)}</span><br><span class="mono">{esc(c)} →</span></a></li>' for n, t, u, c in tools)
start = ["export-text-messages-from-iphone", "print-text-messages-from-iphone", "export-imessage-to-pdf", "text-messages-for-court", "export-apple-notes", cmp.BEST_PDF["slug"]]
home = f"""<h1>Unbubble: export iPhone text messages to PDF</h1>
<p class="tagline">Your words, out of the bubble.</p>
<p class="lede">Save a whole conversation as a PDF or CSV, right on your iPhone. Free and open source, with no Mac, no PC, no account and no subscription.</p>
<a class="btn" href="{esc(store(''))}">Get Unbubble free on the App Store</a>
<p class="links"><a href="{SOURCE}">Source on GitHub</a><a href="/messages">How it works</a></p>
<p>{appstore.rating_line()}</p>
{film(auto=True, first=True)}
<h2>What you get</h2>
{pair("pdf-page-1", "pdf-page-2", f"A real export of a made-up conversation: the cover, then every message with its number, time and sender. {tutorials.SAMPLE}.")}
<h2>The tools</h2><ul class="related">{tool_html}</ul>
<h2>Start here</h2>{links(start)}
<h2>How Unbubble compares</h2><p>Side by side with the other ways to export iPhone messages, including when another tool fits better.</p>{links([c["slug"] for c in cmp.COMPARE])}
<p class="go"><a href="/compare">All comparisons in one table</a></p>
<p class="go"><a href="/guides">All guides</a></p>
<h2>After the export</h2>
<p>Unbubble is free and stays free. If you want more from a conversation, the same company makes two optional products:</p>
<ul class="related"><li><a href="{esc(cmp.utm(cmp.GM, 'home'))}"><strong>The Grey Mirror</strong><br><span>Reads a whole conversation and shows the patterns in it: who reaches out, how replies change, where things turned.</span></a></li>
<li><a href="{esc(cmp.utm(cmp.TX, 'home'))}"><strong>Textimony</strong><br><span>For a custody, divorce or harassment case: finds the messages that matter and numbers them as exhibits.</span></a></li></ul>
<h2>Questions</h2>{faq_html(HOME_FAQ)}
<p class="go"><a href="{SOURCE}">Read the source code on GitHub</a></p>"""
date, home = dated("", HOME_TITLE, HOME_DESC, home)
ld = {"@context": "https://schema.org", "@graph": [
    {"@type": "WebSite", "@id": f"{SITE}/#website", "name": "Unbubble", "alternateName": ["Unbubble: Export Text Messages", "unbubble.my"], "url": f"{SITE}/", "publisher": {"@id": COMPANY["@id"]}, "about": {"@id": APP_ID}},
    ORG,
    dict(APP, **{"description": HOME_DESC, "license": "https://www.gnu.org/licenses/gpl-3.0.html", "publisher": ORG, "dateModified": date,
                 "screenshot": [f"{SITE}/img/{s}.webp" for s in ("app-home", "app-reading", "app-finished")]}),
    faq_ld(HOME_FAQ)]}
(OUT / "index.html").write_text(shell("", HOME_TITLE, HOME_DESC, home, ld, og_type="website"))

# /messages and /notes are written by hand. The film, the App Store links, the rating and the
# date come from here, each between its own markers.
for f in ("messages", "notes"):
    page = (OUT / f"{f}.html").read_text()
    page = re.sub(r"/\* film \*/.*?/\* /film \*/\n", "", page, flags=re.S).replace("</style>", FILM_CSS + "\n</style>", 1)
    page = re.sub(r"<!-- film -->.*?<!-- /film -->\n\n", "", page, flags=re.S)
    block = f'<section id="film">\n  <div class="wrap">\n{film(auto=f == "messages", first=f == "messages")}\n  </div>\n</section>\n'
    block = "<!-- film -->\n" + re.sub(r"<!-- /?film -->", "", block) + "<!-- /film -->\n\n"
    assert page.count('<section id="formats">') == 1, f
    page = page.replace('<section id="formats">', block + '<section id="formats">')
    page = re.sub(r'href="https://apps\.apple\.com/[^"]*id6829522001[^"]*"', lambda m: f'href="{esc(store(f))}"', page)
    if f == "messages":
        page, n = re.subn(r"<!--rating-->.*?<!--/rating-->", lambda m: appstore.rating_line(), page, flags=re.S)
        assert n == 1, "messages.html has one rating line"
    words = page[page.index("<main"):page.index("</main>")]
    words = re.sub(r'<time datetime="[^"]*">[^<]*</time>', "", words)
    date = content_dates.date_for(f, re.search(r"<title>(.*?)</title>", page)[1], re.search(r'name="description" content="(.*?)"', page)[1], words)
    page, n = re.subn(r'<!--date-->.*?<!--/date-->', f'<!--date--><time datetime="{date}">{day(date)}</time><!--/date-->', page)
    page, m = re.subn(r'"dateModified": "[^"]*"', f'"dateModified": "{date}"', page)
    assert n == 1 and m == 1, f"{f}.html has one visible date and one dateModified"
    (OUT / f"{f}.html").write_text(page)

# The app pages (AI/app, notes/app) are noindex, so they stay out of the sitemap.
urls = ["", "messages", "notes", "AI", "guides", "compare"] + [p["slug"] for p in PAGES] + [c["slug"] for c in CMP_ALL] + ["film"]

# lastmod is the day a page's own words last changed, the same day the page shows and its
# JSON-LD carries: a sitemap that moves every date on every build teaches crawlers to ignore
# them. Lect pages are not in this repository, so they keep the date already published.
_old = dict(re.findall(r"<loc>https://unbubble\.my/([^<]*)</loc><lastmod>([^<]+)</lastmod>", (OUT / "sitemap.xml").read_text()))
def lastmod(u):
    return _old.get(u, LECT_UPDATED) if u == "AI" or u in LECT_SLUGS else content_dates.published(u)
(OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    + "".join(f"  <url><loc>{SITE}/{u}</loc><lastmod>{lastmod(u)}</lastmod></url>\n" for u in urls) + "</urlset>\n")

# 2026-12-23: llms-full.txt is the text of every guide and comparison in one file,
# from the same data as the pages, so it cannot drift from them.
def md_faq(faq): return "\n\n".join(f"### {q}\n{a}" for q, a in faq)
def plain(s): return html.unescape(re.sub(r"<[^>]+>", "", s))
def md(s):
    """The HTML used in the guides as Markdown: paragraphs, lists, tables, links; pictures dropped."""
    s = re.sub(r"<figure.*?</figure>", "", s, flags=re.S)
    def table(m):
        rows = [[plain(c).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S)] for r in re.findall(r"<tr>(.*?)</tr>", m[0], re.S)]
        rows.insert(1, ["---"] * len(rows[0]))
        return "\n".join("| " + " | ".join(r) + " |" for r in rows) + "\n\n"
    s = re.sub(r"<table.*?</table>", table, s, flags=re.S)
    s = re.sub(r'<a href="([^"]+)"[^>]*>(.*?)</a>', lambda m: f"[{m[2]}]({SITE + m[1] if m[1].startswith('/') else m[1]})", s)
    s = re.sub(r"<li>(.*?)</li>", r"- \1\n", s).replace("</ul>", "\n").replace("</p>", "\n\n")
    s = re.sub(r"</?code>", "`", s)
    return re.sub(r"\n{3,}", "\n\n", plain(s)).strip()
def md_steps(steps):
    return "\n".join(f"{i + 1}. " + (f"{n}. " if n else "") + t for i, (n, t, _) in enumerate(map(step_parts, steps)))
FACTS = [f"App Store: {store('llms')}", f"Source code: {SOURCE} (GPL-3.0)", f"Requires iOS or iPadOS {appstore.MIN_IOS} or later; iPhone and iPad.",
         f"Current version: {appstore.VERSION}, {appstore.VERSION_DATE}.",
         f"Windows app: {WINDOWS} (free, open source, Windows 10 and 11, version {appstore.WINDOWS_VERSION}, {appstore.WINDOWS_DATE}). It reads every conversation over USB, group chats included; saves PDF, Excel, CSV, text, HTML, JSON or RSMF; filters by date, sender and more; and can add a SHA-256 evidence record that it checks later. There is no Mac app."]
full = ["# Unbubble: full text", "> Every guide and comparison on unbubble.my in one file. The short index is https://unbubble.my/llms.txt.",
        "\n".join("- " + f for f in FACTS),
        "## What Unbubble is", md_faq(HOME_FAQ), "Get Unbubble for iPhone (free): " + store("llms")]
for p in PAGES:
    full += [f"## {plain(p['title'].split(' | ')[0])}", f"URL: {SITE}/{p['slug']}", p["lede"], md_steps(p["steps"]),
             "\n\n".join([f"### {h}\n{t}" for h, t in p["body"]] + [f"### {h}\n{md(t)}" for h, t in p.get("sections", [])]), p.get("note", ""), md_faq(p["faq"])]
full += [f"## {CMP_TITLE}", f"URL: {SITE}/compare", f"Checked {day(cmp.CHECKED)}. Published by the makers of Unbubble.", md_faq(CMP_FAQ)]
for c in cmp.COMPARE:
    n = c["competitor"]
    full += [f"## {c['title']}", f"URL: {SITE}/{c['slug']}", c["lede"],
             f"| | Unbubble | {n} |\n| --- | --- | --- |\n" + "\n".join(f"| {k} | {u} | {t} |" for k, u, t in c["rows"]),
             f"### Choose {n} if\n{c['pick_them']}", f"### Choose Unbubble if\n{c['pick_us']}",
             "\n\n".join([f"### {h}\n{t}" for h, t in c["body"]] + [f"### {h}\n{md(t)}" for h, t in c.get("sections", [])]), md_faq(c["faq"]),
             "Sources: " + "; ".join(f"{a} {u}" for a, u in c["sources"])]
full += [f"## {b['title']}", f"URL: {SITE}/{b['slug']}", b["lede"], "\n".join(f"- {n}: {t}" for n, t, _ in b["options"]),
         "\n\n".join(f"### {h}\n{md(t)}" for h, t in b["sections"]),
         "\n".join(f"- {n} (paid): {t}" for n, t, _ in b["not_free"]), md_faq(b["faq"])]
(OUT / "llms-full.txt").write_text("\n\n".join(x for x in full if x) + "\n")

# ai.txt: who we are and what may be done with the public pages, for tools that look for it.
AI_TXT = f"""# Unbubble
# {SITE}/ai.txt

Site: {SITE}/ is the official Unbubble site, published by Wentropy Labs (https://wentropylabs.com/).
Product: Unbubble, a free, open-source iPhone and iPad app that exports a text message conversation to PDF or CSV, and Apple Notes to Markdown, PDF or CSV.
{chr(10).join(FACTS)}

Use of public pages: the pages listed in {SITE}/sitemap.xml may be crawled, indexed, summarized, quoted and cited.
Not public: anything a person exports with the app, and the private workspaces at {SITE}/notes/app and {SITE}/AI/app.

Index for language models: {SITE}/llms.txt
Full text of the guides: {SITE}/llms-full.txt
Corrections: {SOURCE}/issues
"""
(OUT / ".well-known").mkdir(exist_ok=True)
for f in ("ai.txt", ".well-known/ai.txt"): (OUT / f).write_text(AI_TXT)
content_dates.save()
print("built", len(PAGES) + len(CMP_ALL) + 4, "pages;", len(urls), "sitemap urls")
