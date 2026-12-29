import Foundation

/// One note as the Shortcut handed it over. Stored only in this app's container,
/// one JSON line each, until the reader exports or clears it.
struct ExportedNote: Codable, Sendable, Equatable {
    let title: String
    /// The note's text as Notes gives it to Shortcuts.
    let text: String
    let folder: String
    /// The account the folder is in (iCloud, On My iPhone, a mail account).
    let account: String
    /// Seconds since 1970, and the date as iOS reported it, with its zone.
    let created: TimeInterval
    let createdStamp: String
    let modified: TimeInterval?
    let modifiedStamp: String
    let pinned: Bool

    /// Where a photo, drawing, scan or file sits in a note, iOS leaves an
    /// object-replacement character. Those stay in Notes.
    var attachmentCount: Int { text.unicodeScalars.reduce(0) { $0 + ($1 == "\u{FFFC}" ? 1 : 0) } }

    /// A title and nothing else. A note's text starts with its title, so this is a locked
    /// note: Notes gives Shortcuts its title and keeps its text.
    var isBlank: Bool { !title.isEmpty && text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    /// The text as it reads, without the marks where attachments sit.
    var shownText: String {
        guard text.contains("\u{FFFC}") else { return text }
        return text.replacingOccurrences(of: "\u{FFFC}", with: "")
    }

    /// The title, or failing that the first words of the note.
    var shownTitle: String {
        let title = title.trimmingCharacters(in: .whitespacesAndNewlines)
        if !title.isEmpty { return title }
        let first = shownText.split(whereSeparator: \.isNewline).first.map(String.init)?
            .trimmingCharacters(in: .whitespaces) ?? ""
        return first.isEmpty ? "Untitled" : String(first.prefix(80))
    }

    /// A note's first line is its title in Notes; the text below it, so a title
    /// isn't written twice. A note whose text doesn't start with its title keeps all of it.
    var body: String {
        let text = shownText
        let title = self.title.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !title.isEmpty else { return text.trimmingCharacters(in: .newlines) }
        var lines = text.split(separator: "\n", omittingEmptySubsequences: false)
        guard let first = lines.first, first.trimmingCharacters(in: .whitespaces) == title else {
            return text.trimmingCharacters(in: .newlines)
        }
        lines.removeFirst()
        return lines.joined(separator: "\n").trimmingCharacters(in: .newlines)
    }

    /// Words, counted the way the reader's language splits them (Chinese and
    /// Japanese have no spaces).
    var words: Int {
        var count = 0
        let text = shownText
        text.enumerateSubstrings(in: text.startIndex..., options: [.byWords, .substringNotRequired]) { _, _, _, _ in count += 1 }
        return count
    }

    /// Which folder this is, told apart from a folder of the same name in another account.
    var folderKey: String { NotesFolders.key(folder: folder, account: account) }
}

/// Folders by account and name. Shown with their account only when a phone has
/// notes in more than one.
enum NotesFolders {
    static let defaultName = "Notes"
    private static let separator = "\u{1F}"

    static func key(folder: String, account: String) -> String {
        let folder = folder.trimmingCharacters(in: .whitespacesAndNewlines)
        return account.trimmingCharacters(in: .whitespacesAndNewlines) + separator + (folder.isEmpty ? defaultName : folder)
    }

    static func parts(_ key: String) -> (account: String, folder: String) {
        let parts = key.components(separatedBy: separator)
        return parts.count == 2 ? (parts[0], parts[1]) : ("", key)
    }

    static func accounts(in keys: some Sequence<String>) -> Set<String> { Set(keys.map { parts($0).account }) }

    static func name(_ key: String, manyAccounts: Bool) -> String {
        let (account, folder) = parts(key)
        return manyAccounts && !account.isEmpty ? "\(folder) (\(account))" : folder
    }
}

/// Where a notes export has got to, saved after every note so a stopped run can be
/// picked up, or finished with what arrived.
struct NotesProgress: Codable, Sendable {
    var token = ""
    /// How many notes there were, as versions before 1.3.3 counted them. Kept for their files.
    var total: Int?
    /// Begun before 1.3.3, whose notes came by the day they were changed, and read from the
    /// newest again since.
    var isRestarted: Bool?
    /// When the last note came, to tell a long pause from a short one.
    var heardAt: Date?
    /// Which notes to ask for next. Nil before the first run, and in a file saved by 1.3.
    var plan: NotesPlan?
    /// The seconds the notes of the page under way were made in, as they come. Nil when no
    /// page has been asked for.
    var page: [Int]?
    /// Notes the current run has sent, kept or recognised as already here.
    var position = 0
    /// Notes kept, by folder key, and by the day each was made.
    var folders: [String: Int] = [:]
    var days: [String: Int] = [:]
    var words = 0
    var oldest: TimeInterval?
    var newest: TimeInterval?
    /// Requests that carried no note, and notes that came with a title and no text, as
    /// locked ones do (optional, so a file saved by 1.3 still reads).
    var unread = 0
    var blank: Int?
    /// The seconds the unread ones were made in: pages overlap, and each counts once.
    var unreadMade: [Int]?
    /// The Shortcut said it had sent every note.
    var doneReceived = false
    /// The reader finished before the Shortcut had sent every note.
    var stoppedEarly = false
    var finished = false

    /// What a reader who stopped early is told these files hold, on screen and in the PDF.
    var stoppedText: String? {
        guard stoppedEarly else { return nil }
        guard let plan else {
            // Exports from before 1.3.3 came newest changes first, with a count.
            guard let total, total > kept else { return "The export was stopped early. These files hold the notes that arrived." }
            return "The export was stopped early, with \(kept.formatted()) of \(total.formatted()) notes. These files hold the ones that arrived, newest changes first."
        }
        let isNewest = isRestarted != true && plan.gaps.isEmpty && plan.hole == nil && !plan.owesAnotherLook
        var text = "The export was stopped early. These files hold the notes that arrived\(isNewest ? ", the newest ones" : "")."
        if let hole = plan.hole { text += " Notes \(hole.text) had not all been read yet." }
        if plan.owesAnotherLook { text += " Notes written or changed since the export was paused may be missing." }
        return text
    }

    var kept: Int { folders.values.reduce(0, +) }

    private static let dayFormat = Exporter.fixed("yyyy-MM-dd")

    mutating func add(_ note: ExportedNote) {
        folders[note.folderKey, default: 0] += 1
        if note.created > 0 {
            days[Self.dayFormat.string(from: Date(timeIntervalSince1970: note.created)), default: 0] += 1
            oldest = min(oldest ?? note.created, note.created)
            newest = max(newest ?? note.created, note.created)
        }
        words += note.words
        if note.isBlank { blank = (blank ?? 0) + 1 }
    }

    /// What is kept, counted again.
    mutating func recount(from counts: NotesProgress) {
        (folders, days, words, oldest, newest, blank) = (counts.folders, counts.days, counts.words, counts.oldest, counts.newest, counts.blank)
    }
}

/// A finished notes export, ready to be written out.
struct NotesRecord: Sendable {
    /// By folder, then oldest first.
    let notes: [ExportedNote]
    let manyAccounts: Bool
    /// Where notes would not come through (at least one in each), and how many came through
    /// unreadable. Kept only for the whole export.
    var gaps: [NotesPlan.Gap] = []
    var unread = 0
    /// What the reader stopped the export before, in words. Nil for a whole one.
    var stopped: String?

    struct Source: Sendable {
        let notesURL: URL
        let gaps: [NotesPlan.Gap]
        let unread: Int
        var stopped: String?
    }

    init(notes: [ExportedNote], gaps: [NotesPlan.Gap] = [], unread: Int = 0, stopped: String? = nil) {
        let manyAccounts = NotesFolders.accounts(in: notes.map(\.folderKey)).count > 1
        self.manyAccounts = manyAccounts
        self.notes = notes.enumerated().sorted { a, b in
            let (x, y) = (a.element, b.element)
            let (fx, fy) = (NotesFolders.name(x.folderKey, manyAccounts: manyAccounts), NotesFolders.name(y.folderKey, manyAccounts: manyAccounts))
            if fx != fy {
                // The default folder first, as Notes lists it; the rest by name.
                if fx == NotesFolders.defaultName { return true }
                if fy == NotesFolders.defaultName { return false }
                return fx.localizedStandardCompare(fy) == .orderedAscending
            }
            return x.created != y.created ? x.created < y.created : a.offset < b.offset
        }.map(\.element)
        self.gaps = gaps
        self.unread = unread
        self.stopped = stopped
    }

    /// Reads the stored notes, a line at a time. Call off the main thread.
    static func load(_ source: Source) throws -> NotesRecord {
        var notes: [ExportedNote] = []
        let decoder = JSONDecoder()
        if FileManager.default.fileExists(atPath: source.notesURL.path) {
            try MessageFile.lines(in: source.notesURL) { line in
                if let note = try? decoder.decode(ExportedNote.self, from: line) { notes.append(note) }
            }
        }
        return NotesRecord(notes: notes, gaps: source.gaps, unread: source.unread, stopped: source.stopped)
    }

    /// Folders in the order the files list them, with how many notes each has.
    var folders: [(key: String, name: String, count: Int)] {
        var counts: [String: Int] = [:]
        var order: [String] = []
        for note in notes {
            let key = note.folderKey
            if counts[key] == nil { order.append(key) }
            counts[key, default: 0] += 1
        }
        return order.map { ($0, NotesFolders.name($0, manyAccounts: manyAccounts), counts[$0] ?? 0) }
    }

    func folderName(of note: ExportedNote) -> String { NotesFolders.name(note.folderKey, manyAccounts: manyAccounts) }

    /// Only the notes in these folders. What didn't come through describes the whole
    /// export, so it is kept only when every folder is.
    func only(folders keys: Set<String>) -> NotesRecord {
        let kept = notes.filter { keys.contains($0.folderKey) }
        let whole = kept.count == notes.count
        var record = NotesRecord(notes: kept, gaps: whole ? gaps : [], unread: whole ? unread : 0, stopped: stopped)
        // Folder names keep their accounts as the whole export shows them.
        if manyAccounts && !record.manyAccounts { record = NotesRecord(keeping: record, manyAccounts: true) }
        return record
    }

    private init(keeping record: NotesRecord, manyAccounts: Bool) {
        self.notes = record.notes
        self.manyAccounts = manyAccounts
        self.gaps = record.gaps
        self.unread = record.unread
        self.stopped = record.stopped
    }

    var blankCount: Int { notes.count(where: \.isBlank) }
    var words: Int { notes.reduce(0) { $0 + $1.words } }
    var attachmentCount: Int { notes.reduce(0) { $0 + $1.attachmentCount } }
    var firstCreated: TimeInterval? { notes.map(\.created).min() }
    var lastCreated: TimeInterval? { notes.map(\.created).max() }
}
