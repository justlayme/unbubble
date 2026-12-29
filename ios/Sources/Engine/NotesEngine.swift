import Foundation
import Observation
import SwiftUI
import UIKit
import CryptoKit

/// Exports Notes the way ExportEngine exports a conversation: the app starts a
/// Shortcut, the Shortcut reads what Apple lets only it read and posts it to this
/// iPhone's loopback address, and the app keeps it. Nothing leaves the phone.
///
/// The Shortcut is Unbubble Notes Export 3 (Shortcut/build-notes-export-3.py). It asks this
/// app for a page at a time, /shortcut/notes/v3/next, and gets the days and the number of
/// notes to look for (`NotesPlan`); it posts each note to /note with {title, body, folder,
/// created, modified}, then /page with how many there were. A reply with "stop": 1 ends the
/// run. A page that ends the run instead brings the reader back here, and the app starts the
/// Shortcut again with a smaller one, around the note that did it.
@Observable
@MainActor
final class NotesEngine {

    enum Phase: Equatable { case idle, opening, reading, paused, finished }

    /// Its own port: the Messages receiver keeps 47821. Fixed in the Shortcut.
    static let port: UInt16 = 47822
    /// Each version has its own name: a second copy under one name stops Shortcuts
    /// running either, and a new name is a fresh Add Shortcut for everyone.
    static let shortcutName = "Unbubble Notes Export 3"
    /// The iCloud link of the signed "Unbubble Notes Export 3": it opens Apple's Add
    /// Shortcut screen. A hosted .shortcut file only downloads to Files.
    static let shortcutLink = URL(string: "https://www.icloud.com/shortcuts/2dcae0fcd2d24c58a76951e3a9f20421")!
    /// With no note for this long, the run is taken to have stopped.
    static let quietLimit: TimeInterval = 90
    /// After a pause this long, notes already read are looked at again before the end.
    static let longPause: TimeInterval = 600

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
    let maker = FileMaker(name: "notes file", in: { TemporaryFiles.notes })
    /// The reader's own choice of folders, kept while they look at the other tab. Every
    /// folder unless they choose.
    var someFolders = false
    var chosen: Set<String> = []
    /// Apple's page comes before the first run, and not again unless the Shortcut is missing.
    var opensPageFirst: Bool { !shortcutAdded && !pageOpened }

    /// One note per request; a very long note can still be tens of megabytes.
    private let receiver = LocalReceiver(port: NotesEngine.port, maxBody: 96 << 20)
    private let run = BackgroundRun()
    /// The notes already stored, by content. Pages overlap, and one asked for again sends
    /// its notes again; the ones already here are recognised and not kept twice.
    /// With each, the second it was made in.
    private var stored: [SHA256Digest: Int] = [:]
    /// What the page under way has sent, from its first note. Nil once the app has been closed
    /// since: then nobody can say.
    private var inPage: Set<SHA256Digest>?
    /// The seconds its notes with nothing in them were made in.
    private var unreadInPage: [Int] = []
    private var preload: Task<[SHA256Digest: Int], Never>?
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
    /// The Shortcut reads folder names only, so folders are never split by account.
    var manyAccounts: Bool { NotesFolders.accounts(in: progress.folders.keys).count > 1 }
    /// The notes made since this day are here, or in a gap. Nil when that can't be said of any day.
    var reachedBack: Date? {
        guard hasExport, let second = progress.plan?.reached else { return nil }
        return Date(timeIntervalSince1970: TimeInterval(second))
    }
    /// Paused before 1.3.3: another Shortcut reads the notes now, from the newest.
    var startsOver: Bool { hasExport && progress.plan == nil }
    /// A note ended the run, and the runs now are to get around it.
    var isAroundANote: Bool { progress.plan?.isAroundANote ?? false }
    var gaps: [NotesPlan.Gap] { progress.plan?.gaps ?? [] }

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
            progress.plan = NotesPlan()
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

    /// Runs the Shortcut again, from the page it had got to.
    func resume() async {
        // An export begun before an update has another Shortcut's notes, and this one is still to be added.
        guard !opensPageFirst else {
            startsOnReturn = true
            return await addShortcut()
        }
        progress.finished = false
        progress.stoppedEarly = false
        progress.position = 0
        // Worked out first: reading progress while its plan is being changed ends the app.
        let isLongPause = -(progress.heardAt ?? .distantPast).timeIntervalSinceNow > Self.longPause
        progress.plan?.resume(afterLongPause: isLongPause)
        progress.page = nil
        await launch()
    }

    /// Straight after a page that ended the run. iOS only opens another app for one that is
    /// on screen, and this one is only just coming back to it.
    private func runAgain() async {
        let token = progress.token
        for _ in 0..<40 where UIApplication.shared.applicationState != .active { try? await Task.sleep(for: .milliseconds(250)) }
        guard phase == .opening, progress.token == token else { return }
        progress.position = 0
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
        if progress.plan == nil {
            // Everything is read from the start, and counted from the start.
            (progress.plan, progress.unread, progress.unreadMade, progress.total) = (NotesPlan(), 0, nil, nil)
            if hasExport { progress.isRestarted = true }
        }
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
        if await UIApplication.shared.open(link) == false { phase = .paused }
        watch()
    }

    /// The token of the run is all the Shortcut is given. Shortcuts brings the reader back here when
    /// the run ends, however it ends.
    static func runLink(token: String) -> URL? {
        RunReturn.link(shortcut: shortcutName, text: token, back: "notes", run: token, results: ["success", "cancel", "error"])
    }

    /// Stops reading and keeps what has arrived. A run still going is told to stop
    /// at its next note, by the token no longer matching.
    func finishNow() {
        progress.stoppedEarly = !progress.doneReceived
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
        (inPage, unreadInPage) = (nil, [])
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
                if startsOnReturn, phase == .paused { Task { await resume() } }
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
        if back.failure?.kind == .other, let page = progress.page {
            // Nothing of the page came: Notes stopped on it. Otherwise something else did.
            if page.isEmpty { progress.plan?.failed() } else { progress.plan?.interrupted() }
            progress.page = nil
            if progress.plan?.isStuck == false {
                (phase, opening, errorLine) = (.opening, 0, nil)
                save()
                Task { await runAgain() }
                return
            }
        }
        // The run is over, and so is its background task: the next one gets its own.
        // A plan that got nowhere is kept too: asked again, it can say what it gave up on.
        let isKept = hasExport || progress.plan?.isStuck == true
        if isKept { phase = .paused; run.finish() } else { clear() }
        errorLine = switch back.failure?.kind {
        case nil: nil
        case .lost: "Shortcuts lost touch with Unbubble. \(hasExport ? "Resume" : "Start again"), and stay in Shortcuts until it brings you back."
        default: back.failure?.text(shortcut: Self.shortcutName)
        }
        if isKept { save() }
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

    func receive(_ request: LocalReceiver.Request) async -> Data {
        let path = request.path
        guard request.token == progress.token, !progress.token.isEmpty, !progress.finished else {
            // Not this export, or one the reader has finished: nothing is kept, and
            // the run ends at this note.
            return Self.json(Self.stop)
        }
        lastDelivery = Date()
        progress.heardAt = lastDelivery
        // Only now is it known that the Shortcut is there.
        if !shortcutAdded { shortcutAdded = true }
        watch()
        let body = (try? JSONSerialization.jsonObject(with: request.body)) as? [String: Any] ?? [:]
        if path.hasSuffix("/shortcut/notes/v3/next") { return nextPage() }
        if path.hasSuffix("/shortcut/notes/v3/note") { return await note(body, token: progress.token) }
        if path.hasSuffix("/shortcut/notes/v3/page") {
            // An empty page is the first to ask for these when the app was closed before it.
            let token = progress.token
            await loadStored()
            guard token == progress.token, !progress.finished else { return Self.json(Self.stop) }
            guard let made = progress.page else { return Self.json(["ok": true]) }
            let count = Int("\(body["count"] ?? "")".trimmingCharacters(in: .whitespaces)) ?? made.count
            if let days = progress.plan?.arrived(made, count: count), inPage != nil {
                dropOldCopies(in: days)
                progress.settleUnread(in: days, inPage: unreadInPage)
            }
            (inPage, unreadInPage) = (nil, [])
            progress.page = nil
            if progress.plan?.isStuck == true { return giveUp() }
            save()
            return Self.json(["ok": true])
        }
        return Self.json(["ok": false, "error": "Unknown request."])
    }

    /// The Shortcut doesn't answer what it is asked, so what it sends can't be relied on to
    /// be every note.
    private func giveUp() -> Data {
        errorLine = "Shortcuts didn't send the notes Unbubble asked for. \(hasExport ? "What arrived is saved. " : "")Restart this \(deviceName), then try again."
        receiver.allow(token: "")
        progress.token = ""
        phase = .paused
        run.finish()
        save()
        return Self.json(Self.stop)
    }

    /// What to look for next, or the end of the run.
    private func nextPage() -> Data {
        guard let page = progress.plan?.next else {
            progress.doneReceived = true
            finishNow()
            return Self.json(["ok": true, "stop": 1])
        }
        progress.page = []
        (inPage, unreadInPage) = ([], [])
        phase = .reading
        save()
        func day(_ second: Int) -> String { Self.isoFormatter.string(from: Date(timeIntervalSince1970: TimeInterval(second))) }
        return Self.json(["ok": true, "stop": 0, "from": day(page.from), "to": day(page.to),
                          "order": page.newestFirst ? "new" : "old", "limit": page.limit])
    }

    private func note(_ body: [String: Any], token: String) async -> Data {
        await loadStored()
        // The reader may have finished or cleared this export while the file loaded.
        guard token == progress.token, !progress.finished else { return Self.json(Self.stop) }
        phase = .reading
        progress.position += 1
        if progress.position > 10, !sharesMany { sharesMany = true }
        let made = Self.date((body["created"] as? String)?.trimmingCharacters(in: .whitespaces)).map { Int($0.timeIntervalSince1970.rounded(.down)) }
        if let made { progress.page?.append(made) }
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
            unreadInPage.append(made ?? NotesProgress.noDay)
            progress.addUnread(made ?? NotesProgress.noDay, inPage: unreadInPage)
        }
        run.report(fraction: 0, title: "Exporting notes", subtitle: "\(noteCount.formatted()) notes")
        save()
        return Self.json(["ok": true, "stop": 0])
    }

    /// A note as the Shortcut posts it: title, body or text, folder, and ISO 8601 created
    /// and modified dates. Nil for a request with nothing in it.
    nonisolated static func note(from body: [String: Any]) -> ExportedNote? {
        func text(_ key: String) -> String {
            guard let value = body[key], !(value is NSNull) else { return "" }
            return value as? String ?? "\(value)"
        }
        // The note's text goes by one name on some versions of iOS and by another on others.
        let title = text("title"), content = (text("body").isEmpty ? text("text") : text("body")).replacingOccurrences(of: "\r\n", with: "\n")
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
        inPage?.insert(key)
        guard stored[key] == nil, var line = try? JSONEncoder().encode(note) else { return true }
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
        stored[key] = Self.second(note)
        progress.add(note)
        return true
    }

    /// A note edited or moved between two times it was sent came through both ways, and only
    /// the last is the note. `days` are the seconds the page covers from end to end.
    private func dropOldCopies(in days: ClosedRange<Int>) {
        guard let inPage else { return }
        let old = Set(stored.filter { days.contains($0.value) && !inPage.contains($0.key) }.keys)
        guard !old.isEmpty else { return }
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
                guard let note = try? decoder.decode(ExportedNote.self, from: line), !old.contains(Self.key(note)) else { return }
                try file.write(contentsOf: line + [0x0A])
                counts.add(note)
            }
            _ = try FileManager.default.replaceItemAt(url, withItemAt: fresh)
        } catch {
            try? FileManager.default.removeItem(at: fresh)
            return
        }
        for key in old { stored[key] = nil }
        progress.recount(from: counts)
    }

    nonisolated static func second(_ note: ExportedNote) -> Int { Int(note.created.rounded(.down)) }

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
            var keys: [SHA256Digest: Int] = [:]
            let decoder = JSONDecoder()
            try? MessageFile.lines(in: url) { line in
                if let note = try? decoder.decode(ExportedNote.self, from: line) { keys[NotesEngine.key(note)] = NotesEngine.second(note) }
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
        // Cleared while the file loaded: these notes are gone. Or another request has put them in.
        guard self.preload == preload else { return }
        self.preload = nil
        stored.merge(keys) { here, _ in here }
    }

    // MARK: Files

    private func save() {
        if let data = try? JSONEncoder().encode(progress) {
            try? data.write(to: Self.progressURL, options: [.atomic, .completeFileProtectionUnlessOpen])
        }
    }

    func recordSource() -> NotesRecord.Source {
        try? stream?.synchronize()
        return NotesRecord.Source(notesURL: Self.notesURL, gaps: gaps, unread: progress.unread, stopped: progress.stoppedText)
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

/// Notes that came with nothing in them have only the second they were made in to know them by.
/// Notes brought over together can share one, so each second is in `unreadMade` as many times as
/// it had such notes.
extension NotesProgress {
    /// Where a note without a day is counted: no page covers it.
    static let noDay = Int.min

    /// Pages overlap, and one that was cut off is sent again: a second has as many as the page
    /// that sent the most of them. `inPage` are those of the page under way, this one included.
    mutating func addUnread(_ second: Int, inPage: [Int]) {
        let known = unreadMade ?? []
        guard inPage.count(where: { $0 == second }) > known.count(where: { $0 == second }) else { return }
        unreadMade = known + [second]
        unread += 1
    }

    /// The page came whole. In the seconds it covers from end to end, what it sent is all there
    /// is: a note that came empty before and has its words now is no longer missing.
    mutating func settleUnread(in days: ClosedRange<Int>, inPage: [Int]) {
        let known = unreadMade ?? [], settled = known.filter { !days.contains($0) } + inPage.filter(days.contains)
        guard settled != known else { return }
        unread += settled.count - known.count
        unreadMade = settled
    }
}
