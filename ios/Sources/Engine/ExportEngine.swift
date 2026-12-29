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
        static let spans = minMs...maxMs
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
    private var preload: Task<(keys: [SHA256Digest: Int], kinds: ExportProgress.Kinds), Never>?
    private var watcher: Task<Void, Never>?
    private var restarts = 0
    private var startedAt = Date.distantPast
    /// The app took a silent run for stopped; it may still be going, so it is left a while.
    private var isQuiet = false
    /// How long the app has been on screen with Shortcuts not yet heard from.
    private var opening: TimeInterval = 0
    /// Which export this is, for work that outlives the one it began with.
    private var export = UUID()
    /// The look for photos whose stretches are being worked out, before its first run.
    private var planning: UUID?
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
    /// How far back the next read goes. Kept until a read is over, so picking the wrong chat
    /// doesn't lose it.
    var reach = Reach.everything
    /// The reader paused the read, so nothing but the reader starts it again.
    private(set) var isHeld = false
    /// When this run first answered, and where the read was then: how fast it goes.
    private var pace: (at: Date, endMs: Double)?
    /// How long the rest should take at the pace so far. Only for a read with a day to stop
    /// at: how far a whole history goes back nobody knows until it ends.
    private(set) var timeLeft: TimeInterval?
    /// Files saved from this chat, whichever run brought them, by the second they were sent.
    private var files: [Int: [SavedAttachment]] = [:]
    private(set) var savedFiles = 0
    /// What the last look for photos and files came to, when there is something to say.
    private(set) var filesNote: String?
    let maker = FileMaker(name: "messages file")
    /// The last package made of this export, as the log has it: the number to write down stays
    /// on the screen after the package itself has been shared.
    private(set) var package: ExportLog.Entry?
    let exhibits = ExhibitList()
    /// The reader's own dates for the files, kept while they look at the other tab.
    var someDates = false
    var fromDate = Date()
    var toDate = Date()
    var chosenDays: ExportOptions.Days? { someDates ? ExportOptions.Days(from: fromDate, to: toDate) : nil }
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
    private static var lookedURL: URL { folder.appending(path: "looked.json") }
    private static var madeURL: URL { folder.appending(path: "made.json") }
    @ObservationIgnored private var store = ProgressStore(folder: ExportEngine.folder)
    @ObservationIgnored private let log = ExportLog(url: ExportEngine.folder.appending(path: "log.jsonl"))
    /// How the next file is made. The reader's choices are kept for the next export too, except
    /// what belongs to this chat alone.
    var options = ExportOptions.remembered(folder: ExportEngine.folder) {
        didSet { if options != oldValue { options.remember(folder: Self.folder) } }
    }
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
        guard progress.files?.isDone ?? true, savedFiles > 0 else { return false }
        let expected = attachmentsShown - photosOwed.count, missing = expected - savedFiles
        return missing >= 5 && missing * 5 >= expected
    }
    /// When the messages were sent that show a photo or file and that no look has gone back for:
    /// ones read since the last look, or outside the days it was for. Worked out from the
    /// messages themselves, so nothing that changes the chat can leave them out of reach.
    private(set) var photosOwed: [TimeInterval] = []
    /// The chat shows photos and none of them has been asked for yet.
    var hasNoPhotosYet: Bool { savedFiles == 0 && attachmentsShown > 0 && filesNote == nil && !(progress.files?.isDone ?? false) }
    /// The seconds of the messages a look has gone back for. Nil for an export from before
    /// this was kept: its last look says where it went.
    @ObservationIgnored private var looked: Set<Int>?
    /// The files made from this chat, newest first, with what a list of exhibits says about each.
    private(set) var madeFiles: [Made] = []
    /// A file is out there with numbers counted through the whole chat, which move when
    /// messages are added before them.
    var hasNumbersOut: Bool { madeFiles.contains(where: \.isWholeChat) }

    struct Made: Codable, Sendable, Identifiable {
        var exhibit: ExhibitList.Entry
        var format: ExportOptions.Format
        var isWholeChat: Bool
        var id: String { exhibit.sha256 }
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
            if saved.read > 0, !log.exists { log.add(.init(.startsLate)) }
            if phase == .finished {
                reviewing = Task { await review() }
                let url = log.url, export = export
                Task {
                    let last = await Task.detached { ExportLog.entries(url).last { $0.file?.manifest != nil } }.value
                    if package == nil, export == self.export { package = last }
                }
            }
        }
        receiver.onActivity = { [weak self] in Task { @MainActor in self?.lastDelivery = Date() } }
        receiver.start { request in await self.handle(request) }
        receiver.allow(token: progress.token)
        loadFiles()
        looked = Self.read([Int].self, Self.lookedURL).map(Set.init)
        madeFiles = Self.read([Made].self, Self.madeURL) ?? []
        run.onExpired = { [weak self] in self?.runStopped() }
        #if DEBUG
        // Drives the receiver with no Shortcut behind it: scripted requests in
        // the Simulator, which shares this Mac's loopback address.
        let arguments = ProcessInfo.processInfo.arguments
        // UI tests: start from nothing, with or without the Shortcut added.
        if arguments.contains("-ub-clear") {
            exhibits.clear()
            clear()
            ExportOptions.forgetLastMade()
            options = ExportOptions.remembered(folder: Self.folder)
            (shortcutAdded, pageOpened) = (false, false)
        }
        if arguments.contains("-ub-added") { shortcutAdded = true }
        if let token = Self.testToken {
            progress.token = token
            receiver.allow(token: token)
            // `-ub-idle` waits on the first screen for its Start export.
            if !arguments.contains("-ub-idle") {
                phase = .opening
                waitingSince = Date()
                watch()
            }
        }
        if arguments.contains("-ub-files") {
            startFilesForTest()
        }
        if arguments.contains("-ub-write-files") { writeTestFiles() }
        // The evidence package's own page, for the App Store pictures.
        if arguments.contains("-ub-package") { make(options.usual(.package), for: .show) }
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
        progress.floorMs = reach.floor().map { $0.timeIntervalSince1970 * 1000 }
        await launch()
    }

    func resume() async {
        restarts = 0
        await launch()
    }

    // MARK: Pausing and passing over

    /// Not while a look for photos is being planned: there is no run to pause yet, and no place
    /// to keep. Resumed, it would read messages and the photos would be forgotten.
    var canPause: Bool { phase == .reading || (phase == .opening && planning == nil) }

    /// Ends the run at its next request, with the place kept. The stretch it was in is not
    /// to blame, and is asked for again as it was.
    func pauseReading() {
        guard canPause else { return }
        receiver.allow(token: "")
        progress.token = ""
        progress.isOut = false
        progress.runRead = 0
        progress.files?.tries = 0
        run.finish()
        try? stream?.synchronize()
        relaunches = false
        guard hasStarted || progress.read > 0 else { return clear() }
        pause(because: "the person exporting paused it")
        isHeld = true
    }

    /// What "Skip this stretch" would pass over, once a stretch has ended a run more than once
    /// or been left waiting: skipping is for when trying again has not helped.
    var skippable: Stretch? {
        guard phase == .paused, !isHeld else { return nil }
        if let pass = progress.files {
            guard !pass.isDone, pass.tries > 1 || restarts > 0 else { return nil }
            return Stretch(from: pass.windows[pass.index].from, to: pass.windows[pass.index].to)
        }
        return progress.slow != nil || restarts > 0 ? progress.skippable : nil
    }

    /// The reader passes over what the read is stuck on. It is written down as their choice,
    /// is said on every file, and can be tried again once the rest is read.
    func skipStretch() async {
        guard let stretch = skippable else { return }
        if var pass = progress.files {
            progress.skipped.append(SkippedStretch(from: stretch.from, to: stretch.to, what: .files, byChoice: true))
            pass.index += 1
            pass.skipped += 1
            pass.tries = 0
            progress.files = pass
            log.add(.init(.skipped, stretch: stretch, note: "the person exporting chose to pass over its photos and files"))
        } else {
            guard let passed = progress.skip() else { return }
            progress.spanMs = progress.usualSpan(aim: Window.aim, in: Window.spans)
            log.add(.init(.skipped, stretch: passed, note: "the person exporting chose to pass over it"))
        }
        save()
        restarts = 0
        await launch()
    }

    /// Stretches no messages came from, and ones whose photos were given up on.
    var missedMessages: Int { progress.missed.count }
    var missedFiles: Int { progress.skipped.count { $0.what == .files } }
    /// Those of them the reader chose to pass over.
    var skippedFiles: Int { progress.skipped.count { $0.what == .files && $0.isByChoice } }

    /// Goes back for what was passed over and nothing else: the messages first, and their
    /// photos and files when only those are missing.
    func trySkippedAgain() async {
        guard phase == .finished, !maker.isBusy else { return }
        guard missedMessages > 0 else {
            let parts = progress.skipped.filter { $0.what == .files }
            return await fetchFiles { time in parts.contains { time * 1000 >= $0.from && time * 1000 <= $0.to } }
        }
        let count = missedMessages, pass = progress.files
        guard progress.beginSecondLook(spans: Window.spans, aim: Window.aim) else { return }
        retire(pass)
        log.add(.init(.secondLook, found: count))
        restarts = 0
        await launch()
    }

    /// On past the day the read was asked to stop at.
    func readFurther(to reach: Reach) async {
        guard phase == .finished, !maker.isBusy else { return }
        let floor = reach.floor(), pass = progress.files
        guard progress.readFurther(to: floor, spans: Window.spans, aim: Window.aim) else { return }
        retire(pass)
        log.add(.init(.further, note: floor.map(Self.day.string)))
        historyEdge = nil
        restarts = 0
        await launch()
    }

    private static let day = Exporter.fixed("yyyy-MM-dd")

    /// Deletes the saved photos and files and keeps the messages.
    func deleteFiles() {
        guard phase == .finished, !maker.isBusy, savedFiles > 0 else { return }
        log.add(.init(.filesDeleted, found: savedFiles))
        for url in [Self.savedFilesURL, Self.attachmentsFolder, Self.lookedURL] { try? FileManager.default.removeItem(at: url) }
        (files, savedFiles, filesNote) = ([:], 0, nil)
        (looked, photosOwed) = ([], [])
        progress.files = nil
        progress.skipped.removeAll { $0.what == .files }
        save()
        reviewing = Task { await review() }
    }

    // MARK: Whose messages

    /// The reader says whether another conversation is the same person. Yes adds it, and
    /// the stretch read without it is gone over again; no drops it for good.
    func answer(_ match: OtherChats.Match, same: Bool) {
        if question?.id == match.id { question = nil }
        lookalikes.removeAll { $0.id == match.id }
        guard same else {
            progress.refused.append(OtherChats.mark(match.id))
            log.add(.init(.keptApart))
            look()
            save()
            return
        }
        progress.confirmed.append(match.name)
        add(match.name, because: "the person exporting said it is the same person")
        save()
        if phase == .finished { Task { await readAgain() } }
    }

    /// The reader picks their own name, when the phone doesn't give it away, or takes the
    /// pick back.
    func pickReader(_ label: String?) {
        progress.picked = label
        log.add(.init(.picked, note: pickedName))
        save()
    }

    /// The name the reader picked as their own.
    var pickedName: String? {
        progress.picked.map { (progress.shown[$0] ?? $0).trimmingCharacters(in: .whitespacesAndNewlines) }
    }

    private func add(_ name: String, because why: String) {
        guard !Sides.matcher(progress.names)(name) else { return }
        log.add(.init(.joined, note: "\(name), because \(why)"))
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
        retire(progress.files)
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
        retire(progress.files)
        progress.finished = false
        progress.isCut = false
        goOver(down)
        progress.isOut = false
        restarts = 0
        await launch()
    }

    private func goOver(_ down: Double) {
        log.add(.init(.again, stretch: Stretch(from: down, to: progress.topMs)))
        progress.againMs = nil
        progress.stopMs = down
        progress.endMs = progress.topMs
        if progress.density > 0 { progress.spanMs = progress.usualSpan(aim: Window.aim, in: Window.spans) }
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
        for name in others.samePerson(names: progress.names, own: own) { add(name, because: "\(deviceName) signs its messages with this contact's name") }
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
        let readAt = progress.readAt ?? Date().timeIntervalSince1970
        let phone = progress.isWhole ? progress.phone : [:], days = progress.days, url = Self.recordsURL, export = export
        let floor = progress.floorMs.map { Date(timeIntervalSince1970: $0 / 1000) }
        try? stream?.synchronize()
        let looked = looked, saved = Set(files.keys), pass = progress.files, passedOver = progress.skipped.filter { $0.what == .files }
        let found = await Task.detached(priority: .userInitiated) {
            var shown = 0, owed: [TimeInterval] = [], seen: Set<Int> = []
            var reader = OneSided.Quotes.Reader()
            var kinds = ExportProgress.Kinds()
            try? MessageFile.forEach(in: url) { message in
                kinds.add(message, readAt: readAt)
                guard !message.isPending(readAt: readAt) else { return }
                shown += message.attachmentsShown
                if message.showsAttachment {
                    let second = Int(message.time), isSeen = looked?.contains(second) ?? pass?.hasLooked(at: message.time) ?? false
                    if looked == nil, isSeen { seen.insert(second) }
                    if !isSeen, !saved.contains(second), !passedOver.contains(where: { $0.from <= message.time * 1000 && message.time * 1000 <= $0.to }) { owed.append(message.time) }
                }
                reader.add(message, sides.side(of: message.label))
            }
            return (edge: PhoneHistory.edge(phone, chat: days, floor: floor), shown: shown, quotes: reader.quotes, kinds: kinds,
                    owed: owed.sorted(by: >), seen: seen)
        }.value
        guard phase == .finished, export == self.export else { return }
        historyEdge = found.edge
        attachmentsShown = found.shown
        // What a look that was stopped has still to do is on its own button.
        photosOwed = pass.map { pass in pass.isDone ? found.owed : found.owed.filter { !pass.plans(at: $0) } } ?? found.owed
        if self.looked == nil { remember(found.seen) }
        let isSettled = progress.settle(found.kinds)
        if progress.quotes != found.quotes || isSettled {
            progress.quotes = found.quotes
            save()
        }
    }

    /// Goes back through the chat for its photos and files. A separate run,
    /// because most exports don't want them and the text is read much faster
    /// without them.
    func fetchFiles(within dates: ClosedRange<TimeInterval>? = nil) async {
        await fetchFiles(dates.map { dates -> @Sendable (TimeInterval) -> Bool in { dates.contains($0) } })
    }

    /// The photos and files of the days the reader picked, or of all of them.
    func fetchChosenFiles() async {
        let days = someDates ? ExportRecord.days(from: fromDate, to: toDate) : nil
        await fetchFiles(within: days.map { $0.lowerBound...$0.upperBound })
    }

    /// Goes back for the photos and files no look has gone back for, and nothing else.
    func fetchOwedFiles() async {
        let owed = Set(photosOwed)
        guard !owed.isEmpty else { return }
        await fetchFiles { owed.contains($0) }
    }

    /// A look that is over, or that the read is about to go past. What it never got to is owed again.
    private func retire(_ pass: FilePass?) {
        progress.files = nil
        guard let pass else { return }
        if looked == nil {
            // The last look of an export from before this was kept: its files say where it went.
            remember(Set(files.keys))
        } else if let left = looked?.filter({ pass.plans(at: TimeInterval($0)) }), !left.isEmpty {
            remember(looked!.subtracting(left))
        }
    }

    private func remember(_ seconds: Set<Int>) {
        looked = seconds
        Self.write(seconds.sorted(), Self.lookedURL)
    }

    private static func read<T: Decodable>(_ type: T.Type, _ url: URL) -> T? {
        (try? Data(contentsOf: url)).flatMap { try? JSONDecoder().decode(type, from: $0) }
    }

    private static func write(_ value: some Encodable, _ url: URL) {
        guard let data = try? JSONEncoder().encode(value) else { return }
        try? data.write(to: url, options: [.atomic, .completeFileProtectionUnlessOpen])
    }

    private func fetchFiles(_ isWanted: (@Sendable (TimeInterval) -> Bool)?) async {
        guard phase == .finished, !maker.isBusy else { return }
        filesNote = nil
        restarts = 0
        // On from where the last look was stopped.
        // (1.3 wrote a stopped look down as done, so that one starts over.)
        if isWanted == nil, var pass = progress.files, pass.stoppedEarly, !pass.isDone {
            pass.stoppedEarly = false
            pass.tries = 0
            pass.deadInRow = 0
            progress.files = pass
            log.add(.init(.filesStarted, found: pass.windows.count - pass.index))
            return await launch()
        }
        // The wait for Shortcuts begins with the run, and not with what an earlier one left over.
        (phase, opening) = (.opening, 0)
        let export = export, plan = UUID()
        planning = plan
        try? stream?.synchronize()
        let url = Self.recordsURL, readAt = progress.readAt ?? Date().timeIntervalSince1970
        let passedOver = progress.skipped.filter { $0.what == .files }
        let (times, unasked) = await Task.detached(priority: .userInitiated) { () -> ([TimeInterval], [TimeInterval]) in
            var times: [TimeInterval] = [], unasked: [TimeInterval] = []
            // Only a message without text ever has a file: none of 2,370 saved from real
            // chats was anywhere else, and five of six stretches of a chat hold none.
            try? MessageFile.forEach(in: url) { message in
                guard message.showsAttachment, !message.isPending(readAt: readAt) else { return }
                if isWanted?(message.time) ?? true { times.append(message.time) }
                else if passedOver.contains(where: { $0.from <= message.time * 1000 && message.time * 1000 <= $0.to }) { unasked.append(message.time) }
            }
            return (times.sorted(by: >), unasked)
        }.value
        // Another look may have begun meanwhile, after this one was stopped.
        guard planning == plan else { return }
        planning = nil
        guard phase == .opening, export == self.export else { return }
        guard !times.isEmpty else {
            filesNote = isWanted == nil ? "No message in this chat shows a photo or file." : "No message from those dates shows a photo or file."
            phase = .finished
            return
        }
        planFiles(times, unasked: unasked)
        await launch()
    }

    /// The Shortcut takes files from one conversation name at a time: the chat's own, then
    /// any other it was found under. `unasked` are the moments in stretches passed over before
    /// that this look was not asked to go back for.
    private func planFiles(_ times: [TimeInterval], unasked: [TimeInterval]) {
        var pass = FilePass.plan(times: times)
        pass.names = progress.also
        retire(progress.files)
        remember((looked ?? Set(files.keys)).union(times.map { Int($0) }))
        progress.files = pass
        // Looked for again, so no longer left out.
        progress.skipped = progress.skipped.flatMap { $0.what == .files ? Self.left(of: $0, after: pass.windows, unasked: unasked) : [$0] }
        log.add(.init(.filesStarted, found: pass.windows.count))
    }

    /// What is still left out of a stretch once `windows` are looked through: the parts outside
    /// them that hold a photo or file.
    nonisolated static func left(of skip: SkippedStretch, after windows: [FilePass.Window], unasked: [TimeInterval]) -> [SkippedStretch] {
        let met = windows.filter { $0.from < skip.to && skip.from < $0.to }
        guard !met.isEmpty else { return [skip] }
        var parts = [Stretch(from: skip.from, to: skip.to)]
        for window in met {
            parts = parts.flatMap { part in
                guard window.from < part.to, part.from < window.to else { return [part] }
                return [Stretch(from: part.from, to: window.from), Stretch(from: window.to, to: part.to)].filter { $0.from < $0.to }
            }
        }
        return parts.filter { part in unasked.contains { part.from <= $0 * 1000 && $0 * 1000 <= part.to } }
            .map { SkippedStretch(from: $0.from, to: $0.to, what: .files, byChoice: skip.byChoice) }
    }

    /// Ends a run of attachments, whole or cut short, keeping what has arrived and the place.
    func stopFiles() {
        receiver.allow(token: "")
        if var pass = progress.files {
            pass.stoppedEarly = !pass.isDone
            progress.files = pass
            log.add(.init(.filesFinished, kept: savedFiles))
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
        (isHeld, pace, timeLeft) = (false, nil, nil)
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
        guard let failure = back.failure else { return hasStarted ? pause(because: "the run was stopped in Shortcuts") : clear() }
        // The stretch is not to blame, and is asked for again as it was.
        if failure.kind == .lost { progress.isOut = false }
        // One that Shortcuts could not get through is asked for in smaller pieces, right away.
        let canGoOn = failure.kind == .lost || failure.kind == .other
        if canGoOn, progress.density > 0 || progress.files != nil, restarts < Self.mostRestarts {
            restarts += 1
            log.add(.init(.paused, note: "the run ended early (\(failure.kind)), and is started again"))
            // This link has only just brought the app back to the screen.
            try? await Task.sleep(for: .seconds(1))
            guard back.run == progress.token, phase != .finished else { return }
            return await launch()
        }
        if hasStarted { pause(because: "the run ended early (\(failure.kind))") } else { clear() }
        errorLine = failure.text(shortcut: Self.shortcutName)
    }

    private func pause(isQuiet: Bool = false, because why: String) {
        // Before the phase: a run this app will start again keeps the screen on until then,
        // or the phone locks first and nobody does.
        self.isQuiet = isQuiet
        log.add(.init(.paused, note: why))
        phase = .paused
        waitingSince = nil
        save()
    }

    /// Stops reading and keeps what has arrived. A run still going is told so
    /// at its next request, by the token no longer matching.
    func finishNow() {
        receiver.allow(token: "")
        progress.finished = true
        progress.endSecondLook()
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
        log.add(.init(.finished, kept: messageCount, note: finishNote))
        phase = .finished
        reach = .everything
        (isHeld, timeLeft) = (false, nil)
        waitingSince = nil
        run.finish()
        try? stream?.synchronize()
        save()
        reviewing = Task { await review() }
    }

    /// How far the read got, and what kinds of message came, for the log.
    private var finishNote: String {
        let asked = progress.floorMs.map { Self.day.string(from: Date(timeIntervalSince1970: $0 / 1000)) }
        var parts = [progress.isWhole ? asked.map { "Read back to \($0), as far as was asked for" } ?? "The phone's history was read to its end"
                     : asked.map { "Stopped before \($0), which was as far as was asked for" } ?? "Stopped before the end of the phone's history"]
        let kinds = ExportedMessage.Kind.allCases.compactMap { kind in progress.kinds[kind.rawValue].map { "\(kind.rawValue) \($0)" } }
        if !kinds.isEmpty { parts.append("Kinds: " + kinds.joined(separator: ", ")) }
        if progress.scheduled > 0 { parts.append("Not sent yet: \(progress.scheduled)") }
        return parts.joined(separator: ". ")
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
        for url in [Self.recordsURL, Self.savedFilesURL, Self.attachmentsFolder, Self.lookedURL, Self.madeURL] {
            try? FileManager.default.removeItem(at: url)
        }
        store.clear()
        log.clear()
        options = options.forAnyChat
        ExportOptions.forget(folder: Self.folder)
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
        (isHeld, pace, timeLeft) = (false, nil, nil)
        others = OtherChats()
        question = nil
        lookalikes = []
        historyEdge = nil
        attachmentsShown = 0
        (looked, photosOwed, madeFiles) = ([], [], [])
        keepsGoing = false
        files = [:]
        savedFiles = 0
        filesNote = nil
        package = nil
        relaunches = false
        errorLine = nil
        sitting?.loading.cancel()
        (sitting, isSitting) = (nil, false)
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
        pause(because: "iOS ended the run in the background")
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
            if opening > Self.quietLimit { pause(because: "Shortcuts didn't start") }
        case .reading:
            run.tick()
            let limit = waitingSince != nil && progress.slow == nil ? Self.firstReadLimit : Self.quietLimit
            if silence > limit { pause(isQuiet: true, because: "nothing had come from Shortcuts for a while") }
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

    func receive(_ request: LocalReceiver.Request) async -> Data {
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
        if progress.endMs == 0 {
            log.add(.init(.began, note: progress.chat + (progress.floorMs.map { ", from \(Self.day.string(from: Date(timeIntervalSince1970: $0 / 1000))) on, as was asked for" } ?? "")))
        }
        log.add(.init(.run, versions: ExportLog.versions(shortcut: body["shortcutVersion"].map { "\($0)" })))
        if progress.files != nil { return await beginFiles() }
        let zone = TimeZone.current.identifier
        if !progress.zones.contains(zone) { progress.zones.append(zone) }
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
            guard isRepeat else { return retried(window, "a run ended inside it") }
            // Going over the top again can meet the same place: one stretch, said once.
            let met = progress.gaps.filter { $0.from < window.to && window.from < $0.to } + [window]
            progress.gaps.removeAll { $0.from < window.to && window.from < $0.to }
            progress.gaps.append(Stretch(from: met.map(\.from).min()!, to: met.map(\.to).max()!))
            progress.gapsInRow += 1
            log.add(.init(.gap, stretch: window))
            progress.spanMs = max(Window.splitMinMs, ((slow.to - slow.from) / Window.retreat / 1000).rounded() * 1000)
            move(past: span)
        } else {
            retried(window, "a run ended inside it, so it is read in smaller pieces")
            progress.spanMs = max(Window.splitMinMs, (span / Window.retreat / 1000).rounded() * 1000)
        }
    }

    private func retried(_ stretch: Stretch, _ why: String) { log.add(.init(.retried, stretch: stretch, note: why)) }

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
        let stretch = Stretch(from: progress.endMs - progress.spanMs, to: progress.endMs)
        if !isAsked, progress.strays < 2 {
            progress.strays += 1
            let kept = window.isAligned ? try? keep(window, isChosen) : nil
            log.add(.init(.retried, stretch: stretch, found: n, kept: kept, note: "another stretch came in its place"))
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
                retried(stretch, "its messages did not line up, so it is read in smaller pieces")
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
            retried(stretch, "it held \(n) messages, close to the most iOS returns, so it is read in smaller pieces")
            progress.density = max(progress.density, Double(Window.full) / progress.spanMs)
            progress.spanMs = max(Window.minMs, (progress.spanMs / 3).rounded())
            let reply = next()
            save()
            return Self.json(reply)
        }
        let isUsable = window.isAligned || !holdsChat || isPassed
        var kept = 0
        if window.isAligned && n > 0 {
            do { kept = try keep(window, isChosen, isSettled: isSettled) } catch {
                retried(stretch, "its messages could not be saved")
                // Nothing of it counts; the same stretch is asked for again.
                errorLine = Self.unsaved(error)
                let reply = next()
                save()
                return Self.json(reply)
            }
        }
        log.add(.init(.read, stretch: stretch, found: n, kept: kept, note: isPassed ? "its messages could not be read" : nil))
        errorLine = nil
        restarts = 0
        progress.gapsInRow = 0
        // What comes the first time, and not what is gone over again.
        let isNew = progress.stopMs == nil || progress.secondLook != nil
        if isNew { progress.read += n }
        if looksLikeGroup {
            // Nothing of a group chat is kept; the run is told to finish, and the
            // finish reply ends it (the token no longer matches).
            clear()
            errorLine = Self.groupMessage
            return Self.json(Self.over)
        }
        if !isUsable { progress.unread += n }
        if n >= Window.ceiling, isNew { progress.capped += 1 }
        if isNew {
            for time in window.times where time.count >= 10 { progress.phone[String(time.prefix(10)), default: 0] += 1 }
        }
        let readSpanMs = progress.spanMs
        let isSlow = progress.slow != nil
        move(past: readSpanMs)
        // After the move: a name found now was not known when this window was kept.
        look()
        if progress.endMs <= progress.targetMs {
            // Cut to fit where the read ends, this one says nothing about how busy the phone is.
        } else if !isSlow, n == 0 {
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
        keepPace()
        var subtitle = "\(messageCount.formatted()) messages"
        if let back = reachedBack { subtitle += " · back to \(back.formatted(.dateTime.month(.abbreviated).year()))" }
        run.report(fraction: progress.fraction, title: runTitle, subtitle: subtitle)
    }

    private func keepPace() {
        guard progress.floorMs != nil, progress.stopMs == nil else { return timeLeft = nil }
        guard let pace else { return pace = (Date(), progress.endMs) }
        let spent = -pace.at.timeIntervalSinceNow, covered = pace.endMs - progress.endMs, rest = progress.endMs - progress.bottomMs
        // A minute in, or a tenth of the way: sooner, it says one thing and then another.
        guard covered > 0, spent > 60 || (spent > 10 && covered * 9 > rest) else { return }
        timeLeft = spent * rest / covered
    }

    /// What the Shortcut should do now: read the next window, start itself again first, or finish.
    private func next() -> [String: Any] {
        if progress.endMs <= progress.targetMs, !progress.nextPart(spans: Window.spans, aim: Window.aim) {
            if progress.stopMs == nil { progress.isWhole = true }
            guard let down = progress.againMs, down < progress.topMs else {
                progress.isOut = false
                return Self.over
            }
            goOver(down)
        }
        // Not past the day that was chosen, nor into what a second look has already.
        if progress.floorMs != nil || progress.secondLook != nil { progress.spanMs = min(progress.spanMs, progress.endMs - progress.targetMs) }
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
    @discardableResult
    private func keep(_ window: Columns, _ isChosen: (String) -> Bool, isSettled: Bool = false) throws -> Int {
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
            // From before the day the reader chose, in the second the read ends with.
            if progress.isTooOld(time) { continue }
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
        let readAt = progress.readAt ?? Date().timeIntervalSince1970
        for (key, message) in fresh {
            stored[key, default: 0] += 1
            progress.kinds[message.type.rawValue, default: 0] += 1
            // Nobody has sent it yet. It is kept, and is no part of the conversation.
            if message.isPending(readAt: readAt) { progress.scheduled += 1; continue }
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
        return fresh.count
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
        let url = Self.recordsURL, readAt = progress.readAt ?? Date().timeIntervalSince1970
        preload = Task.detached(priority: .userInitiated) {
            var keys: [SHA256Digest: Int] = [:]
            var kinds = ExportProgress.Kinds()
            try? MessageFile.forEach(in: url) { message in
                keys[ExportEngine.key(message), default: 0] += 1
                kinds.add(message, readAt: readAt)
            }
            return (keys, kinds)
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
        let found = await preload.value
        // Deleted meanwhile: these are not the next export's.
        guard export == self.export else { return }
        self.preload = nil
        // A batch kept while this was loading is already in `stored`; the file had it too.
        if stored.isEmpty { stored = found.keys }
        if progress.settle(found.kinds) { save() }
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
                progress.skipped.append(SkippedStretch(from: window.from, to: window.to, what: .files))
                log.add(.init(.skipped, stretch: Stretch(from: window.from, to: window.to), note: "Shortcuts stopped on a photo or file there each time"))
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
        if let window { log.add(.init(.readFiles, stretch: Stretch(from: window.from, to: window.to), found: Int("\(body["n"] ?? 0)"))) }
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
        if files[second]?.contains(where: { $0.bytes == bytes && Exporter.plainName($0.file).hasSuffix(name) }) == true { return ok }
        let target = folder.appending(path: name)
        // On a Mac or a PC, "IMG.jpg" and "img.jpg" can't be in one folder: one would replace the other.
        let isTaken = FileManager.default.fileExists(atPath: target.path) || files[second]?.contains { $0.file.lowercased() == name.lowercased() } == true
        let unique = isTaken ? folder.appending(path: "\(UUID().uuidString.prefix(6))-\(name)") : target
        guard (try? FileManager.default.moveItem(at: temp, to: unique)) != nil else { return ok }
        try? FileManager.default.setAttributes([.protectionKey: FileProtectionType.completeUnlessOpen], ofItemAtPath: unique.path)
        append(SavedAttachment(time: date.timeIntervalSince1970, file: unique.lastPathComponent, bytes: bytes, name: header("x-unbubble-name")))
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
        let safe = Exporter.plainName(original).trimmingCharacters(in: .whitespaces)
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

    /// Deletes the finished files that are still in the app. Copies saved or shared stay where they went.
    func deleteMadeFiles() {
        guard !maker.isBusy else { return }
        maker.cancel()
        for folder in [TemporaryFiles.messages, TemporaryFiles.checking, TemporaryFiles.handedOver] { TemporaryFiles.empty(folder) }
    }

    /// What a file is made from. Cheap, and on the main actor: the reading itself is
    /// `ExportRecord.load`, which runs off it.
    func recordSource() -> ExportRecord.Source {
        try? stream?.synchronize()
        return ExportRecord.Source(chat: progress.chat, sides: sides, oneSided: oneSided,
                                   messagesURL: Self.recordsURL, attachmentsURL: Self.savedFilesURL,
                                   unread: progress.unread, capped: progress.capped, gaps: progress.gaps,
                                   stoppedAt: progress.isCut ? Date(timeIntervalSince1970: progress.endMs / 1000) : nil,
                                   readAt: progress.readAt.map(Date.init(timeIntervalSince1970:)), owedName: owedName,
                                   skipped: progress.skipped, floor: progress.floorMs.map { Date(timeIntervalSince1970: $0 / 1000) },
                                   names: progress.names, details: progress.details, historyEdge: historyEdge,
                                   phoneZones: progress.zones.compactMap(TimeZone.init(identifier:)))
    }

    /// The chat as the export screen holds it while it is open: read from disk once, and with
    /// what was measured of it. Every preview, and the file made from the screen, start from it.
    struct Sitting: Sendable {
        fileprivate let source: ExportRecord.Source
        fileprivate let sizes: [Int]
        fileprivate let loading: Task<ExportRecord, Error>
        fileprivate let measurements = Measurements()
    }
    @ObservationIgnored private var sitting: Sitting?
    @ObservationIgnored private var isSitting = false

    /// The export screen has opened.
    func beginSitting() { isSitting = true }

    /// It has closed. What a file is being made from stays until that is made, and no longer.
    func endSitting() {
        isSitting = false
        if !maker.isBusy { sitting?.loading.cancel() }
        sitting = nil
    }

    /// The finished read, from the export screen's if that is still how things are.
    private func seated(_ held: Sitting? = nil) async throws -> (record: ExportRecord, measurements: Measurements?) {
        // What it says about one side missing comes from going through the same file.
        await reviewing?.value
        try Task.checkCancellation()
        let source = recordSource()
        let load = { Task.detached(priority: .userInitiated) { try ExportRecord.load(source) } }
        let sizes = [source.messagesURL, source.attachmentsURL].map(StorageUse.size)
        // The one a file was asked for from, which the screen itself no longer needs.
        if let held, held.source == source, held.sizes == sizes, let record = try? await held.loading.value { return (record, held.measurements) }
        guard isSitting else {
            let loading = load()
            return (try await withTaskCancellationHandler { try await loading.value } onCancel: { loading.cancel() }, nil)
        }
        // A detail added under People, another name for the reader, a photo: then it is read anew.
        if sitting?.source != source || sitting?.sizes != sizes {
            sitting?.loading.cancel()
            sitting = Sitting(source: source, sizes: sizes, loading: load())
        }
        let sitting = sitting!
        do { return (try await sitting.loading.value, sitting.measurements) } catch {
            // The next one tries again.
            if self.sitting?.loading == sitting.loading { self.sitting = nil }
            throw error
        }
    }

    /// The finished read, read from disk off the main thread.
    func record() async throws -> ExportRecord { try await seated().record }

    /// The finished read as a file is made from it.
    func document(_ options: ExportOptions, from held: Sitting? = nil) async throws -> ExportDocument {
        let (record, measurements) = try await seated(held)
        let url = log.url, maker = ExportLog.versions(shortcut: nil)
        return await Task.detached(priority: .userInitiated) {
            ExportDocument(record, options: options, log: ExportLog.entries(url), maker: maker, measurements: measurements)
        }.value
    }

    /// The first of a file, before it is made. Nothing is kept or written down. `soon` has the
    /// first pages of a long one before they have been counted.
    nonisolated func preview(_ options: ExportOptions, soon: @escaping @Sendable (ExportPreview) -> Void = { _ in }) async throws -> ExportPreview {
        let document = try await document(ExportPreview.options(options))
        let work = Task.detached(priority: .userInitiated) { try ExportPreview.make(document, soon: soon) }
        return try await withTaskCancellationHandler { try await work.value } onCancel: { work.cancel() }
    }

    /// The messages as they are pasted, and how many there are.
    nonisolated func copied(_ options: ExportOptions) async throws -> (text: String, count: Int) {
        let document = try await document(options)
        guard document.count > 0 else { throw Exporter.Failure.nothing }
        return await Task.detached(priority: .userInitiated) { (Exporter.copied(document), document.count) }.value
    }

    /// Makes a file and hands it over. A package opens its result, where its number is. It is
    /// written down as made once it is there to be handed over, and not before.
    func make(_ options: ExportOptions, for handOff: FileMaker.HandOff? = nil) {
        let export = export, sitting = sitting
        maker.make(options.format.title, for: handOff ?? (options.format == .package ? .show : .share), commit: { [weak self] in self?.wrote($0, of: export) }) {
            report in try await self.file(options, from: sitting, progress: report)
        }
    }

    /// Makes one file, with what the log and the list of exhibits are to say about it.
    nonisolated func file(_ options: ExportOptions, from sitting: Sitting? = nil, progress: @escaping @Sendable (Double) -> Void) async throws -> ExportFile {
        let document = try await document(options, from: sitting)
        var file = try Exporter.file(document, progress: progress)
        let url = file.url, sum = try Exporter.fingerprint(of: url), isEmpty = document.count == 0, options = document.options
        file.photos = Self.photos(document, file: file)
        file.isWholeChat = options.numbering == .wholeChat
        file.exhibit = Self.exhibit(document, file: file, sha256: sum)
        file.facts = Declaration.facts(document, file: file, sha256: sum)
        file.made = ExportLog.MadeFile(
            format: options.format.rawValue, bytes: (try? FileManager.default.attributesOfItem(atPath: url.path)[.size] as? Int) ?? 0,
            sha256: sum, manifest: file.manifest, list: file.list, messages: document.count, first: isEmpty ? nil : document[0].wholeNumber,
            last: isEmpty ? nil : document[document.count - 1].wholeNumber, days: options.days, options: options.forAnyChat)
        return file
    }

    /// How many photos and files went into a file that holds them, and how many of those its
    /// messages show did not.
    nonisolated private static func photos(_ document: ExportDocument, file: ExportFile) -> ExportFile.Photos? {
        guard document.options.holdsPhotos else { return nil }
        let saved = document.record.attachments.values.joined(), kept = saved.count { FileManager.default.isReadableFile(atPath: $0.url.path) }
        // A message can show one photo and bring two, so it is counted message by message.
        let missing = (0..<document.count).reduce(0) { sum, index in
            let item = document[index]
            return sum + max(0, item.message.attachmentsShown - (document.record.attachments[index]?.count ?? 0))
        }
        return .init(added: kept, missing: missing + saved.count - kept)
    }

    /// What the list of exhibits would say about a file.
    nonisolated private static func exhibit(_ document: ExportDocument, file: ExportFile, sha256: String) -> ExhibitList.Entry? {
        guard document.count > 0 else { return nil }
        let options = document.options
        return .init(label: ExhibitList.plain(options.exhibit), conversation: document.record.chat, first: document.span?.first, last: document.span?.last,
                     timeZone: document.zone.identifier, messages: document.count, firstNumber: document[0].number, lastNumber: document[document.count - 1].number,
                     pages: file.pages, bates: file.pages == nil ? nil : options.bates, file: file.url.lastPathComponent, sha256: sha256, manifest: file.manifest, list: file.list,
                     madeAt: Date().timeIntervalSince1970, caseName: options.caseName, caseNumber: options.caseNumber, preparedBy: options.exporter)
    }

    /// A draft about a file this app has just made. None while drafts are switched off.
    nonisolated func declaration(_ kind: Declaration.Kind, about file: ExportFile, as form: Declaration.Form) async throws -> ExportFile {
        guard Declaration.isOn else { throw Declaration.Failure.off }
        guard let facts = file.facts else { throw Exporter.Failure.nothing }
        return try Declaration.file(kind, facts, as: form)
    }

    /// Nothing is added to the log of an export that was deleted meanwhile.
    private func wrote(_ made: ExportFile, of export: UUID) {
        guard export == self.export, let file = made.made else { return }
        let entry = ExportLog.Entry(.fileMade, versions: ExportLog.versions(shortcut: nil), file: file)
        log.add(entry)
        if file.manifest != nil { package = entry }
        guard let exhibit = made.exhibit, let format = ExportOptions.Format(rawValue: file.format) else { return }
        // The same bytes made again are the same file.
        madeFiles = [Made(exhibit: exhibit, format: format, isWholeChat: made.isWholeChat)] + madeFiles.filter { $0.id != exhibit.sha256 }.prefix(199)
        Self.write(madeFiles, Self.madeURL)
    }

    // MARK: People

    /// The names in this chat that could be the reader's: every sender but the ones the chat
    /// itself goes by. More than one, and the app may have taken the wrong one.
    var readerChoices: [(label: String, name: String, messages: Int)] {
        let isChat = Sides.matcher(progress.names)
        return progress.labels.filter { !$0.key.isEmpty && $0.key != Sides.noSender && !isChat($0.key) }
            .sorted { ($0.value, $1.key) > ($1.value, $0.key) }
            .map { ($0.key, (progress.shown[$0.key] ?? $0.key).trimmingCharacters(in: .whitespacesAndNewlines), $0.value) }
    }

    /// The names on one side's messages, busiest first, with how each is known.
    func names(of side: Sides.Side) -> [(name: String, messages: Int, basis: Sides.Basis)] {
        let sides = sides
        return progress.labels.filter { sides.side(of: $0.key) == side }.sorted { ($0.value, $1.key) > ($1.value, $0.key) }.map { label, count in
            let shown = label == Sides.noSender ? "" : (progress.shown[label] ?? label).trimmingCharacters(in: .whitespacesAndNewlines)
            return (shown, count, side == .unknown ? .unknown : sides.basis(of: shown))
        }
    }

    /// The numbers and emails known for a person, and where each came from.
    func details(of side: Sides.Side) -> [PersonDetail] { (messagesDetails + progress.details).filter { $0.side == side } }

    /// What the messages themselves carry: a sender or a conversation that is a number or an email.
    private var messagesDetails: [PersonDetail] {
        let sides = sides
        let senders = progress.labels.keys.sorted().map { (label: progress.shown[$0] ?? $0, side: sides.side(of: $0)) }
        let chat = progress.names.map { (label: $0, side: Sides.Side.them) }
        var found: [PersonDetail] = []
        for (label, side) in chat + senders where side != .unknown && Sides.isHandle(Sides.normalized(label)) && !found.contains(where: { Sides.isSame($0.value, label) }) {
            found.append(PersonDetail(side: side, value: label.trimmingCharacters(in: .whitespacesAndNewlines), source: .messages))
        }
        return found
    }

    /// Adds what the reader typed, or tapped on a card in Contacts. It changes no message and
    /// no side: it is printed beside the person's name, with where it came from.
    @discardableResult
    func addDetail(_ typed: String, to side: Sides.Side, from source: PersonDetail.Source) -> PersonEntry.Outcome {
        let outcome = PersonEntry.add(typed, to: side, source: source, in: &progress.details, known: messagesDetails)
        if case .added(let detail) = outcome { write(detail, .detailAdded) }
        return outcome
    }

    /// Takes off one the reader added. What came with the messages stays.
    func removeDetail(_ detail: PersonDetail) {
        guard detail.source != .messages, progress.details.contains(detail) else { return }
        PersonEntry.remove(detail, from: &progress.details)
        write(detail, .detailRemoved)
    }

    /// The log goes along in a package, so it says that something was added and not what: a
    /// number typed by mistake and taken off again is nobody's business.
    private func write(_ detail: PersonDetail, _ event: ExportLog.Event) {
        let what = detail.value.contains("@") ? "an email" : "a number"
        let whom = detail.side == .me ? "the \(deviceName)'s owner" : "the other person"
        log.add(.init(event, note: "\(what) for \(whom), \(detail.source == .contacts ? "picked from Contacts" : "typed in")"))
        save()
    }

    #if DEBUG
    /// `-ub-token x`: a test plays the Shortcut itself, under a token it chose.
    static var testToken: String? = {
        let arguments = ProcessInfo.processInfo.arguments
        guard let index = arguments.firstIndex(of: "-ub-token"), index + 1 < arguments.count else { return nil }
        return arguments[index + 1]
    }()

    private func startFilesForTest() {
        guard let messages = try? readMessages() else { return }
        planFiles(messages.reversed().filter(\.showsAttachment).map(\.time), unasked: [])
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
