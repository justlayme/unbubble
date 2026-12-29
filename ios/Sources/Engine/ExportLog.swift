import Foundation
import UIKit

/// How an export was made, step by step, kept beside the export it is about and deleted with
/// it: versions, every stretch read, what was tried again or left out, names joined, and files
/// made. Lines are only ever added. No message text goes in.
@MainActor
final class ExportLog {
    enum Event: String, Codable, Sendable {
        /// A chat was picked and its read began; a run of the Shortcut began.
        case began, run
        /// The export is older than this log.
        case startsLate
        case read, readFiles
        /// Back to the newest message, for a name added on the way.
        case again
        /// Back only for what was passed over, or on past the day the read was asked to stop at.
        case secondLook, further
        case retried, gap, skipped
        case joined, keptApart, picked
        case paused, finished, filesStarted, filesFinished, fileMade
        /// A number or email was added to a person or taken off again. Which one is not written down.
        case detailAdded, detailRemoved
        /// Saved photos and files were deleted from the app, and the messages kept.
        case filesDeleted
    }

    struct Versions: Codable, Equatable, Sendable {
        var app: String
        var build: String
        var system: String
        var model: String
        /// As the Shortcut itself says.
        var shortcut: String?
        var timeZone: String
    }

    struct MadeFile: Codable, Equatable, Sendable {
        var format: String
        var bytes: Int
        var sha256: String
        /// For a package, the SHA-256 of its list of files: the number to write down.
        var manifest: String?
        /// What that list is called. Nil in a log from before there were two kinds.
        var list: String?
        var messages: Int
        /// The numbers of its first and last message in the whole chat.
        var first: Int?
        var last: Int?
        var days: ExportOptions.Days?
        /// How it was made, without the case it is for.
        var options: ExportOptions
    }

    struct Entry: Codable, Equatable, Sendable {
        /// Seconds since 1970.
        var at: TimeInterval
        /// An `Event`, kept as text: a line from a later version is still a line.
        var event: String
        /// The stretch it is about, in milliseconds since 1970.
        var from: Double?
        var to: Double?
        /// Messages iPhone handed over from every chat, and how many were new ones of this chat.
        var found: Int?
        var kept: Int?
        /// Why, or which name.
        var note: String?
        var versions: Versions?
        var file: MadeFile?

        init(_ event: Event, at: Date = Date(), stretch: Stretch? = nil, found: Int? = nil, kept: Int? = nil, note: String? = nil,
             versions: Versions? = nil, file: MadeFile? = nil) {
            (self.at, self.event, from, to) = (at.timeIntervalSince1970, event.rawValue, stretch?.from, stretch?.to)
            (self.found, self.kept, self.note, self.versions, self.file) = (found, kept, note, versions, file)
        }
    }

    let url: URL
    private var stream: FileHandle?
    /// Lines that could not be written yet, because the phone was locked or full.
    private var waiting = Data()

    init(url: URL) { self.url = url }

    var exists: Bool { FileManager.default.fileExists(atPath: url.path) }

    func add(_ entry: Entry) {
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        guard var line = try? encoder.encode(entry) else { return }
        line.append(0x0A)
        waiting.append(line)
        do {
            let stream = try open()
            let end = try stream.seekToEnd()
            do {
                try stream.write(contentsOf: waiting)
                waiting.removeAll()
            } catch {
                try? stream.truncate(atOffset: end)
                throw error
            }
        } catch {
            try? stream?.close()
            stream = nil
        }
    }

    /// Open for as long as the export is: iOS keeps a closed file shut while the phone is locked.
    private func open() throws -> FileHandle {
        if let stream { return stream }
        if !exists {
            FileManager.default.createFile(atPath: url.path, contents: nil, attributes: [.protectionKey: FileProtectionType.completeUnlessOpen])
        }
        let opened = try FileHandle(forUpdating: url)
        // The app may have been stopped halfway through a line.
        let end = try opened.seekToEnd()
        if end > 0 {
            try opened.seek(toOffset: end - 1)
            if try opened.read(upToCount: 1) != Data([0x0A]) { try opened.write(contentsOf: Data([0x0A])) }
        }
        stream = opened
        return opened
    }

    func clear() {
        try? stream?.close()
        stream = nil
        waiting.removeAll()
        try? FileManager.default.removeItem(at: url)
    }

    // MARK: Reading it back

    nonisolated static func entries(_ url: URL) -> [Entry] {
        let decoder = JSONDecoder()
        var entries: [Entry] = []
        try? MessageFile.lines(in: url) { line in
            if let entry = try? decoder.decode(Entry.self, from: line) { entries.append(entry) }
        }
        return entries
    }

    static func versions(shortcut: String?) -> Versions {
        let info = Bundle.main.infoDictionary ?? [:]
        var system = utsname()
        uname(&system)
        let model = withUnsafeBytes(of: &system.machine) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) }
        return Versions(app: info["CFBundleShortVersionString"] as? String ?? "", build: info["CFBundleVersion"] as? String ?? "",
                        system: "\(UIDevice.current.systemName) \(UIDevice.current.systemVersion)", model: model,
                        shortcut: shortcut.flatMap { $0.isEmpty ? nil : String($0.prefix(20)) }, timeZone: TimeZone.current.identifier)
    }

    /// The log as a page of plain text, one line to an entry.
    nonisolated static func text(_ entries: [Entry], zone: TimeZone = .current) -> String {
        let time = Exporter.fixed("yyyy-MM-dd HH:mm:ss xxx", zone: zone), edge = Exporter.fixed("yyyy-MM-dd HH:mm:ss", zone: zone)
        func date(_ ms: Double) -> String { edge.string(from: Date(timeIntervalSince1970: ms / 1000)) }
        var lines = ["How this export was made", "Times are in \(zone.identifier). This log holds no message text.", ""]
        for entry in entries {
            let stretch = entry.from.flatMap { from in entry.to.map { "\(date(from)) to \(date($0))" } } ?? ""
            let note = entry.note ?? ""
            let what: String
            switch Event(rawValue: entry.event) {
            case .began: what = "Started reading the chat \(note)"
            case .run:
                let v = entry.versions
                what = "Shortcut run began. Unbubble \(v?.app ?? "") (\(v?.build ?? "")), \(v?.system ?? "") on \(v?.model ?? "")"
                    + (v?.shortcut.map { ", Shortcut version \($0)" } ?? "") + ", time zone \(v?.timeZone ?? "")"
            case .startsLate: what = "This log starts here. The chat was read, at least in part, by an earlier version of Unbubble that kept no log"
            case .read: what = "Read \(stretch): \(entry.found ?? 0) messages in all chats, \(entry.kept ?? 0) new in this one"
            case .readFiles: what = "Looked for photos and files in \(stretch)"
            case .again: what = "Went back to the newest message, down to \(entry.from.map(date) ?? ""), for a name that was added"
            case .secondLook: what = "Went back for \(entry.found ?? 0) stretches that were skipped or could not be read"
            case .further: what = "Asked to read further back\(note.isEmpty ? "" : ", to \(note)")"
            case .retried: what = "Asked again for \(stretch): \(note)"
            case .gap: what = "Could not read \(stretch), and went on"
            case .skipped: what = "Left out \(stretch): \(note)"
            case .joined: what = "Counted messages filed under another name as this chat's: \(note)"
            case .keptApart: what = "Kept another conversation apart: the person exporting said it is someone else"
            case .picked: what = note.isEmpty ? "The pick of which sender is the person exporting was taken back" : "The person exporting said they are \(note)"
            case .paused: what = "Paused" + (note.isEmpty ? "" : ": \(note)")
            case .finished: what = "Finished reading, with \(entry.kept ?? 0) messages in this chat" + (note.isEmpty ? "" : ". \(note)")
            case .filesStarted: what = "Started looking for photos and files, in \(entry.found ?? 0) stretches"
            case .filesFinished: what = "Stopped looking for photos and files, with \(entry.kept ?? 0) saved"
            case .fileMade:
                let file = entry.file
                what = "Made a file (\(file?.format ?? ""))" + (entry.versions.map { " with Unbubble \($0.app) (\($0.build))" } ?? "") + ": \(file?.messages ?? 0) messages"
                    + (file?.days.map { ", \($0.from) to \($0.to)" } ?? "") + ", \(file?.bytes ?? 0) bytes, SHA-256 \(file?.sha256 ?? "")"
                    + (file?.manifest.map { ". SHA-256 of its \(file?.list ?? Exporter.PackageName.list) \($0)" } ?? "")
            case .detailAdded: what = "The person exporting added a contact detail: \(note)"
            case .detailRemoved: what = "The person exporting took off a contact detail they had added: \(note)"
            case .filesDeleted: what = "Deleted the \(entry.found ?? 0) photos and files that were saved with this chat"
            case nil: what = entry.event
            }
            lines.append("\(time.string(from: Date(timeIntervalSince1970: entry.at)))  \(what)")
        }
        return lines.joined(separator: "\n") + "\n"
    }
}
