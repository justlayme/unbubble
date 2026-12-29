import Foundation

/// How far back to read, chosen before the read begins. Everything unless the reader says
/// otherwise, every time: a limit carried over from the last chat would leave messages out
/// of the next one with nobody having asked for it.
enum Reach: Hashable, Sendable {
    case month, threeMonths, year, everything
    /// From the start of this day.
    case since(Date)

    /// The first moment asked for. Nil is everything there is.
    func floor(now: Date = Date(), calendar: Calendar = .current) -> Date? {
        let today = calendar.startOfDay(for: now)
        func back(_ unit: Calendar.Component, _ count: Int) -> Date? { calendar.date(byAdding: unit, value: -count, to: today).map(calendar.startOfDay) }
        switch self {
        case .month: return back(.month, 1)
        case .threeMonths: return back(.month, 3)
        case .year: return back(.year, 1)
        case .everything: return nil
        case .since(let day):
            let start = calendar.startOfDay(for: min(day, now))
            return start.timeIntervalSince1970 * 1000 > ExportProgress.historyStartMs ? start : nil
        }
    }
}

/// Going back only for what was passed over: the stretches still to read, the first being
/// the one under way.
struct SecondLook: Codable, Sendable, Equatable {
    struct Part: Codable, Sendable, Equatable {
        var from: Double
        var to: Double
        /// Passed over by the reader's choice, and not because Shortcuts failed on it.
        var isByChoice: Bool
    }

    var parts: [Part]
}

/// Where a read ends, and what it leaves out on the way. The engine asks; nothing here
/// talks to the Shortcut.
extension ExportProgress {
    /// The first iPhone. Nothing on a phone is older.
    static let historyStartMs = 1_167_609_600_000.0 // 2007

    /// Where the whole read ends. The Shortcut finds what comes after a moment and not at
    /// it, so a chosen day is asked for from the second before it begins.
    var bottomMs: Double { floorMs.map { $0 - 1000 } ?? Self.historyStartMs }
    /// Where what is being read now ends.
    var targetMs: Double { stopMs ?? bottomMs }

    /// A message from before the day the reader chose, which comes with the second before it.
    func isTooOld(_ time: TimeInterval) -> Bool { floorMs.map { time * 1000 < $0 } ?? false }

    /// How much of the read is done, from 0 to 1, by time and not by messages: how many
    /// there are nobody knows until they are read.
    var fraction: Double {
        let top = floorMs == nil ? newest.map { $0 * 1000 } ?? endMs : topMs
        return min(1, max(0, 1 - (endMs - bottomMs) / max(top - bottomMs, 1)))
    }

    /// The usual span for as busy a phone as this one, for a read that starts somewhere new.
    func usualSpan(aim: Double, in range: ClosedRange<Double>) -> Double {
        density > 0 ? min(range.upperBound, max(range.lowerBound, aim / density)).rounded() : 12 * 864e5
    }

    // MARK: Passing over

    /// What "Skip this stretch" would pass over: all that is left of the stretch that ended
    /// runs, or else what was last asked for. Nil until something has been read: a run that
    /// can't start has nothing to skip.
    var skippable: Stretch? {
        guard files == nil, density > 0, endMs > targetMs else { return nil }
        return Stretch(from: max(targetMs, slow?.from ?? endMs - spanMs), to: endMs)
    }

    /// Passes over it and writes it down. What the read has got to is below it now.
    mutating func skip() -> Stretch? {
        guard let stretch = skippable else { return nil }
        pass(over: stretch)
        endMs = stretch.from
        if stopMs == nil { lowMs = endMs }
        (slow, splitFromMs, failedMs) = (nil, nil, nil)
        gapsInRow = 0
        isOut = false
        return stretch
    }

    /// Two that touch are one: a reader who skips twice in a row left out one stretch.
    private mutating func pass(over stretch: Stretch) {
        let met = skipped.filter { $0.what == .messages && $0.from <= stretch.to && stretch.from <= $0.to }
        skipped.removeAll { met.contains($0) }
        skipped.append(SkippedStretch(from: min(stretch.from, met.map(\.from).min() ?? stretch.from), to: max(stretch.to, met.map(\.to).max() ?? stretch.to), what: .messages))
    }

    // MARK: A second look

    /// Stretches with no messages from them, newest first: skipped, or failed on.
    var missed: [SecondLook.Part] {
        (gaps.map { .init(from: $0.from, to: $0.to, isByChoice: false) }
            + skipped.filter { $0.what == .messages }.map { .init(from: $0.from, to: $0.to, isByChoice: true) }).sorted { $0.to > $1.to }
    }

    /// Goes back for them alone. They are off the list of what is missing while they are
    /// read; one that fails again, or is skipped again, goes back on it.
    mutating func beginSecondLook(spans: ClosedRange<Double>, aim: Double) -> Bool {
        let parts = missed
        guard secondLook == nil, !parts.isEmpty else { return false }
        gaps = []
        skipped.removeAll { $0.what == .messages }
        secondLook = SecondLook(parts: parts)
        (files, quotes) = (nil, nil)
        (finished, isCut, isOut) = (false, false, false)
        gapsInRow = 0
        enter(parts[0], spans: spans, aim: aim)
        return true
    }

    private mutating func enter(_ part: SecondLook.Part, spans: ClosedRange<Double>, aim: Double) {
        (endMs, stopMs) = (part.to, part.from)
        spanMs = min(part.to - part.from, usualSpan(aim: aim, in: spans))
        (slow, splitFromMs, failedMs) = (nil, nil, nil)
    }

    /// The part under way is through: on to the next. False once there is none.
    mutating func nextPart(spans: ClosedRange<Double>, aim: Double) -> Bool {
        guard var look = secondLook else { return false }
        look.parts.removeFirst()
        secondLook = look.parts.isEmpty ? nil : look
        guard let part = look.parts.first else { return false }
        enter(part, spans: spans, aim: aim)
        return true
    }

    /// Stopped on the way: what was not reached is missing again, as it was.
    mutating func endSecondLook() {
        guard let look = secondLook else { return }
        for (index, part) in look.parts.enumerated() {
            let to = index == 0 ? min(part.to, endMs) : part.to
            guard to > part.from else { continue }
            if part.isByChoice { pass(over: Stretch(from: part.from, to: to)) } else { gaps.append(Stretch(from: part.from, to: to)) }
        }
        secondLook = nil
        stopMs = nil
        endMs = lowMs
        slow = nil
    }

    // MARK: Further back

    /// Goes on past the day the read was asked to stop at. False when `floor` is no earlier.
    mutating func readFurther(to floor: Date?, spans: ClosedRange<Double>, aim: Double) -> Bool {
        guard let old = floorMs else { return false }
        let new = floor.map { $0.timeIntervalSince1970 * 1000 }
        guard (new ?? 0) < old else { return false }
        floorMs = new
        (files, quotes) = (nil, nil)
        (finished, isWhole, isCut, isOut) = (false, false, false, false)
        spanMs = usualSpan(aim: aim, in: spans)
        (slow, splitFromMs) = (nil, nil)
        return true
    }
}
