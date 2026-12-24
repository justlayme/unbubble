import Foundation
import Observation
import SwiftUI
import UIKit
import CryptoKit

/// Runs an export: starts the Shortcut, steers it window by window, keeps the
/// chosen chat and drops everything else on arrival. The Shortcut stays a plain
/// loop; all the tuning is here.
@Observable
@MainActor
final class ExportEngine {

    enum Phase: Equatable { case idle, opening, reading, paused, finished }

    private enum Window {
        /// A Find's time grows faster than its size: about 15 ms a message at
        /// 100-150, 20 ms at 250 and 30 ms at 400 (511 reads on three iPhones,
        /// 2026-11-03/04). 180 reads about a sixth faster than 300 did.
        static let aim = 180.0
        static let full = 450
        /// iOS never hands back more than about this many from one Find.
        static let ceiling = 500
        static let minMs = 20.0 * 60 * 1000
        /// A read whose columns do not line up (a column with more or fewer items than
        /// messages) is read again in thirds, below minMs if need be, down to a second:
        /// one message alone always lines up. Passing it over at minMs lost every window
        /// of more than one message on an iPhone on iOS 26.3 (Grey Mirror, 2026-11-05).
        static let splitMinMs = 1000.0
        static let splitRegrow = 8.0
        static let maxMs = 60.0 * 864e5
        /// With nothing on the phone at all, each read covers twice the last, up to a year,
        /// down to the first iPhone. Stopping after a year of silence lost everything before
        /// it: 6 of 327 phones have a gap of 330 to 362 days, and longer ones could not be
        /// seen (2026-12-13).
        static let emptyMaxMs = 365.0 * 864e5
        static let floorMs = 1_167_609_600_000.0 // 2007
        static let hopCeiling = 4000
        static let hopFloor = 800
        /// The Shortcut's loop ends after 400 passes, so a run hands over first.
        static let passes = 350
        static let fileBytes = 200 << 20
        static let fileWindows = 150
        static let fileTries = 2
        /// How much smaller each try at a window that ended a run is.
        static let retreat = 6.0
    }

    /// How long a run may say nothing before it is taken for stopped. Its first read can
    /// wait on a permission prompt: Grey Mirror's imports reached theirs up to 368 s after
    /// they began, and starting a new run at 90 s only met the same prompt again
    /// (2026-11-10).
    static let quietLimit: TimeInterval = 90
    static let firstReadLimit: TimeInterval = 360
    /// After this long in silence the app starts the run again by itself. Most silences of
    /// over 90 s in the middle of a run are a slow read or a video coming down from iCloud,
    /// and 60 of 71 such runs delivered within six minutes (2026-12-13).
    static let restartLimit: TimeInterval = 360
    /// The same for a stretch that has already ended a run: it was asked for in small pieces.
    static let slowRestartLimit: TimeInterval = 120
    /// A run no one answers is given up after this long, and iOS ends its background task.
    static let openingLimit: TimeInterval = 600
    /// Runs this app starts again by itself before it waits for the reader.
    static let mostRestarts = 8
    /// Unbubble Export 5 (Shortcut/build-export-5.py, 2026-11-13): Recent chats lists
    /// the chats from recent messages (see recentChats) instead of an unfiltered Find
    /// Conversation, which failed the moment Recent chats was tapped on a phone with a
    /// long chat history (owner, 2026-11-12). Export 4 (2026-11-08) made a restart never
    /// ask which chat. Each version has its own name: a second copy under one name stops
    /// Shortcuts running either, and a new name is a fresh Add Shortcut for everyone.
    static let shortcutName = "Unbubble Export 5"
    /// A campaign link (provider token + `ct`), so App Store Analytics counts the
    /// installs Unbubble's finished screen sends to The Grey Mirror.
    static let greyMirrorLink = URL(string: "https://apps.apple.com/app/apple-store/id6799236359?pt=129228956&ct=unbubble-finished&mt=8")!
    /// Textimony, by the same people, for an export that is headed to court.
    static let textimonyAppID = "6795808979"
    static let textimonyStoreLink = URL(string: "https://apps.apple.com/app/id6795808979")!
    static let textimonySite = URL(string: "https://textimony.io")!
    /// Redirects to the App Store listing once Textimony is live there, else its homepage.
    static let textimonyLink = URL(string: "https://textimony.io/ios")!
    /// Lect: App Store page once live, the free web app until then.
    static let lectLink = URL(string: "https://unbubble.my/AI/ios")!
    /// The iCloud link of the signed "Unbubble Export 5" Shortcut: it opens Apple's
    /// Add Shortcut screen straight away. A hosted .shortcut file only downloads to Files.
    static let shortcutLink = URL(string: "https://www.icloud.com/shortcuts/79bb3aad7c0d4dcc9445ef6b76145375")!

    private(set) var phase: Phase = .idle {
        didSet { if phase != oldValue { updateIdleTimer() } }
    }
    private(set) var progress = ExportProgress()
    private(set) var lastDelivery = Date.distantPast
    var errorLine: String?
    /// The Shortcut is on this iPhone: it has answered.
    private(set) var shortcutAdded: Bool {
        didSet { UserDefaults.standard.set(shortcutAdded, forKey: Self.addedKey) }
    }
    /// Apple's Add Shortcut page has been opened. Whether the reader tapped Add shows in the
    /// next run, which comes straight back if there is nothing to run.
    private var pageOpened: Bool {
        didSet { UserDefaults.standard.set(pageOpened, forKey: Self.addedKey + ".opened") }
    }

    private let receiver = LocalReceiver()
    private let run = BackgroundRun()
    /// How many of each message are stored, by content. A window can repeat a
    /// message from the one before; two messages alike inside one window really
    /// were sent twice, and both stay.
    private var stored: [SHA256Digest: Int] = [:]
    /// The stored keys of a read that was under way when the app last quit, read off
    /// the main thread at launch: a long chat's file can take seconds to go through.
    private var preload: Task<[SHA256Digest: Int], Never>?
    private var watcher: Task<Void, Never>?
    private var restarts = 0
    private var startedAt = Date.distantPast
    /// The app took a silent run for stopped; it may still be going, so it is left a while.
    private var isQuiet = false
    /// How long the app has been on screen with Shortcuts not yet heard from.
    private var opening: TimeInterval = 0
    /// Which export this is, for work that outlives the one it began with.
    private var export = UUID()
    /// Since when nothing has come from a run that was started: iPhone may be asking the
    /// reader, or the Shortcut may not be there.
    private(set) var waitingSince: Date?
    /// What went past in the other chats, for as long as the app is open.
    private var others = OtherChats()
    /// Another name this chat seems to be under as well. The reader says whether it is.
    private(set) var question: OtherChats.Match?
    /// Offered on the finished screen when next to nothing came through.
    private(set) var lookalikes: [OtherChats.Match] = []
    /// The reader wants the read to go on past the start of the chat.
    var keepsGoing = false
    /// Files saved from this chat, whichever run brought them, by the second they were sent.
    private var files: [Int: [SavedAttachment]] = [:]
    private(set) var savedFiles = 0
    /// What the last look for photos and files came to, when there is something to say.
    private(set) var filesNote: String?
    let maker = FileMaker(name: "messages file")
    /// The reader's own dates for the files, kept while they look at the other tab.
    var someDates = false
    var fromDate = Date()
    var toDate = Date()
    /// The name still owed its newest messages, when the read was stopped before that.
    var owedName: String? { progress.finished && progress.againMs != nil ? progress.also.last : nil }
    /// Apple's page comes before the first run, and not again unless the Shortcut is missing.
    var opensPageFirst: Bool { !shortcutAdded && !pageOpened }
    private var relaunches = false
    private var reviewing: Task<Void, Never>?
    private var background: UIBackgroundTaskIdentifier = .invalid
    private var cameBack = false
    private var startsOnReturn = false
    private var stream: FileHandle?
    /// Out of the phone's backups: an export is the reader's until they share it.
    nonisolated static let folder: URL = {
        var url = URL.applicationSupportDirectory.appending(path: "export", directoryHint: .isDirectory)
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try? url.setResourceValues(values)
        return url
    }()
    private static var recordsURL: URL { folder.appending(path: "messages.jsonl") }
    private static var savedFilesURL: URL { folder.appending(path: "attachments.jsonl") }
    @ObservationIgnored private var store = ProgressStore(folder: ExportEngine.folder)
    nonisolated static var attachmentsFolder: URL { folder.appending(path: "attachments", directoryHint: .isDirectory) }

    var sides: Sides { progress.sides }
    var oneSided: OneSided? {
        OneSided(mine: mine, theirs: theirs, unknown: unknown, oneName: sides.oneName, knowsReader: progress.knowsReader, quotes: progress.quotes)
    }
    /// The two senders to choose between when nothing says which is the reader.
    var whoToAsk: [(label: String, name: String)] {
        sides.toAsk.map { ($0, (progress.shown[$0] ?? $0).trimmingCharacters(in: .whitespacesAndNewlines)) }
    }
    /// Where the phone's history stops short, when this chat runs into it, and how many of
    /// the chat's messages show a photo or file. Worked out once a read is over.
    private(set) var historyEdge: Date?
    private(set) var attachmentsShown = 0
    /// A finished look came back well short of the messages that show a photo or file. In 19
    /// real exports half of those messages got none; what is only in iCloud is one reason
    /// (review, 2026-12-09: 11 files from a long chat), stickers and app cards another.
    var hasFilesMissing: Bool {
        guard let pass = progress.files, pass.isDone, savedFiles > 0 else { return false }
        let missing = attachmentsShown - savedFiles
        return missing >= 5 && missing * 5 >= attachmentsShown
    }
    var messageCount: Int { progress.labels.values.reduce(0, +) }
    var mine: Int { count(of: .me) }
    var theirs: Int { count(of: .them) }
    var unknown: Int { count(of: .unknown) }
    var busiestDay: Int { progress.days.values.max() ?? 0 }
    var activeDays: Int { progress.days.count }
    var hasExport: Bool { messageCount > 0 }
    var countText: String { messageCount == 1 ? "1 message" : "\(messageCount.formatted()) messages" }
    var reachedBack: Date? { progress.endMs > 0 && progress.read > 0 ? Date(timeIntervalSince1970: progress.endMs / 1000) : nil }
    var isFetchingFiles: Bool { progress.files.map { !$0.isDone && !$0.stoppedEarly } ?? false }
    /// How long before the chat's oldest message the read has gone without another, once
    /// that is a year and as long as the chat itself. It may be all there is; four of 179
    /// real chats went silent for two or three years and picked up again, so the reader
    /// decides, not the app.
    var quietBefore: TimeInterval? {
        guard phase == .reading, !keepsGoing, progress.stopMs == nil, let oldest = progress.oldest, let newest = progress.newest else { return nil }
        let quiet = oldest - progress.endMs / 1000
        return quiet >= max(365 * 86_400, newest - oldest) ? quiet : nil
    }

    private func count(of side: Sides.Side) -> Int {
        let sides = sides
        return progress.labels.reduce(0) { $0 + (sides.side(of: $1.key) == side ? $1.value : 0) }
    }

    init() {
        shortcutAdded = UserDefaults.standard.bool(forKey: Self.addedKey)
        pageOpened = UserDefaults.standard.bool(forKey: Self.addedKey + ".opened")
        TemporaryFiles.sweep()
        if let saved = store.load() {
            progress = saved
            phase = saved.finished && !isFetchingFiles ? .finished : (saved.read > 0 ? .paused : .idle)
            if !saved.finished { preloadStored() }
            if phase == .finished { reviewing = Task { await review() } }
        }
        receiver.onActivity = { [weak self] in Task { @MainActor in self?.lastDelivery = Date() } }
        receiver.start { request in await self.handle(request) }
        receiver.allow(token: progress.token)
        loadFiles()
        run.onExpired = { [weak self] in self?.runStopped() }
        #if DEBUG
        // Drives the receiver with no Shortcut behind it: scripted requests in
        // the Simulator, which shares this Mac's loopback address.
        let arguments = ProcessInfo.processInfo.arguments
        // UI tests: start from nothing, with or without the Shortcut added.
        if arguments.contains("-ub-clear") {
            clear()
            (shortcutAdded, pageOpened) = (false, false)
        }
        if arguments.contains("-ub-added") { shortcutAdded = true }
        if let token = Self.testToken {
            progress.token = token
            receiver.allow(token: token)
            phase = .opening
            waitingSince = Date()
            watch()
        }
        if arguments.contains("-ub-files") {
            startFilesForTest()
        }
        if arguments.contains("-ub-write-files") { writeTestFiles() }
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

    func resume() async {
        restarts = 0
        await launch()
    }

    // MARK: Whose messages

    /// The reader says whether another conversation is the same person. Yes adds it, and
    /// the stretch read without it is gone over again; no drops it for good.
    func answer(_ match: OtherChats.Match, same: Bool) {
        if question?.id == match.id { question = nil }
        lookalikes.removeAll { $0.id == match.id }
        guard same else {
            progress.refused.append(OtherChats.mark(match.id))
            look()
            save()
            return
        }
        add(match.name)
        save()
        if phase == .finished { Task { await readAgain() } }
    }

    /// The reader picks their own name, when the phone doesn't give it away, or takes the
    /// pick back.
    func pickReader(_ label: String?) {
        progress.picked = label
        save()
    }

    /// The name the reader picked as their own.
    var pickedName: String? {
        progress.picked.map { (progress.shown[$0] ?? $0).trimmingCharacters(in: .whitespacesAndNewlines) }
    }

    private func add(_ name: String) {
        guard !Sides.matcher(progress.names)(name) else { return }
        progress.also.append(name)
        progress.quotes = nil
        // The chat may have gone on under this name after it stopped under the other.
        progress.topMs = max(progress.topMs, (Date().timeIntervalSince1970 + 2 * 86400) * 1000)
        let reached = progress.stopMs == nil ? progress.endMs : progress.lowMs
        progress.againMs = min(progress.againMs ?? reached, reached)
    }

    /// On from where the reader stopped it, or over the top again for a name they added.
    func keepReading() async {
        if progress.againMs != nil, progress.isWhole { return await readAgain() }
        progress.files = nil
        progress.finished = false
        progress.isCut = false
        progress.isOut = false
        progress.quotes = nil
        restarts = 0
        await launch()
    }

    /// What to call the other person.
    var chatName: String { progress.chat.isEmpty ? "this person" : progress.chat }

    /// Back to the newest message, down to where the last read got, with every name known now.
    private func readAgain() async {
        guard let down = progress.againMs else { return }
        progress.files = nil
        progress.finished = false
        progress.isCut = false
        goOver(down)
        progress.isOut = false
        restarts = 0
        await launch()
    }

    private func goOver(_ down: Double) {
        progress.againMs = nil
        progress.stopMs = down
        progress.endMs = progress.topMs
        if progress.density > 0 { progress.spanMs = min(Window.maxMs, max(Window.minMs, Window.aim / progress.density)).rounded() }
        progress.slow = nil
        progress.splitFromMs = nil
    }

    /// After each window: the phone's other chats may show who the reader is, and where the
    /// rest of this chat is filed.
    private func look() {
        let votes = others.readers()
        for label in progress.labels.keys {
            if let count = votes[label] { progress.readers[label] = max(progress.readers[label] ?? 0, count) }
        }
        if votes.values.contains(where: { $0 >= 2 }) { progress.knowsReader = true }
        let sides = sides
        let own = progress.own.union(progress.labels.keys.filter { sides.side(of: $0) == .me })
        for name in others.samePerson(names: progress.names, own: own) { add(name) }
        let refused = Set(progress.refused)
        if let found = others.missingHalf(names: progress.names, own: own, refused: refused) {
            question = found
            #if DEBUG
            // dev/shortcut-e2e.py has no finger to tap Yes with.
            if ProcessInfo.processInfo.arguments.contains("-ub-same") { answer(found, same: true) }
            #endif
        } else if let asked = question, Sides.matcher(progress.names)(asked.name) {
            question = nil
        }
    }

    /// What the finished screen has to say about a read that is over. Worked out off the
    /// main thread: a long chat's file takes seconds to go through.
    private func review() async {
        let sides = sides
        let own = progress.own.union(progress.labels.keys.filter { sides.side(of: $0) == .me })
        lookalikes = messageCount < 20 ? others.lookalikes(names: progress.names, own: own, refused: Set(progress.refused)) : []
        let phone = progress.isWhole ? progress.phone : [:], days = progress.days, url = Self.recordsURL, export = export
        try? stream?.synchronize()
        let found = await Task.detached(priority: .userInitiated) {
            var shown = 0
            var reader = OneSided.Quotes.Reader()
            try? MessageFile.forEach(in: url) { message in
                shown += message.attachmentsShown
                reader.add(message, sides.side(of: message.label))
            }
            return (edge: PhoneHistory.edge(phone, chat: days), shown: shown, quotes: reader.quotes)
        }.value
        guard phase == .finished, export == self.export else { return }
        historyEdge = found.edge
        attachmentsShown = found.shown
        if progress.quotes != found.quotes {
            progress.quotes = found.quotes
            save()
        }
    }

    /// Goes back through the chat for its photos and files. A separate run,
    /// because most exports don't want them and the text is read much faster
    /// without them.
    func fetchFiles(within dates: ClosedRange<TimeInterval>? = nil) async {
        guard phase == .finished, !maker.isBusy else { return }
        filesNote = nil
        restarts = 0
        // On from where the last look was stopped.
        // (1.3 wrote a stopped look down as done, so that one starts over.)
        if dates == nil, var pass = progress.files, pass.stoppedEarly, !pass.isDone {
            pass.stoppedEarly = false
            pass.tries = 0
            pass.deadInRow = 0
            progress.files = pass
            return await launch()
        }
        phase = .opening
        let export = export
        try? stream?.synchronize()
        let url = Self.recordsURL
        let times = await Task.detached(priority: .userInitiated) { () -> [TimeInterval] in
            var times: [TimeInterval] = []
            // Only a message without text ever has a file: none of 2,370 saved from real
            // chats was anywhere else, and five of six stretches of a chat hold none.
            try? MessageFile.forEach(in: url) { message in
                if message.showsAttachment, dates?.contains(message.time) ?? true { times.append(message.time) }
            }
            return times.sorted(by: >)
        }.value
        guard phase == .opening, export == self.export else { return }
        guard !times.isEmpty else {
            filesNote = dates == nil ? "No message in this chat shows a photo or file." : "No message from those dates shows a photo or file."
            phase = .finished
            return
        }
        planFiles(times)
        await launch()
    }

    /// The Shortcut takes files from one conversation name at a time: the chat's own, then
    /// any other it was found under.
    private func planFiles(_ times: [TimeInterval]) {
        var pass = FilePass.plan(times: times)
        pass.names = progress.also
        progress.files = pass
    }

    /// Ends a run of attachments, whole or cut short, keeping what has arrived and the place.
    func stopFiles() {
        receiver.allow(token: "")
        if var pass = progress.files {
            pass.stoppedEarly = !pass.isDone
            progress.files = pass
            if pass.isDone, pass.savedHere ?? 0 == 0, filesNote == nil {
                filesNote = savedFiles == 0 ? "\(deviceName) handed over no photos or files from this chat." : "No more photos or files came through."
            }
        }
        progress.token = ""
        phase = .finished
        waitingSince = nil
        run.finish()
        save()
        reviewing = Task { await review() }
    }

    /// A chat filed under several names has its files taken one name at a time.
    private func nextName() -> Bool {
        guard var pass = progress.files, pass.isDone, !pass.stoppedEarly, var names = pass.names, !names.isEmpty else { return false }
        pass.name = names.removeFirst()
        pass.names = names
        pass.index = 0
        pass.tries = 0
        progress.files = pass
        save()
        // The Shortcut ends by opening this app; it can start the next run only from here.
        relaunches = true
        Task {
            try? await Task.sleep(for: .seconds(3))
            await relaunch()
        }
        return true
    }

    private func relaunch() async {
        guard relaunches, UIApplication.shared.applicationState == .active, !progress.token.isEmpty else { return }
        relaunches = false
        await launch()
    }

    /// Every run has a token of its own, so one that was replaced ends at its next request.
    private func launch() async {
        progress.token = UUID().uuidString
        #if DEBUG
        if let token = Self.testToken { progress.token = token }
        #endif
        receiver.allow(token: progress.token)
        errorLine = nil
        phase = .opening
        (waitingSince, startedAt, opening, isQuiet) = (Date(), Date(), 0, false)
        save()
        receiver.refresh()
        #if DEBUG
        if Self.testToken != nil { return watch() }
        #endif
        run.start(title: runTitle)
        var input = progress.token
        let chat = progress.files?.name ?? progress.chat
        if !chat.isEmpty { input += "\n" + chat.replacingOccurrences(of: "\n", with: " ") }
        guard let link = Self.runLink(input: input, token: progress.token) else { return }
        guard UIApplication.shared.canOpenURL(link) else {
            errorLine = "Shortcuts isn't on this \(deviceName). Install it from the App Store, then try again."
            phase = hasExport ? .paused : .idle
            waitingSince = nil
            return
        }
        // iOS only opens another app for one that's on screen.
        if await UIApplication.shared.open(link) == false {
            phase = .paused
            waitingSince = nil
        }
        watch()
    }

    /// `input` reaches the Shortcut as text: the token, then the chat if there is one. A run
    /// that fails or is cancelled comes back here at once and says why; one that restarts
    /// itself has no such link, and is missed by its silence.
    static func runLink(input: String, token: String) -> URL? {
        RunReturn.link(shortcut: shortcutName, text: input, back: "messages", run: token, results: ["error", "cancel"])
    }

    private var runTitle: String { progress.chat.isEmpty ? "Exporting messages" : "Exporting \(progress.chat)" }
    private var hasStarted: Bool { hasExport || progress.files != nil }

    /// Shortcuts came back through the run link: the run failed, or the reader stopped it.
    func returned(_ back: RunReturn) async {
        guard phase == .opening || phase == .reading || phase == .paused, back.run == progress.token else { return }
        shortcutAdded = back.failure?.kind != .missing
        pageOpened = shortcutAdded
        guard let failure = back.failure else { return hasStarted ? pause() : clear() }
        // The stretch is not to blame, and is asked for again as it was.
        if failure.kind == .lost { progress.isOut = false }
        // One that Shortcuts could not get through is asked for in smaller pieces, right away.
        let canGoOn = failure.kind == .lost || failure.kind == .other
        if canGoOn, progress.density > 0 || progress.files != nil, restarts < Self.mostRestarts {
            restarts += 1
            // This link has only just brought the app back to the screen.
            try? await Task.sleep(for: .seconds(1))
            guard back.run == progress.token, phase != .finished else { return }
            return await launch()
        }
        if hasStarted { pause() } else { clear() }
        errorLine = failure.text(shortcut: Self.shortcutName)
    }

    private func pause(isQuiet: Bool = false) {
        // Before the phase: a run this app will start again keeps the screen on until then,
        // or the phone locks first and nobody does.
        self.isQuiet = isQuiet
        phase = .paused
        waitingSince = nil
        save()
    }

    /// Stops reading and keeps what has arrived. A run still going is told so
    /// at its next request, by the token no longer matching.
    func finishNow() {
        receiver.allow(token: "")
        progress.finished = true
        // Stopped, or done, on the way over the top again for a name that was added: what is
        // left of that is still owed, and the read itself got as far as it had before.
        if let stop = progress.stopMs {
            if progress.endMs > stop { progress.againMs = min(progress.againMs ?? stop, stop) }
            progress.stopMs = nil
            progress.endMs = progress.lowMs
            progress.slow = nil
        }
        progress.isCut = !progress.isWhole
        progress.token = ""
        phase = .finished
        waitingSince = nil
        run.finish()
        try? stream?.synchronize()
        save()
        reviewing = Task { await review() }
    }

    /// The reader says this is the whole chat. A name added on the way is still gone over
    /// from the top first: its newest messages went past before it was known.
    func finishWhole() {
        guard let down = progress.againMs else { return finishNow() }
        goOver(down)
        save()
    }

    func clear() {
        maker.cancel()
        someDates = false
        startsOnReturn = false
        receiver.allow(token: "")
        watcher?.cancel()
        watcher = nil
        run.finish()
        try? stream?.close()
        stream = nil
        for url in [Self.recordsURL, Self.savedFilesURL, Self.attachmentsFolder] {
            try? FileManager.default.removeItem(at: url)
        }
        store.clear()
        TemporaryFiles.empty(TemporaryFiles.messages)
        stored.removeAll()
        preload?.cancel()
        preload = nil
        export = UUID()
        progress = ExportProgress()
        phase = .idle
        restarts = 0
        waitingSince = nil
        isQuiet = false
        others = OtherChats()
        question = nil
        lookalikes = []
        historyEdge = nil
        attachmentsShown = 0
        keepsGoing = false
        files = [:]
        savedFiles = 0
        filesNote = nil
        relaunches = false
        errorLine = nil
    }

    /// With nothing read yet it is the run that can't start, and the reader has to see why.
    private var mostTries: Int { progress.density > 0 || progress.files != nil ? Self.mostRestarts : 1 }

    private func updateIdleTimer() {
        IdleTimer.hold("messages", UIApplication.shared.applicationState == .active
            && (phase == .opening || phase == .reading || (phase == .paused && isQuiet && restarts < mostTries)))
    }

    func sceneChanged(to scene: ScenePhase) {
        switch scene {
        case .background:
            // Shortcuts flashes up at each restart; stay able to answer through it.
            cameBack = true
            if background == .invalid {
                background = UIApplication.shared.beginBackgroundTask { [weak self] in self?.endBackground() }
            }
        case .active:
            endBackground()
            if cameBack {
                receiver.refresh()
                if relaunches { Task { await relaunch() } }
                // Never over an export that is already here.
                if startsOnReturn, phase == .idle { Task { await start() } }
                startsOnReturn = false
            }
            cameBack = false
        default: break
        }
        updateIdleTimer()
    }

    private func endBackground() {
        if background != .invalid { UIApplication.shared.endBackgroundTask(background) }
        background = .invalid
    }

    /// iOS ended the background task, or the reader stopped the run from iOS's own progress
    /// view. With the app on screen nothing is lost, and the next request starts another
    /// task. Otherwise iOS is about to stop this app too, so the run is told to end at its
    /// next request instead of failing on it.
    private func runStopped() {
        guard phase == .reading || phase == .opening, UIApplication.shared.applicationState != .active else { return }
        run.finish()
        receiver.allow(token: "")
        progress.token = ""
        pause()
    }

    /// A run that ended by itself leaves nothing to restart it, so this screen does, a few
    /// times in a row at most: each try asks for less (see `retreat`).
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
        let silence = -max(lastDelivery, startedAt).timeIntervalSinceNow
        switch phase {
        case .opening:
            if silence < Self.openingLimit { run.tick() }
            if isOnScreen { opening += seconds }
            if opening > Self.quietLimit { pause() }
        case .reading:
            run.tick()
            let limit = waitingSince != nil && progress.slow == nil ? Self.firstReadLimit : Self.quietLimit
            if silence > limit { pause(isQuiet: true) }
        case .paused:
            let limit = progress.slow == nil ? Self.restartLimit : Self.slowRestartLimit
            // The run may still come back, and this app has to be there when it does.
            if isQuiet, silence <= limit { run.tick() }
            guard isQuiet, isOnScreen, restarts < mostTries, silence > limit else { return }
            restarts += 1
            await launch()
        case .idle, .finished:
            break
        }
    }

    // MARK: Requests from the Shortcut

    nonisolated private func handle(_ request: LocalReceiver.Request) async -> Data {
        await receive(request)
    }

    private func receive(_ request: LocalReceiver.Request) async -> Data {
        let path = request.path
        guard request.token == progress.token, !progress.token.isEmpty else {
            // Not this export: nothing is kept, and the run is walked to its end.
            if let file = request.file { try? FileManager.default.removeItem(at: file) }
            return path.hasSuffix("/file") ? Data("{}".utf8) : Self.json(path.hasSuffix("/finalize") ? Self.done : Self.over)
        }
        lastDelivery = Date()
        isQuiet = false
        if phase == .paused { phase = .reading }
        // Only now is it known that the Shortcut is there.
        if !shortcutAdded { shortcutAdded = true }
        watch()
        if UIApplication.shared.applicationState == .active, !path.hasSuffix("/finalize") { run.start(title: runTitle) }
        run.tick()
        if path.hasSuffix("/file") { return saveFile(request) }
        let body = (try? JSONSerialization.jsonObject(with: request.body)) as? [String: Any] ?? [:]
        switch path {
        case let path where path.hasSuffix("/chats"): return Self.json(recentChats(body))
        case let path where path.hasSuffix("/begin"): return await begin(body)
        case let path where path.hasSuffix("/batch"): return await batch(body, token: progress.token)
        case let path where path.hasSuffix("/files"): return windowFinished(body)
        case let path where path.hasSuffix("/finalize"):
            if progress.files == nil { finishNow() } else if !nextName() { stopFiles() }
            return Self.json(Self.done)
        default: return Self.json(["error": "Unknown request."])
        }
    }

    private static let over: [String: Any] = ["next": "finalize", "hop": 0]
    private static let done: [String: Any] = ["next": "", "returnUrl": "unbubble://done"]
    /// Added is per Shortcut name: Export 4 is a fresh add for everyone.
    private static var addedKey: String { "shortcutAdded.\(shortcutName)" }

    static let groupMessage = "That one is a group chat. Unbubble exports conversations with one other person, so start again and pick one of those."
    private var looksLikeGroup: Bool {
        progress.recipients.isEmpty && Sides.isGroup(labels: progress.labels, names: progress.names, own: progress.own)
    }

    /// Recent chats: the Shortcut reads the last 2 days (up to 50) and 30 days (up to
    /// 50) of messages and sends each one's conversation name (n2, n30) and date (d2,
    /// d30), items joined with U+241E. This answers the distinct names, most recent
    /// first, one per line, and how many, each exactly as Messages prints it: the Shortcut
    /// looks for the chat's photos by that very name. The pick then begins by name alone, like a
    /// restart: no recipients (a group shows in its senders, as on iOS 26) and no last
    /// activity, so the read begins today.
    private func recentChats(_ body: [String: Any]) -> [String: Any] {
        func list(_ key: String) -> [String] { String(describing: body[key] ?? "").components(separatedBy: "\u{241E}") }
        var newest: [String: Date] = [:]
        var display: [String: String] = [:]
        var order: [String: Int] = [:]
        for (names, dates) in [(list("n2"), list("d2")), (list("n30"), list("d30"))] {
            for (i, raw) in names.prefix(2000).enumerated() {
                let key = Sides.normalized(raw)
                guard !key.isEmpty, raw.count <= 200, !raw.contains(where: \.isNewline) else { continue }
                let date = (i < dates.count ? Self.date(dates[i].trimmingCharacters(in: .whitespaces)) : nil) ?? .distantPast
                if display[key] == nil { display[key] = raw; order[key] = order.count }
                if date > newest[key, default: .distantPast] { newest[key] = date }
            }
        }
        let ordered = display.keys.sorted {
            let (a, b) = (newest[$0, default: .distantPast], newest[$1, default: .distantPast])
            return a != b ? a > b : order[$0, default: 0] < order[$1, default: 0]
        }.prefix(50).compactMap { display[$0] }
        phase = .opening
        return ["list": ordered.joined(separator: "\n"), "count": ordered.count]
    }

    private func begin(_ body: [String: Any]) async -> Data {
        let name = (body["conversationName"] as? String) ?? ""
        if progress.chat.isEmpty {
            progress.chat = name
            progress.recipients = ((body["recipients"] as? String) ?? "").components(separatedBy: .newlines)
                .map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
        }
        guard !Sides.normalized(progress.chat).isEmpty else {
            // With no name there is no chat to keep, and the whole phone would be read for nothing.
            clear()
            errorLine = "No conversation was picked. Tap Start export and choose one."
            return Self.json(Self.over)
        }
        phase = .reading
        waitingSince = Date()
        if progress.files != nil { return await beginFiles() }
        if progress.endMs == 0 {
            // Not the newest date Recent chats saw: that Find stops at 50 messages, and not
            // always the newest 50, so a chat could lose up to a month at its top.
            let last = Self.date(body["lastActive"] as? String) ?? Date()
            progress.endMs = (last.timeIntervalSince1970 + 2 * 86400) * 1000
            progress.topMs = progress.endMs
            progress.readAt = Date().timeIntervalSince1970
        }
        if progress.cleanHop { progress.hopTarget = min(Window.hopCeiling, Int(Double(progress.hopTarget) * 1.25)) }
        else {
            if progress.runRead > 0 { progress.hopTarget = max(Window.hopFloor, min(progress.hopTarget, progress.runRead) / 2) }
            if progress.isOut { ranOut() }
        }
        progress.runRead = 0
        progress.runPasses = 0
        var reply = next()
        reply["hop"] = 0
        progress.cleanHop = false
        save()
        return Self.json(reply)
    }

    /// The last run ended inside a window: an action ran out of time on it (Combine Text,
    /// at the same place on every try; review, 2026-12-06), or iOS stopped the run. Asked
    /// for again as it was, it would end the next run too, so it is read in smaller pieces,
    /// and a piece with next to nothing in it that still fails is noted and passed.
    private func ranOut() {
        let span = progress.spanMs
        // Before anything has been read it is the run that can't start, not the window.
        guard progress.density > 0 else {
            progress.spanMs = max(36e5, (span / Window.retreat / 1000).rounded() * 1000)
            return
        }
        // Three pieces in a row with nothing read between them is not about the pieces.
        guard progress.gapsInRow < 3 else { return }
        let window = Stretch(from: progress.endMs - span, to: progress.endMs)
        let slow = progress.slow ?? window
        progress.slow = slow
        // A run can end for reasons of its own, so a piece is only given up on once the same
        // place has ended two: what is left of a stretch can be this small from the start.
        let isRepeat = progress.failedMs == progress.endMs
        progress.failedMs = progress.endMs
        if span <= Window.splitMinMs || (progress.density * span <= 0.5 && span * 30 <= slow.to - slow.from) {
            guard isRepeat else { return }
            // Going over the top again can meet the same place: one stretch, said once.
            let met = progress.gaps.filter { $0.from < window.to && window.from < $0.to } + [window]
            progress.gaps.removeAll { $0.from < window.to && window.from < $0.to }
            progress.gaps.append(Stretch(from: met.map(\.from).min()!, to: met.map(\.to).max()!))
            progress.gapsInRow += 1
            progress.spanMs = max(Window.splitMinMs, ((slow.to - slow.from) / Window.retreat / 1000).rounded() * 1000)
            move(past: span)
        } else {
            progress.spanMs = max(Window.splitMinMs, (span / Window.retreat / 1000).rounded() * 1000)
        }
    }

    private func move(past span: Double) {
        progress.endMs -= span
        if progress.stopMs == nil { progress.lowMs = progress.endMs }
        if let slow = progress.slow {
            if progress.endMs <= slow.from {
                progress.slow = nil
                progress.spanMs = slow.to - slow.from
            } else {
                progress.spanMs = min(progress.spanMs, progress.endMs - slow.from)
            }
        }
    }

    /// One window as the Shortcut sends it: a column each for times, senders, texts, kinds
    /// and conversation names, joined with U+241E.
    private struct Columns {
        let n: Int
        let times, senders, bodies, kinds, chats: [String]

        init(_ body: [String: Any]) {
            let n = max(0, Int("\(body["n"] ?? 0)") ?? 0)
            func column(_ key: String) -> [String] {
                let joined = String(describing: body[key] ?? "")
                // One message is one item, whatever its text holds, and a column that came
                // back empty is that many blanks: some versions of Shortcuts leave them out.
                if n == 1 { return [joined] }
                return joined.isEmpty ? Array(repeating: "", count: n) : joined.components(separatedBy: "\u{241E}")
            }
            self.n = n
            (times, senders, bodies, kinds, chats) = (column("t"), column("s"), column("b"), column("ty"), column("c"))
        }

        private init(n: Int, times: [String], senders: [String], bodies: [String], kinds: [String], chats: [String]) {
            (self.n, self.times, self.senders, self.bodies, self.kinds, self.chats) = (n, times, senders, bodies, kinds, chats)
        }

        var isAligned: Bool { [times, senders, bodies, kinds, chats].allSatisfy { $0.count == n } }

        /// A stretch too short to split again whose messages were all sent in one second, a
        /// photo and its caption say: their texts and blanks are all here, only not which is
        /// which, and between equals that doesn't matter. Their sender is kept when they share
        /// it, and left out when they don't.
        func inOneSecond(_ isChosen: (String) -> Bool) -> Columns? {
            guard times.count == n, Set(times).count == 1, bodies.count <= n, chats.allSatisfy(isChosen) else { return nil }
            let sender = Set(senders).count == 1 && (senders.count == n || senders == [""]) ? senders[0] : Sides.noSender
            return Columns(n: n, times: times, senders: Array(repeating: sender, count: n),
                           bodies: bodies + Array(repeating: "", count: n - bodies.count),
                           kinds: kinds.count == n ? kinds : Array(repeating: kinds[0], count: n),
                           chats: Array(repeating: chats[0], count: n))
        }
    }

    private func batch(_ body: [String: Any], token: String) async -> Data {
        await loadStored()
        // This export may have been cleared, or its run replaced, while the file loaded.
        guard token == progress.token, progress.files == nil else { return Self.json(Self.over) }
        var window = Columns(body)
        let n = window.n
        progress.runRead += n
        progress.runPasses += 1
        phase = .reading
        waitingSince = nil
        let isChosen = Sides.matcher(progress.names)
        // A run sends a window again when the answer to it was lost, and one that was
        // replaced can still deliver. Taken for the window asked for, either would move the
        // read past one nobody has read. After two in a row it is this phone's dates that
        // read differently, and they are taken as they come.
        let isAsked = isFrom(body, asked)
        if !isAsked, progress.strays < 2 {
            progress.strays += 1
            if window.isAligned { try? keep(window, isChosen) }
            let reply = next()
            save()
            return Self.json(reply)
        }
        if isAsked { progress.strays = 0 }
        let room = progress.spanMs > Window.minMs
        var isSettled = false, isPassed = false
        // Only the chosen chat's messages have to line up: a stretch that names no such
        // chat holds none of them.
        let holdsChat = window.chats.contains(where: isChosen)
        if !window.isAligned, holdsChat, n < Window.full {
            if progress.spanMs > Window.splitMinMs {
                if progress.splitFromMs == nil { progress.splitFromMs = progress.spanMs }
                progress.spanMs = max(Window.splitMinMs, (progress.spanMs / 3000).rounded() * 1000)
                let reply = next()
                save()
                return Self.json(reply)
            }
            // The second below the top comes again with the next window, on its own side of it.
            let second = (progress.endMs / 1000).rounded(.down)
            let top = window.times.count { time in Self.date(time).map { $0.timeIntervalSince1970 >= second } ?? true }
            if top > 0, let settled = window.inOneSecond(isChosen) {
                window = settled
                isSettled = true
            } else {
                progress.unread += top
                isPassed = true
            }
        }
        if n >= Window.full && room {
            progress.density = max(progress.density, Double(Window.full) / progress.spanMs)
            progress.spanMs = max(Window.minMs, (progress.spanMs / 3).rounded())
            let reply = next()
            save()
            return Self.json(reply)
        }
        let isUsable = window.isAligned || !holdsChat || isPassed
        if window.isAligned && n > 0 {
            do { try keep(window, isChosen, isSettled: isSettled) } catch {
                // Nothing of it counts; the same stretch is asked for again.
                errorLine = Self.unsaved(error)
                let reply = next()
                save()
                return Self.json(reply)
            }
        }
        errorLine = nil
        restarts = 0
        progress.gapsInRow = 0
        if progress.stopMs == nil { progress.read += n }
        if looksLikeGroup {
            // Nothing of a group chat is kept; the run is told to finish, and the
            // finish reply ends it (the token no longer matches).
            clear()
            errorLine = Self.groupMessage
            return Self.json(Self.over)
        }
        if !isUsable { progress.unread += n }
        if n >= Window.ceiling, progress.stopMs == nil { progress.capped += 1 }
        if progress.stopMs == nil {
            for time in window.times where time.count >= 10 { progress.phone[String(time.prefix(10)), default: 0] += 1 }
        }
        let readSpanMs = progress.spanMs
        let isSlow = progress.slow != nil
        move(past: readSpanMs)
        // After the move: a name found now was not known when this window was kept.
        look()
        if !isSlow, n == 0 {
            progress.spanMs = min(Window.emptyMaxMs, readSpanMs * 2)
        } else if !isSlow {
            let density = Double(max(n, 30)) / readSpanMs
            progress.density = progress.density > 0 ? (progress.density + density) / 2 : density
            let scaled = Window.aim / progress.density
            progress.spanMs = min(Window.maxMs, max(Window.minMs, min(readSpanMs * 1.5, max(readSpanMs / 2, scaled)))).rounded()
            if let from = progress.splitFromMs, isUsable {
                // The split window is through: back toward its old span, quickly.
                progress.spanMs = max(Window.splitMinMs, min(from, readSpanMs * Window.splitRegrow, progress.spanMs)).rounded()
                progress.splitFromMs = nil
            }
        }
        report()
        let reply = next()
        save()
        return Self.json(reply)
    }

    private static func unsaved(_ error: Error) -> String {
        (error as? CocoaError)?.code == .fileWriteOutOfSpace
            ? "This \(deviceName) is out of storage, so the last messages couldn't be saved. Free some space and Unbubble carries on."
            : "\(deviceName) didn't let Unbubble save the last messages. Keep it unlocked and Unbubble carries on."
    }

    private func report() {
        let top = progress.newest.map { $0 * 1000 } ?? progress.endMs
        let reached = 1 - (progress.endMs - Window.floorMs) / max(top - Window.floorMs, 1)
        var subtitle = "\(messageCount.formatted()) messages"
        if let back = reachedBack { subtitle += " · back to \(back.formatted(.dateTime.month(.abbreviated).year()))" }
        run.report(fraction: reached, title: runTitle, subtitle: subtitle)
    }

    /// What the Shortcut should do now: read the next window, start itself again first, or finish.
    private func next() -> [String: Any] {
        if progress.endMs <= progress.stopMs ?? Window.floorMs {
            if progress.stopMs == nil { progress.isWhole = true }
            guard let down = progress.againMs, down < progress.topMs else {
                progress.isOut = false
                return Self.over
            }
            goOver(down)
        }
        let window = asked
        let hop = progress.runRead >= progress.hopTarget || progress.runPasses >= Window.passes
        if hop { progress.cleanHop = true }
        progress.isOut = true
        return ["next": "batch", "wf": window.from, "wt": window.to, "hop": hop ? 1 : 0]
    }

    /// The window to read, as the Shortcut is told it. It finds messages after `from` and
    /// before `to`, neither included, and SMS dates are whole seconds: one second more at
    /// the top, so a message on the edge is in one window or the other. Read twice, it is
    /// still kept once.
    private var asked: (from: String, to: String) {
        (Self.stamp(progress.endMs - progress.spanMs), Self.stamp(progress.endMs + 1000))
    }

    /// Whether the window the Shortcut says it read is the one it was asked for. Compared as
    /// wall-clock text: the hour a clock goes back is read as its first pass either way.
    private func isFrom(_ body: [String: Any], _ asked: (from: String, to: String)) -> Bool {
        guard let from = Self.date(body["bs"] as? String), let to = Self.date(body["be"] as? String) else { return true }
        return Self.stamp(from.timeIntervalSince1970 * 1000) == asked.from && Self.stamp(to.timeIntervalSince1970 * 1000) == asked.to
    }

    /// Only the chosen chat goes further. Everything else ends here, unwritten. Nothing is
    /// counted until it is saved.
    private func keep(_ window: Columns, _ isChosen: (String) -> Bool, isSettled: Bool = false) throws {
        let encoder = JSONEncoder()
        var inWindow: [SHA256Digest: Int] = [:]
        var added: [SHA256Digest: Int] = [:]
        var fresh: [(key: SHA256Digest, message: ExportedMessage)] = []
        var run: [(time: TimeInterval, label: String)] = []
        var passing: [OtherChats.Passing] = []
        var chosen: [String: Bool] = [:]
        var lines = Data()
        var undated = 0
        for index in 0..<window.n {
            let chat = window.chats[index]
            let isHere = chosen[chat] ?? isChosen(chat)
            chosen[chat] = isHere
            let label = Sides.normalized(window.senders[index])
            guard let time = Self.date(window.times[index])?.timeIntervalSince1970 else {
                if isHere { undated += 1 }
                continue
            }
            guard isHere else {
                passing.append(.init(time: time, label: label, chat: chat))
                continue
            }
            run.append((time, label))
            let message = ExportedMessage(time: time, stamp: window.times[index], label: window.senders[index],
                                          text: window.bodies[index], kind: window.kinds[index])
            let key = Self.key(message)
            // Kept already, with its sender, from the window this one overlaps.
            if isSettled, progress.shown.values.contains(where: { stored[Self.key(message.signed($0))] != nil }) { continue }
            inWindow[key, default: 0] += 1
            guard inWindow[key, default: 0] > stored[key, default: 0] + added[key, default: 0] else { continue }
            lines.append(try encoder.encode(message))
            lines.append(0x0A)
            added[key, default: 0] += 1
            fresh.append((key, message))
        }
        if !lines.isEmpty { try write(lines) }
        progress.unread += undated
        for (key, message) in fresh {
            stored[key, default: 0] += 1
            let label = Sides.normalized(message.label)
            progress.labels[label, default: 0] += 1
            if progress.shown[label] == nil { progress.shown[label] = message.label }
            progress.days[String(message.stamp.prefix(10)), default: 0] += 1
            progress.oldest = min(progress.oldest ?? message.time, message.time)
            progress.newest = max(progress.newest ?? message.time, message.time)
        }
        run.sort { $0.time < $1.time }
        if !fresh.isEmpty { progress.beside.add(run) }
        let sides = sides
        others.add(passing, chosen: run.map { ($0.time, sides.side(of: $0.label)) })
    }

    nonisolated static func key(_ message: ExportedMessage) -> SHA256Digest {
        SHA256.hash(data: Data("\(message.stamp)\u{1F}\(message.label)\u{1F}\(message.text)".utf8))
    }

    /// Adds whole lines to the messages file, or leaves it as it was. iOS keeps the file
    /// shut while the phone is locked, unless it was already open.
    private func write(_ lines: Data) throws {
        let url = Self.recordsURL
        if stream == nil {
            if !FileManager.default.fileExists(atPath: url.path) {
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
        }
        guard let stream else { return }
        let end = try stream.seekToEnd()
        do {
            try stream.write(contentsOf: lines)
        } catch {
            try? stream.truncate(atOffset: end)
            try? stream.close()
            self.stream = nil
            throw error
        }
    }

    /// After a restart of the app, what is already on disk still counts.
    private func preloadStored() {
        guard preload == nil else { return }
        let url = Self.recordsURL
        preload = Task.detached(priority: .userInitiated) {
            var keys: [SHA256Digest: Int] = [:]
            try? MessageFile.forEach(in: url) { message in keys[ExportEngine.key(message), default: 0] += 1 }
            return keys
        }
    }

    private func loadStored() async {
        guard stored.isEmpty else { return }
        if preload == nil, FileManager.default.fileExists(atPath: Self.recordsURL.path) {
            try? stream?.synchronize()
            preloadStored()
        }
        guard let preload else { return }
        let export = export
        let keys = await preload.value
        // Deleted meanwhile: these are not the next export's.
        guard export == self.export else { return }
        self.preload = nil
        // A batch kept while this was loading is already in `stored`; the file had it too.
        if stored.isEmpty { stored = keys }
    }

    // MARK: Photos and files

    private func beginFiles() async -> Data {
        let token = progress.token
        guard var pass = progress.files else { return Self.json(Self.over) }
        pass.tries += 1
        if pass.tries > 1, !pass.isDone {
            // The last run ended inside this stretch, on a file iOS could not hand over: it is
            // gone through a moment at a time, and only the moment that fails again is left out.
            let window = pass.windows[pass.index]
            let url = Self.recordsURL
            let times = await Task.detached(priority: .userInitiated) { () -> [TimeInterval] in
                var times: [TimeInterval] = []
                try? MessageFile.forEach(in: url) { message in
                    if message.showsAttachment, message.time * 1000 > window.from, message.time * 1000 < window.to { times.append(message.time) }
                }
                return times
            }.value
            guard token == progress.token, progress.files != nil else { return Self.json(Self.over) }
            let apart = FilePass.apart(times: times)
            if !apart.isEmpty, apart != [window] {
                pass.windows.replaceSubrange(pass.index...pass.index, with: apart)
                pass.tries = 1
            } else if apart.isEmpty || pass.tries > Window.fileTries {
                pass.index += 1
                pass.skipped += 1
                pass.tries = 1
                pass.deadInRow = (pass.deadInRow ?? 0) + 1
                if (pass.deadInRow ?? 0) >= 2, savedFiles == 0 {
                    // Not one bad photo: no one using iOS 26 has been seen to get any.
                    progress.files = pass
                    filesNote = "Shortcuts on this \(deviceName) stops whenever Unbubble asks it for a photo or file, so none could be copied. An iOS update may fix it."
                    stopFiles()
                    return Self.json(Self.over)
                }
            }
        }
        pass.runBytes = 0
        pass.runWindows = 0
        progress.files = pass
        save()
        return Self.json(fileWindow(pass))
    }

    private func fileWindow(_ pass: FilePass) -> [String: Any] {
        guard !pass.isDone else { return Self.over }
        let window = pass.windows[pass.index]
        let hop = pass.runBytes >= Window.fileBytes || pass.runWindows >= Window.fileWindows
        return ["next": "files", "wf": Self.stamp(window.from), "wt": Self.stamp(window.to), "hop": hop ? 1 : 0]
    }

    /// The current window has been walked; on to the next. One that came back
    /// near iOS's ceiling may have left messages out, so it is walked again in
    /// two halves. Files already saved are recognised.
    private func windowFinished(_ body: [String: Any]) -> Data {
        guard var pass = progress.files else { return Self.json(Self.over) }
        phase = .reading
        waitingSince = nil
        restarts = 0
        let window = pass.isDone ? nil : pass.windows[pass.index]
        // As with the text: a stretch sent again doesn't stand for the one after it.
        if let window, !isFrom(body, (Self.stamp(window.from), Self.stamp(window.to))), progress.strays < 2 {
            progress.strays += 1
            return Self.json(fileWindow(pass))
        }
        progress.strays = 0
        if let window, (Int("\(body["n"] ?? 0)") ?? 0) >= Window.full, window.to - window.from > 2 * 60 * 1000 {
            let middle = ((window.from + window.to) / 2).rounded()
            pass.windows.replaceSubrange(pass.index...pass.index, with: [.init(from: middle, to: window.to), .init(from: window.from, to: middle)])
        } else {
            pass.index += 1
        }
        pass.tries = 0
        pass.runWindows += 1
        progress.files = pass
        let fraction = Double(pass.index) / Double(max(pass.windows.count, 1))
        run.report(fraction: fraction, title: "Saving attachments", subtitle: "\(savedFiles.formatted()) saved")
        save()
        return Self.json(fileWindow(pass))
    }

    private func saveFile(_ request: LocalReceiver.Request) -> Data {
        let ok = Data("{}".utf8)
        guard let temp = request.file else { return ok }
        defer { try? FileManager.default.removeItem(at: temp) }
        func header(_ name: String) -> String { (request.headers[name] ?? "").removingPercentEncoding ?? "" }
        guard var pass = progress.files,
              Sides.matcher(progress.names)(header("x-unbubble-chat")) else { return ok }
        waitingSince = nil
        let bytes = (try? FileManager.default.attributesOfItem(atPath: temp.path)[.size] as? Int) ?? 0
        let wanted = request.headers["content-length"].flatMap(Int.init) ?? bytes
        guard !request.isCut, bytes == wanted else {
            // Half a file is not the file. Nothing more will fit either.
            filesNote = "This \(deviceName) ran out of storage, so the last photo or file wasn't saved. Free some space, then get the rest."
            stopFiles()
            return ok
        }
        guard bytes > 0, let date = Self.date(header("x-unbubble-date")) else { return ok }
        let folder = Self.attachmentsFolder
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let name = Self.fileName(date: date, original: header("x-unbubble-name"))
        // A stretch gone over again sends its files again, and two photos of one name and
        // second are told apart by size.
        let second = Int(date.timeIntervalSince1970)
        if files[second]?.contains(where: { $0.bytes == bytes && $0.file.hasSuffix(name) }) == true { return ok }
        let target = folder.appending(path: name)
        let unique = FileManager.default.fileExists(atPath: target.path) ? folder.appending(path: "\(UUID().uuidString.prefix(6))-\(name)") : target
        guard (try? FileManager.default.moveItem(at: temp, to: unique)) != nil else { return ok }
        try? FileManager.default.setAttributes([.protectionKey: FileProtectionType.completeUnlessOpen], ofItemAtPath: unique.path)
        append(SavedAttachment(time: date.timeIntervalSince1970, file: unique.lastPathComponent, bytes: bytes))
        pass.saved = savedFiles
        pass.savedHere = (pass.savedHere ?? 0) + 1
        pass.deadInRow = 0
        pass.bytes += bytes
        pass.runBytes += bytes
        progress.files = pass
        return ok
    }

    private func append(_ saved: SavedAttachment) {
        guard var line = try? JSONEncoder().encode(saved) else { return }
        line.append(0x0A)
        let path = Self.savedFilesURL.path
        if !FileManager.default.fileExists(atPath: path) {
            FileManager.default.createFile(atPath: path, contents: nil, attributes: [.protectionKey: FileProtectionType.completeUnlessOpen])
        }
        guard let handle = try? FileHandle(forWritingTo: Self.savedFilesURL) else { return }
        defer { try? handle.close() }
        _ = try? handle.seekToEnd()
        guard (try? handle.write(contentsOf: line)) != nil else { return }
        files[Int(saved.time), default: []].append(saved)
        savedFiles += 1
    }

    /// The files on disk, whichever run brought them.
    private func loadFiles() {
        let decoder = JSONDecoder()
        try? MessageFile.lines(in: Self.savedFilesURL) { line in
            guard let saved = try? decoder.decode(SavedAttachment.self, from: line) else { return }
            files[Int(saved.time), default: []].append(saved)
            savedFiles += 1
        }
    }

    private static func fileName(date: Date, original: String) -> String {
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.dateFormat = "yyyy-MM-dd HH.mm.ss"
        let safe = original.components(separatedBy: CharacterSet(charactersIn: "/\\:?%*|\"<>\n\r")).joined(separator: " ")
            .trimmingCharacters(in: .whitespaces)
        // The end of a long name is kept: it says what kind of file it is.
        var name = String(safe.suffix(120))
        while name.utf16.count > 200 { name.removeFirst() }
        return "\(format.string(from: date)) \(name.isEmpty ? "attachment" : name)"
    }

    // MARK: Files

    private func save() { store.save(progress) }

    private func readMessages() throws -> [ExportedMessage] {
        try? stream?.synchronize()
        return try MessageFile.read(Self.recordsURL)
    }

    /// What a file is made from. Cheap, and on the main actor: the reading itself is
    /// `ExportRecord.load`, which runs off it.
    func recordSource() -> ExportRecord.Source {
        try? stream?.synchronize()
        return ExportRecord.Source(chat: progress.chat, sides: sides, oneSided: oneSided,
                                   messagesURL: Self.recordsURL, attachmentsURL: Self.savedFilesURL,
                                   unread: progress.unread, capped: progress.capped, gaps: progress.gaps,
                                   stoppedAt: progress.isCut ? Date(timeIntervalSince1970: progress.endMs / 1000) : nil,
                                   readAt: progress.readAt.map(Date.init(timeIntervalSince1970:)), owedName: owedName)
    }

    /// The finished read, read from disk off the main thread.
    func record() async throws -> ExportRecord {
        // What it says about one side missing comes from going through the same file.
        await reviewing?.value
        let source = recordSource()
        return try await Task.detached(priority: .userInitiated) { try ExportRecord.load(source) }.value
    }

    #if DEBUG
    /// `-ub-token x`: a test plays the Shortcut itself, under a token it chose.
    private static let testToken: String? = {
        let arguments = ProcessInfo.processInfo.arguments
        guard let index = arguments.firstIndex(of: "-ub-token"), index + 1 < arguments.count else { return nil }
        return arguments[index + 1]
    }()

    private func startFilesForTest() {
        guard let messages = try? readMessages() else { return }
        planFiles(messages.reversed().filter(\.showsAttachment).map(\.time))
        progress.token = Self.testToken ?? "test-token"
        receiver.allow(token: progress.token)
        phase = .opening
        save()
        watch()
    }

    private func writeTestFiles() {
        Task {
            guard let record = try? await record() else { return }
            let target = URL.documentsDirectory.appending(path: "test-files", directoryHint: .isDirectory)
            try? FileManager.default.removeItem(at: target)
            try? FileManager.default.createDirectory(at: target, withIntermediateDirectories: true)
            for url in [try? Exporter.csv(record), try? Exporter.pdf(record) { _ in }, try? Exporter.bundle(record)].compactMap({ $0 }) {
                try? FileManager.default.copyItem(at: url, to: target.appending(path: url.lastPathComponent))
            }
        }
    }
    #endif

    // MARK: Helpers

    private static let isoFormatter = ISO8601DateFormatter()
    private static let isoFractional: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter
    }()

    private static func date(_ value: String?) -> Date? {
        guard let value else { return nil }
        return isoFormatter.date(from: value) ?? isoFractional.date(from: value)
    }

    /// Wall-clock text, which the Shortcut's Get Dates reads as local time.
    private static func stamp(_ ms: Double) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return formatter.string(from: Date(timeIntervalSince1970: ms / 1000))
    }

    private static func json(_ value: [String: Any]) -> Data {
        (try? JSONSerialization.data(withJSONObject: value)) ?? Data("{}".utf8)
    }
}
