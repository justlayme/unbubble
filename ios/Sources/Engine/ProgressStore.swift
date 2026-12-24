import Foundation

/// Where an export's place is kept on disk between launches.
///
/// The place is saved after every stretch, so what it holds has to stay small. Two things in it
/// don't: the plan of a look for photos, thousands of stretches in a long chat, and the counts
/// of messages a day, one entry for every day of the phone's history. Writing them all out again
/// after each stretch of photos came to gigabytes, which iOS reported as excessive disk writes
/// (App Store diagnostics for 1.3, 2026-12).
///
/// So each has a file of its own, written only when it changes, and the place names the files it
/// belongs with. A file goes only once the place no longer names it: whatever moment the app is
/// stopped at, the place on disk still has its files. The counts move out only while photos are
/// being saved, when they can't change; during the read they stay with the place, in one write.
struct ProgressStore {
    let folder: URL
    let progressURL: URL
    /// What the side files hold, so one that hasn't changed isn't written again.
    private var plan: Plan?
    private var history: History?
    /// A side file the place no longer names may still be there.
    private var hasLeftovers = false

    private struct Plan: Codable, Equatable {
        let id: String
        let windows: [FilePass.Window]
    }

    private struct History: Codable, Equatable {
        let days: [String: Int]
        let phone: [String: Int]
        var id = UUID().uuidString
        func holds(_ progress: ExportProgress) -> Bool { days == progress.days && phone == progress.phone }
    }

    init(folder: URL) {
        self.folder = folder
        progressURL = folder.appending(path: "progress.json")
    }

    func planURL(_ id: String) -> URL { folder.appending(path: "plan-\(id).json") }
    func historyURL(_ id: String) -> URL { folder.appending(path: "days-\(id).json") }

    private static let options: Data.WritingOptions = [.atomic, .completeFileProtectionUnlessOpen]

    private func write(_ value: some Encodable, to url: URL) -> Bool {
        guard let data = try? JSONEncoder().encode(value) else { return false }
        return (try? data.write(to: url, options: Self.options)) != nil
    }

    private func read<T: Decodable>(_ type: T.Type, from url: URL) -> T? {
        (try? Data(contentsOf: url)).flatMap { try? JSONDecoder().decode(type, from: $0) }
    }

    mutating func save(_ progress: ExportProgress) {
        var place = progress
        place.history = nil
        // Whatever can't be written on its own goes with the place instead.
        if let pass = progress.files {
            let wanted = Plan(id: pass.plan, windows: pass.windows)
            if wanted != plan, write(wanted, to: planURL(wanted.id)) {
                plan = wanted
                hasLeftovers = true
            }
            if wanted == plan { place.files?.windows = [] }

            if progress.finished {
                if history?.holds(progress) != true {
                    let wanted = History(days: progress.days, phone: progress.phone)
                    if write(wanted, to: historyURL(wanted.id)) {
                        history = wanted
                        hasLeftovers = true
                    }
                }
                if let history, history.holds(progress) {
                    place.days = [:]
                    place.phone = [:]
                    place.history = history.id
                }
            }
        }
        if (place.files == nil && plan != nil) || (place.history == nil && history != nil) { hasLeftovers = true }
        guard write(place, to: progressURL) else { return }
        if hasLeftovers {
            tidy(keeping: [place.files?.plan].compactMap { $0 }.map(planURL) + [place.history].compactMap { $0 }.map(historyURL))
            if place.files == nil { plan = nil }
            if place.history == nil { history = nil }
            hasLeftovers = false
        }
    }

    mutating func load() -> ExportProgress? {
        guard var progress = read(ExportProgress.self, from: progressURL) else { return nil }
        hasLeftovers = true
        // Versions before 1.3.2 kept everything with the place.
        if let pass = progress.files, pass.windows.isEmpty {
            if let found = read(Plan.self, from: planURL(pass.plan)), found.id == pass.plan {
                progress.files?.windows = found.windows
                plan = found
            } else {
                // The messages are all here; the look for photos can be started again.
                progress.files = nil
            }
        }
        if let id = progress.history, let found = read(History.self, from: historyURL(id)) {
            progress.days = found.days
            progress.phone = found.phone
            history = found
        }
        progress.history = nil
        return progress
    }

    mutating func clear() {
        plan = nil
        history = nil
        hasLeftovers = false
        try? FileManager.default.removeItem(at: progressURL)
        tidy(keeping: [])
    }

    private func tidy(keeping: [URL]) {
        let kept = Set(keeping.map(\.lastPathComponent))
        for name in (try? FileManager.default.contentsOfDirectory(atPath: folder.path)) ?? []
        where (name.hasPrefix("plan-") || name.hasPrefix("days-")) && name.hasSuffix(".json") && !kept.contains(name) {
            try? FileManager.default.removeItem(at: folder.appending(path: name))
        }
    }
}
