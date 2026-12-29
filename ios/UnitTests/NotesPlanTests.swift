import XCTest
@testable import Unbubble

/// `NotesPlan` against made-up libraries, read as Find Notes reads them: any page that holds a
/// heavy note ends the run.
final class NotesPlanTests: XCTestCase {
    private struct Library {
        /// Second made (with a fraction, as notes have), and whether the note is heavy.
        var notes: [(made: Double, heavy: Bool)]

        /// Nil when the page ends the run.
        func find(_ page: NotesPlan.Page) -> [Int]? {
            let hits = notes.indices.filter { notes[$0].made > Double(page.from) && notes[$0].made < Double(page.to) }
                .sorted { notes[$0].made != notes[$1].made ? notes[$0].made < notes[$1].made : $0 < $1 }
            let shown = Array((page.newestFirst ? hits.reversed() : hits).prefix(page.limit))
            return shown.contains { notes[$0].heavy } ? nil : shown
        }
    }

    private struct Numbers: RandomNumberGenerator {
        var state: UInt64
        mutating func next() -> UInt64 {
            state &+= 0x9E37_79B9_7F4A_7C15
            var z = state
            z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
            z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
            return z ^ (z >> 31)
        }
    }

    private static let now = Date(timeIntervalSince1970: 1_790_000_000)

    private func read(_ given: Library, chance: (Int) -> Bool = { _ in false }, wait: Int? = nil, change: (inout Library) -> Void = { _ in }) -> (got: Set<Int>, plan: NotesPlan, failed: Int, stuck: Int) {
        var library = given
        var plan = NotesPlan(now: Self.now), got = Set<Int>(), failed = 0, asked = 0, stuck = 0
        while let page = plan.next {
            asked += 1
            if asked == wait { plan.resume(afterLongPause: true); change(&library) }
            guard asked < 20_000 else { XCTFail("never ends"); break }
            guard !chance(asked), let found = library.find(page) else {
                failed += 1
                plan.failed()
                if plan.isStuck { stuck += 1; plan.resume(afterLongPause: false) }
                continue
            }
            // What the page covers holds nothing the page didn't send.
            if let days = plan.arrived(found.map { Int(library.notes[$0].made) }, count: found.count) {
                XCTAssertTrue(library.notes.indices.allSatisfy { !days.contains(Int(library.notes[$0].made)) || found.contains($0) })
            }
            got.formUnion(found)
        }
        return (got, plan, failed, stuck)
    }

    private func daily(_ count: Int, heavy: Set<Int> = []) -> Library {
        Library(notes: (0..<count).map { (1_789_999_000.5 - Double($0) * 86_400, heavy.contains($0)) })
    }

    func testEveryNoteComesWhenNoneIsHeavy() {
        for count in [0, 1, 19, 20, 21, 500] {
            let result = read(daily(count))
            XCTAssertEqual(result.got.count, count)
            XCTAssertEqual(result.failed, 0)
            XCTAssertTrue(result.plan.gaps.isEmpty)
        }
    }

    /// What ended every export on the owner's iPhone (2026-12-27): one heavy note.
    func testOneHeavyNoteCostsOnlyItself() {
        for place in [0, 1, 25, 298, 299] {
            let library = daily(300, heavy: [place]), result = read(library)
            XCTAssertEqual(result.got, Set(0..<300).subtracting([place]), "heavy note at \(place)")
            XCTAssertEqual(result.stuck, 0, "nobody has to tap for a heavy note at \(place)")
            XCTAssertEqual(result.plan.gaps.count, 1)
            let gap = result.plan.gaps[0], made = Int(library.notes[place].made)
            XCTAssertTrue(gap.from <= made && made <= gap.to)
            XCTAssertLessThanOrEqual(result.failed, 16, "each is a trip to Shortcuts and back")
        }
    }

    func testOnlyHeavyNotesEndsWithOneGap() {
        let result = read(daily(3, heavy: [0, 1, 2]))
        XCTAssertTrue(result.got.isEmpty)
        XCTAssertEqual(result.plan.gaps.count, 1)
    }

    /// Notes brought over from another app are often all made in one second.
    func testMoreNotesInOneSecondThanAPage() {
        let result = read(Library(notes: (0..<130).map { (1_700_000_000 + ($0 < 100 ? 0 : Double($0)), false) }))
        XCTAssertEqual(result.got.count, 130)
    }

    /// The same, with a heavy note among them: a day can't be split any smaller, a page can.
    func testAHeavyNoteAmongManyMadeInOneSecond() {
        for place in [0, 1, 50, 98, 99] {
            let result = read(Library(notes: (0..<140).map { (1_700_000_000 + ($0 < 100 ? 0 : Double($0 - 120)), $0 == place) }))
            XCTAssertEqual(result.got, Set(0..<140).subtracting([place]), "heavy note at \(place)")
            XCTAssertEqual(result.plan.gaps.count, 1)
        }
    }

    /// Whatever is missing is in a gap, always, and a run that fails by chance loses nothing.
    func testNothingIsLostWithoutBeingSaid() {
        var numbers = Numbers(state: 7)
        for round in 0..<120 {
            var made = 1_789_999_999.0
            let share = [0, 0.01, 0.05, 0.3][round % 4]
            let library = Library(notes: (0..<[3, 40, 250][round % 3]).map { index in
                made -= Double.random(in: 1...300_000, using: &numbers) * (index % 7 == 0 ? 0.0001 : 1)
                return (round % 5 == 0 ? made.rounded(.down) : made, Double.random(in: 0..<1, using: &numbers) < share)
            })
            let result = read(library)
            for index in library.notes.indices where !result.got.contains(index) {
                let second = Int(library.notes[index].made)
                XCTAssertTrue(result.plan.gaps.contains { $0.from <= second && second <= $0.to }, "round \(round), note \(index)")
            }
            if share == 0 {
                let unlucky = read(library) { $0 % 5 == 0 }
                XCTAssertEqual(unlucky.got.count, library.notes.count, "round \(round)")
                XCTAssertTrue(unlucky.plan.gaps.isEmpty, "round \(round)")
            }
        }
    }

    /// A long pause after pages that had moved on: notes written since come too, above the
    /// known heavy note and without going around it all over again.
    func testNotesWrittenDuringALongPauseCome() {
        for wait in [2, 5, 9, 15, 25] {
            let library = daily(400, heavy: [30])
            let calm = read(library), result = read(library, wait: wait) { $0.notes.append((1_789_999_900.5, false)); $0.notes.append((1_789_999_901.5, false)) }
            XCTAssertEqual(Set(0..<402).subtracting([30]).symmetricDifference(result.got).sorted(), [], "paused before page \(wait)")
            XCTAssertEqual(result.plan.gaps.count, 1)
            XCTAssertLessThanOrEqual(result.failed, calm.failed + 1, "the known gap is stepped over")
        }
    }

    /// A second look that ends inside a known gap must not take away the rest of it.
    func testAGapStaysThroughASecondLook() {
        var library = daily(300, heavy: [100])
        var plan = NotesPlan(now: Self.now), isPaused = false
        while let page = plan.next {
            if !isPaused, case .up = plan.step {
                isPaused = true
                plan.resume(afterLongPause: true)
                library.notes[99].heavy = true
                continue
            }
            if let found = library.find(page) { plan.arrived(found.map { Int(library.notes[$0].made) }, count: found.count) } else { plan.failed() }
            if plan.isStuck { plan.resume(afterLongPause: false) }
        }
        XCTAssertTrue(isPaused)
        for place in [99, 100] {
            let made = Int(library.notes[place].made)
            XCTAssertTrue(plan.gaps.contains { $0.from <= made && made <= $0.to }, "note \(place)")
        }
    }

    /// Notes read on the way up to a heavy one are read again after a long pause.
    func testNotesOnTheWayUpAreReadAgainAfterALongPause() {
        // The last look jumps far enough to leave readable notes between it and the heavy one.
        var library = Library(notes: (0..<20).map { (1_789_900_000.5 - Double($0) * 86_400, false) })
        let heavy = 1_789_900_000.5 - 19 * 86_400 - 3_600
        library.notes.append((heavy, true))
        library.notes += (1...100).map { (heavy - Double($0) * 3_600, false) }
        var plan = NotesPlan(now: Self.now), edited: Int?, wasReadAgain = false
        while let page = plan.next {
            let found = library.find(page)
            if edited == nil, case .up(let anchor, let from, _) = plan.step, from > anchor {
                edited = library.notes.indices.first { Int(library.notes[$0].made) > anchor && Int(library.notes[$0].made) <= from }
                plan.resume(afterLongPause: true)
                continue
            }
            if let edited, found?.contains(edited) == true { wasReadAgain = true }
            if let found { plan.arrived(found.map { Int(library.notes[$0].made) }, count: found.count) } else { plan.failed() }
        }
        XCTAssertNotNil(edited)
        XCTAssertTrue(wasReadAgain)
    }

    /// Stopped on the way up to a heavy note, the export says what is missing in the middle.
    func testStoppingOnTheWayUpLeavesAHole() {
        let library = daily(300, heavy: [100])
        var plan = NotesPlan(now: Self.now), got = Set<Int>(), holes = 0
        while let page = plan.next {
            if let found = library.find(page) {
                got.formUnion(found)
                plan.arrived(found.map { Int(library.notes[$0].made) }, count: found.count)
            } else { plan.failed() }
            // Whatever is missing above the oldest note here is in the hole or in a gap.
            guard let oldest = got.max() else { continue }
            if plan.hole != nil { holes += 1 }
            for index in 0..<oldest where !got.contains(index) {
                let made = Int(library.notes[index].made)
                XCTAssertTrue((plan.gaps + [plan.hole].compactMap { $0 }).contains { $0.from <= made && made <= $0.to }, "note \(index)")
            }
        }
        XCTAssertGreaterThan(holes, 0)
        XCTAssertNil(plan.hole)
        XCTAssertFalse(plan.owesAnotherLook)
    }

    /// Dates an import can leave behind.
    func testNotesFromAnyYear() {
        let odd: [Double] = [0, 1, -5_000, -1_500_000_000, 1_790_000_000 + 3 * 86_400, 3_900_000_000]
        for heavy in [nil, 0, 2, 5, 6] as [Int?] {
            var library = Library(notes: odd.map { ($0, false) } + daily(50).notes)
            if let heavy { library.notes[heavy].heavy = true }
            let result = read(library)
            XCTAssertEqual(result.got, Set(library.notes.indices).subtracting([heavy].compactMap { $0 }), "\(String(describing: heavy))")
            XCTAssertEqual(result.stuck, 0)
        }
    }

    /// Notes brought over together, then nothing for years, and there a heavy one.
    func testAHeavyNoteFarBelowTheRestNeedsNoTap() {
        for days in [100.0, 190, 900, 9_000] {
            var library = Library(notes: (0..<20).map { (1_789_000_000 - Double($0) * 30, false) })
            library.notes.append((1_789_000_000 - days * 86_400, true))
            library.notes += (1...30).map { (1_789_000_000 - (days + Double($0)) * 86_400, false) }
            let result = read(library)
            XCTAssertEqual(result.got.count, 50, "\(days) days")
            XCTAssertEqual(result.stuck, 0, "\(days) days")
        }
    }

    /// Shortcuts passes over a filter, a sort or a limit it doesn't know without saying so.
    func testNotesThatWereNotAskedForStopTheRun() {
        for made in [[1_789_000_000, 1_789_500_000], [NotesPlan.end + 90]] {
            var plan = NotesPlan(now: Self.now)
            plan.arrived(made, count: made.count)
            XCTAssertTrue(plan.isStuck)
            XCTAssertFalse(plan.isDone)
        }
        var plan = NotesPlan(now: Self.now)
        plan.arrived(Array(repeating: 1_789_000_000, count: 21), count: 21)
        XCTAssertTrue(plan.isStuck)
    }

    /// A Shortcut that fails whatever it is asked for must not go round for ever, or call
    /// every note heavy without asking.
    func testAFailureThatIsNoNotesDoingStops() {
        for pages in [0, 3] {
            var plan = NotesPlan(now: Self.now), runs = 0
            let library = daily(300)
            for _ in 0..<pages { let found = library.find(plan.next!)!; plan.arrived(found.map { Int(library.notes[$0].made) }, count: found.count) }
            while !plan.isStuck, runs < 100 { plan.failed(); runs += 1 }
            XCTAssertLessThanOrEqual(runs, NotesPlan.patience)
            XCTAssertTrue(plan.gaps.isEmpty)
            XCTAssertFalse(plan.isDone)
            plan.resume(afterLongPause: false)
            XCTAssertFalse(plan.isStuck)
            plan.failed()
            XCTAssertTrue(plan.isDone, "asked again and still nothing: the rest is a gap")
            XCTAssertEqual(plan.gaps.count, 1)
        }
    }

    func testAnInterruptionIsNotANote() {
        var plan = NotesPlan(now: Self.now)
        let page = plan.next
        plan.interrupted()
        XCTAssertFalse(plan.isAroundANote)
        XCTAssertEqual(plan.next, page)
    }

    func testAPlanIsReadBackAsItWas() throws {
        var plan = NotesPlan(now: Self.now)
        plan.failed(); plan.failed()
        XCTAssertEqual(try JSONDecoder().decode(NotesPlan.self, from: JSONEncoder().encode(plan)), plan)
    }

    func testAPageWithoutDaysIsAFailure() {
        var plan = NotesPlan(now: Self.now)
        plan.arrived([], count: 20)
        XCTAssertEqual(plan.failures, 1)
    }
}
