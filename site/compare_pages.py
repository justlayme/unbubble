"""Comparison pages for unbubble.my: Unbubble next to other ways of getting iPhone
messages out. Imported by build-guides.py.

Every competitor fact below was read on the competitor's own site, App Store listing
or repository on CHECKED (sources are listed on each page). Re-check before changing a
figure: prices and plans move. Where a competitor is the better choice, the page says so.
"""

CHECKED = "2026-12-08"
STORE = "https://apps.apple.com/us/app/unbubble-export-text-messages/id6829522001"


def utm(base, campaign):
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}utm_source=unbubble&utm_medium=site&utm_campaign={campaign}"


GM = "https://thegreymirror.com/"
TX = "https://textimony.io/"

# Unbubble's own column, reused on every page. Only what the app does (messages.html).
UB = {
    "runs": "Your iPhone. No Mac, PC, cable or backup.",
    "price": "Free. No subscription, account or paid unlock.",
    "formats": "PDF (numbered messages and pages, dates, senders, photos in place), CSV, CSV with attachments (ZIP)",
    "apps": "iMessage and SMS",
    "scope": "One one-to-one conversation at a time, optional date range",
    "source": "Open source, GPL-3.0",
}

COMPARE = [
  dict(slug="unbubble-vs-textport",
    competitor="TextPort",
    title="Unbubble vs TextPort: Free iPhone Text Export Compared",
    desc="Unbubble and TextPort both export iPhone texts to PDF or CSV without a computer. TextPort's iPhone app is a subscription after 3 chats; Unbubble is free.",
    h1="Unbubble vs TextPort, <em>side by side.</em>",
    lede="Both apps turn an iPhone conversation into a PDF or a spreadsheet on the phone itself. The differences are price, which chat apps they read, and whether you can read the code.",
    rows=[("Runs on", UB["runs"], "iPhone or iPad app, plus separate apps for Mac and Windows"),
          ("Price on iPhone", UB["price"], "Free to download; the first 3 conversations import free, then a weekly, monthly or annual subscription"),
          ("Price on a computer", "No desktop app", "TextPort for Mac and Windows are free and export the whole iMessage and SMS history"),
          ("Chat apps", UB["apps"], "iMessage, SMS, WhatsApp, Messenger, Instagram DMs, Telegram, Signal and others"),
          ("Formats", UB["formats"], "PDF, CSV, plain text"),
          ("Source code", UB["source"], "Not published that we could find")],
    pick_them="You need WhatsApp, Instagram, Telegram or Signal chats, or you have a Mac or PC and want the whole message history at once: TextPort's free desktop apps do that.",
    pick_us="You want an iMessage or SMS conversation out of your iPhone without paying, subscribing or making an account, and you want an exporter whose code anyone can check.",
    body=[("What a subscription costs", "TextPort's App Store listing shows weekly plans between $4.99 and $9.99, a $14.99 monthly plan and a $59.99 annual plan in the US store, and states that a subscription unlocks exporting. Its own site says the first 3 conversations import free. Prices vary by country and change; the App Store shows yours before you pay."),
          ("What Unbubble does differently", "Unbubble numbers every message and every page in the PDF, so you can point someone to message #412 on page 9. The whole export is made on the phone and stays there until you save or share it. There is nothing to buy.")],
    faq=[("Is TextPort free?", "TextPort's iPhone app is free to download and its site says the first 3 conversations import free; after that it needs a subscription. TextPort for Mac and Windows are free. Unbubble's iPhone app is free with no limit on conversations."),
         ("Does Unbubble export WhatsApp?", "No. Unbubble exports iMessage and SMS conversations from the Messages app."),
         ("Which one is better for court?", "Both produce dated PDFs with senders. Unbubble numbers each message and page so both sides can cite the same line. Ask your lawyer what format your court needs.")],
    sources=[("TextPort home page", "https://www.textport.com/"),
             ("TextPort on the App Store", "https://apps.apple.com/us/app/textport-text-message-export/id6745645676"),
             ("TextPort's llms.txt (free tier and desktop apps)", "https://textport.com/llms.txt")],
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
          ("Many conversations", "One-to-one conversations, one at a time", "Several conversations in one export, appended to one spreadsheet if you like"),
          ("Source code", UB["source"], "Closed source")],
    pick_them="You have a computer, need many conversations or group chats in one go, want older backup snapshots, or need RSMF for e-discovery.",
    pick_us="You only have your iPhone, need one conversation, and don't want to pay for a year of software to get it.",
    body=[("Time to first file", "iMazing's own guide says the first backup can take 30 minutes or more before messages can be browsed. Unbubble collects one conversation on the phone; long threads take a while, but there is no backup to make first."),
          ("The trial limit", "iMazing can be downloaded free, but its trial caps Messages at 25 items. Exporting a long conversation needs a subscription.")],
    faq=[("Is iMazing free?", "iMazing has a free trial with no time limit, but it limits Messages exports to 25 items. Full exports need a yearly subscription."),
         ("Do I need a computer for Unbubble?", "No. Unbubble runs on the iPhone and needs no backup or cable."),
         ("Can Unbubble export group chats?", "No. Unbubble exports one-to-one conversations. iMazing reads every conversation in the backup.")],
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
          ("Scope", UB["scope"], "Every conversation, including group chats, with date and contact filters"),
          ("Source code", UB["source"], "Open source, GPL-3.0")],
    pick_them="You are comfortable in a terminal, have a Mac or a backup, and want everything: every chat, group chats, tapbacks, edits and attachments, in an archive you control.",
    pick_us="You don't want to install Rust or open a terminal, and you need one conversation as a PDF or spreadsheet from the phone.",
    body=[("How imessage-exporter installs", "Through Cargo or Homebrew, or a prebuilt binary for Mac, then commands such as imessage-exporter -f html -c full. It is thorough: it supports iMessage, RCS, SMS and MMS, replies, edits, tapbacks and group chats."),
          ("They work together", "Archive everything on a computer with imessage-exporter, and use Unbubble on the phone when you need one conversation as a numbered PDF or a CSV.")],
    faq=[("Is imessage-exporter free?", "Yes. It is free and open source under GPL-3.0."),
         ("Can imessage-exporter make a PDF?", "It exports HTML or text. You can print the HTML to a PDF; the project documents an option that helps PDF generation."),
         ("Do I need a computer for Unbubble?", "No. Unbubble runs on the iPhone through an Apple Shortcut you approve.")],
    sources=[("imessage-exporter on GitHub", "https://github.com/ReagentX/imessage-exporter"),
             ("imessage-exporter usage", "https://github.com/ReagentX/imessage-exporter/blob/develop/imessage-exporter/README.md")],
    cross=("The Grey Mirror", utm(GM, "vs_imessage_exporter"), "Once you have the whole conversation, The Grey Mirror, from the makers of Unbubble, reads it end to end and shows the patterns in it.")),
]

# A buyer's-guide page, not a single competitor. Ranked by what someone with only an
# iPhone can do for free first; every option is something we checked.
BEST_PDF = dict(slug="best-free-way-to-export-iphone-texts-to-pdf",
    title="Best Free Ways to Export iPhone Texts to PDF (2026)",
    desc="Every free way to turn iPhone texts into a PDF, checked December 2026: on the iPhone, on a Mac or PC, or from the command line, and what each one needs.",
    h1="Free ways to get iPhone texts <em>into a PDF.</em>",
    lede="Several tools say free and mean three conversations, or 25 messages. These are the ways that are actually free, grouped by what you have in front of you.",
    options=[("Unbubble (iPhone)", "Free, open source, on the phone. One one-to-one iMessage or SMS conversation per export, as a PDF with every message and page numbered, or a CSV.", "/messages"),
             ("TextPort for Mac or Windows", "Free desktop apps that export your whole iMessage and SMS history to PDF, CSV or text. Its iPhone app is free for the first 3 conversations, then a subscription.", "https://www.textport.com/"),
             ("imessage-exporter (Mac, Linux, Windows)", "Free, open-source command-line tool. Exports every conversation, group chats included, to HTML or text, which you can print to PDF.", "https://github.com/ReagentX/imessage-exporter"),
             ("Print from Messages on a Mac", "If Messages in iCloud is on, open the conversation on the Mac and print it to PDF. Only what has synced to the Mac is included.", None),
             ("Screenshots", "Free and always available, but a long thread becomes hundreds of images and most messages lose their dates.", None)],
    not_free=[("iMazing", "trial exports up to 25 messages; full export needs a yearly subscription", "/unbubble-vs-imazing"),
              ("Decipher TextMessage", "$29.99 one time, free trial, Mac or PC only", "/unbubble-vs-decipher-textmessage")],
    faq=[("What is the best free way to export iPhone texts to PDF?", "With only an iPhone, Unbubble: it is free with no conversation limit and makes the PDF on the phone. With a Mac or PC and many conversations, TextPort's free desktop apps or imessage-exporter."),
         ("Can I export text messages to PDF without a computer?", "Yes. Unbubble and TextPort both work on the iPhone. Unbubble is free; TextPort's iPhone app is free for 3 conversations."),
         ("Do free exports include dates and times?", "Unbubble's PDF shows the date, time and sender on every message. Screenshots usually don't."),
         ("Is a PDF of my texts accepted in court?", "That depends on the court and the case. Keep the phone and the original conversation, and ask your lawyer what format they need.")],
    sources=[("TextPort: PDF export", "https://textport.com/for/pdf-export"),
             ("iMazing trial limits", "https://imazing.com/faq/imazing-trial"),
             ("Decipher TextMessage", "https://deciphertools.com/decipher-textmessage.html"),
             ("imessage-exporter", "https://github.com/ReagentX/imessage-exporter")])
