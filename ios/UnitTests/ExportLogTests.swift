import XCTest
@testable import Unbubble

/// The log of how an export was made: only ever added to, and without any message in it.
@MainActor
final class ExportLogTests: XCTestCase {
    private let url = FileManager.default.temporaryDirectory.appending(path: "log-\(UUID().uuidString).jsonl")

    override func tearDown() async throws { try? FileManager.default.removeItem(at: url) }

    func testLinesAreAddedAndReadBack() {
        let log = ExportLog(url: url)
        XCTAssertFalse(log.exists)
        XCTAssertEqual(ExportLog.entries(url), [])
        let entries = [ExportLog.Entry(.began, note: "Trisha"), .init(.read, stretch: Stretch(from: 1000, to: 9000), found: 40, kept: 12), .init(.finished, kept: 12)]
        entries.prefix(2).forEach(log.add)
        // The app opens again.
        ExportLog(url: url).add(entries[2])
        XCTAssertEqual(ExportLog.entries(url), entries)
        log.clear()
        XCTAssertFalse(log.exists)
    }

    /// The app can be stopped halfway through a line.
    func testACutLineCostsOnlyItself() throws {
        ExportLog(url: url).add(.init(.began))
        let stream = try FileHandle(forWritingTo: url)
        try stream.seekToEnd()
        try stream.write(contentsOf: Data(#"{"at":12,"eve"#.utf8))
        try stream.close()
        ExportLog(url: url).add(.init(.finished, kept: 3))
        XCTAssertEqual(ExportLog.entries(url).map(\.event), ["began", "finished"])
    }

    /// Every step has a sentence, and one from a later version is still a line.
    func testTheTextSaysEveryStep() throws {
        var options = ExportOptions()
        options.caseNumber = "24-CV-1"
        let file = ExportLog.MadeFile(format: "csv", bytes: 5, sha256: "abc", messages: 2, first: 1, last: 2, options: options.forAnyChat)
        let events: [ExportLog.Event] = [.began, .run, .startsLate, .read, .readFiles, .again, .retried, .gap, .skipped, .joined, .keptApart, .picked,
                                         .paused, .finished, .filesStarted, .filesFinished, .fileMade, .secondLook, .further, .filesDeleted]
        var entries = events.map { ExportLog.Entry($0, stretch: Stretch(from: 0, to: 1000), versions: ExportLog.versions(shortcut: "5"), file: file) }
        entries.append(try JSONDecoder().decode(ExportLog.Entry.self, from: Data(#"{"at":1,"event":"beamed"}"#.utf8)))
        let lines = ExportLog.text(entries, zone: TimeZone(identifier: "UTC")!).split(separator: "\n").dropFirst(2)
        XCTAssertEqual(lines.count, entries.count)
        XCTAssertTrue(lines.contains { $0.contains("Shortcut version 5") })
        XCTAssertTrue(lines.contains { $0.contains("SHA-256 abc") })
        XCTAssertTrue(lines.last?.contains("beamed") == true)
        XCTAssertFalse(lines.joined().contains("24-CV-1"))
    }

    /// Exports from before 1.4 open as they were.
    func testAnOlderPlaceStillOpens() throws {
        let json = #"{"chat":"Trisha","labels":{"trisha":3},"read":9,"finished":true,"skipped":"?","details":7}"#
        let progress = try JSONDecoder().decode(ExportProgress.self, from: Data(json.utf8))
        XCTAssertEqual(progress.labels, ["trisha": 3])
        XCTAssertEqual(progress.scheduled, 0)
        XCTAssertTrue(progress.kinds.isEmpty && progress.skipped.isEmpty && progress.confirmed.isEmpty && progress.details.isEmpty)
        XCTAssertNil(progress.floorMs)
    }

    func testAFilesOwnName() throws {
        func name(_ json: String) throws -> String? { try JSONDecoder().decode(SavedAttachment.self, from: Data(json.utf8)).givenName }
        XCTAssertEqual(try name(#"{"time":1,"file":"2026-05-28 16.26.40 IMG_1.jpg","bytes":1}"#), "IMG_1.jpg")
        XCTAssertEqual(try name(#"{"time":1,"file":"A1B2C3-2026-05-28 16.26.40 IMG_1.jpg","bytes":1}"#), "IMG_1.jpg")
        XCTAssertNil(try name(#"{"time":1,"file":"2026-05-28 16.26.40 attachment","bytes":1}"#))
        XCTAssertEqual(try name(#"{"time":1,"file":"2026-05-28 16.26.40 a b.jpg","bytes":1,"name":"a/b.jpg"}"#), "a/b.jpg")
    }
}
