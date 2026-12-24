import Foundation
import ImageIO
import UIKit
import CryptoKit

extension StringProtocol {
    /// Cut to what fits in a file's name, which iOS counts in UTF-16 units, 255 at most: a
    /// flag or a skin tone takes four.
    func clipped(to units: Int) -> String {
        var text = String(self)
        while text.utf16.count > units { text.removeLast() }
        return text
    }
}

/// Turns a finished read into a file. Runs on the phone; nothing is uploaded.
enum Exporter {
    static let noText = "[No text: photo, file or other attachment]"
    /// Beside a message whose photo or file was never fetched, or didn't come through.
    static let notIncluded = "not included"

    enum Failure: LocalizedError {
        case nothing, noSpace

        var errorDescription: String? {
            switch self {
            case .nothing: "There are no messages on those dates."
            case .noSpace: "There isn't enough free space on this \(deviceName) for the whole file. Free some space and try again."
            }
        }
    }

    /// A fixed machine format. Without the POSIX locale a Buddhist or Japanese
    /// calendar prints another year, and iOS's 12/24-hour setting can change it.
    static func fixed(_ format: String) -> DateFormatter {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.dateFormat = format
        return formatter
    }

    private static func base(_ record: ExportRecord) -> String {
        let safe = record.chat.components(separatedBy: CharacterSet(charactersIn: "/\\:?%*|\"<>").union(.newlines)).joined(separator: " ").clipped(to: 150)
        let day = fixed("yyyy-MM-dd")
        let from = record.messages.first.map { day.string(from: Date(timeIntervalSince1970: $0.time)) } ?? ""
        let to = record.messages.last.map { day.string(from: Date(timeIntervalSince1970: $0.time)) } ?? ""
        return "Unbubble - \(safe) - \(from) to \(to)"
    }

    /// Created empty with complete-unless-open protection, which the writers keep.
    static func destination(_ name: String, _ suffix: String, in folder: URL = TemporaryFiles.messages) -> URL {
        let url = folder.appending(path: "\(name).\(suffix)")
        try? FileManager.default.removeItem(at: url)
        FileManager.default.createFile(atPath: url.path, contents: nil, attributes: [.protectionKey: FileProtectionType.completeUnlessOpen])
        return url
    }

    /// iOS marks an attachment's place in the text with an object-replacement
    /// character, which prints as a box, and hands over a payment, a game or a poll as
    /// nothing but a replacement character.
    private static func shown(_ message: ExportedMessage) -> String {
        guard message.text.unicodeScalars.contains(where: { $0 == "\u{FFFC}" || $0 == "\u{FFFD}" }) else { return message.text }
        let text = message.text.replacingOccurrences(of: "\u{FFFC}", with: "").trimmingCharacters(in: .whitespacesAndNewlines)
        return text == "\u{FFFD}" ? "" : text
    }

    private static func direction(_ side: Sides.Side) -> String {
        switch side {
        case .me: "Sent"
        case .them: "Received"
        case .unknown: "Unknown"
        }
    }

    // MARK: CSV

    static func csv(_ record: ExportRecord) throws -> URL {
        let url = destination(base(record), "csv")
        let handle = try FileHandle(forWritingTo: url)
        defer { try? handle.close() }
        try spreadsheet(record) { try handle.write(contentsOf: $0) }
        return url
    }

    /// The whole CSV, a piece at a time: the PDF prints the fingerprint of the same bytes.
    private static func spreadsheet(_ record: ExportRecord, _ write: (Data) throws -> Void) throws {
        guard !record.messages.isEmpty else { throw Failure.nothing }
        try write(Data([0xEF, 0xBB, 0xBF]))
        try write(Data("Timestamp,Date,Time,Sender,Direction,Type,Message,Attachments\r\n".utf8))
        let date = fixed("yyyy-MM-dd")
        let time = fixed("HH:mm:ss")
        var chunk = ""
        for (index, message) in record.messages.enumerated() {
            let when = Date(timeIntervalSince1970: message.time)
            let saved = record.attachments[index] ?? []
            let text = shown(message)
            let row = [message.stamp, date.string(from: when), time.string(from: when), record.sender(of: message),
                       direction(record.side(of: message)), message.isReaction ? "Reaction" : "Message",
                       text.isEmpty && saved.isEmpty ? noText : text,
                       // Without text the placeholder says so already.
                       saved.isEmpty && message.showsAttachment && !text.isEmpty ? notIncluded : saved.map { "attachments/\($0.file)" }.joined(separator: "; ")]
            chunk += row.map(cell).joined(separator: ",") + "\r\n"
            if chunk.utf8.count > 1 << 18 {
                try Task.checkCancellation()
                try write(Data(chunk.utf8))
                chunk = ""
            }
        }
        try write(Data(chunk.utf8))
    }

    /// Quoted per RFC 4180. A cell a spreadsheet would run as a formula starts
    /// with an apostrophe, so a message can never execute when the file opens. A plain
    /// number, or a phone number written in groups, is read the same without one.
    static func cell(_ value: String) -> String {
        var value = value
        if let first = value.first, "=+-@\t\r".contains(first), !isNumber(value) { value = "'" + value }
        return "\"" + value.replacingOccurrences(of: "\"", with: "\"\"") + "\""
    }

    private static func isNumber(_ value: String) -> Bool {
        value.wholeMatch(of: /-\d+([.,]\d+)?|\+\d{1,3}[ (][\d ().-]*\d/) != nil
    }

    // MARK: Spreadsheet and attachments together

    /// The CSV beside an attachments folder, zipped by iOS.
    static func bundle(_ record: ExportRecord) throws -> URL {
        let name = base(record)
        let fileManager = FileManager.default
        let work = TemporaryFiles.messages.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        defer { try? fileManager.removeItem(at: work) }
        let folder = work.appending(path: name, directoryHint: .isDirectory)
        let files = folder.appending(path: "attachments", directoryHint: .isDirectory)
        try fileManager.createDirectory(at: files, withIntermediateDirectories: true)
        try fileManager.moveItem(at: try csv(record), to: folder.appending(path: "Messages.csv"))
        for saved in record.attachments.values.joined() {
            try Task.checkCancellation()
            let source = ExportEngine.attachmentsFolder.appending(path: saved.file)
            let target = files.appending(path: saved.file)
            if (try? fileManager.linkItem(at: source, to: target)) == nil { try? fileManager.copyItem(at: source, to: target) }
        }
        return try zipped(folder, to: destination(name, "zip"))
    }

    /// A folder as one zip, made by iOS.
    static func zipped(_ folder: URL, to url: URL) throws -> URL {
        let fileManager = FileManager.default
        try? fileManager.removeItem(at: url)
        var failure: NSError?
        var moved: Error?
        NSFileCoordinator().coordinate(readingItemAt: folder, options: [.forUploading], error: &failure) { zipped in
            do { try fileManager.copyItem(at: zipped, to: url) } catch { moved = error }
        }
        if let error = failure ?? moved { throw error }
        try? ZipNames.markUTF8(url)
        protect(url)
        return url
    }

    // MARK: PDF

    static let page = CGRect(x: 0, y: 0, width: 612, height: 792)
    static let margin: CGFloat = 54
    static let bodyFont = UIFont.systemFont(ofSize: 10.5)
    static let metaFont = UIFont.systemFont(ofSize: 8.5, weight: .semibold)
    private static let dayFont = UIFont.systemFont(ofSize: 11, weight: .bold)
    private static let pictureBox: CGFloat = 230
    private static let pictureGap: CGFloat = 6
    private static let pictureKinds: Set<String> = ["jpg", "jpeg", "png", "heic", "heif", "gif", "tiff", "webp"]

    private struct Picture {
        let url: URL
        let size: CGSize
    }

    /// One line of the layout. Only positions and heights are kept for the whole
    /// chat; each row's words are made again when its page is drawn, so a long chat
    /// costs a few bytes a message here instead of a copy of every message.
    private struct Row {
        /// The message's position in `record.messages`, or -1 for a day heading
        /// (whose day is that of the message after it).
        let message: Int32
        /// Which page-sized piece of a long message this is, or which of its photos or
        /// file names: each has a row of its own, so it can go on the next page.
        let piece: Int32
        /// How many pieces the text has; 0 for a photo, -1 for a file's name.
        let pieces: Int32
        let height: Float

        static let photo: Int32 = 0, file: Int32 = -1
    }

    /// The size a photo is drawn at, read without decoding it.
    private static func pictureSize(_ url: URL) -> CGSize? {
        guard pictureKinds.contains(url.pathExtension.lowercased()),
              let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              var width = (properties[kCGImagePropertyPixelWidth] as? NSNumber)?.doubleValue,
              var height = (properties[kCGImagePropertyPixelHeight] as? NSNumber)?.doubleValue,
              width > 0, height > 0 else { return nil }
        if ((properties[kCGImagePropertyOrientation] as? NSNumber)?.intValue ?? 1) >= 5 { swap(&width, &height) }
        let scale = min(pictureBox / width, pictureBox / height, 1)
        return CGSize(width: ceil(width * scale), height: ceil(height * scale))
    }

    private static func picture(_ url: URL) -> UIImage? {
        let options: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true,
                                        kCGImageSourceThumbnailMaxPixelSize: 720]
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let thumbnail = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else { return nil }
        // As JPEG data, which a PDF keeps as it is instead of storing every pixel.
        return UIImage(cgImage: thumbnail).jpegData(compressionQuality: 0.75).flatMap(UIImage.init(data:))
    }

    static func pdf(_ record: ExportRecord, progress: @escaping @Sendable (Double) -> Void) throws -> URL {
        guard !record.messages.isEmpty else { throw Failure.nothing }
        let url = destination(base(record), "pdf")
        let width = page.width - margin * 2
        // Progress goes to the screen in half-percent steps, not once a page.
        var reported = -1.0
        func report(_ value: Double) {
            guard value - reported >= 0.005 else { return }
            reported = value
            progress(value)
        }
        let dayFormat = DateFormatter(); dayFormat.dateStyle = .full
        let timeFormat = DateFormatter(); timeFormat.setLocalizedDateFormatFromTemplate("jmmss")

        func textHeight(_ text: String) -> CGFloat {
            guard !text.isEmpty else { return 0 }
            let box = (text as NSString).boundingRect(with: CGSize(width: width, height: .greatestFiniteMagnitude),
                                                      options: [.usesLineFragmentOrigin], attributes: [.font: bodyFont], context: nil)
            return ceil(box.height)
        }

        // A message taller than a page would be cut off at its foot, so it is
        // split into page-sized pieces, each after the first marked continued.
        let pieceHeight = page.height - margin * 2 - 16 - 13 - 7 - 40
        func pieces(_ text: String) -> [String] {
            var rest = Substring(text)
            var out: [String] = []
            while textHeight(String(rest)) > pieceHeight {
                // The most characters that fit, found by halving; text with no
                // spaces (Chinese, Japanese, a long link) splits there too.
                var low = 1, high = rest.count
                while low < high {
                    let middle = (low + high + 1) / 2
                    if textHeight(String(rest.prefix(middle))) <= pieceHeight { low = middle } else { high = middle - 1 }
                }
                var cut = rest.index(rest.startIndex, offsetBy: low)
                if let space = rest[..<cut].lastIndex(where: \.isWhitespace),
                   rest.distance(from: rest.startIndex, to: space) > low / 2 {
                    cut = rest.index(after: space)
                }
                out.append(String(rest[..<cut]))
                rest = rest[cut...]
            }
            out.append(String(rest))
            return out
        }

        // Measured once: a photo that can't be read again later still has its place.
        let pictures = record.attachments.mapValues { saved in
            saved.compactMap { item -> Picture? in
                let file = ExportEngine.attachmentsFolder.appending(path: item.file)
                return pictureSize(file).map { Picture(url: file, size: $0) }
            }
        }
        func files(_ index: Int) -> [String] {
            let saved = record.attachments[index] ?? []
            if saved.isEmpty { return record.messages[index].showsAttachment && !shown(record.messages[index]).isEmpty ? ["Attachment: \(notIncluded)"] : [] }
            return saved.map { "Attachment: \($0.file)" }
        }
        func body(_ index: Int) -> String {
            let text = shown(record.messages[index])
            return text.isEmpty && (record.attachments[index] ?? []).isEmpty ? noText : text
        }
        func meta(_ index: Int, piece: Int) -> String {
            let message = record.messages[index]
            guard piece == 0 else { return "No. \((index + 1).formatted()) (continued)" }
            let kind = message.isReaction ? " · Reaction" : ""
            var sender = record.sender(of: message)
            if record.isShared(message) { sender = message.label.isEmpty ? "Unknown" : "Unknown (iPhone's name: \(sender))" }
            return "No. \((index + 1).formatted()) · \(timeFormat.string(from: Date(timeIntervalSince1970: message.time))) · \(sender)\(kind)"
        }

        var rows: [Row] = []
        rows.reserveCapacity(record.messages.count + record.messages.count / 20)
        var lastDay = ""
        let nameHeight = textHeight("Attachment")
        for index in record.messages.indices {
            try Task.checkCancellation()
            autoreleasepool {
                let day = dayFormat.string(from: Date(timeIntervalSince1970: record.messages[index].time))
                if day != lastDay { rows.append(Row(message: -1, piece: 0, pieces: 1, height: 26)); lastDay = day }
                let parts = pieces(body(index)), photos = pictures[index] ?? [], names = files(index)
                var own: [Row] = []
                func add(_ piece: Int, _ pieces: Int32, _ height: CGFloat) {
                    own.append(Row(message: Int32(index), piece: Int32(piece), pieces: pieces, height: Float(height)))
                }
                for (part, piece) in parts.enumerated() { add(part, Int32(parts.count), 13 + textHeight(piece)) }
                for (part, photo) in photos.enumerated() { add(part, Row.photo, photo.size.height + pictureGap) }
                for part in names.indices { add(part, Row.file, nameHeight) }
                // The space under a message belongs to the last thing in it.
                if let last = own.popLast() { own.append(Row(message: last.message, piece: last.piece, pieces: last.pieces, height: last.height + 7)) }
                rows += own
            }
            if index % 500 == 0 { report(0.5 * Double(index) / Double(max(record.messages.count, 1))) }
        }

        func height(_ row: Row) -> CGFloat { CGFloat(row.height) }

        /// A photo or file name that opens a page gets its message's number over it again.
        func carriesOn(_ row: Row) -> Bool { row.message >= 0 && row.pieces <= 0 }

        // The first pass settles the page breaks, so every page can say "of N".
        let bottom = page.height - margin - 16
        var breaks: [Int] = [0]
        var y = margin
        for (index, row) in rows.enumerated() {
            let needed = min(height(row), bottom - margin)
            // A day heading goes to the next page with the message under it.
            let next = row.message < 0 && index + 1 < rows.count ? min(height(rows[index + 1]), bottom - margin - needed) : 0
            if y + needed + next > bottom { breaks.append(index); y = margin + (carriesOn(row) ? 13 : 0) }
            y += needed
        }
        let total = breaks.count + 1
        let fingerprint = try digest(record)
        let footerDay = DateFormatter(); footerDay.dateStyle = .medium
        /// The day a page's messages were sent, or its first and last.
        func days(_ page: ArraySlice<Row>) -> String {
            let sent = [page.first { $0.message >= 0 }, page.last { $0.message >= 0 }].compactMap { $0 }
                .map { footerDay.string(from: Date(timeIntervalSince1970: record.messages[Int($0.message)].time)) }
            return sent.first == sent.last ? sent.first ?? "" : sent.joined(separator: " to ")
        }

        let renderer = UIGraphicsPDFRenderer(bounds: page, format: pdfFormat(record.chat))
        try renderer.writePDF(to: url) { context in
            context.beginPage()
            cover(record, pages: total, fingerprint: fingerprint)
            footer(number: 1, of: total, chat: record.chat)
            for (pageIndex, start) in breaks.enumerated() where !Task.isCancelled {
                autoreleasepool {
                    context.beginPage()
                    let end = pageIndex + 1 < breaks.count ? breaks[pageIndex + 1] : rows.count
                    var y = margin
                    for (offset, row) in rows[start..<end].enumerated() {
                        if row.message < 0 {
                            // A heading names the day of the message that follows it.
                            let next = rows[(start + offset + 1)...].first { $0.message >= 0 }.map { Int($0.message) } ?? 0
                            let day = dayFormat.string(from: Date(timeIntervalSince1970: record.messages[next].time))
                            (day as NSString).draw(at: CGPoint(x: margin, y: y + 6), withAttributes: [.font: dayFont, .foregroundColor: UIColor.black])
                            y += 26
                        } else {
                            let index = Int(row.message), part = Int(row.piece)
                            if offset == 0, carriesOn(row) {
                                (meta(index, piece: 1) as NSString).draw(at: CGPoint(x: margin, y: y), withAttributes: [.font: metaFont, .foregroundColor: UIColor.darkGray])
                                y += 13
                            }
                            func write(_ text: String, at top: CGFloat, _ color: UIColor) {
                                let room = CGRect(x: margin, y: top, width: width, height: max(0, bottom - top))
                                (text as NSString).draw(with: room, options: [.usesLineFragmentOrigin, .truncatesLastVisibleLine],
                                                        attributes: [.font: bodyFont, .foregroundColor: color], context: nil)
                            }
                            switch row.pieces {
                            case Row.photo:
                                if let item = pictures[index]?[part], let photo = picture(item.url) {
                                    photo.draw(in: CGRect(origin: CGPoint(x: margin, y: y + pictureGap / 2), size: item.size))
                                } else {
                                    write("[This photo could not be opened]", at: y + pictureGap / 2, .darkGray)
                                }
                            case Row.file:
                                // One line: what wraps would read as part of the message.
                                let style = NSMutableParagraphStyle()
                                style.lineBreakMode = .byTruncatingMiddle
                                (files(index)[part] as NSString).draw(in: CGRect(x: margin, y: y, width: width, height: nameHeight),
                                                                      withAttributes: [.font: bodyFont, .foregroundColor: UIColor.darkGray, .paragraphStyle: style])
                            default:
                                (meta(index, piece: part) as NSString).draw(at: CGPoint(x: margin, y: y), withAttributes: [.font: metaFont, .foregroundColor: UIColor.darkGray])
                                let text = row.pieces == 1 ? body(index) : pieces(body(index))[part]
                                if !text.isEmpty { write(text, at: y + 13, .black) }
                            }
                            y += min(height(row), bottom - margin)
                        }
                    }
                    footer(number: pageIndex + 2, of: total, chat: record.chat, days: days(rows[start..<end]))
                    report(0.5 + 0.5 * Double(pageIndex) / Double(max(breaks.count, 1)))
                }
            }
        }
        try check(url, pages: total)
        protect(url)
        return url
    }

    /// iOS's PDF writer says nothing when the phone runs out of space: the file is cut off
    /// and won't open. So it is opened here, and its pages counted.
    static func check(_ url: URL, pages: Int) throws {
        if !Task.isCancelled, CGPDFDocument(url as CFURL)?.numberOfPages == pages { return }
        try? FileManager.default.removeItem(at: url)
        try Task.checkCancellation()
        throw Failure.noSpace
    }

    /// Readable only while the phone is unlocked or the file is open.
    static func protect(_ url: URL) {
        try? FileManager.default.setAttributes([.protectionKey: FileProtectionType.completeUnlessOpen], ofItemAtPath: url.path)
    }

    private static func pdfFormat(_ chat: String) -> UIGraphicsPDFRendererFormat {
        let format = UIGraphicsPDFRendererFormat()
        format.documentInfo = [kCGPDFContextTitle as String: "Messages with \(chat)", kCGPDFContextCreator as String: "Unbubble"]
        return format
    }

    /// The SHA-256 of the CSV of the same messages: anyone with that file can check it.
    static func digest(_ record: ExportRecord) throws -> String {
        var hash = SHA256()
        try spreadsheet(record) { hash.update(data: $0) }
        return hash.finalize().map { String(format: "%02x", $0) }.joined()
    }

    private static func cover(_ record: ExportRecord, pages: Int, fingerprint: String) {
        let width = page.width - margin * 2
        mark(at: CGPoint(x: margin, y: margin), pitch: 3.2)
        var y = margin + 84
        func line(_ text: String, _ font: UIFont, gap: CGFloat, color: UIColor = .black) {
            let box = (text as NSString).boundingRect(with: CGSize(width: width, height: 400), options: [.usesLineFragmentOrigin], attributes: [.font: font], context: nil)
            (text as NSString).draw(with: CGRect(x: margin, y: y, width: width, height: ceil(box.height)), options: [.usesLineFragmentOrigin],
                                    attributes: [.font: font, .foregroundColor: color], context: nil)
            y += ceil(box.height) + gap
        }
        let long = DateFormatter(); long.dateStyle = .long; long.timeStyle = .short
        let messages = record.messages
        let sent = record.sentCount
        let received = record.receivedCount
        let unknown = messages.count - sent - received
        let day = DateFormatter(); day.dateStyle = .long
        line("Message record", .systemFont(ofSize: 26, weight: .bold), gap: 8)
        line("Conversation with \(record.chat)", .systemFont(ofSize: 15), gap: 28)
        var rows: [(String, String)] = [
            ("First message", messages.first.map { long.string(from: Date(timeIntervalSince1970: $0.time)) } ?? "None"),
            ("Last message", messages.last.map { long.string(from: Date(timeIntervalSince1970: $0.time)) } ?? "None"),
            // Grey Mirror reads this line (`parseCover`) and nothing more may stand in it.
            ("Messages", "\(messages.count.formatted()) (\(sent.formatted()) sent, \(received.formatted()) received)"),
        ]
        if unknown > 0 {
            let why = record.sides.oneName || record.oneSided == .oneName ? "\(deviceName) signs both people's messages the same way"
                : record.oneSided == .unclear ? "\(deviceName) signs every message the same way" : "nothing on \(deviceName) says which of the two people sent them"
            rows.append(("Sender unknown", "\(unknown.formatted()) messages: \(why)"))
        }
        if record.oneSided == .mixed { rows.append(("Senders", "Some may be wrong: most reactions answer a message by the same person")) }
        if record.reactionCount > 0 { rows.append(("Of these, reactions", record.reactionCount.formatted())) }
        if let part = record.part {
            rows.append(("Dates chosen", "\(day.string(from: part.from)) to \(day.string(from: part.to)): \(messages.count.formatted()) of the \(part.total.formatted()) messages read"))
        }
        if let stopped = record.stoppedAt { rows.append(("Read back to", "\(long.string(from: stopped)), where the export was stopped; anything older is not in this file")) }
        if let name = record.owedName { rows.append(("Not included", "The newest messages filed under \(name), which were not read yet when the export was stopped")) }
        // What iOS handed over that is not in this file, so the count can be checked.
        if record.unread > 0 { rows.append(("Not included", "Up to \(record.unread.formatted()) messages \(deviceName) returned in a form that could not be read, counted across all chats")) }
        switch record.oneSided {
        case .onlyMine: rows.append(("Not included", "The other person's messages: \(deviceName) did not hand them over under this name"))
        case .onlyTheirs: rows.append(("Not included", "The sent messages: \(deviceName) did not hand them over under this name"))
        default: break
        }
        if !record.gaps.isEmpty { rows.append(("Not read", gaps(record.gaps))) }
        if record.capped > 0 { rows.append(("Busy stretches", "\(record.capped.formatted()) stretches reached iOS's limit per search and may be missing messages")) }
        let shows = messages.reduce(0) { $0 + $1.attachmentsShown }
        if record.attachmentCount > 0 {
            let without = messages.indices.reduce(0) { $0 + max(0, messages[$1].attachmentsShown - (record.attachments[$1]?.count ?? 0)) }
            rows.append(("Photos and files", "\(record.attachmentCount.formatted()) saved"
                + (without > 0 ? ". About \(without.formatted()) more are marked in the messages: not looked for yet, no longer on this \(deviceName), or not handed over" : "")))
        } else if shows > 0 {
            rows.append(("Photos and files", "Not in this file. About \(shows.formatted()) are marked in the messages"))
        }
        let changes = record.clockChanges()
        if let change = changes.last {
            let time = DateFormatter(); time.timeStyle = .short
            rows.append(("Clocks went back", changes.map { day.string(from: $0.to) }.joined(separator: "; ")
                + ". \(deviceName) gives messages from the repeated hour the earlier time, so those from \(time.string(from: change.from)) to \(time.string(from: change.to.addingTimeInterval(-1))) may have been sent an hour later"))
        }
        rows.append(("Pages", pages.formatted()))
        if let read = record.readAt { rows.append(("Messages read on", long.string(from: read))) }
        rows += [
            ("File made on", long.string(from: Date())),
            ("Time zone", TimeZone.current.identifier),
            ("SHA-256 of the CSV", fingerprint),
        ]
        // The span and the count stand on their own, label above value, as Grey Mirror reads
        // them. The rest is a list of two columns: with everything there is to say, one above
        // the other would run off the page.
        for (label, value) in rows.prefix(3) {
            line(label, metaFont, gap: 2, color: .darkGray)
            line(value, bodyFont, gap: 12)
        }
        y += 4
        let left: CGFloat = 132
        let table = rows.dropFirst(3)
        func height(_ text: String, _ font: UIFont, _ width: CGFloat) -> CGFloat {
            ceil((text as NSString).boundingRect(with: CGSize(width: width, height: 400), options: [.usesLineFragmentOrigin], attributes: [.font: font], context: nil).height)
        }
        let heights = table.map { max(height($0.0, metaFont, left - 10), height($0.1, bodyFont, width - left)) }
        let noteHeight: CGFloat = 60
        let gap = min(7, max(1, (page.height - margin - 16 - noteHeight - y - heights.reduce(0, +)) / CGFloat(max(table.count, 1))))
        for ((label, value), height) in zip(table, heights) {
            (label as NSString).draw(with: CGRect(x: margin, y: y + bodyFont.ascender - metaFont.ascender, width: left - 10, height: height),
                                     options: [.usesLineFragmentOrigin], attributes: [.font: metaFont, .foregroundColor: UIColor.darkGray], context: nil)
            (value as NSString).draw(with: CGRect(x: margin + left, y: y, width: width - left, height: height),
                                     options: [.usesLineFragmentOrigin], attributes: [.font: bodyFont, .foregroundColor: UIColor.black], context: nil)
            y += height + gap
        }
        y += 12
        // "Exported by the Unbubble app" is how Grey Mirror recognises this
        // file (`grey-mirror-unbubble-pdf.js`): keep those words first.
        var notes = "Exported by the Unbubble app from Messages on this \(deviceName), through Apple's Shortcuts."
        notes += record.attachmentCount > 0
            ? " Photos are shown in place, and the files \(deviceName) handed over are listed by name."
            : " Messages without text are marked."
        notes += " The SHA-256 above is that of the CSV made from this same export, with the same photos and time zone: keep the two files together to check this record."
        line(notes, .systemFont(ofSize: 9.5), gap: 0, color: .darkGray)
    }

    /// The stretches Shortcuts could not read, by date.
    static func gaps(_ gaps: [Stretch]) -> String {
        let format = DateIntervalFormatter()
        format.dateStyle = .medium
        format.timeStyle = .short
        let shown = gaps.sorted { $0.from < $1.from }.prefix(4).map {
            format.string(from: Date(timeIntervalSince1970: $0.from / 1000), to: Date(timeIntervalSince1970: $0.to / 1000))
        }
        return shown.joined(separator: "; ") + (gaps.count > 4 ? "; and \((gaps.count - 4).formatted()) more" : "")
    }

    /// The logo in ink for a white page, its one cyan square kept.
    static func mark(at origin: CGPoint, pitch: CGFloat) {
        UIColor(white: 0, alpha: 0.5).setFill()
        UIRectFill(CGRect(x: origin.x + Logo.seam * pitch, y: origin.y, width: max(0.5, pitch * 0.11), height: Logo.height * pitch))
        let square = pitch * Logo.square
        for (row, line) in Logo.cells.enumerated() {
            for (column, cell) in line.enumerated() where cell != "." {
                switch cell {
                case "c": UIColor(red: 34 / 255, green: 211 / 255, blue: 238 / 255, alpha: 1).setFill()
                case "g": UIColor(white: 0.62, alpha: 1).setFill()
                case "s": UIColor(white: 0.35, alpha: 1).setFill()
                default: UIColor.black.setFill()
                }
                UIRectFill(CGRect(x: origin.x + CGFloat(column) * pitch, y: origin.y + (CGFloat(row) + Logo.top) * pitch, width: square, height: square))
            }
        }
    }

    private static func footer(number: Int, of total: Int, chat: String, days: String = "") {
        let chat = chat.count > 50 ? chat.prefix(50) + "…" : chat
        let text = ["Conversation with \(chat)", days, "Page \(number) of \(total)"].filter { !$0.isEmpty }.joined(separator: " · ") as NSString
        let attributes: [NSAttributedString.Key: Any] = [.font: UIFont.systemFont(ofSize: 8), .foregroundColor: UIColor.gray]
        let size = text.size(withAttributes: attributes)
        text.draw(at: CGPoint(x: (page.width - size.width) / 2, y: page.height - margin + 6), withAttributes: attributes)
    }
}
