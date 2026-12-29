import SwiftUI

@main
struct UnbubbleApp: App {
    @State private var engine = ExportEngine()
    @State private var notes = NotesEngine()
    @State private var pages = Pages()
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(engine)
                .environment(notes)
                .environment(pages)
                .preferredColorScheme(.dark)
                .task {
                    // A file iOS opened the app with has been claimed long before this.
                    try? await Task.sleep(for: .seconds(20))
                    TemporaryFiles.sweepHandedOver()
                }
                // Shortcuts comes back through the run link when a Notes run ends, or a
                // Messages one fails. Export 5 also opens unbubble://… to bring the app
                // forward, which needs nothing more.
                .onOpenURL { url in
                    // A zip opened from Files or another app: see whether it has changed.
                    if url.isFileURL { return open(url) }
                    guard url.scheme == "unbubble" else { return }
                    switch url.host {
                    case "notes": notes.returned(RunReturn(url))
                    case "messages": Task { await engine.returned(RunReturn(url)) }
                    default: break
                    }
                }
        }
        .onChange(of: scenePhase) { _, phase in
            engine.sceneChanged(to: phase)
            notes.sceneChanged(to: phase)
        }
    }

    private func open(_ url: URL) {
        let makers = [engine.maker, notes.maker], isCovered = makers.contains { $0.file != nil || $0.saving != nil }
        // A share sheet that is up goes first: nothing can open over it, and the file it was
        // for stays offered at the foot of the screen.
        for maker in makers { (maker.file, maker.saving) = (nil, nil) }
        Task {
            if isCovered { try? await Task.sleep(for: .milliseconds(700)) }
            pages.check(url)
        }
    }
}
