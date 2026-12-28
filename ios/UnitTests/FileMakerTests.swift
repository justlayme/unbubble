import XCTest
@testable import Unbubble

/// Files being made, cancelled and made again, and where each of them is kept meanwhile.
@MainActor
final class FileMakerTests: XCTestCase {
    private let maker = FileMaker(name: "test")

    override func setUp() async throws { TemporaryFiles.empty(TemporaryFiles.messages) }
    override func tearDown() async throws { TemporaryFiles.empty(TemporaryFiles.messages) }

    private func wait(_ what: String = "", line: UInt = #line, until isTrue: () -> Bool) async throws {
        for _ in 0..<500 where !isTrue() { try await Task.sleep(for: .milliseconds(10)) }
        XCTAssertTrue(isTrue(), what, line: line)
    }

    private var kept: [String] { (try? FileManager.default.contentsOfDirectory(atPath: TemporaryFiles.messages.path)) ?? [] }

    private func write(_ text: String) throws -> ExportFile {
        let url = Exporter.destination("Unbubble - Trisha", "txt")
        try Data(text.utf8).write(to: url)
        return ExportFile(url: url)
    }

    /// The old job is slow to stop, and clears up a file of the very name the new one makes.
    func testCancelThenMakeAgain() async throws {
        var made: [String] = []
        let started = expectation(description: "started")
        maker.make("first", commit: { _ in made.append("first") }) { _ in
            let file = try await self.write("first")
            started.fulfill()
            // Deaf to being cancelled, as iOS's own work can be.
            for _ in 0..<30 { usleep(10_000) }
            try? FileManager.default.removeItem(at: file.url)
            return try await self.write("first, too late")
        }
        await fulfillment(of: [started], timeout: 5)
        maker.cancel()
        XCTAssertFalse(maker.isBusy, "the button is free at once")
        maker.make("second", commit: { _ in made.append("second") }) { report in
            report(0.5)
            return try await self.write("second")
        }
        XCTAssertTrue(maker.isBusy)
        try await wait { self.maker.ready != nil }
        XCTAssertNil(maker.failure)
        XCTAssertEqual(try String(contentsOf: XCTUnwrap(maker.ready).url, encoding: .utf8), "second")
        XCTAssertEqual(maker.ready?.url.lastPathComponent, "Unbubble - Trisha.txt", "with the name it is shared under")
        XCTAssertEqual(made, ["second"], "what was cancelled was never made")
        XCTAssertEqual(kept.count, 1)
    }

    /// The file before may still be on its way out by AirDrop. The one before that is not.
    func testOnlyTheLastTwoFilesAreKept() async throws {
        var urls: [URL] = []
        for text in ["one", "two", "three"] {
            maker.make(text) { _ in try await self.write(text) }
            try await wait { self.maker.ready != nil }
            urls.append(try XCTUnwrap(maker.ready).url)
        }
        XCTAssertEqual(urls.map { FileManager.default.fileExists(atPath: $0.path) }, [false, true, true])
        XCTAssertEqual(try String(contentsOf: urls[1], encoding: .utf8), "two", "not written over by its successor")
        maker.make("broken") { _ in
            _ = try await self.write("half")
            throw Exporter.Failure.nothing
        }
        try await wait { self.maker.failure != nil }
        XCTAssertEqual(kept.count, 2, "nothing of one that failed")
    }

    // MARK: Zips the app makes of a folder

    func testAFolderIsZippedWithItsDatesAndCanBeStopped() async throws {
        let root = TemporaryFiles.messages.appending(path: "work/Trisha", directoryHint: .isDirectory), deep = root.appending(path: "a/b", directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: deep, withIntermediateDirectories: true)
        let day = Date(timeIntervalSince1970: 1_700_000_000)
        for (name, text) in [("Café.txt", "one"), ("a/b/two.jpg", "two")] {
            try Data(text.utf8).write(to: root.appending(path: name))
            try FileManager.default.setAttributes([.modificationDate: day], ofItemAtPath: root.appending(path: name).path)
        }
        var reports: [Double] = []
        let zip = try Exporter.zipped(root, to: Exporter.destination("t", "zip")) { reports.append($0) }
        XCTAssertEqual(reports.last, 1)
        let report = try PackageCheck.run([zip])
        XCTAssertEqual(report.items.map(\.path).sorted(), ["Trisha/Café.txt", "Trisha/a/b/two.jpg"])
        let stopped = Task.detached { () -> Bool in
            withUnsafeCurrentTask { $0?.cancel() }
            do { _ = try Exporter.zipped(root, to: Exporter.destination("u", "zip")); return false } catch { return error is CancellationError }
        }
        let isStopped = await stopped.value
        XCTAssertTrue(isStopped)
        XCTAssertFalse(kept.contains("u.zip"), "no half a zip")
    }

    // MARK: A list with a number

    /// Check an export asks for the number of any list, so every zip with one gives it.
    func testAPDFZippedWithItsListHasANumberToo() throws {
        let record = ExportRecord(chat: "Trisha", messages: (0..<9).map { ExportedMessage(time: 1_790_000_000 + Double($0), stamp: "2026-09-21T14:13:20+00:00", label: "Trisha", text: "hi \($0)", kind: "Unspecified") },
                                  sides: Sides(labels: ["trisha": 1], names: ["Trisha"]), attachments: [:], unread: 0, capped: 0)
        var options = ExportOptions()
        options.manifest = true
        let file = try Exporter.file(ExportDocument(record, options: options))
        defer { try? FileManager.default.removeItem(at: file.url) }
        XCTAssertEqual(file.list, "Manifest.txt")
        XCTAssertFalse(file.isPackage)
        let report = try PackageCheck.run([file.url])
        XCTAssertEqual(report.result, .allMatch)
        XCTAssertEqual(report.listSHA256, file.manifest)
        XCTAssertEqual(PackageCheck.compare(try XCTUnwrap(file.manifest), with: try XCTUnwrap(report.listSHA256)), .same)
        XCTAssertNil(try Exporter.file(ExportDocument(record)).manifest, "a plain PDF has none")
    }

    // MARK: A copy another app handed over

    func testACopyIsDeletedWithItsOwnCheckAndNoOther() throws {
        let inbox = TemporaryFiles.handedOver
        try FileManager.default.createDirectory(at: inbox, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: inbox) }
        func arrive(_ name: String) throws -> URL {
            try Data(name.utf8).write(to: inbox.appending(path: name))
            return inbox.appending(path: name)
        }
        _ = try arrive("cut off.zip")
        let waiting = try arrive("opened the app.zip")
        TemporaryFiles.sweep()
        XCTAssertTrue(FileManager.default.fileExists(atPath: waiting.path), "iOS put it there before the app ran")
        let first = TemporaryFiles.claim(waiting), second = TemporaryFiles.claim(try arrive("second.zip"))
        XCTAssertEqual(first.lastPathComponent, "opened the app.zip")
        XCTAssertGreaterThan(StorageUse.measure().files, 0, "Storage counts them")
        TemporaryFiles.release(first)
        XCTAssertFalse(FileManager.default.fileExists(atPath: first.path))
        XCTAssertEqual(try String(contentsOf: second, encoding: .utf8), "second.zip")
        let third = try arrive("third.zip")
        TemporaryFiles.sweepHandedOver()
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: inbox.path), ["third.zip"], "what was cut off is gone, and nothing newer")
        try FileManager.default.removeItem(at: third)
        // A file opened where it is belongs to the reader.
        let own = FileManager.default.temporaryDirectory.appending(path: "own.zip")
        try Data("own".utf8).write(to: own)
        defer { try? FileManager.default.removeItem(at: own) }
        XCTAssertEqual(TemporaryFiles.claim(own), own)
        TemporaryFiles.release(own)
        XCTAssertTrue(FileManager.default.fileExists(atPath: own.path))
        TemporaryFiles.release(second)
    }
}
