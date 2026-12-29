import XCTest
@testable import Unbubble

/// Going back for photos: what a pause must not lose, and what is still left out after a look
/// for only some of them.
@MainActor
final class ReviewEngineTests: XCTestCase {
    private var engine: ExportEngine!
    private let day = 86_400.0
    /// A midnight some days ago, by this device's clock.
    private let midnight = Calendar.current.startOfDay(for: Date(timeIntervalSinceNow: -10 * 86_400)).timeIntervalSince1970
    private let clock = Exporter.fixed("yyyy-MM-dd HH:mm:ss")
    private let stamp = Exporter.fixed("yyyy-MM-dd'T'HH:mm:ssxxx")
    private let added = "shortcutAdded.\(ExportEngine.shortcutName)"

    override func setUp() async throws {
        UserDefaults.standard.set(true, forKey: added)
        ExportEngine.testToken = "review"
        engine = ExportEngine()
        engine.clear()
    }

    override func tearDown() async throws {
        engine.clear()
        ExportEngine.testToken = nil
        UserDefaults.standard.removeObject(forKey: added)
    }

    private func post(_ path: String, _ body: [String: String]) async throws -> [String: Any] {
        let data = try JSONSerialization.data(withJSONObject: body)
        let reply = await engine.receive(.init(path: "/unbubble/\(path)", headers: ["x-unbubble-token": "review"], body: data, file: nil))
        return try XCTUnwrap(JSONSerialization.jsonObject(with: reply) as? [String: Any])
    }

    /// A chat that has been read, with a photo at each of `photos`. Its senders take turns.
    private func read(photos: [TimeInterval], chat: String = "Alex Rivera", senders: [String] = ["Alex Rivera"]) async throws {
        let sent = (photos.map { (time: $0, text: "") } + (0..<40).map { (time: midnight + 3 * day + Double($0) * 60, text: "message \($0)") }).sorted { $0.time < $1.time }
        engine.reach = .month
        await engine.start()
        var next = try await post("begin", ["conversationName": chat])
        for _ in 0..<500 where next["next"] as? String == "batch" {
            let from = try XCTUnwrap(clock.date(from: next["wf"] as? String ?? "")), to = try XCTUnwrap(clock.date(from: next["wt"] as? String ?? ""))
            let found = sent.filter { $0.time > from.timeIntervalSince1970 && $0.time < to.timeIntervalSince1970 }
            func column(_ value: ((time: TimeInterval, text: String)) -> String) -> String { found.map(value).joined(separator: "\u{241E}") }
            next = try await post("batch", ["n": "\(found.count)", "t": column { stamp.string(from: Date(timeIntervalSince1970: $0.time)) }, "s": column { senders[Int($0.time / 60) % senders.count] },
                                            "b": column(\.text), "ty": column { _ in "Message" }, "c": column { _ in chat },
                                            "bs": stamp.string(from: from), "be": stamp.string(from: to)])
        }
        _ = try await post("finalize", [:])
        XCTAssertEqual(engine.phase, .finished)
        XCTAssertEqual(engine.messageCount, sent.count)
    }

    /// Two people whose numbers differ only in the area code: each has their own under People.
    func testNumbersOfTwoAreasAreBothUnderPeople() async throws {
        try await read(photos: [], chat: "+12125550100", senders: ["+12125550100", "+13125550100"])
        XCTAssertEqual(Set((engine.details(of: .them) + engine.details(of: .me)).map(\.value)), ["+12125550100", "+13125550100"])
    }

    func testAPauseWhileALookIsPlannedLosesNothing() async throws {
        try await read(photos: [midnight + 60])
        // Waiting its turn before the look begins, so it has it as soon as the look waits.
        let pause = Task {
            XCTAssertEqual(engine.phase, .opening)
            XCTAssertNil(engine.progress.files, "still being planned")
            XCTAssertFalse(engine.canPause)
            engine.pauseReading()
        }
        await engine.fetchFiles()
        await pause.value
        XCTAssertEqual(engine.phase, .opening)
        XCTAssertEqual(engine.progress.files?.windows.count, 1)
        XCTAssertTrue(engine.canPause, "there is a place to keep now")
        engine.pauseReading()
        XCTAssertEqual(engine.phase, .paused)
        await engine.resume()
        let next = try await post("begin", ["conversationName": "Alex Rivera"])
        XCTAssertEqual(next["next"] as? String, "files", "on with the photos, and not the messages")
    }

    /// Stopped while it was planned and asked for again, only the second look counts.
    func testALookStoppedWhilePlannedDoesNotComeBack() async throws {
        try await read(photos: [midnight - 60, midnight + 60, midnight + day])
        let from = midnight + day - 60, to = midnight + day + 60
        let second = Task {
            XCTAssertNil(engine.progress.files, "still being planned")
            engine.finishNow()
            XCTAssertEqual(engine.phase, .finished)
            await engine.fetchFiles(within: from...to)
        }
        await engine.fetchFiles()
        await second.value
        XCTAssertEqual(engine.phase, .opening)
        XCTAssertEqual(engine.progress.files?.windows.map(\.to), [(midnight + day + 2) * 1000])
        let log = ExportLog.entries(ExportEngine.folder.appending(path: "log.jsonl"))
        XCTAssertEqual(log.count { $0.event == ExportLog.Event.filesStarted.rawValue }, 1)
    }

    /// One stretch over midnight was passed over, and then only the second day is asked for.
    func testTheDayNotAskedForIsStillLeftOut() async throws {
        let first = midnight - 60, second = midnight + 60
        try await read(photos: [first, second])
        await engine.fetchFiles()
        XCTAssertEqual(engine.progress.files?.windows.count, 1, "one stretch holds both")
        _ = try await post("begin", ["conversationName": "Alex Rivera"])
        // The run fails, and the one started in its place never gets going.
        await engine.returned(RunReturn(try XCTUnwrap(URL(string: "unbubble://messages?result=error&errorMessage=failed&run=review"))))
        await engine.returned(RunReturn(try XCTUnwrap(URL(string: "unbubble://messages?result=cancel&run=review"))))
        await engine.skipStretch()
        _ = try await post("begin", ["conversationName": "Alex Rivera"])
        _ = try await post("finalize", [:])
        XCTAssertEqual(engine.phase, .finished)
        XCTAssertEqual(engine.progress.skipped, [SkippedStretch(from: (first - 2) * 1000, to: (second + 2) * 1000, what: .files, byChoice: true)])

        await engine.fetchFiles(within: midnight...(midnight + day - 1))
        XCTAssertEqual(engine.progress.files?.windows, [.init(from: (second - 2) * 1000, to: (second + 2) * 1000)])
        XCTAssertEqual(engine.progress.skipped, [SkippedStretch(from: (first - 2) * 1000, to: (second - 2) * 1000, what: .files, byChoice: true)])
        engine.stopFiles()

        // What is left has its own way back, and nothing is left out after it.
        await engine.trySkippedAgain()
        XCTAssertEqual(engine.progress.files?.windows, [.init(from: (first - 2) * 1000, to: (first + 2) * 1000)])
        XCTAssertEqual(engine.missedFiles, 0)
    }

    func testWhatIsLeftOfAStretch() {
        let skip = SkippedStretch(from: 100_000, to: 200_000, what: .files)
        func left(_ windows: [FilePass.Window], _ unasked: [TimeInterval]) -> [[Double]] { ExportEngine.left(of: skip, after: windows, unasked: unasked).map { [$0.from, $0.to] } }
        XCTAssertEqual(left([.init(from: 200_000, to: 300_000)], []), [[100_000, 200_000]], "not gone near")
        XCTAssertEqual(left([.init(from: 90_000, to: 210_000)], [150]), [])
        XCTAssertEqual(left([.init(from: 140_000, to: 160_000)], [110, 150, 190]), [[100_000, 140_000], [160_000, 200_000]], "both sides of it")
        XCTAssertEqual(left([.init(from: 140_000, to: 160_000)], [150, 190]), [[160_000, 200_000]], "a part without a photo is not missing one")
        XCTAssertEqual(left([.init(from: 160_000, to: 200_000), .init(from: 100_000, to: 130_000)], []), [], "nor is the time between two stretches")
    }
}
