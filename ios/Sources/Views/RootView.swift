import StoreKit
import SwiftUI

struct RootView: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        ZStack {
            Theme.ground.ignoresSafeArea()
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    switch engine.phase {
                    case .idle: HomeView()
                    case .opening, .reading, .paused: ReadingView()
                    case .finished: FinishedView()
                    }
                    if let line = engine.errorLine {
                        Text(line).font(.footnote).foregroundStyle(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                // One readable column at any width: an iPhone in either orientation,
                // an iPad at full, half or a third of the screen, a resized window.
                .frame(maxWidth: 600, alignment: .leading)
                .padding(.horizontal, 22)
                .padding(.vertical, 14)
                .frame(maxWidth: .infinity)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .foregroundStyle(Theme.ink)
        // VoiceOver: a new screen (home, reading, finished) moves focus to its top,
        // and a line that appears in orange is read out as it appears.
        .onChange(of: screen) { _, _ in AccessibilityNotification.ScreenChanged(nil).post() }
        .onChange(of: engine.errorLine) { _, line in
            if let line { AccessibilityNotification.Announcement(line).post() }
        }
    }

    private var screen: Int {
        switch engine.phase {
        case .idle: 0
        case .opening, .reading, .paused: 1
        case .finished: 2
        }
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

    var body: some View {
        PixelMark(alive: true).frame(height: 208).frame(maxWidth: .infinity).padding(.top, 6)
        Text("Get your messages out of their bubbles.")
            .modifier(ScaledFont(38, weight: .semibold, relativeTo: .largeTitle)).tracking(-0.7)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
        Text("Export a whole conversation as a printable PDF or a spreadsheet, with every date and time. No computer, and it all stays on your iPhone.")
            .foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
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
            Text("This iPhone is on iOS \(ProcessInfo.processInfo.operatingSystemVersion.majorVersion), where Apple's Messages actions in Shortcuts stop with an error as soon as you pick a conversation.")
                .font(.subheadline).fixedSize(horizontal: false, vertical: true)
            Text("Update for free in Settings → General → Software Update, then open Unbubble again. If this iPhone can't update to iOS \(minimumExportIOS), plug it into a Windows PC and use the free Unbubble app for Windows instead.")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            Seam()
        }
    }

    @ViewBuilder private var steps: some View {
        VStack(spacing: 0) {
            Seam()
            step("01", "Add the Shortcut", "Apple only lets Shortcuts read Messages. Tap Start export: Shortcuts opens. Tap the blue Add Shortcut button at the bottom, then tap ◀ Unbubble at the top left to come back. You only do this once.", done: engine.shortcutAdded)
            Seam()
            step("02", "Pick a conversation", "Back in Unbubble, the export carries on and Shortcuts asks which chat: choose a one-to-one conversation. Tap Always Allow whenever iPhone asks, never Don't Allow.", done: false)
            Seam()
            step("03", "Keep this screen open", "Unlocked and plugged in while Unbubble reads. Shortcuts may flash up now and then and brings you back.", done: false)
            Seam()
        }
        LoopbackNotice()
        PrimaryButton(title: "Start export") { Task { await engine.start() } }
        if engine.shortcutAdded {
            QuietButton(title: "Add the Shortcut again") { Task { await engine.addShortcut() } }
        }
    }

    @ScaledMetric(relativeTo: .caption2) private var numberWidth: CGFloat = 22

    private func step(_ number: String, _ title: String, _ detail: String, done: Bool) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 14) {
            // A step that is done says OK in place of its number, not only in a colour.
            Text(done ? "OK" : number).labelFont().foregroundStyle(done ? Theme.signal : Theme.dim)
                .fixedSize().frame(minWidth: numberWidth, alignment: .leading)
                .accessibilityLabel(done ? "Done" : "Step \(Int(number) ?? 0)")
            VStack(alignment: .leading, spacing: 3) {
                Text(title).font(.subheadline.weight(.semibold))
                Text(detail).font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
        }
        .padding(.vertical, 12)
        .accessibilityElement(children: .combine)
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
            figures {
                figure("Stretches left", max(pass.windows.count - pass.index, 0).formatted())
                figure("Saved so far", pass.bytes.formatted(.byteCount(style: .file)))
            }
        } else if count > 0 {
            HistoryGrid(days: engine.progress.days, reached: engine.reachedBack)
            VStack(alignment: .leading, spacing: 10) {
                figures {
                    figure("You", engine.mine.formatted())
                    figure(engine.progress.chat.isEmpty ? "Them" : engine.progress.chat, engine.theirs.formatted())
                }
                SplitBar(mine: engine.mine, theirs: engine.theirs)
            }
        }
        Text(detail).font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        // iPhone asks to allow 127.0.0.1 while the run is opening.
        if engine.phase == .opening { LoopbackNotice() }
        if engine.phase == .paused {
            PrimaryButton(title: "Resume in Shortcuts") { Task { await engine.resume() } }
        }
        if pass != nil {
            QuietButton(title: "Stop and keep these") { engine.stopFiles() }
        } else {
            if engine.hasExport {
                QuietButton(title: "Finish with these \(engine.messageCount.formatted())") { engine.finishNow() }
            }
            if engine.phase == .opening {
                QuietButton(title: "Add the Shortcut again") { Task { await engine.addShortcut() } }
            }
            // A 44-point tap target around the small text, for touch and Switch Control.
            Button { engine.clear() } label: { FootnoteLabel(text: "Cancel and delete") }.font(.footnote).foregroundStyle(Theme.dim)
        }
    }

    private var pass: FilePass? { engine.isFetchingFiles ? engine.progress.files : nil }
    private var count: Int { pass?.saved ?? engine.messageCount }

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
        case .opening: pass == nil ? "Tap Always Allow whenever iPhone asks, then pick the conversation." : "Tap Always Allow whenever iPhone asks."
        case .paused: "Nothing is lost. Everything so far is saved on this iPhone. Resume to carry on from there, or finish with what you have."
        default: "Keep this screen open, unlocked and plugged in. Shortcuts may flash up now and then, then brings you back. Your messages stay on this iPhone."
        }
    }

    @Environment(\.dynamicTypeSize) private var textSize

    /// Side by side, or one above the other at the accessibility text sizes.
    private func figures(@ViewBuilder _ content: () -> some View) -> some View {
        let layout = textSize.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 10)) : AnyLayout(HStackLayout())
        return layout(content)
    }

    private func figure(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            SmallLabel(text: label)
            Text(value).font(.system(.title3, design: .monospaced).weight(.medium))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}

private struct FinishedView: View {
    @Environment(ExportEngine.self) private var engine
    @State private var file: ExportFile?
    @State private var working: Double?
    @State private var failure: String?
    /// The option being made, which names its progress bar for VoiceOver.
    @State private var making = ""
    /// The reader's own date range (review, 2026-11-11: "declare the start and end date").
    @State private var someDates = false
    @State private var fromDate = Date()
    @State private var toDate = Date()
    @Environment(\.openURL) private var openURL
    @Environment(\.requestReview) private var requestReview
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
            if oneSided != nil { oneSidedWarning() }
            if let oldest = engine.progress.oldest, let newest = engine.progress.newest,
               !Calendar.current.isDate(Date(timeIntervalSince1970: oldest), inSameDayAs: Date(timeIntervalSince1970: newest)) {
                dateRange(oldest: Date(timeIntervalSince1970: oldest), newest: Date(timeIntervalSince1970: newest))
            }
            VStack(spacing: 0) {
                Seam()
                // CSV leads (owner, 2026-11-11): it is the file The Grey Mirror
                // reads best, so the export a reader is most likely to bring
                // there is the first thing offered.
                option(.table, "CSV", "Exporting texts for The Grey Mirror? Use CSV. A spreadsheet with a timestamp, sender and direction for every message.",
                       tag: "Best for The Grey Mirror") { export(.csv) }
                Seam()
                option(.page, "PDF", "A printable record: dates, times, senders, numbered messages and pages, and a fingerprint of its contents.") { export(.pdf) }
                Seam()
                if savedFiles > 0 {
                    option(.folder, "CSV with attachments", "A .zip of the spreadsheet and a folder of \(savedFiles.formatted()) photos and files. The PDF shows the photos too.") { export(.bundle) }
                    Seam()
                } else {
                    option(.photo, "Add photos and files", "Goes back through this conversation for its photos, videos and files. They stay on this iPhone until you export them.") {
                        Task { await engine.fetchFiles() }
                    }
                    Seam()
                }
            }
            greyMirror
            textimony
            if savedFiles > 0, pass?.stoppedEarly == true {
                QuietButton(title: "Get the rest of the files") { Task { await engine.fetchFiles() } }
            }
            if engine.unknown > 0 {
                note("\(engine.unknown.formatted()) messages keep the name iPhone gave them, marked Unknown in the spreadsheet.")
            }
            if let working {
                ProgressView(value: working).tint(Theme.signal)
                    .accessibilityLabel(making)
            }
            if let failure {
                Text(failure).font(.footnote).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
                    .onAppear { AccessibilityNotification.Announcement(failure).post() }
            }

            Button { engine.clear() } label: { FootnoteLabel(text: "Delete this export and start over") }.font(.footnote).foregroundStyle(Theme.dim)
                .sheet(item: $file) { item in
                    // A file saved or sent is the export doing its job.
                    ShareSheet(url: item.url) {
                        ReviewAsk.once("ub.shareReviewVersion", after: 1) { requestReview() }
                    }
                }
        } else {
            Text("No messages came through").font(.title.weight(.semibold))
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text("Shortcuts didn't hand over anything from this conversation. Check that you tapped Always Allow, and that Messages on this iPhone shows the conversation, then try again.")
                .foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            PrimaryButton(title: "Start again") { engine.clear() }
        }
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
            Text("A separate app from the makers of Unbubble, with a free preview. This export stays on your iPhone.")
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
            SecondaryButton(title: "Get Textimony", tint: Theme.gilt) { Task { await openTextimony() } }
            Text("A separate app from the makers of Unbubble, for custody, divorce and harassment cases.")
                .font(.caption).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        }
    }

    /// textimony.io/ios sends iPhones to the App Store page once Textimony is on the
    /// store, and to its website until then. Opened in Safari: Unbubble itself makes
    /// no internet connection (see LoopbackNotice).
    private func openTextimony() async {
        openURL(ExportEngine.textimonyLink)
    }

    private func span(from oldest: TimeInterval, to newest: TimeInterval) -> String {
        let first = Date(timeIntervalSince1970: oldest), last = Date(timeIntervalSince1970: newest)
        let unit = engine.messageCount == 1 ? "message" : "messages"
        let day = { (date: Date) in date.formatted(date: .abbreviated, time: .omitted) }
        return Calendar.current.isDate(first, inSameDayAs: last) ? "\(unit), \(day(first))" : "\(unit), \(day(first)) to \(day(last))"
    }

    private var oneSided: OneSidedExport? {
        OneSidedExport(mine: engine.mine, theirs: engine.theirs, unknown: engine.unknown)
    }

    private var pass: FilePass? { engine.progress.files }
    private var savedFiles: Int { pass?.saved ?? 0 }

    private enum Format { case pdf, csv, bundle }

    /// Export everything (the default), or only the days the reader picks.
    private func dateRange(oldest: Date, newest: Date) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Toggle(isOn: $someDates.animation()) {
                Text("Only export some dates").font(.headline).foregroundStyle(Theme.ink)
            }
            .tint(Theme.signal)
            .onChange(of: someDates) { _, on in
                if on { fromDate = oldest; toDate = newest }
            }
            if someDates {
                DatePicker("From", selection: $fromDate, in: oldest...newest, displayedComponents: .date)
                    .foregroundStyle(Theme.ink)
                DatePicker("To", selection: $toDate, in: oldest...newest, displayedComponents: .date)
                    .foregroundStyle(Theme.ink)
                note("Every file below holds only the messages from these days.")
            }
        }
        .disabled(working != nil)
    }

    private func oneSidedWarning() -> some View {
        OfferCard(accent: .orange) {
            SmallLabel(text: "Check before you export", color: .orange).accessibilityAddTraits(.isHeader)
            Text(OneSidedExport.message)
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            SecondaryButton(title: "Start again", tint: .orange) { engine.clear() }
        }
        .accessibilityElement(children: .contain)
    }

    private func note(_ text: String) -> some View {
        Text(text).font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
    }

    private func option(_ glyph: PixelGlyph.Shape, _ title: String, _ detail: String, tag: String? = nil,
                        action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(alignment: .top, spacing: 16) {
                PixelGlyph(shape: glyph).frame(width: 27).padding(.top, 2)
                VStack(alignment: .leading, spacing: 4) {
                    if let tag { SmallLabel(text: tag, color: Theme.signal) }
                    Text(title).font(.headline).foregroundStyle(Theme.ink)
                    Text(detail).font(.footnote).foregroundStyle(Theme.soft).multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 8)
                PixelGlyph(shape: .arrow, color: tag == nil ? Theme.dim : Theme.signal).frame(width: 14).padding(.top, 4)
            }
            .padding(.vertical, 16)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressStyle())
        .disabled(working != nil)
        // Named by its visible title, for VoiceOver and for "Tap CSV" in Voice Control;
        // the tag and the description follow it.
        .accessibilityLabel(title)
        .accessibilityValue(tag ?? "")
        .accessibilityHint(detail)
    }

    private func export(_ format: Format) {
        making = switch format { case .csv: "CSV"; case .pdf: "PDF"; case .bundle: "CSV with attachments" }
        working = 0
        failure = nil
        Task {
            do {
                var record = try await engine.record()
                if someDates { record = record.within(from: fromDate, to: toDate) }
                let url: URL = try await Task.detached(priority: .userInitiated) {
                    switch format {
                    case .csv: return try Exporter.csv(record)
                    case .bundle: return try Exporter.bundle(record)
                    case .pdf: return try Exporter.pdf(record) { value in
                        Task { @MainActor in working = value }
                    }
                    }
                }.value
                working = nil
                file = ExportFile(url: url)
            } catch {
                working = nil
                failure = "Couldn't make the file: \(error.localizedDescription)"
            }
        }
    }
}

/// A footnote-sized button's text, with the 44-point tap target it needs.
private struct FootnoteLabel: View {
    let text: String
    var body: some View {
        Text(text).frame(minHeight: 44).contentShape(Rectangle())
    }
}

private struct ExportFile: Identifiable {
    let url: URL
    var id: URL { url }
}

private struct ShareSheet: UIViewControllerRepresentable {
    let url: URL
    var completed: () -> Void = {}
    func makeUIViewController(context: Context) -> UIActivityViewController {
        let controller = UIActivityViewController(activityItems: [url], applicationActivities: nil)
        controller.completionWithItemsHandler = { _, done, _, _ in if done { completed() } }
        return controller
    }
    func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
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
    static let text = "THIS APP DOES NOT CONNECT TO ANY OUTSIDE WEBSITE OR EVEN THE INTERNET AT ALL. 127.0.0.1 IS YOUR OWN PHONE'S ADDRESS FOR ITSELF. IT WILL ONLY WORK IF YOU SELECT ALLOW. THANKS!"

    var body: some View {
        Text(Self.text)
            .font(.subheadline.weight(.heavy))
            .foregroundStyle(Theme.ink)
            .fixedSize(horizontal: false, vertical: true)
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .overlay(Rectangle().stroke(Theme.signal, lineWidth: 2))
            .accessibilityIdentifier("loopback-notice")
    }
}
