import Foundation
import Observation
import UIKit

/// A file being made from an export. It belongs to the export and not to a screen: the
/// reader can look at the other tab while a long PDF is written and still be handed it.
@Observable
@MainActor
final class FileMaker {
    /// What is being made, as the screen calls it.
    private(set) var title = ""
    /// From 0 to 1 while a file is being made, nil otherwise.
    private(set) var progress: Double?
    private(set) var failure: String?
    /// The finished file, until the reader has been handed it.
    var file: ExportFile?
    /// The finished file, kept after the share sheet closes so it can be shared or saved
    /// again: readers swiped the sheet away, or picked Print, and then couldn't find it.
    private(set) var ready: ExportFile?
    /// The finished file, while the Files picker is up to save a copy of it.
    var saving: ExportFile?
    /// A finished PDF on its way to a printer, and a finished package with its result to show.
    var printing: ExportFile?
    var showing: ExportFile?

    /// Where a file goes the moment it is made.
    enum HandOff: Sendable { case share, print, show }

    private let name: String
    /// Where its files go, each job's in a folder of its own.
    private let place: @Sendable () -> URL
    private var work: Task<ExportFile, Error>?
    /// The last job with all its clearing up, whether it was finished or cancelled.
    private var last: Task<Void, Never>?
    /// The folders of the files that were finished, oldest first.
    private var finished: [URL] = []
    private var job: URL?
    private var background: UIBackgroundTaskIdentifier = .invalid

    var isBusy: Bool { progress != nil }

    init(name: String, in place: @escaping @Sendable () -> URL = { TemporaryFiles.messages }) { (self.name, self.place) = (name, place) }

    /// `write` runs off the main thread and reports how far it has got. What it writes with
    /// `Exporter.destination` goes in this job's own folder, so two jobs that make a file of one
    /// name can't touch each other's. `commit` is told of a file that was finished and handed
    /// over, and never of one that was cancelled, however late.
    func make(_ title: String, for handOff: HandOff = .share, commit: @escaping @MainActor (ExportFile) -> Void = { _ in },
              _ write: @escaping @Sendable (_ report: @escaping @Sendable (Double) -> Void) async throws -> ExportFile) {
        guard !isBusy else { return }
        self.title = title
        progress = 0
        failure = nil
        file = nil
        ready = nil
        (saving, printing, showing) = (nil, nil, nil)
        // Saved photos can't be read while the phone is locked, and iOS stops an app it has
        // put away: the screen stays on, and a minute in the background is asked for.
        IdleTimer.hold(name, true)
        background = UIApplication.shared.beginBackgroundTask { [weak self] in self?.endBackground() }
        let job = place().appending(path: "job-\(UUID().uuidString)", directoryHint: .isDirectory), before = last
        let work = Task.detached(priority: .userInitiated) { [weak self] in
            // One that was cancelled a moment ago is still stopping. Two at once would take
            // twice the memory, and the second would run on what the first is clearing away.
            await before?.value
            try Task.checkCancellation()
            try FileManager.default.createDirectory(at: job, withIntermediateDirectories: true)
            let made = try await Exporter.$place.withValue(job) {
                try await write { [weak self] value in Task { @MainActor [weak self] in if self?.isCurrent(job) == true { self?.report(value) } } }
            }
            #if DEBUG
            // For the UI tests: how long a file takes must not depend on how busy the Mac is.
            let held = UserDefaults.standard.double(forKey: "ub-hold")
            if held > 0 { try await Task.sleep(for: .seconds(held)) }
            #endif
            return made
        }
        (self.work, self.job) = (work, job)
        last = Task { [weak self] in
            let result = await work.result
            guard let self, self.work == work else {
                // Cancelled. Nobody else writes here, so nobody else's file goes with it.
                try? FileManager.default.removeItem(at: job)
                return
            }
            done()
            switch result {
            case .success(let made):
                // The one before it stays a while: it may still be on its way out by AirDrop.
                finished.append(job)
                while finished.count > 2 { try? FileManager.default.removeItem(at: finished.removeFirst()) }
                commit(made)
                ready = made
                switch handOff {
                case .share: file = made
                case .print: printing = made
                case .show: showing = made
                }
            case .failure(let error):
                try? FileManager.default.removeItem(at: job)
                if !(error is CancellationError) { failure = "Couldn't make the \(title): \(error.localizedDescription)" }
            }
        }
    }

    /// What was made so far is thrown away once the job has stopped.
    func cancel() {
        work?.cancel()
        done()
        file = nil
        ready = nil
        (saving, printing, showing) = (nil, nil, nil)
        failure = nil
    }

    func dismissFailure() { failure = nil }

    /// Opens the share sheet again for the finished file.
    func share() { if let ready { file = ready } }

    /// Opens the Files picker to save a copy of the finished file where the reader chooses.
    func save() { if let ready { saving = ready } }

    /// Hands the finished PDF to a printer.
    func printReady() { if let ready, ready.isPDF { printing = ready } }

    /// Opens a finished package's result again.
    func show() { if let ready { showing = ready } }

    /// The reader is done with the finished file. It stays in the app's temporary folder
    /// until the export is deleted or the app next starts.
    func dismissReady() { ready = nil }

    private func isCurrent(_ job: URL) -> Bool { work != nil && self.job == job }

    private func report(_ value: Double) {
        if isBusy { progress = max(progress ?? 0, value) }
    }

    private func done() {
        work = nil
        progress = nil
        IdleTimer.hold(name, false)
        endBackground()
    }

    private func endBackground() {
        if background != .invalid { UIApplication.shared.endBackgroundTask(background) }
        background = .invalid
    }
}

/// A finished file, with what the app knows of it once it is made.
struct ExportFile: Identifiable, Equatable, Sendable {
    let url: URL
    /// For a package, or a PDF zipped with its list: the SHA-256 of that list, to be written
    /// down apart from it, and what the list is called.
    var manifest: String?
    var list: String?
    /// For a PDF, or a package with one.
    var pages: Int?
    /// What a list of exhibits says about it.
    var exhibit: ExhibitList.Entry?
    /// What a declaration about it can have filled in.
    var facts: Declaration.Facts?
    /// What the log says about it, once it is finished.
    var made: ExportLog.MadeFile?
    /// For a file that holds photos: how many went in, and how many its messages show that did not.
    struct Photos: Equatable, Sendable { var added, missing: Int }
    var photos: Photos?
    var isWholeChat = false
    var id: URL { url }
    static func == (a: ExportFile, b: ExportFile) -> Bool { a.url == b.url && a.manifest == b.manifest }

    var isPackage: Bool { list == Exporter.PackageName.list }
    var isPDF: Bool { url.pathExtension.lowercased() == "pdf" }
    var bytes: Int { (try? url.resourceValues(forKeys: [.fileSizeKey]))?.fileSize ?? 0 }
    /// Many mail services turn away more than 20 to 25 MB.
    static let mostForEmail = 20_000_000
}
