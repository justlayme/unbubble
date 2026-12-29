import StoreKit
import SwiftUI
import UniformTypeIdentifiers

/// Deletes an export, and asks first: hours of reading can be one tap away from "Finish".
struct DeleteButton: View {
    let title: String
    /// What goes, as in "1,200 messages". Nothing is asked when nothing would be lost.
    let what: String?
    /// Set in a card, where it is the thing to do; small and quiet otherwise.
    var tint: Color?
    let action: () -> Void
    @State private var asks = false

    var body: some View {
        Group {
            if let tint {
                SecondaryButton(title: title, tint: tint, action: tapped)
            } else {
                // A 44-point tap target around the small text, for touch and Switch Control.
                Button(action: tapped) { FootnoteLabel(text: title) }.font(.footnote).foregroundStyle(Theme.dim)
            }
        }
        .confirmationDialog("Delete \(what ?? "")?", isPresented: $asks, titleVisibility: .visible) {
            Button("Delete \(what ?? "")", role: .destructive, action: action)
            Button("Keep", role: .cancel) {}
        } message: {
            Text("They go from Unbubble only. Nothing in your Messages or Notes changes.")
        }
    }

    private func tapped() { if what == nil { action() } else { asks = true } }
}

/// Two Shortcuts under one name stop each other, and iPhone's own Replace can leave both, so
/// the reader hears that before Apple's page opens.
struct AddAgainButton: View {
    let title: String
    let shortcut: String
    let add: () -> Void
    @State private var asks = false
    @Environment(\.openURL) private var openURL

    var body: some View {
        QuietButton(title: title) { asks = true }
            .confirmationDialog(title + "?", isPresented: $asks, titleVisibility: .visible) {
                Button("Open Shortcuts") { openURL(URL(string: "shortcuts://")!) }
                Button("Add it again", action: add)
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("First delete every copy of \(shortcut) in Shortcuts. When it is there twice, \(deviceName) runs neither.")
            }
    }
}

/// A footnote-sized button's text, with the 44-point tap target it needs.
/// Side by side where all of it fits, one under another where it doesn't. The same views either
/// way, unlike `ViewThatFits`, which has a second copy: VoiceOver keeps its place as text grows.
struct RowOrColumn: Layout {
    let spacing: CGFloat

    private func isRow(_ sizes: [CGSize], in width: CGFloat?) -> Bool {
        sizes.reduce(0) { $0 + $1.width } + spacing * CGFloat(max(0, sizes.count - 1)) <= (width ?? .infinity) + 0.5
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let sizes = subviews.map { $0.sizeThatFits(.unspecified) }
        if isRow(sizes, in: proposal.width) {
            return CGSize(width: sizes.reduce(0) { $0 + $1.width } + spacing * CGFloat(max(0, sizes.count - 1)), height: sizes.map(\.height).max() ?? 0)
        }
        let column = subviews.map { $0.sizeThatFits(.init(width: proposal.width, height: nil)) }
        return CGSize(width: column.map(\.width).max() ?? 0, height: column.reduce(0) { $0 + $1.height })
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let sizes = subviews.map { $0.sizeThatFits(.unspecified) }
        var place = bounds.origin
        // As wide as it was found to need: a column is narrower than the row it could not be.
        if isRow(sizes, in: bounds.width) {
            for (view, size) in zip(subviews, sizes) {
                view.place(at: CGPoint(x: place.x, y: bounds.midY), anchor: .leading, proposal: .init(size))
                place.x += size.width + spacing
            }
        } else {
            for view in subviews {
                let size = view.sizeThatFits(.init(width: bounds.width, height: nil))
                view.place(at: place, proposal: .init(width: bounds.width, height: size.height))
                place.y += size.height
            }
        }
    }
}

struct FootnoteLabel: View {
    let text: String
    var body: some View {
        Text(text).frame(minHeight: 44).contentShape(Rectangle())
    }
}

struct Note: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View {
        Text(text).font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
    }
}

/// Side by side, or one above the other at the accessibility text sizes. The numbers stay on
/// one line when a long name wraps above its own.
struct Figures: View {
    let items: [(label: String, value: String)]
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let layout = textSize.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 10)) : AnyLayout(HStackLayout(alignment: .bottom))
        layout {
            ForEach(items, id: \.label) { item in
                VStack(alignment: .leading, spacing: 2) {
                    SmallLabel(text: item.label)
                    Text(item.value).font(.system(.title3, design: .monospaced).weight(.medium))
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityElement(children: .combine)
            }
        }
    }
}

/// One thing to take away from a finished export.
struct OptionRow: View {
    let glyph: PixelGlyph.Shape
    let title: String
    let detail: String
    var tag: String?
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(alignment: .top, spacing: 16) {
                PixelGlyph(shape: glyph).frame(width: 27).padding(.top, 2)
                VStack(alignment: .leading, spacing: 4) {
                    if let tag { SmallLabel(text: tag, color: Theme.signal) }
                    Text(title).font(.headline).foregroundStyle(Theme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(detail).font(.footnote).foregroundStyle(Theme.soft)
                        .fixedSize(horizontal: false, vertical: true)
                }
                // A button centres its wrapped lines unless told otherwise.
                .multilineTextAlignment(.leading)
                Spacer(minLength: 8)
                PixelGlyph(shape: .arrow, color: tag == nil ? Theme.dim : Theme.signal).frame(width: 14).padding(.top, 4)
            }
            .padding(.vertical, 16)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressStyle())
        // Named by its visible title, for VoiceOver and for "Tap CSV" in Voice Control;
        // the tag and the description follow it.
        .accessibilityLabel(title)
        .accessibilityValue(tag ?? "")
        .accessibilityHint(detail)
    }
}

/// The way in, at the foot of the screen and always in sight, with the 127.0.0.1 notice
/// over it: the owner wants that read before a run (2026-11-18). Kept short (2026-12-19:
/// it took 35-42% of the screen): the notice, a line for each thing a first run needs, and
/// the button. The numbered steps on the page say the rest.
struct StartBar: View {
    let title: String
    /// The first time, Apple's page comes first, and nothing there says how to get back.
    let isFirst: Bool
    /// What has to be done in Settings before this can work at all.
    var setting: String?
    var showsNotice = true
    /// Pinned to the foot of the screen, where room is tight: the notice a size smaller.
    /// On the page (XL text and up) it keeps its full size, as everywhere else.
    var compactNotice = false
    let action: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if showsNotice { LoopbackNotice(compact: compactNotice) }
            Group {
                if let setting { Text(setting) }
                if isFirst { Text("First time: tap Add Shortcut, then ◀\u{00A0}Unbubble, top\u{00A0}left.") }
            }
            .font(.footnote.weight(.semibold)).foregroundStyle(Theme.ink)
            .fixedSize(horizontal: false, vertical: true)
            PrimaryButton(title: title, action: action)
        }
    }
}

/// A file being made, or why it couldn't be: at the foot of the screen, where the tap that
/// asked for it can't have scrolled it away.
struct FileBar: View {
    let maker: FileMaker
    @Environment(\.dynamicTypeSize) private var textSize
    @Environment(ExportEngine.self) private var engine
    /// What became of adding the file to the exhibit list.
    @State private var listed: String?

    /// Whether the bar stays at the foot of the screen. At the largest text it can be taller than
    /// the phone, so there it is the first thing on the page and scrolls with it.
    static func isPinned(_ textSize: DynamicTypeSize) -> Bool { !textSize.isAccessibilitySize }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let progress = maker.progress {
                HStack(alignment: .firstTextBaseline) {
                    Text("Making your \(maker.title)").font(.subheadline.weight(.semibold))
                    Spacer(minLength: 8)
                    // Nothing is said until something is known.
                    if progress > 0 { Text(progress.formatted(.percent.precision(.fractionLength(0)))).font(.subheadline.monospacedDigit()).foregroundStyle(Theme.soft) }
                }
                .accessibilityHidden(true)
                Group {
                    if progress > 0 { ProgressView(value: progress) } else { ProgressView().progressViewStyle(.linear) }
                }
                .tint(Theme.signal)
                .accessibilityLabel("Making your \(maker.title)")
                QuietButton(title: "Cancel") { maker.cancel() }
                    .accessibilityHint("Stops making the file. The export stays.")
            } else if let failure = maker.failure {
                Text(failure).font(.subheadline.weight(.semibold)).foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
                    .onAppear { AccessibilityNotification.Announcement(failure).post() }
                QuietButton(title: "OK") { maker.dismissFailure() }
            } else if let ready = maker.ready {
                Text("Your \(maker.title) is ready").font(.subheadline.weight(.semibold))
                    .onAppear { AccessibilityNotification.Announcement("Your \(maker.title) is ready").post() }
                Text("Save it to Files to keep it: \(ready.url.lastPathComponent)")
                    .font(.footnote).foregroundStyle(Theme.soft)
                    .fixedSize(horizontal: false, vertical: true)
                if ready.bytes > ExportFile.mostForEmail {
                    Text("At \(StorageUse.words(ready.bytes)), it is too big for many mail services.")
                        .font(.footnote).fixedSize(horizontal: false, vertical: true)
                }
                PrimaryButton(title: "Save to Files") { maker.save() }
                    .accessibilityIdentifier("save-to-files")
                HStack {
                    QuietButton(title: "Share") { maker.share() }
                        .accessibilityIdentifier("share-again")
                    // At the largest text a third button would leave none of them room, so it
                    // has a line of its own.
                    if !textSize.isAccessibilitySize { third(ready) }
                    QuietButton(title: "Done") { maker.dismissReady() }
                }
                if textSize.isAccessibilitySize { third(ready) }
                // For somebody who is putting files together. Everybody else has fewer buttons.
                if let exhibit = ready.exhibit, !engine.exhibits.holds(exhibit), !engine.exhibits.entries.isEmpty || !(exhibit.label + exhibit.caseName + exhibit.caseNumber).isEmpty {
                    Button {
                        listed = engine.exhibits.take(exhibit)
                        AccessibilityNotification.Announcement(listed ?? "").post()
                    } label: { FootnoteLabel(text: "Add it to the exhibit list") }
                        .font(.footnote.weight(.semibold)).foregroundStyle(Theme.ink)
                }
                if let listed { Text(listed).font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true) }
            }
        }
        .onChange(of: maker.ready) { _, _ in listed = nil }
    }

    /// A zip with a list has a page of its own, with its number. A PDF can go to a printer.
    @ViewBuilder private func third(_ ready: ExportFile) -> some View {
        if ready.manifest != nil { QuietButton(title: "Number") { maker.show() } }
        else if ready.isPDF { QuietButton(title: "Print") { maker.printReady() } }
    }
}

/// Apple's Files picker, to save a copy of a file in a folder the reader chooses and can see.
struct SaveToFiles: UIViewControllerRepresentable {
    let url: URL
    var completed: () -> Void = {}
    func makeCoordinator() -> Coordinator { Coordinator(completed: completed) }
    func makeUIViewController(context: Context) -> UIDocumentPickerViewController {
        let picker = UIDocumentPickerViewController(forExporting: [url], asCopy: true)
        picker.delegate = context.coordinator
        return picker
    }
    func updateUIViewController(_ controller: UIDocumentPickerViewController, context: Context) {}

    final class Coordinator: NSObject, UIDocumentPickerDelegate {
        let completed: () -> Void
        init(completed: @escaping () -> Void) { self.completed = completed }
        func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) { completed() }
    }
}

struct ShareSheet: UIViewControllerRepresentable {
    let url: URL
    var completed: () -> Void = {}
    func makeUIViewController(context: Context) -> UIActivityViewController {
        let controller = UIActivityViewController(activityItems: [url], applicationActivities: nil)
        controller.completionWithItemsHandler = { _, done, _, _ in if done { completed() } }
        return controller
    }
    func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}

extension View {
    /// Hands over a finished file as soon as there is one, whatever screen is up.
    func shares(_ maker: FileMaker) -> some View { modifier(Sharing(maker: maker)) }
}

private struct Sharing: ViewModifier {
    @Bindable var maker: FileMaker
    @Environment(Pages.self) private var pages
    @Environment(\.requestReview) private var requestReview

    func body(content: Content) -> some View {
        content.sheet(item: $maker.file) { item in
            // A file saved or sent is the export doing its job.
            ShareSheet(url: item.url) {
                ReviewAsk.once("ub.shareReviewVersion", after: 1) { requestReview() }
            }
        }
        .sheet(item: $maker.saving) { item in
            SaveToFiles(url: item.url) {
                ReviewAsk.once("ub.shareReviewVersion", after: 1) { requestReview() }
            }
            .ignoresSafeArea()
        }
        .onChange(of: maker.showing) { _, _ in pages.showFinished(maker) }
        .onChange(of: maker.printing) { _, item in
            guard let item else { return }
            maker.printing = nil
            Printer.print(item.url, named: item.url.deletingPathExtension().lastPathComponent)
        }
    }
}

/// Apple's print screen, for a finished PDF.
@MainActor
enum Printer {
    static func print(_ url: URL, named name: String) {
        guard UIPrintInteractionController.canPrint(url) else { return }
        let printer = UIPrintInteractionController.shared, info = UIPrintInfo(dictionary: nil)
        (info.jobName, info.outputType) = (name, .general)
        printer.printInfo = info
        printer.printingItem = url
        // An iPad shows it as a popover, which has to come out of something.
        let window = UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.keyWindow }.first
        if UIDevice.current.userInterfaceIdiom == .pad, let view = window?.rootViewController?.view {
            printer.present(from: CGRect(x: view.bounds.midX, y: view.bounds.maxY - 60, width: 1, height: 1), in: view, animated: true)
        } else {
            printer.present(animated: true)
        }
    }
}

/// Text on this phone's own clipboard: it is not handed to the reader's other devices, as
/// nothing here leaves the phone unasked.
enum Clipboard {
    static func copy(_ text: String) { UIPasteboard.general.setItems([[UTType.utf8PlainText.identifier: text]], options: [.localOnly: true]) }
}
