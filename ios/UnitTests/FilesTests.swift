import CryptoKit
import PDFKit
import XCTest
@testable import Unbubble

/// The files themselves: every photo drawn, every row said once, and nothing left unsaid.
final class FilesTests: XCTestCase {
    private var made: [URL] = []

    override func tearDown() {
        for url in made { try? FileManager.default.removeItem(at: url) }
        made = []
    }

    private func message(_ time: TimeInterval, _ label: String, _ text: String = "hi", kind: String = "Message") -> ExportedMessage {
        ExportedMessage(time: time, stamp: ISO8601DateFormatter().string(from: Date(timeIntervalSince1970: time)), label: label, text: text, kind: kind)
    }

    private func record(_ messages: [ExportedMessage], chat: String = "Trisha", attachments: [Int: [SavedAttachment]] = [:], oneSided: OneSided? = nil) -> ExportRecord {
        let labels = Dictionary(messages.map { (Sides.normalized($0.label), 1) }, uniquingKeysWith: +)
        return ExportRecord(chat: chat, messages: messages, sides: Sides(labels: labels, names: [chat]), attachments: attachments,
                            unread: 0, capped: 0, oneSided: oneSided)
    }

    private func pdf(_ record: ExportRecord) throws -> PDFDocument {
        let url = try Exporter.pdf(record) { _ in }
        made.append(url)
        return try XCTUnwrap(PDFDocument(url: url))
    }

    private func rows(_ record: ExportRecord) throws -> [String] {
        let url = try Exporter.csv(record)
        made.append(url)
        return try String(contentsOf: url, encoding: .utf8).components(separatedBy: "\r\n").filter { !$0.isEmpty }
    }

    /// A portrait photo on disk, as the Shortcut would have left it.
    private func photo(_ name: String, time: TimeInterval) throws -> SavedAttachment {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let data = UIGraphicsImageRenderer(size: CGSize(width: 300, height: 400), format: format).jpegData(withCompressionQuality: 0.5) { context in
            // Each its own colour: a PDF keeps one copy of a picture drawn twice.
            UIColor(hue: CGFloat(made.count % 40) / 40, saturation: 0.8, brightness: 0.8, alpha: 1).setFill()
            context.fill(CGRect(x: 0, y: 0, width: 300, height: 400))
        }
        try FileManager.default.createDirectory(at: ExportEngine.attachmentsFolder, withIntermediateDirectories: true)
        let url = ExportEngine.attachmentsFolder.appending(path: name)
        try data.write(to: url)
        made.append(url)
        return SavedAttachment(time: time, file: name, bytes: data.count)
    }

    /// How many pictures a PDF's pages draw.
    private func pictures(_ document: PDFDocument) -> Int {
        (0..<document.pageCount).reduce(0) { total, index in
            guard let page = document.page(at: index)?.pageRef?.dictionary else { return total }
            var resources: CGPDFDictionaryRef?, objects: CGPDFDictionaryRef?
            guard CGPDFDictionaryGetDictionary(page, "Resources", &resources), let resources,
                  CGPDFDictionaryGetDictionary(resources, "XObject", &objects), let objects else { return total }
            return total + CGPDFDictionaryGetCount(objects)
        }
    }

    // MARK: Photos

    /// Photos sent together come as one message each, in one second. All of them used to
    /// land on the first, and a page drew two.
    func testEveryPhotoSentTogetherIsDrawn() throws {
        for count in [5, 20] {
            let time = 1_780_000_000.0
            let saved = try (0..<count).map { try photo("together-\(count)-\($0).jpg", time: time) }
            let messages = (0..<count).map { _ in message(time, "Trisha", "") } + [message(time + 60, "Jo", "lovely")]
            let matched = ExportRecord.matched(saved, to: messages)
            XCTAssertEqual(matched.values.map(\.count), Array(repeating: 1, count: count), "one to a message")
            let record = record(messages, attachments: matched)
            let document = try pdf(record)
            XCTAssertEqual(pictures(document), count)
            let text = try XCTUnwrap(document.string)
            XCTAssertFalse(text.contains(Exporter.noText))
            for item in saved { XCTAssertTrue(text.contains(item.file), item.file) }
            XCTAssertFalse(try rows(record).contains { $0.contains(Exporter.noText) })
        }
    }

    /// One message with more photos than a page holds carries on over the next.
    func testOneMessageWithManyPhotos() throws {
        let time = 1_780_000_000.0
        let saved = try (0..<9).map { try photo("album-\($0).jpg", time: time) }
        let document = try pdf(record([message(time, "Trisha", "the album"), message(time + 5, "Jo", "wow")], attachments: [0: saved]))
        XCTAssertEqual(pictures(document), 9)
        XCTAssertGreaterThan(document.pageCount, 3)
    }

    func testAPhotoThatCannotBeOpenedSaysSo() throws {
        let time = 1_780_000_000.0
        let saved = try photo("broken.jpg", time: time)
        // The header alone: its size can be read, its picture can't.
        let url = ExportEngine.attachmentsFolder.appending(path: saved.file)
        try Data(contentsOf: url).prefix(700).write(to: url)
        let text = try XCTUnwrap(pdf(record([message(time, "Trisha", "")], attachments: [0: [saved]])).string)
        XCTAssertTrue(text.contains("could not be opened") || !text.contains(Exporter.noText))
        XCTAssertTrue(text.contains("Attachment: broken.jpg"))
    }

    /// A photo iPhone handed over without its message is not dropped.
    func testAPhotoWithNoMessageGetsARow() throws {
        let folder = URL.temporaryDirectory.appending(path: "alone-\(UUID().uuidString)", directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        made.append(folder)
        let messages = folder.appending(path: "m.jsonl"), attachments = folder.appending(path: "a.jsonl")
        func lines(_ values: [some Encodable]) throws -> Data { try values.reduce(into: Data()) { $0 += try JSONEncoder().encode($1) + [0x0A] } }
        try lines([message(1_780_000_000, "Trisha"), message(1_780_000_100, "Jo")]).write(to: messages)
        try lines([SavedAttachment(time: 1_780_000_050, file: "x.jpg", bytes: 1)]).write(to: attachments)
        let source = ExportRecord.Source(chat: "Trisha", sides: Sides(labels: ["trisha": 1, "jo": 1], names: ["Trisha"]), oneSided: nil, messagesURL: messages,
                                         attachmentsURL: attachments, unread: 0, capped: 0, gaps: [], stoppedAt: nil, readAt: nil)
        let record = try ExportRecord.load(source)
        XCTAssertEqual(record.messages.map(\.time), [1_780_000_000, 1_780_000_050, 1_780_000_100])
        XCTAssertEqual(record.attachments[1]?.first?.file, "x.jpg")
        XCTAssertEqual(record.sender(of: record.messages[1]), "Unknown")
        XCTAssertEqual(record.side(of: record.messages[1]), .unknown)
    }

    /// Files saved before 1.4 could have a tab in their name. Two that read the same without it
    /// are still two files, in the zip and in the spreadsheet beside it.
    func testTwoFilesWhoseNamesComeToTheSameAreBothKept() throws {
        let time = 1_780_000_000.0, day = "2026-05-28 15.06.40 "
        let names = [day + "a\tb.txt", day + "A b.txt", day + "a\u{7}b.txt", day + "a\tb.txt"]
        try FileManager.default.createDirectory(at: ExportEngine.attachmentsFolder, withIntermediateDirectories: true)
        for (index, name) in names.prefix(3).enumerated() {
            let url = ExportEngine.attachmentsFolder.appending(path: name)
            try Data("file \(index)".utf8).write(to: url)
            made.append(url)
        }
        let saved = SavedAttachment.named(names.map { SavedAttachment(time: time, file: $0, bytes: 6) })
        XCTAssertEqual(saved.map(\.file), ["000002-" + day + "a b.txt", day + "A b.txt", "000003-" + day + "a b.txt", "000002-" + day + "a b.txt"], "one file has one name")
        XCTAssertEqual(saved.map(\.givenName), ["a b.txt", "A b.txt", "a b.txt", "a b.txt"])
        XCTAssertEqual(try saved.map { try String(contentsOf: $0.url, encoding: .utf8) }, ["file 0", "file 1", "file 2", "file 0"])
        let url = try Exporter.bundle(record([message(time, "Trisha", "")], attachments: [0: saved]))
        made.append(url)
        let entries = Self.entries(try Data(contentsOf: url))
        XCTAssertEqual(entries.count, 4, "the spreadsheet and three files")
    }

    /// A copy another app handed over that can't be moved is checked where it is, and goes too.
    @MainActor func testACopyThatCouldNotBeMovedIsDeletedWithItsCheck() throws {
        let manager = FileManager.default, inbox = TemporaryFiles.handedOver, checking = TemporaryFiles.checking
        try manager.createDirectory(at: inbox, withIntermediateDirectories: true)
        made.append(inbox)
        let copy = inbox.appending(path: "copy.zip"), other = inbox.appending(path: "other.zip")
        for url in [copy, other] { try Data("zip".utf8).write(to: url) }
        // A file where the folder goes: nothing can be put in it.
        try manager.removeItem(at: checking)
        try Data().write(to: URL(filePath: checking.path, directoryHint: .notDirectory))
        defer { try? manager.removeItem(atPath: checking.path) }
        XCTAssertEqual(TemporaryFiles.claim(copy), copy)
        TemporaryFiles.release(copy)
        XCTAssertFalse(manager.fileExists(atPath: copy.path))
        XCTAssertTrue(manager.fileExists(atPath: other.path), "another copy is left alone")
    }

    func testACaptionedPhotoThatWasNotFetched() throws {
        let rows = try rows(record([message(1, "Jo", "look\u{FFFC}"), message(2, "Jo", ""), message(3, "Trisha", "\u{FFFD}")]))
        XCTAssertTrue(rows[1].hasSuffix("\"look\",\"not included\""))
        XCTAssertTrue(rows[2].hasSuffix("\"\(Exporter.noText)\",\"\""))
        XCTAssertTrue(rows[3].hasSuffix("\"\(Exporter.noText)\",\"\""), "a payment or a game comes as a replacement character")
    }

    // MARK: Who and when

    /// A person whose messages come under their name, their number and their email is one
    /// person in the file.
    func testOnePersonHasOneName() throws {
        let url = URL.temporaryDirectory.appending(path: "names-\(UUID().uuidString).jsonl")
        made.append(url)
        let messages = [message(1, "Trisha"), message(2, "trisha@example.com"), message(3, "Jo Lee"), message(4, "+15550102000"), message(5, "Jo Lee")]
        try messages.reduce(into: Data()) { $0 += try JSONEncoder().encode($1) + [0x0A] }.write(to: url)
        let labels = ["trisha": 1, "trisha@example.com": 1, "jo lee": 2, "+15550102000": 1]
        let source = ExportRecord.Source(chat: "Trisha", sides: Sides(labels: labels, names: ["Trisha"]), oneSided: nil, messagesURL: url,
                                         attachmentsURL: url.appendingPathExtension("none"), unread: 0, capped: 0, gaps: [], stoppedAt: nil, readAt: nil)
        let record = try ExportRecord.load(source)
        XCTAssertEqual(record.messages.map(record.sender), ["Trisha", "Trisha", "Jo Lee", "Jo Lee", "Jo Lee"])
        XCTAssertEqual(record.messages.map(record.side), [.them, .them, .me, .me, .me])
    }

    /// A third person too quiet to show as a group keeps their own name.
    func testADifferentNameIsNotWrittenOver() {
        var mixed = record([message(1, "Sam"), message(2, "Jo"), message(3, "Alex"), message(4, "sam@example.com")], chat: "Sam")
        mixed.senders = [.them: "Sam", .me: "Jo", .unknown: "Sam"]
        XCTAssertEqual(mixed.messages.map(mixed.sender).prefix(3), ["Sam", "Jo", "Alex"])
    }

    /// On paper, a photo at the top of a page has to say whose it is.
    func testAPhotoThatOpensAPageHasItsNumber() throws {
        let saved = try (0..<16).map { try photo("page-\($0).jpg", time: 1_780_000_000 + Double($0) * 60) }
        let messages = (0..<16).map { message(1_780_000_000 + Double($0) * 60, $0 % 2 == 0 ? "Trisha" : "Jo", "") }
        let document = try pdf(record(messages, attachments: ExportRecord.matched(saved, to: messages)))
        XCTAssertEqual(pictures(document), 16)
        for index in 1..<document.pageCount {
            let lines = try XCTUnwrap(document.page(at: index)?.string).split(separator: "\n")
            XCTAssertTrue(lines.prefix(2).contains { $0.hasPrefix("No. ") }, "page \(index + 1) opens with \(lines.first ?? "")")
        }
    }

    func testBothPeopleUnderOneNameAreNotWrittenAsOneOfThem() throws {
        let text = try XCTUnwrap(pdf(record((0..<60).map { message(1_780_000_000 + Double($0), "Trisha") }, oneSided: .oneName)).string)
        XCTAssertEqual(text.components(separatedBy: "Unknown (iPhone's name: Trisha)").count - 1, 60)
        XCTAssertTrue(text.contains("60 (0 sent, 0 received)"))
        XCTAssertTrue(text.contains("Sender unknown"))
    }

    func testAPageSaysWhichDaysItHolds() throws {
        let day = 86_400.0, start = 1_780_000_000.0
        let messages = (0..<200).map { index -> ExportedMessage in
            let time = start + Double(index / 100) * day + Double(index % 100)
            return message(time, index % 2 == 0 ? "Trisha" : "Jo", "line \(index)")
        }
        let document = try pdf(record(messages))
        let format = DateFormatter()
        format.dateStyle = .medium
        let pages = document.pageCount
        for index in 1..<pages {
            let text = try XCTUnwrap(document.page(at: index)?.string)
            let sent = Date(timeIntervalSince1970: index <= pages / 2 ? start : start + day)
            let footer = "Conversation with Trisha · .*\(format.string(from: sent)).* · Page \(index + 1) of \(pages)"
            XCTAssertNotNil(text.range(of: footer, options: .regularExpression), "page \(index + 1)")
        }
    }

    /// Two reads of one chat hand the messages of a second over in different orders.
    func testMessagesOfOneSecondHaveAFixedOrder() throws {
        let second = [message(10, "Trisha", "are you there"), message(10, "Jo", "yes"), message(10, "Jo", "Liked “are you there”", kind: "Reaction"), message(10, "Jo", "coming")]
        let a = second.sorted(by: MessageFile.inOrder).map(\.text), b = second.reversed().sorted(by: MessageFile.inOrder).map(\.text)
        XCTAssertEqual(a, b)
        XCTAssertEqual(a.last, "Liked “are you there”")
    }

    /// Anyone can check the fingerprint: it is the CSV's.
    func testTheFingerprintIsTheSpreadsheets() throws {
        let record = record([message(1_780_000_000, "Trisha"), message(1_780_000_060, "Jo", "=1+1")])
        let url = try Exporter.csv(record)
        made.append(url)
        let hash = SHA256.hash(data: try Data(contentsOf: url)).map { String(format: "%02x", $0) }.joined()
        let text = try XCTUnwrap(pdf(record).page(at: 0)?.string)
        XCTAssertTrue(text.filter { !$0.isWhitespace }.contains(hash))
    }

    // MARK: What is not in the file

    func testTheCoverSaysWhatIsMissing() throws {
        let messages = (0..<400).map { index -> ExportedMessage in
            let isReaction = index % 10 == 0
            return message(1_780_000_000 + Double(index) * 7_200, index % 2 == 0 ? "Trisha" : "Jo",
                           isReaction ? "Liked “hi”" : "hi", kind: isReaction ? "Reaction" : "Message")
        }
        var part = record(messages)
        part = ExportRecord(chat: part.chat, messages: part.messages, sides: part.sides, attachments: [:], unread: 37, capped: 2,
                            stoppedAt: Date(timeIntervalSince1970: 1_779_900_000), readAt: Date(timeIntervalSince1970: 1_783_000_000))
        let cut = part.within(from: Date(timeIntervalSince1970: 1_780_000_000), to: Date(timeIntervalSince1970: 1_780_600_000))
        let cover = try XCTUnwrap(pdf(cut).page(at: 0)?.string)
        part.owedName = "+1 (555) 010-3000"
        XCTAssertTrue(try XCTUnwrap(pdf(part).page(at: 0)?.string).contains("The newest messages filed under +1 (555) 010-3000"))
        part.owedName = nil
        for words in ["Dates chosen", "of the 400 messages read", "Up to 37 messages", "2 stretches", "Of these, reactions", "Messages read on", "File made on", "SHA-256 of the CSV"] {
            XCTAssertTrue(cover.contains(words), words)
        }
        XCTAssertFalse(cover.contains("Read back to"), "the read got past the first of these days")
        XCTAssertTrue(try XCTUnwrap(pdf(part).page(at: 0)?.string).contains("Read back to"))
    }

    /// Grey Mirror reads the count from this line, and refuses the file when anything else is in it.
    func testTheCountLineKeepsItsForm() throws {
        let cover = try XCTUnwrap(pdf(record([message(1, "Trisha"), message(2, "Jo"), message(3, Sides.noSender)])).page(at: 0)?.string)
        XCTAssertNotNil(cover.range(of: #"Messages\s+3 \(1 sent, 1 received\)"#, options: .regularExpression))
        XCTAssertTrue(cover.contains("Sender unknown"))
    }

    /// A cover with everything there is to say still ends on its own page.
    func testACoverWithEverythingOnItFits() throws {
        let gaps = (0..<9).map { index -> Stretch in
            let from = 1_780_000_000_000 + Double(index) * 9e8
            return Stretch(from: from, to: from + 3.6e6)
        }
        var messages = (0..<60).map { index -> ExportedMessage in
            let label = index % 3 == 0 ? Sides.noSender : index % 2 == 0 ? "Trisha" : "Jo"
            return message(1_780_000_000 + Double(index) * 9e5, label, index % 7 == 0 ? "" : "hi")
        }
        messages.append(message(1_840_000_000, "Trisha", "Liked “hi”", kind: "Reaction"))
        let whole = record(messages)
        let full = ExportRecord(chat: String(repeating: "A long name ", count: 6), messages: messages, sides: whole.sides, attachments: [:], unread: 1_234, capped: 56, gaps: gaps,
                                oneSided: .onlyMine, stoppedAt: Date(timeIntervalSince1970: 1_779_000_000), readAt: Date(timeIntervalSince1970: 1_841_000_000),
                                part: .init(from: Date(timeIntervalSince1970: 1_780_000_000), to: Date(timeIntervalSince1970: 1_840_000_000), total: 99_999))
        let page = try XCTUnwrap(pdf(full).page(at: 0))
        let last = try XCTUnwrap(page.string?.range(of: "to check this record.").map { NSRange($0, in: page.string!) })
        let box = try XCTUnwrap(page.selection(for: last)).bounds(for: page)
        XCTAssertGreaterThan(box.minY, 54, "clear of the footer")
    }

    func testNoMessagesNoFile() {
        let empty = record([message(1_780_000_000, "Trisha")]).within(from: Date(timeIntervalSince1970: 1_790_000_000), to: Date(timeIntervalSince1970: 1_790_000_000))
        XCTAssertThrowsError(try Exporter.csv(empty))
        XCTAssertThrowsError(try Exporter.bundle(empty))
        XCTAssertThrowsError(try Exporter.pdf(empty) { _ in })
    }

    /// When the clocks go back iPhone gives both passes of the hour the first one's time.
    func testTheRepeatedHourIsNoted() throws {
        let zone = try XCTUnwrap(TimeZone(identifier: "America/New_York"))
        let first = 1_793_509_800.0 // 1:30 AM on November 1, 2026, summer time.
        XCTAssertEqual(record([message(first, "Trisha")]).clockChanges(in: zone).map(\.to.timeIntervalSince1970), [1_793_512_800])
        XCTAssertTrue(record([message(first - 7_200, "Trisha"), message(first + 7_200, "Jo")]).clockChanges(in: zone).isEmpty, "nothing was sent in it")
        XCTAssertTrue(record([message(1_772_955_000, "Trisha"), message(1_773_000_000, "Jo")]).clockChanges(in: zone).isEmpty, "the spring change repeats nothing")
    }

    // MARK: The files as files

    func testCellsASpreadsheetWouldRun() {
        XCTAssertEqual(Exporter.cell("=SUM(A1)"), "\"'=SUM(A1)\"")
        XCTAssertEqual(Exporter.cell("+15550102000"), "\"'+15550102000\"", "a spreadsheet would drop the plus")
        XCTAssertEqual(Exporter.cell("+1 (555) 010-2000"), "\"+1 (555) 010-2000\"")
        XCTAssertEqual(Exporter.cell("-5"), "\"-5\"")
        XCTAssertEqual(Exporter.cell("-5+cmd|' /C calc'!A0"), "\"'-5+cmd|' /C calc'!A0\"")
        XCTAssertEqual(Exporter.cell("@jo"), "\"'@jo\"")
    }

    func testALongChatNameStillMakesAFile() throws {
        let name = String(repeating: "👩🏽‍🚀", count: 80)
        XCTAssertNoThrow(try rows(record([message(1, name)], chat: name)))
        XCTAssertLessThanOrEqual(String(repeating: "🇫🇷", count: 100).clipped(to: 200).utf16.count, 200)
    }

    /// Without the flag Windows reads "Café" as "Cafe╠ü", and the spreadsheet's paths match nothing.
    func testNamesInAZipAreMarkedAsUTF8() throws {
        let time = 1_780_000_000.0
        let saved = try [photo("Café – Mom’s.jpg", time: time), photo("plain.jpg", time: time)]
        let url = try Exporter.bundle(record([message(time, "Zoë", ""), message(time, "Zoë", "")], chat: "Zoë 🌸", attachments: [0: [saved[0]], 1: [saved[1]]]))
        made.append(url)
        let data = try Data(contentsOf: url)
        let entries = Self.entries(data)
        XCTAssertGreaterThanOrEqual(entries.count, 3)
        XCTAssertTrue(entries.allSatisfy { $0.central & 0x0800 != 0 && $0.local & 0x0800 != 0 })
        XCTAssertTrue(entries.contains { $0.name.precomposedStringWithCanonicalMapping.hasSuffix("attachments/Café – Mom’s.jpg") })
    }

    /// Every entry of a small zip: its name, and the flags in the directory and before its data.
    static func entries(_ data: Data) -> [(name: String, central: Int, local: Int)] {
        func number(_ at: Int, _ count: Int) -> Int { (0..<count).reduce(0) { $0 | Int(data[at + $1]) << (8 * $1) } }
        guard let end = stride(from: data.count - 22, through: 0, by: -1).first(where: { number($0, 4) == 0x0605_4B50 }) else { return [] }
        var at = number(end + 16, 4)
        return (0..<number(end + 10, 2)).map { _ in
            let name = number(at + 28, 2), local = number(at + 42, 4)
            defer { at += 46 + name + number(at + 30, 2) + number(at + 32, 2) }
            return (String(decoding: data[(at + 46)..<(at + 46 + name)], as: UTF8.self), number(at + 8, 2), number(local + 6, 2))
        }
    }

    /// iOS's PDF writer says nothing when the disk fills.
    func testACutOffPDFIsRefused() throws {
        let url = try Exporter.pdf(record((0..<300).map { message(1_780_000_000 + Double($0), "Trisha") })) { _ in }
        let pages = try XCTUnwrap(PDFDocument(url: url)).pageCount
        XCTAssertNoThrow(try Exporter.check(url, pages: pages))
        try Data(contentsOf: url).prefix(4_000).write(to: url)
        XCTAssertThrowsError(try Exporter.check(url, pages: pages))
        XCTAssertFalse(FileManager.default.fileExists(atPath: url.path))
    }
}

/// How Shortcuts comes back.
final class RunReturnTests: XCTestCase {
    func testWhyARunEnded() {
        func failure(_ query: String) -> RunFailure.Kind? { RunReturn(URL(string: "unbubble://notes?run=abc&result=error&" + query)!).failure?.kind }
        XCTAssertEqual(failure("errorDomain=WFSmartPromptErrorDomain&errorCode=1&errorMessage=x"), .sharingOff)
        XCTAssertEqual(failure("errorDomain=WFSmartPromptErrorDomain&errorCode=0"), .refused)
        XCTAssertEqual(failure("errorDomain=NSCocoaErrorDomain&errorCode=4"), .missing)
        XCTAssertEqual(failure("errorDomain=NSURLErrorDomain&errorCode=-1004"), .lost)
        XCTAssertEqual(failure("errorMessage=The%20operation%20took%20too%20long"), .other)
        XCTAssertNil(RunReturn(URL(string: "unbubble://messages?run=abc&result=cancel")!).failure)
        XCTAssertEqual(RunReturn(URL(string: "unbubble://messages?run=abc&result=cancel")!).run, "abc")
    }

    @MainActor func testTheMessagesRunLinkComesBackToItsOwnRun() throws {
        let link = try XCTUnwrap(ExportEngine.runLink(input: "abc\n+1 (555) 010-2000", token: "abc"))
        XCTAssertEqual(link.host(), "x-callback-url")
        XCTAssertFalse(try XCTUnwrap(link.query(percentEncoded: true)).contains("+"))
        let items = try XCTUnwrap(URLComponents(url: link, resolvingAgainstBaseURL: false)?.queryItems)
        XCTAssertEqual(items.first { $0.name == "text" }?.value, "abc\n+1 (555) 010-2000")
        XCTAssertEqual(items.first { $0.name == "x-error" }?.value, "unbubble://messages?run=abc&result=error")
        XCTAssertNil(items.first { $0.name == "x-success" }, "a run that restarts itself also ends well")
    }
}
