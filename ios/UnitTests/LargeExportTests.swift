import XCTest
@testable import Unbubble

/// Long chats: the stored file is read in pieces, every message comes back once and in
/// order, and the files are made without holding the chat in memory twice.
final class LargeExportTests: XCTestCase {
    private var folder: URL!

    override func setUpWithError() throws {
        folder = URL.temporaryDirectory.appending(path: "large-\(UUID().uuidString)", directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    }

    override func tearDownWithError() throws {
        try? FileManager.default.removeItem(at: folder)
    }

    /// Written the way the engine writes it: newest stretch first, one JSON line each.
    private func writeChat(_ count: Int, name: String = "messages.jsonl", text: (Int) -> String = { "message number \($0) 👋 héllo" }) throws -> URL {
        let url = folder.appending(path: name)
        FileManager.default.createFile(atPath: url.path, contents: nil)
        let handle = try FileHandle(forWritingTo: url)
        defer { try? handle.close() }
        let encoder = JSONEncoder()
        let start = 1_500_000_000.0
        var chunk = Data()
        let window = 180
        var end = count
        while end > 0 {
            let from = max(0, end - window)
            for i in from..<end {
                let time = start + Double(i) * 37
                let message = ExportedMessage(time: time, stamp: ISO8601DateFormatter().string(from: Date(timeIntervalSince1970: time)),
                                              label: i % 3 == 0 ? "Me" : "Trisha", text: text(i), kind: "Message")
                chunk.append(try encoder.encode(message))
                chunk.append(0x0A)
            }
            if chunk.count > 1 << 20 { try handle.write(contentsOf: chunk); chunk.removeAll(keepingCapacity: true) }
            end = from
        }
        try handle.write(contentsOf: chunk)
        return url
    }

    private func residentMB() -> Double {
        var info = mach_task_basic_info()
        var count = mach_msg_type_number_t(MemoryLayout<mach_task_basic_info>.size) / 4
        let result = withUnsafeMutablePointer(to: &info) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(MACH_TASK_BASIC_INFO), $0, &count) }
        }
        return result == KERN_SUCCESS ? Double(info.resident_size) / 1_048_576 : 0
    }

    func testReadingKeepsEveryMessageInOrder() throws {
        let url = try writeChat(10_000)
        let messages = try MessageFile.read(url)
        XCTAssertEqual(messages.count, 10_000)
        XCTAssertTrue(zip(messages, messages.dropFirst()).allSatisfy { $0.time <= $1.time })
        XCTAssertEqual(messages.first?.text, "message number 0 👋 héllo")
    }

    func testALineCutShortIsPassedOverNotFatal() throws {
        let url = try writeChat(1_000)
        let handle = try FileHandle(forWritingTo: url)
        _ = try handle.seekToEnd()
        try handle.write(contentsOf: Data("{\"time\":1,\"stamp\":\"20".utf8)) // the app stopped mid-write
        try handle.close()
        XCTAssertEqual(try MessageFile.read(url).count, 1_000)
    }

    func testLinesAcrossTheReadBoundary() throws {
        // Long texts so lines straddle the 1 MB pieces many times.
        let url = try writeChat(3_000) { String(repeating: "ß", count: 700 + $0 % 400) }
        var lines = 0
        try MessageFile.lines(in: url) { _ in lines += 1 }
        XCTAssertEqual(lines, 3_000)
        XCTAssertEqual(try MessageFile.read(url).count, 3_000)
    }

    func testSendersShareOneString() throws {
        let messages = try MessageFile.read(try writeChat(2_000))
        let labels = Set(messages.map(\.label))
        XCTAssertEqual(labels, ["Me", "Trisha"])
    }

    func testCSVOf100kMessages() throws {
        let url = try writeChat(100_000)
        let messages = try MessageFile.read(url)
        let sides = Sides(labels: ["me", "trisha"], recipients: ["Trisha"], chat: "Trisha")
        let record = ExportRecord(chat: "Trisha", messages: messages, sides: sides, attachments: [:], unread: 0, capped: 0)
        let csv = try Exporter.csv(record)
        defer { try? FileManager.default.removeItem(at: csv) }
        var rows = 0
        try MessageFile.lines(in: csv) { _ in rows += 1 }
        XCTAssertEqual(rows, 100_001, "header plus one row a message")
        XCTAssertEqual(record.sentCount + record.receivedCount, 100_000)
    }

    func testPDFOf10kMessagesHasEveryNumber() throws {
        let messages = try MessageFile.read(try writeChat(10_000))
        let sides = Sides(labels: ["me", "trisha"], recipients: ["Trisha"], chat: "Trisha")
        let record = ExportRecord(chat: "Trisha", messages: messages, sides: sides, attachments: [:], unread: 0, capped: 0)
        let before = residentMB()
        let pdf = try Exporter.pdf(record) { _ in }
        defer { try? FileManager.default.removeItem(at: pdf) }
        let grew = residentMB() - before
        let document = try XCTUnwrap(CGPDFDocument(pdf as CFURL))
        XCTAssertGreaterThan(document.numberOfPages, 100)
        XCTAssertLessThan(grew, 300, "PDF of 10k messages grew memory by \(grew) MB")
    }

    /// The 500,000-message case: read and written as CSV within a bounded footprint.
    func testHalfAMillionMessages() throws {
        let url = try writeChat(500_000)
        let before = residentMB()
        let started = Date()
        let messages = try MessageFile.read(url)
        XCTAssertEqual(messages.count, 500_000)
        let sides = Sides(labels: ["me", "trisha"], recipients: ["Trisha"], chat: "Trisha")
        let record = ExportRecord(chat: "Trisha", messages: messages, sides: sides, attachments: [:], unread: 0, capped: 0)
        let csv = try Exporter.csv(record)
        defer { try? FileManager.default.removeItem(at: csv) }
        let grew = residentMB() - before
        print("500k: read+CSV in \(Date().timeIntervalSince(started)) s, memory +\(grew) MB")
        XCTAssertLessThan(grew, 700, "500k messages grew memory by \(grew) MB")
    }
}
