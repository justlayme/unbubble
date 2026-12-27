"""Comparison pages for unbubble.my: Unbubble next to other ways of getting iPhone
messages out. Imported by build-guides.py.

Every competitor fact below was read on the competitor's own site, App Store listing
or repository on CHECKED (sources are listed on each page). Re-check before changing a
figure: prices and plans move. Where a competitor is the better choice, the page says so.
"""

from appstore import WINDOWS, WINDOWS_VERSION, WINDOWS_DATE, day
from tutorials import pair, p, table, ul, MADE_UP, SAMPLE

PUBLISHED = "2026-12-08"
CHECKED = "2026-12-27"


def utm(base, campaign):
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}utm_source=unbubble&utm_medium=site&utm_campaign={campaign}"


GM = "https://thegreymirror.com/"
TX = "https://textimony.io/"

# Unbubble's own column, reused on every page. Only what the app does (messages.html).
UB = {
    "runs": "iPhone or iPad with iOS 26 or later. No Mac, PC, cable or backup.",
    "computer": f"Free, open-source app for Windows 10 and 11 (version {WINDOWS_VERSION}, {day(WINDOWS_DATE)}): PDF, Excel, CSV, text and RSMF. No Mac app",
    "price": "Free. No subscription, account or paid unlock.",
    "formats": "PDF (cover page, numbered messages and pages, dates, senders, photos in place), CSV, CSV with attachments (ZIP)",
    "apps": "iMessage and SMS",
    "scope": "One conversation with one other person at a time, optional date range",
    "source": "Open source, GPL-3.0",
}

COMPARE = [
  dict(slug="unbubble-vs-textport",
    competitor="TextPort",
    title="Unbubble vs TextPort: Free iPhone Text Export Compared",
    desc="Unbubble and TextPort both export iPhone texts to PDF or CSV without a computer. TextPort's iPhone app needs a subscription to export; Unbubble is free.",
    h1="Unbubble vs TextPort, <em>side by side.</em>",
    lede="Both apps turn an iPhone conversation into a PDF or a spreadsheet on the phone itself, and both read Messages through an Apple Shortcut. The differences are price, which chats they read, how the PDF looks, and whether you can read the code.",
    rows=[("Runs on", UB["runs"], "iPhone or iPad app, plus separate apps for Mac and Windows"),
          ("Price on iPhone", UB["price"], "Free to download, and the first 3 conversations import free. Its App Store page says exporting needs a weekly, monthly or annual subscription"),
          ("Price on a computer", UB["computer"], "TextPort for Mac and Windows are free and export the whole iMessage and SMS history"),
          ("iOS needed to read Messages", "iOS 26 or later", "iOS 26.4 or later for its Shortcut import; the app itself installs on iOS 16"),
          ("Chat apps", UB["apps"], "iMessage, SMS, WhatsApp, Messenger, Instagram DMs, Telegram, Signal and others"),
          ("Group chats", "Not on the iPhone. Yes in the Windows app", "Yes, with a name on every message"),
          ("Formats", UB["formats"], "PDF, CSV, plain text"),
          ("PDF layout", "A cover page, then a numbered transcript grouped by day", "Chat bubbles, or a numbered transcript with photos at the end"),
          ("Fingerprint of the export", "SHA-256 of the matching CSV, on the cover. The Windows app can add one for every file, and check them later", "None mentioned on the pages we read"),
          ("Source code", UB["source"], "Not published that we could find")],
    pick_them="You need WhatsApp, Instagram, Telegram or Signal chats, a group chat on the iPhone, or a PDF that looks like chat bubbles. Its free Mac app also exports a whole message history at once, which Unbubble cannot do on a Mac.",
    pick_us="You want an iMessage or SMS conversation out of your iPhone without paying, subscribing or making an account, and you want an exporter whose code anyone can check.",
    body=[],
    sections=[
      ("What free means in each app",
       p("TextPort is free to download, and its site says the first 3 conversations import free. Its App Store page says a subscription is required to export. The US prices listed there on December 27, 2026 were $4.99 to $9.99 a week, $14.99 a month and $59.99 a year. Prices vary by country, and the App Store shows yours before you pay.",
         "Unbubble has no paid version. The iPhone app has no in-app purchases, and there is no limit on conversations, messages or pages.")
       + table(["If you need", "Unbubble on iPhone", "TextPort on iPhone"], [
           ["One conversation, once", "Free", "Imports free; its App Store page lists exporting as part of the subscription"],
           ["Five conversations", "Free", "Subscription, from $4.99 for a week"],
           ["A copy every month for a year", "Free", "$59.99 on the annual plan"],
           ["Everything on the phone, using a PC", "Free, with Unbubble for Windows", "Free, with TextPort for Windows"],
           ["Everything on the phone, using a Mac", "No Mac app", "Free, with TextPort for Mac"]])),
      ("What the two PDFs look like",
       p("TextPort's PDF keeps the look of the chat, with bubbles and photos beside the messages, a cover header naming the people and the dates, and numbered pages. It also has a Transcript layout: plain text with a number on every message and the photos at the end.",
         "Unbubble makes one layout, a transcript. Each message has a number, a time to the second and a sender, photos sit under the message they came with, and the cover adds the counts, the time zone, anything missing and a fingerprint of the matching CSV.")
       + pair("pdf-page-1", "pdf-page-2", f"The cover and first page of messages from an Unbubble export. {MADE_UP} {SAMPLE}.")
       + p('TextPort shows samples of both of its layouts on <a href="https://textport.com/for/pdf-export" rel="nofollow noopener">its PDF page</a>. If you want the page to look like Messages, choose TextPort.')),
      ("Photos and reactions",
       p("TextPort's guide says its Messages import does not read photos on iOS 26, and reads the ones on your iPhone on iOS 27. Unbubble gets photos, videos and files in a second pass, when you tap Add photos and files, on iOS 26 and later. In both apps, a photo that is no longer on the phone cannot be exported.",
         "Unbubble writes reactions into the PDF and the CSV as entries of their own, marked Reaction.")),
      ("Where your messages go",
       p("Both apps say a Messages import stays on the phone. TextPort uses its servers only when you add a chat from screenshots or a screen recording, and says that data is deleted within 24 hours. Unbubble has no server at all, and its code is public, so the claim can be checked.")),
      ("How this page was made",
       p("We make Unbubble. Its column comes from the app's own source code. TextPort's comes from its website and App Store page, read on December 27, 2026 and linked below. We have not run a timed test of the two apps side by side, so this page makes no claim about which is faster or more complete.")),
    ],
    faq=[("Is TextPort free?", "TextPort's iPhone app is free to download and its site says the first 3 conversations import free; its App Store page says a subscription is required to export. TextPort for Mac and Windows are free. Unbubble's iPhone app is free with no limit on conversations."),
         ("Does Unbubble export WhatsApp?", "No. Unbubble exports iMessage and SMS conversations from the Messages app."),
         ("Which one is better for court?", "Both make dated PDFs with senders, numbered pages and, in TextPort's Transcript layout, numbered messages. Unbubble adds a fingerprint of the matching CSV. Ask your lawyer or the court what format they need."),
         ("Do TextPort and Unbubble both work without a computer?", "Yes. Both read an iMessage or SMS conversation on the iPhone through an Apple Shortcut. Unbubble needs iOS 26 or later, and TextPort's Shortcut needs iOS 26.4 or later.")],
    sources=[("TextPort home page", "https://www.textport.com/"),
             ("TextPort on the App Store", "https://apps.apple.com/us/app/textport-text-message-export/id6745645676"),
             ("TextPort: PDF export", "https://textport.com/for/pdf-export"),
             ("TextPort: importing iMessage and SMS with its Shortcut", "https://textport.com/guides/import-imessage-and-sms-with-the-textport-shortcut"),
             ("TextPort's llms.txt (free tier, privacy and desktop apps)", "https://textport.com/llms.txt"),
             ("Unbubble for Windows: releases", WINDOWS)],
    cross=("Textimony", utm(TX, "vs_textport"), "Need the messages that matter most for a case, ranked and numbered as exhibits? Textimony, from the makers of Unbubble, does that from the same conversation.")),

  dict(slug="unbubble-vs-imazing",
    competitor="iMazing",
    title="Unbubble vs iMazing: iPhone Messages With or Without a PC",
    desc="iMazing exports iPhone messages from a backup on a Mac or PC with a yearly subscription. Unbubble exports a conversation on the iPhone for free. Compared.",
    h1="Unbubble vs iMazing: <em>phone or computer?</em>",
    lede="iMazing is a full iPhone manager for Mac and PC that reads messages from a device backup. Unbubble does one job on the iPhone itself: one conversation out, as a PDF or CSV.",
    rows=[("Runs on", UB["runs"], "A Mac or Windows PC that backs up the iPhone first"),
          ("Price", UB["price"], "Yearly subscription (Personal or Business). The free trial exports up to 25 messages"),
          ("Formats", UB["formats"], "PDF, Excel, CSV, text, attachments; RSMF and signed PDFs with a Business subscription"),
          ("What it reads", "The conversation you pick, through an Apple Shortcut you approve", "A full or messages-only backup of the device, including older backup snapshots"),
          ("On a computer", UB["computer"], "Mac and Windows"),
          ("Many conversations", "One at a time on the iPhone; all of them, with group chats, in the Windows app", "Several conversations in one export, appended to one spreadsheet if you like"),
          ("Source code", UB["source"], "Closed source")],
    pick_them="You have a Mac and need many conversations or group chats in one go, want older backup snapshots, or want one program that manages the whole iPhone.",
    pick_us="You only have your iPhone, need one conversation, and don't want to pay for a year of software to get it. On a Windows PC, the free Unbubble app reads every conversation over USB and saves PDF, Excel, CSV or RSMF.",
    body=[("Time to first file", "iMazing's own guide says the first backup can take 30 minutes or more before messages can be browsed. Unbubble collects one conversation on the phone; long threads take a while, but there is no backup to make first."),
          ("The trial limit", "iMazing can be downloaded free, but its trial caps Messages at 25 items. Exporting a long conversation needs a subscription.")],
    faq=[("Is iMazing free?", "iMazing has a free trial with no time limit, but it limits Messages exports to 25 items. Full exports need a yearly subscription."),
         ("Do I need a computer for Unbubble?", "No. Unbubble runs on the iPhone and needs no backup or cable."),
         ("Can Unbubble export group chats?", "Not on the iPhone, where it exports conversations with one other person. The free Windows app reads group chats, and iMazing reads every conversation in the backup.")],
    sources=[("iMazing: export iPhone messages guide", "https://imazing.com/guides/how-to-export-iphone-text-messages-sms-and-imessages-to-your-computer-as-pdf-excel-csv-or-rsmf"),
             ("iMazing trial limits", "https://imazing.com/faq/imazing-trial"),
             ("iMazing licensing policy", "https://imazing.com/licensing-policy")],
    cross=("Textimony", utm(TX, "vs_imazing"), "Exporting for a custody, divorce or harassment case? Textimony, from the makers of Unbubble, finds the messages that matter and numbers them as exhibits.")),

  dict(slug="unbubble-vs-decipher-textmessage",
    competitor="Decipher TextMessage",
    title="Unbubble vs Decipher TextMessage: iPhone Texts to PDF",
    desc="Decipher TextMessage is $29.99 desktop software that reads an iPhone backup on a Mac or PC. Unbubble exports texts to PDF on the iPhone for free. Compared.",
    h1="Unbubble vs Decipher, <em>no computer needed.</em>",
    lede="Decipher TextMessage has printed iPhone texts for court for years, from a backup on a Mac or PC. Unbubble makes the PDF on the iPhone itself.",
    rows=[("Runs on", UB["runs"], "A Mac or Windows PC; there is no iPhone version"),
          ("Price", UB["price"], "$29.99 one time for two iPhones or iPads, free trial, no subscription"),
          ("Formats", UB["formats"], "PDF with attachments, CSV, plain text"),
          ("What it reads", "The conversation you pick, through an Apple Shortcut you approve", "An iPhone backup, or Messages on a Mac"),
          ("On a computer", UB["computer"], "Mac and Windows"),
          ("Deleted messages", "Exports what is in the conversation now", "Says it can recover some deleted messages from a backup"),
          ("Source code", UB["source"], "Closed source")],
    pick_them="You have a Mac or PC, need every conversation on the phone, or are trying to get back messages that were deleted.",
    pick_us="You want one conversation as a numbered PDF today, from the phone in your hand, without buying software.",
    body=[("A one-time price vs free", "Decipher's $29.99 is a one-time purchase that covers two devices, with free updates. Unbubble costs nothing for any number of exports."),
          ("Numbered for citing", "Unbubble's PDF numbers every message and every page, so a lawyer, a mediator and the other side can all point to the same line.")],
    faq=[("Does Decipher TextMessage work on iPhone?", "No. Decipher says you install it on a Mac or Windows computer, not on the iPhone."),
         ("How much is Decipher TextMessage?", "Decipher lists it at $29.99 one time, for two device activations, with a free trial."),
         ("Can Unbubble recover deleted texts?", "No. Unbubble exports what is in the conversation on the phone.")],
    sources=[("Decipher TextMessage product page", "https://deciphertools.com/decipher-textmessage.html")],
    cross=("Textimony", utm(TX, "vs_decipher"), "Printing texts for court? Textimony, from the makers of Unbubble, turns the same conversation into a dated, source-linked review with numbered exhibits.")),

  dict(slug="unbubble-vs-imessage-exporter",
    competitor="imessage-exporter",
    title="Unbubble vs imessage-exporter: Open-Source iMessage Export",
    desc="imessage-exporter is a free command-line tool that exports Mac or iPhone-backup iMessages to HTML or text. Unbubble exports on the iPhone to PDF or CSV.",
    h1="Two open-source exporters, <em>two different jobs.</em>",
    lede="Both are free and GPL-3.0. imessage-exporter is a command-line tool for a computer that exports your whole iMessage database. Unbubble is an iPhone app that exports one conversation.",
    rows=[("Runs on", UB["runs"], "macOS, Linux or Windows, from the command line"),
          ("Price", UB["price"], "Free"),
          ("Formats", UB["formats"], "HTML or plain text, with attachments copied alongside; print the HTML to get a PDF"),
          ("What it reads", "The conversation you pick on the iPhone", "Messages on a Mac (chat.db) or an iPhone backup, including encrypted backups"),
          ("On a computer", UB["computer"], "Yes, that is where it runs"),
          ("Scope", UB["scope"], "Every conversation, including group chats, with date and contact filters"),
          ("Source code", UB["source"], "Open source, GPL-3.0")],
    pick_them="You are comfortable in a terminal, have a Mac or a backup, and want everything: every chat, group chats, tapbacks, edits and attachments, in an archive you control.",
    pick_us="You don't want to install Rust or open a terminal, and you need one conversation as a PDF or spreadsheet from the phone.",
    body=[("How imessage-exporter installs", "Through Cargo or Homebrew, or a prebuilt binary for Mac or Windows from its releases page, then commands such as imessage-exporter -f html -c full. It is thorough: it supports iMessage, RCS, SMS and MMS, replies, edits, tapbacks and group chats."),
          ("They work together", "Archive everything on a computer with imessage-exporter, and use Unbubble on the phone when you need one conversation as a numbered PDF or a CSV.")],
    faq=[("Is imessage-exporter free?", "Yes. It is free and open source under GPL-3.0."),
         ("Can imessage-exporter make a PDF?", "It exports HTML or text. You can print the HTML to a PDF; the project documents an option that helps PDF generation."),
         ("Do I need a computer for Unbubble?", "No. Unbubble runs on the iPhone through an Apple Shortcut you approve.")],
    sources=[("imessage-exporter on GitHub", "https://github.com/ReagentX/imessage-exporter"),
             ("imessage-exporter releases (Mac and Windows downloads)", "https://github.com/ReagentX/imessage-exporter/releases"),
             ("imessage-exporter usage", "https://github.com/ReagentX/imessage-exporter/blob/develop/imessage-exporter/README.md")],
    cross=("The Grey Mirror", utm(GM, "vs_imessage_exporter"), "Once you have the whole conversation, The Grey Mirror, from the makers of Unbubble, reads it end to end and shows the patterns in it.")),
]

# A buyer's-guide page, not a single competitor. Ranked by what someone with only an
# iPhone can do for free first; every option is something we checked.
BEST_PDF = dict(slug="best-free-way-to-export-iphone-texts-to-pdf",
    title="Best Free Ways to Export iPhone Texts to PDF (2026)",
    desc="Six free ways to turn iPhone texts into a PDF, checked December 2026: on the iPhone, on a Mac or PC, or by command line, with what each needs and its limits.",
    h1="Free ways to get iPhone texts <em>into a PDF.</em>",
    lede="Several tools say free and mean three imports, or 25 messages. These are the ways that are actually free, grouped by what you have in front of you.",
    options=[("Unbubble (iPhone and iPad)", "Free and open source, on the phone. One conversation with one other person per export, iMessage and SMS, as a PDF with a cover page and every message and page numbered, or as a CSV. Needs iOS 26 or later.", "/messages"),
             ("TextPort for Mac or Windows", "Free apps for a computer that export your whole iMessage and SMS history to PDF, CSV or text. Its iPhone app imports 3 conversations free, and its App Store page says exporting needs a subscription.", "https://www.textport.com/"),
             ("Unbubble for Windows", "Free and open source. Plug the iPhone into a PC running Windows 10 or 11 and it reads every conversation, group chats included, and saves PDF, Excel, CSV, text, HTML, JSON or RSMF. You can search, and export only some dates or people.", WINDOWS),
             ("imessage-exporter (Mac, Linux, Windows)", "Free, open-source command-line tool. Exports every conversation, group chats included, to HTML or text, which you can print to PDF.", "https://github.com/ReagentX/imessage-exporter"),
             ("Print from Messages on a Mac", "If Messages in iCloud is on, open the conversation on the Mac and print it or make a PDF of it. Only what has synced to the Mac is included.", "https://support.apple.com/guide/messages/print-or-create-a-pdf-of-a-conversation-icht3149a8ad/mac"),
             ("Screenshots", "Free and always available, but a long thread becomes hundreds of images and most messages lose their dates.", None)],
    sections=[
      ("Side by side",
       table(["Way", "You need", "Whole thread", "Group chats", "Dates on every message", "Limit"], [
           ["Unbubble", "iPhone or iPad, iOS 26 or later", "Yes", "No", "Yes", "None on messages, pages or exports"],
           ["TextPort on a computer", "Mac, or Windows PC and cable", "Yes", "Yes", "Yes", "None, by its own account"],
           ["Unbubble for Windows", "Windows 10 or 11, USB cable", "Yes", "Yes", "Yes", "None"],
           ["imessage-exporter", "Mac, or an iPhone backup, and a terminal", "Yes", "Yes", "Yes", "Makes HTML or text; the PDF is a second step"],
           ["Messages on a Mac", "Mac with your messages synced", "What has synced", "Yes", "As Messages shows them", "One conversation at a time"],
           ["Screenshots", "Nothing", "By hand", "Yes", "No", "Your patience"]])),
      ("Which one fits you",
       ul('<strong>Only an iPhone, one conversation:</strong> Unbubble. <a href="/export-imessage-to-pdf">The steps, with pictures</a>.',
          "<strong>A Mac, many conversations:</strong> TextPort for Mac. It reads the Messages already on the Mac, with no cable and no backup.",
          "<strong>A Windows PC, many conversations:</strong> TextPort for Windows or Unbubble for Windows. TextPort also reads WhatsApp and some other chats; Unbubble is open source.",
          "<strong>A group chat, with only an iPhone:</strong> screenshots are the free way. TextPort's iPhone app does it properly, with a subscription to export.",
          "<strong>Comfortable in a terminal:</strong> imessage-exporter, which keeps edits, replies and reactions.",
          "<strong>Five messages to show a friend:</strong> screenshots are fine.")),
      ("What you get from Unbubble, before you install it",
       pair("pdf-page-1", "pdf-page-3", f"The cover and page 3 of a real export. {MADE_UP} {SAMPLE}.")
       + p('The sample is the start of a 1,240-page PDF made from 20,049 made-up messages. If it is what you need, the export costs nothing at any length. <a href="/print-text-messages-from-iphone">Printing it</a> works from the phone too.')),
      ("How to spot a limit before you start",
       p("Free downloads often stop at the export, after you have picked the conversation. Three things to look for on an app's store page or website:")
       + ul("<strong>In-App Purchases</strong> under the app's name, with weekly or yearly plans in the list.",
            "<strong>A trial counted in items.</strong> iMazing's trial covers 25 messages.",
            "<strong>What the free tier exports.</strong> Importing or viewing can be free while saving the file is not.")),
      ("How we chose",
       p("We make Unbubble, so read our order with that in mind. An option counts as free here if you can get a whole conversation out without paying or starting a trial. Prices and limits come from each product's own pages, read on December 27, 2026 and linked below. We did not run every tool on the same conversation, so nothing here ranks them on speed or accuracy.")),
    ],
    not_free=[("iMazing", "trial exports up to 25 messages; full export needs a yearly subscription", "/unbubble-vs-imazing"),
              ("Decipher TextMessage", "$29.99 one time, free trial, Mac or PC only", "/unbubble-vs-decipher-textmessage")],
    faq=[("What is the best free way to export iPhone texts to PDF?", "With only an iPhone, Unbubble: it is free with no conversation limit and makes the PDF on the phone. With a computer and many conversations, TextPort's free Mac and Windows apps, Unbubble for Windows, or imessage-exporter."),
         ("Can I export text messages to PDF without a computer?", "Yes. Unbubble and TextPort both work on the iPhone. Unbubble is free; TextPort's iPhone app imports 3 conversations free and needs a subscription to export."),
         ("Do free exports include dates and times?", "Unbubble's PDF shows the date, time and sender on every message. Screenshots usually don't."),
         ("Is a PDF of my texts accepted in court?", "That depends on the court and the case. Keep the phone and the original conversation, and ask your lawyer what format they need.")],
    sources=[("TextPort: PDF export", "https://textport.com/for/pdf-export"),
             ("TextPort's llms.txt (free tier and desktop apps)", "https://textport.com/llms.txt"),
             ("Apple: Print or create a PDF of a conversation on a Mac", "https://support.apple.com/guide/messages/print-or-create-a-pdf-of-a-conversation-icht3149a8ad/mac"),
             ("Unbubble for Windows: releases", WINDOWS),
             ("iMazing trial limits", "https://imazing.com/faq/imazing-trial"),
             ("Decipher TextMessage", "https://deciphertools.com/decipher-textmessage.html"),
             ("imessage-exporter", "https://github.com/ReagentX/imessage-exporter")])
