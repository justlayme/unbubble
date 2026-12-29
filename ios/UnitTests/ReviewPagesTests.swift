import PDFKit
import XCTest
@testable import Unbubble

/// Values of any length on the pages around an export, whole and on the page.
final class ReviewPagesTests: XCTestCase {
    private func words(_ count: Int) -> [String] { (1...count).map { "w\($0)" } }

    private func strings(_ document: PDFDocument) -> [String] { (0..<document.pageCount).map { document.page(at: $0)?.string ?? "" } }

    /// The made-up words, in the order they are read in.
    private func found(_ text: String) -> [String] { text.split(whereSeparator: \.isWhitespace).map(String.init).filter { $0.wholeMatch(of: /w\d+/) != nil } }

    /// Everything on a page stands on it, and nothing but the foot itself is as low as the foot.
    private func checkEdges(_ document: PDFDocument, line: UInt = #line) throws {
        for index in 0..<document.pageCount {
            let page = try XCTUnwrap(document.page(at: index)), box = page.bounds(for: .mediaBox), foot = "Page \(index + 1) of \(document.pageCount)"
            let lines = try XCTUnwrap(page.selection(for: NSRange(location: 0, length: page.numberOfCharacters))).selectionsByLine()
            XCTAssertTrue(lines.contains { $0.string?.contains(foot) == true }, "page \(index + 1) has its number", line: line)
            for words in lines where words.string?.contains(foot) == false {
                let place = words.bounds(for: page)
                if place.minY < 50 || place.maxY > box.maxY || place.maxX > box.maxX { return XCTFail("page \(index + 1) runs over at \(place): \(words.string ?? "")", line: line) }
            }
        }
    }

    // MARK: A record of messages

    private func record(_ count: Int = 3, chat: String = "Trisha") -> ExportRecord {
        let messages = (0..<count).map { index -> ExportedMessage in
            let time = 1_780_000_000 + Double(index) * 3_600
            return ExportedMessage(time: time, stamp: ISO8601DateFormatter().string(from: Date(timeIntervalSince1970: time)), label: index % 2 == 0 ? "Trisha" : "Jo", text: "hi", kind: "Unspecified")
        }
        return ExportRecord(chat: chat, messages: messages, sides: Sides(labels: ["trisha": 1, "jo": 1], names: ["Trisha"]), attachments: [:],
                            unread: 0, capped: 0, readAt: Date(timeIntervalSince1970: 1_796_000_000))
    }

    private func pdfs(_ record: ExportRecord, _ change: (inout ExportOptions) -> Void) throws -> [PDFDocument] {
        var options = ExportOptions()
        change(&options)
        let folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let made = try TranscriptPDF(ExportDocument(record, options: options)).write(progress: { _ in }) { _, volume in folder.appending(path: "\(volume).pdf") }
        return try made.files.map { try XCTUnwrap(PDFDocument(data: Data(contentsOf: $0))) }
    }

    func testALongCaseIsWholeOnTheCover() throws {
        for size in ExportOptions.TextSize.allCases {
            for paper in ExportOptions.Paper.allCases {
                let made = try XCTUnwrap(pdfs(record()) {
                    ($0.caseName, $0.caseNumber, $0.textSize, $0.paper) = (words(2_000).joined(separator: " "), "24-CV-1", size, paper)
                }.first)
                let text = strings(made).joined(separator: "\n")
                XCTAssertEqual(found(text), words(2_000), "\(size) \(paper)")
                XCTAssertTrue(text.contains("24-CV-1") && text.contains("SHA-256 of the CSV"), "what comes after it is there too")
                XCTAssertTrue(strings(made)[0].contains("w1 "), "it begins on the first page")
                try checkEdges(made)
            }
        }
    }

    func testAValueOfOneWordIsWholeToo() throws {
        let made = try XCTUnwrap(pdfs(record()) { $0.exhibit = String(repeating: "x", count: 5_000) }.first)
        let cover = strings(made).joined()
        XCTAssertGreaterThanOrEqual(cover.count { $0 == "x" }, 5_000)
        try checkEdges(made)
    }

    func testALongConversationNameIsWholeOnTheCover() throws {
        let made = try XCTUnwrap(pdfs(record(chat: words(900).joined(separator: " "))) { $0.footer = [.page] }.first)
        let pages = strings(made)
        XCTAssertTrue(pages[0].contains("Conversation with w1 w2"))
        // Its beginning is the heading, and all of it is in the table.
        XCTAssertEqual(Array(found(pages.joined(separator: "\n")).suffix(900)), words(900))
        try checkEdges(made)
    }

    /// The other pages that name the case keep what is theirs to say.
    func testALongCaseLeavesRoomOnTheOtherPages() throws {
        let made = try pdfs(record(900)) {
            ($0.caseName, $0.exporter) = (words(1_500).joined(separator: " "), words(1_500).joined(separator: " "))
            ($0.pagesPerVolume, $0.closingPage) = (20, true)
        }
        XCTAssertGreaterThan(made.count, 1)
        // A phrase can turn a line anywhere: iPhone's letters are not as wide as the Mac's.
        func flat(_ text: String) -> String { text.split(whereSeparator: \.isWhitespace).joined(separator: " ") }
        let opening = flat(strings(made[1])[0]), closing = flat(try XCTUnwrap(strings(made[made.count - 1]).last))
        for part in ["Volume 2 of", "whole on the cover", "Time zone", "SHA-256 of the CSV", "This volume goes on from volume 1"] { XCTAssertTrue(opening.contains(part), part) }
        for part in ["whole on the cover", "How to check", "A file cannot hold its own"] { XCTAssertTrue(closing.contains(part), part) }
        for (page, last) in [(try XCTUnwrap(made[1].page(at: 0)), "record."), (try XCTUnwrap(made[made.count - 1].page(at: made[made.count - 1].pageCount - 1)), "hold its own")] {
            let text = try XCTUnwrap(page.string), range = try XCTUnwrap(text.range(of: last, options: .backwards))
            XCTAssertGreaterThan(try XCTUnwrap(page.selection(for: NSRange(range, in: text))).bounds(for: page).minY, 50, last)
        }
    }

    func testAShortCaseIsNotShortened() throws {
        let made = try pdfs(record(900)) { ($0.caseName, $0.pagesPerVolume) = ("In the matter of the Estate of Montgomery-Featherstone", 20) }
        XCTAssertTrue(strings(made[1])[0].contains("In the matter of the Estate of Montgomery-Featherstone"))
        XCTAssertFalse(strings(made[1])[0].contains("whole on the cover"))
    }

    /// Nothing chosen: one page, then the messages.
    func testTheUsualCoverIsOnePage() throws {
        let made = try XCTUnwrap(pdfs(record()) { _ in }.first)
        XCTAssertEqual(made.pageCount, 2)
        XCTAssertFalse(strings(made)[0].contains("continued"))
    }

    // MARK: Plain pages

    func testALongHeadingRunsOverPages() throws {
        for block in [FlowPDF.Block.heading, FlowPDF.Block.title] {
            let url = FileManager.default.temporaryDirectory.appending(path: "\(UUID().uuidString).pdf")
            defer { try? FileManager.default.removeItem(at: url) }
            try FlowPDF(blocks: [.line, block(words(3_000).joined(separator: " ")), .row("What it is", "after")]).write(to: url, title: "x")
            let made = try XCTUnwrap(PDFDocument(url: url))
            XCTAssertEqual(found(strings(made).joined(separator: "\n")), words(3_000))
            XCTAssertTrue(strings(made).last?.contains("after") == true)
            try checkEdges(made)
        }
    }

    // MARK: Notes

    private func notes(gaps: Int = 0, folders: Int = 1, stopped: String? = nil) throws -> PDFDocument {
        let notes = (0..<folders).map { index in
            ExportedNote(title: "Note", text: "Note\ntext", folder: folders == 1 ? "Notes" : "\(index) " + String(repeating: "long name ", count: 40), account: "",
                         created: 1_780_000_000, createdStamp: "2026-05-28T20:26:40Z", modified: nil, modifiedStamp: "", pinned: false)
        }
        let made = (0..<gaps).map { NotesPlan.Gap(from: 1_500_000_000 + $0 * 864_000, to: 1_500_000_000 + $0 * 864_000 + 400_000) }
        let url = try NotesExporter.pdf(NotesRecord(notes: notes, gaps: made, stopped: stopped)) { _ in }
        defer { try? FileManager.default.removeItem(at: url) }
        return try XCTUnwrap(PDFDocument(data: Data(contentsOf: url)))
    }

    func testEveryGapInTheNotesIsOnTheCover() throws {
        for count in [1, 12, 40, 200] {
            let made = try notes(gaps: count), text = strings(made).joined(separator: " ")
            XCTAssertEqual(text.matches(of: /between/).count, count)
            XCTAssertTrue(text.contains("SHA-256 of the CSV") && text.contains("Exported by the Unbubble app from Notes"))
            try checkEdges(made)
        }
        XCTAssertEqual(try notes(gaps: 1).pageCount, 2, "a cover with room for it all is one page")
    }

    func testLongFolderNamesLeaveTheRestOfTheCover() throws {
        let made = try notes(folders: 14, stopped: words(1_000).joined(separator: " "))
        XCTAssertEqual(found(strings(made).joined(separator: "\n")), words(1_000))
        try checkEdges(made)
    }
}

/// The notes export against made-up pages from the Shortcut, with the app closed in between.
@MainActor
final class NotesPagesTests: XCTestCase {
    private var engine: NotesEngine!
    private let newest = 1_780_000_000

    override func setUp() async throws {
        NotesEngine().clear()
        try open(NotesProgress(token: "T", plan: NotesPlan()))
    }

    override func tearDown() async throws { engine.clear() }

    /// The app as it opens, with what was saved, or with this.
    private func open(_ progress: NotesProgress? = nil) throws {
        if let progress { try JSONEncoder().encode(progress).write(to: NotesEngine.folder.appending(path: "progress.json")) }
        engine = NotesEngine()
    }

    @discardableResult
    private func post(_ path: String, _ body: [String: String] = [:]) async throws -> [String: Any] {
        let data = try JSONSerialization.data(withJSONObject: body)
        let reply = await engine.receive(.init(path: "/shortcut/notes/v3/\(path)", headers: ["x-unbubble-token": "T"], body: data, file: nil))
        return try XCTUnwrap(JSONSerialization.jsonObject(with: reply) as? [String: Any])
    }

    private func note(_ second: Int, _ text: String = "") async throws {
        try await post("note", ["title": text, "body": text, "folder": "Notes", "created": ISO8601DateFormatter().string(from: Date(timeIntervalSince1970: TimeInterval(second)))])
    }

    private func page(_ seconds: [Int], empty: Set<Int> = []) async throws {
        try await post("next")
        for (index, second) in seconds.enumerated() { try await note(second, empty.contains(index) ? "" : "note \(second)") }
        try await post("page", ["count": "\(seconds.count)"])
    }

    /// The oldest note was read, the app closed, and the note deleted before the next page.
    func testAnEmptyPageAfterARestartDropsADeletedNote() async throws {
        try await page((0..<20).map { newest - $0 * 100 })
        XCTAssertEqual(engine.noteCount, 20)
        try open()
        try await page([])
        XCTAssertEqual(engine.noteCount, 19)
        let kept = try await engine.record().notes
        XCTAssertEqual(kept.count, 19)
        XCTAssertFalse(kept.contains { Int($0.created) == newest - 1_900 })
    }

    func testANoteThatComesAfterAllIsNotMissing() async throws {
        try await post("next")
        try await note(newest)
        try await note(newest - 100)
        XCTAssertEqual(engine.progress.unread, 2)
        // The run ended there, and the next one sends the page again.
        try await page([newest, newest - 100, newest - 200], empty: [1])
        XCTAssertEqual(engine.progress.unread, 1)
        XCTAssertEqual(engine.noteCount, 2)
    }

    func testEmptyNotesOfOneSecondAreEachCounted() async throws {
        try await post("next")
        for _ in 0..<3 { try await note(newest) }
        XCTAssertEqual(engine.progress.unread, 3)
        try await page([newest, newest, newest], empty: [0, 1, 2])
        XCTAssertEqual(engine.progress.unread, 3, "sent again, and not counted again")
    }

    /// A full page ends halfway through a second, and the next begins with that second.
    func testPagesThatOverlapCountAnEmptyNoteOnce() async throws {
        let first = (0..<20).map { newest - $0 * 100 }, oldest = newest - 1_900
        try await page(first, empty: [0, 19])
        XCTAssertEqual(engine.progress.unread, 2)
        try await page([oldest, oldest, oldest - 50], empty: [0, 1])
        XCTAssertEqual(engine.progress.unread, 3, "the newest, and two of one second")
    }

    /// Saved by 1.3.3, which wrote each second once.
    func testAnOlderCountIsPutRight() {
        var progress = NotesProgress(unread: 2, unreadMade: [50, 10])
        progress.addUnread(50, inPage: [50])
        XCTAssertEqual(progress.unread, 2)
        progress.settleUnread(in: 40...60, inPage: [50, 50])
        XCTAssertEqual(progress.unread, 3)
        progress.addUnread(NotesProgress.noDay, inPage: [NotesProgress.noDay])
        progress.settleUnread(in: NotesPlan.start...NotesPlan.end, inPage: [])
        XCTAssertEqual(progress.unread, 1, "a note without a day is in no page's days")
    }
}
