import PDFKit
import XCTest
@testable import Unbubble

/// The one value every file is made from, and what the choices change in the files.
final class ExportDocumentTests: XCTestCase {
    private let start = 1_780_000_000.0
    private let readAt = 1_796_000_000.0

    private func message(_ time: TimeInterval, _ label: String, _ text: String = "hi", kind: String = "Unspecified") -> ExportedMessage {
        ExportedMessage(time: time, stamp: ISO8601DateFormatter().string(from: Date(timeIntervalSince1970: time)), label: label, text: text, kind: kind)
    }

    private func record(_ messages: [ExportedMessage], chat: String = "Trisha", own: Set<String> = [], picked: String? = nil, confirmed: [String] = [],
                        attachments: [Int: [SavedAttachment]] = [:]) -> ExportRecord {
        let labels = Dictionary(messages.map { (Sides.normalized($0.label), 1) }, uniquingKeysWith: +)
        return ExportRecord(chat: chat, messages: messages, sides: Sides(labels: labels, names: [chat] + confirmed, own: own, picked: picked, confirmed: confirmed),
                            attachments: attachments, unread: 0, capped: 0, readAt: Date(timeIntervalSince1970: readAt))
    }

    private func csv(_ document: ExportDocument) throws -> [String] {
        let url = try Exporter.csv(document)
        defer { try? FileManager.default.removeItem(at: url) }
        return try String(contentsOf: url, encoding: .utf8).replacingOccurrences(of: "\u{FEFF}", with: "").components(separatedBy: "\r\n").filter { !$0.isEmpty }
    }

    private func pdf(_ document: ExportDocument) throws -> PDFDocument {
        let url = try Exporter.pdf(document) { _ in }
        defer { try? FileManager.default.removeItem(at: url) }
        return try XCTUnwrap(PDFDocument(data: Data(contentsOf: url)))
    }

    /// Cells of a row whose fields hold no quotes or commas of their own.
    private func cells(_ row: String) -> [String] { String(row.dropFirst().dropLast()).components(separatedBy: "\",\"") }

    // MARK: The usual files

    /// The Grey Mirror knows the spreadsheet by exactly these.
    func testTheUsualSpreadsheetHasTheEightColumns() throws {
        let rows = try csv(ExportDocument(record([message(start, "Trisha"), message(start + 9, "Jo", "ha", kind: "Sticker")])))
        XCTAssertEqual(rows[0], "Timestamp,Date,Time,Sender,Direction,Type,Message,Attachments")
        XCTAssertEqual(cells(rows[2])[5], "Message", "a sticker is called what it always was")
    }

    func testNewColumnsComeAfterTheOldOnes() throws {
        var options = ExportOptions()
        options.moreColumns = true
        var whole = record([message(start, "Trisha"), message(start + 9, "jo  lee", "x", kind: "Sticker")])
        whole.details = [PersonDetail(side: .them, value: "trisha@example.com", source: .typed)]
        let usual = try csv(ExportDocument(whole)), more = try csv(ExportDocument(whole, options: options))
        XCTAssertTrue(more[0].hasPrefix(usual[0] + ",Message Number,Sender As Given,Side Basis,Contact Detail"))
        for (a, b) in zip(usual, more).dropFirst() { XCTAssertTrue(b.hasPrefix(a), "the first eight cells are the same") }
        let names = more[0].components(separatedBy: ","), first = cells(more[1]), second = cells(more[2])
        XCTAssertEqual(first.count, names.count)
        func value(_ column: String, _ row: [String]) -> String { row[names.firstIndex(of: column)!] }
        XCTAssertEqual(value("Message Number", second), "2")
        XCTAssertEqual(value("Sender As Given", second), "jo  lee")
        XCTAssertEqual(value("Side Basis", first), "Contact match")
        XCTAssertEqual(value("Side Basis", second), "Inferred")
        XCTAssertEqual(value("Contact Detail", first), "trisha@example.com")
        XCTAssertEqual(value("Contact Detail Source", first), "Typed in the app")
        XCTAssertEqual(value("Type As Given", second), "Sticker")
    }

    /// The longer spreadsheet guards more cells than the usual one, which The Grey Mirror reads.
    func testFormulas() {
        for text in ["=1", "+1+2", "-2+3", "@x", "\t=1", "\r=1", "\r\n=1", "\n=1", "'=1", "''=1"] {
            XCTAssertTrue(Exporter.strictCell(text).hasPrefix("\"'"), text.debugDescription)
        }
        for text in ["", "hello", "'tis", "1-2", "a=b", "¿=?", "-5", "+1 555 010 2000"] { XCTAssertEqual(Exporter.strictCell(text), "\"\(text)\"") }
        XCTAssertEqual(Exporter.strictCell("say \"=1\""), "\"say \"\"=1\"\"\"")
    }

    func testTheColumnGuideNamesEveryColumn() {
        var options = ExportOptions()
        options.moreColumns = true
        options.includesScheduled = true
        let guide = Exporter.columnGuide(ExportDocument(record([message(start, "Trisha")]), options: options))
        for column in Exporter.columns + Exporter.moreColumns { XCTAssertTrue(guide.contains(column), column) }
    }

    // MARK: Numbers

    func testAMessageKeepsItsNumberInAPartOfTheChat() throws {
        let messages = (0..<30).map { message(start + Double($0) * 86_400, $0 % 2 == 0 ? "Trisha" : "Jo") }
        var options = ExportOptions()
        options.timeZone = "UTC"
        options.days = .init(from: Date(timeIntervalSince1970: start + 10 * 86_400), to: Date(timeIntervalSince1970: start + 14 * 86_400), zone: options.zone)
        var part = ExportDocument(record(messages), options: options)
        XCTAssertEqual(part.items.map(\.number), Array(1...5))
        XCTAssertEqual(part.items.map(\.wholeNumber), Array(11...15))
        XCTAssertEqual(part.filter?.total, 30)
        options.numbering = .wholeChat
        part = ExportDocument(record(messages), options: options)
        XCTAssertEqual(part.items.map(\.number), Array(11...15))
        let text = try XCTUnwrap(pdf(part).string)
        XCTAssertTrue(text.contains("No. 11 ·") && text.contains("No. 15 ·"))
        XCTAssertFalse(text.contains("No. 1 ·"))
    }

    // MARK: Who sent it, and how that is known

    func testEachSideSaysHowItIsKnown() {
        let messages = [message(start, "Trisha"), message(start + 1, "+1 (555) 010-3000"), message(start + 2, "Jo")]
        var whole = record(messages, own: ["jo"], picked: "jo", confirmed: ["+1 (555) 010-3000"])
        whole.senders = [.them: "Trisha", .me: "Jo"] // as loading a saved chat sets them
        let picked = ExportDocument(whole)
        XCTAssertEqual(picked.items.map(\.basis), [.contact, .picked, .picked])
        XCTAssertEqual(picked.items.map(\.side), [.them, .them, .me])
        XCTAssertEqual(picked.items.map(\.givenSender), ["Trisha", "+1 (555) 010-3000", "Jo"])
        XCTAssertEqual(picked.people.count, 2, "two names, one person")
        XCTAssertEqual(picked.people.first { $0.side == .them }?.details.map(\.value), ["+1 (555) 010-3000"])
        XCTAssertEqual(ExportDocument(record(messages.filter { $0.label != "+1 (555) 010-3000" })).items.map(\.basis), [.contact, .inferred])
    }

    func testCountsAddUp() {
        let messages = [message(start, "Trisha", "a\u{FFFC}"), message(start + 1, "Jo", "Liked “a”", kind: "Reaction"), message(start + 2, "Jo", "", kind: "Sticker")]
        let counts = ExportDocument(record(messages)).counts
        XCTAssertEqual(counts.sent + counts.received + counts.unknown, 3)
        XCTAssertEqual(counts.byBasis.values.reduce(0, +), 3)
        XCTAssertEqual([counts.reactions, counts.stickers, counts.scheduled], [1, 1, 0])
        XCTAssertGreaterThan(counts.attachmentsWithout, 0)
    }

    // MARK: Scheduled messages

    private func stored(_ messages: [ExportedMessage], hasDate: Bool = true) throws -> ExportRecord {
        let url = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).jsonl")
        defer { try? FileManager.default.removeItem(at: url) }
        let encoder = JSONEncoder()
        try messages.map { String(decoding: try encoder.encode($0), as: UTF8.self) }.joined(separator: "\n").write(to: url, atomically: true, encoding: .utf8)
        let labels = Dictionary(messages.map { (Sides.normalized($0.label), 1) }, uniquingKeysWith: +)
        return try ExportRecord.load(.init(chat: "Trisha", sides: Sides(labels: labels, names: ["Trisha"]), oneSided: nil, messagesURL: url,
                                           attachmentsURL: url.appendingPathExtension("none"), unread: 0, capped: 0, gaps: [], stoppedAt: nil,
                                           readAt: hasDate ? Date(timeIntervalSince1970: readAt) : nil))
    }

    func testAMessageNobodyHasSentYetIsLeftOutAndSaid() throws {
        let whole = try stored([message(start, "Trisha"), message(start + 9, "Jo", "went out", kind: "Scheduled"),
                                message(readAt + 500, "Jo", "happy birthday", kind: "Scheduled")])
        let usual = ExportDocument(whole)
        XCTAssertEqual(usual.items.map(\.text), ["hi", "went out"])
        XCTAssertEqual(usual.scheduledLeftOut, 1)
        XCTAssertTrue(try XCTUnwrap(pdf(usual).page(at: 0)?.string).contains("1 message set to be sent later"))
        XCTAssertFalse(try csv(usual).joined().contains("Scheduled"), "one that went out is a message like any other")

        var options = ExportOptions()
        options.includesScheduled = true
        let with = ExportDocument(whole, options: options)
        XCTAssertEqual(with.items.map(\.number), [1, 2, 3])
        XCTAssertEqual(with.items.map(\.isPending), [false, false, true])
        XCTAssertEqual(with.counts.sent + with.counts.received, 2, "nobody has sent it")
        XCTAssertEqual(with.people.map(\.messages).reduce(0, +), 2)
        XCTAssertEqual(with.span?.last, start + 9)
        XCTAssertEqual(try cells(csv(with)[3])[4...6].map { $0 }, ["Not sent yet", "Scheduled", "happy birthday"])
        XCTAssertTrue(try XCTUnwrap(pdf(with).string).contains("Scheduled, not sent yet"))
    }

    /// The screen holds a loaded chat while its time comes. An export from before the date of
    /// the read was kept has only the moment it was loaded to go by.
    func testAScheduledMessageStaysUnsentInALoadedChat() async throws {
        let soon = Date().timeIntervalSince1970 + 1
        let whole = try stored([message(start, "Trisha"), message(soon, "Jo", "happy birthday", kind: "Scheduled")], hasDate: false)
        XCTAssertEqual(whole.scheduled.count, 1)
        XCTAssertNil(whole.readAt, "nobody knows when it was read")
        try await Task.sleep(for: .seconds(1.2))
        var options = ExportOptions()
        options.includesScheduled = true
        let document = ExportDocument(whole, options: options)
        XCTAssertEqual(document.items.map(\.isPending), [false, true])
        XCTAssertEqual(document.counts.sent, 0)
    }

    /// An export begun before 1.4 counted it with the rest.
    func testAnOlderExportIsCountedAgain() {
        var progress = ExportProgress()
        progress.labels = ["trisha": 2, "jo": 1]
        progress.days = ["2026-05-28": 2, "2026-12-01": 1]
        progress.newest = readAt + 500
        var kinds = ExportProgress.Kinds()
        kinds.add(message(start, "Trisha"), readAt: readAt)
        kinds.add(message(start + 1, "Trisha"), readAt: readAt)
        let pending = ExportedMessage(time: readAt + 500, stamp: "2026-12-01T00:00:00Z", label: "Jo", text: "x", kind: "Scheduled")
        kinds.add(pending, readAt: readAt)
        XCTAssertTrue(progress.settle(kinds))
        XCTAssertEqual(progress.labels, ["trisha": 2])
        XCTAssertEqual(progress.days, ["2026-05-28": 2])
        XCTAssertEqual(progress.newest, start + 1)
        XCTAssertEqual(progress.scheduled, 1)
        XCTAssertFalse(progress.settle(kinds), "once")
    }

    // MARK: The PDF

    func testPagesAreCountedBeforeTheyAreDrawn() throws {
        var options = ExportOptions()
        for (paper, size) in [(ExportOptions.Paper.a4, ExportOptions.TextSize.extraLarge), (.legal, .small), (.letter, .standard)] {
            (options.paper, options.textSize) = (paper, size)
            let document = ExportDocument(record((0..<200).map { message(start + Double($0) * 4_000, $0 % 2 == 0 ? "Trisha" : "Jo", "message \($0)") }), options: options)
            let transcript = TranscriptPDF(document)
            let pages = try transcript.laidOut()
            let made = try pdf(document)
            XCTAssertEqual(made.pageCount, pages.count)
            XCTAssertEqual(made.page(at: 0)?.bounds(for: .mediaBox).size, paper.size)
            let text = try XCTUnwrap(made.string)
            for number in 1...200 { XCTAssertTrue(text.contains("No. \(number) ·"), "\(number)") }
        }
    }

    func testCaseDetailsAreOnEveryPage() throws {
        var options = ExportOptions()
        (options.caseName, options.caseNumber, options.exhibit) = ("Smith v. Smith", "24-CV-1", "B")
        options.header = [.caseName, .caseNumber, .exhibit]
        options.footer = [.page, .documentID]
        options.bates = .init(prefix: "SMITH", start: 41)
        options.people = ExportOptions.PersonField.allCases
        let made = try pdf(ExportDocument(record((0..<90).map { message(start + Double($0), $0 % 2 == 0 ? "Trisha" : "Jo") }), options: options))
        for index in 0..<made.pageCount {
            let text = try XCTUnwrap(made.page(at: index)?.string)
            for part in ["Smith v. Smith · Case 24-CV-1 · Exhibit B", "Page \(index + 1) of \(made.pageCount)", String(format: "SMITH%06d", 41 + index)] {
                XCTAssertTrue(text.contains(part), "\(part) on page \(index + 1)")
            }
        }
        XCTAssertTrue(try XCTUnwrap(made.string).contains("does not say which messages are its owner's"))
    }

    /// Words that would promise what a file can't.
    func testNothingIsPromised() throws {
        var options = ExportOptions()
        options.moreColumns = true
        options.people = ExportOptions.PersonField.allCases
        let document = ExportDocument(record([message(start, "Trisha"), message(start + 1, "Jo")]), options: options)
        let all = (try XCTUnwrap(pdf(document).string) + Exporter.columnGuide(document)).lowercased()
        for word in ["certif", "court", "admissib", "tamper", "proof", "guarantee"] { XCTAssertFalse(all.contains(word), word) }
    }
}
