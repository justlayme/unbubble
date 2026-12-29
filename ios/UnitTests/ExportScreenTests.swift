import PDFKit
import XCTest
@testable import Unbubble

/// What the export screen stands on: presets, the preview, and what storage is used.
final class ExportScreenTests: XCTestCase {
    private func document(_ count: Int, _ options: ExportOptions) -> ExportDocument {
        let stamp = Exporter.fixed("yyyy-MM-dd'T'HH:mm:ssxxx")
        let messages = (0..<count).map { i -> ExportedMessage in
            let time = 1_750_000_000 + Double(i) * 3_600
            return ExportedMessage(time: time, stamp: stamp.string(from: Date(timeIntervalSince1970: time)), label: i % 2 == 0 ? "Alex Rivera" : "Jo Park",
                                   text: i == 1 ? "He said \"yes, really\",\nand left" : "message \(i)", kind: "Message")
        }
        let record = ExportRecord(chat: "Alex Rivera", messages: messages, sides: Sides(labels: ["alex rivera": 2, "jo park": 2], names: ["Alex Rivera"]),
                                  attachments: [:], unread: 0, capped: 0)
        return ExportDocument(record, options: options)
    }

    // MARK: Presets

    func testAPresetKeepsWhatWasTyped() {
        var options = ExportOptions()
        (options.caseName, options.exhibit, options.paper) = ("Smith v. Smith", "B", .a4)
        options.days = .init(from: "2026-01-01", to: "2026-02-01")
        XCTAssertEqual(options.preset, .simple)
        for preset in ExportOptions.Preset.allCases {
            let next = options.applying(preset)
            XCTAssertEqual(next.preset, preset)
            XCTAssertEqual([next.caseName, next.exhibit, next.paper.rawValue], ["Smith v. Smith", "B", "a4"])
            XCTAssertEqual(next.days, options.days)
        }
        XCTAssertEqual(options.applying(.court).applying(.simple), options)
        var changed = options.applying(.court)
        changed.closingPage = false
        XCTAssertNil(changed.preset)
        XCTAssertEqual(options.applying(.everything).format, .package)
    }

    /// Whatever was chosen on the export screen, one tap on a format gives today's file.
    func testOneTapIsStillTheUsualFile() throws {
        var options = ExportOptions().applying(.everything)
        (options.caseNumber, options.textSize, options.bates) = ("24-CV-1", .extraLarge, .init(prefix: "S"))
        for format in [ExportOptions.Format.csv, .pdf, .bundle, .text] {
            var usual = ExportOptions()
            usual.format = format
            XCTAssertEqual(options.usual(format), usual)
        }
        options.days = .init(from: "2026-01-01", to: "2026-02-01")
        XCTAssertEqual(options.usual(.csv).days, options.days)
        options.days = nil
        XCTAssertEqual(try Exporter.digest(document(4, options.usual(.csv))), try Exporter.digest(document(4, ExportOptions())))
    }

    // MARK: Preview

    func testThePreviewIsTheFilesOwnPages() throws {
        for preset in [ExportOptions.Preset.simple, .court, .everything] {
            let document = document(900, ExportOptions().applying(preset))
            guard case .pages(let data, let shown, let total?, 1) = try ExportPreview.make(document) else { return XCTFail("no pages") }
            let preview = try XCTUnwrap(PDFDocument(data: data))
            XCTAssertEqual(preview.pageCount, shown)
            XCTAssertLessThan(shown, total)
            var options = document.options
            options.format = .pdf
            let made = try Exporter.file(self.document(900, options))
            defer { try? FileManager.default.removeItem(at: made.url) }
            let whole = try XCTUnwrap(PDFDocument(url: made.url))
            XCTAssertEqual(whole.pageCount, total)
            XCTAssertEqual(preview.page(at: 1)?.string, whole.page(at: 1)?.string)
            // The last page is shown too. In a package it says how to check the package.
            let last = preview.page(at: shown - 1)?.string
            if preset == .court { XCTAssertEqual(last, whole.page(at: total - 1)?.string) }
            if preset == .everything { XCTAssertTrue(last?.contains("Checking this record") == true) }
        }
    }

    /// A long chat shows its first pages while the rest is measured: the very pages it will have,
    /// but for the numbers nobody knows yet.
    func testTheFirstPagesComeAtOnce() throws {
        for layout in ExportOptions.Layout.allCases {
            var options = ExportOptions().applying(.court)
            (options.layout, options.pagesPerVolume, options.bates) = (layout, 50, .init(prefix: "S"))
            var soon: [ExportPreview] = []
            guard case .pages(let data, _, let total?, _) = try ExportPreview.make(document(4_000, options), soon: { soon.append($0) }) else { return XCTFail("no pages") }
            guard soon.count == 1, case .pages(let early, let shown, nil, 1) = soon[0] else { return XCTFail("no first pages") }
            XCTAssertEqual(shown, ExportPreview.firstPages)
            let first = try XCTUnwrap(PDFDocument(data: early)), whole = try XCTUnwrap(PDFDocument(data: data))
            func words(_ pdf: PDFDocument, _ page: Int) -> [String] {
                (pdf.page(at: page)?.string ?? "").components(separatedBy: .newlines).filter { !$0.contains("Page ") && !$0.contains("ID ") && !$0.contains("Volume") }
            }
            let cover = first.page(at: 0)?.string ?? ""
            XCTAssertTrue(cover.contains("\u{2026}"), cover)
            XCTAssertTrue(cover.contains("4,000") || cover.contains("4000"), "the messages are counted")
            for page in 1..<shown { XCTAssertEqual(words(first, page), words(whole, page), "\(layout) \(page)") }
            XCTAssertGreaterThan(total, 50)
        }
        var soon = 0
        _ = try ExportPreview.make(document(900, ExportOptions()), soon: { _ in soon += 1 })
        XCTAssertEqual(soon, 0, "a short one isn't worth it")
    }

    /// What can't change how tall a message is measures nothing, and what can does.
    func testAChatIsMeasuredOnceForEveryWayItLooks() throws {
        let memory = Measurements(), whole = document(300, ExportOptions()).record
        var measured = 0, summed = 0
        func look(_ change: (inout ExportOptions) -> Void) throws {
            var options = ExportOptions()
            change(&options)
            let document = ExportDocument(whole, options: options, measurements: memory), alone = ExportDocument(whole, options: options)
            let kept = try TranscriptPDF(document).laidOut(), fresh = try TranscriptPDF(alone).laidOut()
            XCTAssertEqual(kept.breaks, fresh.breaks)
            XCTAssertEqual(kept.sheets, fresh.sheets)
            XCTAssertEqual(kept.fingerprint, fresh.fingerprint)
            _ = memory.rows(for: document) { measured += 1; return kept.measured }
            _ = memory.sum(of: document) { summed += 1; return "" }
            XCTAssertEqual([measured, summed], [0, 0], "both are known by now")
        }
        try look { _ in }
        let plain = ExportDocument(whole, measurements: memory)
        for change: (inout ExportOptions) -> Void in [{ $0.caseName = "Smith v. Smith" }, { $0.bates = .init(prefix: "S") }, { $0.ink = .blackAndWhite }, { $0.header = [.documentID] }, { $0.closingPage = true }, { $0.pagesPerVolume = 50 }] {
            var options = ExportOptions()
            change(&options)
            XCTAssertTrue(memory.hasRows(for: ExportDocument(whole, options: options)))
            try look(change)
        }
        for change: (inout ExportOptions) -> Void in [{ $0.layout = .bubbles }, { $0.textSize = .large }, { $0.paper = .a4 }, { $0.timeZone = "Asia/Tokyo" }, { $0.attachments = .names }, { $0.days = .init(from: "2020-01-01", to: "2030-01-01") }] {
            var options = ExportOptions()
            change(&options)
            XCTAssertFalse(memory.hasRows(for: ExportDocument(whole, options: options)))
            try look(change)
        }
        XCTAssertFalse(memory.hasRows(for: plain), "only the last few are kept")
    }

    func testATablePreview() throws {
        var options = ExportOptions()
        options.format = .csv
        guard case .table(let rows, let messages) = try ExportPreview.make(document(3, options)) else { return XCTFail("no table") }
        XCTAssertEqual(messages, 3)
        XCTAssertEqual(rows.count, 4)
        XCTAssertEqual(rows[0], Exporter.columns)
        XCTAssertEqual(rows[2][6], "He said \"yes, really\",\nand left")
        guard case .table(let first, _) = try ExportPreview.make(document(3_000, options)) else { return XCTFail("no table") }
        XCTAssertEqual(first.count, 41)
        XCTAssertTrue(first.allSatisfy { $0.count == 8 })
    }

    /// The first message alone is more than the preview reads: its row is whole, and is shown.
    func testATablePreviewKeepsALongFirstMessage() throws {
        let long = String(repeating: "a", count: 300_000)
        let messages = [long, "short"].enumerated().map { ExportedMessage(time: 1_750_000_000 + Double($0), stamp: "", label: "Alex Rivera", text: $1, kind: "Message") }
        let record = ExportRecord(chat: "Alex Rivera", messages: messages, sides: Sides(labels: ["alex rivera": 2], names: ["Alex Rivera"]), attachments: [:], unread: 0, capped: 0)
        var options = ExportOptions()
        options.format = .csv
        guard case .table(let rows, let count) = try ExportPreview.make(ExportDocument(record, options: options)) else { return XCTFail("no table") }
        XCTAssertEqual(count, 2)
        XCTAssertEqual(rows.count, 2, "the headings and the first message")
        XCTAssertTrue(rows.last?.count == 8 && rows.last?[6] == long)
    }

    /// A preview never takes the place of a finished file that is waiting to be shared.
    func testAPreviewLeavesTheFinishedFileAlone() throws {
        for format in [ExportOptions.Format.text, .html, .json] {
            var options = ExportOptions()
            options.format = format
            let document = document(2_500, options), made = try Exporter.file(document).url
            defer { try? FileManager.default.removeItem(at: made) }
            let before = try Data(contentsOf: made)
            switch try ExportPreview.make(document) {
            case .web(let page, let isCut):
                XCTAssertEqual(format, .html)
                XCTAssertTrue(isCut && page.hasSuffix("</main>\n</body>\n</html>\n"))
            case .text(let text, let isCut):
                XCTAssertTrue(isCut)
                XCTAssertTrue(String(decoding: before, as: UTF8.self).hasPrefix(text))
            default: XCTFail("another kind")
            }
            XCTAssertEqual(try Data(contentsOf: made), before)
            XCTAssertFalse(try FileManager.default.contentsOfDirectory(atPath: TemporaryFiles.messages.path).contains { $0.hasPrefix("preview") })
        }
    }

    // MARK: Storage

    func testStorageIsCountedByKind() throws {
        let folder = URL.temporaryDirectory.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        defer { try? FileManager.default.removeItem(at: folder) }
        let export = folder.appending(path: "export"), notes = folder.appending(path: "notes"), exhibits = folder.appending(path: "exhibits.json")
        try FileManager.default.createDirectory(at: export.appending(path: "attachments"), withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: notes, withIntermediateDirectories: true)
        for (url, bytes) in [(export.appending(path: "messages.jsonl"), 100), (export.appending(path: "attachments/a.jpg"), 2_000), (notes.appending(path: "notes.jsonl"), 30), (exhibits, 4)] {
            try Data(count: bytes).write(to: url)
        }
        let use = StorageUse.measure(export: export, notes: notes, exhibits: exhibits)
        XCTAssertEqual([use.messages, use.photos, use.notes, use.exhibits], [100, 2_000, 30, 4])
        XCTAssertEqual(StorageUse.measure(export: folder.appending(path: "gone"), notes: folder.appending(path: "gone"), exhibits: folder.appending(path: "gone")).messages, 0)
        XCTAssertEqual(StorageUse.words(0), "Nothing")
    }
}
