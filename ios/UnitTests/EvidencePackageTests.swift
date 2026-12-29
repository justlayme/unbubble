import CryptoKit
import PDFKit
import XCTest
@testable import Unbubble

/// The package, and the check that must not be fooled by one.
final class EvidencePackageTests: XCTestCase {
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

    private func attachment(_ name: String, _ text: String) throws -> SavedAttachment {
        try Data(text.utf8).write(to: ExportEngine.attachmentsFolder.appending(path: name))
        saved.append(name)
        return SavedAttachment(time: start, file: name, bytes: text.utf8.count)
    }

    private func document(_ change: (inout ExportOptions) -> Void = { _ in }, attachments: [Int: [SavedAttachment]] = [:]) -> ExportDocument {
        let messages = (0..<30).map { index in
            ExportedMessage(time: start + Double(index) * 3_600, stamp: ISO8601DateFormatter().string(from: Date(timeIntervalSince1970: start + Double(index) * 3_600)),
                            label: index % 2 == 0 ? "Trisha" : "Jo", text: "message \(index)", kind: "Unspecified")
        }
        let record = ExportRecord(chat: "Trisha", messages: messages, sides: Sides(labels: ["trisha": 15, "jo": 15], names: ["Trisha"]), attachments: attachments,
                                  unread: 0, capped: 0, readAt: Date(timeIntervalSince1970: 1_796_000_000))
        var options = ExportOptions()
        options.format = .package
        change(&options)
        return ExportDocument(record, options: options, log: [ExportLog.Entry(.began, note: "Trisha"), ExportLog.Entry(.finished, kept: 30)])
    }

    private func package(_ change: (inout ExportOptions) -> Void = { _ in }, attachments: [Int: [SavedAttachment]] = [:]) throws -> ExportFile {
        let made = try Exporter.file(document(change, attachments: attachments))
        let kept = folder.appending(path: "\(UUID().uuidString).zip")
        try FileManager.default.moveItem(at: made.url, to: kept)
        return ExportFile(url: kept, manifest: made.manifest, pages: made.pages)
    }

    /// Every file of a zip by its whole name.
    private func contents(_ url: URL) throws -> [(name: String, data: Data)] {
        let zip = try ZipReader(url)
        return try zip.entries.map { entry in
            var data = Data()
            try zip.read(entry) { data.append($0) }
            return (entry.name, data)
        }
    }

    /// Another zip with the same files, changed on the way.
    private func remade(_ url: URL, _ change: (inout [(name: String, data: Data)]) -> Void) throws -> URL {
        var files = try contents(url)
        change(&files)
        return try packed(files)
    }

    private func packed(_ files: [(name: String, data: Data)]) throws -> URL {
        let target = folder.appending(path: "\(UUID().uuidString).zip")
        FileManager.default.createFile(atPath: target.path, contents: nil)
        let writer = try ZipWriter(target)
        for file in files { try writer.add(file.name, file.data) }
        try writer.finish()
        return target
    }

    private func problems(_ report: PackageCheck.Report) -> [String: PackageCheck.Status] {
        Dictionary(report.problems.map { ($0.path, $0.status) }) { first, _ in first }
    }

    private func hex(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }

    // MARK: The package

    func testItHoldsEverythingAndTheListIsTrue() throws {
        let photo = try attachment("2026-05-28 16.26.40 Café 👋.jpg", "made up photo")
        let made = try package({ $0.bates = .init(prefix: "P", start: 5) }, attachments: [3: [photo]])
        let files = try contents(made.url), names = files.map { String($0.name.split(separator: "/", maxSplits: 1)[1]) }
        XCTAssertEqual(Set(files.map { $0.name.split(separator: "/")[0] }).count, 1, "one folder")
        for name in ["Messages.pdf", "Messages.csv", "Messages.json", "Column guide.txt", "Export log.txt", "Export log.json", "Read me first.txt", "manifest.json", "manifest.sha256",
                     "attachments/\(photo.file)"] { XCTAssertTrue(names.contains(name), name) }
        XCTAssertEqual(names.last, "manifest.sha256")
        let by = Dictionary(uniqueKeysWithValues: zip(names, files.map(\.data)))
        let list = try XCTUnwrap(by["manifest.sha256"])
        XCTAssertEqual(made.manifest, hex(list))
        XCTAssertEqual(String(decoding: list, as: UTF8.self), names.dropLast().map { "\(hex(by[$0]!))  \($0)\n" }.joined())

        let details = try JSONDecoder().decode(Exporter.PackageDetails.self, from: XCTUnwrap(by["manifest.json"]))
        XCTAssertEqual(details.files.count, names.count - 2)
        XCTAssertEqual(details.files.first { $0.message != nil }?.message, 4)
        XCTAssertEqual(details.pageLabels, "P000005 to P\(String(format: "%06d", 4 + (made.pages ?? 0)))")
        // The number on the PDF is that of the spreadsheet beside it.
        let pdf = try XCTUnwrap(PDFDocument(data: XCTUnwrap(by["Messages.pdf"])))
        let last = try XCTUnwrap(pdf.page(at: pdf.pageCount - 1)?.string)
        XCTAssertTrue(last.contains(hex(try XCTUnwrap(by["Messages.csv"]))), last)
        XCTAssertTrue(last.contains("manifest.sha256"))
        XCTAssertEqual(pdf.pageCount, made.pages)
        let columns = String(decoding: try XCTUnwrap(by["Messages.csv"]), as: UTF8.self).components(separatedBy: "\r\n")[0]
        XCTAssertTrue(columns.hasSuffix("Attachment Names"))
        XCTAssertFalse(String(decoding: try XCTUnwrap(by["Export log.txt"]), as: UTF8.self).contains("message 1"))
        XCTAssertFalse(try FileManager.default.contentsOfDirectory(atPath: TemporaryFiles.messages.path).contains { UUID(uuidString: $0) != nil }, "no working folder is left behind")
    }

    func testAPhotoThatIsGoneIsSaidAndNotListed() throws {
        let made = try package(attachments: [0: [SavedAttachment(time: start, file: "gone.jpg", bytes: 9)]])
        let details = try JSONDecoder().decode(Exporter.PackageDetails.self, from: XCTUnwrap(contents(made.url).first { $0.name.hasSuffix("manifest.json") }?.data))
        XCTAssertEqual(details.couldNotBeRead, ["gone.jpg"])
        XCTAssertEqual(try PackageCheck.run([made.url]).result, .allMatch)
    }

    func testALongOneComesInVolumes() throws {
        let made = try package { $0.pagesPerVolume = 20; $0.textSize = .extraLarge }
        XCTAssertTrue(try contents(made.url).contains { $0.name.hasSuffix("/Messages.pdf") }, "short enough for one")
    }

    func testAListLineWithAwkwardNames() {
        let line = Exporter.sumLine(String(repeating: "a", count: 64), "one\ntwo\\three")
        XCTAssertEqual(line, "\\" + String(repeating: "a", count: 64) + "  one\\ntwo\\\\three\n")
        let read = PackageCheck.parse(Data(line.utf8))
        XCTAssertEqual(read.files.map(\.name), ["one\ntwo\\three"])
        XCTAssertEqual(read.odd, 0)
    }

    // MARK: The check

    func testAnUntouchedPackageMatches() throws {
        let made = try package(attachments: [1: [attachment("a.jpg", "one")], 2: [attachment("b.jpg", "two")]])
        let report = try PackageCheck.run([made.url])
        XCTAssertEqual(report.result, .allMatch, PackageCheck.text(report))
        XCTAssertEqual(report.listSHA256, made.manifest)
        XCTAssertEqual(report.matching, 10)
        XCTAssertEqual(report.claims.rows.first?.value, "Trisha")
        XCTAssertEqual(PackageCheck.compare(" " + made.manifest!.uppercased().prefix(8) + " " + made.manifest!.dropFirst(8), with: made.manifest!), .same)
        XCTAssertEqual(PackageCheck.compare(String(repeating: "0", count: 64), with: made.manifest!), .different)
        XCTAssertEqual(PackageCheck.compare(String(made.manifest!.prefix(12)), with: made.manifest!), .incomplete)
    }

    func testOneChangedLetterShows() throws {
        let made = try package()
        let changed = try remade(made.url) { files in
            let at = files.firstIndex { $0.name.hasSuffix("Messages.csv") }!
            files[at].data = Data(String(decoding: files[at].data, as: UTF8.self).replacingOccurrences(of: "message 7", with: "message 8").utf8)
        }
        let report = try PackageCheck.run([changed])
        XCTAssertEqual(report.result, .problems)
        XCTAssertEqual(problems(report), ["Messages.csv": .changed])
    }

    func testRenamedMissingCopiedAndAdded() throws {
        let made = try package(attachments: [1: [attachment("a.jpg", "one")], 2: [attachment("b.jpg", "two")], 3: [attachment("c.jpg", "three")]])
        let changed = try remade(made.url) { files in
            let root = files[0].name.prefix { $0 != "/" }
            files.removeAll { $0.name.hasSuffix("/b.jpg") }
            let at = files.firstIndex { $0.name.hasSuffix("/a.jpg") }!
            files[at].name = "\(root)/attachments/z.jpg"
            files.append(("\(root)/attachments/copy.jpg", files.first { $0.name.hasSuffix("/c.jpg") }!.data))
            files.append(("\(root)/note.txt", Data("new".utf8)))
            files.append(("Messages.csv", Data("beside the folder".utf8)))
        }
        XCTAssertEqual(try problems(PackageCheck.run([changed])), [
            "attachments/a.jpg": .renamed(to: "attachments/z.jpg"), "attachments/b.jpg": .missing, "attachments/copy.jpg": .added(copyOf: "attachments/c.jpg"),
            "note.txt": .added(copyOf: nil), "Messages.csv": .added(copyOf: nil),
        ])
    }

    /// Two photos swapped: each is on the list, under the other's name.
    func testTwoNamesSwapped() throws {
        let made = try package(attachments: [1: [attachment("a.jpg", "one")], 2: [attachment("b.jpg", "two")]])
        let changed = try remade(made.url) { files in
            let a = files.firstIndex { $0.name.hasSuffix("/a.jpg") }!, b = files.firstIndex { $0.name.hasSuffix("/b.jpg") }!
            (files[a].data, files[b].data) = (files[b].data, files[a].data)
        }
        XCTAssertEqual(try problems(PackageCheck.run([changed])), ["attachments/a.jpg": .changed, "attachments/b.jpg": .changed])
    }

    /// Two files of one name in the zip, the good one in sight of a program that takes the last.
    func testOneNameTwice() throws {
        let made = try package()
        // The writer refuses to make such a zip, so a name of the same length is changed after.
        let changed = try remade(made.url) { files in
            let csv = files.first { $0.name.hasSuffix("Messages.csv") }!
            files.append((csv.name.replacingOccurrences(of: "Messages.csv", with: "Messagez.csv"), Data("something else".utf8)))
        }
        var data = try Data(contentsOf: changed)
        while let at = data.range(of: Data("Messagez.csv".utf8)) { data.replaceSubrange(at, with: Data("Messages.csv".utf8)) }
        try data.write(to: changed)
        let report = try PackageCheck.run([changed])
        XCTAssertEqual(problems(report)["Messages.csv"], .twice)
        XCTAssertNotEqual(report.result, .allMatch)
        XCTAssertThrowsError(try packed([("a", Data()), ("a", Data())]))
    }

    /// The zip's list has one name, and the file itself another: programs differ in which they use.
    func testAZipThatContradictsItself() throws {
        let made = try package()
        var data = try Data(contentsOf: made.url)
        let first = try XCTUnwrap(data.range(of: Data("Messages.csv".utf8)))
        data.replaceSubrange(first, with: Data("Messagez.csv".utf8))
        try data.write(to: made.url)
        guard case .unreadable? = try problems(PackageCheck.run([made.url]))["Messages.csv"] else { return XCTFail("not seen") }
    }

    /// Bytes no list speaks for: in front, and between the files and the zip's list.
    func testSomethingHiddenInTheZip() throws {
        let small = try packed([("p/a.txt", Data("a".utf8)), ("p/manifest.sha256", Data("\(hex(Data("a".utf8)))  a.txt\n".utf8))])
        XCTAssertEqual(try PackageCheck.run([small]).result, .allMatch)
        var data = try Data(contentsOf: small)
        data.append(Data("after the end".utf8))
        let after = folder.appending(path: "after.zip")
        try data.write(to: after)
        XCTAssertEqual(try PackageCheck.run([after]).result, .problems)
        XCTAssertFalse(try PackageCheck.run([after]).warnings.isEmpty)
    }

    /// A zip made by hand, one field at a time, so each hiding place can be used.
    private struct Raw {
        var name: String
        var data = Data()
        /// The size and sum the zip says, when they aren't the true ones.
        var said: Int?
        var crc: UInt32?
        var localExtra = Data(), extra = Data(), comment = Data()
    }

    private func raw(_ files: [Raw]) throws -> URL {
        func numbers(_ values: [(value: Int, count: Int)]) -> Data {
            Data(values.flatMap { value, count in (0..<count).map { UInt8(truncatingIfNeeded: value >> (8 * $0)) } })
        }
        func crc32(_ data: Data) -> UInt32 {
            ~data.reduce(~UInt32(0)) { crc, byte in (0..<8).reduce(crc ^ UInt32(byte)) { value, _ in value & 1 == 1 ? value >> 1 ^ 0xEDB8_8320 : value >> 1 } }
        }
        var body = Data(), list = Data()
        for file in files {
            let name = Data(file.name.utf8), crc = Int(file.crc ?? crc32(file.data)), size = file.said ?? file.data.count
            let common = numbers([(0x0800, 2), (0, 2), (0, 4), (crc, 4), (file.data.count, 4), (size, 4), (name.count, 2)])
            for part in [numbers([(0x0201_4B50, 4), (20, 2), (20, 2)]), common, numbers([(file.extra.count, 2), (file.comment.count, 2), (0, 8), (body.count, 4)]),
                         name, file.extra, file.comment] { list.append(part) }
            for part in [numbers([(0x0403_4B50, 4), (20, 2)]), common, numbers([(file.localExtra.count, 2)]), name, file.localExtra, file.data] { body.append(part) }
        }
        let end = numbers([(0x0605_4B50, 4), (0, 4), (files.count, 2), (files.count, 2), (list.count, 4), (body.count, 4), (0, 2)])
        let target = folder.appending(path: "\(UUID().uuidString).zip")
        try (body + list + end).write(to: target)
        return target
    }

    /// Everywhere in a zip, outside the files, that something can be put.
    func testEveryHidingPlaceInAZipShows() throws {
        let a = Data("a".utf8), files = [Raw(name: "p/a.txt", data: a), Raw(name: "p/manifest.sha256", data: Data("\(hex(a))  a.txt\n".utf8))]
        func field(_ id: Int, _ data: Data) -> Data { Data([UInt8(id & 0xFF), UInt8(id >> 8), UInt8(data.count & 0xFF), UInt8(data.count >> 8)]) + data }
        func result(_ change: (inout [Raw]) -> Void) throws -> PackageCheck.Report {
            var changed = files
            change(&changed)
            return try PackageCheck.run([raw(changed)])
        }
        let letter = Data("a letter".utf8)
        XCTAssertEqual(try result { _ in }.result, .allMatch)
        XCTAssertEqual(try result { $0.append(Raw(name: "p/")) }.result, .allMatch, "a folder is no file")
        for id in [0x5455, 0x7875] { XCTAssertEqual(try result { $0[0].localExtra = field(id, Data(count: 9)); $0[0].extra = field(id, Data(count: 5)) }.result, .allMatch, "dates and owners") }
        // A folder with something packed in it, whether or not the zip owns up to its size.
        for said in [0, letter.count] {
            let report = try result { $0.append(Raw(name: "p/folder/", data: letter, said: said)) }
            guard case .unreadable? = problems(report)["folder/"] else { return XCTFail("\(said) \(PackageCheck.text(report))") }
        }
        guard case .unreadable? = try problems(result { $0.append(Raw(name: "p/folder/", crc: 7)) })["folder/"] else { return XCTFail("a sum of something") }
        // A remark on a file, and notes for other programs.
        XCTAssertEqual(try result { $0[0].comment = letter }.result, .problems)
        XCTAssertEqual(try result { $0[0].localExtra = field(0xBEEF, letter) }.result, .problems)
        XCTAssertEqual(try result { $0[0].extra = field(0xBEEF, letter) }.result, .problems)
        XCTAssertEqual(try result { $0[0].localExtra = field(0x5455, Data(count: 400)) }.result, .problems, "longer than any date")
        XCTAssertEqual(try result { $0[0].localExtra = Data([1, 2, 3]) }.result, .problems, "no field at all")
        // Another name for the same file, which some programs go by.
        func path(_ name: String) -> Data { field(0x7075, Data([1, 0, 0, 0, 0]) + Data(name.utf8)) }
        XCTAssertEqual(try result { $0[0].extra = path("p/a.txt"); $0[0].localExtra = path("p/a.txt") }.result, .allMatch)
        for other in [path("p/b.txt")] {
            guard case .unreadable? = try problems(result { $0[0].extra = other })["a.txt"], case .unreadable? = try problems(result { $0[0].localExtra = other })["a.txt"] else { return XCTFail("another name") }
        }
    }

    /// A true package put inside a false one, and the other way round.
    func testAListSpeaksOnlyForWhatIsUnderIt() throws {
        let a = Data("a".utf8), bad = Data("b".utf8), list = Data("\(hex(a))  a.txt\n".utf8)
        let inside = try packed([("a.txt", bad), ("manifest.sha256", list), ("true/a.txt", a), ("true/manifest.sha256", list)])
        XCTAssertEqual(try problems(PackageCheck.run([inside])), ["a.txt": .changed, "true/a.txt": .added(copyOf: "a.txt"), "true/manifest.sha256": .added(copyOf: nil)])
        let beside = try packed([("one/a.txt", a), ("one/manifest.sha256", list), ("two/a.txt", bad), ("two/manifest.sha256", list)])
        XCTAssertEqual(try PackageCheck.run([beside]).result, .severalLists(["one/manifest.sha256", "two/manifest.sha256"]))
        // One deeper than the list says is not the one on the list.
        let deeper = try packed([("p/manifest.sha256", list), ("p/x/a.txt", a)])
        XCTAssertEqual(try problems(PackageCheck.run([deeper])), ["a.txt": .renamed(to: "x/a.txt")])
    }

    func testAListCantReachOutsideOrRepeatItself() throws {
        let a = Data("a".utf8), sum = hex(a)
        XCTAssertEqual(PackageCheck.parse(Data("\(sum)  ../a.txt\n\(sum)  /a.txt\nhello\n\(sum)  a.txt\n".utf8)).odd, 3)
        let twice = try packed([("a.txt", a), ("manifest.sha256", Data("\(hex(Data("b".utf8)))  a.txt\n\(sum)  a.txt\n".utf8))])
        XCTAssertEqual(try problems(PackageCheck.run([twice])), ["a.txt": .twice])
        XCTAssertEqual(try PackageCheck.run([packed([("a.txt", a), ("manifest.sha256", Data())])]).result, .problems)
    }

    /// A package someone else made matches its own list. Only the written number tells.
    func testSomebodyElsesPackage() throws {
        let mine = try package(), theirs = try package { $0.exporter = "Somebody Else" }
        let report = try PackageCheck.run([theirs.url])
        XCTAssertEqual(report.result, .allMatch)
        XCTAssertEqual(PackageCheck.compare(mine.manifest!, with: report.listSHA256!), .different)
        XCTAssertTrue(PackageCheck.explanation(report).contains("doesn't say who made it"))
    }

    func testTheTwoListsMustAgree() throws {
        let made = try package()
        let changed = try remade(made.url) { files in
            let json = files.firstIndex { $0.name.hasSuffix("manifest.json") }!, list = files.firstIndex { $0.name.hasSuffix("manifest.sha256") }!
            let old = hex(files[json].data)
            files[json].data = Data(String(decoding: files[json].data, as: UTF8.self).replacingOccurrences(of: "Messages.csv", with: "Letters.csv").utf8)
            files[list].data = Data(String(decoding: files[list].data, as: UTF8.self).replacingOccurrences(of: old, with: hex(files[json].data)).utf8)
        }
        let report = try PackageCheck.run([changed])
        XCTAssertEqual(report.result, .problems)
        XCTAssertTrue(report.problems.isEmpty && report.warnings.contains { $0.contains("two lists") }, PackageCheck.text(report))
    }

    // MARK: Folders and single files

    private func unzipped(_ url: URL) throws -> URL {
        let target = folder.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        for file in try contents(url) {
            let place = target.appending(path: file.name)
            try FileManager.default.createDirectory(at: place.deletingLastPathComponent(), withIntermediateDirectories: true)
            try file.data.write(to: place)
        }
        return target.appending(path: try FileManager.default.contentsOfDirectory(atPath: target.path)[0])
    }

    func testAFolderAndSingleFiles() throws {
        let made = try package(attachments: [1: [attachment("a.jpg", "one")]]), root = try unzipped(made.url)
        XCTAssertEqual(try PackageCheck.run([root]).result, .allMatch)
        let macs = root.appending(path: ".DS_Store"), real = Data([0, 0, 0, 1]) + Data("Bud1".utf8) + Data(count: 6_140)
        for data in [Data(), real] {
            try data.write(to: macs)
            XCTAssertEqual(try PackageCheck.run([root]).result, .allMatch, "a Mac's own file is told apart")
        }
        for data in [Data("a letter under a Mac's name".utf8), real + Data(count: 2 << 20)] {
            try data.write(to: macs)
            XCTAssertEqual(try problems(PackageCheck.run([root])), [".DS_Store": .added(copyOf: nil)], "only named like one")
        }
        try FileManager.default.removeItem(at: macs)
        try Data("x".utf8).write(to: root.appending(path: ".hidden"))
        XCTAssertEqual(try problems(PackageCheck.run([root])), [".hidden": .added(copyOf: nil)])
        try FileManager.default.createSymbolicLink(at: root.appending(path: "link"), withDestinationURL: root.appending(path: "Messages.csv"))
        guard case .unreadable? = try problems(PackageCheck.run([root]))["link"] else { return XCTFail("a link is not a file") }

        let list = root.appending(path: "manifest.sha256"), csv = root.appending(path: "Messages.csv"), photo = root.appending(path: "attachments/a.jpg")
        let some = try PackageCheck.run([list, csv, photo])
        XCTAssertEqual(some.result, .pickedMatch, PackageCheck.text(some))
        XCTAssertEqual(some.matching, 2, "a photo is found on the list without its folder")
        let alone = try PackageCheck.run([csv])
        XCTAssertEqual(alone.result, .noList)
        XCTAssertEqual(alone.items.first?.sha256, hex(try Data(contentsOf: csv)))
        try Data("changed".utf8).write(to: photo)
        XCTAssertEqual(try problems(PackageCheck.run([list, photo])), ["attachments/a.jpg": .changed])
    }

    /// What can't be looked at was not checked, and is no match.
    func testAFolderThatCantBeOpened() throws {
        let root = try unzipped(try package().url), shut = root.appending(path: "shut", directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: shut, withIntermediateDirectories: true)
        try Data("out of sight".utf8).write(to: shut.appending(path: "letter.txt"))
        try FileManager.default.setAttributes([.posixPermissions: 0], ofItemAtPath: shut.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: shut.path) }
        guard case .unreadable? = try problems(PackageCheck.run([root]))["shut"] else { return XCTFail("not said") }
    }

    /// The zip of a PDF in volumes has the older kind of list.
    func testTheManifestOfAPDFIsReadToo() throws {
        let url = try Exporter.pdf(document { $0.format = .pdf; $0.manifest = true; $0.caseName = "x\nFor shasum -a 256 -c:" }) { _ in }
        defer { try? FileManager.default.removeItem(at: url) }
        let report = try PackageCheck.run([url])
        XCTAssertEqual(report.result, .allMatch, PackageCheck.text(report))
        XCTAssertEqual(report.matching, 2)
    }

    func testNotAZip() throws {
        let file = folder.appending(path: "a.zip")
        for data in [Data("PK\u{3}\u{4} nothing".utf8), Data(repeating: 0, count: 500), Data("PK\u{5}\u{6}".utf8) + Data(repeating: 0xFF, count: 18)] {
            try data.write(to: file)
            XCTAssertThrowsError(try PackageCheck.run([file]))
        }
        // A true zip cut off anywhere is refused or reported, and never a match. Nor is one
        // damaged anywhere, unless its files are still what they were: the dates, say.
        let text = Data(String(repeating: "abc ", count: 90).utf8), files = [(name: "a.txt", data: text), (name: "manifest.sha256", data: Data("\(hex(text))  a.txt\n".utf8))]
        let sound = try packed(files), whole = try Data(contentsOf: sound)
        XCTAssertEqual(try PackageCheck.run([sound]).result, .allMatch, "undamaged, it matches")
        var refused = 0
        for at in whole.indices {
            var data = whole
            data[at] ^= 0xFF
            try data.write(to: file)
            if (try? PackageCheck.run([file]))?.result == .allMatch {
                let same = try contents(file)
                XCTAssertEqual(same.map(\.name), files.map(\.name), "\(at)")
                XCTAssertEqual(same.map(\.data), files.map(\.data), "\(at)")
            } else { refused += 1 }
            try whole.prefix(at).write(to: file)
            if let report = try? PackageCheck.run([file]) { XCTAssertNotEqual(report.result, .allMatch, "\(at)") }
        }
        XCTAssertGreaterThan(refused, whole.count / 2)
    }

    // MARK: What is said

    func testNothingIsPromised() throws {
        let made = try package(attachments: [1: [attachment("a.jpg", "one")]])
        var words = try contents(made.url).filter { !$0.name.hasSuffix(".pdf") }.map { String(decoding: $0.data, as: UTF8.self) }
        let status: [PackageCheck.Status] = [.matches, .changed, .missing, .notPicked, .added(copyOf: nil), .added(copyOf: "a"), .renamed(to: "b"), .twice, .unreadable("x"), .macLeftover]
        words += status.map(PackageCheck.words) + [PackageCheck.text(try PackageCheck.run([made.url]))]
        for text in words {
            for claim in ["certified", "court-approved", "admissible", "tamper", "authentic", "verified", "proves"] { XCTAssertFalse(text.lowercased().contains(claim), claim) }
        }
    }
}
