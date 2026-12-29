import Foundation
import ImageIO
import UniformTypeIdentifiers

/// The same record as words: plain text, a web page that opens without the internet, JSON for
/// other programs, and what Copy puts on the clipboard. All read the `ExportDocument`, and say
/// before the messages what the PDF's cover says.
extension Exporter {
    /// Writes in pieces, so a long chat is never in memory as one string.
    private final class Pieces {
        private let handle: FileHandle
        private var chunk = ""

        init(_ url: URL) throws { handle = try FileHandle(forWritingTo: url) }

        func add(_ text: String) throws {
            chunk += text
            if chunk.utf8.count > 1 << 18 { try flush() }
        }

        func add(_ data: Data) throws {
            try flush()
            try handle.write(contentsOf: data)
        }

        func close() throws {
            try flush()
            try handle.close()
        }

        private func flush() throws {
            try Task.checkCancellation()
            guard !chunk.isEmpty else { return }
            try handle.write(contentsOf: Data(chunk.utf8))
            chunk = ""
        }
    }

    /// Removed again when it can't be finished: half a record would read as a whole one.
    private static func written(_ url: URL, _ body: (Pieces) throws -> Void) throws -> URL {
        do {
            let pieces = try Pieces(url)
            try body(pieces)
            try pieces.close()
            return url
        } catch {
            try? FileManager.default.removeItem(at: url)
            throw error
        }
    }

    /// The people are always named here; a number or an email only when it was asked for.
    private static func people(_ document: ExportDocument) -> [[String]] {
        document.peopleTable(document.options.people.contains(.messageCount) ? document.options.people : document.options.people + [.messageCount])
    }

    // MARK: Plain text

    static func text(_ document: ExportDocument) throws -> URL {
        guard document.count > 0 else { throw Failure.nothing }
        let fingerprint = try digest(document)
        return try written(destination(base(document), "txt")) { file in
            try file.add("Message record\nConversation with \(document.record.chat)\n\n")
            for fact in document.facts(fingerprint: fingerprint) { try file.add("\(fact.label): \(oneLine(fact.value))\n") }
            try file.add("\nPeople\n")
            let table = people(document), heads = table[0]
            for row in table.dropFirst() {
                let rest = zip(heads, row).dropFirst().map { "\($0): \(oneLine($1))" }
                try file.add("\(oneLine(row[0])). \(rest.joined(separator: ". "))\n")
            }
            // Every line of a message is set in, so no message can be taken for the start of another.
            try file.add("\n\(document.note(for: .text)) Each message begins with its number, and its own words are set in from the edge.\n\n")
            let day = document.format(.full), time = clock(document)
            var last = ""
            for item in document.items {
                let today = day.string(from: item.date)
                if today != last { try file.add("\(today)\n\n"); last = today }
                try file.add("No. \(item.number.formatted()) · \(time.string(from: item.date)) · \(document.senderLine(item))\(document.kind(item))\n")
                for line in item.body.split(omittingEmptySubsequences: false, whereSeparator: \.isNewline) where !item.body.isEmpty { try file.add("    \(line)\n") }
                for name in document.files(item) { try file.add("    [\(oneLine(name))]\n") }
                try file.add("\n")
            }
        }
    }

    private static func oneLine(_ text: String) -> String { text.split(whereSeparator: \.isNewline).joined(separator: "; ") }

    /// The time of day with its seconds, as the PDF writes it.
    private static func clock(_ document: ExportDocument) -> DateFormatter {
        let time = document.format(.none, .none)
        time.setLocalizedDateFormatFromTemplate("jmmss")
        return time
    }

    // MARK: Copy

    /// Messages as they are pasted into an email or a note: when, who and the words. All of
    /// them, or the ones at `picked`.
    static func copied(_ document: ExportDocument, _ picked: [Int]? = nil) -> String {
        let when = document.format(.medium, .short)
        return (picked ?? Array(0..<document.count)).lazy.filter { (0..<document.count).contains($0) }.map { index -> String in
            let item = document[index], body = item.body
            let files = document.files(item).map { "[\($0)]" }
            let state = item.isPending ? " (scheduled, not sent yet)" : ""
            return "[\(when.string(from: item.date))] \(document.senderLine(item))\(state): " + ((body.isEmpty ? [] : [body]) + files).joined(separator: "\n")
        }.joined(separator: "\n")
    }

    // MARK: JSON

    private struct Head: Encodable {
        struct Person: Encodable {
            struct Name: Encodable { let name: String; let messages: Int; let howKnown: String }
            struct Detail: Encodable { let value: String; let source: String; let addedAt: String? }
            let name: String, side: String, messages: Int
            let namesGiven: [Name]
            let details: [Detail]?
        }
        struct Span: Encodable { let from: String; let to: String }
        struct Missing: Encodable {
            let unreadable: Int, busyStretches: Int, scheduledLeftOut: Int, attachments: Int
            let notRead: [Span], skippedByChoice: [Span]
            /// Stretches whose photos and files are not here: passed over, or given up on.
            let photosSkippedByChoice: [Span], photosNotRead: [Span]
            /// Nearly all of the phone's messages begin on this day, so older ones may be missing.
            let phoneHistoryBegins: String?
            let readBackTo: String?, readFrom: String?, newestNotReadUnder: String?, oneSide: String?
        }
        struct Counts: Encodable { let messages, sent, received, unknown, reactions, stickers, scheduled, attachments: Int }
        let format = "unbubble.messages", version = 1
        let conversation: String, exportedBy: String, messagesReadWith: String?, fileMadeWith: String?, preparedBy: String?, caseName: String?, caseNumber: String?, exhibit: String?
        let messagesReadAt: String?, fileMadeAt: String, timeZone: String
        let numbering: String
        let datesChosen: Span?
        let messagesInWholeChat: Int?
        /// The zones the phone's own clock was set to while the chat was read.
        let phoneTimeZones: [String]?
        let counts: Counts
        let people: [Person]
        let missing: Missing
        let clocksWentBack: [Span]
        let csvSHA256: String
        let about: [String: String]
    }

    private struct Line: Encodable {
        struct File: Encodable { let file: String; let name: String?; let bytes: Int }
        let number: Int
        let numberInWholeChat: Int?
        let timestamp: String, sender: String, senderAsGiven: String, side: String, howKnown: String, type: String, typeAsGiven: String
        /// Null when the message has no words.
        let text: String?
        let attachments: [File]?
        let attachmentMissing: Bool?

        enum CodingKeys: CodingKey { case number, numberInWholeChat, timestamp, sender, senderAsGiven, side, howKnown, type, typeAsGiven, text, attachments, attachmentMissing }

        func encode(to encoder: any Encoder) throws {
            var values = encoder.container(keyedBy: CodingKeys.self)
            try values.encode(number, forKey: .number)
            try values.encodeIfPresent(numberInWholeChat, forKey: .numberInWholeChat)
            try values.encode(timestamp, forKey: .timestamp)
            try values.encode(sender, forKey: .sender)
            try values.encode(senderAsGiven, forKey: .senderAsGiven)
            try values.encode(side, forKey: .side)
            try values.encode(howKnown, forKey: .howKnown)
            try values.encode(type, forKey: .type)
            try values.encode(typeAsGiven, forKey: .typeAsGiven)
            try values.encode(text, forKey: .text)
            try values.encodeIfPresent(attachments, forKey: .attachments)
            try values.encodeIfPresent(attachmentMissing, forKey: .attachmentMissing)
        }
    }

    private static func word(_ side: Sides.Side) -> String {
        switch side { case .me: "sent"; case .them: "received"; case .unknown: "unknown" }
    }

    private static func head(_ document: ExportDocument, _ fingerprint: String) -> Head {
        let record = document.record, options = document.options, counts = document.counts
        let stamp = fixed("yyyy-MM-dd'T'HH:mm:ssxxx", zone: document.zone)
        func span(_ from: Date, _ to: Date) -> Head.Span { .init(from: stamp.string(from: from), to: stamp.string(from: to)) }
        func span(_ from: Double, _ to: Double) -> Head.Span { span(Date(timeIntervalSince1970: from / 1000), Date(timeIntervalSince1970: to / 1000)) }
        func given(_ text: String) -> String? { text.isEmpty ? nil : text }
        let oneSide: String? = switch record.oneSided {
        case .onlyMine: "The other person's messages were not handed over under this name"
        case .onlyTheirs: "The sent messages were not handed over under this name"
        case .oneName, .unclear: "Both people's messages carry the same name"
        case .mixed: "Some senders may be wrong: most reactions answer a message by the same person"
        default: nil
        }
        return Head(
            conversation: record.chat, exportedBy: "Unbubble", messagesReadWith: document.readWith, fileMadeWith: document.madeWith, preparedBy: given(options.exporter),
            caseName: given(options.caseName), caseNumber: given(options.caseNumber), exhibit: given(options.exhibit),
            messagesReadAt: record.readAt.map(stamp.string), fileMadeAt: stamp.string(from: Date()), timeZone: document.zone.identifier,
            numbering: options.numbering == .wholeChat ? "whole chat" : "this file", datesChosen: document.filter.map { span($0.from, $0.to) },
            messagesInWholeChat: document.filter?.total, phoneTimeZones: record.phoneZones.isEmpty ? nil : record.phoneZones.map(\.identifier),
            counts: .init(messages: document.count, sent: counts.sent, received: counts.received, unknown: counts.unknown, reactions: counts.reactions,
                          stickers: counts.stickers, scheduled: counts.scheduled, attachments: counts.attachments),
            people: document.people.map { person in
                .init(name: person.name, side: word(person.side), messages: person.messages,
                      namesGiven: person.given.map { .init(name: $0.label, messages: $0.messages, howKnown: words($0.basis)) },
                      details: options.people.contains(.contact) || options.moreColumns ? person.details.map { detail in
                          .init(value: detail.value, source: words(detail.source), addedAt: detail.added.map { stamp.string(from: Date(timeIntervalSince1970: $0)) })
                      } : nil)
            },
            missing: .init(unreadable: record.unread, busyStretches: record.capped, scheduledLeftOut: document.scheduledLeftOut, attachments: counts.attachmentsWithout,
                           notRead: document.gaps.map { span($0.from, $0.to) }, skippedByChoice: document.skipped.filter { $0.what == .messages }.map { span($0.from, $0.to) },
                           photosSkippedByChoice: document.photosSkipped(byChoice: true).map { span($0.from, $0.to) },
                           photosNotRead: document.photosSkipped(byChoice: false).map { span($0.from, $0.to) },
                           phoneHistoryBegins: record.historyEdge.map(fixed("yyyy-MM-dd").string),
                           readBackTo: record.stoppedAt.map(stamp.string), readFrom: document.floor.map(stamp.string), newestNotReadUnder: record.owedName, oneSide: oneSide),
            clocksWentBack: record.clockChanges.map { span($0.from, $0.to) },
            csvSHA256: fingerprint,
            about: [
                "side": "\(deviceName) does not say which messages are its owner's. howKnown says how Unbubble worked each one out.",
                "timestamp": "As \(deviceName) gave it, with its distance from UTC.",
                "clocksWentBack": "Hours the phone's own clock repeated, on phoneTimeZones. Messages in them carry the earlier time and may have been sent an hour later.",
                "numberInWholeChat": "Counted through the chat as far as it had been read when this file was made. Reading a part that was missing changes it.",
                "csvSHA256": "The SHA-256 of the CSV made from this same export with the same choices. " + ExportDocument.hashMeaning,
            ])
    }

    static func json(_ document: ExportDocument) throws -> URL {
        guard document.count > 0 else { throw Failure.nothing }
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        let head = String(decoding: try encoder.encode(head(document, try digest(document))), as: UTF8.self)
        let isPart = document.options.numbering == .file && document.record.numbers != nil
        return try written(destination(base(document), "json")) { file in
            // The head's own closing brace waits for the messages.
            try file.add(head.dropLast() + ",\"messages\":[\n")
            for item in document.items {
                try autoreleasepool {
                    let text = item.text, files = item.attachments
                    let line = Line(
                        number: item.number, numberInWholeChat: isPart ? item.wholeNumber : nil, timestamp: item.message.stamp, sender: item.sender,
                        senderAsGiven: item.givenSender, side: item.isPending ? "not sent yet" : word(item.side), howKnown: words(item.basis),
                        type: item.isPending ? "scheduled" : item.message.isReaction ? "reaction" : item.message.type == .sticker ? "sticker" : "message",
                        typeAsGiven: item.message.kind, text: text.isEmpty ? nil : text,
                        attachments: files.isEmpty ? nil : files.map { .init(file: $0.file, name: $0.givenName, bytes: $0.bytes) },
                        attachmentMissing: files.isEmpty && item.message.showsAttachment ? true : nil)
                    try file.add((item.index == 0 ? "" : ",\n") + String(decoding: try encoder.encode(line), as: UTF8.self))
                }
            }
            try file.add("\n]}\n")
        }
    }

    // MARK: Web page

    /// More photos than this make a page a browser struggles to open, so they go beside it.
    private static let photosInPage = 300

    /// One page that needs nothing else: its look and its photos are inside it, and it is
    /// told to fetch nothing. With very many photos it is a zip of the page and a folder.
    static func html(_ document: ExportDocument, progress: @escaping @Sendable (Double) -> Void = { _ in }) throws -> URL {
        guard document.count > 0 else { throw Failure.nothing }
        let name = base(document)
        let showsPhotos = document.options.attachments == .shown || document.options.attachments == .appendix
        func isPhoto(_ file: SavedAttachment) -> Bool { showsPhotos && TranscriptPDF.pictureKinds.contains((file.file as NSString).pathExtension.lowercased()) }
        let photos = document.record.attachments.values.reduce(0) { $0 + $1.count(where: isPhoto) }
        guard photos > photosInPage else {
            return try page(document, to: destination(name, "html"), progress) { file in
                guard isPhoto(file) else { return nil }
                return picture(file).map { Data("data:image/jpeg;base64,".utf8) + $0.base64EncodedData() }
            }
        }
        let work = workFolder()
        defer { try? FileManager.default.removeItem(at: work) }
        let folder = work.appending(path: name, directoryHint: .isDirectory), beside = folder.appending(path: "photos", directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: beside, withIntermediateDirectories: true)
        var number = 0
        _ = try page(document, to: destination("Messages", "html", in: folder), progress) { file in
            guard isPhoto(file), let data = picture(file) else { return nil }
            number += 1
            try data.write(to: beside.appending(path: "\(number).jpg"))
            return Data("photos/\(number).jpg".utf8)
        }
        return try zipped(folder, to: destination(name, "zip"))
    }

    /// Small enough to go in a page and large enough to read a screenshot by. Without where
    /// it was taken, which the original holds: nobody asked for that to be passed on.
    private static func picture(_ file: SavedAttachment) -> Data? {
        let options: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true, kCGImageSourceThumbnailMaxPixelSize: 1_280]
        guard let source = CGImageSourceCreateWithURL(file.url as CFURL, nil),
              let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else { return nil }
        let data = NSMutableData()
        guard let target = CGImageDestinationCreateWithData(data, UTType.jpeg.identifier as CFString, 1, nil) else { return nil }
        CGImageDestinationAddImage(target, image, [kCGImageDestinationLossyCompressionQuality: 0.7] as CFDictionary)
        return CGImageDestinationFinalize(target) ? data as Data : nil
    }

    static func escaped(_ text: some StringProtocol) -> String {
        var out = ""
        out.reserveCapacity(text.utf8.count + 16)
        var last: Unicode.Scalar?
        for scalar in text.unicodeScalars {
            defer { last = scalar }
            switch scalar {
            case "\n" where last == "\r": continue // one line break, already written
            case "&": out += "&amp;"
            case "<": out += "&lt;"
            case ">": out += "&gt;"
            case "\"": out += "&quot;"
            case "'": out += "&#39;"
            case "\n", "\t": out.unicodeScalars.append(scalar)
            // A page may not hold any other control character.
            case _ where scalar.value < 0x20 || (0x7F...0x9F).contains(scalar.value): out += scalar == "\r" || scalar == "\u{85}" ? "\n" : "\u{FFFD}"
            default: out.unicodeScalars.append(scalar)
            }
        }
        return out
    }

    /// A message's words with the addresses in them made into links.
    private static func linked(_ text: String, _ isOn: Bool) -> String {
        let links = isOn ? PDFText.links(in: text) : []
        guard !links.isEmpty else { return escaped(text) }
        let words = text as NSString
        var out = "", at = 0
        for link in links {
            out += escaped(words.substring(with: NSRange(location: at, length: link.range.location - at)))
            out += "<a href=\"\(escaped(link.url.absoluteString))\" rel=\"noopener noreferrer\" target=\"_blank\">\(escaped(words.substring(with: link.range)))</a>"
            at = NSMaxRange(link.range)
        }
        return out + escaped(words.substring(from: at))
    }

    private static func page(_ document: ExportDocument, to url: URL, _ progress: (Double) -> Void, _ source: (SavedAttachment) throws -> Data?) throws -> URL {
        let options = document.options, fingerprint = try digest(document)
        let day = document.format(.full), time = clock(document), month = document.format(.none)
        month.setLocalizedDateFormatFromTemplate("MMMMyyyy")
        let title = "Conversation with \(document.record.chat)"
        return try written(url) { file in
            let look = [options.layout.rawValue, options.ink == .blackAndWhite ? "gray" : "color"].joined(separator: " ")
            try file.add("""
            <!DOCTYPE html>
            <html lang="en">
            <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: 'self' file:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
            <meta name="referrer" content="no-referrer">
            <meta name="generator" content="Unbubble">
            <title>\(escaped(title))</title>
            <style>\(style)
            :root { font-size: \(Int((options.textSize.scale * 100).rounded()))% }</style>
            </head>
            <body class="\(look)">
            <header class="cover">
            <h1>Message record</h1>
            <p class="chat"><bdi>\(escaped(title))</bdi></p>
            <dl>

            """)
            for fact in document.facts(fingerprint: fingerprint) { try file.add("<div><dt>\(escaped(fact.label))</dt><dd>\(escaped(fact.value))</dd></div>\n") }
            try file.add("</dl>\n<h2>People</h2>\n<div class=\"wide\"><table>\n")
            for (index, row) in people(document).enumerated() {
                let tag = index == 0 ? "th scope=\"col\"" : "td", end = index == 0 ? "th" : "td"
                try file.add("<tr>" + row.map { "<\(tag)>\(escaped($0))</\(end)>" }.joined() + "</tr>\n")
            }
            try file.add("</table></div>\n<p class=\"note\">\(escaped(document.note(for: .html))) \(escaped(ExportDocument.hashMeaning)) This page works without the internet and fetches nothing.</p>\n</header>\n")

            var months: [(title: String, id: String)] = []
            for item in document.items {
                let name = month.string(from: item.date)
                if name != months.last?.title { months.append((name, "month-\(months.count + 1)")) }
            }
            if months.count > 1 {
                try file.add("<nav aria-label=\"Months\">" + months.map { "<a href=\"#\($0.id)\">\(escaped($0.title))</a>" }.joined(separator: " ") + "</nav>\n")
            }
            try file.add("<main>\n")
            var lastDay = "", lastMonth = "", monthCount = 0
            for item in document.items {
                try autoreleasepool {
                    let today = day.string(from: item.date)
                    if today != lastDay {
                        let name = month.string(from: item.date)
                        var id = ""
                        if name != lastMonth { monthCount += 1; id = " id=\"month-\(monthCount)\""; lastMonth = name }
                        try file.add("<h2 class=\"day\"\(id)>\(escaped(today))</h2>\n")
                        lastDay = today
                    }
                    let side = switch item.side { case .me: "me"; case .them: "them"; case .unknown: "unknown" }
                    let plain = item.message.isReaction ? " reaction" : item.isPending ? " pending" : ""
                    try file.add("<article class=\"\(side)\(plain)\" id=\"no-\(item.number)\"><p class=\"meta\">No. \(item.number.formatted()) · <time datetime=\"\(escaped(item.message.stamp))\">"
                                 + "\(escaped(time.string(from: item.date)))</time> · <bdi>\(escaped(document.senderLine(item)))</bdi>\(document.kind(item))</p>")
                    let body = item.body
                    if !body.isEmpty { try file.add("<p class=\"words\(item.text.isEmpty ? " none" : "")\" dir=\"auto\">\(linked(body, options.links))</p>") }
                    let names = document.files(item)
                    for (index, saved) in item.attachments.enumerated() {
                        if let source = try source(saved) {
                            try file.add("<figure><img loading=\"lazy\" alt=\"Photo in message \(item.number)\" src=\"")
                            try file.add(source)
                            try file.add("\"><figcaption>\(escaped(names[index]))</figcaption></figure>")
                        } else {
                            try file.add("<p class=\"file\">\(escaped(names[index]))</p>")
                        }
                    }
                    if item.attachments.isEmpty { for name in names { try file.add("<p class=\"file\">\(escaped(name))</p>") } }
                    try file.add("</article>\n")
                }
                if item.index % 500 == 0 { progress(Double(item.index) / Double(max(document.count, 1))) }
            }
            try file.add("</main>\n</body>\n</html>\n")
        }
    }

    /// The page's look: ink on white, one cyan, and dark where the reader's browser is.
    private static let style = """
    :root { color-scheme: light dark; --ink: #111; --soft: #555; --line: #ccc; --paper: #fff; --me: #ccf1f9; --them: #ededed; --link: #075985 }
    @media (prefers-color-scheme: dark) { :root { --ink: #f2f2f2; --soft: #b0b0b0; --line: #444; --paper: #101214; --me: #0e4a59; --them: #2a2d30; --link: #67e8f9 } }
    .gray { --me: #ddd; --them: transparent; --link: inherit }
    @media (prefers-color-scheme: dark) { .gray { --me: #444; --them: transparent } }
    * { box-sizing: border-box }
    body { margin: 0 auto; padding: 2rem 1rem 4rem; max-width: 46rem; background: var(--paper); color: var(--ink); font: 1rem/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; overflow-wrap: anywhere }
    h1 { font-size: 1.9rem; margin: 0 }
    h2 { font-size: 1.05rem }
    .chat { font-size: 1.15rem; margin: .3rem 0 1.5rem }
    dl { margin: 0 }
    dl div { display: grid; grid-template-columns: 9rem 1fr; gap: .2rem 1rem; padding: .3rem 0; border-top: 1px solid var(--line) }
    dt, th, .meta, .file, figcaption, .note { color: var(--soft); font-size: .85rem }
    dt, th, .meta { font-weight: 600 }
    dd { margin: 0 }
    .wide { overflow-x: auto }
    table { border-collapse: collapse; width: 100% }
    th, td { text-align: start; vertical-align: top; padding: .35rem .8rem .35rem 0; border-top: 1px solid var(--line); white-space: pre-line }
    nav { display: flex; flex-wrap: wrap; gap: .3rem 1rem; padding: 1rem 0; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line) }
    a { color: var(--link) }
    .day { margin: 2rem 0 .8rem; scroll-margin-top: 1rem }
    article { margin: 0 0 .9rem; content-visibility: auto; contain-intrinsic-size: auto 4rem }
    article p { margin: 0 }
    .words { white-space: pre-wrap }
    .none { color: var(--soft) }
    figure { margin: .4rem 0 0 }
    img { max-width: min(100%, 24rem); max-height: 32rem; height: auto; border-radius: .4rem; display: block }
    .gray img { filter: grayscale(1) }
    .bubbles .day { text-align: center }
    .bubbles article { display: flex; flex-direction: column; align-items: flex-start }
    .bubbles .me { align-items: flex-end }
    .bubbles .me figure { display: flex; flex-direction: column; align-items: flex-end }
    .bubbles .meta { padding: 0 .3rem .15rem }
    .bubbles .words { max-width: 78%; padding: .5rem .8rem; border: 1px solid transparent; border-radius: 1.1rem 1.1rem 1.1rem .25rem; background: var(--them) }
    .bubbles .me .words { background: var(--me); border-radius: 1.1rem 1.1rem .25rem 1.1rem }
    .bubbles.gray .words, .bubbles .reaction .words, .bubbles .unknown .words, .bubbles .pending .words { border-color: var(--soft) }
    .bubbles .reaction .words, .bubbles .unknown .words, .bubbles .pending .words { background: none }
    .bubbles .unknown .words, .bubbles .pending .words { border-style: dashed }
    @media (max-width: 30rem) { dl div { grid-template-columns: 1fr } }
    @media print { :root { color-scheme: light; --ink: #000; --soft: #444; --line: #bbb; --paper: #fff; --me: #ccf1f9; --them: #ededed; --link: #000 } .gray { --me: #ddd; --them: transparent } nav { display: none } article { break-inside: avoid; content-visibility: visible } * { -webkit-print-color-adjust: exact; print-color-adjust: exact } }
    """
}
