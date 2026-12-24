import SwiftUI

@main
struct UnbubbleApp: App {
    @State private var engine = ExportEngine()
    @State private var notes = NotesEngine()
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(engine)
                .environment(notes)
                .preferredColorScheme(.dark)
                // Shortcuts comes back through the run link when a Notes run ends, or a
                // Messages one fails. Export 5 also opens unbubble://… to bring the app
                // forward, which needs nothing more.
                .onOpenURL { url in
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
}
