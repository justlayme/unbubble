import SwiftUI

/// What the reader is exporting. Remembered between launches.
enum ExportSource: String {
    case messages, notes
}

/// Messages or Notes, as two tabs: the chosen one is underlined. It must not look like a
/// button: filled in, it was the one thing on the first screen people tapped, and nothing
/// happened.
struct SourcePicker: View {
    @Binding var source: ExportSource

    var body: some View {
        HStack(spacing: 0) {
            segment(.messages, "Messages")
            Rectangle().fill(Theme.line).frame(width: 1)
            segment(.notes, "Notes")
        }
        .fixedSize(horizontal: false, vertical: true)
        .overlay(Rectangle().strokeBorder(Theme.line))
        .accessibilityElement(children: .contain)
        .accessibilityLabel("What to export")
    }

    private func segment(_ value: ExportSource, _ title: String) -> some View {
        let chosen = source == value
        return Button {
            withAnimation(.easeOut(duration: 0.15)) { source = value }
        } label: {
            Text(title.uppercased()).actionFont().kerning(1.4)
                .foregroundStyle(chosen ? Theme.signal : Theme.soft)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 8).padding(.vertical, 10)
                .frame(maxWidth: .infinity, minHeight: 48)
                .overlay(alignment: .bottom) { if chosen { Rectangle().fill(Theme.signal).frame(height: 2) } }
                .contentShape(Rectangle())
        }
        .buttonStyle(PressStyle())
        .accessibilityLabel(title)
        .accessibilityAddTraits(chosen ? .isSelected : [])
    }
}

/// A numbered step, read as one: "Step 1, title, detail", or "Done" once it is.
struct StepRow: View {
    let number: String
    let title: String
    let detail: String
    var done = false
    @ScaledMetric(relativeTo: .caption2) private var numberWidth: CGFloat = 22

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 14) {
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

// MARK: Home

extension NotesEngine {
    /// Off on every iPhone to begin with, and the export ends after a few notes without it.
    /// The bar over the start says both: where it is, and why.
    var setting: String? {
        sharesMany ? nil : "Turn this on first: Settings > Apps > Shortcuts > Advanced > Allow Sharing Large Amounts of Data, or the export stops after a few notes."
    }
}

struct NotesHomeView: View {
    @Environment(NotesEngine.self) private var notes
    @Environment(\.dynamicTypeSize) private var textSize
    @Environment(\.verticalSizeClass) private var height

    var body: some View {
        PixelMark(alive: true).frame(height: 132).frame(maxWidth: .infinity).padding(.top, 6)
        Text("Get your notes out, all at once.")
            .modifier(ScaledFont(38, weight: .semibold, relativeTo: .largeTitle)).tracking(-0.7)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
        Text("Export your notes as Markdown files in their folders, a printable PDF or a spreadsheet, with the day each one was made. No computer, and it all stays on your \(deviceName).")
            .foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        SmallLabel(text: "From the makers of The Grey Mirror", color: Theme.signal)
        if !textSize.pinsStart {
            StartBar(title: "Start notes export", isFirst: notes.opensPageFirst, setting: notes.setting) { Task { await notes.start() } }
        }
        VStack(spacing: 0) {
            Seam()
            // Off on every iPhone to begin with, and without it a run ends after three notes.
            StepRow(number: "01", title: "Turn on one setting",
                    detail: "Settings > Apps > Shortcuts > Advanced > Allow Sharing Large Amounts of Data. Without it \(deviceName) stops the export after a few notes. You can turn it off again afterwards.",
                    done: notes.sharesMany)
            Seam()
            StepRow(number: "02", title: "Add the Notes Shortcut",
                    detail: "Apple only lets Shortcuts read Notes. The first time, Start notes export opens Apple's page for it: tap Add Shortcut, then ◀\u{00A0}Unbubble at the top left to come back. You only do this once.",
                    done: notes.shortcutAdded)
            Seam()
            StepRow(number: "03", title: "Allow access",
                    detail: "Tap Always Allow whenever \(deviceName) asks, never Don't Allow. The Shortcut reads every note it is allowed to, in every folder.")
            Seam()
            StepRow(number: "04", title: "Stay in Shortcuts",
                    detail: "Until it brings you back, with the \(deviceName) unlocked and plugged in. A few hundred notes take a minute or two, a few thousand much longer.")
            Seam()
        }
        if height == .compact, textSize.pinsStart { LoopbackNotice() }
        if !notes.opensPageFirst {
            AddAgainButton(title: "Add the Notes Shortcut again", shortcut: NotesEngine.shortcutName) { Task { await notes.addShortcut() } }
        }
        HelpLinks()
    }
}

// MARK: Reading

struct NotesReadingView: View {
    @Environment(NotesEngine.self) private var notes

    var body: some View {
        Wordmark()
        VStack(alignment: .leading, spacing: 8) {
            SmallLabel(text: title, color: notes.phase == .paused ? .orange : Theme.signal)
                .accessibilityAddTraits(.isHeader)
            if notes.noteCount > 0 {
                VStack(alignment: .leading, spacing: 8) {
                    PixelText(text: notes.noteCount.formatted(), live: notes.phase == .reading)
                    Text(unit).font(.subheadline).foregroundStyle(Theme.soft)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.updatesFrequently)
            } else {
                PixelMark(alive: true).frame(height: 180).frame(maxWidth: .infinity).padding(.vertical, 6)
            }
        }
        if let fraction = notes.fraction {
            ZStack {
                Color.clear.frame(height: 44)
                ProgressView(value: fraction).tint(Theme.signal)
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(title)
            .accessibilityValue("\(notes.progress.position.formatted()) of \((notes.progress.total ?? 0).formatted()) notes sent")
            .accessibilityAddTraits(.updatesFrequently)
        }
        if notes.noteCount > 0 {
            HistoryGrid(days: notes.progress.days, noun: ("note", "notes"))
            Figures(items: [("Folders", notes.folderCount.formatted()), ("Words", notes.progress.words.formatted())])
        }
        Text(detail).font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        // iPhone asks to allow 127.0.0.1 while the run is opening.
        if notes.phase == .opening { LoopbackNotice() }
        if notes.phase == .paused {
            PrimaryButton(title: notes.hasExport ? "Resume in Shortcuts" : "Start the run again") { Task { await notes.resume() } }
        }
        if notes.hasExport {
            QuietButton(title: "Stop and use the \(notes.noteCount.formatted()) that arrived") { notes.finishNow() }
        }
        if notes.phase == .paused, !notes.hasExport {
            AddAgainButton(title: "Add the Notes Shortcut again", shortcut: NotesEngine.shortcutName) { Task { await notes.addShortcut() } }
        }
        DeleteButton(title: notes.hasExport ? "Cancel and delete" : "Cancel", what: notes.hasExport ? notes.countText : nil) { notes.clear() }
    }

    private var title: String {
        switch notes.phase {
        case .opening: "Opening Shortcuts"
        case .paused: "Paused"
        default: "Reading your notes"
        }
    }

    private var unit: String {
        let found = notes.noteCount == 1 ? "note found" : "notes found"
        guard let total = notes.progress.total, total > 0 else { return found }
        return "\(found), of \(total.formatted())"
    }

    private var detail: String {
        switch notes.phase {
        case .opening: "Tap Always Allow whenever \(deviceName) asks."
        case .paused: !notes.hasExport ? "Shortcuts hasn't sent anything yet. If \(deviceName) is asking you something there, answer it and tap Always Allow. Otherwise start the run again."
            : "Nothing is lost: every note that arrived is saved on this \(deviceName). Resume to run the Shortcut again (it passes over the notes already here), or use what arrived."
        default: "Shortcuts sends your notes newest first, one at a time, to Unbubble on this \(deviceName), and goes fastest when you stay in Shortcuts with the \(deviceName) unlocked. It brings you back when it's done. Your notes never leave this \(deviceName)."
        }
    }
}

// MARK: Finished

struct NotesFinishedView: View {
    @Environment(NotesEngine.self) private var notes

    var body: some View {
        Wordmark()
        if notes.hasExport {
            VStack(alignment: .leading, spacing: 8) {
                SmallLabel(text: "Your notes", color: Theme.signal).accessibilityAddTraits(.isHeader)
                VStack(alignment: .leading, spacing: 8) {
                    PixelText(text: notes.noteCount.formatted())
                    Text(span).font(.subheadline).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine)
            }
            HistoryGrid(days: notes.progress.days, noun: ("note", "notes"))
            Figures(items: [("Folders", notes.folderCount.formatted()), ("Words", notes.progress.words.formatted())])
            if notes.folderCount > 1 { folderChoice }
            VStack(spacing: 0) {
                Seam()
                OptionRow(glyph: .folder, title: "Markdown", detail: "A .zip with one Markdown file per note, in its folders, each with its title and dates. Ready for Obsidian, Bear, Notion or any text editor.",
                          tag: "Best for moving your notes") { export(.markdown) }
                Seam()
                OptionRow(glyph: .page, title: "PDF", detail: "A printable book of your notes: each one with its title, folder and dates, numbered pages and a fingerprint anyone can check.") { export(.pdf) }
                Seam()
                OptionRow(glyph: .table, title: "CSV", detail: "A spreadsheet with one row per note: title, folder, the day it was made and last changed, and its text.") { export(.csv) }
                Seam()
            }
            .disabled(notes.maker.isBusy)
            if notes.progress.stoppedEarly {
                Note(stoppedLine)
            } else if notes.progress.unread > 0 || missing > 0 {
                Note(notMovedLine)
            }
            if let blank = notes.progress.blank, blank > 0 {
                Note(blank == 1 ? "1 note came with a title and no text, as locked notes do. To get its text, open it in Notes, remove its lock and export again."
                     : "\(blank.formatted()) notes came with a title and no text, as locked notes do. To get their text, open them in Notes, remove their locks and export again.")
            }
            Note("Photos, drawings and files inside notes stay in Notes; each file says how many a note has. Folders with the same name are put together.")
            DeleteButton(title: "Delete this notes export and start over", what: notes.countText) { notes.clear() }
        } else {
            Text("No notes came through").font(.title.weight(.semibold))
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text("Shortcuts didn't hand over any notes. Check that you tapped Always Allow when \(deviceName) asked about Notes, and that the Notes app on this \(deviceName) shows your notes, then try again.")
                .foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            PrimaryButton(title: "Start again") { notes.clear() }
        }
    }

    private var missing: Int {
        guard !notes.progress.doneReceived, let total = notes.progress.total else { return 0 }
        return max(0, total - notes.noteCount - notes.progress.unread)
    }

    private var notMovedLine: String {
        let count = max(missing, notes.progress.unread)
        return "\(count.formatted()) of the notes \(deviceName) listed didn't come through, so they aren't in these files."
    }

    private var stoppedLine: String {
        guard let total = notes.progress.total, total > notes.noteCount else { return "You stopped the export early. These files hold the notes that arrived." }
        return "You stopped the export early, with \(notes.noteCount.formatted()) of \(total.formatted()) notes. These files hold the ones that arrived, newest changes first. Delete and start again for all of them."
    }

    private var span: String {
        let unit = notes.noteCount == 1 ? "note" : "notes"
        guard let oldest = notes.progress.oldest, let newest = notes.progress.newest else { return unit }
        let day = { (time: TimeInterval) in Date(timeIntervalSince1970: time).formatted(date: .abbreviated, time: .omitted) }
        return Calendar.current.isDate(Date(timeIntervalSince1970: oldest), inSameDayAs: Date(timeIntervalSince1970: newest))
            ? "\(unit), made \(day(oldest))" : "\(unit), made \(day(oldest)) to \(day(newest))"
    }

    /// Folders, largest first, each with its count.
    private var folders: [(key: String, name: String, count: Int)] {
        let many = notes.manyAccounts
        return notes.progress.folders.map { ($0.key, NotesFolders.name($0.key, manyAccounts: many), $0.value) }
            .sorted { $0.count != $1.count ? $0.count > $1.count : $0.name.localizedStandardCompare($1.name) == .orderedAscending }
    }

    private var folderChoice: some View {
        @Bindable var notes = notes
        return VStack(alignment: .leading, spacing: 4) {
            Toggle(isOn: $notes.someFolders.animation()) {
                Text("Only export some folders").font(.headline).foregroundStyle(Theme.ink)
            }
            .tint(Theme.signal)
            .onChange(of: notes.someFolders) { _, on in
                if on { notes.chosen = Set(notes.progress.folders.keys) }
            }
            if notes.someFolders {
                ForEach(folders, id: \.key) { folder in
                    Toggle(isOn: Binding(get: { notes.chosen.contains(folder.key) },
                                         set: { on in if on { notes.chosen.insert(folder.key) } else { notes.chosen.remove(folder.key) } })) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(folder.name).font(.subheadline).foregroundStyle(Theme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: 8)
                            Text(folder.count.formatted()).font(.subheadline.monospacedDigit()).foregroundStyle(Theme.soft)
                        }
                    }
                    .tint(Theme.signal)
                    .accessibilityValue(notes.chosen.contains(folder.key) ? "Included, \(folder.count) notes" : "Left out, \(folder.count) notes")
                }
                Note(chosenLine)
            }
        }
        .disabled(notes.maker.isBusy)
    }

    private var chosenLine: String {
        let count = notes.progress.folders.filter { notes.chosen.contains($0.key) }.values.reduce(0, +)
        return count == 0 ? "Choose at least one folder." : "Every file below holds the \(count.formatted()) \(count == 1 ? "note" : "notes") in these folders."
    }

    private enum Format { case markdown, pdf, csv }

    private func export(_ format: Format) {
        let title = switch format { case .markdown: "Markdown"; case .pdf: "PDF"; case .csv: "CSV" }
        let folders = notes.someFolders ? notes.chosen : nil
        let notes = notes
        notes.maker.make(title) { report in
            var record = try await notes.record()
            if let folders { record = record.only(folders: folders) }
            guard !record.notes.isEmpty else { throw NotesExporter.Failure.noFolder }
            return switch format {
            case .markdown: try NotesExporter.markdown(record)
            case .csv: try NotesExporter.csv(record)
            case .pdf: try NotesExporter.pdf(record, progress: report)
            }
        }
    }
}
