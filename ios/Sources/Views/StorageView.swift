import SwiftUI

/// What Unbubble keeps on this phone, by kind, and how to delete each of them.
struct StorageView: View {
    @Environment(ExportEngine.self) private var engine
    @Environment(NotesEngine.self) private var notes
    @State private var use: StorageUse?

    var body: some View {
        SheetPage(title: "Storage") {
            VStack(alignment: .leading, spacing: 8) {
                SmallLabel(text: "On this \(deviceName)", color: Theme.signal)
                Text(use.map { StorageUse.words($0.total) } ?? "Counting").pageHeading()
                    .accessibilityIdentifier("storage-total")
                Note("This is all that Unbubble keeps, and it is left out of iCloud and computer backups. Copies you saved or shared are yours, and are not counted here.")
            }
            if let use {
                VStack(alignment: .leading, spacing: 0) {
                    Seam()
                    part("Messages", use.messages, engine.hasExport ? "\(engine.countText) with \(engine.chatName), and the log of how they were read." : "No chat has been read.",
                         "Delete the whole export", isShown: engine.hasExport, what: engine.countText,
                         note: "Its photos and files, and every file made from it, go with it. Nothing in Messages changes.") {
                        engine.clear()
                        engine.reach = .everything
                    }
                    part("Photos and files", use.photos, engine.savedFiles == 0 ? "None have been saved." : "\(engine.savedFiles.formatted()) saved with this chat.",
                         "Delete the photos and files", isShown: engine.savedFiles > 0 && engine.phase == .finished, what: engine.savedFiles == 1 ? "1 photo or file" : "\(engine.savedFiles.formatted()) photos and files",
                         note: "The messages stay. Unbubble can go back for the photos later, if they are still in Messages.") { engine.deleteFiles() }
                    part("Files you made", use.files, "PDFs, spreadsheets and packages that are still in the app. Copies you saved or shared stay where they are.",
                         "Delete the files you made", isShown: use.files > 0, what: "the files you made",
                         note: "The export they were made from stays, so you can make them again.") { engine.deleteMadeFiles() }
                    part("Notes", use.notes + use.notesFiles, notes.hasExport ? "\(notes.countText), and any files made from them." : "No notes have been read.",
                         "Delete the notes export", isShown: notes.hasExport, what: notes.countText, note: "Nothing in the Notes app changes.") { notes.clear() }
                    part("Exhibit list", use.exhibits, engine.exhibits.entries.isEmpty ? "It is empty." : "It lists \(engine.exhibits.entries.count.formatted()) \(engine.exhibits.entries.count == 1 ? "file" : "files"), and holds none of them.",
                         "Delete the exhibit list", isShown: use.exhibits > 0, what: "the exhibit list", note: "The files on it are not touched.") { engine.exhibits.clear() }
                }
                .disabled(isBusy)
                if isBusy { Note("Nothing can be deleted while Unbubble is reading or making a file.") }
            } else {
                ProgressView().tint(Theme.signal).accessibilityLabel("Counting")
            }
        }
        .task { await count() }
    }

    private var isBusy: Bool {
        engine.maker.isBusy || notes.maker.isBusy || [.opening, .reading].contains(engine.phase) || [.opening, .reading].contains(notes.phase)
    }

    private func count() async { use = await Task.detached(priority: .userInitiated) { StorageUse.measure() }.value }

    private func part(_ title: String, _ bytes: Int, _ detail: String, _ delete: String, isShown: Bool, what: String, note: String, _ action: @escaping () -> Void) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            VStack(alignment: .leading, spacing: 4) {
                Figures(items: [(title, StorageUse.words(bytes))])
                Note(detail)
            }
            .accessibilityElement(children: .combine)
            if isShown {
                Erase(title: delete, what: what, note: note) {
                    action()
                    Task { await count() }
                }
            }
        }
        .padding(.vertical, 14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .overlay(alignment: .bottom) { Seam() }
    }
}

/// A delete that says what else goes and what stays.
struct Erase: View {
    let title: String
    let what: String
    let note: String
    let action: () -> Void
    @State private var asks = false

    var body: some View {
        Button { asks = true } label: { FootnoteLabel(text: title) }
            .font(.footnote.weight(.semibold)).foregroundStyle(.orange)
            .confirmationDialog("Delete \(what)?", isPresented: $asks, titleVisibility: .visible) {
                Button("Delete \(what)", role: .destructive, action: action)
                Button("Keep", role: .cancel) {}
            } message: { Text(note) }
    }
}
