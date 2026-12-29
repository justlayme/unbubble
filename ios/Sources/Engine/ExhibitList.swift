import Foundation
import Observation

/// The files someone has made for one matter, from as many chats as it takes, as a list with
/// their exhibit letters, their pages and their SHA-256. The app holds one export at a time, so
/// this is kept apart from it and outlives it. Nothing goes in unless the reader puts it there.
@Observable
@MainActor
final class ExhibitList {
    struct Entry: Codable, Identifiable, Sendable, Equatable {
        var id = UUID()
        /// "B", "12" or "P-3", without the word Exhibit.
        var label = ""
        /// In the reader's words. Blank says what conversation it is.
        var about = ""
        var conversation: String
        /// The first and last message, in seconds since 1970, and the time zone the file has them in.
        var first, last: TimeInterval?
        var timeZone: String
        var messages: Int
        var firstNumber, lastNumber: Int?
        var pages: Int?
        /// The labels stamped on its first and last page.
        var bates: ExportOptions.Bates?
        var file: String
        var sha256: String
        /// For a package or a PDF zipped with its list, the SHA-256 of the list, and its name.
        var manifest: String?
        var list: String?
        var madeAt: TimeInterval
        var caseName = "", caseNumber = "", preparedBy = ""

        var title: String { about.isEmpty ? "Messages with \(conversation)" : about }
        var labels: (first: String, last: String)? {
            guard let bates, let pages, pages > 0 else { return nil }
            return (bates.label(page: 0), bates.label(page: pages - 1))
        }
    }

    enum Failure: LocalizedError {
        case unreadable, taken(String)
        var errorDescription: String? {
            switch self {
            case .unreadable: "The list of exhibits can't be opened just now. Unlock this \(deviceName) and try again."
            case .taken(let label): "Exhibit \(label) is in the list already."
            }
        }
    }

    private(set) var entries: [Entry] = []
    private let url: URL
    /// The file is there and could not be read, so it must not be written over.
    private var isShut = false

    nonisolated static let usualURL = URL.applicationSupportDirectory.appending(path: "exhibits.json")

    init(url: URL = ExhibitList.usualURL) {
        self.url = url
        load()
    }

    private func load() {
        guard FileManager.default.fileExists(atPath: url.path) else { isShut = false; return }
        guard let data = try? Data(contentsOf: url), let saved = try? JSONDecoder().decode([Entry].self, from: data) else { isShut = true; return }
        (entries, isShut) = (saved, false)
    }

    /// Adds a file, or puts it in the place of the one that has its label.
    func add(_ entry: Entry, replacing: Bool = false) throws {
        try open()
        var entry = entry
        entry.label = Self.plain(entry.label)
        if entry.label.isEmpty { entry.label = nextLabel }
        // One that is on the list already keeps its place, and may not take another's label.
        let own = entries.firstIndex { $0.id == entry.id }, taken = entries.firstIndex { $0.id != entry.id && Self.isSame($0.label, entry.label) }
        guard taken == nil || (replacing && own == nil) else { throw Failure.taken(entry.label) }
        if let at = own ?? taken { try save(entries.enumerated().map { $0 == at ? entry : $1 }) } else { try save(entries + [entry]) }
    }

    func holds(_ entry: Entry) -> Bool { entries.contains { $0.sha256 == entry.sha256 } }

    /// Its own letter, or the next free one when it has none or another file has it.
    func label(for entry: Entry) -> String {
        let own = Self.plain(entry.label)
        return own.isEmpty || entries.contains { Self.isSame($0.label, own) } ? nextLabel : own
    }

    /// Adds a file that was made, once, and says how that went.
    func take(_ entry: Entry) -> String {
        if let there = entries.first(where: { $0.sha256 == entry.sha256 }) { return "It is on the list already, as Exhibit \(there.label)." }
        var entry = entry
        (entry.id, entry.label) = (UUID(), label(for: entry))
        do {
            try add(entry)
            return "Added as Exhibit \(entry.label)."
        } catch { return error.localizedDescription }
    }

    func remove(_ id: Entry.ID) throws {
        try open()
        try save(entries.filter { $0.id != id })
    }

    func move(from: IndexSet, to: Int) throws {
        try open()
        var order = entries
        let moved = from.sorted().map { entries[$0] }
        for index in from.sorted(by: >) { order.remove(at: index) }
        order.insert(contentsOf: moved, at: max(0, min(order.count, to - from.count { $0 < to })))
        try save(order)
    }

    /// Deletes the list, whether or not it can be read.
    func clear() {
        try? FileManager.default.removeItem(at: url)
        (entries, isShut) = ([], false)
    }

    private func open() throws {
        if isShut { load() }
        if isShut { throw Failure.unreadable }
    }

    private func save(_ entries: [Entry]) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try JSONEncoder().encode(entries).write(to: url, options: [.atomic, .completeFileProtectionUnlessOpen])
        // As with the exports: out of the phone's backups.
        var values = URLResourceValues(), place = url
        values.isExcludedFromBackup = true
        try? place.setResourceValues(values)
        self.entries = entries
    }

    // MARK: What comes next

    var nextLabel: String { Self.next(after: entries.map(\.label)) }

    /// The number the next file's page labels start at, so that no two pages of a matter have
    /// the same one.
    func nextStart(prefix: String) -> Int? {
        entries.compactMap { entry -> Int? in
            guard let bates = entry.bates, bates.prefix == prefix, let pages = entry.pages else { return nil }
            return max(0, bates.start) + pages
        }.max()
    }

    /// B after A, AA after Z, 13 after 12, P-04 after P-03.
    nonisolated static func next(after labels: [String]) -> String {
        guard var label = labels.last(where: { !$0.isEmpty }) else { return "A" }
        repeat {
            let digits = label.reversed().prefix { $0.isASCII && $0.isNumber }.count
            if digits > 0, digits <= 15, let number = Int(label.suffix(digits)) {
                let next = String(number + 1)
                label = label.dropLast(digits) + String(repeating: "0", count: max(0, digits - next.count)) + next
            } else {
                let letters = label.reversed().prefix { $0.isASCII && $0.isLetter }.count
                guard letters > 0 else { label += "-2"; continue }
                var tail = Array(label.suffix(letters).unicodeScalars.map(\.value))
                var at = tail.count - 1
                while at >= 0, tail[at] == 90 || tail[at] == 122 { tail[at] -= 25; at -= 1 }
                if at >= 0 { tail[at] += 1 } else { tail.insert(tail[0], at: 0) }
                label = label.dropLast(letters) + String(String.UnicodeScalarView(tail.compactMap(UnicodeScalar.init)))
            }
        } while labels.contains { isSame($0, label) }
        return label
    }

    /// "B" for "Exhibit B".
    nonisolated static func plain(_ label: String) -> String {
        let label = label.trimmingCharacters(in: .whitespacesAndNewlines)
        guard label.lowercased().hasPrefix("exhibit") else { return label }
        return String(label.dropFirst(7)).trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private nonisolated static func isSame(_ a: String, _ b: String) -> Bool { a.lowercased() == b.lowercased() }

    // MARK: Files

    enum Kind: Sendable { case pdf, csv }

    /// The list as a file, made off the main thread.
    nonisolated static func file(_ entries: [Entry], as kind: Kind, paper: ExportOptions.Paper = .usual(), now: Date = Date()) throws -> ExportFile {
        guard !entries.isEmpty else { throw Exporter.Failure.nothing }
        let name = "Unbubble - Exhibit list - " + Exporter.fixed("yyyy-MM-dd").string(from: now)
        switch kind {
        case .pdf:
            let url = Exporter.destination(name, "pdf")
            let page = pages(entries, paper: paper, now: now)
            try page.write(to: url, title: "Exhibit list", author: common(entries, \.preparedBy) ?? "")
            return ExportFile(url: url)
        case .csv:
            let url = Exporter.destination(name, "csv")
            do { try csv(entries).write(to: url) } catch { try? FileManager.default.removeItem(at: url); throw error }
            Exporter.protect(url)
            return ExportFile(url: url)
        }
    }

    /// What every entry has the same, when they do.
    private nonisolated static func common(_ entries: [Entry], _ value: (Entry) -> String) -> String? {
        let values = Set(entries.map(value).filter { !$0.isEmpty })
        return values.count == 1 ? values.first : nil
    }

    private nonisolated static func dates(_ entry: Entry) -> String {
        guard let first = entry.first, let last = entry.last else { return "" }
        let format = DateFormatter()
        (format.dateStyle, format.timeStyle) = (.long, .none)
        if let zone = TimeZone(identifier: entry.timeZone) { format.timeZone = zone }
        let days = [first, last].map { format.string(from: Date(timeIntervalSince1970: $0)) }
        return days[0] == days[1] ? days[0] : "\(days[0]) to \(days[1])"
    }

    nonisolated static func pages(_ entries: [Entry], paper: ExportOptions.Paper, now: Date) -> FlowPDF {
        let long = DateFormatter()
        (long.dateStyle, long.timeStyle) = (.long, .short)
        let caseName = common(entries, \.caseName), caseNumber = common(entries, \.caseNumber), preparedBy = common(entries, \.preparedBy)
        var blocks: [FlowPDF.Block] = [.title("Exhibit list")]
        for (label, value) in [("Case", caseName), ("Case number", caseNumber), ("Prepared by", preparedBy)] { if let value { blocks.append(.row(label, value)) } }
        blocks += [.row("Exhibits", entries.count.formatted()), .row("List made on", long.string(from: now)), .space]
        for entry in entries {
            blocks += [.line, .heading("Exhibit \(entry.label)"), .row("What it is", entry.title)]
            var rows: [(String, String)] = []
            if !entry.about.isEmpty { rows.append(("Conversation", "Messages with \(entry.conversation)")) }
            rows.append(("Dates", dates(entry)))
            var count = entry.messages.formatted()
            if let first = entry.firstNumber, let last = entry.lastNumber { count += ", No. \(first.formatted()) to No. \(last.formatted())" }
            rows.append(("Messages", count))
            rows.append(("Pages", (entry.pages?.formatted() ?? "") + (entry.labels.map { ", labeled \($0.first) to \($0.last)" } ?? "")))
            if caseName == nil { rows.append(("Case", entry.caseName)) }
            if caseNumber == nil { rows.append(("Case number", entry.caseNumber)) }
            if preparedBy == nil { rows.append(("Prepared by", entry.preparedBy)) }
            rows += [("File", entry.file), ("File made on", long.string(from: Date(timeIntervalSince1970: entry.madeAt))), ("SHA-256 of the file", entry.sha256),
                     ("SHA-256 of its \(entry.list ?? Exporter.PackageName.list)", entry.manifest ?? "")]
            blocks += rows.filter { !$0.1.isEmpty }.map { .row($0, $1) }
            blocks.append(.space)
        }
        blocks += [.line, .note("Made with the Unbubble app from files exported from Messages on this \(deviceName). \(ExportDocument.hashMeaning)")]
        return FlowPDF(blocks: blocks, paper: paper, header: [caseName, caseNumber.map { "Case \($0)" }].compactMap { $0 }.joined(separator: " · "), footer: "Exhibit list")
    }

    nonisolated static func csv(_ entries: [Entry]) -> Data {
        var rows = [["Exhibit", "What it is", "Conversation", "First day", "Last day", "Time zone", "Messages", "First message number", "Last message number", "Pages",
                     "First page label", "Last page label", "File", "SHA-256 of the file", "SHA-256 of its list of files", "File made on", "Case", "Case number", "Prepared by"]]
        for entry in entries {
            let zone = TimeZone(identifier: entry.timeZone) ?? .current, day = Exporter.fixed("yyyy-MM-dd", zone: zone), stamp = Exporter.fixed("yyyy-MM-dd'T'HH:mm:ssxxx", zone: zone)
            func date(_ time: TimeInterval?) -> String { time.map { day.string(from: Date(timeIntervalSince1970: $0)) } ?? "" }
            rows.append([entry.label, entry.title, entry.conversation, date(entry.first), date(entry.last), entry.timeZone, String(entry.messages),
                         entry.firstNumber.map(String.init) ?? "", entry.lastNumber.map(String.init) ?? "", entry.pages.map(String.init) ?? "",
                         entry.labels?.first ?? "", entry.labels?.last ?? "", entry.file, entry.sha256, entry.manifest ?? "",
                         stamp.string(from: Date(timeIntervalSince1970: entry.madeAt)), entry.caseName, entry.caseNumber, entry.preparedBy])
        }
        return Data([0xEF, 0xBB, 0xBF]) + Data(rows.map { $0.map(Exporter.strictCell).joined(separator: ",") + "\r\n" }.joined().utf8)
    }
}
