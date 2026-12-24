import XCTest
@testable import Unbubble

/// Who sent what, and that nothing is invented when that can't be told.
final class ExportAccuracyTests: XCTestCase {
    private func message(_ time: TimeInterval, _ label: String, _ text: String = "hi", kind: String = "Message") -> ExportedMessage {
        ExportedMessage(time: time, stamp: ISO8601DateFormatter().string(from: Date(timeIntervalSince1970: time)), label: label, text: text, kind: kind)
    }

    private func record(_ messages: [ExportedMessage], chat: String = "Trisha", recipients: [String] = ["Trisha"], oneSided: OneSided? = nil) -> ExportRecord {
        let sides = Sides(labels: messages.map { Sides.normalized($0.label) }, recipients: recipients, chat: chat)
        return ExportRecord(chat: chat, messages: messages, sides: sides, attachments: [:], unread: 0, capped: 0, oneSided: oneSided)
    }

    func testOneSidedRecordMarksEveryMessageUnknown() {
        let messages = (0..<3_176).map { message(TimeInterval($0), "Trisha") }
        let record = record(messages, oneSided: .oneName)
        XCTAssertEqual(record.sentCount, 0)
        XCTAssertEqual(record.receivedCount, 0)
        XCTAssertTrue(messages.allSatisfy { record.side(of: $0) == .unknown })
    }

    func testAnUnknownBlankSenderIsNeverWrittenAsTheReader() {
        let record = record([message(1, ""), message(2, "Trisha")], oneSided: .oneName)
        XCTAssertEqual(record.sender(of: record.messages[0]), "Unknown")
        XCTAssertEqual(record.sender(of: record.messages[1]), "Trisha")
    }

    func testCSVDirectionsFollowTheSides() throws {
        let record = record([message(1, "Me", "hello"), message(2, "Trisha", "hey"), message(3, "Me", "=SUM(A1)")])
        let url = try Exporter.csv(record)
        defer { try? FileManager.default.removeItem(at: url) }
        let rows = try String(contentsOf: url, encoding: .utf8).components(separatedBy: "\r\n").filter { !$0.isEmpty }
        XCTAssertEqual(rows.count, 4)
        XCTAssertTrue(rows[1].contains("\"Sent\""))
        XCTAssertTrue(rows[2].contains("\"Received\""))
        // A formula is never run when the file opens.
        XCTAssertTrue(rows[3].contains("\"'=SUM(A1)\""))
    }

    func testCSVOfAOneSidedChatSaysUnknown() throws {
        let messages = (0..<60).map { message(TimeInterval($0), "Trisha") }
        let url = try Exporter.csv(record(messages, oneSided: .oneName))
        defer { try? FileManager.default.removeItem(at: url) }
        let text = try String(contentsOf: url, encoding: .utf8)
        XCTAssertFalse(text.contains("\"Received\""))
        XCTAssertFalse(text.contains("\"Sent\""))
        XCTAssertEqual(text.components(separatedBy: "\"Unknown\"").count - 1, 60)
    }

    // MARK: Sides

    func testInternationalNumbersMatchAcrossFormats() {
        let sides = Sides(labels: ["me", "07700 900123"].map(Sides.normalized), recipients: ["+44 7700 900123"], chat: "+44 7700 900123")
        XCTAssertEqual(sides.side(of: "07700 900123"), .them)
        XCTAssertEqual(sides.side(of: "Me"), .me)
    }

    func testUSNumbersWithAndWithoutCountryCode() {
        let sides = Sides(labels: ["me", "(555) 010-2000"].map(Sides.normalized), recipients: ["+1 555 010 2000"], chat: "+15550102000")
        XCTAssertEqual(sides.side(of: "(555) 010-2000"), .them)
    }

    func testUnnamedContactIsThem() {
        // A contact who isn't saved has a blank label; the reader's carry their name.
        let sides = Sides(labels: ["", "alex rivera"].map(Sides.normalized), recipients: [], chat: "+1 555 010 2000")
        XCTAssertEqual(sides.side(of: ""), .them)
        XCTAssertEqual(sides.side(of: "Alex Rivera"), .me)
    }

    func testUnicodeAndDirectionMarksInNames() {
        let sides = Sides(labels: ["me", "\u{200E}José Müller\u{200F}"].map(Sides.normalized), recipients: ["José Müller"], chat: "José Müller")
        XCTAssertEqual(sides.side(of: "José  Müller"), .them)
        XCTAssertEqual(sides.side(of: "\u{2068}JOSÉ MÜLLER\u{2069}"), .them)
        let arabic = Sides(labels: ["me", "سارة"].map(Sides.normalized), recipients: ["سارة"], chat: "سارة")
        XCTAssertEqual(arabic.side(of: "سارة"), .them)
    }

    func testSecondHandleOfTheSameContactIsThem() {
        let sides = Sides(labels: ["me", "trisha", "trisha@example.com"].map(Sides.normalized), recipients: ["Trisha"], chat: "Trisha")
        XCTAssertEqual(sides.side(of: "trisha@example.com"), .them)
    }

    // MARK: Attachments

    func testAttachmentGoesToTheMessageWithItsGap() {
        let messages = [message(10, "Me", "look"), message(10, "Me", "\u{FFFC}")]
        let matched = ExportRecord.matched([SavedAttachment(time: 10.4, file: "a.jpg", bytes: 1)], to: messages)
        XCTAssertEqual(matched[1]?.first?.file, "a.jpg")
        XCTAssertNil(matched[0])
    }
}
