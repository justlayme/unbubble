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

    func signed(_ label: String) -> ExportedMessage {
        ExportedMessage(time: time, stamp: stamp, label: label, text: text, kind: kind)
    }

    var isReaction: Bool { kind.lowercased().contains("reaction") }
    /// iOS leaves an object-replacement character where an attachment sits, and
    /// a photo sent alone has no text at all.
    var showsAttachment: Bool { !isReaction && (text.isEmpty || text.contains("\u{FFFC}")) }
    var attachmentsShown: Int { isReaction ? 0 : text.isEmpty ? 1 : text.unicodeScalars.count { $0 == "\u{FFFC}" } }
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
    struct Window: Codable, Sendable, Equatable {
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
    /// Files this look has brought, and stretches given up on in a row without any.
    var savedHere: Int?
    var deadInRow: Int?
    /// The Shortcut takes files from one conversation name at a time. The one this run is
    /// on when it isn't the chat's own, and the names still to go.
    var name: String?
    var names: [String]?
    /// Which plan the windows are, for `ProgressStore`, which keeps them in a file of their own.
    var plan = UUID().uuidString

    init(windows: [Window]) { self.windows = windows }

    /// A pass written by an earlier version has no plan of its own to name.
    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        windows = try values.decode([Window].self, forKey: .windows)
        index = try values.decode(Int.self, forKey: .index)
        tries = try values.decode(Int.self, forKey: .tries)
        skipped = try values.decode(Int.self, forKey: .skipped)
        saved = try values.decode(Int.self, forKey: .saved)
        bytes = try values.decode(Int.self, forKey: .bytes)
        runBytes = try values.decode(Int.self, forKey: .runBytes)
        runWindows = try values.decode(Int.self, forKey: .runWindows)
        stoppedEarly = try values.decode(Bool.self, forKey: .stoppedEarly)
        savedHere = try values.decodeIfPresent(Int.self, forKey: .savedHere)
        deadInRow = try values.decodeIfPresent(Int.self, forKey: .deadInRow)
        name = try values.decodeIfPresent(String.self, forKey: .name)
        names = try values.decodeIfPresent([String].self, forKey: .names)
        plan = try values.decodeIfPresent(String.self, forKey: .plan) ?? UUID().uuidString
    }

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

    /// A stretch that stopped a run, as one short stretch for each moment a file was sent,
    /// so a file iOS can't hand over costs only itself.
    static func apart(times: [TimeInterval]) -> [Window] {
        var windows: [Window] = []
        for time in times.sorted(by: >) {
            let window = Window(from: (time.rounded(.down) - 2) * 1000, to: (time.rounded(.down) + 2) * 1000)
            if let last = windows.last, last.from <= window.to - 2000 {
                windows[windows.count - 1] = Window(from: window.from, to: last.to)
            } else {
                windows.append(window)
            }
        }
        return windows
    }
}

/// A stretch of the phone's history, in milliseconds since 1970.
struct Stretch: Codable, Sendable, Equatable {
    var from: Double
    var to: Double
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

    // Since 1.3.1. A progress file written by an earlier version has none of these.

    /// When the read began, where in the phone's history, and the other names this person's
    /// messages came under.
    var readAt: TimeInterval?
    var topMs: Double = 0
    var also: [String] = []
    /// Names the reader said are someone else, as `OtherChats.mark`.
    var refused: [String] = []
    /// Labels in this chat that the phone's other chats say are the reader's, and the one
    /// the reader picked when nothing could tell.
    var readers: [String: Int] = [:]
    var picked: String?
    /// The phone's other chats say who the reader is, whether or not they wrote in this one.
    var knowsReader = false
    /// Each label as Messages prints it, to ask the reader about.
    var shown: [String: String] = [:]
    var beside = Sides.Beside()
    /// Messages a day across the whole phone: counts, for `PhoneHistory`.
    var phone: [String: Int] = [:]
    /// The furthest back the read has got; how far down to go over again from the top once
    /// it is done, because a name was added on the way; and where that second look ends.
    var lowMs: Double = 0
    var againMs: Double?
    var stopMs: Double?
    /// A window was handed to the Shortcut and has not come back, and one a run ended
    /// inside of, which is read in smaller pieces.
    var isOut = false
    var slow: Stretch?
    /// Stretches the Shortcut failed on however little was asked for.
    var gaps: [Stretch] = []
    var gapsInRow = 0
    /// Where the last window to end a run began, at its newer end.
    var failedMs: Double?
    /// Deliveries in a row that were not the window asked for.
    var strays = 0
    /// The phone's history was read to its end, or the reader stopped it before that.
    var isWhole = false
    var isCut = false
    var quotes: OneSided.Quotes?
    /// Since 1.3.2: the file `days` and `phone` are in while photos are being saved (`ProgressStore`).
    var history: String?

    init() {}

    /// Every field may be missing: an update must not lose the export on the phone.
    init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        func read<T: Decodable>(_ key: CodingKeys, _ missing: T) throws -> T { try values.decodeIfPresent(T.self, forKey: key) ?? missing }
        chat = try read(.chat, "")
        recipients = try read(.recipients, [])
        token = try read(.token, "")
        endMs = try read(.endMs, 0)
        spanMs = try read(.spanMs, 12 * 864e5)
        emptyMs = try read(.emptyMs, 0)
        density = try read(.density, 0)
        runRead = try read(.runRead, 0)
        runPasses = try read(.runPasses, 0)
        cleanHop = try read(.cleanHop, false)
        hopTarget = try read(.hopTarget, 2000)
        self.read = try read(.read, 0)
        labels = try read(.labels, [:])
        days = try read(.days, [:])
        oldest = try values.decodeIfPresent(TimeInterval.self, forKey: .oldest)
        newest = try values.decodeIfPresent(TimeInterval.self, forKey: .newest)
        unread = try read(.unread, 0)
        capped = try read(.capped, 0)
        splitFromMs = try values.decodeIfPresent(Double.self, forKey: .splitFromMs)
        files = try values.decodeIfPresent(FilePass.self, forKey: .files)
        finished = try read(.finished, false)
        readAt = try values.decodeIfPresent(TimeInterval.self, forKey: .readAt)
        topMs = try read(.topMs, 0)
        also = try read(.also, [])
        refused = try read(.refused, [])
        readers = try read(.readers, [:])
        picked = try values.decodeIfPresent(String.self, forKey: .picked)
        knowsReader = try read(.knowsReader, false)
        shown = try read(.shown, [:])
        beside = try read(.beside, Sides.Beside())
        phone = try read(.phone, [:])
        lowMs = try read(.lowMs, 0)
        againMs = try values.decodeIfPresent(Double.self, forKey: .againMs)
        stopMs = try values.decodeIfPresent(Double.self, forKey: .stopMs)
        isOut = try read(.isOut, false)
        slow = try values.decodeIfPresent(Stretch.self, forKey: .slow)
        gaps = try read(.gaps, [])
        gapsInRow = try read(.gapsInRow, 0)
        failedMs = try values.decodeIfPresent(Double.self, forKey: .failedMs)
        strays = try read(.strays, 0)
        isWhole = try read(.isWhole, false)
        isCut = try read(.isCut, false)
        quotes = try values.decodeIfPresent(OneSided.Quotes.self, forKey: .quotes)
        history = try values.decodeIfPresent(String.self, forKey: .history)
    }

    /// Every name the chosen chat goes by.
    var names: [String] { [chat] + recipients + also }

    /// The reader's own labels in this chat. One that is also the contact's name means the
    /// phone signs the reader with it, which takes more than a chat or two to say.
    var own: Set<String> {
        let isChosen = Sides.matcher(names)
        let votes = readers.values.max() ?? 0
        var own = Set(readers.filter { label, count in
            isChosen(label) ? count >= 3 && count * 2 >= votes : count >= 2 && count * 5 >= votes
        }.map(\.key))
        if let picked { own.insert(picked) }
        return own
    }

    var sides: Sides { Sides(labels: labels, names: names, own: own, beside: beside) }
}

/// Whether the phone handed over its whole history. Find Messages answers from the
/// Messages search index, which iPhone rebuilds after an iOS update or on a new phone,
/// newest first, over hours or days. Until then older messages are simply not there: one
/// phone's two exports a day apart began on December 2 and then November 16, with 3,668
/// and then 2,951 of the same chat's older messages missing (2026-12-07).
enum PhoneHistory {
    /// The day nearly all of the phone's messages start on, when that is recent and there
    /// is nothing before it, or only strays far apart. Nil when history thins out the way
    /// a life does.
    static func edge(_ days: [String: Int]) -> Date? {
        let total = days.values.reduce(0, +)
        guard total >= 100 else { return nil }
        let format = Exporter.fixed("yyyy-MM-dd")
        let order = days.compactMap { day, count in format.date(from: day).map { (date: $0, count: count) } }.sorted { $0.date > $1.date }
        guard let newest = order.first?.date, let oldest = order.last?.date else { return nil }
        func apart(_ a: Date, _ b: Date) -> Double { a.timeIntervalSince(b) / 86_400 }
        var covered = 0
        var start = newest
        for (date, count) in order {
            // Past nearly everything, the days that follow on are still part of it.
            if Double(covered) >= Double(total) * 0.97, apart(start, date) > max(3, apart(newest, start) / 7) { break }
            covered += count
            start = date
        }
        let recent = apart(newest, start) + 1, before = apart(start, oldest)
        guard recent <= 120, before < 1 || before >= recent else { return nil }
        return start
    }

    /// The edge, when the chat runs into it: its own messages start there or lie beyond.
    static func edge(_ days: [String: Int], chat: [String: Int]) -> Date? {
        guard let edge = edge(days) else { return nil }
        let soon = Exporter.fixed("yyyy-MM-dd").string(from: edge.addingTimeInterval(10 * 86_400))
        return chat.keys.contains { $0 <= soon } ? edge : nil
    }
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
    /// Stretches Shortcuts could not read at all.
    var gaps: [Stretch] = []
    /// Set when only one side came through (see `OneSided`).
    var oneSided: OneSided?
    /// Where the reader stopped the read, when it hadn't reached the end by itself.
    var stoppedAt: Date?
    /// When the messages were read off the phone, which can be days before a file is made.
    var readAt: Date?
    /// A name this person also uses, whose newest messages were not read yet.
    var owedName: String?
    /// Set when the reader chose some dates only.
    var part: Part?
    /// The one name each person's messages are written under (see `names`).
    var senders: [Sides.Side: String] = [:]

    struct Part: Sendable, Equatable {
        let from: Date
        let to: Date
        /// How many messages the whole read holds.
        let total: Int
    }

    /// False when nothing can tell the two people apart, so no message is given a side.
    /// (When it is only one label that both carry, `sides` leaves just that one out.)
    var sidesKnown: Bool { oneSided?.hidesSides != true || sides.oneName }

    /// Everything needed to read a record from disk, taken on the main actor.
    struct Source: Sendable {
        let chat: String
        let sides: Sides
        let oneSided: OneSided?
        let messagesURL: URL
        let attachmentsURL: URL
        let unread: Int
        let capped: Int
        let gaps: [Stretch]
        let stoppedAt: Date?
        let readAt: Date?
        var owedName: String?
    }

    /// Reads the stored messages a line at a time, oldest first. Call off the main thread.
    static func load(_ source: Source) throws -> ExportRecord {
        var messages = try MessageFile.read(source.messagesURL)
        var saved: [SavedAttachment] = []
        let decoder = JSONDecoder()
        try? MessageFile.lines(in: source.attachmentsURL) { line in
            if let item = try? decoder.decode(SavedAttachment.self, from: line) { saved.append(item) }
        }
        // iPhone can hand over a photo and leave its message out: it gets a row of its own.
        let seconds = Set(messages.map { Int($0.time) })
        let alone = saved.filter { !seconds.contains(Int($0.time)) }
        if !alone.isEmpty {
            let stamp = Exporter.fixed("yyyy-MM-dd'T'HH:mm:ssxxx")
            messages += alone.map {
                ExportedMessage(time: $0.time, stamp: stamp.string(from: Date(timeIntervalSince1970: $0.time)), label: Sides.noSender, text: "", kind: "")
            }
            messages.sort(by: MessageFile.inOrder)
        }
        var record = ExportRecord(chat: source.chat, messages: messages, sides: source.sides, attachments: matched(saved, to: messages),
                            unread: source.unread, capped: source.capped, gaps: source.gaps, oneSided: source.oneSided,
                            stoppedAt: source.stoppedAt, readAt: source.readAt, owedName: source.owedName)
        record.senders = record.names()
        return record
    }

    /// A person can come under several labels: their name, and an email or number missing
    /// from their card. Written as they are, a chat of two reads as one of three or four, so
    /// each person is written under one name: the chat's, or the one most of theirs carry.
    private func names() -> [Sides.Side: String] {
        guard sidesKnown else { return [:] }
        var counts: [Sides.Side: [String: Int]] = [:]
        for message in messages {
            let side = side(of: message)
            if side != .unknown { counts[side, default: [:]][message.label.trimmingCharacters(in: .whitespacesAndNewlines), default: 0] += 1 }
        }
        let isChat = Sides.matcher([chat])
        return counts.filter { $0.value.count > 1 }.mapValues { labels in
            // The chat's own name first, then a name before a number, then the busiest.
            func rank(_ label: String) -> Int { isChat(label) ? 3 : label.isEmpty ? 0 : Sides.isHandle(Sides.normalized(label)) ? 1 : 2 }
            return labels.max { (rank($0.key), $0.value, $1.key) < (rank($1.key), $1.value, $0.key) }?.key ?? ""
        }
    }

    /// Only the messages sent from the start of `from`'s day to the end of `to`'s day,
    /// in the reader's calendar, with their attachments. What the read could not get is
    /// still said, for the whole of it: some of it may belong to these dates.
    func within(from: Date, to: Date, calendar: Calendar = .current) -> ExportRecord {
        let days = Self.days(from: from, to: to, calendar: calendar)
        let (start, end) = (days.lowerBound, days.upperBound)
        var kept: [ExportedMessage] = []
        var files: [Int: [SavedAttachment]] = [:]
        for (index, message) in messages.enumerated() where days.contains(message.time) {
            if let saved = attachments[index] { files[kept.count] = saved }
            kept.append(message)
        }
        return ExportRecord(chat: chat, messages: kept, sides: sides, attachments: files, unread: unread, capped: capped,
                            gaps: gaps.filter { $0.to / 1000 > start && $0.from / 1000 < end }, oneSided: oneSided,
                            stoppedAt: stoppedAt.flatMap { $0.timeIntervalSince1970 > start ? $0 : nil }, readAt: readAt, owedName: owedName,
                            part: kept.count == messages.count ? nil
                                : Part(from: Date(timeIntervalSince1970: start), to: Date(timeIntervalSince1970: end - 1), total: messages.count),
                            senders: senders)
    }

    /// From the start of the first day up to the start of the day after the last.
    static func days(from: Date, to: Date, calendar: Calendar = .current) -> Range<TimeInterval> {
        let start = calendar.startOfDay(for: min(from, to))
        let end = calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: max(from, to)))!
        return start.timeIntervalSince1970..<end.timeIntervalSince1970
    }

    func side(of message: ExportedMessage) -> Sides.Side {
        sidesKnown ? sides.side(of: message.label) : .unknown
    }

    /// The name on the message. A blank label is filled in only when its side is
    /// known: an unknown sender is never written down as the reader or the contact.
    func sender(of message: ExportedMessage) -> String {
        let side = side(of: message)
        let label = message.label.trimmingCharacters(in: .whitespacesAndNewlines)
        var name = senders[side] ?? label
        // A blank, a number or another form of the name is the same person. A different name
        // may not be, whatever side it was put on, and stays as iPhone gave it.
        if label != name, !label.isEmpty {
            let key = Sides.normalized(label)
            if !Sides.isHandle(key), !Sides.selfLabels.contains(key), !Sides.matcher([name])(label), !Sides.alike(label, [name]) { name = label }
        }
        if !name.isEmpty { return name == Sides.noSender ? "Unknown" : name }
        switch side {
        case .them: return chat
        case .me: return "Me"
        case .unknown: return "Unknown"
        }
    }

    /// Both people's messages carry this one's name, so it doesn't say who sent it.
    func isShared(_ message: ExportedMessage) -> Bool {
        (!sidesKnown || sides.oneName) && side(of: message) == .unknown && Sides.normalized(message.label) != Sides.noSender
    }

    /// Nights in this file when the clocks went back and something was sent in the repeated
    /// hour. iPhone's Shortcuts gives both passes of it the first one's time (602 messages
    /// over 275 such nights, not one with the second's; 2026-12-13).
    func clockChanges(in zone: TimeZone = .current) -> [(from: Date, to: Date)] {
        guard let first = messages.first?.time, let last = messages.last?.time else { return [] }
        var found: [(from: Date, to: Date)] = []
        var day = Date(timeIntervalSince1970: first - 86_400)
        while let change = zone.nextDaylightSavingTimeTransition(after: day), change.timeIntervalSince1970 <= last + 7200 {
            let back = Double(zone.secondsFromGMT(for: change.addingTimeInterval(-1)) - zone.secondsFromGMT(for: change))
            let hour = (from: change.addingTimeInterval(-back), to: change)
            if back > 0, messages.contains(where: { $0.time >= hour.from.timeIntervalSince1970 && $0.time < hour.to.timeIntervalSince1970 }) { found.append(hour) }
            day = change
        }
        return found
    }

    var reactionCount: Int { messages.count(where: \.isReaction) }
    var sentCount: Int { messages.reduce(0) { $0 + (side(of: $1) == .me ? 1 : 0) } }
    var receivedCount: Int { messages.reduce(0) { $0 + (side(of: $1) == .them ? 1 : 0) } }

    var attachmentCount: Int { attachments.values.reduce(0) { $0 + $1.count } }

    /// Attachments carry their message's date, to the second. Where several messages share
    /// that second (photos sent together are a message each), they go in order to the ones
    /// with a gap for them, and any left over to the last.
    static func matched(_ saved: [SavedAttachment], to messages: [ExportedMessage]) -> [Int: [SavedAttachment]] {
        guard !saved.isEmpty else { return [:] }
        var bySecond: [Int: [Int]] = [:]
        for (index, message) in messages.enumerated() { bySecond[Int(message.time), default: []].append(index) }
        var matched: [Int: [SavedAttachment]] = [:]
        for item in saved {
            guard let candidates = bySecond[Int(item.time)] else { continue }
            let showing = candidates.filter { messages[$0].showsAttachment }
            let owner = showing.first { (matched[$0]?.count ?? 0) < messages[$0].attachmentsShown } ?? showing.last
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
        return messages.sorted(by: inOrder)
    }

    /// Oldest first. iPhone hands messages over in no order, with times to the second, so
    /// those that share one are put in a fixed order of their own: the same chat exported
    /// twice then reads the same, numbers and all.
    static func inOrder(_ a: ExportedMessage, _ b: ExportedMessage) -> Bool {
        if a.time != b.time { return a.time < b.time }
        if a.isReaction != b.isReaction { return b.isReaction }
        return (a.label, a.text, a.kind) < (b.label, b.text, b.kind)
    }
}
