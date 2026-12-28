import SwiftUI

/// The files made for one matter, in order, with their exhibit letters and page labels.
struct ExhibitsView: View {
    @Environment(ExportEngine.self) private var engine
    @State private var maker = FileMaker(name: "exhibit list")
    @State private var editing: ExhibitList.Entry?
    @State private var failure: String?

    private var list: ExhibitList { engine.exhibits }
    /// Whatever was made from this chat and isn't on the list, newest first. A file that was sent
    /// off weeks ago can still go on it, with the SHA-256 it had: made again it would have another.
    private var waiting: [ExportEngine.Made] { engine.madeFiles.filter { !list.holds($0.exhibit) } }
    @State private var showsAll = false
    @Environment(\.dynamicTypeSize) private var textSize
    private var hasBar: Bool { maker.isBusy || maker.failure != nil || maker.ready != nil }

    var body: some View {
        SheetPage(title: "Exhibit list", topped: hasBar && !FileBar.isPinned(textSize)) {
            if hasBar, !FileBar.isPinned(textSize) { FileBar(maker: maker) }
            VStack(alignment: .leading, spacing: 8) {
                Text(list.entries.isEmpty ? "Nothing on it yet" : list.entries.count == 1 ? "1 exhibit" : "\(list.entries.count.formatted()) exhibits").pageHeading()
                Note("For files that go together, from one chat or several: which exhibit each one is, its dates, its pages and its SHA-256. The list stays when an export is deleted. It holds no messages and no files.")
            }
            if let failure { Text(failure).font(.subheadline.weight(.semibold)).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true) }
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(list.entries.enumerated()), id: \.element.id) { index, entry in row(entry, index) }
            }
            made
            if !list.entries.isEmpty {
                PrimaryButton(title: "Make a PDF of the list") { make(.pdf) }
                QuietButton(title: "Make a CSV of the list") { make(.csv) }
                Erase(title: "Delete the exhibit list", what: "the exhibit list", note: "The files on it are not touched.") { list.clear() }
            }
        } foot: {
            if hasBar, FileBar.isPinned(textSize) { Foot { FileBar(maker: maker) } }
        }
        .shares(maker)
        .sheet(item: $editing) { ExhibitEditor(entry: $0) }
    }

    @ViewBuilder private var made: some View {
        if !waiting.isEmpty {
            VStack(alignment: .leading, spacing: 0) {
                SmallLabel(text: "Files you made from this chat", color: Theme.signal).accessibilityAddTraits(.isHeader).padding(.bottom, 12)
                ForEach(waiting.prefix(showsAll ? waiting.count : 3)) { file in
                    VStack(alignment: .leading, spacing: 10) {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(file.exhibit.file).font(.subheadline.weight(.semibold))
                            Text("Made \(Date(timeIntervalSince1970: file.exhibit.madeAt).formatted(date: .abbreviated, time: .shortened)) · \(facts(file.exhibit))")
                                .font(.footnote).foregroundStyle(Theme.soft)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityElement(children: .combine)
                        SecondaryButton(title: "Add it as Exhibit \(list.label(for: file.exhibit))") { add(file.exhibit) }
                            .accessibilityHint(file.exhibit.file)
                    }
                    .padding(.vertical, 14)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .overlay(alignment: .top) { Seam() }
                }
                if waiting.count > 3 { QuietButton(title: showsAll ? "Show fewer" : "Show all \(waiting.count.formatted())") { showsAll.toggle() } }
            }
        } else if list.entries.isEmpty {
            Note("Make a PDF, a spreadsheet or a package first. Then come back here to add it.")
        }
    }

    private func add(_ entry: ExhibitList.Entry) {
        let label = list.label(for: entry)
        change {
            var entry = entry
            (entry.id, entry.label) = (UUID(), label)
            try list.add(entry)
        }
        if failure == nil { AccessibilityNotification.Announcement("Added as Exhibit \(label).").post() }
    }

    private func change(_ work: () throws -> Void) {
        do {
            try work()
            failure = nil
        } catch {
            failure = error.localizedDescription
            AccessibilityNotification.Announcement(error.localizedDescription).post()
        }
    }

    private func make(_ kind: ExhibitList.Kind) {
        let entries = list.entries, paper = engine.options.paper
        maker.make("exhibit list") { _ in try ExhibitList.file(entries, as: kind, paper: paper) }
    }

    private func row(_ entry: ExhibitList.Entry, _ index: Int) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            VStack(alignment: .leading, spacing: 4) {
                SmallLabel(text: "Exhibit \(entry.label)", color: Theme.signal)
                Text(entry.title).font(.headline)
                Text(facts(entry)).font(.footnote).foregroundStyle(Theme.soft)
                Text(entry.file).font(.footnote).foregroundStyle(Theme.soft)
            }
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityElement(children: .combine)
            Menu {
                Button("Edit") { editing = entry }
                if index > 0 { Button("Move up") { change { try list.move(from: [index], to: index - 1) } } }
                if index < list.entries.count - 1 { Button("Move down") { change { try list.move(from: [index], to: index + 2) } } }
                Button("Take off the list", role: .destructive) { change { try list.remove(entry.id) } }
            } label: {
                FootnoteLabel(text: "Edit or move").font(.footnote.weight(.semibold)).foregroundStyle(Theme.ink)
            }
            .accessibilityLabel("Edit or move Exhibit \(entry.label)")
        }
        .padding(.vertical, 14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .overlay(alignment: .top) { Seam() }
    }

    private func facts(_ entry: ExhibitList.Entry) -> String {
        var parts = [entry.messages == 1 ? "1 message" : "\(entry.messages.formatted()) messages"]
        if let first = entry.first, let last = entry.last {
            var format = Date.FormatStyle(date: .abbreviated, time: .omitted)
            if let zone = TimeZone(identifier: entry.timeZone) { format.timeZone = zone }
            parts.append("\(Date(timeIntervalSince1970: first).formatted(format)) to \(Date(timeIntervalSince1970: last).formatted(format))")
        }
        if let pages = entry.pages { parts.append(pages == 1 ? "1 page" : "\(pages.formatted()) pages") }
        if let labels = entry.labels { parts.append("\(labels.first) to \(labels.last)") }
        return parts.joined(separator: " · ")
    }
}

/// What the reader can change of an exhibit: its letter or number, and what it is. The rest
/// is what its file says.
private struct ExhibitEditor: View {
    @Environment(ExportEngine.self) private var engine
    @Environment(\.dismiss) private var dismiss
    @State var entry: ExhibitList.Entry
    @State private var failure: String?

    init(entry: ExhibitList.Entry) { _entry = State(initialValue: entry) }

    var body: some View {
        SheetPage(title: "Exhibit \(entry.label)") {
            VStack(alignment: .leading, spacing: 6) {
                Text("Letter or number").font(.subheadline.weight(.semibold))
                TextField("", text: $entry.label).textInputAutocapitalization(.characters).autocorrectionDisabled().fieldBox().accessibilityLabel("Letter or number")
            }
            VStack(alignment: .leading, spacing: 6) {
                Text("What it is").font(.subheadline.weight(.semibold))
                TextField("", text: $entry.about, prompt: hint("Messages with \(entry.conversation)"), axis: .vertical).fieldBox().accessibilityLabel("What it is")
            }
            Note("This changes the list only. A letter printed in the file itself stays as it was made.")
            if let failure { Text(failure).font(.subheadline.weight(.semibold)).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true) }
            PrimaryButton(title: "Save") {
                do {
                    try engine.exhibits.add(entry)
                    dismiss()
                } catch {
                    failure = error.localizedDescription
                    AccessibilityNotification.Announcement(error.localizedDescription).post()
                }
            }
        }
    }
}
