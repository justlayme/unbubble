import XCTest
@testable import Unbubble

/// Reading back to a chosen day, pausing, passing over a stretch and going back for it, with
/// a made-up phone in place of Shortcuts.
@MainActor
final class ReadPlanTests: XCTestCase {
    /// A phone's messages, and the Shortcut that hands them over.
    private struct Phone {
        struct Sent { let time: TimeInterval; let sender: String; let text: String; let chat: String }
        var sent: [Sent] = []
        /// A window that touches one of these ends the run.
        var broken: [ClosedRange<TimeInterval>] = []
        /// Ends the run, for good or by a pause, before it answers.
        var beforeBatch: (Int) -> Bool = { _ in true }
        var windows: [(from: TimeInterval, to: TimeInterval)] = []
    }

    private enum End { case finished, broke, stopped }
    private enum Failure: Error { case readNeverEnded }

    private var phone = Phone()
    private var engine: ExportEngine!
    private let now = Date().timeIntervalSince1970.rounded(.down)
    private let clock = Exporter.fixed("yyyy-MM-dd HH:mm:ss")
    private let stamp = Exporter.fixed("yyyy-MM-dd'T'HH:mm:ssxxx")
    private let added = "shortcutAdded.\(ExportEngine.shortcutName)"

    override func setUp() async throws {
        UserDefaults.standard.set(true, forKey: added)
        ExportEngine.testToken = "plan"
        engine = ExportEngine()
        engine.clear()
        // Two a day for 400 days, and a busier chat beside it.
        for day in 0..<400 {
            let noon = now - 3_600 - Double(day) * 86_400
            phone.sent.append(.init(time: noon, sender: "Alex Rivera", text: "day \(day)", chat: "Alex Rivera"))
            phone.sent.append(.init(time: noon + 60, sender: "Jo Park", text: "yes \(day)", chat: "Alex Rivera"))
            for i in 0..<6 { phone.sent.append(.init(time: noon - 600 - Double(i), sender: "Sam", text: "\(day) \(i)", chat: "Sam")) }
        }
    }

    override func tearDown() async throws {
        engine.clear()
        ExportEngine.testToken = nil
        UserDefaults.standard.removeObject(forKey: added)
    }

    private func post(_ path: String, _ body: [String: String]) async throws -> [String: Any] {
        let data = try JSONSerialization.data(withJSONObject: body)
        let reply = await engine.receive(.init(path: "/unbubble/\(path)", headers: ["x-unbubble-token": "plan"], body: data, file: nil))
        return try XCTUnwrap(JSONSerialization.jsonObject(with: reply) as? [String: Any])
    }

    /// One run of the Shortcut, as Unbubble Export 5 goes about it.
    @discardableResult
    private func run() async throws -> End {
        var next = try await post("begin", ["conversationName": "Alex Rivera", "shortcutVersion": "5"])
        for turn in 0..<2_000 {
            guard next["next"] as? String == "batch" else {
                _ = try await post("finalize", [:])
                return .finished
            }
            let from = try XCTUnwrap(clock.date(from: next["wf"] as? String ?? "")).timeIntervalSince1970
            let to = try XCTUnwrap(clock.date(from: next["wt"] as? String ?? "")).timeIntervalSince1970
            XCTAssertLessThan(from, to)
            phone.windows.append((from, to))
            guard phone.beforeBatch(turn) else { return .stopped }
            let found = phone.sent.filter { $0.time > from && $0.time < to }
            if phone.broken.contains(where: { $0.lowerBound < to && from < $0.upperBound }) { return .broke }
            func column(_ value: (Phone.Sent) -> String) -> String { found.map(value).joined(separator: "\u{241E}") }
            let zone = Exporter.fixed("yyyy-MM-dd'T'HH:mm:ssxxx")
            next = try await post("batch", [
                "n": "\(found.count)", "t": column { stamp.string(from: Date(timeIntervalSince1970: $0.time)) }, "s": column(\.sender), "b": column(\.text),
                "ty": column { _ in "Message" }, "c": column(\.chat), "bs": zone.string(from: Date(timeIntervalSince1970: from)), "be": zone.string(from: Date(timeIntervalSince1970: to))])
            if "\(next["hop"] ?? 0)" == "1", next["next"] as? String == "batch" { next = try await post("begin", ["conversationName": "Alex Rivera"]) }
        }
        throw Failure.readNeverEnded
    }

    private func texts() async throws -> [String] { try await engine.record().messages.map(\.text) }
    private func expected(since floor: TimeInterval = 0, without gone: [ClosedRange<TimeInterval>] = []) -> [String] {
        phone.sent.filter { sent in sent.chat == "Alex Rivera" && sent.time >= floor && !gone.contains { $0.contains(sent.time) } }.sorted { $0.time < $1.time }.map(\.text)
    }

    /// Says what differs, and not eight hundred messages.
    private func same(_ read: [String], _ wanted: [String], line: UInt = #line) {
        let missing = Set(wanted).subtracting(read), extra = Set(read).subtracting(wanted)
        XCTAssertTrue(read == wanted, "missing \(missing.sorted().prefix(8)), extra \(extra.sorted().prefix(8)), \(read.count) of \(wanted.count)", line: line)
    }

    // MARK: How far back

    func testDaysToReadBackTo() throws {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = try XCTUnwrap(TimeZone(identifier: "America/New_York"))
        let now = try XCTUnwrap(calendar.date(from: DateComponents(year: 2026, month: 3, day: 31, hour: 15)))
        func day(_ reach: Reach) -> DateComponents? { reach.floor(now: now, calendar: calendar).map { calendar.dateComponents([.year, .month, .day, .hour], from: $0) } }
        XCTAssertEqual(day(.month), DateComponents(year: 2026, month: 2, day: 28, hour: 0))
        XCTAssertEqual(day(.threeMonths), DateComponents(year: 2025, month: 12, day: 31, hour: 0))
        XCTAssertEqual(day(.year), DateComponents(year: 2025, month: 3, day: 31, hour: 0))
        XCTAssertNil(day(.everything))
        XCTAssertEqual(day(.since(now.addingTimeInterval(-86_400))), DateComponents(year: 2026, month: 3, day: 30, hour: 0))
        XCTAssertEqual(day(.since(now.addingTimeInterval(9e6))), DateComponents(year: 2026, month: 3, day: 31, hour: 0), "a day to come is today")
        XCTAssertNil(day(.since(Date(timeIntervalSince1970: 0))), "before the first iPhone is everything")
    }

    func testAReadStopsAtTheDayChosenAndSaysSo() async throws {
        engine.reach = .month
        await engine.start()
        let floor = try XCTUnwrap(engine.progress.floorMs) / 1000
        // On the first second of the day, and in the second before it.
        phone.sent.append(.init(time: floor, sender: "Alex Rivera", text: "first second", chat: "Alex Rivera"))
        phone.sent.append(.init(time: floor - 1, sender: "Alex Rivera", text: "the day before", chat: "Alex Rivera"))
        let end = try await run()
        XCTAssertEqual(end, .finished)
        XCTAssertEqual(engine.phase, .finished)
        XCTAssertTrue(phone.windows.allSatisfy { $0.from >= floor - 1 }, "nothing older is asked for")
        XCTAssertFalse(engine.progress.isCut)
        XCTAssertNil(engine.historyEdge)
        let read = try await texts()
        same(read, expected(since: floor))
        XCTAssertTrue(read.contains("first second"))
        let document = try await engine.document(ExportOptions())
        XCTAssertTrue(document.facts(fingerprint: "").contains { $0.label == "Read from" && $0.value.contains("anything older was not asked for") })
        XCTAssertEqual(engine.reach, .everything, "the next chat is read whole unless asked otherwise")
        XCTAssertTrue(ExportLog.text(ExportLog.entries(ExportEngine.folder.appending(path: "log.jsonl"))).contains("as far as was asked for"))

        // And further back later, with nothing twice and nothing lost at the seam.
        await engine.readFurther(to: .threeMonths)
        try await run()
        let older = try XCTUnwrap(engine.progress.floorMs) / 1000
        XCTAssertLessThan(older, floor)
        let more = try await texts()
        same(more, expected(since: older))
        await engine.readFurther(to: .month)
        XCTAssertEqual(engine.phase, .finished, "not back up again")
        await engine.readFurther(to: .everything)
        try await run()
        XCTAssertNil(engine.progress.floorMs)
        XCTAssertTrue(engine.progress.isWhole)
        let all = try await texts()
        same(all, expected())
        let whole = try await engine.document(ExportOptions())
        XCTAssertFalse(whole.facts(fingerprint: "").contains { $0.label == "Read from" })
    }

    // MARK: Pausing

    func testAPauseKeepsThePlaceAndBlamesNoStretch() async throws {
        await engine.start()
        phone.beforeBatch = { [unowned self] in
            if $0 == 6 { engine.pauseReading() }
            return true
        }
        let end = try await run()
        XCTAssertEqual(end, .finished, "the run is walked to its end")
        XCTAssertEqual(engine.phase, .paused)
        XCTAssertTrue(engine.isHeld)
        XCTAssertNil(engine.skippable)
        let place = engine.progress.endMs, asked = phone.windows.last
        XCTAssertGreaterThan(engine.messageCount, 0)
        phone.beforeBatch = { _ in true }
        await engine.resume()
        XCTAssertFalse(engine.isHeld)
        XCTAssertEqual(engine.progress.endMs, place)
        let before = phone.windows.count
        try await run()
        XCTAssertEqual(phone.windows[before].to, asked?.to)
        XCTAssertEqual(phone.windows[before].from, asked?.from, "asked for again as it was, not in smaller pieces")
        XCTAssertTrue(engine.progress.gaps.isEmpty)
        let read = try await texts()
        same(read, expected())
    }

    func testAPauseBeforeAnythingCameStartsOver() async {
        await engine.start()
        engine.pauseReading()
        XCTAssertEqual(engine.phase, .idle)
    }

    // MARK: Passing over

    private let day = 86_400.0

    func testAStretchIsSkippedThenReadAgain() async throws {
        let bad = (now - 100.4 * day)...(now - 100 * day)
        phone.broken = [bad]
        await engine.start()
        let first = try await run()
        XCTAssertEqual(first, .broke)
        XCTAssertNil(engine.skippable, "still being read")
        // The run is started again, and ends there again.
        await engine.resume()
        try await run()
        engine.pauseReading()
        XCTAssertNil(engine.skippable, "paused by the reader")
        await engine.resume()
        try await run()
        await engine.returned(RunReturn(try XCTUnwrap(URL(string: "unbubble://messages?result=cancel&run=plan"))))
        XCTAssertEqual(engine.phase, .paused)
        let stretch = try XCTUnwrap(engine.skippable)
        XCTAssertLessThanOrEqual(stretch.from, bad.lowerBound * 1000)
        XCTAssertGreaterThan(stretch.to, bad.lowerBound * 1000)
        await engine.skipStretch()
        try await run()
        XCTAssertEqual(engine.phase, .finished)
        XCTAssertTrue(engine.progress.isWhole)
        XCTAssertEqual(engine.progress.skipped.map(\.what), [.messages])
        XCTAssertEqual(engine.missedMessages, 1)
        let gone = (stretch.from / 1000 + 1)...(stretch.to / 1000)
        let partly = try await texts()
        same(partly, expected(without: [gone]))
        let document = try await engine.document(ExportOptions())
        XCTAssertTrue(document.facts(fingerprint: "").contains { $0.label == "Skipped" && $0.value.hasPrefix("By choice of the person exporting") })

        // Tried again while the phone still can't: stopped, it is missing as before.
        await engine.trySkippedAgain()
        XCTAssertNotNil(engine.progress.secondLook)
        try await run()
        engine.finishNow()
        XCTAssertNil(engine.progress.secondLook)
        XCTAssertGreaterThanOrEqual(engine.missedMessages, 1)
        XCTAssertTrue(engine.progress.isWhole)
        XCTAssertFalse(engine.progress.isCut)

        // And once it can, everything is there, once.
        phone.broken = []
        let windows = phone.windows.count
        await engine.trySkippedAgain()
        try await run()
        XCTAssertEqual(engine.phase, .finished)
        XCTAssertEqual(engine.missedMessages, 0)
        XCTAssertTrue(phone.windows[windows...].allSatisfy { $0.from >= stretch.from / 1000 - 1 && $0.to <= stretch.to / 1000 + 2 }, "nothing else is read again")
        XCTAssertNil(engine.progress.stopMs)
        XCTAssertFalse(engine.progress.isCut)
        let whole = try await texts()
        same(whole, expected())
    }

    /// Several parts, one after the other, and one that never comes.
    func testASecondLookGoesThroughEveryPart() async throws {
        let noon = now - 3_600, bad = (noon - 50 * day)...(noon - 50 * day), worse = (noon - 200 * day)...(noon - 200 * day)
        phone.broken = [bad, worse]
        await engine.start()
        var end = try await run(), tries = 0
        while end == .broke, tries < 60 {
            tries += 1
            await engine.resume()
            end = try await run()
        }
        XCTAssertEqual(end, .finished, "given up on by itself in the end")
        XCTAssertGreaterThanOrEqual(engine.progress.gaps.count, 2)
        phone.broken = [worse]
        await engine.trySkippedAgain()
        end = try await run()
        while end == .broke, tries < 120 {
            tries += 1
            await engine.resume()
            end = try await run()
        }
        XCTAssertEqual(engine.phase, .finished)
        XCTAssertFalse(engine.progress.gaps.isEmpty)
        XCTAssertTrue(engine.progress.gaps.allSatisfy { $0.to / 1000 > worse.lowerBound - 2 * day && $0.from / 1000 < worse.upperBound + 2 * day })
        let gone = engine.progress.gaps.map { ($0.from / 1000 + 1)...($0.to / 1000) }
        let read = try await texts()
        same(read, expected(without: gone))
    }

    // MARK: Photos

    /// A run that goes back for photos: one for every message in the window without words.
    private func runForPhotos(stopAfter most: Int = .max, breaks: (TimeInterval) -> Bool = { _ in false }) async throws -> [ClosedRange<TimeInterval>] {
        var next = try await post("begin", ["conversationName": "Alex Rivera", "shortcutVersion": "5"]), walked: [ClosedRange<TimeInterval>] = []
        while next["next"] as? String == "files" {
            let from = try XCTUnwrap(clock.date(from: next["wf"] as? String ?? "")).timeIntervalSince1970
            let to = try XCTUnwrap(clock.date(from: next["wt"] as? String ?? "")).timeIntervalSince1970
            let photos = phone.sent.filter { $0.chat == "Alex Rivera" && $0.text.isEmpty && $0.time > from && $0.time < to }
            if photos.contains(where: { breaks($0.time) }) { return walked }
            for photo in photos {
                let file = TemporaryFiles.incoming.appending(path: UUID().uuidString)
                try Data("photo \(photo.time)".utf8).write(to: file)
                _ = await engine.receive(.init(path: "/unbubble/file", headers: ["x-unbubble-token": "plan", "x-unbubble-chat": "Alex%20Rivera", "x-unbubble-name": "IMG.jpg",
                                                                                "x-unbubble-date": stamp.string(from: Date(timeIntervalSince1970: photo.time)).replacingOccurrences(of: "+", with: "%2B")],
                                               body: Data(), file: file))
            }
            walked.append(from...to)
            if walked.count == most {
                engine.stopFiles()
                return walked
            }
            next = try await post("files", ["n": "\(photos.count)", "bs": stamp.string(from: Date(timeIntervalSince1970: from)), "be": stamp.string(from: Date(timeIntervalSince1970: to))])
        }
        _ = try await post("finalize", [:])
        return walked
    }

    /// What the finished screen offers is worked out a moment after the run is over.
    private func waitForOwed(_ count: Int, line: UInt = #line) async throws {
        for _ in 0..<100 where engine.photosOwed.count != count || engine.attachmentsShown == 0 { try await Task.sleep(for: .milliseconds(20)) }
        XCTAssertEqual(engine.photosOwed.count, count, line: line)
    }

    /// Every fifth day has a photo: 80 in all.
    private func addPhotos() -> [TimeInterval] {
        let times = stride(from: 0, to: 400, by: 5).map { now - 7_200 - Double($0) * 86_400 }
        phone.sent += times.map { .init(time: $0, sender: "Alex Rivera", text: "", chat: "Alex Rivera") }
        return times
    }

    func testPhotosOfMessagesReadLaterCanStillBeFetched() async throws {
        let times = addPhotos()
        engine.reach = .month
        await engine.start()
        try await run()
        let floor = try XCTUnwrap(engine.progress.floorMs) / 1000, first = times.count { $0 >= floor }
        try await waitForOwed(first)
        XCTAssertTrue(engine.hasNoPhotosYet)
        await engine.fetchFiles()
        _ = try await runForPhotos()
        XCTAssertEqual(engine.savedFiles, first)
        try await waitForOwed(0)
        XCTAssertFalse(engine.hasNoPhotosYet)

        await engine.readFurther(to: .everything)
        try await run()
        XCTAssertNil(engine.progress.files)
        try await waitForOwed(80 - first)
        XCTAssertFalse(engine.hasFilesMissing, "these were never looked for")
        await engine.fetchOwedFiles()
        let walked = try await runForPhotos()
        XCTAssertTrue(walked.allSatisfy { $0.upperBound < floor + 3 }, "only the new ones")
        XCTAssertEqual(engine.savedFiles, 80)
        try await waitForOwed(0)
        XCTAssertFalse(engine.hasFilesMissing)
    }

    /// A look for some days leaves the others to be asked for, and so does one that was stopped
    /// when the parts it had passed over are tried again.
    func testNoLookLeavesPhotosOutOfReach() async throws {
        let times = addPhotos()
        await engine.start()
        try await run()
        try await waitForOwed(80)
        await engine.fetchFiles(within: times[9]...times[0])
        _ = try await runForPhotos()
        XCTAssertEqual(engine.savedFiles, 10)
        try await waitForOwed(70)

        // Stuck on one moment, which the reader passes over, and stopped not long after.
        await engine.fetchOwedFiles()
        _ = try await runForPhotos { $0 == times[12] }
        for _ in 0..<4 where engine.skippable == nil {
            await engine.returned(RunReturn(try XCTUnwrap(URL(string: "unbubble://messages?result=cancel&run=plan"))))
            guard engine.skippable == nil else { break }
            await engine.resume()
            _ = try await runForPhotos { $0 == times[12] }
        }
        XCTAssertNotNil(engine.skippable)
        await engine.skipStretch()
        XCTAssertEqual(engine.skippedFiles, 1, "by choice")
        _ = try await runForPhotos(stopAfter: 5)
        XCTAssertEqual(engine.missedFiles, 1)
        let saved = engine.savedFiles
        XCTAssertLessThan(saved, 30)
        try await waitForOwed(0)
        XCTAssertTrue(engine.progress.files?.stoppedEarly ?? false, "the rest has a button of its own")
        await engine.trySkippedAgain()
        let walked = try await runForPhotos()
        XCTAssertEqual(walked.count, 1)
        XCTAssertEqual(engine.missedFiles, 0)
        XCTAssertEqual(engine.savedFiles, saved + 1)
        try await waitForOwed(80 - saved - 1)
        await engine.fetchOwedFiles()
        _ = try await runForPhotos()
        XCTAssertEqual(engine.savedFiles, 80)
        try await waitForOwed(0)
    }

    /// An export whose photos were fetched by an earlier version has no note of where they looked.
    func testALookFromBeforeSaysWhereItWent() async throws {
        _ = addPhotos()
        await engine.start()
        try await run()
        await engine.fetchFiles()
        _ = try await runForPhotos()
        try await waitForOwed(0)
        // Half of them were never handed over.
        let list = ExportEngine.folder.appending(path: "attachments.jsonl"), looked = ExportEngine.folder.appending(path: "looked.json")
        let lines = try String(contentsOf: list, encoding: .utf8).split(separator: "\n")
        try Data((lines.prefix(40).joined(separator: "\n") + "\n").utf8).write(to: list)
        try FileManager.default.removeItem(at: looked)
        ExportEngine.testToken = nil
        engine = ExportEngine()
        for _ in 0..<100 where !FileManager.default.fileExists(atPath: looked.path) { try await Task.sleep(for: .milliseconds(20)) }
        XCTAssertEqual(engine.savedFiles, 40)
        XCTAssertTrue(engine.photosOwed.isEmpty, "they were looked for")
        XCTAssertTrue(engine.hasFilesMissing)
    }

    // MARK: The export screen

    /// The chat is read once while the screen is open, and again when something about it changed.
    func testTheScreenReadsTheChatOnce() async throws {
        await engine.start()
        try await run()
        let file = ExportEngine.folder.appending(path: "messages.jsonl")
        engine.beginSitting()
        let first = try await engine.document(ExportOptions())
        let same = try await engine.document(ExportOptions().usual(.csv))
        XCTAssertNotNil(first.measurements)
        XCTAssertTrue(first.measurements === same.measurements)
        // Many choices in a row: each stops the one before, and the last has its answer.
        var asked: [Task<ExportPreview, Error>] = []
        for name in 0..<10 {
            var options = ExportOptions()
            options.caseName = "Case \(name)"
            asked.last?.cancel()
            asked.append(Task { [engine] in try await engine!.preview(options) })
        }
        guard case .pages(_, _, let count?, _) = try await asked[9].value else { return XCTFail("no pages") }
        XCTAssertGreaterThan(count, 1)
        engine.addDetail("+1 555 010 2000", to: .them, from: .typed)
        let later = try await engine.document(ExportOptions())
        XCTAssertFalse(later.measurements === first.measurements)
        XCTAssertEqual(later.record.details.count, 1)
        // A file begun from the screen has what it needs, though the screen is gone.
        engine.make(ExportOptions())
        engine.endSitting()
        for _ in 0..<500 where engine.maker.ready == nil && engine.maker.failure == nil { try await Task.sleep(for: .milliseconds(20)) }
        XCTAssertNil(engine.maker.failure)
        let after = try await engine.document(ExportOptions())
        XCTAssertNil(after.measurements, "nothing is held once the screen is closed")
        XCTAssertTrue(FileManager.default.fileExists(atPath: file.path))
    }

    // MARK: Files made

    func testAFileCancelledAtTheEndWasNeverMade() async throws {
        _ = addPhotos()
        await engine.start()
        try await run()
        // A video big enough that the finished zip takes a moment to go through for its SHA-256.
        let video = ExportEngine.attachmentsFolder.appending(path: "2026-01-01 video.mov"), list = ExportEngine.folder.appending(path: "attachments.jsonl")
        try FileManager.default.createDirectory(at: ExportEngine.attachmentsFolder, withIntermediateDirectories: true)
        FileManager.default.createFile(atPath: video.path, contents: nil)
        let handle = try FileHandle(forWritingTo: video)
        try handle.truncate(atOffset: 300 << 20)
        try handle.close()
        try JSONEncoder().encode(SavedAttachment(time: now - 7_200, file: video.lastPathComponent, bytes: 300 << 20)).write(to: list)
        let log = ExportEngine.folder.appending(path: "log.jsonl")
        func made() -> Int { ExportLog.entries(log).count { $0.event == ExportLog.Event.fileMade.rawValue } }
        engine.make(ExportOptions().usual(.package))
        for _ in 0..<20_000 where (engine.maker.progress ?? 0) < 1 && engine.maker.isBusy { try await Task.sleep(for: .milliseconds(1)) }
        XCTAssertEqual(engine.maker.progress, 1, "all of it written, and not handed over yet")
        engine.maker.cancel()
        try await Task.sleep(for: .milliseconds(700))
        XCTAssertNil(engine.package)
        XCTAssertNil(engine.maker.ready)
        XCTAssertTrue(engine.madeFiles.isEmpty)
        XCTAssertEqual(made(), 0)
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: TemporaryFiles.messages.path), [], "and nothing of it is left")

        engine.make(ExportOptions().usual(.package))
        for _ in 0..<500 where engine.maker.ready == nil { try await Task.sleep(for: .milliseconds(20)) }
        let file = try XCTUnwrap(engine.maker.ready)
        XCTAssertEqual(engine.package?.file?.manifest, file.manifest)
        XCTAssertEqual(file.photos, .init(added: 1, missing: 79))
        XCTAssertEqual(engine.madeFiles.map(\.exhibit.sha256), [try Exporter.fingerprint(of: file.url)])
        XCTAssertFalse(engine.hasNumbersOut)
        for _ in 0..<100 where made() == 0 { try await Task.sleep(for: .milliseconds(20)) }
        XCTAssertEqual(made(), 1)
        // It can go on the list of exhibits after the bar is gone, and after the app is.
        engine.maker.dismissReady()
        var whole = ExportOptions().usual(.csv)
        whole.numbering = .wholeChat
        engine.make(whole)
        for _ in 0..<500 where engine.maker.ready == nil { try await Task.sleep(for: .milliseconds(20)) }
        XCTAssertTrue(engine.hasNumbersOut)
        let again = ExportEngine()
        XCTAssertEqual(again.madeFiles.map(\.format), [.csv, .package])
        XCTAssertEqual(again.madeFiles.last?.exhibit.manifest, file.manifest)
    }

    func testTwoStretchesSkippedInARowAreOne() {
        var progress = ExportProgress()
        (progress.endMs, progress.topMs, progress.lowMs) = (2e12, 2e12, 2e12)
        XCTAssertNil(progress.skip(), "nothing has been read")
        (progress.density, progress.spanMs) = (1e-6, 1e9)
        XCTAssertEqual(progress.skip(), Stretch(from: 2e12 - 1e9, to: 2e12))
        XCTAssertEqual(progress.skip(), Stretch(from: 2e12 - 2e9, to: 2e12 - 1e9))
        XCTAssertEqual(progress.skipped, [SkippedStretch(from: 2e12 - 2e9, to: 2e12, what: .messages)])
        XCTAssertEqual(progress.lowMs, 2e12 - 2e9)
        progress.floorMs = 2e12 - 2.5e9
        XCTAssertEqual(progress.skip()?.from, 2e12 - 2.5e9 - 1000, "not past the day that was chosen")
        XCTAssertNil(progress.skip())
    }

    func testASecondLookSurvivesTheAppClosing() throws {
        var progress = ExportProgress()
        (progress.endMs, progress.lowMs, progress.isWhole) = (1.2e12, 1.2e12, true)
        progress.gaps = [Stretch(from: 1.5e12, to: 1.6e12)]
        progress.skipped = [SkippedStretch(from: 1.7e12, to: 1.8e12, what: .messages), SkippedStretch(from: 1, to: 2, what: .files)]
        XCTAssertTrue(progress.beginSecondLook(spans: 1...1e10, aim: 180))
        XCTAssertEqual(progress.endMs, 1.8e12)
        var back = try JSONDecoder().decode(ExportProgress.self, from: JSONEncoder().encode(progress))
        XCTAssertEqual(back.secondLook, progress.secondLook)
        back.endMs = 1.75e12
        back.endSecondLook()
        XCTAssertEqual(back.gaps, progress.secondLook.map { [Stretch(from: $0.parts[1].from, to: $0.parts[1].to)] })
        XCTAssertEqual(back.skipped.last, SkippedStretch(from: 1.7e12, to: 1.75e12, what: .messages))
        XCTAssertEqual(back.endMs, 1.2e12)
        XCTAssertNil(back.stopMs)
    }
}
