import Foundation

/// One message as it was read. Stored only in this app's container, one JSON
/// line each, until the reader exports or clears it.
struct ExportedMessage: Codable, Sendable {
    /// Seconds since 1970.
    let time: TimeInterval
    /// The date as iOS reported it, with its zone ("2024-11-01T04:04:00-05:00").
    let stamp: String
    /// The sender as Messages labels them. Blank for a contact who isn't saved.
    let label: String
    let text: String
    let kind: String

    var isReaction: Bool { kind.lowercased().contains("reaction") }
    /// iOS leaves an object-replacement character where an attachment sits, and
    /// a photo sent alone has no text at all.
    var showsAttachment: Bool { !isReaction && (text.isEmpty || text.contains("\u{FFFC}")) }
}

/// A photo or file saved for a message, matched to it by date.
struct SavedAttachment: Codable, Sendable {
    let time: TimeInterval
    let file: String
    let bytes: Int
}

/// What a run of attachments still has to visit: the stretches of the chat's
/// history that hold its messages, newest first.
struct FilePass: Codable, Sendable {
    struct Window: Codable, Sendable {
        let from: Double
        let to: Double
    }

    var windows: [Window]
    var index = 0
    /// Starts of the current window that never finished. A file iOS can't hand
    /// over must not stop every run at the same place.
    var tries = 0
    var skipped = 0
    var saved = 0
    var bytes = 0
    var runBytes = 0
    var runWindows = 0
    var stoppedEarly = false

    var isDone: Bool { index >= windows.count }

    /// Everything in the chat, in stretches short enough that a Find stays
    /// well under iOS's limit. `times` are seconds, newest first.
    static func plan(times: [TimeInterval]) -> FilePass {
        let gap: TimeInterval = 10 * 60
        let span: TimeInterval = 45 * 60
        let most = 150
        var windows: [Window] = []
        var newest: TimeInterval?
        var oldest: TimeInterval = 0
        var count = 0
        func close() {
            guard let newest else { return }
            windows.append(Window(from: (oldest - 2) * 1000, to: (newest + 2) * 1000))
        }
        for time in times {
            if let start = newest, oldest - time <= gap, start - time <= span, count < most {
                oldest = time
                count += 1
            } else {
                close()
                newest = time
                oldest = time
                count = 1
            }
        }
        close()
        return FilePass(windows: windows)
    }
}

/// Where a read has got to, saved after every block so a stopped run resumes.
struct ExportProgress: Codable, Sendable {
    var chat = ""
    var recipients: [String] = []
    var token = ""
    var endMs: Double = 0
    var spanMs: Double = 12 * 864e5
    var emptyMs: Double = 0
    var density: Double = 0
    var runRead = 0
    var runPasses = 0
    var cleanHop = false
    var hopTarget = 2000
    var read = 0
    /// Messages per normalized sender label.
    var labels: [String: Int] = [:]
    var days: [String: Int] = [:]
    var oldest: TimeInterval?
    var newest: TimeInterval?
    /// Messages iOS returned that couldn't be lined up, and busy stretches where
    /// iOS may have stopped short. Both are said out loud on the record.
    var unread = 0
    var capped = 0
    /// The span a window had before it was split for columns that did not line up.
    var splitFromMs: Double?
    var files: FilePass?
    var finished = false
}

/// A finished read, ready to be written out.
struct ExportRecord: Sendable {
    let chat: String
    let messages: [ExportedMessage]
    let sides: Sides
    /// By the message's position in `messages`.
    let attachments: [Int: [SavedAttachment]]
    let unread: Int
    let capped: Int
    /// False when every message landed on one side (see `OneSidedExport`): the
    /// labels can't tell the two people apart, so no message is given a side.
    var sidesKnown = true

    /// Everything needed to read a record from disk, taken on the main actor.
    struct Source: Sendable {
        let chat: String
        let sides: Sides
        let sidesKnown: Bool
        let messagesURL: URL
        let attachmentsURL: URL
        let unread: Int
        let capped: Int
    }

    /// Reads the stored messages a line at a time, oldest first. Call off the main thread.
    static func load(_ source: Source) throws -> ExportRecord {
        let messages = try MessageFile.read(source.messagesURL)
        var saved: [SavedAttachment] = []
        let decoder = JSONDecoder()
        try? MessageFile.lines(in: source.attachmentsURL) { line in
            if let item = try? decoder.decode(SavedAttachment.self, from: line) { saved.append(item) }
        }
        return ExportRecord(chat: source.chat, messages: messages, sides: source.sides, attachments: matched(saved, to: messages),
                            unread: source.unread, capped: source.capped, sidesKnown: source.sidesKnown)
    }

    /// Only the messages sent from the start of `from`'s day to the end of `to`'s day,
    /// in the reader's calendar, with their attachments. Unread and capped counts
    /// describe the whole read, so they are kept only when nothing is cut away.
    func within(from: Date, to: Date, calendar: Calendar = .current) -> ExportRecord {
        let start = calendar.startOfDay(for: min(from, to)).timeIntervalSince1970
        let end = calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: max(from, to)))!.timeIntervalSince1970
        var kept: [ExportedMessage] = []
        var files: [Int: [SavedAttachment]] = [:]
        for (index, message) in messages.enumerated() where message.time >= start && message.time < end {
            if let saved = attachments[index] { files[kept.count] = saved }
            kept.append(message)
        }
        let whole = kept.count == messages.count
        return ExportRecord(chat: chat, messages: kept, sides: sides, attachments: files,
                            unread: whole ? unread : 0, capped: whole ? capped : 0, sidesKnown: sidesKnown)
    }

    func side(of message: ExportedMessage) -> Sides.Side {
        sidesKnown ? sides.side(of: message.label) : .unknown
    }

    /// The name on the message. A blank label is filled in only when its side is
    /// known: an unknown sender is never written down as the reader or the contact.
    func sender(of message: ExportedMessage) -> String {
        let name = message.label.trimmingCharacters(in: .whitespacesAndNewlines)
        if !name.isEmpty { return name }
        switch side(of: message) {
        case .them: return chat
        case .me: return "Me"
        case .unknown: return "Unknown"
        }
    }

    var sentCount: Int { messages.reduce(0) { $0 + (side(of: $1) == .me ? 1 : 0) } }
    var receivedCount: Int { messages.reduce(0) { $0 + (side(of: $1) == .them ? 1 : 0) } }

    var attachmentCount: Int { attachments.values.reduce(0) { $0 + $1.count } }

    /// Attachments carry their message's date, to the second. Where several
    /// messages share that second, the one with a gap for an attachment has it.
    static func matched(_ saved: [SavedAttachment], to messages: [ExportedMessage]) -> [Int: [SavedAttachment]] {
        var bySecond: [Int: [Int]] = [:]
        for (index, message) in messages.enumerated() { bySecond[Int(message.time), default: []].append(index) }
        var matched: [Int: [SavedAttachment]] = [:]
        for item in saved {
            guard let candidates = bySecond[Int(item.time)] else { continue }
            let owner = candidates.first { messages[$0].showsAttachment }
                ?? candidates.first { !messages[$0].isReaction }
                ?? candidates[0]
            matched[owner, default: []].append(item)
        }
        return matched
    }
}

/// The stored messages file: one JSON object a line, read in 1 MB pieces so a
/// 500,000-message chat never sits in memory twice.
enum MessageFile {
    static func lines(in url: URL, _ body: (Data) throws -> Void) throws {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var carry = Data()
        while true {
            let piece = try autoreleasepool { try handle.read(upToCount: 1 << 20) } ?? Data()
            if piece.isEmpty { break }
            carry.append(piece)
            var start = carry.startIndex
            while let end = carry[start...].firstIndex(of: 0x0A) {
                if end > start { try body(carry[start..<end]) }
                start = carry.index(after: end)
            }
            carry = Data(carry[start...])
        }
        if !carry.isEmpty { try body(carry) }
    }

    /// Calls `body` with each message in file order. A line that doesn't decode (a
    /// write cut short when the app was stopped) is passed over.
    static func forEach(in url: URL, _ body: (ExportedMessage) throws -> Void) throws {
        let decoder = JSONDecoder()
        try lines(in: url) { line in
            if let message = try? decoder.decode(ExportedMessage.self, from: line) { try body(message) }
        }
    }

    /// Every message, oldest first. Repeated senders and kinds share one string.
    static func read(_ url: URL) throws -> [ExportedMessage] {
        var labels: [String: String] = [:]
        var kinds: [String: String] = [:]
        var messages: [ExportedMessage] = []
        try forEach(in: url) { message in
            let label = labels[message.label] ?? { labels[message.label] = message.label; return message.label }()
            let kind = kinds[message.kind] ?? { kinds[message.kind] = message.kind; return message.kind }()
            messages.append(ExportedMessage(time: message.time, stamp: message.stamp, label: label, text: message.text, kind: kind))
        }
        // Stable: messages in the same second keep the order they were stored in.
        return messages.enumerated().sorted { $0.element.time != $1.element.time ? $0.element.time < $1.element.time : $0.offset < $1.offset }
            .map(\.element)
    }
}
