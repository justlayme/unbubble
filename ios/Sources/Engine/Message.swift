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

    /// What iOS says a message is. Its MessageType has these four cases and no others, with
    /// English titles in every language (ChatKit's own metadata, iOS 26.5).
    enum Kind: String, Codable, CaseIterable, Sendable { case message, reaction, sticker, scheduled }

    var type: Kind {
        if isReaction { return .reaction }
        switch kind.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "sticker": return .sticker
        case "scheduled": return .scheduled
        default: return .message
        }
    }

    /// Set to be sent later, and its time had not come when the chat was read. One whose time
    /// had come is taken as any other message: iPhone doesn't say whether it went.
    func isPending(readAt: TimeInterval) -> Bool { time > readAt && type == .scheduled }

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
    /// Since 1.4: the name iPhone gave it. `file` has the date before it.
    var name: String?
    /// What it is called in this app's folder, when that isn't `file`.
    var stored: String?

    /// Where it is on this phone.
    var url: URL { ExportEngine.attachmentsFolder.appending(path: stored ?? file) }

    /// Under a name any computer can write down. Files saved before 1.4 can carry a tab or
    /// another character with no shape, which no list of files can hold on one line.
    private var named: SavedAttachment {
        let plain = Exporter.plainName(file)
        return plain == file ? self : called(plain)
    }

    private func called(_ file: String) -> SavedAttachment {
        SavedAttachment(time: time, file: file, bytes: bytes, name: name, stored: stored ?? self.file)
    }

    /// All of them under such names, no two files with the same one: what goes into a zip is
    /// told apart by name. A file whose name was plain already keeps it, and a second one gets
    /// six digits in front, which `givenName` takes off again.
    static func named(_ saved: [SavedAttachment]) -> [SavedAttachment] {
        let plain = saved.map(\.named)
        guard plain.contains(where: { $0.stored != nil }) else { return plain }
        // Which stored file has each name. "IMG.jpg" and "img.jpg" can't be in one folder.
        var taken: [String: String] = [:]
        for item in plain where item.stored == nil { taken[item.file.lowercased()] = item.file }
        return plain.map { item in
            guard let stored = item.stored else { return item }
            var file = item.file, next = 2
            while let other = taken[file.lowercased()], other != stored {
                file = String(format: "%06d-", next) + item.file
                next += 1
            }
            taken[file.lowercased()] = stored
            return file == item.file ? item : item.called(file)
        }
    }

    /// Its own name. Files saved before 1.4 are named by the date, their name, and sometimes
    /// six characters in front to tell two apart. Nil when iPhone gave none.
    var givenName: String? {
        if let name { return name.isEmpty ? nil : name }
        let rest = file.replacing(#/^([0-9A-F]{6}-)?\d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.\d{2} /#, with: "", maxReplacements: 1)
        return rest == "attachment" && rest != file ? nil : rest
    }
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

    /// Whether this look still has a moment to go to. One that takes several names in turn has
    /// all of it left until the last.
    func plans(at time: TimeInterval) -> Bool {
        let left = names?.isEmpty == false ? windows[...] : windows[min(index, windows.count)...]
        return left.contains { $0.from <= time * 1000 && time * 1000 <= $0.to }
    }

    func hasLooked(at time: TimeInterval) -> Bool {
        windows[..<min(index, windows.count)].contains { $0.from <= time * 1000 && time * 1000 <= $0.to }
    }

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

/// A stretch that was left out, of what, and by whose choice.
struct SkippedStretch: Codable, Sendable, Equatable {
    enum What: String, Codable, Sendable {
        /// Messages the person exporting chose to pass over.
        case messages
        /// Photos and files, passed over by choice or because iPhone stopped on them each time.
        case files
    }

    let from: Double
    let to: Double
    let what: What
    /// The person exporting said to go on without it. Messages are never passed over otherwise.
    var byChoice: Bool?

    var isByChoice: Bool { what == .messages || byChoice == true }
}

/// A number or email for one of the two people, beyond what the messages themselves carry.
struct PersonDetail: Codable, Sendable, Equatable {
    enum Source: String, Codable, Sendable { case messages, contacts, typed }

    let side: Sides.Side
    let value: String
    let source: Source
    /// When the reader added it, in seconds since 1970.
    var added: TimeInterval?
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

    // Since 1.4.

    /// Messages of this chat set to be sent later that had not gone out yet. They are stored,
    /// and counted here only.
    var scheduled = 0
    /// Messages of this chat by `ExportedMessage.Kind`.
    var kinds: [String: Int] = [:]
    var skipped: [SkippedStretch] = []
    /// The names in `also` that the reader said are this person, not the phone.
    var confirmed: [String] = []
    /// Numbers and emails added to a person by the reader.
    var details: [PersonDetail] = []
    /// How far back the reader asked to go, when not to the start.
    var floorMs: Double?
    /// Set while only what was passed over is being read.
    var secondLook: SecondLook?
    /// The time zones the phone was in while this chat was read. Its clock, and not the one a
    /// file is made in, is what puts a message an hour early on the night clocks go back.
    var zones: [String] = []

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
        scheduled = try read(.scheduled, 0)
        kinds = try read(.kinds, [:])
        // Extras: one that can't be read is not worth the export.
        skipped = values.lenient(.skipped, [])
        confirmed = try read(.confirmed, [])
        details = values.lenient(.details, [])
        floorMs = try values.decodeIfPresent(Double.self, forKey: .floorMs)
        secondLook = try values.decodeIfPresent(SecondLook.self, forKey: .secondLook)
        zones = values.lenient(.zones, [])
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

    /// What the stored messages come to by kind.
    struct Kinds: Sendable {
        var counts: [String: Int] = [:]
        /// Not sent yet when the chat was read.
        var pending: [ExportedMessage] = []
        var oldest, newest: TimeInterval?

        mutating func add(_ message: ExportedMessage, readAt: TimeInterval) {
            counts[message.type.rawValue, default: 0] += 1
            guard !message.isPending(readAt: readAt) else { return pending.append(message) }
            oldest = min(oldest ?? message.time, message.time)
            newest = max(newest ?? message.time, message.time)
        }
    }

    /// An export begun before 1.4 counted messages nobody had sent yet with the rest, which
    /// its files now leave out. False when there was nothing to settle.
    mutating func settle(_ found: Kinds) -> Bool {
        guard kinds.isEmpty, !found.counts.isEmpty else { return false }
        kinds = found.counts
        scheduled = found.pending.count
        for message in found.pending {
            let label = Sides.normalized(message.label), day = String(message.stamp.prefix(10))
            labels[label] = labels[label].flatMap { $0 > 1 ? $0 - 1 : nil }
            days[day] = days[day].flatMap { $0 > 1 ? $0 - 1 : nil }
        }
        if !found.pending.isEmpty { (oldest, newest) = (found.oldest, found.newest) }
        return true
    }

    var sides: Sides {
        Sides(labels: labels, names: names, own: own, beside: beside, picked: picked, confirmed: confirmed, conversation: [chat] + recipients)
    }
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

    /// The edge, when the chat runs into it: its own messages start there or lie beyond. A read
    /// that was asked to stop at a day starts there anyway, so an edge right after that day
    /// says nothing; one further on does.
    static func edge(_ days: [String: Int], chat: [String: Int], floor: Date? = nil) -> Date? {
        guard let edge = edge(days) else { return nil }
        if let floor, edge.timeIntervalSince(floor) < 4 * 86_400 { return nil }
        let soon = Exporter.fixed("yyyy-MM-dd").string(from: edge.addingTimeInterval(10 * 86_400))
        return chat.keys.contains { $0 <= soon } ? edge : nil
    }
}

/// A finished read, ready to be written out.
struct ExportRecord: Sendable {
    let chat: String
    var messages: [ExportedMessage]
    let sides: Sides
    /// By the message's position in `messages`.
    var attachments: [Int: [SavedAttachment]]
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
    /// The moment that told messages still to be sent from the rest: `readAt`, or when the
    /// record was loaded if that was never kept. Files made from it later go by the same one.
    var sortedAt: Date?
    /// A name this person also uses, whose newest messages were not read yet.
    var owedName: String?
    /// Set when the reader chose some dates only.
    var part: Part?
    /// The one name each person's messages are written under (see `sharedNames`).
    var senders: [Sides.Side: String] = [:]
    /// Each message's number in the whole chat, when these are not all of them. Nil is 1, 2, 3.
    var numbers: [Int]?
    /// Messages set to be sent later that had not gone out when the chat was read. Not among
    /// `messages`: nobody has sent them.
    var scheduled: [Scheduled] = []
    var skipped: [SkippedStretch] = []
    /// The reader asked for messages from here on only.
    var floor: Date?
    /// Every name the chat was found under, and what the reader added.
    var names: [String] = []
    var details: [PersonDetail] = []
    /// The day nearly all of the phone's messages begin on, when the chat runs into it and that
    /// looks like a phone still putting its history in order (`PhoneHistory`).
    var historyEdge: Date?
    /// Where the phone was while the chat was read. Empty for a read from before that was kept.
    var phoneZones: [TimeZone] = []
    /// How many messages the whole read holds, the ones not sent yet among them.
    var whole: Int?
    var wholeCount: Int { whole ?? max(part?.total ?? 0, numbers?.max() ?? 0, messages.count) }

    struct Scheduled: Sendable {
        let message: ExportedMessage
        let number: Int
        let files: [SavedAttachment]
    }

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
    struct Source: Sendable, Equatable {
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
        var skipped: [SkippedStretch] = []
        var floor: Date?
        var names: [String] = []
        var details: [PersonDetail] = []
        var historyEdge: Date?
        var phoneZones: [TimeZone] = []
    }

    /// Reads the stored messages a line at a time, oldest first. Call off the main thread.
    static func load(_ source: Source) throws -> ExportRecord {
        var messages = try MessageFile.read(source.messagesURL)
        var saved: [SavedAttachment] = []
        let decoder = JSONDecoder()
        try? MessageFile.lines(in: source.attachmentsURL) { line in
            if let item = try? decoder.decode(SavedAttachment.self, from: line) { saved.append(item) }
        }
        saved = SavedAttachment.named(saved)
        try Task.checkCancellation()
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
        let sortedAt = source.readAt ?? Date(), readAt = sortedAt.timeIntervalSince1970
        let pending = messages.filter { $0.isPending(readAt: readAt) }
        if !pending.isEmpty { messages.removeAll { $0.isPending(readAt: readAt) } }
        var record = ExportRecord(chat: source.chat, messages: messages, sides: source.sides, attachments: matched(saved, to: messages),
                            unread: source.unread, capped: source.capped, gaps: source.gaps, oneSided: source.oneSided,
                            stoppedAt: source.stoppedAt, readAt: source.readAt, owedName: source.owedName)
        record.sortedAt = sortedAt
        let files = matched(saved, to: pending)
        // Numbered after all the rest, so they change no other message's number.
        record.scheduled = pending.enumerated().map { Scheduled(message: $1, number: messages.count + $0 + 1, files: files[$0] ?? []) }
        record.skipped = source.skipped
        record.floor = source.floor
        record.names = source.names
        record.details = source.details
        record.historyEdge = source.historyEdge
        record.phoneZones = source.phoneZones
        record.whole = messages.count + pending.count
        record.senders = record.sharedNames()
        return record
    }

    /// A person can come under several labels: their name, and an email or number missing
    /// from their card. Written as they are, a chat of two reads as one of three or four, so
    /// each person is written under one name: the chat's, or the one most of theirs carry.
    private func sharedNames() -> [Sides.Side: String] {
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
        var part = self
        part.messages = []
        part.attachments = [:]
        var numbers: [Int] = []
        for (index, message) in messages.enumerated() where days.contains(message.time) {
            if let saved = attachments[index] { part.attachments[part.messages.count] = saved }
            part.messages.append(message)
            numbers.append(number(index))
        }
        part.gaps = gaps.filter { $0.to / 1000 > start && $0.from / 1000 < end }
        part.skipped = skipped.filter { $0.to / 1000 > start && $0.from / 1000 < end }
        part.scheduled = scheduled.filter { days.contains($0.message.time) }
        part.stoppedAt = stoppedAt.flatMap { $0.timeIntervalSince1970 > start ? $0 : nil }
        part.floor = floor.flatMap { $0.timeIntervalSince1970 > start ? $0 : nil }
        part.historyEdge = historyEdge.flatMap { $0.timeIntervalSince1970 >= start ? $0 : nil }
        guard part.messages.count != messages.count else { return part }
        part.numbers = numbers
        part.part = Part(from: Date(timeIntervalSince1970: start), to: Date(timeIntervalSince1970: end - 1), total: messages.count)
        return part
    }

    /// A message's number in the whole chat as it has been read so far, whatever this file holds
    /// of it. Reading a part that was missing gives the messages after it new ones.
    func number(_ index: Int) -> Int { numbers?[index] ?? index + 1 }

    /// With the messages still waiting to be sent in their place.
    func withScheduled() -> ExportRecord {
        guard !scheduled.isEmpty else { return self }
        var rows = messages.indices.map { (message: messages[$0], number: number($0), files: attachments[$0] ?? []) }
        rows += scheduled.map { (message: $0.message, number: $0.number, files: $0.files) }
        rows.sort { MessageFile.inOrder($0.message, $1.message) }
        var record = self
        record.messages = rows.map(\.message)
        record.numbers = rows.map(\.number)
        record.attachments = [:]
        for (index, row) in rows.enumerated() where !row.files.isEmpty { record.attachments[index] = row.files }
        record.scheduled = []
        return record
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
    /// over 275 such nights, not one with the second's; 2026-12-13). It is the phone's own
    /// clock that does this, whatever time zone the file is written in.
    var clockChanges: [ClockChange] {
        var found: [ClockChange] = []
        for zone in phoneZones.isEmpty ? [TimeZone.current] : phoneZones {
            for change in clockChanges(in: zone) where !found.contains(where: { $0.from == change.from && $0.to == change.to }) {
                found.append(ClockChange(from: change.from, to: change.to, zone: zone))
            }
        }
        return found.sorted { $0.from < $1.from }
    }

    struct ClockChange: Sendable, Equatable {
        let from: Date
        let to: Date
        let zone: TimeZone
    }

    func clockChanges(in zone: TimeZone) -> [(from: Date, to: Date)] {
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
            try Task.checkCancellation()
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
