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

    private let name: String
    private var work: Task<URL, Error>?
    private var background: UIBackgroundTaskIdentifier = .invalid

    var isBusy: Bool { progress != nil }

    init(name: String) { self.name = name }

    /// `write` runs off the main thread and reports how far it has got.
    func make(_ title: String, _ write: @escaping @Sendable (_ report: @escaping @Sendable (Double) -> Void) async throws -> URL) {
        guard !isBusy else { return }
        self.title = title
        progress = 0
        failure = nil
        file = nil
        ready = nil
        saving = nil
        // Saved photos can't be read while the phone is locked, and iOS stops an app it has
        // put away: the screen stays on, and a minute in the background is asked for.
        IdleTimer.hold(name, true)
        background = UIApplication.shared.beginBackgroundTask { [weak self] in self?.endBackground() }
        let work = Task.detached(priority: .userInitiated) { [weak self] in
            try await write { [weak self] value in Task { @MainActor [weak self] in self?.report(value) } }
        }
        self.work = work
        Task {
            let result = await work.result
            guard self.work == work else {
                // Cancelled, with the export it was made from.
                if let url = try? result.get() { try? FileManager.default.removeItem(at: url) }
                return
            }
            done()
            switch result {
            case .success(let url): ready = ExportFile(url: url); file = ready
            case .failure(is CancellationError): break
            case .failure(let error): failure = "Couldn't make the \(title): \(error.localizedDescription)"
            }
        }
    }

    func cancel() {
        work?.cancel()
        done()
        file = nil
        ready = nil
        saving = nil
        failure = nil
    }

    func dismissFailure() { failure = nil }

    /// Opens the share sheet again for the finished file.
    func share() { if let ready { file = ready } }

    /// Opens the Files picker to save a copy of the finished file where the reader chooses.
    func save() { if let ready { saving = ready } }

    /// The reader is done with the finished file. It stays in the app's temporary folder
    /// until the export is deleted or the app next starts.
    func dismissReady() { ready = nil }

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

struct ExportFile: Identifiable {
    let url: URL
    var id: URL { url }
}
