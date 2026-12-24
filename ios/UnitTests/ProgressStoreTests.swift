import XCTest
@testable import Unbubble

/// The place is written after every stretch; the plan of a look for photos, and the counts of
/// messages a day, only when they change (App Store diagnostics for 1.3: excessive disk writes in `windowFinished`).
final class ProgressStoreTests: XCTestCase {
    private var folder = URL.temporaryDirectory

    override func setUpWithError() throws {
        folder = URL.temporaryDirectory.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    private func longPass() -> ExportProgress {
        var progress = ExportProgress()
        progress.chat = "Sam Rivera"
        progress.finished = true
        // Ten years with something in every day of them.
        for day in 0..<3_650 {
            progress.days["day-\(day)"] = day % 40
            progress.phone["day-\(day)"] = day % 300
        }
        progress.files = FilePass(windows: (0..<6_700).map { .init(from: 1.7e12 - Double($0) * 1e7, to: 1.7e12 - Double($0) * 1e7 + 4_000) })
        return progress
    }

    private func size(_ url: URL) throws -> Int { try Data(contentsOf: url).count }

    private func files() throws -> Set<String> { Set(try FileManager.default.contentsOfDirectory(atPath: folder.path)) }

    /// The files the place on disk needs, and nothing else.
    private func same(_ a: ExportProgress?, _ b: ExportProgress, _ line: UInt = #line) {
        XCTAssertEqual(a?.files?.windows, b.files?.windows, line: line)
        XCTAssertEqual(a?.files?.index, b.files?.index, line: line)
        XCTAssertEqual(a?.days, b.days, line: line)
        XCTAssertEqual(a?.phone, b.phone, line: line)
        XCTAssertNil(a?.history, line: line)
    }

    func testALongPlanIsWrittenOnceAndThePlaceStaysSmall() throws {
        var store = ProgressStore(folder: folder)
        var progress = longPass()
        store.save(progress)
        XCTAssertEqual(try files().count, 3)
        let plan = store.planURL(try XCTUnwrap(progress.files?.plan))
        XCTAssertGreaterThan(try size(plan), 100_000)
        // Gone from under it: a save that wrote either again would put it back.
        for name in try files() where name != "progress.json" { try FileManager.default.removeItem(at: folder.appending(path: name)) }
        var bytes = 0
        for _ in 0..<200 {
            progress.files?.index += 1
            store.save(progress)
            bytes += try size(store.progressURL)
        }
        XCTAssertEqual(try files(), ["progress.json"])
        XCTAssertLessThan(bytes / 200, 4_000)
    }

    func testTheAppComesBackToTheSamePlace() throws {
        var store = ProgressStore(folder: folder)
        var progress = longPass()
        progress.files?.index = 41
        store.save(progress)
        var next = ProgressStore(folder: folder)
        let back = try XCTUnwrap(next.load())
        same(back, progress)
        XCTAssertEqual(back.files?.isDone, false)
    }

    func testAStretchTakenApartIsKept() throws {
        var store = ProgressStore(folder: folder)
        var progress = longPass()
        store.save(progress)
        progress.files?.windows.replaceSubrange(3...3, with: [.init(from: 1, to: 2), .init(from: 3, to: 4)])
        store.save(progress)
        var next = ProgressStore(folder: folder)
        XCTAssertEqual(next.load()?.files?.windows, progress.files?.windows)
    }

    func testAPlanKeptWithThePlaceByAnEarlierVersion() throws {
        let old = #"{"chat":"Trisha","files":{"windows":[{"from":1,"to":2},{"from":3,"to":4}],"index":1,"tries":0,"skipped":0,"saved":0,"bytes":0,"runBytes":0,"runWindows":0,"stoppedEarly":true}}"#
        var store = ProgressStore(folder: folder)
        try Data(old.utf8).write(to: store.progressURL)
        let progress = try XCTUnwrap(store.load())
        XCTAssertEqual(progress.files?.windows.count, 2)
        store.save(progress)
        var next = ProgressStore(folder: folder)
        XCTAssertEqual(next.load()?.files?.windows, progress.files?.windows)
        XCTAssertEqual(next.load()?.files?.stoppedEarly, true)
    }

    /// Stopped between writing a new look's plan and the place that names it: the old look is
    /// still whole, and goes on where it was.
    func testANewLookThatNeverGotItsPlaceLeavesTheOldOne() throws {
        var store = ProgressStore(folder: folder)
        var first = longPass()
        first.files?.index = 3_000
        store.save(first)
        // The place can't be written over a folder of its name; the new plan can.
        let place = try Data(contentsOf: store.progressURL)
        try FileManager.default.removeItem(at: store.progressURL)
        try FileManager.default.createDirectory(at: store.progressURL.appending(path: "x"), withIntermediateDirectories: true)
        let second = longPass()
        store.save(second)
        try FileManager.default.removeItem(at: store.progressURL)
        try place.write(to: store.progressURL)
        var next = ProgressStore(folder: folder)
        same(next.load(), first)
        // The next save that works leaves only what it needs.
        next.save(first)
        XCTAssertEqual(try files().count, 3)
        XCTAssertFalse(try files().contains(next.planURL(try XCTUnwrap(second.files?.plan)).lastPathComponent))
    }

    func testANewLookTakesOverWithoutLeavingTheOldPlan() throws {
        var store = ProgressStore(folder: folder)
        store.save(longPass())
        var second = longPass()
        second.files?.index = 5
        store.save(second)
        XCTAssertEqual(try files().count, 3)
        var next = ProgressStore(folder: folder)
        same(next.load(), second)
    }

    func testAPlanThatIsGoneCostsTheLookAndNothingElse() throws {
        var store = ProgressStore(folder: folder)
        let progress = longPass()
        store.save(progress)
        try FileManager.default.removeItem(at: store.planURL(try XCTUnwrap(progress.files?.plan)))
        var next = ProgressStore(folder: folder)
        let back = try XCTUnwrap(next.load())
        XCTAssertNil(back.files)
        XCTAssertEqual(back.chat, "Sam Rivera")
        XCTAssertEqual(back.phone, progress.phone)
    }

    /// The counts stay with the place while they are still being counted, and after a new read
    /// of the messages the ones from before it are gone.
    func testTheCountsOfANewRead() throws {
        var store = ProgressStore(folder: folder)
        var progress = longPass()
        store.save(progress)
        progress.files = nil
        progress.finished = false
        progress.days["day-1"] = 9_999
        store.save(progress)
        XCTAssertEqual(try files(), ["progress.json"])
        var next = ProgressStore(folder: folder)
        same(next.load(), progress)
        progress.finished = true
        progress.files = FilePass(windows: [.init(from: 1, to: 2)])
        progress.phone["day-2"] = 8_888
        next.save(progress)
        var last = ProgressStore(folder: folder)
        same(last.load(), progress)
    }

    /// Side files that can't be written go with the place.
    func testNothingIsLostWhenOnlyThePlaceCanBeWritten() throws {
        var store = ProgressStore(folder: folder)
        let progress = longPass()
        let plan = store.planURL(try XCTUnwrap(progress.files?.plan))
        try FileManager.default.createDirectory(at: plan.appending(path: "x"), withIntermediateDirectories: true)
        store.save(progress)
        var next = ProgressStore(folder: folder)
        same(next.load(), progress)
    }

    func testClearLeavesNothing() throws {
        var store = ProgressStore(folder: folder)
        store.save(longPass())
        store.clear()
        XCTAssertTrue(try FileManager.default.contentsOfDirectory(atPath: folder.path).isEmpty)
    }
}
