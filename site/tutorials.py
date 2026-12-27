"""The four main message guides, written as full tutorials. Imported by build-guides.py.

Every statement about Unbubble was checked against the iPhone app's source for 1.3.2 (ios/ in this
repository) and its App Store text. The pictures are the app itself, running a made-up conversation
between two made-up people; the sample files are that conversation's real export. Statements about
other products come from the sources listed on the page, read on CHECKED.
"""
from appstore import WINDOWS, WINDOWS_VERSION, WINDOWS_DATE, day

CHECKED = "2026-12-27"
SAMPLE_PDF = "/samples/unbubble-sample-conversation.pdf"
SAMPLE_CSV = "/samples/unbubble-sample-messages.csv"

SHOTS = {  # file: (width, height, alt)
    "app-home": (480, 1043, "Unbubble's first screen on an iPhone, with the steps and the Start export button"),
    "app-reading": (480, 720, "Unbubble reading a conversation: 12,586 messages found, back to February 2020"),
    "app-files": (480, 560, "Unbubble saving a conversation's photos and files: 120 files saved"),
    "app-finished-text": (480, 1043, "The finished screen: 20,049 messages, a date switch, and the choices CSV, PDF, and Add photos and files"),
    "app-finished": (480, 1043, "The finished screen with photos added: CSV, PDF, and CSV with attachments"),
    "app-notes-finished": (480, 1043, "Unbubble's Notes export: 412 notes, with Markdown, PDF and CSV to choose from"),
    "app-ipad-finished": (900, 1200, "Unbubble on an iPad, showing a finished export of 20,049 messages"),
    "pdf-page-1": (1000, 1294, "Cover page of an Unbubble PDF: first and last message, number sent and received, time zone and SHA-256 fingerprint"),
    "pdf-page-2": (1000, 1294, "A page of an Unbubble PDF: numbered messages under each day, with time and sender, and a photo in place"),
    "pdf-page-3": (1000, 1294, "A page of an Unbubble PDF with messages No. 14 to No. 30 and the page number at the foot"),
}


def img(name, lazy=True):
    w, h, alt = SHOTS[name]
    return f'<img src="/img/{name}.webp" width="{w}" height="{h}" alt="{alt}"' + (' loading="lazy" decoding="async">' if lazy else ">")


def fig(name, caption):
    return f'<figure class="paper">{img(name)}<figcaption>{caption}</figcaption></figure>'


def pair(a, b, caption):
    return f'<figure class="paper two"><div>{img(a)}{img(b)}</div><figcaption>{caption}</figcaption></figure>'


def table(head, rows):
    th = "".join(f'<th scope="col">{h}</th>' for h in head)
    tr = "".join(f'<tr><th scope="row">{r[0]}</th>' + "".join(f"<td>{c}</td>" for c in r[1:]) + "</tr>" for r in rows)
    return f'<div class="tablewrap" tabindex="0" role="region" aria-label="{head[0]} table"><table class="cmp">' f"<thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>"


def ul(*items):
    return '<ul class="plain">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def p(*paragraphs):
    return "".join(f"<p>{t}</p>" for t in paragraphs)


SAMPLE = f'<a href="{SAMPLE_PDF}">Download the sample PDF</a> (10 pages)'
MADE_UP = "The people and messages are made up; the pages are what the app wrote."

APPLE_PRINT = ("Apple: Use AirPrint to print from your iPhone or iPad", "https://support.apple.com/en-us/109349")
APPLE_MAC = ("Apple: Print or create a PDF of a conversation, Messages User Guide for Mac", "https://support.apple.com/guide/messages/print-or-create-a-pdf-of-a-conversation-icht3149a8ad/mac")
TP_PDF = ("TextPort: PDF export, with its table of other methods", "https://textport.com/for/pdf-export")
TP_LLMS = ("TextPort: free tier and desktop apps", "https://textport.com/llms.txt")
TP_STORE = ("TextPort on the App Store", "https://apps.apple.com/us/app/textport-text-message-export/id6745645676")
IM_TRIAL = ("iMazing: what the trial includes", "https://imazing.com/faq/imazing-trial")
DECIPHER = ("Decipher TextMessage: price and systems", "https://deciphertools.com/decipher-textmessage.html")
UB_SOURCE = ("Unbubble for iPhone: source code and notes on how it works", "https://github.com/justlayme/unbubble/tree/main/ios")
UB_WINDOWS = ("Unbubble for Windows: releases", WINDOWS)

INSTALL = ("Install Unbubble and open it", "Get it free from the App Store. It needs an iPhone or iPad on iOS or iPadOS 26 or later. There is no account to make.", "app-home")
SHORTCUT = ("Tap Start export and add the Shortcut", "Apple lets Shortcuts read Messages, not other apps, so Unbubble works through a Shortcut. The first time, Start export opens Apple's page for it: tap Add Shortcut, then go back to Unbubble. You only do this once.", None)
READ = ("Leave it open while it reads", "Keep the phone unlocked and plugged in. Unbubble reads back through your messages and shows how many it has found and how far back it is. Long conversations take a while.", "app-reading")

FAQ_GROUP = ("Does it work with group chats?", "Not on the iPhone: Unbubble for iPhone exports conversations with one other person, and says so if you pick a group. The free Windows app reads group chats too.")
FAQ_DELETED = ("Can I get back messages I deleted?", "No. Unbubble exports what is in the conversation on the phone now.")

LONG_TROUBLE = [
    "<strong>Nothing arrives from Shortcuts.</strong> iPhone is usually waiting for an answer. Open Shortcuts and tap Always Allow.",
    "<strong>It asks about 127.0.0.1.</strong> That is the iPhone's own address for itself. The Shortcut uses it to hand messages to the app on the same phone, so tap Allow.",
    "<strong>It stopped part of the way.</strong> What was read is saved. Open Unbubble and tap Resume.",
    "<strong>Older messages are missing.</strong> iPhone reads from its Messages search index, which can take hours or days to rebuild after an update or on a new phone. Leave the phone charging on Wi-Fi overnight and export again.",
    "<strong>Only one side shows up.</strong> iPhone can file part of a conversation under another number or email. Unbubble looks for it and asks whether it is the same person.",
]

TUTORIALS = [
  dict(slug="print-text-messages-from-iphone",
    title="How to Print Text Messages from iPhone (Whole Thread, Free)",
    desc="Print a whole iPhone text conversation with dates, times and senders: turn it into one numbered PDF on the phone, then print with AirPrint. Free, no computer.",
    h1="How to print text messages from an iPhone",
    tagline="A whole conversation, not screenshots.",
    answer="Messages on the iPhone has no Print button for a conversation. Turn the conversation into a PDF first, then print the PDF. Unbubble, a free and open-source app, makes that PDF on the iPhone itself, with the date, time and sender of every message.",
    steps=[INSTALL, SHORTCUT,
      ("Pick the conversation", "Shortcuts asks which chat you want. Choose a conversation with one other person and tap Always Allow each time iPhone asks.", None),
      READ,
      ("Choose the dates and photos to print", "To print one week or one month, turn on Only export some dates. To see photos on the printed pages, tap Add photos and files and let it finish.", "app-finished-text"),
      ("Tap PDF, then Print", "When the PDF is ready, iPhone's share sheet opens. Tap Print, pick your printer and the pages you want, and tap Print again.", "app-finished")],
    sections=[
      ("What the printed pages look like",
       p("The first page is a cover: who the conversation is with, the first and last message, how many were sent and received, the number of pages and the time zone. After that come the messages under a heading for each day. Each has a number, its time to the second and its sender, and each page has the dates it covers and its page number at the foot.")
       + pair("pdf-page-1", "pdf-page-3", f"The cover and page 3 of an Unbubble export. {MADE_UP} {SAMPLE}.")
       + p("Test-print a couple of pages from the sample before you export your own. It shows how the text size and the photos come out on your printer.")),
      ("Can I print text messages from my iPhone without a computer?",
       p("Yes, if the printer supports AirPrint. The phone and the printer have to be on the same Wi-Fi network. Without an AirPrint printer, the PDF still does the job:")
       + ul("<strong>AirDrop or email it</strong> to any computer and print it there.",
            "<strong>Save it to Files</strong> and open it later from iCloud Drive.",
            "<strong>Take it to a print shop</strong> as a PDF. It is ordinary US Letter pages, dark text on white, so nothing needs adjusting.")),
      ("How to print iMessages and SMS texts",
       p("The steps are the same for both. Blue iMessages and green SMS texts with the same person sit in one conversation on the iPhone, and Unbubble keeps them together in the order they were sent. Reactions are printed as their own numbered lines, marked Reaction.",
         "On paper every message is plain text under a name and a time instead of a colored bubble. That uses less ink, and it stays readable in black and white, where blue and green bubbles turn into similar grays.")),
      ("How to print text messages for free",
       p("Unbubble has nothing to buy: no trial, no page limit, no subscription. Some other tools with the word free have a limit that matters when you print a long thread. iMazing's trial exports 25 messages. TextPort's iPhone app imports 3 conversations free, but its App Store page says exporting needs a subscription; its Mac and Windows apps are free.")
       + table(["Way to print", "What it needs", "Cost", "What to know"], [
           ["Unbubble on the iPhone", "iOS 26 or later", "Free", "One conversation at a time, numbered messages and pages, optional photos"],
           ["Messages on a Mac", "A Mac with your messages on it", "Free", "Apple's guide covers printing a conversation or making a PDF of it. Only what has reached the Mac is there"],
           [f'<a href="{WINDOWS}">Unbubble for Windows</a>', "Windows 10 or 11 and a USB cable", "Free", "Reads every conversation, group chats included, and makes one PDF each"],
           ['<a href="/unbubble-vs-textport">TextPort</a>', "iPhone, Mac or Windows PC", "Free on a computer; subscription to export on iPhone", "Prints chat bubbles or a numbered transcript"],
           ['<a href="/unbubble-vs-decipher-textmessage">Decipher TextMessage</a>', "Mac or Windows PC", "$29.99 once", "Reads an iPhone backup, or Messages on a Mac"],
           ["Screenshots", "Nothing", "Free", "Fine for a handful of messages. Most show no date, and a long thread becomes hundreds of images"]])),
      ("How to print only part of a conversation",
       p("There are two ways, and they give different page and message numbers. <strong>Choose dates in Unbubble</strong> and the PDF holds only those days, numbered from 1, and the cover says which dates were chosen and how many messages were read in all. <strong>Export everything and choose pages in the print screen</strong> and each message keeps the number it has in the full record.",
         "If someone else has the full PDF and you will both be pointing at the same messages, the second way keeps your numbers in step.")),
      ("How many pages will it be?",
       p("Short messages take about 16 to a page. Our test conversation of 20,049 short messages and 181 photos came to 1,240 pages, so look at the page count on the cover before you print. If it is more than you want on paper, pick a date range, print two pages per sheet, or print the part you need and keep the rest as a file.")),
      ("Printing text messages for court or a lawyer",
       p('Ask the court or your lawyer first what they accept: rules on format, copies and who has to vouch for a printout differ from place to place. Keep the phone and the original conversation too, because the printout is a copy. <a href="/text-messages-for-court">How to print text messages for court from an iPhone</a> covers what the record shows and what it does not prove.')),
      ("If something goes wrong", ul(*LONG_TROUBLE,
         "<strong>No printer is listed.</strong> Check that the printer supports AirPrint and is on the same Wi-Fi network as the phone.")),
    ],
    faq=[("How do I print text messages from my iPhone?", "Export the conversation to a PDF with Unbubble, then tap Print in the share sheet. Messages itself has no Print button on the iPhone."),
         ("Can you print out text messages with dates and times?", "Yes. Every message in Unbubble's PDF has its date, its time and its sender."),
         ("Can I print texts from my iPhone for free?", "Yes. Unbubble is free with no page limit. You pay only for paper and ink."),
         ("Can I print the photos in the conversation?", "Yes. Tap Add photos and files before you make the PDF and photos still on the phone are printed under their message. Videos and other files are listed by name."),
         ("Can I print a year of messages?", "Yes. Choose a date range before you make the PDF, and check the page count on the cover."),
         FAQ_GROUP, FAQ_DELETED],
    related=["text-messages-for-court", "export-imessage-to-pdf", "export-text-messages-from-iphone", "export-imessage-without-computer", "export-text-messages-to-csv"],
    sources=[APPLE_PRINT, APPLE_MAC, TP_PDF, TP_STORE, IM_TRIAL, DECIPHER, UB_WINDOWS, UB_SOURCE]),

  dict(slug="export-imessage-to-pdf",
    title="How to Export iMessage to PDF on iPhone (Free, No Computer)",
    desc="Save a whole iMessage conversation as one PDF on your iPhone: dates, times, senders, numbered messages, photos in place and a cover page. Free, no computer.",
    h1="How to export iMessage to PDF on an iPhone",
    tagline="One file for the whole conversation, made on the phone.",
    answer="You can turn a whole iMessage conversation into a PDF on the iPhone itself. Unbubble is a free, open-source app that does it with no Mac, PC, backup or subscription. It reads the conversation through an Apple Shortcut you approve and builds the PDF on the phone.",
    steps=[INSTALL, SHORTCUT,
      ("Choose the iMessage conversation", "Pick a chat with one other person when Shortcuts asks, and tap Always Allow at each prompt.", None),
      READ,
      ("Add the photos", "A PDF made straight away holds the text. To put the photos in it, tap Add photos and files first: Unbubble goes back through the conversation for them.", "app-files"),
      ("Tap PDF", "The app builds the file and opens the share sheet. Save it to Files, AirDrop it, email it or print it.", "app-finished")],
    sections=[
      ("What is in the PDF",
       pair("pdf-page-1", "pdf-page-2", f"The cover and first page of messages from a real export. {MADE_UP} {SAMPLE}.")
       + ul("<strong>A cover page</strong> with the first and last message, how many were sent and received, photos and files saved, pages, time zone, and when the messages were read.",
            "<strong>A number on every message</strong>, with its time and sender, under a heading for each day.",
            "<strong>Photos in place</strong>, under the message they came with. Videos and other files are listed by name.",
            "<strong>Reactions</strong>, each marked as a reaction.",
            "<strong>A footer on every page</strong> with the name of the conversation, the dates on that page, and the page number out of the total.",
            "<strong>What is missing.</strong> If iPhone could not hand over part of the conversation, or you chose only some dates, the cover says so.")
       + p("If iPhone gives no way to tell who sent a message, the PDF says Unknown instead of guessing.")),
      ("The fingerprint on the cover, and how to check it",
       p(f'The cover prints a SHA-256 fingerprint. It belongs to the CSV made from the same export: change one character of that CSV and its fingerprint no longer matches the PDF. Keep the two files together and anyone can compare them.',
         f'Try it with ours. Download the <a href="{SAMPLE_CSV}" download>sample CSV</a> (2.3 MB, 20,049 messages) and run <code>shasum -a 256</code> on it in Terminal on a Mac, or <code>certutil -hashfile</code> with <code>SHA256</code> at the end on Windows. The result starts with <code>bd3afed23e19</code> and ends with <code>889218335</code>, as printed on the cover above.',
         "The fingerprint shows that the CSV has not changed since the PDF was made. It does not show who wrote a message.")),
      ("PDF, screenshots or a Mac?",
       table(["Method", "Whole thread", "Dates and senders", "Good for"], [
           ["Unbubble on the iPhone", "Yes, one conversation per file", "On every message", "One conversation, with only the phone at hand"],
           ["Screenshots", "Only by scrolling and capturing every screen", "Dates only where Messages shows them", "A few messages, or showing exactly how a bubble looked"],
           ["Messages on a Mac", "What has reached that Mac", "As Messages shows them", "People who already have the thread on a Mac"],
           ['A desktop tool such as <a href="/unbubble-vs-imazing">iMazing</a>', "Yes, and other conversations too", "Yes", "Many conversations at once, from a backup"]])
       + p('For every option with its price, see <a href="/best-free-way-to-export-iphone-texts-to-pdf">free ways to export iPhone texts to PDF</a>.')),
      ("Long conversations and file size",
       p("There is no message limit. The conversation in our pictures runs from 2016 to 2026: 20,049 messages and 181 small photos made a PDF of 1,240 pages and 6.4 MB. Real photos are larger, so expect a bigger file if you add many.",
         "If a file is too big to email, use AirDrop or a shared iCloud Drive link, or turn on Only export some dates and make one PDF per year.")),
      ("Where the PDF is made and kept",
       p('On the phone. Unbubble has no server and no account, and nothing is uploaded to make the file. The export stays in the app, outside your iCloud and computer backups, until you delete it or share it. The <a href="https://github.com/justlayme/unbubble/blob/main/ios/PRIVACY.md">privacy policy</a> and the <a href="https://github.com/justlayme/unbubble">source code</a> are public.')),
      ("If the export stops or looks incomplete", ul(*LONG_TROUBLE)
       + p("Before you rely on the file, compare its first and last messages with the conversation in Messages.")),
    ],
    faq=[("Is exporting iMessage to PDF free?", "Yes. PDF, CSV and attachment exports are all free in Unbubble, with no subscription, account or purchase."),
         ("Can I export iMessage to PDF without a Mac?", "Yes. Unbubble makes the PDF on the iPhone or iPad."),
         ("Are SMS messages included?", "Yes. Green SMS texts and blue iMessages with the same person are exported together, in order."),
         ("Can I search the PDF?", "Yes. The messages are real text, not pictures, so you can search, select and copy them."),
         ("Can I edit the PDF afterwards?", "Unbubble makes a finished record. If you want to sort, filter or work on the messages, export a CSV as well."),
         ("How long does a long conversation take?", "It depends on how many messages the phone has to read through. Keep Unbubble open and the phone unlocked and plugged in. If it stops, it carries on from where it was."),
         FAQ_GROUP],
    related=["print-text-messages-from-iphone", "text-messages-for-court", "export-text-messages-to-csv", "export-text-messages-from-iphone", "export-imessage-without-computer"],
    sources=[UB_SOURCE, IM_TRIAL, APPLE_MAC]),

  dict(slug="export-text-messages-from-iphone",
    title="How to Export Text Messages from iPhone (Free, 2026 Guide)",
    desc="Export or download a whole iPhone text conversation as a PDF or spreadsheet for free, on the phone itself, or on a Mac or PC. Every way compared, step by step.",
    h1="How to export text messages from an iPhone",
    tagline="Every way to get a conversation out, and what each one keeps.",
    answer="Messages on the iPhone has no Export button. With only the phone, use Unbubble: it is free and open source, and saves a conversation with one other person as a PDF or CSV without a computer. For every conversation at once, or group chats, use a Mac or PC.",
    steps=[INSTALL, SHORTCUT,
      ("Pick who the conversation is with", "Shortcuts shows your chats. Choose one with one other person and tap Always Allow whenever iPhone asks.", None),
      READ,
      ("Choose a format", "PDF to read or print, CSV for a spreadsheet. Tap Add photos and files first if you want those too; CSV with attachments then appears as a third choice.", "app-finished"),
      ("Save or share the file", "Pick Save to Files, AirDrop, Mail or any app in the share sheet. The file goes only where you send it.", None)],
    sections=[
      ("Every way to export iPhone texts, compared",
       table(["Method", "Runs on", "Conversations", "Files you get", "Cost"], [
           ["Unbubble", "iPhone or iPad, iOS 26 or later", "One at a time, with one other person", "PDF, CSV, ZIP with attachments", "Free, open source"],
           [f'<a href="{WINDOWS}">Unbubble for Windows</a>', "Windows 10 or 11, USB cable", "All, group chats included", "PDF, Excel, CSV, text, HTML, JSON, RSMF", "Free, open source"],
           ['<a href="/unbubble-vs-textport">TextPort</a>', "iPhone, Mac or Windows", "One or more on iPhone; all on a computer", "PDF, CSV, text", "Computer apps free; iPhone app needs a subscription to export"],
           ['<a href="/unbubble-vs-imessage-exporter">imessage-exporter</a>', "Mac, Linux or Windows command line", "All, group chats included", "HTML or text", "Free, open source"],
           ['<a href="/unbubble-vs-imazing">iMazing</a>', "Mac or Windows", "All", "PDF, Excel, CSV, text", "Yearly subscription; the trial exports 25 messages"],
           ['<a href="/unbubble-vs-decipher-textmessage">Decipher TextMessage</a>', "Mac or Windows", "All", "PDF, CSV, text", "$29.99 once"],
           ["Messages on a Mac", "Mac", "One at a time", "PDF or paper", "Free"],
           ["Screenshots", "iPhone", "What fits on screen", "Images", "Free"]])
       + p("We make Unbubble. The other rows come from each product's own pages, listed under Sources.")),
      ("Which file should you choose?",
       ul('<strong>PDF</strong> for reading, printing, or handing to someone. Messages and pages are numbered. <a href="/export-imessage-to-pdf">How to export iMessage to PDF</a> shows the pages.',
          '<strong>CSV</strong> for sorting, searching and counting in Excel, Numbers or Google Sheets. <a href="/export-text-messages-to-csv">What each column holds</a>.',
          "<strong>CSV with attachments</strong> when you want the photos, videos and files themselves. It is a ZIP holding the spreadsheet and an attachments folder, and each row names its file.")
       + p("You can make all of them from one read of the conversation. The export stays in the app until you delete it, so there is no need to choose just one.")
       + "<p>These are the first rows of the sample CSV:</p>"
       + table(["Date", "Time", "Sender", "Direction", "Type", "Message"], [
           ["2016-01-01", "10:30:29", "Sam Rivera", "Received", "Message", "How did the interview go?"],
           ["2016-01-01", "12:04:34", "Sam Rivera", "Received", "Message", "Happy birthday!!"],
           ["2016-01-01", "12:18:05", "Sam Rivera", "Received", "Message", "Did you see the game last night?"],
           ["2016-01-01", "13:00:13", "Alex Morgan", "Sent", "Message", "Haha that's perfect"]])
       + p(f'The file also has a full timestamp with its time zone and a column for attachments. <a href="{SAMPLE_CSV}" download>Download the sample CSV</a> (2.3 MB) or the <a href="{SAMPLE_PDF}">sample PDF</a> (10 pages). Both are real exports of a made-up conversation.')),
      ("How to save or download a whole text conversation",
       p("Leave Only export some dates off and Unbubble saves everything iPhone can hand over, back to the first message. The finished screen shows the first and last dates, so you can see at a glance whether it reached the beginning.",
         "The Files app is the simplest place to keep it. Save the PDF or CSV to On My iPhone to keep it on the phone, or to iCloud Drive to open it on your other devices.")),
      ("How to get text messages from an iPhone to a computer",
       p("For one conversation, export it on the phone and send the file across. AirDrop works for a Mac; for a PC, use iCloud Drive or email.",
         f'For everything on the phone, a computer is quicker. The free <a href="{WINDOWS}">Unbubble app for Windows</a> (version {WINDOWS_VERSION}, {day(WINDOWS_DATE)}) reads the messages over a USB cable, group chats included, and keeps only messages and contacts from what the phone sends. The first run takes about as long as an iPhone backup. There is no Unbubble app for Mac; on a Mac, TextPort for Mac and imessage-exporter are both free.')),
      ("What an export does not include",
       ul("Messages that have been deleted from the phone.",
          "Photos and files that iPhone no longer holds, for example ones kept only in iCloud. The PDF's cover says about how many are missing.",
          "Group chats, on the iPhone. WhatsApp, Instagram and other chat apps, on any version.")),
      ("If the export stops or looks incomplete", ul(*LONG_TROUBLE)),
    ],
    faq=[("Can you export text messages from an iPhone for free?", "Yes. Unbubble exports a conversation to PDF or CSV for free, with no subscription, account or paid unlock."),
         ("What app exports text messages from an iPhone?", "Unbubble does it on the phone for free. TextPort also runs on the iPhone, with a subscription to export. iMazing and Decipher TextMessage run on a computer."),
         ("Can I export only part of a conversation?", "Yes. When the reading is done, turn on Only export some dates and pick the first and last day."),
         ("Does the other person know I exported our texts?", "No. The app reads the conversation on your own phone and sends nothing to anyone."),
         ("Can I move the export into a new phone's Messages app?", "No. An export is a file to read, print or analyze. To move conversations to a new iPhone, use Apple's own transfer or an iCloud or computer backup."),
         ("Is Unbubble safe?", "Its source code is public under GPL-3.0, the export is made on your iPhone, and there is no account or server."),
         FAQ_GROUP],
    related=["export-imessage-to-pdf", "export-text-messages-to-csv", "print-text-messages-from-iphone", "export-imessage-without-computer", "text-messages-for-court"],
    sources=[TP_LLMS, TP_STORE, IM_TRIAL, DECIPHER, ("imessage-exporter on GitHub", "https://github.com/ReagentX/imessage-exporter"), APPLE_MAC, UB_WINDOWS, UB_SOURCE]),

  dict(slug="text-messages-for-court",
    title="How to Print Text Messages for Court from an iPhone",
    desc="Make a dated, page-numbered record of an iPhone text conversation to give your lawyer or print for court: what it shows, how to check it, and its limits.",
    h1="How to print text messages for court from an iPhone",
    tagline="A complete, numbered record of the conversation, made on your phone.",
    answer="Export the whole conversation to a PDF that shows the date, time and sender of every message, with numbered pages, then print it or send it to your lawyer. Unbubble makes that PDF free on the iPhone. What a court accepts depends on the court, so ask before you file.",
    steps=[
      ("Ask what format is needed", "Your lawyer, the court clerk or a self-help center can tell you what the court wants: paper or PDF, how many copies, which messages, and whether phone numbers have to show.", None),
      ("Leave the conversation as it is", "The phone holds the original and the export is a copy. Unbubble only reads the conversation; it changes and deletes nothing in Messages.", None),
      ("Export the conversation", "Install Unbubble, tap Start export, add its Shortcut the first time, and pick the conversation. Keep the phone unlocked and plugged in while it reads.", "app-reading"),
      ("Add photos and files", "If pictures matter, tap Add photos and files so they appear under the messages they came with.", "app-finished-text"),
      ("Make the PDF and the CSV", "Tap PDF, save it, then tap CSV and save that too. The PDF's cover carries the fingerprint of that CSV, so keep the two together.", "app-finished"),
      ("Check it against the phone", "Compare the first and last messages, a few in the middle, and the names. Read the cover: it says if anything is not in the file.", None),
      ("Print it or send it", "Print from the share sheet, or email the PDF to your lawyer. Keep an unmarked copy of both files.", None)],
    sections=[
      ("What the record shows",
       fig("pdf-page-1", f"The cover page of an Unbubble export. {MADE_UP} {SAMPLE}.")
       + ul("<strong>The span:</strong> the first and last message, with date and time.",
            "<strong>The count:</strong> how many messages in all, and how many were sent and received.",
            "<strong>When it was made:</strong> the time the messages were read from the phone and the time the file was made.",
            "<strong>The time zone</strong> used for every time in the record.",
            "<strong>What is not there:</strong> chosen dates, stretches iPhone could not hand over, and photos that did not come through.",
            "<strong>A SHA-256 fingerprint</strong> of the CSV from the same export.")
       + p("Inside, each message has a number, a time to the second and a sender, and each page has its number out of the total. So “message No. 412, page 27” means the same thing to everyone holding a copy.")
       + fig("pdf-page-2", "Numbered messages under each day, with a photo shown where it was sent.")),
      ("What it does not prove",
       p("An export is a copy of what the phone shows. It is not a certified or forensic record, and it does not settle these points:")
       + ul("<strong>Who was holding the phone.</strong> The record gives the contact's name and which side sent the message, not who typed it.",
            "<strong>Whether names match numbers.</strong> Names come from your contacts. If a phone number has to be shown, ask how to include it.",
            "<strong>Whether anything was deleted earlier.</strong> Unbubble reads what is in the conversation now.",
            "<strong>Whether it will be admitted.</strong> That is for the court to decide under its own rules.")
       + p("The fingerprint has limits too. It shows that the CSV has not changed since the PDF was made. It says nothing about what happened before the export.")),
      ("How to use the fingerprint",
       p(f'Anyone with the CSV can work out its SHA-256 and compare it with the cover, using tools built into Mac and Windows. <a href="/export-imessage-to-pdf">The PDF guide</a> has the commands and a sample pair to try. Do not open and re-save the CSV in a spreadsheet: saving rewrites the file, and the fingerprint will no longer match. Work on a copy.')),
      ("The whole conversation or only some messages?",
       p("Unbubble can do either, and the cover says which. With a date range it prints the dates chosen and how many of the messages it read are in the file. The numbers then start from 1 for that range, so a message can have a different number in the full export. If both exist, say which one you are citing.",
         "Whether to give the whole conversation or an extract is a question for your lawyer.")),
      ("Why not screenshots?",
       p("A screenshot shows how a message looked, which can be useful next to a full record. On their own, screenshots are hard to follow in number: many show no date, the order depends on file names, and there is no way to see what sits between two images.")),
      ("Questions to take to your lawyer or the court",
       ul("Do you want paper, PDF or both, and how many copies?",
          "Do you want the full conversation or certain dates?",
          "Do phone numbers have to appear as well as names?",
          "Does anyone have to sign a statement about how the record was made?",
          "Should I keep or bring the phone?")),
      ("Finding the messages that matter",
       p('A long conversation can hold a few messages that matter and thousands that do not. <a href="https://textimony.io/?utm_source=unbubble&amp;utm_medium=site&amp;utm_campaign=texts_for_court">Textimony</a>, from the makers of Unbubble, is made for custody, divorce and harassment cases: it reads the conversation, ranks each message by its impact on the case, and numbers them as exhibits for your lawyer to review. It is a separate, paid product that starts with a free preview. You never need it to make or keep an export.')),
    ],
    faq=[("Will a court accept text messages printed from an iPhone?", "That depends on the court and the case. Ask your lawyer or the court clerk what format they need and what has to come with it."),
         ("Do the printed messages show dates, times and senders?", "Yes. Every message has its date, time and sender, and every page is numbered."),
         ("Can I export just part of a conversation?", "Yes. Choose a date range before you make the PDF. The cover then says which dates were chosen."),
         ("Does the PDF show phone numbers?", "It shows the name from your contacts. A person who is not in your contacts appears under their number or email."),
         ("Is Unbubble a certified or forensic tool?", "No. It is a free, open-source app that makes a readable copy of a conversation. Its code is public, so anyone can check how the record is made."),
         ("Are my messages uploaded?", "No. Unbubble has no server. The files stay on your iPhone until you send them somewhere."),
         FAQ_DELETED],
    related=["print-text-messages-from-iphone", "export-imessage-to-pdf", "export-text-messages-to-csv", "export-text-messages-from-iphone", "export-imessage-without-computer"],
    note="This page explains what the app does. It is not legal advice.",
    sources=[UB_SOURCE, APPLE_PRINT]),
]
