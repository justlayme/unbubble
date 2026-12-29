import PDFKit
import XCTest
@testable import Unbubble

/// What goes with an export for a case: people's numbers, the list of exhibits, and drafts of a declaration.
@MainActor
final class CaseToolsTests: XCTestCase {
    private let place = FileManager.default.temporaryDirectory.appending(path: "exhibits-\(UUID().uuidString).json")

    override func tearDown() async throws { try? FileManager.default.removeItem(at: place) }

    // MARK: People

    func testWhatCountsAsANumberOrEmail() {
        for (typed, kept) in [("\u{202A}+1 (555) 010‑2000\u{202C}", "+1 (555) 010-2000"), (" jo@example.com ", "jo@example.com"), ("tel:+15550102000", "+15550102000"),
                              ("٠٥٥٥٠١٠٢٠٠", "0555010200"), ("88022", "88022"), ("mailto:Jo.Lee+x@mail.example.co.uk", "Jo.Lee+x@mail.example.co.uk")] {
            XCTAssertEqual(PersonEntry.cleaned(typed), kept, typed)
        }
        for typed in ["", "Jo", "12", "jo@", "@example.com", "jo@example", "a@b@c.com", "jo@exa mple.com", "1234567890123456", "555-CALL", "1+2345", "jo@example..com"] { XCTAssertNil(PersonEntry.cleaned(typed), typed) }
    }

    func testEachDetailKeepsWhereItCameFrom() {
        var details: [PersonDetail] = []
        let known = [PersonDetail(side: .them, value: "+15550102000", source: .messages)]
        XCTAssertEqual(PersonEntry.add("(555) 010-2000", to: .them, source: .typed, in: &details, known: known), .known(.messages))
        XCTAssertEqual(PersonEntry.add("(555) 010-2000", to: .me, source: .typed, in: &details, known: known), .belongsToOther)
        XCTAssertEqual(PersonEntry.add("hello", to: .me, source: .typed, in: &details), .notANumberOrEmail)
        guard case .added(let mine) = PersonEntry.add("jo@example.com", to: .me, source: .contacts, in: &details, at: Date(timeIntervalSince1970: 7)) else { return XCTFail() }
        XCTAssertEqual(mine, PersonDetail(side: .me, value: "jo@example.com", source: .contacts, added: 7))
        XCTAssertEqual(PersonEntry.add("JO@example.com", to: .me, source: .typed, in: &details), .known(.contacts))
        PersonEntry.remove(mine, from: &details)
        XCTAssertTrue(details.isEmpty)
    }

    /// Two area codes can end in the same digit, and then the last nine digits are the same.
    func testNumbersOfTwoAreasAreTwoNumbers() throws {
        for (a, b) in [("+12125550100", "+13125550100"), ("(212) 555-0100", "+1 312 555 0100"), ("212-555-0100", "312-555-0100"), ("1 212 555 0100", "(312) 555-0100")] {
            XCTAssertFalse(Sides.isSame(a, b), "\(a) \(b)")
            XCTAssertFalse(Sides.isSame(b, a), "\(b) \(a)")
        }
        for (a, b) in [("+12125550100", "212.555.0100"), ("1 212 555 0100", "2125550100"), ("+447700900123", "07700 900123"), ("+44 (0)7700 900123", "+447700900123"),
                       ("+33612345678", "06 12 34 56 78"), ("+33612345678", "0033 6 12 34 56 78"), ("+79123456789", "8 912 345-67-89"), ("Jo@Example.com", "jo@example.com")] {
            XCTAssertTrue(Sides.isSame(a, b), "\(a) \(b)")
            XCTAssertTrue(Sides.isSame(b, a), "\(b) \(a)")
        }
        var details: [PersonDetail] = []
        let known = [PersonDetail(side: .them, value: "+12125550100", source: .messages)]
        guard case .added(let mine) = PersonEntry.add("+13125550100", to: .me, source: .typed, in: &details, known: known),
              case .added(let second) = PersonEntry.add("+14125550100", to: .me, source: .typed, in: &details, known: known) else { return XCTFail("not added") }
        var record = ExportRecord(chat: "Trisha", messages: [ExportedMessage(time: 0, stamp: "", label: "Jo", text: "hi", kind: ""), ExportedMessage(time: 9, stamp: "", label: "Trisha", text: "hi", kind: "")],
                                  sides: Sides(labels: ["trisha": 1, "jo": 1], names: ["Trisha"]), attachments: [:], unread: 0, capped: 0)
        record.details = details
        XCTAssertEqual(ExportDocument(record).people.first { $0.side == .me }?.details, [mine, second], "both are in the file")
        PersonEntry.remove(mine, from: &details)
        XCTAssertEqual(details, [second])
    }

    /// Typed details are printed with their source and move no message to another side.
    func testATypedNumberChangesNoSide() throws {
        let messages = (0..<4).map { ExportedMessage(time: Double($0) * 60, stamp: "", label: $0 % 2 == 0 ? "Trisha" : "Jo", text: "hi", kind: "") }
        var record = ExportRecord(chat: "Trisha", messages: messages, sides: Sides(labels: ["trisha": 2, "jo": 2], names: ["Trisha"]), attachments: [:], unread: 0, capped: 0)
        let plain = try Exporter.digest(ExportDocument(record)), before = ExportDocument(record).counts
        record.details = [PersonDetail(side: .them, value: "+1 555 010 2000", source: .typed, added: 9)]
        let document = ExportDocument(record)
        XCTAssertEqual(document.counts, before)
        XCTAssertEqual(try Exporter.digest(document), plain, "the usual spreadsheet has no room for it")
        XCTAssertTrue(document.peopleTable([.contact]).joined().contains("+1 555 010 2000 (Typed in the app)"))
    }

    func testADetailFromBeforeStillOpens() throws {
        let old = try JSONDecoder().decode(PersonDetail.self, from: Data(#"{"side":"them","value":"5550102000","source":"typed"}"#.utf8))
        XCTAssertNil(old.added)
    }

    /// The log goes along in a package: it says that a detail was added, never which.
    func testTheEngineLogsADetailWithoutItsValue() async throws {
        let log = ExportEngine.folder.appending(path: "log.jsonl"), before = ExportLog.entries(log).count
        let engine = ExportEngine()
        guard case .added(let detail) = engine.addDetail("+1 555 010 2000", to: .them, from: .contacts) else { return XCTFail("not added") }
        XCTAssertEqual(engine.details(of: .them), [detail])
        XCTAssertEqual(engine.addDetail("nonsense", to: .them, from: .typed), .notANumberOrEmail)
        engine.removeDetail(detail)
        XCTAssertTrue(engine.details(of: .them).isEmpty)
        // The log is written behind the screen's back.
        for _ in 0..<100 where ExportLog.entries(log).count < before + 2 { try await Task.sleep(for: .milliseconds(50)) }
        let added = Array(ExportLog.entries(log).dropFirst(before))
        XCTAssertEqual(added.map(\.event), [ExportLog.Event.detailAdded.rawValue, ExportLog.Event.detailRemoved.rawValue])
        XCTAssertEqual(added.first?.note, "a number for the other person, picked from Contacts")
        XCTAssertFalse(String(decoding: try Data(contentsOf: log), as: UTF8.self).contains("2000"))
        engine.clear()
    }

    func testTheEngineMakesNoDraftWhileTheyAreOff() async {
        var file = ExportFile(url: place)
        file.facts = facts
        do {
            _ = try await ExportEngine().declaration(.personal, about: file, as: .pdf)
            XCTFail("a draft was made")
        } catch { XCTAssertEqual(error as? Declaration.Failure, .off) }
    }

    // MARK: Exhibits

    private func entry(_ label: String, chat: String = "Trisha", pages: Int? = 3, bates: ExportOptions.Bates? = nil) -> ExhibitList.Entry {
        .init(label: label, conversation: chat, first: 1_780_000_000, last: 1_780_900_000, timeZone: "America/Chicago", messages: 1_200, firstNumber: 1, lastNumber: 1_200, pages: pages,
              bates: bates, file: "Unbubble - \(chat).pdf", sha256: String(repeating: "ab", count: 32), madeAt: 1_796_000_000, caseName: "Smith v. Smith", caseNumber: "24-CV-1")
    }

    func testTheNextLabel() {
        for (labels, next) in [([], "A"), (["A"], "B"), (["Z"], "AA"), (["AZ"], "BA"), (["ZZ"], "AAA"), (["9"], "10"), (["P-09"], "P-10"), (["a", "b"], "c"), (["B", "A"], "C"), (["1a"], "1b"), (["附件"], "附件-2"), (["附件-2", "附件"], "附件-3")] as [([String], String)] {
            XCTAssertEqual(ExhibitList.next(after: labels), next, "\(labels)")
        }
        XCTAssertEqual(ExhibitList.plain(" Exhibit B "), "B")
    }

    func testTheListOutlivesTheExport() throws {
        let list = ExhibitList(url: place)
        try list.add(entry("Exhibit A", bates: .init(prefix: "S", start: 1)))
        try list.add(entry("", chat: "Alex", pages: 4, bates: .init(prefix: "S", start: 4)))
        XCTAssertEqual(list.entries.map(\.label), ["A", "B"])
        XCTAssertEqual(list.nextStart(prefix: "S"), 8)
        XCTAssertNil(list.nextStart(prefix: "T"))
        XCTAssertThrowsError(try list.add(entry("b")))
        try list.add(entry("b", chat: "Sam"), replacing: true)
        XCTAssertEqual(ExhibitList(url: place).entries.map(\.conversation), ["Trisha", "Sam"])
        try list.move(from: [1], to: 0)
        XCTAssertEqual(list.entries.map(\.conversation), ["Sam", "Trisha"])
        try list.remove(list.entries[0].id)
        XCTAssertEqual(ExhibitList(url: place).entries.count, 1)
        // An exhibit that is edited can't take another's letter, whichever comes first.
        try list.add(entry("D"))
        var first = list.entries[0]
        first.label = "D"
        XCTAssertThrowsError(try list.add(first))
        (first.label, first.about) = ("E", "The first week")
        try list.add(first)
        XCTAssertEqual(list.entries.map(\.label), ["E", "D"])
        // The next label is a free one, whatever order those without a letter or a digit are in.
        list.clear()
        for _ in 0..<2 { try list.add(entry(list.entries.isEmpty ? "附件" : "")) }
        try list.move(from: [0], to: 2)
        XCTAssertNoThrow(try list.add(entry("")))
        XCTAssertEqual(list.entries.map(\.label), ["附件-2", "附件", "附件-3"])
        // A list that can't be read is never written over.
        let bad = Data("not a list".utf8)
        try bad.write(to: place)
        let shut = ExhibitList(url: place)
        XCTAssertThrowsError(try shut.add(entry("C")))
        XCTAssertEqual(try Data(contentsOf: place), bad)
        shut.clear()
        XCTAssertNoThrow(try shut.add(entry("C")))
    }

    func testTheListAsFiles() throws {
        var entries = [entry("A", bates: .init(prefix: "S", start: 1)), entry("B", chat: "=1+1"), entry("C", chat: "مرحبا", pages: nil)]
        entries[1].caseName = ""
        entries += (0..<20).map { entry("X\($0)") }
        let pdf = try ExhibitList.file(entries, as: .pdf, paper: .a4), sheet = try ExhibitList.file(entries, as: .csv)
        defer { for file in [pdf, sheet] { try? FileManager.default.removeItem(at: file.url) } }
        let pages = try XCTUnwrap(PDFDocument(url: pdf.url)), text = (0..<pages.pageCount).compactMap { pages.page(at: $0)?.string }.joined(separator: "\n")
        for entry in entries { XCTAssertTrue(text.contains("Exhibit \(entry.label)\n"), entry.label) }
        for part in ["S000001 to S000003", "Smith v. Smith", "1,200, No. 1 to No. 1,200", "Page \(pages.pageCount) of \(pages.pageCount)", entries[0].sha256] { XCTAssertTrue(text.contains(part), part) }
        XCTAssertEqual(pages.page(at: 0)?.bounds(for: .mediaBox).size, ExportOptions.Paper.a4.size)
        let rows = String(decoding: try Data(contentsOf: sheet.url), as: UTF8.self).components(separatedBy: "\r\n")
        XCTAssertEqual(rows.count, entries.count + 2)
        XCTAssertTrue(rows[2].contains("\"'=1+1\""))
        XCTAssertThrowsError(try ExhibitList.file([], as: .pdf))
    }

    // MARK: Declarations

    private var facts: Declaration.Facts {
        .init(conversation: "Trisha", madeWith: "Unbubble 1.4 (24), iOS 26.2 on iPhone17,1", readAt: "June 1, 2026", madeAt: "June 2, 2026", timeZone: "America/Chicago", first: "May 1, 2026", last: "May 30, 2026",
              messages: 1_200, firstNumber: 1, lastNumber: 1_200, pages: 40, labels: "S1 to S40", caseName: "", caseNumber: "", exhibit: "Exhibit A",
              missing: [.init(label: "Not read", value: "May 3, 2026")], file: "a.zip", sha256: String(repeating: "ab", count: 32), manifest: String(repeating: "cd", count: 32), paper: .letter)
    }

    /// Off until a lawyer has read the words. This fails on the day somebody turns it on, so
    /// that it is done on purpose.
    func testDraftsAreSwitchedOff() { XCTAssertFalse(Declaration.isReviewed) }

    func testADraftSaysThatItIsOneAndPromisesNothing() throws {
        for kind in Declaration.Kind.allCases {
            let made = try Declaration.file(kind, facts, as: .pdf), words = try Declaration.file(kind, facts, as: .richText)
            defer { for file in [made, words] { try? FileManager.default.removeItem(at: file.url) } }
            XCTAssertTrue(made.url.lastPathComponent.contains("DRAFT"))
            let pages = try XCTUnwrap(PDFDocument(url: made.url))
            for index in 0..<pages.pageCount { XCTAssertTrue(pages.page(at: index)?.string?.contains("DRAFT, not signed. Not legal advice.") == true, "page \(index + 1)") }
            let pdf = (0..<pages.pageCount).compactMap { pages.page(at: $0)?.string }.joined(separator: "\n")
            let rich = try NSAttributedString(url: words.url, options: [.documentType: NSAttributedString.DocumentType.rtf], documentAttributes: nil).string
            for text in [pdf, rich] {
                for part in ["Trisha", "1,200 messages", facts.sha256, "Not read", "lawyer", "Signature", "____"] { XCTAssertTrue(text.contains(part), part) }
                for claim in ["certified", "court-approved", "admissible", "tamper", "authentic", "verified", "proves", "will be accepted"] { XCTAssertFalse(text.lowercased().contains(claim), claim) }
            }
            XCTAssertEqual(rich.contains("902(14)"), kind == .qualified)
        }
    }

    func testAnExportWithNothingMissingClaimsNoMoreThanThat() {
        var facts = facts
        facts.missing = []
        for kind in Declaration.Kind.allCases {
            let text = Declaration.blocks(kind, facts).map { "\($0)" }.joined()
            XCTAssertTrue(text.contains("tell whether anything was deleted before"))
        }
    }

    /// Words longer than a page are cut between pages and none are lost.
    func testLongWordsRunOverPages() throws {
        let url = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).pdf")
        defer { try? FileManager.default.removeItem(at: url) }
        let words = (1...3_000).map { "w\($0)" }
        try FlowPDF(blocks: [.heading("Head"), .text(words.joined(separator: " ")), .row("Label", words.joined(separator: " "))]).write(to: url, title: "x")
        let pages = try XCTUnwrap(PDFDocument(url: url))
        let found = (0..<pages.pageCount).compactMap { pages.page(at: $0)?.string }.joined(separator: " ").split(whereSeparator: \.isWhitespace).map(String.init).filter { $0.hasPrefix("w") && $0.count > 1 }
        XCTAssertEqual(found, words + words)
    }
}
