import CryptoKit
import PDFKit
import XCTest
@testable import Unbubble

/// Every kind of file made from one record: the two PDF layouts, volumes, text, JSON and the web page.
final class RecordFilesTests: XCTestCase {
    private let start = 1_780_000_000.0
    private var folder: URL!
    private var saved: [String] = []

    override func setUpWithError() throws {
        folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: ExportEngine.attachmentsFolder, withIntermediateDirectories: true)
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: folder)
        for name in saved { try? FileManager.default.removeItem(at: ExportEngine.attachmentsFolder.appending(path: name)) }
        saved = []
    }

    private func message(_ index: Int, _ label: String, _ text: String, kind: String = "Unspecified", every step: Double = 3_600) -> ExportedMessage {
        let time = start + Double(index) * step
        return ExportedMessage(time: time, stamp: ISO8601DateFormatter().string(from: Date(timeIntervalSince1970: time)), label: label, text: text, kind: kind)
    }

    private func chat(_ texts: [String], every step: Double = 3_600, attachments: [Int: [SavedAttachment]] = [:]) -> ExportRecord {
        let messages = texts.enumerated().map { message($0, $0 % 2 == 0 ? "Trisha" : "Jo", $1, every: step) }
        let labels = Dictionary(messages.map { (Sides.normalized($0.label), 1) }, uniquingKeysWith: +)
        return ExportRecord(chat: "Trisha", messages: messages, sides: Sides(labels: labels, names: ["Trisha"]), attachments: attachments,
                            unread: 0, capped: 0, readAt: Date(timeIntervalSince1970: 1_796_000_000))
    }

    /// A made-up photo, a plain square of one colour.
    private func photo(_ side: CGFloat = 60) throws -> SavedAttachment {
        let name = "test-\(UUID().uuidString).jpg"
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let image = UIGraphicsImageRenderer(size: CGSize(width: side, height: side), format: format).image { UIColor.systemRed.setFill(); $0.fill(CGRect(x: 0, y: 0, width: side, height: side)) }
        let data = try XCTUnwrap(image.jpegData(compressionQuality: 0.8))
        try data.write(to: ExportEngine.attachmentsFolder.appending(path: name))
        saved.append(name)
        return SavedAttachment(time: start, file: name, bytes: data.count)
    }

    private func options(_ change: (inout ExportOptions) -> Void) -> ExportOptions {
        var options = ExportOptions()
        change(&options)
        return options
    }

    private func pdf(_ record: ExportRecord, _ change: (inout ExportOptions) -> Void = { _ in }) throws -> PDFDocument {
        let url = try Exporter.pdf(ExportDocument(record, options: options(change))) { _ in }
        defer { try? FileManager.default.removeItem(at: url) }
        return try XCTUnwrap(PDFDocument(data: Data(contentsOf: url)), url.lastPathComponent)
    }

    private func words(_ url: URL) throws -> String {
        defer { try? FileManager.default.removeItem(at: url) }
        return try String(contentsOf: url, encoding: .utf8)
    }

    private func text(_ document: PDFDocument) -> String { (0..<document.pageCount).compactMap { document.page(at: $0)?.string }.joined(separator: "\n") }
    private func outline(_ document: PDFDocument) -> [(String, Int)] {
        guard let root = document.outlineRoot else { return [] }
        return (0..<root.numberOfChildren).compactMap { root.child(at: $0) }.map { ($0.label ?? "", $0.destination?.page.map(document.index(for:)) ?? -1) }
    }

    // MARK: PDF

    func testPaperIsTheRegionsUntilOneIsPicked() {
        for (region, paper) in [("US", ExportOptions.Paper.letter), ("CA", .letter), ("MX", .letter), ("DE", .a4), ("GB", .a4), ("JP", .a4)] {
            XCTAssertEqual(ExportOptions.first(in: Locale.Region(region)).paper, paper, region)
        }
    }

    func testEveryPaperLayoutAndSizeHoldsEveryMessage() throws {
        let long = (1...900).map { "word\($0)" }.joined(separator: " ")
        let record = chat(["hello there", long, "goodbye", "ok"])
        for layout in ExportOptions.Layout.allCases {
            for paper in ExportOptions.Paper.allCases {
                for size in ExportOptions.TextSize.allCases {
                    let made = try pdf(record) { $0.layout = layout; $0.paper = paper; $0.textSize = size; $0.ink = size == .small ? .blackAndWhite : .color }
                    let all = text(made).split(whereSeparator: \.isWhitespace).map(String.init), name = "\(layout) \(paper) \(size)"
                    XCTAssertEqual(made.page(at: 0)?.bounds(for: .mediaBox).size, paper.size, name)
                    XCTAssertEqual(all.filter { $0.hasPrefix("word") }, (1...900).map { "word\($0)" }, "\(name): nothing lost, doubled or out of order where a message is cut")
                    XCTAssertTrue(all.contains("goodbye"), name)
                    XCTAssertTrue(text(made).contains("No. 4 ·"), name)
                }
            }
        }
    }

    func testEveryScriptCanBeFound() throws {
        let phrases = ["مرحبا كيف حالك", "سلام دوستان", "שלום עולם", "สวัสดี", "नमस्ते", "வணக்கம்", "好的，明天见", "こんにちは", "안녕하세요", "tiếng Việt", "👍"]
        for layout in ExportOptions.Layout.allCases {
            let made = try pdf(chat(phrases)) { $0.layout = layout }
            for phrase in phrases { XCTAssertFalse(made.findString(phrase, withOptions: []).isEmpty, "\(layout) \(phrase)") }
        }
    }

    func testAddressesAreLinksAndNothingElseIs() throws {
        let record = chat(["see https://example.com/a?b=1 now", "jo@example.com", "file:///etc/hosts tel:5550102000 javascript:alert(1)"])
        for layout in ExportOptions.Layout.allCases {
            let made = try pdf(record) { $0.layout = layout }
            let links = (0..<made.pageCount).flatMap { made.page(at: $0)?.annotations ?? [] }.compactMap { $0.url?.absoluteString }
            XCTAssertEqual(Set(links), ["https://example.com/a?b=1", "mailto:jo@example.com"], "\(layout)")
        }
        let none = try pdf(record) { $0.links = false }
        XCTAssertTrue((0..<none.pageCount).allSatisfy { none.page(at: $0)?.annotations.isEmpty != false })
    }

    func testTheOutlineGoesByMonth() throws {
        let made = try pdf(chat(Array(repeating: "hi", count: 80), every: 86_400)) { $0.timeZone = "UTC" }
        let entries = outline(made)
        XCTAssertEqual(entries.map(\.0), ["Message record", "May 2026", "June 2026", "July 2026", "August 2026"])
        for (title, page) in entries.dropFirst() { XCTAssertTrue(try XCTUnwrap(made.page(at: page)?.string).contains(String(title.split(separator: " ")[0])), title) }
    }

    func testPhotosAtTheEndNameTheirMessage() throws {
        let made = try pdf(chat(["one", "two", "three"], attachments: [1: [photo(), photo(90)]])) { $0.attachments = .appendix }
        let last = try XCTUnwrap(made.page(at: made.pageCount - 1)?.string)
        XCTAssertTrue(last.contains("Photo 1 · No. 2") && last.contains("Photo 2 · No. 2"), last)
        XCTAssertTrue(text(made).contains("(Photo 1, page \(made.pageCount))"))
        XCTAssertEqual(outline(made).last?.0, "Photos")
    }

    func testAPhotoThatIsGoneIsStillNamed() throws {
        let gone = SavedAttachment(time: start, file: "gone.jpg", bytes: 1)
        for place in [ExportOptions.Attachments.shown, .appendix] {
            XCTAssertTrue(try text(pdf(chat(["one"], attachments: [0: [gone]])) { $0.attachments = place }).contains("gone.jpg"))
        }
    }

    func testCaseLabelsAndTheLastPage() throws {
        let made = try pdf(chat(Array(repeating: "hi", count: 60))) {
            ($0.caseName, $0.caseNumber, $0.exhibit, $0.exporter) = ("Smith v. Smith", "24-CV-1", "B", "Jo Lee")
            $0.header = [.caseName, .exhibit]
            $0.footer = [.page, .documentID]
            $0.bates = .init(prefix: "SMITH", start: 9)
            $0.people = [.contact, .messageCount]
            $0.closingPage = true
        }
        let cover = try XCTUnwrap(made.page(at: 0)?.string), last = try XCTUnwrap(made.page(at: made.pageCount - 1)?.string)
        for part in ["Prepared by", "Jo Lee", "24-CV-1", "None known", "\(deviceName)'s owner"] { XCTAssertTrue(cover.contains(part), part) }
        let hash = try Exporter.digest(ExportDocument(chat(Array(repeating: "hi", count: 60))))
        for index in 0..<made.pageCount {
            let page = try XCTUnwrap(made.page(at: index)?.string)
            for part in ["Smith v. Smith · Exhibit B", "Page \(index + 1) of \(made.pageCount)", "ID \(hash.prefix(12))", String(format: "SMITH%06d", 9 + index)] {
                XCTAssertTrue(page.contains(part), "page \(index + 1): \(part)")
            }
        }
        XCTAssertTrue(last.contains(hash), "the whole SHA-256 is on the last page, in one piece: \(last)")
        let labels = ["Checking this record", "Prepared by", "Messages", "Pages", "Document ID", "SHA-256 of the CSV", "How to check", "What it shows", "This PDF's own SHA-256"]
        let places = labels.compactMap { last.range(of: "\($0)\n")?.lowerBound }
        XCTAssertEqual(places.count, labels.count, last)
        XCTAssertEqual(places, places.sorted(), "read from top to bottom")
    }

    func testACrowdedFootKeepsWhatFindsThePage() throws {
        for size in ExportOptions.TextSize.allCases {
            let made = try pdf(chat(["one", "two"], every: 90_000)) {
                ($0.caseName, $0.caseNumber, $0.exhibit) = ("In the matter of the Estate of Montgomery-Featherstone", "2:24-cv-0193-ABC-XYZ (consolidated)", "B-12")
                $0.footer = ExportOptions.PageField.allCases
                $0.textSize = size
            }
            // The largest text takes two pages for the cover, and the messages come last.
            let count = made.pageCount, page = try XCTUnwrap(made.page(at: count - 1)?.string)
            for part in ["Exhibit B-12", " to ", "Page \(count) of \(count)", "ID "] { XCTAssertTrue(page.contains(part), "\(size) \(part): \(page)") }
        }
    }

    /// A long record comes in files, and every number goes on from one to the next.
    func testVolumesGoOnFromEachOther() throws {
        let document = ExportDocument(chat(Array(repeating: "hi", count: 900)), options: options { $0.pagesPerVolume = 20; $0.bates = .init(prefix: "V", start: 1) })
        let pdf = TranscriptPDF(document), at = folder!
        let made = try pdf.write(progress: { _ in }) { _, volume in at.appending(path: "\(volume).pdf") }
        XCTAssertGreaterThan(made.files.count, 1)
        XCTAssertEqual(made.pages.volumes.first?.lowerBound, 0)
        XCTAssertEqual(made.pages.volumes.last?.upperBound, made.pages.count)
        XCTAssertTrue(zip(made.pages.volumes, made.pages.volumes.dropFirst()).allSatisfy { $0.upperBound == $1.lowerBound })
        var numbers: [Int] = [], page = 0
        for (volume, url) in made.files.enumerated() {
            let file = try XCTUnwrap(PDFDocument(url: url))
            XCTAssertLessThanOrEqual(file.pageCount, 20)
            XCTAssertEqual(file.pageCount, made.pages.volumes[volume].count)
            for index in 0..<file.pageCount {
                page += 1
                let string = try XCTUnwrap(file.page(at: index)?.string)
                XCTAssertTrue(string.contains("Volume \(volume + 1) of \(made.files.count) · Page \(page) of \(made.pages.count)"), string)
                XCTAssertTrue(string.contains(String(format: "V%06d", page)))
                numbers += string.matches(of: /No\. (\d+) · \d/).compactMap { Int($0.1) }
            }
        }
        XCTAssertEqual(numbers, Array(1...900))
    }

    func testAShortRecordIsOneFileWhateverTheVolumes() throws {
        let url = try Exporter.pdf(ExportDocument(chat(["hi"]), options: options { $0.pagesPerVolume = 500 })) { _ in }
        defer { try? FileManager.default.removeItem(at: url) }
        XCTAssertEqual(url.pathExtension, "pdf")
    }

    func testTheManifestHasEachFilesOwnHash() throws {
        let file = folder.appending(path: "a.pdf"), data = Data("made up".utf8)
        try data.write(to: file)
        let sheet = try Exporter.manifest(ExportDocument(chat(["hi"]), options: options { $0.exporter = "Jo Lee" }), [(file, "Pages 1 to 2")])
        let sum = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        XCTAssertTrue(sheet.contains("\n\(sum)  a.pdf\n"), "as shasum -c reads it")
        XCTAssertTrue(sheet.contains("Prepared by Jo Lee") && sheet.contains("7 bytes") && sheet.contains(ExportDocument.hashMeaning))
    }

    // MARK: Text, JSON, web page and Copy

    private let awkward = ["<script>alert(\"1\")</script> & 'x'", "one\r\ntwo", "No. 9 · 1:00:00 PM · Jo", "\u{0}\u{7}bell", "שלום 👍🏽", "https://example.com/?a=1&b=\"2\""]

    func testTextSetsWordsInFromTheEdge() throws {
        let all = try words(Exporter.text(ExportDocument(chat(awkward))))
        XCTAssertTrue(all.hasPrefix("Message record\nConversation with Trisha\n"))
        XCTAssertTrue(all.contains("Messages: 6 (3 sent, 3 received)"))
        XCTAssertTrue(all.contains("    one\n    two\n"))
        XCTAssertTrue(all.contains("\n    No. 9 · 1:00:00 PM · Jo\n"), "a message can't pass for the start of another")
        XCTAssertEqual(all.components(separatedBy: "\n").filter { $0.hasPrefix("No. ") }.count, 6)
    }

    func testJSONGivesBackEveryWord() throws {
        let url = try Exporter.json(ExportDocument(chat(awkward)))
        let made = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(words(url).utf8)) as? [String: Any])
        XCTAssertEqual(made["format"] as? String, "unbubble.messages")
        XCTAssertEqual(made["version"] as? Int, 1)
        let messages = try XCTUnwrap(made["messages"] as? [[String: Any]])
        XCTAssertEqual(messages.compactMap { $0["text"] as? String }, awkward)
        XCTAssertEqual(messages.compactMap { $0["number"] as? Int }, Array(1...6))
        XCTAssertEqual(messages.compactMap { $0["side"] as? String }, ["received", "sent", "received", "sent", "received", "sent"])
        XCTAssertEqual(messages.compactMap { $0["howKnown"] as? String }.first, "Contact match")
        XCTAssertEqual(made["csvSHA256"] as? String, try Exporter.digest(ExportDocument(chat(awkward))))
    }

    /// A message is never code, and the page asks the internet for nothing.
    func testTheWebPageIsClosed() throws {
        for layout in ExportOptions.Layout.allCases {
            let page = try words(Exporter.html(ExportDocument(chat(awkward, attachments: [1: [photo()]]), options: options { $0.layout = layout })))
            XCTAssertFalse(page.contains("<script"))
            XCTAssertTrue(page.contains("&lt;script&gt;alert(&quot;1&quot;)&lt;/script&gt; &amp; &#39;x&#39;"))
            XCTAssertTrue(page.contains("one\ntwo"), "one line break stays one")
            XCTAssertTrue(page.contains("default-src 'none'"))
            XCTAssertTrue(page.contains("src=\"data:image/jpeg;base64,"))
            for match in page.matches(of: /(?:src|href)="([^"]*)"/) {
                XCTAssertTrue(["#", "data:image/", "https://example.com/"].contains { match.1.hasPrefix($0) }, String(match.1.prefix(60)))
            }
            XCTAssertFalse(page.contains("<link") || page.contains("@import") || page.contains("url("))
            XCTAssertEqual(page.components(separatedBy: "<article").count - 1, 6)
        }
    }

    func testCopyTakesTheMessagesPicked() {
        let document = ExportDocument(chat(["one", "two", "three"]))
        XCTAssertEqual(Exporter.copied(document).components(separatedBy: "\n").count, 3)
        let picked = Exporter.copied(document, [2, 99, -1])
        XCTAssertTrue(picked.hasSuffix("] Trisha: three"), picked)
        XCTAssertFalse(picked.contains("\n"))
    }

    // MARK: What is said

    /// Nothing made here claims more than it can show.
    func testNoFileClaimsMoreThanItShows() throws {
        let change: (inout ExportOptions) -> Void = { $0.closingPage = true; $0.people = ExportOptions.PersonField.allCases }
        let document = ExportDocument(chat(["one", "two"]), options: options(change))
        let files = try [text(pdf(chat(["one", "two"]), change)), words(Exporter.text(document)), words(Exporter.json(document)), words(Exporter.html(document)),
                         Exporter.manifest(document, [])]
        for file in files {
            for claim in ["certified", "court-approved", "admissible", "tamper", "authentic", "verified", "proves"] {
                XCTAssertFalse(file.lowercased().contains(claim), claim)
            }
        }
        XCTAssertTrue(ExportDocument.hashMeaning.contains("does not show what was on the"))
    }
}
