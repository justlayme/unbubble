import XCTest
@testable import Unbubble

/// What a file says about itself: what is missing, whose doing that was, and how sure it is.
final class WhatIsSaidTests: XCTestCase {
    private let stamp = Exporter.fixed("yyyy-MM-dd'T'HH:mm:ssxxx", zone: TimeZone(identifier: "UTC"))

    private func message(_ time: TimeInterval, _ label: String = "Trisha", _ text: String = "hi", kind: String = "Unspecified") -> ExportedMessage {
        ExportedMessage(time: time, stamp: stamp.string(from: Date(timeIntervalSince1970: time)), label: label, text: text, kind: kind)
    }

    private func record(_ messages: [ExportedMessage]) -> ExportRecord {
        ExportRecord(chat: "Trisha", messages: messages, sides: Sides(labels: ["trisha": 1, "jo": 1], names: ["Trisha"]), attachments: [:], unread: 0, capped: 0,
                     readAt: Date(timeIntervalSince1970: 1_800_000_000))
    }

    private func options(_ change: (inout ExportOptions) -> Void) -> ExportOptions {
        var options = ExportOptions()
        change(&options)
        return options
    }

    private func fact(_ document: ExportDocument, _ label: String) -> String? { document.facts(fingerprint: "").first { $0.label == label }?.value }

    private func json(_ document: ExportDocument) throws -> [String: Any] {
        let url = try Exporter.json(document)
        defer { try? FileManager.default.removeItem(at: url) }
        return try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
    }

    // MARK: The night the clocks go back

    /// It is the phone's clock that repeats an hour. A file in UTC has the same wrong times.
    func testTheClockChangeIsThePhonesOwn() throws {
        // 1:30 in the morning in New York, on November 1, 2026, the first of two.
        let first = 1_793_511_000.0
        var record = record([message(first), message(first + 90_000, "Jo")])
        record.phoneZones = [try XCTUnwrap(TimeZone(identifier: "America/New_York"))]
        for zone in ["UTC", "America/Phoenix", "America/Los_Angeles"] {
            let document = ExportDocument(record, options: options { $0.timeZone = zone; $0.clock = .twentyFour })
            let said = try XCTUnwrap(fact(document, "Clocks went back"), zone)
            XCTAssertTrue(said.contains("America/New_York"), said)
            if zone == "UTC" { XCTAssertTrue(said.contains("5:00") && said.contains("5:59"), "in the file's own time: \(said)") }
        }
        let head = try json(ExportDocument(record, options: options { $0.timeZone = "UTC" }))
        let spans = try XCTUnwrap(head["clocksWentBack"] as? [[String: String]])
        XCTAssertEqual(spans, [["from": "2026-11-01T05:00:00+00:00", "to": "2026-11-01T06:00:00+00:00"]])
        XCTAssertEqual(head["phoneTimeZones"] as? [String], ["America/New_York"])
        // The phone never changed its clock, whatever the file's zone does.
        record.phoneZones = [try XCTUnwrap(TimeZone(identifier: "America/Phoenix"))]
        XCTAssertNil(fact(ExportDocument(record, options: options { $0.timeZone = "America/New_York" }), "Clocks went back"))
        // In the phone's own zone it is said as it always was.
        record.phoneZones = [try XCTUnwrap(TimeZone(identifier: "America/New_York"))]
        let own = try XCTUnwrap(fact(ExportDocument(record, options: options { $0.timeZone = "America/New_York" }), "Clocks went back"))
        XCTAssertTrue(own.contains("gives messages from the repeated hour the earlier time"), own)
        XCTAssertFalse(own.contains("America/New_York"), own)
    }

    func testTheZonesOfAReadAreKept() throws {
        var progress = ExportProgress()
        progress.zones = ["America/New_York", "Europe/London"]
        XCTAssertEqual(try JSONDecoder().decode(ExportProgress.self, from: JSONEncoder().encode(progress)).zones, progress.zones)
        XCTAssertEqual(try JSONDecoder().decode(ExportProgress.self, from: Data(#"{"chat":"Trisha"}"#.utf8)).zones, [], "an export from before it was kept")
    }

    // MARK: A phone still putting its history in order

    func testAnEdgeCountsWhenADayWasChosenToo() throws {
        let day = Exporter.fixed("yyyy-MM-dd"), start = try XCTUnwrap(day.date(from: "2026-10-01"))
        var phone: [String: Int] = [:]
        for at in 0..<30 { phone[day.string(from: start.addingTimeInterval(Double(at) * 86_400 + 43_200))] = 20 }
        let chat = ["2026-10-01": 3]
        XCTAssertEqual(PhoneHistory.edge(phone, chat: chat), start)
        XCTAssertEqual(PhoneHistory.edge(phone, chat: chat, floor: start.addingTimeInterval(-60 * 86_400)), start, "two months are missing after the day that was chosen")
        XCTAssertNil(PhoneHistory.edge(phone, chat: chat, floor: start.addingTimeInterval(-86_400)), "it begins where it was asked to")
        XCTAssertNil(PhoneHistory.edge(phone, chat: chat, floor: start))
    }

    func testTheEdgeIsSaidInEveryFile() throws {
        var record = record([message(1_790_000_000), message(1_790_100_000, "Jo")])
        XCTAssertNil(fact(ExportDocument(record), "Phone's history"), "nothing is said without one")
        record.historyEdge = try XCTUnwrap(Exporter.fixed("yyyy-MM-dd").date(from: "2026-09-20"))
        for zone in [nil, "UTC", "Asia/Tokyo", "Pacific/Honolulu"] {
            let said = try XCTUnwrap(fact(ExportDocument(record, options: options { $0.timeZone = zone }), "Phone's history"))
            XCTAssertTrue(said.contains("20") && said.contains("may be missing"), said)
        }
        let missing = try XCTUnwrap(json(ExportDocument(record))["missing"] as? [String: Any])
        XCTAssertEqual(missing["phoneHistoryBegins"] as? String, "2026-09-20")
        XCTAssertNil(record.within(from: Date(timeIntervalSince1970: 1_792_000_000), to: Date(timeIntervalSince1970: 1_793_000_000)).historyEdge, "days after it lack nothing")
    }

    // MARK: Skipped

    func testSkippedPhotosAreSaidWithWhoseDoingItWas() throws {
        var record = record([message(1_790_000_000, "Trisha", ""), message(1_790_100_000, "Jo")])
        record.skipped = [SkippedStretch(from: 1.79e12, to: 1.7901e12, what: .files, byChoice: true), SkippedStretch(from: 1.791e12, to: 1.7911e12, what: .files)]
        let document = ExportDocument(record)
        XCTAssertTrue(try XCTUnwrap(fact(document, "Photos skipped")).hasPrefix("By choice of the person exporting"))
        XCTAssertTrue(try XCTUnwrap(fact(document, "Photos not read")).contains("stopped each time"))
        XCTAssertNil(fact(document, "Skipped"), "no messages were")
        let missing = try XCTUnwrap(json(document)["missing"] as? [String: Any])
        XCTAssertEqual((missing["photosSkippedByChoice"] as? [Any])?.count, 1)
        XCTAssertEqual((missing["photosNotRead"] as? [Any])?.count, 1)
        // The spreadsheet has no first page, so its guide says it.
        let guide = Exporter.columnGuide(document)
        XCTAssertTrue(guide.contains("What is missing or not sure") && guide.contains("Photos skipped: By choice"), guide)
        XCTAssertTrue(Exporter.columnGuide(ExportDocument(self.record([message(1)]))).contains("Nothing that Unbubble knows of."))
        XCTAssertNil(fact(ExportDocument(record, options: options { $0.attachments = .left }), "Photos skipped"), "photos were not wanted")
    }

    func testOneSkippedBeforeThisWasKeptIsNobodysChoice() throws {
        let old = try JSONDecoder().decode([SkippedStretch].self, from: Data(#"[{"from":1,"to":2,"what":"files"},{"from":1,"to":2,"what":"messages"}]"#.utf8))
        XCTAssertEqual(old.map(\.isByChoice), [false, true])
    }

    // MARK: Counts and numbers

    func testDaysChosenCountOnlyWhatWentOut() throws {
        let read = 1_790_000_000.0
        var whole = record((0..<10).map { message(read - 10 * 86_400 + Double($0) * 3_600 * 24, $0 % 2 == 0 ? "Trisha" : "Jo", "\($0)") })
        whole.readAt = Date(timeIntervalSince1970: read)
        whole.scheduled = [.init(message: message(read + 3_600, "Jo", "later", kind: "Scheduled"), number: 11, files: [])]
        let day = Exporter.fixed("yyyy-MM-dd", zone: TimeZone(identifier: "UTC"))
        let document = ExportDocument(whole, options: options {
            $0.timeZone = "UTC"
            $0.includesScheduled = true
            $0.days = .init(from: day.string(from: Date(timeIntervalSince1970: read - 9 * 86_400)), to: day.string(from: Date(timeIntervalSince1970: read + 86_400)))
        })
        XCTAssertEqual(document.counts.scheduled, 1)
        XCTAssertTrue(try XCTUnwrap(fact(document, "Dates chosen")).hasSuffix("9 of the 10 messages read"), fact(document, "Dates chosen") ?? "")
    }

    func testWholeChatNumbersSayHowMuchWasRead() throws {
        let document = ExportDocument(record((0..<5).map { message(1_790_000_000 + Double($0)) }), options: options { $0.numbering = .wholeChat; $0.includesScheduled = true })
        XCTAssertNil(fact(document, "Message numbers"), "all of it, from 1")
        var some = record((0..<3).map { message(1_790_000_000 + Double($0)) })
        (some.numbers, some.whole) = ([4, 5, 6], 1_200)
        let said = try XCTUnwrap(fact(ExportDocument(some, options: options { $0.numbering = .wholeChat }), "Message numbers"))
        XCTAssertTrue(said.contains("as far as it had been read") && said.hasSuffix("No. 4 to No. 6 of \(1_200.formatted())"), said)
    }

    // MARK: How a side is known

    func testANameTheAppJoinedIsNotAContactMatch() {
        var progress = ExportProgress()
        progress.chat = "Trisha"
        progress.labels = ["trisha": 40, "t. rivera": 30, "patricia": 20, "jo": 50]
        progress.readers = ["jo": 9]
        progress.also = ["T. Rivera", "Patricia"]
        progress.confirmed = ["Patricia"]
        let sides = progress.sides
        XCTAssertEqual(["Trisha", "T. Rivera", "Patricia"].map(sides.side(of:)), [.them, .them, .them])
        XCTAssertEqual(["Trisha", "T. Rivera", "Patricia"].map(sides.basis(of:)), [.contact, .inferred, .picked])
    }

    // MARK: Which version did what

    func testReadingAndMakingEachNameTheirVersion() throws {
        func versions(_ app: String, _ shortcut: String?) -> ExportLog.Versions {
            .init(app: app, build: "1", system: "iOS 26.1", model: "iPhone17,1", shortcut: shortcut, timeZone: "UTC")
        }
        let log: [ExportLog.Entry] = [.init(.run, versions: versions("1.3.2", "5")), .init(.run, versions: versions("1.3.2", "5")),
                                      .init(.fileMade, versions: versions("9.9", nil))]
        let document = ExportDocument(record([message(1_790_000_000)]), log: log, maker: versions("1.4", nil))
        XCTAssertEqual(document.readWith, "Unbubble 1.3.2 (1), Shortcut version 5, iOS 26.1 on iPhone17,1")
        XCTAssertEqual(document.madeWith, "Unbubble 1.4 (1), iOS 26.1 on iPhone17,1")
        let sheet = try Exporter.manifest(document, [])
        XCTAssertTrue(sheet.contains("Messages read with Unbubble 1.3.2") && sheet.contains("File made with Unbubble 1.4"), sheet)
        XCTAssertNil(ExportDocument(record([message(1)])).madeWith)
    }

    // MARK: Names of files

    /// A photo saved by an earlier version, with a tab in its name.
    func testANameWithNoShapeIsWrittenPlain() throws {
        XCTAssertEqual(Exporter.plainName("a\tb\u{7}c\u{7F}d\u{85}e\u{202E}gpj.exe\nf/g"), "a b c d e gpj.exe f g")
        XCTAssertEqual(Exporter.plainName("Café 👩‍👩‍👧 שלום.jpg"), "Café 👩‍👩‍👧 שלום.jpg", "nothing that shows is touched")
        let folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: ExportEngine.attachmentsFolder, withIntermediateDirectories: true)
        let time = 1_790_000_000.0, awkward = "2026-09-21 13.33.20 a\tb\u{1}.txt", stored = ExportEngine.attachmentsFolder.appending(path: awkward)
        defer { for url in [folder, stored] { try? FileManager.default.removeItem(at: url) } }
        try Data("made up".utf8).write(to: stored)
        let messages = folder.appending(path: "m.jsonl"), files = folder.appending(path: "a.jsonl")
        try JSONEncoder().encode(message(time, "Trisha", "")).write(to: messages)
        try JSONEncoder().encode(SavedAttachment(time: time, file: awkward, bytes: 7)).write(to: files)
        let record = try ExportRecord.load(.init(chat: "Trisha", sides: Sides(labels: ["trisha": 1], names: ["Trisha"]), oneSided: nil, messagesURL: messages, attachmentsURL: files,
                                                 unread: 0, capped: 0, gaps: [], stoppedAt: nil, readAt: nil))
        let made = try Exporter.file(ExportDocument(record, options: options { $0.format = .package }))
        defer { try? FileManager.default.removeItem(at: made.url) }
        let report = try PackageCheck.run([made.url])
        XCTAssertEqual(report.result, .allMatch, PackageCheck.text(report))
        XCTAssertTrue(report.items.contains { $0.path == "attachments/2026-09-21 13.33.20 a b .txt" }, PackageCheck.text(report))
    }
}
