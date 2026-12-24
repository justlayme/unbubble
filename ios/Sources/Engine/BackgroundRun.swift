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

    /// Called when iOS ends the run, or the reader stops it from iOS's own progress view.
    var onExpired: (() -> Void)?
    /// iOS may refuse a task; it is asked again now and then, not at every request.
    private var askedAt = Date.distantPast
    /// iOS ends a task whose count has not gone up for 30 seconds, and a step of a
    /// thousandth could take weeks of history: steps of a millionth, and always one more.
    private static let steps: Int64 = 1_000_000

    /// Only works while the app is on screen, which is when a run starts. A run already
    /// under way goes on as it is.
    func start(title: String) {
        guard task == nil, pending == nil, -askedAt.timeIntervalSinceNow > 60 else { return }
        askedAt = Date()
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
        given.progress.totalUnitCount = Self.steps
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
        advance(task, to: Int64(min(max(value, 0), 0.999) * Double(Self.steps)))
        task.updateTitle(title, subtitle: subtitle)
    }

    /// A sign of life between reports: a long read, or a prompt the reader hasn't answered.
    func tick() {
        if let task { advance(task, to: 0) }
    }

    private func advance(_ task: BGContinuedProcessingTask, to count: Int64) {
        task.progress.completedUnitCount = min(max(count, task.progress.completedUnitCount + 1), Self.steps - 1)
    }

    func finish() {
        askedAt = .distantPast
        if let pending { finishedEarly.insert(pending); self.pending = nil }
        guard let task else { return }
        self.task = nil
        task.expirationHandler = nil
        task.progress.completedUnitCount = Self.steps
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
