import BackgroundTasks
import Foundation

/// Keeps this app running while the Shortcut reads, so it can still answer when
/// Shortcuts or anything else is on screen. iOS shows the run's progress itself
/// and lets the reader stop it from there.
///
/// iOS ends the app if a task it expired is not marked complete, so every path out
/// of a task (expired, finished, finished before iOS handed it over) completes it.
@MainActor
final class BackgroundRun {
    private static let prefix = "me.justlay.unbubble.export."

    private var task: BGContinuedProcessingTask?
    /// The identifier submitted and not yet handed over by iOS.
    private var pending: String?
    /// Set when the run finished before iOS handed its task over.
    private var finishedEarly: Set<String> = []

    /// Called when the reader stops the run from iOS's own progress view.
    var onExpired: (() -> Void)?

    /// Only works while the app is on screen, which is when a run starts.
    func start(title: String) {
        guard task == nil, pending == nil else { return }
        let identifier = Self.prefix + UUID().uuidString
        let scheduler = BGTaskScheduler.shared
        // Called on the main queue (`using: .main`); hopping explicitly keeps that
        // true even if iOS ever calls it elsewhere.
        let registered = scheduler.register(forTaskWithIdentifier: identifier, using: .main) { @Sendable [weak self] task in
            Self.onMain {
                if let self { self.adopt(task, identifier: identifier) } else { task.setTaskCompleted(success: false) }
            }
        }
        guard registered else { return }
        pending = identifier
        let request = BGContinuedProcessingTaskRequest(identifier: identifier, title: title, subtitle: "Starting")
        request.strategy = .fail
        do { try scheduler.submit(request) } catch { pending = nil }
    }

    private func adopt(_ given: BGTask, identifier: String) {
        if pending == identifier { pending = nil }
        guard let given = given as? BGContinuedProcessingTask, finishedEarly.remove(identifier) == nil, task == nil else {
            given.setTaskCompleted(success: true)
            return
        }
        task = given
        given.progress.totalUnitCount = 1000
        // iOS may call this off the main thread; the task is completed right here,
        // whatever thread, and the app is told on the main thread.
        given.expirationHandler = { @Sendable [weak self, weak given] in
            given?.setTaskCompleted(success: false)
            Self.onMain {
                guard let self else { return }
                if self.task === given { self.task = nil }
                self.onExpired?()
            }
        }
    }

    /// `fraction` is how far through the phone's history the run has got.
    func report(fraction: Double, title: String, subtitle: String) {
        guard let task else { return }
        let value = fraction.isFinite ? fraction : 0
        task.progress.completedUnitCount = Int64(min(max(value, 0), 0.999) * 1000)
        task.updateTitle(title, subtitle: subtitle)
    }

    func finish() {
        if let pending { finishedEarly.insert(pending); self.pending = nil }
        guard let task else { return }
        self.task = nil
        task.expirationHandler = nil
        task.progress.completedUnitCount = 1000
        task.setTaskCompleted(success: true)
    }

    private nonisolated static func onMain(_ work: @escaping @MainActor () -> Void) {
        if Thread.isMainThread {
            MainActor.assumeIsolated(work)
        } else {
            DispatchQueue.main.async { MainActor.assumeIsolated(work) }
        }
    }
}
