import Foundation

/// Which notes to ask the Shortcut for next.
///
/// iOS 27 ends the Notes app when a note it hands to Shortcuts carries more than 10 MB in one
/// value, its photos and files above all, and that ends the run. Nothing tells such a note
/// apart beforehand, so notes are asked for in small pages, newest first. When a page ends the
/// run, the next ones go one note at a time to find the note that did it, then come at it from
/// the other side; what lies between is a gap, and the export goes on below it.
///
/// Days are whole seconds, as the Shortcut sends them. Pages overlap by the second they start
/// at, so notes made in the same second are never missed; the ones seen before are known by
/// their content and kept once.
struct NotesPlan: Codable, Sendable, Equatable {
    struct Page: Codable, Sendable, Equatable {
        /// Notes made after `from` and before `to`, both left out.
        var from: Int
        var to: Int
        var newestFirst: Bool
        var limit: Int
    }

    /// Notes made in this span could not be read: at least one is there.
    struct Gap: Codable, Sendable, Equatable {
        var from: Int
        var to: Int

        /// "made on 3 Mar 2024", "made between … and …".
        var text: String {
            func day(_ second: Int) -> String { Date(timeIntervalSince1970: TimeInterval(second)).formatted(date: .abbreviated, time: .omitted) }
            let isOpen = TimeInterval(to) > Date().timeIntervalSince1970
            if from <= NotesPlan.start { return isOpen ? "made on any day" : "made on or before \(day(to))" }
            if isOpen { return "made on or after \(day(from))" }
            return day(from) == day(to) ? "made on \(day(from))" : "made between \(day(from)) and \(day(to))"
        }
    }

    enum Step: Codable, Sendable, Equatable {
        /// Going back in time.
        case down
        /// A page failed on a single note: looking for a readable one `reach` seconds below it.
        case below(reach: Int, looks: Int)
        /// From that note, `anchor`, back up towards the one that failed. `from` is as far as
        /// it has got, and `seen` how many notes a page from there starts with.
        case up(anchor: Int, from: Int, seen: Int)
        case done
    }

    /// 1900 and 2099: a note can carry any date an import gave it, and Shortcuts reads years
    /// much further out as today, without a word.
    static let start = -2_208_988_800
    static let end = 4_070_908_800
    static let fullPage = 20
    /// This many runs in a row ended with nothing new: a note is not the reason. More than the
    /// longest way around one note takes.
    static let patience = 18

    private(set) var step = Step.down
    /// Every note made after this second is read or in a gap, and `seen` made in it are read.
    private(set) var edge = NotesPlan.end
    private(set) var seen = 0
    private(set) var want = NotesPlan.fullPage
    private(set) var gaps: [Gap] = []
    /// Runs in a row that ended on their page, and that ended for something else.
    private(set) var failures = 0
    private(set) var interruptions = 0
    /// Where this pass ends. The first goes all the way down.
    private var floor = NotesPlan.start
    /// Notes made since this second were read before a long pause: they are read again at the
    /// end, for the ones written or changed since.
    private var again: Int?
    /// The last page failed on the way up. Once can be chance, and a gap leaves notes out.
    private var doubted = false
    /// A page has come whole, even an empty one, since the note that is being gone around.
    private var heard = false
    /// The usual time between two notes, for the first look below a note that failed.
    private var spacing = 3_600
    /// Notes come from Shortcuts out of order, or from days that weren't asked for.
    private(set) var isUnreliable = false
    private let now: Int

    init(now: Date = Date()) { self.now = Int(now.timeIntervalSince1970) }

    var isDone: Bool { step == .done }
    var isStuck: Bool { failures >= Self.patience || interruptions >= Self.patience || isUnreliable }
    /// Going around a note that ends the run, which takes a few runs.
    var isAroundANote: Bool { step != .down && step != .done || failures > 0 }

    /// What is missing above the oldest note read, when the export is stopped on the way up to
    /// a note: not a gap yet, since nobody has got to the note.
    var hole: Gap? {
        guard case .up(_, let from, _) = step, from > floor, !isRepeat else { return nil }
        return Gap(from: from, to: edge)
    }
    /// Notes written or changed since a long pause are still to be read.
    var owesAnotherLook: Bool { !isDone && (again != nil || isRepeat) }
    /// The second every note made since is read or in a gap. Nil when there is none yet, or
    /// everything has been read once.
    var reached: Int? { edge < Self.end && !isRepeat && !isDone ? edge : nil }
    /// Everything has been read once, and this pass is another look.
    private var isRepeat = false

    /// The reader asked for another go. After a long pause, what was read before it is read
    /// again before the end.
    mutating func resume(afterLongPause isLong: Bool) {
        (failures, interruptions, isUnreliable) = (0, 0, false)
        guard isLong, !isDone else { return }
        // On another look, everything has been read before the pause.
        if isRepeat { again = Self.start } else if edge < Self.end { again = edge }
        // The notes on the way up are below the edge, and were read before the pause too.
        if case .up(let anchor, let from, _) = step, from > anchor {
            (step, want, climbed, doubted) = (.up(anchor: anchor, from: anchor, seen: anchor > floor ? 1 : 0), 1, 0, false)
        }
    }

    var next: Page? {
        switch step {
        case .down: Page(from: max(floor, gapBelow?.to ?? floor), to: edge + 1, newestFirst: true, limit: seen + want)
        case .below(let reach, _): Page(from: floor, to: below(reach), newestFirst: true, limit: 1)
        // A second early, since notes are made between seconds; the edge's own second too.
        case .up(_, let from, let seen): Page(from: max(from - 1, floor), to: edge + 1, newestFirst: false, limit: seen + want)
        case .done: nil
        }
    }

    /// A gap already known, on a second pass. One that is open to today is looked at again:
    /// notes written since are in it.
    private var gapBelow: Gap? {
        gaps.filter { $0.to < Self.end && $0.to <= edge && $0.from < edge && $0.from >= floor }.max { $0.to < $1.to }
    }

    /// From today when the note that failed is dated ahead: nothing much is in between.
    private func below(_ reach: Int) -> Int { max(min(edge, max(now, floor + 1)) - reach, floor + 1) }

    /// The run ended for another reason than the page: its notes were already coming.
    mutating func interrupted() { interruptions += 1 }

    /// The page came whole: `count` notes, made in these seconds, in the order they came.
    /// Gives back the seconds it covers from end to end: a note stored earlier from one of them
    /// that wasn't in the page has been edited, moved or deleted since.
    @discardableResult
    mutating func arrived(_ made: [Int], count: Int) -> ClosedRange<Int>? {
        guard let page = next else { return nil }
        // Notes without a day: nothing here says where the next page starts.
        guard count == 0 || !made.isEmpty else { failed(); return nil }
        // A Shortcuts that passes over the days, the order or the number would have notes
        // left out without anyone knowing.
        guard made.count <= page.limit, made.allSatisfy({ $0 >= page.from && $0 <= page.to }),
              zip(made, made.dropFirst()).allSatisfy({ page.newestFirst ? $0 >= $1 : $0 <= $1 }) else {
            isUnreliable = true
            return nil
        }
        (failures, interruptions, doubted, heard) = (0, 0, false, true)
        let isFull = count >= page.limit
        // A full page may stop halfway through its last second.
        let low = page.newestFirst && isFull ? (made.min() ?? page.to) + 1 : page.from + 1
        let high = !page.newestFirst && isFull ? (made.max() ?? page.from) - 1 : page.to - 1
        move(made, isFull: isFull)
        return low <= high ? low...high : nil
    }

    private mutating func move(_ made: [Int], isFull: Bool) {
        switch step {
        case .down:
            guard isFull, let oldest = made.min(), let newest = made.max() else {
                // Down to a gap that is already known: on from under it.
                if let gap = gapBelow { (edge, seen, want) = (gap.from, 0, Self.fullPage) } else { endPass() }
                return
            }
            if made.count > 1, newest > oldest { spacing = max(1, (newest - oldest) / (made.count - 1)) }
            // With more notes in one second than a page holds, `seen` grows and the page with it.
            seen = made.count { $0 == oldest }
            edge = oldest
            want = min(want * 2, Self.fullPage)
        case .below:
            let anchor = made.min() ?? floor
            (step, want) = (.up(anchor: anchor, from: anchor, seen: made.count), 1)
        case .up(let anchor, let from, _):
            // Short of a full page, everything up to the edge has come: no note was the reason.
            guard isFull, let newest = made.max() else { return goOn(below: anchor) }
            // No further, so all of these start every page from here, the second before included.
            step = .up(anchor: anchor, from: max(from, newest), seen: newest > from ? made.count { $0 == newest } : made.count)
            // A failed run costs more than a few short pages, so the pages grow slowly.
            climbed += 1
            if climbed >= 4 { want = min(want * 2, Self.fullPage) }
        case .done: break
        }
    }

    /// Pages that came on the way up.
    private var climbed = 0

    /// The page ended the run.
    mutating func failed() {
        failures += 1
        switch step {
        case .down:
            heard = false
            if want > 1 { want = 1 } else { (step, climbed) = (.below(reach: min(max(60, spacing), 7 * 86_400), looks: 0), 0) }
        case .below(let reach, let looks):
            // The same note, or another below it. Close by at first: the further down, the more
            // heavy notes there are on the way back up, and the notes between two are lost.
            if below(reach) > floor + 1 { step = .below(reach: reach * (looks < 5 ? 2 : 8), looks: looks + 1) } else { (step, want) = (.up(anchor: floor, from: floor, seen: 0), 1) }
        case .up(let anchor, let from, _):
            if want > 1 { (want, climbed) = (1, 0); return }
            guard doubted else {
                doubted = true
                // Nothing at all has come since the first failure, not even an empty page.
                // Before giving up on every note down there, the reader is asked.
                if anchor == floor, from == floor, !heard { failures = max(failures, Self.patience) }
                return
            }
            doubted = false
            var gap = Gap(from: from, to: edge)
            // Found again on a second pass, more or less where it was. A pass that ends inside a
            // gap says nothing about the rest of it, which stays.
            for known in gaps where known.from < floor && known.from < gap.to && gap.from < known.to { gap.from = min(gap.from, known.from) }
            gaps.removeAll { $0 == gap || $0.from < gap.to && gap.from < $0.to }
            gaps.append(gap)
            goOn(below: anchor)
        case .done: break
        }
    }

    private mutating func goOn(below anchor: Int) {
        guard anchor > floor else { return endPass() }
        (step, edge, seen, want) = (.down, anchor, 1, 2)
    }

    private mutating func endPass() {
        guard let again else { step = .done; return }
        (self.again, isRepeat) = (nil, true)
        // The second `again` itself too.
        floor = max(again - 1, Self.start)
        (step, edge, seen, want) = (.down, Self.end, 0, Self.fullPage)
    }
}
