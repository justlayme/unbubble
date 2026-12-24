import StoreKit
import SwiftUI

struct RootView: View {
    @Environment(ExportEngine.self) private var engine
    @Environment(NotesEngine.self) private var notes
    /// Messages or Notes. Each keeps its own export; this picks which one is shown.
    @AppStorage("ub.source") private var sourceName = ExportSource.messages.rawValue

    private var source: ExportSource { ExportSource(rawValue: sourceName) ?? .messages }

    /// The picker steps aside while an export is under way, so the reading screen stays
    /// on what it's doing.
    private var showsPicker: Bool {
        switch source {
        case .messages: engine.phase != .opening && engine.phase != .reading
        case .notes: notes.phase != .opening && notes.phase != .reading
        }
    }

    private var errorLine: String? { source == .messages ? engine.errorLine : notes.errorLine }
    /// The file being made, from either export.
    private var maker: FileMaker? { [engine.maker, notes.maker].first { $0.isBusy || $0.failure != nil || $0.ready != nil } }
    @Environment(\.dynamicTypeSize) private var textSize
    @Environment(\.verticalSizeClass) private var height
    /// The screen's own margin under the pinned bar: the home indicator's, or none.
    @State private var footInset: CGFloat = 0
    /// How far below the safe area the window's own buttons reach, when an iPad shows the app
    /// in a window. Read out here: inside the scroll view the system reports no corner at all.
    @State private var windowButtons: CGFloat = 0
    @State private var scroll = ScrollPosition(edge: .top)

    var body: some View {
        ZStack {
            Theme.ground.ignoresSafeArea()
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    if showsPicker {
                        SourcePicker(source: Binding(get: { source }, set: { sourceName = $0.rawValue }))
                    }
                    if let line = errorLine {
                        Text(line).font(.subheadline.weight(.semibold)).foregroundStyle(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("error-line")
                    }
                    switch source {
                    case .messages:
                        switch engine.phase {
                        case .idle: HomeView()
                        case .opening, .reading, .paused: ReadingView()
                        case .finished: FinishedView()
                        }
                    case .notes:
                        switch notes.phase {
                        case .idle: NotesHomeView()
                        case .opening, .reading, .paused: NotesReadingView()
                        case .finished: NotesFinishedView()
                        }
                    }
                }
                .modifier(Column(top: max(14, windowButtons)))
            }
            .scrollPosition($scroll)
            .scrollBounceBehavior(.basedOnSize)
            .safeAreaInset(edge: .bottom, spacing: 0) { bar }
        }
        .onGeometryChange(for: CGFloat.self) { $0.safeAreaInsets.bottom } action: { footInset = $0 }
        .onGeometryChange(for: CGFloat.self) { $0.containerCornerInsets.topLeading.height - $0.safeAreaInsets.top } action: { windowButtons = $0 }
        .foregroundStyle(Theme.ink)
        .shares(engine.maker)
        .shares(notes.maker)
        // A new screen (home, reading, finished) starts at its top, wherever the last one was
        // scrolled to: deleting an export at the foot of the page left the first screen halfway
        // down. VoiceOver's focus moves there too, and a line that appears in orange is read out.
        .onChange(of: screen) { _, _ in
            scroll.scrollTo(edge: .top)
            AccessibilityNotification.ScreenChanged(nil).post()
        }
        .onChange(of: errorLine) { _, line in
            if let line { AccessibilityNotification.Announcement(line).post() }
        }
        .onChange(of: engine.question?.id) { _, id in
            if id != nil, let match = engine.question {
                AccessibilityNotification.Announcement("Is \(match.name) also \(engine.chatName)?").post()
            }
        }
        // An export that starts or comes back shows itself.
        .onChange(of: notes.phase) { _, phase in
            if phase == .opening || phase == .reading { sourceName = ExportSource.notes.rawValue }
        }
        .onChange(of: engine.phase) { _, phase in
            if phase == .opening || phase == .reading { sourceName = ExportSource.messages.rawValue }
        }
    }

    /// What stays at the foot of the screen: a file being made, or the way to start. At the
    /// accessibility text sizes the start is on the page instead: it would cover it.
    @ViewBuilder private var bar: some View {
        if let maker {
            pinned { FileBar(maker: maker) }
        } else if textSize.pinsStart {
            switch source {
            case .messages where engine.phase == .idle && canExportOnThisIOS:
                pinned { StartBar(title: "Start export", isFirst: engine.opensPageFirst, showsNotice: height != .compact, compactNotice: true) { Task { await engine.start() } } }
            case .notes where notes.phase == .idle:
                pinned { StartBar(title: "Start notes export", isFirst: notes.opensPageFirst, setting: notes.setting, showsNotice: height != .compact, compactNotice: true) { Task { await notes.start() } } }
            default: EmptyView()
            }
        }
    }

    private func pinned(@ViewBuilder _ content: () -> some View) -> some View {
        VStack(spacing: 0) {
            Seam()
            // Under the bar a phone with a home indicator keeps its own margin (34 pt in
            // portrait), so 4 pt is enough there. With none (iPhone SE, an iPad with a Home
            // button) the bar ends at the screen's edge, and keeps 14 pt off it.
            content().modifier(Column(top: 10, bottom: max(4, 14 - footInset)))
        }
        .background(Theme.ground)
    }

    private var screen: Int {
        let phase: Int = switch source {
        case .messages:
            switch engine.phase { case .idle: 0; case .opening, .reading, .paused: 1; case .finished: 2 }
        case .notes:
            switch notes.phase { case .idle: 0; case .opening, .reading, .paused: 1; case .finished: 2 }
        }
        return phase + (source == .notes ? 10 : 0)
    }
}

/// One readable column at any width: an iPhone in either orientation, an iPad at full, half
/// or a third of the screen, a resized window.
private struct Column: ViewModifier {
    var top: CGFloat = 14
    var bottom: CGFloat = 14

    func body(content: Content) -> some View {
        content
            .frame(maxWidth: 600, alignment: .leading)
            .padding(.horizontal, 22)
            .padding(.top, top)
            .padding(.bottom, bottom)
            .frame(maxWidth: .infinity)
    }
}

/// The system rating sheet, asked at most once per app version.
///
/// Asked once the export has done its job: a file saved or sent from the share
/// sheet. Not when the finished screen opens, where it covered the export
/// options and the Grey Mirror and Textimony cards before the reader had their
/// file. iOS shows the sheet three times a year at most, so one good moment
/// beats two. A share to another app (The Grey Mirror) leaves Unbubble in the
/// background, where iOS shows nothing: the ask waits for the reader to come
/// back, and only an ask that could be shown counts as used.
enum ReviewAsk {
    static func once(_ key: String, after delay: Double = 1.5, _ ask: @escaping @MainActor () -> Void) {
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0"
        guard UserDefaults.standard.string(forKey: key) != version else { return }
        Task { @MainActor in
            try? await Task.sleep(for: .seconds(delay))
            if UIApplication.shared.applicationState != .active {
                for await _ in NotificationCenter.default.notifications(named: UIApplication.didBecomeActiveNotification) { break }
                try? await Task.sleep(for: .seconds(1))
            }
            guard UserDefaults.standard.string(forKey: key) != version else { return }
            UserDefaults.standard.set(version, forKey: key)
            ask()
        }
    }
}

/// Find Messages and Find Conversations arrived in iOS 26. Unbubble Export (1)
/// stopped there once a conversation was picked (it read the recipients, which
/// fails on iOS 26); Unbubble Export 2 and 3 do not, so iOS 26 can export again.
let minimumExportIOS = 26
var canExportOnThisIOS: Bool { ProcessInfo.processInfo.operatingSystemVersion.majorVersion >= minimumExportIOS }

private struct HomeView: View {
    @Environment(ExportEngine.self) private var engine
    @Environment(\.dynamicTypeSize) private var textSize
    @Environment(\.verticalSizeClass) private var height

    var body: some View {
        PixelMark(alive: true).frame(height: 132).frame(maxWidth: .infinity).padding(.top, 6)
        Text("Get your messages out of their bubbles.")
            .modifier(ScaledFont(38, weight: .semibold, relativeTo: .largeTitle)).tracking(-0.7)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
        Text("Export a whole conversation as a printable PDF or a spreadsheet, with every date and time. No computer, and it all stays on your \(deviceName).")
            .foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        Text("Open source, with no subscription, no account and no tracking.")
            .fontWeight(.semibold).fixedSize(horizontal: false, vertical: true)
        SmallLabel(text: "From the makers of The Grey Mirror", color: Theme.signal)
        if canExportOnThisIOS { steps } else { needsUpdate }
    }

    // Starting would only end in Shortcuts' error, so say what to do instead.
    private var needsUpdate: some View {
        VStack(alignment: .leading, spacing: 10) {
            Seam()
            Text("NEEDS iOS \(minimumExportIOS) OR LATER").labelFont().foregroundStyle(.orange)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityLabel("Needs iOS \(minimumExportIOS) or later")
                .accessibilityAddTraits(.isHeader)
            Text("This \(deviceName) is on iOS \(ProcessInfo.processInfo.operatingSystemVersion.majorVersion), where Apple's Messages actions in Shortcuts stop with an error as soon as you pick a conversation.")
                .font(.subheadline).fixedSize(horizontal: false, vertical: true)
            Text("Update for free in Settings > General > Software Update, then open Unbubble again. If this \(deviceName) can't update to iOS \(minimumExportIOS), plug it into a Windows PC and use the free Unbubble app for Windows instead.")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            Seam()
        }
    }

    @ViewBuilder private var steps: some View {
        if !textSize.pinsStart {
            StartBar(title: "Start export", isFirst: engine.opensPageFirst) { Task { await engine.start() } }
        }
        VStack(spacing: 0) {
            Seam()
            StepRow(number: "01", title: "Add the Shortcut",
                    detail: "Apple only lets Shortcuts read Messages. The first time, Start export opens Apple's page for it: tap Add Shortcut, then ◀\u{00A0}Unbubble at the top left to come back. You only do this once.",
                    done: engine.shortcutAdded)
            Seam()
            StepRow(number: "02", title: "Pick a conversation",
                    detail: "Shortcuts asks which chat: choose a one-to-one conversation. Tap Always Allow whenever \(deviceName) asks, never Don't Allow.")
            Seam()
            StepRow(number: "03", title: "Keep this screen open",
                    detail: "Unlocked and plugged in while Unbubble reads. Shortcuts may flash up now and then and brings you back.")
            Seam()
        }
        if height == .compact, textSize.pinsStart { LoopbackNotice() }
        if !engine.opensPageFirst {
            AddAgainButton(title: "Add the Shortcut again", shortcut: ExportEngine.shortcutName) { Task { await engine.addShortcut() } }
        }
        HelpLinks()
    }
}

/// Where to read more. Opened in Safari: Unbubble itself makes no internet connection.
struct HelpLinks: View {
    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 24) { links }
            VStack(alignment: .leading, spacing: 0) { links }
        }
        .font(.footnote).foregroundStyle(Theme.soft)
    }

    @ViewBuilder private var links: some View {
        Link(destination: URL(string: "https://thegreymirror.com/grey-mirror/unbubble")!) { FootnoteLabel(text: "Help") }
        Link(destination: URL(string: "https://github.com/justlayme/unbubble/blob/main/ios/PRIVACY.md")!) { FootnoteLabel(text: "Privacy") }
        Link(destination: URL(string: "https://github.com/justlayme/unbubble")!) { FootnoteLabel(text: "Source code") }
    }
}

private struct ReadingView: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        Wordmark()
        VStack(alignment: .leading, spacing: 8) {
            SmallLabel(text: title, color: engine.phase == .paused ? .orange : Theme.signal)
                .accessibilityAddTraits(.isHeader)
            if count > 0 {
                // The count and what it counts, read as one, and kept current for VoiceOver.
                VStack(alignment: .leading, spacing: 8) {
                    PixelText(text: count.formatted(), live: engine.phase == .reading)
                    Text(unit).font(.subheadline).foregroundStyle(Theme.soft)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.updatesFrequently)
            } else {
                PixelMark(alive: true).frame(height: 180).frame(maxWidth: .infinity).padding(.vertical, 6)
            }
        }
        if let pass {
            ProgressView(value: Double(pass.index), total: Double(max(pass.windows.count, 1))).tint(Theme.signal)
                .accessibilityLabel(title)
            Figures(items: [("Stretches left", max(pass.windows.count - pass.index, 0).formatted()),
                            ("Saved so far", pass.bytes.formatted(.byteCount(style: .file)))])
        } else if count > 0 {
            HistoryGrid(days: engine.progress.days, reached: engine.reachedBack)
            VStack(alignment: .leading, spacing: 10) {
                Figures(items: [("You", engine.mine.formatted()),
                                (engine.progress.chat.isEmpty ? "Them" : engine.progress.chat, engine.theirs.formatted())])
                SplitBar(mine: engine.mine, theirs: engine.theirs)
            }
        }
        if pass == nil {
            if let match = engine.question { SamePersonCard(match: match) } else if let quiet = engine.quietBefore { WholeChatCard(quiet: quiet) }
        }
        Text(detail).font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        if let since = engine.waitingSince { WaitingHint(since: since) }
        // iPhone asks to allow 127.0.0.1 while the run is opening.
        if engine.phase == .opening { LoopbackNotice() }
        if engine.phase == .paused {
            PrimaryButton(title: hasStarted ? "Resume in Shortcuts" : "Start the run again") { Task { await engine.resume() } }
        }
        if pass != nil {
            QuietButton(title: "Stop and keep these") { engine.stopFiles() }
        } else {
            if engine.hasExport {
                QuietButton(title: "Finish with these \(engine.messageCount.formatted())") { engine.finishNow() }
            } else if engine.phase == .paused {
                AddAgainButton(title: "Add the Shortcut again", shortcut: ExportEngine.shortcutName) { Task { await engine.addShortcut() } }
            }
            DeleteButton(title: engine.hasExport ? "Cancel and delete" : "Cancel",
                         what: engine.hasExport ? engine.countText : nil) { engine.clear() }
        }
    }

    private var pass: FilePass? { engine.isFetchingFiles ? engine.progress.files : nil }
    private var count: Int { pass == nil ? engine.messageCount : engine.savedFiles }
    private var hasStarted: Bool { engine.hasExport || pass != nil }

    private var title: String {
        switch engine.phase {
        case .opening: "Opening Shortcuts"
        case .paused: "Paused"
        default:
            if pass != nil { "Saving photos and files" }
            else if engine.progress.chat.isEmpty { "Reading your messages" }
            else { "Reading \(engine.progress.chat)" }
        }
    }

    private var unit: String {
        if pass != nil { return count == 1 ? "file saved" : "files saved" }
        guard let back = engine.reachedBack else { return "messages found" }
        return "messages found, back to \(back.formatted(.dateTime.month(.wide).year()))"
    }

    private var detail: String {
        switch engine.phase {
        case .opening: pass == nil ? "Tap Always Allow whenever \(deviceName) asks, then pick the conversation." : "Tap Always Allow whenever \(deviceName) asks."
        case .paused: !hasStarted ? "Shortcuts hasn't sent anything yet. If \(deviceName) is asking you something there, answer it and tap Always Allow. Otherwise start the run again."
            : pass != nil ? "Nothing is lost. Every file so far is saved on this \(deviceName). Resume to carry on from there, or keep what you have."
            : "Nothing is lost. Everything so far is saved on this \(deviceName). Resume to carry on from there, or finish with what you have."
        default: (engine.progress.stopMs == nil ? "" : "Going back over the chat for messages under \(engine.progress.also.formatted()). ")
            + "Keep this screen open, unlocked and plugged in: Unbubble finishes by itself. Shortcuts may flash up now and then, then brings you back. Your messages stay on this \(deviceName)."
        }
    }

}

private struct FinishedView: View {
    @Environment(ExportEngine.self) private var engine
    /// The reader's own date range (review, 2026-11-11: "declare the start and end date").
    /// The PDF was asked for before the chat's photos were.
    @State private var asksAboutPhotos = false
    @Environment(\.openURL) private var openURL
    /// The Grey Mirror answers its greymirror:// scheme (listed in LSApplicationQueriesSchemes).
    private var greyMirrorInstalled: Bool { UIApplication.shared.canOpenURL(URL(string: "greymirror://")!) }

    var body: some View {
        Wordmark()
        if engine.hasExport {
            VStack(alignment: .leading, spacing: 8) {
                SmallLabel(text: engine.progress.chat, color: Theme.signal)
                    .accessibilityAddTraits(.isHeader)
                VStack(alignment: .leading, spacing: 8) {
                    PixelText(text: engine.messageCount.formatted())
                    if let oldest = engine.progress.oldest, let newest = engine.progress.newest {
                        Text(span(from: oldest, to: newest)).font(.subheadline).foregroundStyle(Theme.soft)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .accessibilityElement(children: .combine)
            }
            HistoryGrid(days: engine.progress.days)
            checks
            if let oldest = engine.progress.oldest, let newest = engine.progress.newest,
               !Calendar.current.isDate(Date(timeIntervalSince1970: oldest), inSameDayAs: Date(timeIntervalSince1970: newest)) {
                dateRange(oldest: Date(timeIntervalSince1970: oldest), newest: Date(timeIntervalSince1970: newest))
            }
            VStack(spacing: 0) {
                Seam()
                // CSV leads (owner, 2026-11-11): it is the file The Grey Mirror
                // reads best, so the export a reader is most likely to bring
                // there is the first thing offered.
                OptionRow(glyph: .table, title: "CSV", detail: "Exporting texts for The Grey Mirror? Use CSV. A spreadsheet with a timestamp, sender and direction for every message.",
                          tag: "Best for The Grey Mirror") { export(.csv) }
                Seam()
                OptionRow(glyph: .page, title: "PDF", detail: "A printable record: dates, times, senders, numbered messages and pages, and a fingerprint anyone can check."
                          + (savedFiles == 0 && engine.attachmentsShown > 0 ? " Its photos come with it once you add them below." : "")) {
                    if savedFiles == 0, engine.attachmentsShown > 0, engine.filesNote == nil { asksAboutPhotos = true } else { export(.pdf) }
                }
                .confirmationDialog("Add the photos first?", isPresented: $asksAboutPhotos, titleVisibility: .visible) {
                    Button("Add photos and files first") { fetchFiles() }
                    Button("Make the PDF without them") { export(.pdf) }
                    Button("Cancel", role: .cancel) {}
                } message: {
                    Text("This chat shows about \(engine.attachmentsShown.formatted()) photos and files. Unbubble can go back for them now, and the PDF then shows the photos in place.")
                }
                Seam()
                if savedFiles > 0 {
                    OptionRow(glyph: .folder, title: "CSV with attachments",
                              detail: "A .zip of the spreadsheet and a folder of \(engine.someDates ? "the photos and files from these days" : savedFiles == 1 ? "1 photo or file" : "\(savedFiles.formatted()) photos and files"). The PDF shows the photos too.") { export(.bundle) }
                    Seam()
                } else {
                    OptionRow(glyph: .photo, title: "Add photos and files",
                              detail: (engine.attachmentsShown > 0 ? "This chat shows about \(engine.attachmentsShown.formatted()). " : "")
                              + "Goes back through this conversation for its photos, videos and files. They stay on this \(deviceName) until you export them.") { fetchFiles() }
                    Seam()
                }
            }
            .disabled(engine.maker.isBusy)
            if let line = engine.filesNote { Note(line) }
            if engine.hasFilesMissing {
                Note("\(savedFiles.formatted()) photos and files saved. About \((engine.attachmentsShown - savedFiles).formatted()) more are marked in the messages: not looked for yet, no longer on this \(deviceName), or not handed over. Opening the chat in Messages, tapping the name at the top and downloading its photos there can bring some back.")
            }
            if let pass {
                if pass.skipped > 0 {
                    Note(pass.skipped == 1 ? "1 photo or file could not be copied: \(deviceName) stopped on it each time."
                         : "\(pass.skipped.formatted()) photos or files could not be copied: \(deviceName) stopped on them each time.")
                }
                if pass.stoppedEarly || engine.hasFilesMissing || pass.skipped > 0 {
                    QuietButton(title: pass.stoppedEarly ? "Get the rest of the files" : "Look for photos and files again") { fetchFiles() }
                }
            }
            greyMirror
            textimony
            lect
            if let name = engine.pickedName {
                QuietButton(title: "You are \(name). Change") { engine.pickReader(nil) }
            }
            if engine.unknown > 0, engine.whoToAsk.isEmpty {
                Note("\(engine.unknown.formatted()) messages keep the name \(deviceName) gave them, marked Unknown in the spreadsheet.")
            }
            MissingNote(progress: engine.progress)
            if let read = engine.progress.readAt {
                Note("Read from this \(deviceName) on \(Date(timeIntervalSince1970: read).formatted(date: .abbreviated, time: .shortened)).")
            }
            DeleteButton(title: "Delete this export and start over", what: engine.countText) { engine.clear() }
        } else {
            Text("No messages came through").font(.title.weight(.semibold))
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text(engine.progress.read > 0
                 ? "\(deviceName) handed over \(engine.progress.read.formatted()) messages, and none of them were filed under \(engine.chatName). Start again and pick the chat from Recent chats, or type its name exactly as Messages shows it."
                 : "Shortcuts didn't hand over anything from this conversation. Check that you tapped Always Allow, and that Messages on this \(deviceName) shows the conversation, then try again.")
                .foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            if !engine.lookalikes.isEmpty { LookalikesCard() }
            if let edge = engine.historyEdge { HistoryEdgeCard(edge: edge) }
            PrimaryButton(title: "Start again") { engine.clear() }
        }
    }

    /// What the reader should settle or know before making a file, the surest first.
    @ViewBuilder private var checks: some View {
        if engine.progress.isCut || engine.progress.againMs != nil { UnfinishedCard() }
        if let match = engine.question {
            SamePersonCard(match: match)
        } else if !engine.whoToAsk.isEmpty {
            WhoIsYouCard()
        } else if let oneSided = engine.oneSided {
            OneSidedCard(oneSided: oneSided)
        }
        if !engine.lookalikes.isEmpty { LookalikesCard() }
        if let edge = engine.historyEdge { HistoryEdgeCard(edge: edge) }
    }

    /// The Grey Mirror, by the same people, for the question an export usually
    /// starts with. Built from counts Unbubble already has on this iPhone; it
    /// sends nothing anywhere, and says plainly that The Grey Mirror is a
    /// separate app (which, unlike Unbubble, reads messages on its servers).
    private var greyMirror: some View {
        let chat = engine.progress.chat.isEmpty ? "them" : engine.progress.chat
        let count = engine.messageCount.formatted()
        return OfferCard {
            SmallLabel(text: "The Grey Mirror", color: Theme.signal).accessibilityAddTraits(.isHeader)
            Text("You have \(count) messages with \(chat). What do they say about you two?")
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            if engine.mine > 0, engine.theirs > 0 {
                Text("You sent \(engine.mine.formatted()). \(chat) sent \(engine.theirs.formatted()).")
                    .font(.subheadline.monospacedDigit()).foregroundStyle(Theme.ink)
                BalanceBar(mine: engine.mine, theirs: engine.theirs)
            }
            Text("The Grey Mirror reads the whole conversation and shows you the patterns inside it: who reaches out first, who pulls back, whether the interest is mutual, and the day the tone changed.")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            // Installed: the CSV goes to the share sheet, where the reader picks The Grey
            // Mirror themselves (nothing is sent until they do). Not installed: its App Store page.
            if greyMirrorInstalled {
                PrimaryButton(title: "Open in The Grey Mirror") { export(.csv) }
            } else {
                PrimaryButton(title: "Get The Grey Mirror") { openURL(ExportEngine.greyMirrorLink) }
            }
            Text("A separate app from the makers of Unbubble, with a free preview. "
                 + (greyMirrorInstalled ? "You choose where the file goes, and The Grey Mirror reads it on its servers." : "This export stays on your \(deviceName)."))
                .font(.caption).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        }
    }

    /// Textimony, by the same people, for an export that is headed to court (owner,
    /// 2026-11-13). Says only what Textimony itself claims on its listing: it brings
    /// messages in straight from the iPhone the way Unbubble does, then ranks them by
    /// their impact on the case and numbers them as exhibits. No limitation copy (owner,
    /// 2026-11-13). Nothing from this export is sent anywhere.
    private var textimony: some View {
        OfferCard(accent: Theme.gilt) {
            SmallLabel(text: "Textimony", color: Theme.gilt).accessibilityAddTraits(.isHeader)
            Text("Need these messages for court?")
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text("Textimony brings your messages in straight from your iPhone, just like Unbubble, then finds the ones that matter most to your case: every message ranked by its impact and numbered as an exhibit, ready for your lawyer.")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            SecondaryButton(title: "Open Textimony", tint: Theme.gilt) { openURL(ExportEngine.textimonyLink) }
            Text("From the makers of Unbubble, for custody, divorce and harassment cases.")
                .font(.caption).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        }
    }

    /// Lect, by the same people (owner, 2026-12-01): turns the messages the reader
    /// sent into a style prompt for ChatGPT, Claude or Gemini. Says only what Lect
    /// does; unbubble.my/AI/ios goes to its App Store page once it is live, and to
    /// the free web app until then. Nothing from this export is sent anywhere.
    private var lect: some View {
        OfferCard(accent: Theme.lilac) {
            SmallLabel(text: "Lect", color: Theme.lilac).accessibilityAddTraits(.isHeader)
            Text("Make AI write like you.")
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text("Lect reads only the messages you sent and learns how you actually write: your words, spelling, punctuation, humor and rhythm. It turns them into a style prompt you paste into ChatGPT, Claude or Gemini, so what they write sounds like you, not like AI. Check any draft for how much it sounds like you, or write in your work voice or your home voice.")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            SecondaryButton(title: "Get Lect", tint: Theme.lilac) { openURL(ExportEngine.lectLink) }
            Text("A separate app from the makers of Unbubble. Your first register is free.")
                .font(.caption).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        }
    }

    private func span(from oldest: TimeInterval, to newest: TimeInterval) -> String {
        let first = Date(timeIntervalSince1970: oldest), last = Date(timeIntervalSince1970: newest)
        let unit = engine.messageCount == 1 ? "message" : "messages"
        let day = { (date: Date) in date.formatted(date: .abbreviated, time: .omitted) }
        return Calendar.current.isDate(first, inSameDayAs: last) ? "\(unit), \(day(first))" : "\(unit), \(day(first)) to \(day(last))"
    }

    private var pass: FilePass? { engine.progress.files }
    private var savedFiles: Int { engine.savedFiles }

    /// Export everything (the default), or only the days the reader picks.
    private func dateRange(oldest: Date, newest: Date) -> some View {
        @Bindable var engine = engine
        return VStack(alignment: .leading, spacing: 8) {
            Toggle(isOn: $engine.someDates.animation()) {
                Text("Only export some dates").font(.headline).foregroundStyle(Theme.ink)
            }
            .tint(Theme.signal)
            .onChange(of: engine.someDates) { _, on in
                if on { engine.fromDate = oldest; engine.toDate = newest }
            }
            if engine.someDates {
                DatePicker("From", selection: $engine.fromDate, in: oldest...newest, displayedComponents: .date)
                    .foregroundStyle(Theme.ink)
                DatePicker("To", selection: $engine.toDate, in: oldest...newest, displayedComponents: .date)
                    .foregroundStyle(Theme.ink)
                Note("Every file below holds only the messages from these days.")
            }
        }
    }

    private func fetchFiles() {
        let days = engine.someDates ? ExportRecord.days(from: engine.fromDate, to: engine.toDate) : nil
        Task { await engine.fetchFiles(within: days.map { $0.lowerBound...$0.upperBound }) }
    }

    private enum Format { case pdf, csv, bundle }

    private func export(_ format: Format) {
        let title = switch format { case .csv: "CSV"; case .pdf: "PDF"; case .bundle: "CSV with attachments" }
        let dates = engine.someDates ? (from: engine.fromDate, to: engine.toDate) : nil
        let engine = engine
        engine.maker.make(title) { report in
            var record = try await engine.record()
            if let dates { record = record.within(from: dates.from, to: dates.to) }
            return switch format {
            case .csv: try Exporter.csv(record)
            case .bundle: try Exporter.bundle(record)
            case .pdf: try Exporter.pdf(record, progress: report)
            }
        }
    }
}

/// Who sent how much, as two lengths of one bar. The sentence above it says the numbers,
/// so the bar is hidden from VoiceOver.
private struct BalanceBar: View {
    let mine: Int
    let theirs: Int

    var body: some View {
        GeometryReader { proxy in
            let total = max(1, mine + theirs)
            let width = proxy.size.width - 2
            HStack(spacing: 2) {
                Rectangle().fill(Theme.signal).frame(width: max(2, width * CGFloat(mine) / CGFloat(total)))
                Rectangle().fill(Theme.ink.opacity(0.7))
            }
        }
        .frame(height: 6)
        .accessibilityHidden(true)
    }
}

/// Owner, 2026-11-18: shown, in bold, before an export starts and while it opens, because
/// iPhone asks whether the Shortcut may connect to 127.0.0.1, which reads like a website.
/// It is this iPhone's own address for itself (LocalReceiver answers there only).
struct LoopbackNotice: View {
    static let text = "THIS APP DOES NOT CONNECT TO ANY OUTSIDE WEBSITE OR EVEN THE INTERNET AT ALL. 127.0.0.1 IS YOUR OWN \(deviceName.uppercased())'S ADDRESS FOR ITSELF. IT WILL ONLY WORK IF YOU SELECT ALLOW. THANKS!"
    /// Over the start button: the same words, in bold and boxed, a size smaller so the
    /// button and the page above keep their room.
    var compact = false

    var body: some View {
        // The words are the element; the box is drawn round them, outside its frame.
        VStack(alignment: .leading, spacing: 0) {
            Text(Self.text)
                .font((compact ? Font.footnote : .subheadline).weight(.heavy))
                .foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("loopback-notice")
        }
        .padding(.horizontal, compact ? 12 : 14)
        .padding(.vertical, compact ? 10 : 14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .overlay(Rectangle().stroke(Theme.signal, lineWidth: 2))
    }
}
