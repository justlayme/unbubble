import StoreKit
import SwiftUI
import UniformTypeIdentifiers

/// The number of a package's list, as people write numbers down: in groups.
struct SumText: View {
    let sum: String

    private var groups: String {
        stride(from: 0, to: sum.count, by: 8).map { String(sum.dropFirst($0).prefix(8)) }.joined(separator: " ")
    }

    var body: some View {
        Text(groups).font(.system(.footnote, design: .monospaced).weight(.medium)).foregroundStyle(Theme.ink)
            .fixedSize(horizontal: false, vertical: true)
            .speechSpellsOutCharacters()
            .accessibilityIdentifier("sum")
    }
}

/// Stays on the finished screen once a package is made: the zip can be shared and gone, and
/// this number is what ties it to this export later.
struct PackageCard: View {
    let made: ExportLog.Entry

    var body: some View {
        if let file = made.file, let sum = file.manifest {
            let isPackage = file.format == ExportOptions.Format.package.rawValue
            OfferCard {
                SmallLabel(text: "Write this number down", color: Theme.signal).accessibilityAddTraits(.isHeader)
                SumText(sum: sum)
                Note("It belongs to the \(isPackage ? "package" : "zip with a list of files") you made on \(Date(timeIntervalSince1970: made.at).formatted(date: .abbreviated, time: .shortened)). Keep it apart from that file, on paper or in an email to yourself. Anyone who has both can tell whether the file was changed.")
                CopyButton(title: "Copy the number", text: sum)
            }
        }
    }
}

/// A package the moment it is made, or a PDF zipped with a list of files: what is in it, the number to write down, and how
/// whoever gets it can check it.
struct PackageResult: View {
    @Environment(ExportEngine.self) private var engine
    let file: ExportFile
    @State private var shares: ExportFile?
    @State private var saves: ExportFile?
    @State private var listed: String?
    private var what: String { file.isPackage ? "package" : "zip" }
    @Environment(\.requestReview) private var requestReview

    var body: some View {
        SheetPage(title: file.isPackage ? "Evidence package" : "PDF with a list") {
            VStack(alignment: .leading, spacing: 8) {
                SmallLabel(text: "Ready", color: Theme.signal)
                Text(file.isPackage ? "Your evidence package is ready" : "Your zip is ready").pageHeading().accessibilityIdentifier("package-ready")
                Note(file.url.lastPathComponent)
            }
            Figures(items: [("Messages", (file.exhibit?.messages ?? 0).formatted()), ("PDF pages", (file.pages ?? 0).formatted()), ("Size", StorageUse.words(file.bytes))])
            photos
            if let sum = file.manifest {
                OfferCard {
                    SmallLabel(text: "Write this number down", color: Theme.signal).accessibilityAddTraits(.isHeader)
                    SumText(sum: sum)
                    Note("It is the SHA-256 of \(file.list ?? "the list") inside the \(what). Keep it apart from the \(what), on paper or in an email to yourself. It stays on the finished screen too.")
                    CopyButton(title: "Copy the number", text: sum)
                }
            }
            PrimaryButton(title: "Save to Files") { saves = file }
            SecondaryButton(title: "Share the \(what)") { shares = file }
            if let entry = file.exhibit, !engine.exhibits.holds(entry) {
                QuietButton(title: "Add it to the exhibit list") {
                    listed = engine.exhibits.take(entry)
                    AccessibilityNotification.Announcement(listed ?? "").post()
                }
            }
            if let listed { Note(listed) }
            VStack(alignment: .leading, spacing: 8) {
                SmallLabel(text: "What the number is for").accessibilityAddTraits(.isHeader)
                Note("If one letter in one file of the \(what) changes, the check says which file. If the list itself is changed too, its number is no longer the one you wrote down.")
                Note("It shows that the files are as they were when the \(what) was made. It does not prove what was on a phone, or who made it. Every court has its own rules: ask a lawyer what yours wants.")
                Note("To check it, open the \(what) with Unbubble on any iPhone or iPad and tap Check an export. \(file.isPackage ? "The file called Read me first says how to check it on a computer without Unbubble." : "On a Mac, shasum -a 256 -c Manifest.txt does the same in Terminal, in the unzipped folder.")")
            }
        }
        .sheet(item: $shares) { ShareSheet(url: $0.url, completed: done) }
        .sheet(item: $saves) { SaveToFiles(url: $0.url, completed: done).ignoresSafeArea() }
    }

    private func done() { ReviewAsk.once("ub.shareReviewVersion", after: 1) { requestReview() } }

    /// A photo that is missing matters most in the file that goes to a lawyer, so it is said here.
    @ViewBuilder private var photos: some View {
        if let photos = file.photos, photos.added + photos.missing > 0 {
            let count = { (n: Int) in n == 1 ? "1 photo or file" : "\(n.formatted()) photos and files" }
            VStack(alignment: .leading, spacing: 6) {
                Text(photos.added == 0 ? "No photos or files are in it." : count(photos.added) + (photos.added == 1 ? " is in it." : " are in it."))
                    .font(.subheadline.weight(.semibold))
                if photos.missing > 0 {
                    Text("About \(count(photos.missing)) that the messages show \(photos.missing == 1 ? "is" : "are") not in it. "
                         + (photos.added == 0 && engine.hasNoPhotosYet ? "They haven't been added to this export: add them on the finished screen, then make it again." : "They weren't looked for, are no longer on this \(deviceName), or weren't handed over."))
                        .font(.subheadline).foregroundStyle(.orange)
                }
            }
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("package-photos")
        }
    }
}

/// Opens the check, from the first screen and from a finished export.
struct CheckButton: View {
    @Environment(Pages.self) private var pages

    var body: some View { QuietButton(title: "Check an export") { pages.check() } }
}

/// Says whether a package, or files out of one, still match their list.
struct CheckView: View {
    /// What it opens on: a file that was opened from Files or another app.
    var opened: URL?
    @State private var picks = false
    @State private var progress: Double?
    /// The check under way. What one that was cancelled still has to say is not shown for the next.
    @State private var current = UUID()
    @State private var report: PackageCheck.Report?
    @State private var failure: String?
    @State private var work: Task<Void, Never>?
    @State private var number = ""
    @State private var showsAll = false

    var body: some View {
        SheetPage(title: "Check an export") {
            if let report { result(report) } else { intro }
            if let failure {
                Text(failure).font(.subheadline.weight(.semibold)).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
            }
            if let progress {
                ProgressView(value: progress) { Text("Checking").font(.subheadline) }.tint(Theme.signal)
                QuietButton(title: "Cancel") { stop() }
            }
            PrimaryButton(title: report == nil ? "Choose a package" : "Check another") { picks = true }.disabled(progress != nil)
            if let report {
                ShareLink(item: PackageCheck.text(report)) {
                    Text("SHARE THIS RESULT").actionFont().kerning(1.2).foregroundStyle(Theme.ink)
                        .frame(maxWidth: .infinity, minHeight: 52).overlay(Rectangle().strokeBorder(Theme.line)).contentShape(Rectangle())
                }
                .buttonStyle(PressStyle())
                .accessibilityLabel("Share this result")
            }
        }
        .fileImporter(isPresented: $picks, allowedContentTypes: [.zip, .folder, .item], allowsMultipleSelection: true) { picked in
            switch picked {
            case .success(let urls): check(urls)
            case .failure(let error): failure = "Couldn't open it: \(error.localizedDescription)"
            }
        }
        .onAppear { if let opened, report == nil, work == nil { check([opened]) } }
        .onDisappear {
            work?.cancel()
            // Another app may hand over a copy rather than the file itself. It is not kept.
            if let opened { TemporaryFiles.release(opened) }
        }
    }

    @ViewBuilder private var intro: some View {
        Text("Has anything in it changed?").font(.title2.weight(.semibold)).fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
        Text("Pick an evidence package made with Unbubble. Every file in it is compared with the list that came with it, on this \(deviceName) and without the internet. Nothing in it is changed or sent anywhere.")
            .foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        Note("It can be the zip, its folder once unzipped, or single files. With single files, pick \(Exporter.PackageName.list) too.")
    }

    @ViewBuilder private func result(_ report: PackageCheck.Report) -> some View {
        let isGood = report.result == .allMatch || report.result == .pickedMatch && report.matching > 0
        let hasList = report.listSHA256 != nil
        VStack(alignment: .leading, spacing: 8) {
            SmallLabel(text: report.name, color: isGood ? Theme.signal : .orange)
            Text(PackageCheck.headline(report)).font(.title2.weight(.semibold)).fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("check-result")
        }
        ForEach(report.warnings, id: \.self) { Text($0).font(.subheadline).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true) }
        if let sum = report.listSHA256 { numbers(sum) }
        Note(PackageCheck.explanation(report))
        if !report.claims.rows.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                SmallLabel(text: "What the package says it is").accessibilityAddTraits(.isHeader)
                ForEach(report.claims.rows, id: \.label) { row in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(row.label).font(.caption).foregroundStyle(Theme.soft)
                        Text(row.value).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                    }
                    .accessibilityElement(children: .combine)
                }
            }
        }
        if case .severalLists(let lists) = report.result { ForEach(lists, id: \.self) { Text($0).font(.footnote).foregroundStyle(Theme.soft) } }
        let problems = hasList ? report.problems : [], rest = hasList ? report.items.filter { !$0.isProblem } : report.items
        // Thousands of photos make a long list: only what can be seen is made.
        LazyVStack(alignment: .leading, spacing: 0) {
            ForEach(problems) { FileLine(item: $0) }
            if hasList, !rest.isEmpty {
                QuietButton(title: showsAll ? "Hide the other files" : problems.isEmpty ? "Show every file" : "Show the other \(rest.count.formatted())") { showsAll.toggle() }
                    .padding(.vertical, 10)
            }
            if showsAll || !hasList { ForEach(rest) { FileLine(item: $0, showsSum: !hasList) } }
        }
    }

    private func numbers(_ sum: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            SmallLabel(text: "The number of its list").accessibilityAddTraits(.isHeader)
            SumText(sum: sum)
            Text("Is it the number that was written down when the export was made? Type or paste that one here.")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            TextField("", text: $number, prompt: hint("The number you wrote down"), axis: .vertical)
                .font(.system(.footnote, design: .monospaced))
                .textInputAutocapitalization(.never).autocorrectionDisabled()
                .fieldBox()
                .accessibilityLabel("The number you wrote down")
            if !number.isEmpty {
                switch PackageCheck.compare(number, with: sum) {
                case .same: Text("It is the same number. This is the list that was made with that export.").font(.subheadline.weight(.semibold)).foregroundStyle(Theme.signal)
                case .different: Text("It is a different number. This is not the list that was made with that export, whatever its files say.").font(.subheadline.weight(.semibold)).foregroundStyle(.orange)
                case .incomplete: Note("The whole number has 64 digits and letters from a to f.")
                }
            }
        }
        .fixedSize(horizontal: false, vertical: true)
    }

    private func stop() {
        work?.cancel()
        progress = nil
    }

    private func check(_ urls: [URL]) {
        work?.cancel()
        (report, failure, progress, number, showsAll) = (nil, nil, 0, "", false)
        let own = UUID()
        current = own
        work = Task {
            let work = Task.detached(priority: .userInitiated) {
                let opened = urls.filter { $0.startAccessingSecurityScopedResource() }
                defer { opened.forEach { $0.stopAccessingSecurityScopedResource() } }
                // A file that is only in iCloud Drive comes down first.
                for url in urls { NSFileCoordinator().coordinate(readingItemAt: url, options: .withoutChanges, error: nil) { _ in } }
                return try PackageCheck.run(urls) { value in Task { @MainActor in if current == own, let known = progress { progress = max(known, value) } } }
            }
            let result = await withTaskCancellationHandler { await work.result } onCancel: { work.cancel() }
            guard !Task.isCancelled else { return }
            progress = nil
            switch result {
            case .success(let made):
                report = made
                AccessibilityNotification.Announcement(PackageCheck.headline(made)).post()
            case .failure(let error):
                failure = "Couldn't check it: \(error.localizedDescription)"
                AccessibilityNotification.Announcement(failure ?? "").post()
            }
        }
    }
}

private struct FileLine: View {
    let item: PackageCheck.Item
    var showsSum = false

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(item.path).font(.subheadline.weight(.semibold)).fixedSize(horizontal: false, vertical: true)
            if showsSum, let sum = item.sha256 {
                SumText(sum: sum)
            } else {
                Text(PackageCheck.words(item.status)).font(.footnote).foregroundStyle(item.isProblem ? .orange : Theme.soft).fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.vertical, 12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .overlay(alignment: .bottom) { Seam() }
        .accessibilityElement(children: .combine)
    }
}

/// The drafts of a declaration, about the file that was just made. Offered only once a lawyer
/// has read them (`Declaration.isReviewed`).
struct DeclarationButton: View {
    @Environment(ExportEngine.self) private var engine
    let file: ExportFile
    @State private var asks = false

    var body: some View {
        QuietButton(title: "Draft a declaration") { asks = true }
            .confirmationDialog("Draft a declaration", isPresented: $asks, titleVisibility: .visible) {
                Button("Your own, as a PDF") { make(.personal, .pdf) }
                Button("Your own, to edit") { make(.personal, .richText) }
                Button("A qualified person's (US), as a PDF") { make(.qualified, .pdf) }
                Button("A qualified person's (US), to edit") { make(.qualified, .richText) }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("A draft about \(file.url.lastPathComponent), with blanks for what only you can know. It is not legal advice. Have a lawyer read it before anyone signs.")
            }
    }

    private func make(_ kind: Declaration.Kind, _ form: Declaration.Form) {
        let engine = engine, file = file
        engine.maker.make("draft") { _ in try await engine.declaration(kind, about: file, as: form) }
    }
}
