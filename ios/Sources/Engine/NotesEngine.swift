import Foundation
import Observation
import SwiftUI
import UIKit
import CryptoKit

/// Exports Notes the way ExportEngine exports a conversation: the app starts a
/// Shortcut, the Shortcut reads what Apple lets only it read and posts it to this
/// iPhone's loopback address, and the app keeps it. Nothing leaves the phone.
///
/// The Shortcut is Unbubble Notes Export 2 (unbubble-publish/notes-shortcut/
/// build-notes-export-2.py), the same Shortcut and request format the Notes and Lect
/// web pages use: one POST per note, newest change first, to /shortcut/notes/v1/note
/// with {title, body, folder, created, modified, total}, then /shortcut/notes/v1/done.
/// Given a second input line it posts to 127.0.0.1:47822, here, instead of the web.
/// A reply with "stop": 1 ends the run at that note.
@Observable
@MainActor
final class NotesEngine {

    enum Phase: Equatable { case idle, opening, reading, paused, finished }

    /// Its own port: the Messages receiver keeps 47821. Fixed in the Shortcut.
    static let port: UInt16 = 47822
    /// Each version has its own name: a second copy under one name stops Shortcuts
    /// running either, and a new name is a fresh Add Shortcut for everyone.
    static let shortcutName = "Unbubble Notes Export 2"
    /// The iCloud link of the signed "Unbubble Notes Export 2": it opens Apple's Add
    /// Shortcut screen. A hosted .shortcut file only downloads to Files.
    static let shortcutLink = URL(string: "https://www.icloud.com/shortcuts/bd708b3860df4a0495001e88e7ff8bea")!
    /// With no note for this long, the run is taken to have stopped.
    static let quietLimit: TimeInterval = 90

    private(set) var phase: Phase = .idle {
        didSet { if phase != oldValue { updateIdleTimer() } }
    }
    private(set) var progress = NotesProgress()
    private(set) var lastDelivery = Date.distantPast
    var errorLine: String?
    /// The Shortcut is on this iPhone: it has answered.
    private(set) var shortcutAdded: Bool {
        didSet { UserDefaults.standard.set(shortcutAdded, forKey: Self.addedKey) }
    }
    /// Apple's Add Shortcut page has been opened (see `ExportEngine`).
    private var pageOpened: Bool {
        didSet { UserDefaults.standard.set(pageOpened, forKey: Self.addedKey + ".opened") }
    }
    /// Shortcuts' Allow Sharing Large Amounts of Data is on: more notes have come through
    /// than iPhone lets a Shortcut read without it. Until then the reader is told.
    private(set) var sharesMany: Bool {
        didSet { UserDefaults.standard.set(sharesMany, forKey: "notesSharesMany") }
    }
    let maker = FileMaker(name: "notes file")
    /// The reader's own choice of folders, kept while they look at the other tab. Every
    /// folder unless they choose.
    var someFolders = false
    var chosen: Set<String> = []
    /// Apple's page comes before the first run, and not again unless the Shortcut is missing.
    var opensPageFirst: Bool { !shortcutAdded && !pageOpened }

    /// One note per request; a very long note can still be tens of megabytes.
    private let receiver = LocalReceiver(port: NotesEngine.port, maxBody: 96 << 20)
    private let run = BackgroundRun()
    /// The notes already stored, by content. A run started again sends every note
    /// again from the newest; the ones already here are recognised and not kept twice.
    private var stored: Set<SHA256Digest> = []
    /// What the run under way has sent, from its first note. Nil once the app has been
    /// closed since: then nobody can say.
    private var sent: Set<SHA256Digest>?
    private var preload: Task<Set<SHA256Digest>, Never>?
    private var watcher: Task<Void, Never>?
    private var restartedAt: Int?
    private var background: UIBackgroundTaskIdentifier = .invalid
    private var cameBack = false
    private var startsOnReturn = false
    private var stream: FileHandle?
    /// How long this app has been on screen with Shortcuts not yet heard from.
    private var opening: TimeInterval = 0

    /// Out of the phone's backups, like the messages export.
    nonisolated static let folder: URL = {
        var url = URL.applicationSupportDirectory.appending(path: "notes", directoryHint: .isDirectory)
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try? url.setResourceValues(values)
        return url
    }()
    private static var notesURL: URL { folder.appending(path: "notes.jsonl") }
    private static var progressURL: URL { folder.appending(path: "progress.json") }
    private static var addedKey: String { "shortcutAdded.\(shortcutName)" }
    nonisolated static let filePrefix = "Unbubble - Notes - "

    var noteCount: Int { progress.kept }
    var hasExport: Bool { noteCount > 0 }
    var countText: String { noteCount == 1 ? "1 note" : "\(noteCount.formatted()) notes" }
    var isBusy: Bool { phase == .opening || phase == .reading || phase == .paused }
    var folderCount: Int { progress.folders.count }
    /// Notes Export 2 reads folder names only, so folders are never split by account.
    var manyAccounts: Bool { NotesFolders.accounts(in: progress.folders.keys).count > 1 }
    /// How far through the Shortcut's list the run has got, 0 to 1, once it has said how long the list is.
    var fraction: Double? {
        guard let total = progress.total, total > 0 else { return nil }
        return min(1, Double(progress.position) / Double(total))
    }

    init() {
        shortcutAdded = UserDefaults.standard.bool(forKey: Self.addedKey)
        pageOpened = UserDefaults.standard.bool(forKey: Self.addedKey + ".opened")
        sharesMany = UserDefaults.standard.bool(forKey: "notesSharesMany")
        if let data = try? Data(contentsOf: Self.progressURL),
           let saved = try? JSONDecoder().decode(NotesProgress.self, from: data) {
            progress = saved
            phase = saved.finished ? .finished : (saved.kept > 0 || !saved.token.isEmpty ? .paused : .idle)
            if !saved.finished { preloadStored() }
        }
        receiver.start { request in await self.handle(request) }
        receiver.allow(token: progress.finished ? "" : progress.token)
        run.onExpired = { [weak self] in self?.runStopped() }
        #if DEBUG
        // UI tests and scripts on the Mac play the Shortcut, or run its Mac copy (the
        // Simulator shares the Mac's loopback address).
        let arguments = ProcessInfo.processInfo.arguments
        if arguments.contains("-ub-clear") {
            clear()
            (shortcutAdded, pageOpened, sharesMany) = (false, false, false)
            UserDefaults.standard.removeObject(forKey: "ub.source")
        }
        if arguments.contains("-ub-notes-added") { shortcutAdded = true }
        if let token = Self.testToken {
            clear()
            progress.token = token
            receiver.allow(token: token)
            sent = []
            phase = .opening
            UserDefaults.standard.set(ExportSource.notes.rawValue, forKey: "ub.source")
            watch()
        }
        if arguments.contains("-ub-write-notes") { writeTestFiles() }
        #endif
    }

    // MARK: Starting

    func addShortcut() async {
        pageOpened = true
        await UIApplication.shared.open(Self.shortcutLink)
    }

    /// The first export needs the Shortcut, and only the reader can add it, so this
    /// opens Apple's add screen and carries on when they come back.
    func start() async {
        guard !opensPageFirst else {
            startsOnReturn = true
            return await addShortcut()
        }
        clear()
        await launch()
    }

    /// Runs the Shortcut again. It starts from the newest note again; the notes
    /// already here are passed over, so only the time is spent twice.
    func resume() async {
        progress.finished = false
        progress.stoppedEarly = false
        progress.position = 0
        // Everything is sent again, and counted again.
        progress.unread = 0
        await launch()
    }

    /// Every run has a token of its own, so one that was replaced ends at its next note.
    private func launch() async {
        progress.token = UUID().uuidString
        #if DEBUG
        if let token = Self.testToken { progress.token = token }
        #endif
        receiver.allow(token: progress.token)
        errorLine = nil
        opening = 0
        sent = []
        phase = .opening
        save()
        receiver.refresh()
        #if DEBUG
        if Self.testToken != nil { return watch() }
        #endif
        run.start(title: "Exporting notes")
        guard let link = Self.runLink(token: progress.token) else { return }
        guard UIApplication.shared.canOpenURL(link) else {
            errorLine = "Shortcuts isn't on this \(deviceName). Install it from the App Store, then try again."
            phase = hasExport ? .paused : .idle
            return
        }
        // iOS only opens another app for one that's on screen.
        if await UIApplication.shared.open(link) == false { phase = .paused }
        watch()
    }

    /// The token, then "local": the second line sends the notes to this iPhone's
    /// loopback address, never to the web. Shortcuts brings the reader back here when
    /// the run ends, however it ends.
    static func runLink(token: String) -> URL? {
        RunReturn.link(shortcut: shortcutName, text: token + "\nlocal", back: "notes", run: token, results: ["success", "cancel", "error"])
    }

    /// Stops reading and keeps what has arrived. A run still going is told to stop
    /// at its next note, by the token no longer matching.
    func finishNow() {
        progress.stoppedEarly = progress.total.map { progress.position < $0 } ?? !progress.doneReceived
        progress.finished = true
        progress.token = ""
        receiver.allow(token: "")
        errorLine = nil
        phase = .finished
        run.finish()
        try? stream?.synchronize()
        save()
    }

    func clear() {
        maker.cancel()
        (someFolders, chosen) = (false, [])
        startsOnReturn = false
        receiver.allow(token: "")
        watcher?.cancel()
        watcher = nil
        run.finish()
        try? stream?.close()
        stream = nil
        for url in [Self.notesURL, Self.progressURL] {
            try? FileManager.default.removeItem(at: url)
        }
        TemporaryFiles.empty(TemporaryFiles.notes)
        stored.removeAll()
        sent = nil
        preload?.cancel()
        preload = nil
        progress = NotesProgress()
        phase = .idle
        restartedAt = nil
        errorLine = nil
    }

    private func updateIdleTimer() {
        IdleTimer.hold("notes", UIApplication.shared.applicationState == .active && (phase == .opening || phase == .reading))
    }

    func sceneChanged(to scene: ScenePhase) {
        switch scene {
        case .background:
            // Shortcuts is on screen while it reads; stay able to answer it.
            cameBack = true
            if isBusy, background == .invalid {
                background = UIApplication.shared.beginBackgroundTask { [weak self] in self?.endBackground() }
            }
        case .active:
            endBackground()
            if cameBack {
                receiver.refresh()
                // Never over an export that is already here.
                if startsOnReturn, phase == .idle { Task { await start() } }
                startsOnReturn = false
            }
            cameBack = false
        default: break
        }
        updateIdleTimer()
    }

    /// Shortcuts came back through the run link: the run is over, whole or not.
    func returned(_ back: RunReturn) {
        guard isBusy, back.run == progress.token, !progress.doneReceived else { return }
        shortcutAdded = back.failure?.kind != .missing
        pageOpened = shortcutAdded
        if back.failure?.kind == .sharingOff { sharesMany = false }
        // The run is over, and so is its background task: the next one gets its own.
        if hasExport { phase = .paused; run.finish() } else { clear() }
        errorLine = switch back.failure?.kind {
        case nil: nil
        case .lost: "Shortcuts lost touch with Unbubble. \(hasExport ? "Resume" : "Start again"), and stay in Shortcuts until it brings you back."
        default: back.failure?.text(shortcut: Self.shortcutName)
        }
        if hasExport { save() }
    }

    private func endBackground() {
        if background != .invalid { UIApplication.shared.endBackgroundTask(background) }
        background = .invalid
    }

    /// iOS ended the background task, or the reader stopped the run from iOS's own progress
    /// view. With the app on screen nothing is lost. Otherwise iOS is about to stop this app
    /// too, so the run is told to end at its next note instead of failing on it.
    private func runStopped() {
        guard phase == .reading || phase == .opening, UIApplication.shared.applicationState != .active else { return }
        run.finish()
        receiver.allow(token: "")
        progress.token = ""
        phase = .paused
        save()
    }

    /// A run iOS ended leaves nothing to start it again, so this screen does, once
    /// per stopping point.
    private func watch() {
        guard watcher == nil else { return }
        watcher = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(5))
                guard let self, !Task.isCancelled else { return }
                await self.look(after: 5)
            }
        }
    }

    private func look(after seconds: TimeInterval) async {
        let isOnScreen = UIApplication.shared.applicationState == .active
        switch phase {
        case .opening:
            if isOnScreen { opening += seconds }
            if opening > Self.quietLimit { phase = .paused } else { run.tick() }
        case .reading:
            run.tick()
            guard -lastDelivery.timeIntervalSinceNow > Self.quietLimit else { return }
            phase = .paused
            save()
            if isOnScreen, restartedAt != noteCount {
                restartedAt = noteCount
                await resume()
            }
        case .paused:
            // The run may still come back, and this app has to be there when it does.
            if !progress.token.isEmpty, -lastDelivery.timeIntervalSinceNow < 360 { run.tick() }
        case .idle, .finished:
            break
        }
    }

    // MARK: Requests from the Shortcut

    nonisolated private func handle(_ request: LocalReceiver.Request) async -> Data {
        await receive(request)
    }

    private static let stop: [String: Any] = ["ok": false, "stop": 1]

    private func receive(_ request: LocalReceiver.Request) async -> Data {
        let path = request.path
        guard request.token == progress.token, !progress.token.isEmpty, !progress.finished else {
            // Not this export, or one the reader has finished: nothing is kept, and
            // the run ends at this note.
            return Self.json(Self.stop)
        }
        lastDelivery = Date()
        // Only now is it known that the Shortcut is there.
        if !shortcutAdded { shortcutAdded = true }
        watch()
        let body = (try? JSONSerialization.jsonObject(with: request.body)) as? [String: Any] ?? [:]
        if path.hasSuffix("/shortcut/notes/v1/note") { return await note(body, token: progress.token) }
        if path.hasSuffix("/shortcut/notes/v1/done") {
            progress.doneReceived = true
            dropOldCopies()
            finishNow()
            return Self.json(["ok": true, "received": noteCount])
        }
        return Self.json(["ok": false, "error": "Unknown request."])
    }

    private func note(_ body: [String: Any], token: String) async -> Data {
        await loadStored()
        // The reader may have finished or cleared this export while the file loaded.
        guard token == progress.token, !progress.finished else { return Self.json(Self.stop) }
        phase = .reading
        progress.position += 1
        if progress.position > 10, !sharesMany { sharesMany = true }
        if let total = Int("\(body["total"] ?? "")".trimmingCharacters(in: .whitespaces)), total > 0 {
            progress.total = max(total, progress.position)
        }
        if let note = Self.note(from: body) {
            guard keep(note) else {
                // No room for this one, or for any after it: the run ends here, and one
                // started again sends it again.
                errorLine = "This \(deviceName) couldn't save the last note. Free some space, then run it again."
                receiver.allow(token: "")
                progress.token = ""
                phase = .paused
                run.finish()
                save()
                return Self.json(Self.stop)
            }
        } else {
            progress.unread += 1
        }
        run.report(fraction: fraction ?? 0, title: "Exporting notes", subtitle: "\(noteCount.formatted()) notes")
        save()
        return Self.json(["ok": true])
    }

    /// A note as Notes Export 2 posts it: title, body, folder, and ISO 8601 created
    /// and modified dates. Nil for a request with nothing in it.
    nonisolated static func note(from body: [String: Any]) -> ExportedNote? {
        func text(_ key: String) -> String {
            guard let value = body[key], !(value is NSNull) else { return "" }
            return value as? String ?? "\(value)"
        }
        let title = text("title"), content = text("body").replacingOccurrences(of: "\r\n", with: "\n")
        guard !title.isEmpty || !content.isEmpty else { return nil }
        let createdStamp = text("created").trimmingCharacters(in: .whitespaces)
        let modifiedStamp = text("modified").trimmingCharacters(in: .whitespaces)
        let modified = date(modifiedStamp)?.timeIntervalSince1970
        // Notes always has a creation date; if one ever fails to read, the note is
        // kept under its last change rather than lost.
        let created = date(createdStamp)?.timeIntervalSince1970 ?? modified ?? 0
        return ExportedNote(title: title, text: content, folder: text("folder").trimmingCharacters(in: .whitespacesAndNewlines),
                            account: "", created: created, createdStamp: createdStamp,
                            modified: modified, modifiedStamp: modifiedStamp, pinned: false)
    }

    /// False when it could not be written.
    private func keep(_ note: ExportedNote) -> Bool {
        let key = Self.key(note)
        sent?.insert(key)
        guard !stored.contains(key), var line = try? JSONEncoder().encode(note) else { return true }
        line.append(0x0A)
        openStream()
        guard let stream, let end = try? stream.seekToEnd() else { return false }
        do { try stream.write(contentsOf: line) } catch {
            // Half a line would take the next note with it.
            try? stream.truncate(atOffset: end)
            try? stream.close()
            self.stream = nil
            return false
        }
        stored.insert(key)
        progress.add(note)
        return true
    }

    /// A note edited or moved while a run was stopped came through both ways. Once a run
    /// has sent every note, what it didn't send is an old copy, or a note deleted since.
    private func dropOldCopies() {
        guard let sent, !sent.isEmpty, !stored.isSubset(of: sent) else { return }
        try? stream?.close()
        stream = nil
        let url = Self.notesURL, fresh = url.appendingPathExtension("new")
        let decoder = JSONDecoder()
        var counts = NotesProgress()
        do {
            FileManager.default.createFile(atPath: fresh.path, contents: nil, attributes: [.protectionKey: FileProtectionType.completeUnlessOpen])
            let file = try FileHandle(forWritingTo: fresh)
            defer { try? file.close() }
            try MessageFile.lines(in: url) { line in
                guard let note = try? decoder.decode(ExportedNote.self, from: line), sent.contains(Self.key(note)) else { return }
                try file.write(contentsOf: line + [0x0A])
                counts.add(note)
            }
            _ = try FileManager.default.replaceItemAt(url, withItemAt: fresh)
        } catch {
            try? FileManager.default.removeItem(at: fresh)
            return
        }
        stored = sent
        progress.recount(from: counts)
    }

    nonisolated static func key(_ note: ExportedNote) -> SHA256Digest {
        SHA256.hash(data: Data("\(note.createdStamp)\u{1F}\(note.title)\u{1F}\(note.folderKey)\u{1F}\(note.text)".utf8))
    }

    private func openStream() {
        guard stream == nil else { return }
        let path = Self.notesURL.path
        if !FileManager.default.fileExists(atPath: path) {
            FileManager.default.createFile(atPath: path, contents: nil, attributes: [.protectionKey: FileProtectionType.completeUnlessOpen])
        }
        stream = try? FileHandle(forUpdating: Self.notesURL)
        // A line cut short when the app was stopped is ended, so the next one stands alone.
        guard let stream, let end = try? stream.seekToEnd(), end > 0 else { return }
        try? stream.seek(toOffset: end - 1)
        if (try? stream.read(upToCount: 1))?.first != 0x0A { try? stream.write(contentsOf: Data([0x0A])) }
    }

    /// After a restart of the app, what is already on disk still counts.
    private func preloadStored() {
        guard preload == nil else { return }
        let url = Self.notesURL
        preload = Task.detached(priority: .userInitiated) {
            var keys: Set<SHA256Digest> = []
            let decoder = JSONDecoder()
            try? MessageFile.lines(in: url) { line in
                if let note = try? decoder.decode(ExportedNote.self, from: line) { keys.insert(NotesEngine.key(note)) }
            }
            return keys
        }
    }

    private func loadStored() async {
        guard stored.isEmpty else { return }
        if preload == nil, FileManager.default.fileExists(atPath: Self.notesURL.path) {
            try? stream?.synchronize()
            preloadStored()
        }
        guard let preload else { return }
        let keys = await preload.value
        self.preload = nil
        if stored.isEmpty { stored = keys } else { stored.formUnion(keys) }
    }

    // MARK: Files

    private func save() {
        if let data = try? JSONEncoder().encode(progress) {
            try? data.write(to: Self.progressURL, options: [.atomic, .completeFileProtectionUnlessOpen])
        }
    }

    func recordSource() -> NotesRecord.Source {
        try? stream?.synchronize()
        return NotesRecord.Source(notesURL: Self.notesURL, total: progress.stoppedEarly || progress.doneReceived ? nil : progress.total, unread: progress.unread)
    }

    /// The finished export, read from disk off the main thread.
    func record() async throws -> NotesRecord {
        let source = recordSource()
        return try await Task.detached(priority: .userInitiated) { try NotesRecord.load(source) }.value
    }

    #if DEBUG
    /// `-ub-notes-token x`: a test plays the Shortcut itself, under a token it chose.
    private static let testToken: String? = {
        let arguments = ProcessInfo.processInfo.arguments
        guard let index = arguments.firstIndex(of: "-ub-notes-token"), index + 1 < arguments.count else { return nil }
        return arguments[index + 1]
    }()

    private func writeTestFiles() {
        Task {
            guard let record = try? await record() else { return }
            let target = URL.documentsDirectory.appending(path: "test-notes", directoryHint: .isDirectory)
            try? FileManager.default.removeItem(at: target)
            try? FileManager.default.createDirectory(at: target, withIntermediateDirectories: true)
            let made = await Task.detached { () -> [URL] in
                [try? NotesExporter.csv(record), try? NotesExporter.markdown(record), try? NotesExporter.pdf(record) { _ in }].compactMap { $0 }
            }.value
            for url in made {
                try? FileManager.default.copyItem(at: url, to: target.appending(path: url.lastPathComponent))
            }
            try? Data("\(made.count) \(record.notes.count)".utf8).write(to: target.appending(path: "done"))
        }
    }
    #endif

    // MARK: Helpers

    nonisolated(unsafe) private static let isoFormatter = ISO8601DateFormatter()
    nonisolated(unsafe) private static let isoFractional: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter
    }()

    nonisolated static func date(_ value: String?) -> Date? {
        guard let value, !value.isEmpty else { return nil }
        return isoFormatter.date(from: value) ?? isoFractional.date(from: value)
    }

    private static func json(_ value: [String: Any]) -> Data {
        (try? JSONSerialization.data(withJSONObject: value)) ?? Data("{}".utf8)
    }
}
