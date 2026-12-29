import PDFKit
import SwiftUI
import WebKit

/// The first of the file as it would be made now, redrawn a moment after a choice changes.
struct PreviewPane: View {
    @Environment(ExportEngine.self) private var engine
    let options: ExportOptions
    /// How tall the picture may be.
    let height: CGFloat
    @State private var shown: ExportPreview?
    @State private var failure: String?
    @State private var isWorking = true
    /// Which choices the picture is of: first pages that come late for others are not shown.
    @State private var drawn: ExportOptions?
    @State private var wanted: ExportOptions?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ZStack {
                Rectangle().fill(Color.white.opacity(0.035))
                switch shown {
                case .pages(let data, _, _, _): PagesView(data: data, height: height)
                case .table(let rows, _): TableView(rows: rows)
                case .text(let text, _): TextFileView(text: text)
                case .web(let page, _): WebPageView(page: page).accessibilityLabel("Preview of the web page")
                case nil:
                    if let failure { Text(failure).font(.subheadline).foregroundStyle(.orange).padding(20) }
                    else { ProgressView().tint(Theme.signal).accessibilityLabel("Making the preview") }
                }
            }
            .frame(height: height)
            .clipped()
            .overlay(Rectangle().strokeBorder(Theme.line))
            .opacity(isWorking && shown != nil && drawn != options ? 0.55 : 1)
            Text(caption).font(.footnote.monospacedDigit()).foregroundStyle(Theme.soft)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("preview-caption")
        }
        // Choosing again starts it over, and what was under way stops.
        .task(id: options) {
            (isWorking, wanted) = (true, options)
            do {
                if shown != nil { try await Task.sleep(for: .milliseconds(350)) }
                let options = options
                let made = try await engine.preview(options) { first in
                    Task { @MainActor in
                        guard isWorking, wanted == options, drawn != options else { return }
                        (shown, failure, drawn) = (first, nil, options)
                    }
                }
                try Task.checkCancellation()
                (shown, failure, drawn) = (made, nil, options)
            } catch is CancellationError {
                return
            } catch {
                // What went wrong with choices that are no longer wanted says nothing about these.
                guard !Task.isCancelled else { return }
                (shown, failure, drawn) = (nil, error.localizedDescription, nil)
            }
            isWorking = false
        }
    }

    private var caption: String {
        if isWorking, drawn == options { return "The first pages. Counting the rest" }
        if isWorking { return shown == nil ? "Making the preview" : "Updating the preview" }
        switch shown {
        case .pages(_, let some, let all, let volumes):
            guard let all else { return "" }
            return (all == 1 ? "1 page" : "\(all.formatted()) pages") + (volumes > 1 ? " in \(volumes.formatted()) files" : "")
                + (some < all ? ". The first of them are shown here" : "")
        case .table(let rows, let messages):
            return (messages == 1 ? "1 message, on a row of its own" : "\(messages.formatted()) messages, each on a row of its own") + (rows.count - 1 < messages ? ". The first are shown here" : "")
        case .text(_, let isCut), .web(_, let isCut): return isCut ? "The beginning of the file" : "The whole file"
        case nil: return ""
        }
    }
}

/// PDFKit's own pages, one at a time, turned with a swipe or the buttons under them.
private struct PagesView: View {
    let data: Data
    let height: CGFloat
    @State private var page = 0
    @State private var count = 1

    var body: some View {
        VStack(spacing: 0) {
            PDFPages(data: data, page: $page, count: $count)
            HStack(spacing: 0) {
                turn("Previous page", isBack: true).disabled(page == 0)
                Text("\((page + 1).formatted()) / \(count.formatted())").font(.footnote.monospacedDigit()).foregroundStyle(Theme.soft)
                    .frame(maxWidth: .infinity)
                    .accessibilityLabel("Page \(page + 1) of the \(count) shown")
                turn("Next page", isBack: false).disabled(page >= count - 1)
            }
            .dynamicTypeSize(...DynamicTypeSize.accessibility2)
            .background(Theme.ground)
        }
    }

    private func turn(_ title: String, isBack: Bool) -> some View {
        Button { page = max(0, min(count - 1, page + (isBack ? -1 : 1))) } label: {
            PixelGlyph(shape: .arrow, color: Theme.ink).frame(width: 14).rotationEffect(.degrees(isBack ? 180 : 0))
                .frame(width: 64, height: 48).contentShape(Rectangle())
        }
        .buttonStyle(PressStyle())
        .accessibilityLabel(title)
    }
}

private struct PDFPages: UIViewRepresentable {
    let data: Data
    @Binding var page: Int
    @Binding var count: Int
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> PDFView {
        let view = PDFView()
        (view.displayMode, view.displayDirection, view.autoScales, view.displaysPageBreaks) = (.singlePage, .horizontal, true, true)
        view.backgroundColor = .clear
        view.accessibilityIdentifier = "preview-pages"
        if !reduceMotion { view.usePageViewController(true) }
        context.coordinator.view = view
        NotificationCenter.default.addObserver(context.coordinator, selector: #selector(Coordinator.turned), name: .PDFViewPageChanged, object: view)
        return view
    }

    func updateUIView(_ view: PDFView, context: Context) {
        let coordinator = context.coordinator
        coordinator.turnedTo = { index in if page != index { page = index } }
        if coordinator.data != data, let document = PDFDocument(data: data) {
            coordinator.data = data
            // The same page of the new file, so what a choice did to it can be seen.
            let place = min(page, max(0, document.pageCount - 1))
            view.document = document
            view.autoScales = true
            if let shown = document.page(at: place) { view.go(to: shown) }
            let pages = document.pageCount
            Task { @MainActor in
                count = max(1, pages)
                page = place
            }
        } else if let document = view.document, let wanted = document.page(at: page), view.currentPage != wanted {
            view.go(to: wanted)
        }
    }

    static func dismantleUIView(_ view: PDFView, coordinator: Coordinator) { NotificationCenter.default.removeObserver(coordinator) }

    @MainActor
    final class Coordinator: NSObject {
        var data: Data?
        weak var view: PDFView?
        var turnedTo: (Int) -> Void = { _ in }

        @objc func turned() {
            guard let view, let shown = view.currentPage, let index = view.document?.index(for: shown) else { return }
            turnedTo(index)
        }
    }
}

/// The spreadsheet's first rows, its headings above them.
private struct TableView: View {
    let rows: [[String]]

    var body: some View {
        ScrollView([.horizontal, .vertical]) {
            Grid(alignment: .topLeading, horizontalSpacing: 0, verticalSpacing: 0) {
                ForEach(Array(rows.enumerated()), id: \.offset) { index, row in
                    GridRow {
                        ForEach(Array(row.enumerated()), id: \.offset) { _, cell in
                            Text(cell).font(.system(.caption, design: .monospaced).weight(index == 0 ? .bold : .regular))
                                .foregroundStyle(index == 0 ? Theme.signal : Theme.ink)
                                .lineLimit(2)
                                .frame(maxWidth: 240, alignment: .leading)
                                .fixedSize(horizontal: true, vertical: false)
                                .padding(.horizontal, 10).padding(.vertical, 7)
                        }
                    }
                    .accessibilityElement(children: .combine)
                }
            }
        }
        .accessibilityLabel("Preview of the spreadsheet")
    }
}

private struct TextFileView: View {
    let text: String

    var body: some View {
        ScrollView {
            Text(text).font(.system(.caption, design: .monospaced)).foregroundStyle(Theme.ink)
                .frame(maxWidth: .infinity, alignment: .leading).padding(12)
        }
    }
}

/// The page as a browser shows it, with nothing to fetch and no scripts to run.
private struct WebPageView: UIViewRepresentable {
    let page: String

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> WKWebView {
        let setup = WKWebViewConfiguration()
        setup.websiteDataStore = .nonPersistent()
        setup.defaultWebpagePreferences.allowsContentJavaScript = false
        setup.dataDetectorTypes = []
        let view = WKWebView(frame: .zero, configuration: setup)
        view.navigationDelegate = context.coordinator
        view.allowsLinkPreview = false
        return view
    }

    func updateUIView(_ view: WKWebView, context: Context) {
        guard context.coordinator.page != page else { return }
        context.coordinator.page = page
        view.loadHTMLString(page, baseURL: nil)
    }

    final class Coordinator: NSObject, WKNavigationDelegate {
        var page: String?
        /// The page itself and its own months, and no link out of a message.
        func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
            action.request.url?.scheme == "about" ? .allow : .cancel
        }
    }
}
