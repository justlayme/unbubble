import XCTest
@testable import Unbubble

/// Exporting only some dates keeps whole days and their attachments.
final class DateRangeTests: XCTestCase {
    func testKeepsWholeDaysAndMovesAttachments() {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        let day: TimeInterval = 86_400
        let base: TimeInterval = 1_700_000_000 - 1_700_000_000.truncatingRemainder(dividingBy: day)
        let times = [base + 100, base + day + 10, base + day * 2 - 1, base + day * 2 + 5, base + day * 3]
        let messages = times.map { ExportedMessage(time: $0, stamp: "", label: "A", text: "x", kind: "Message") }
        let file = SavedAttachment(time: times[2], file: "f.jpg", bytes: 1)
        let sides = Sides(labels: ["a"], recipients: ["A"], chat: "A")
        let record = ExportRecord(chat: "A", messages: messages, sides: sides, attachments: [2: [file]], unread: 3, capped: 1)

        let cut = record.within(from: Date(timeIntervalSince1970: base + day * 2 - 5), to: Date(timeIntervalSince1970: base + day + 7), calendar: calendar)
        XCTAssertEqual(cut.messages.map(\.time), [times[1], times[2]])
        XCTAssertEqual(cut.attachments[1]?.first?.file, "f.jpg")
        XCTAssertEqual(cut.unread, 3, "what the read could not get may belong to these dates")
        XCTAssertEqual(cut.part?.total, 5)

        let all = record.within(from: Date(timeIntervalSince1970: base), to: Date(timeIntervalSince1970: base + day * 3), calendar: calendar)
        XCTAssertEqual(all.messages.count, 5)
        XCTAssertEqual(all.unread, 3)
        XCTAssertNil(all.part)
    }
}
