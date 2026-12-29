import XCTest
@testable import Unbubble

/// What is chosen for a file is kept, falls back by itself, and starts out as today's files.
final class ExportOptionsTests: XCTestCase {
    private var folder: URL!
    private var defaults: UserDefaults!
    private let suite = "unbubble.options.tests"

    override func setUpWithError() throws {
        folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defaults = UserDefaults(suiteName: suite)
        defaults.removePersistentDomain(forName: suite)
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: folder)
        defaults.removePersistentDomain(forName: suite)
    }

    func testNothingChosenIsTodaysFile() {
        let options = ExportOptions.remembered(folder: folder, defaults: defaults, region: .unitedStates)
        XCTAssertEqual(options, ExportOptions())
        XCTAssertEqual(options.paper.size, CGSize(width: 612, height: 792))
        XCTAssertEqual(options.textSize.scale, 1)
        XCTAssertEqual(options.footer, [.conversation, .days, .page])
        XCTAssertTrue(options.header.isEmpty && options.people.isEmpty)
        XCTAssertFalse(options.moreColumns || options.includesScheduled)
        XCTAssertNil(options.timeZone)
        XCTAssertNil(options.bates)
    }

    func testAChatKeepsItsCaseAndTheNextOneDoesNotGetIt() {
        var options = ExportOptions()
        options.paper = .a4
        options.moreColumns = true
        (options.caseName, options.caseNumber, options.exhibit) = ("Smith v. Smith", "24-CV-1", "B")
        options.bates = .init(prefix: "S", start: 9)
        options.days = .init(from: "2026-02-01", to: "2026-01-01")
        options.remember(folder: folder, defaults: defaults)
        XCTAssertEqual(ExportOptions.remembered(folder: folder, defaults: defaults), options)

        ExportOptions.forget(folder: folder)
        let next = ExportOptions.remembered(folder: folder, defaults: defaults)
        XCTAssertEqual(next, options.forAnyChat)
        XCTAssertEqual(next.paper, .a4)
        XCTAssertTrue(next.moreColumns)
        XCTAssertEqual(next.caseName + next.caseNumber + next.exhibit, "")
        XCTAssertNil(next.bates)
        XCTAssertNil(next.days)
        let kept = String(decoding: defaults.data(forKey: "export.options") ?? Data(), as: UTF8.self)
        XCTAssertFalse(kept.contains("Smith"), "a case name is kept with its chat only")
    }

    /// One value from another version costs that value and nothing else.
    func testAValueNobodyKnowsFallsBackAlone() throws {
        let json = #"{"paper":"papyrus","ink":"blackAndWhite","footer":["page","moon"],"bates":{"prefix":"A","digits":"x"},"textSize":4,"new":[1]}"#
        let options = try JSONDecoder().decode(ExportOptions.self, from: Data(json.utf8))
        XCTAssertEqual(options.paper, .letter)
        XCTAssertEqual(options.ink, .blackAndWhite)
        XCTAssertEqual(options.footer, [.page])
        XCTAssertEqual(options.textSize, .standard)
        XCTAssertEqual(options.bates, .init(prefix: "A"))
        XCTAssertEqual(try JSONDecoder().decode(ExportOptions.self, from: Data("{}".utf8)), ExportOptions())
    }

    /// Until somebody chooses, a package says everything about the people and a PDF their names.
    /// "Names only" is a choice too, and stays one.
    func testWhatIsSaidOfThePeopleIsWhatWasChosen() throws {
        var options = ExportOptions()
        options.format = .package
        XCTAssertEqual(options.people, ExportOptions.PersonField.allCases)
        XCTAssertEqual(ExportOptions().usual(.package).forPackage.people, ExportOptions.PersonField.allCases)
        options.format = .pdf
        XCTAssertEqual(options.people, [], "a look at the package changes no PDF")

        options.people = [.contact]
        options.people = []
        XCTAssertEqual(options.preset, .simple, "taken back, it is the usual file again")
        options.format = .package
        XCTAssertEqual(options.people, [])
        XCTAssertEqual(options.forPackage.people, [])
        options.remember(folder: folder, defaults: defaults)
        XCTAssertEqual(ExportOptions.remembered(folder: folder, defaults: defaults).people, [])
        XCTAssertEqual(options.usual(.package).people, ExportOptions.PersonField.allCases, "one tap is still the usual package")

        let kept = try JSONDecoder().decode(ExportOptions.self, from: Data(#"{"format":"package","people":["contact","shoe size"]}"#.utf8))
        XCTAssertEqual(kept.people, [.contact])
    }

    /// Every choice is written down: one left out of the keys would be forgotten without a word.
    func testEveryChoiceIsKept() throws {
        var options = ExportOptions()
        (options.timeZone, options.pagesPerVolume, options.bates, options.people) = ("Asia/Tokyo", 50, .init(), [.contact])
        options.days = .init(from: "2026-01-01", to: "2026-02-01")
        let written = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(options)) as? [String: Any])
        let names = Mirror(reflecting: options).children.compactMap(\.label).map { $0 == "chosenPeople" ? "people" : $0 }
        XCTAssertEqual(Set(written.keys), Set(names))
    }

    func testPageLabels() {
        XCTAssertEqual(ExportOptions.Bates(prefix: "SMITH", start: 123).label(page: 0), "SMITH000123")
        XCTAssertEqual(ExportOptions.Bates(prefix: "", start: 99, digits: 2).label(page: 1), "100", "a number is never cut")
        XCTAssertEqual(ExportOptions.Bates(prefix: "A-", start: -4, digits: 0).label(page: 2), "A-2")
    }

    /// January 5 stays January 5 when the file is written in another time zone.
    func testDaysAreDaysInAnyZone() throws {
        for name in ["Pacific/Kiritimati", "Pacific/Pago_Pago", "America/New_York"] {
            let zone = try XCTUnwrap(TimeZone(identifier: name))
            let dates = try XCTUnwrap(ExportOptions.Days(from: "2026-01-05", to: "2026-01-07").dates(in: zone))
            XCTAssertEqual(ExportOptions.Days(from: dates.from, to: dates.to, zone: zone), .init(from: "2026-01-05", to: "2026-01-07"))
        }
        XCTAssertEqual(ExportOptions.Days(from: "2026-03-01", to: "2026-01-01").from, "2026-01-01")
    }

    func testTheClock() {
        func hour(_ clock: ExportOptions.Clock) -> String {
            let format = DateFormatter()
            format.locale = clock.locale
            format.timeZone = TimeZone(identifier: "UTC")
            format.setLocalizedDateFormatFromTemplate("jmm")
            return format.string(from: Date(timeIntervalSince1970: 15 * 3600))
        }
        XCTAssertNotEqual(hour(.twelve), hour(.twentyFour))
        XCTAssertEqual(ExportOptions.Clock.phone.locale, .current)
    }
}
