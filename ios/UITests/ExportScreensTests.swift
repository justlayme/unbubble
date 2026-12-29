import XCTest

/// The screens 1.4 added, each with the accessibility audit at the usual and the largest text:
/// the export screen, People, the exhibit list, Storage, a package's result, how far back to
/// read, Pause, Skip this stretch and Try the skipped parts again. The test plays the Shortcut.
final class ExportScreensTests: ScreenTests {
    private func finished(_ textSize: String? = nil) throws -> XCUIApplication {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token], textSize: textSize)
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        try play(app, messages: 90, finish: true)
        XCTAssertTrue(app.buttons["CSV"].waitForExistence(timeout: 10))
        return app
    }

    private func open(_ title: String, in app: XCUIApplication) {
        let row = app.buttons[title].firstMatch
        press(row, in: app)
    }

    private func check(_ app: XCUIApplication, _ screen: String) {
        fits(app, screen)
        audit(app, screen)
        attach(app, screen)
    }

    private var preview: NSPredicate { NSPredicate(format: "label CONTAINS 'page' OR label CONTAINS 'row of its own'") }

    private func waitForPreview(_ app: XCUIApplication) -> XCUIElement {
        let caption = app.staticTexts["preview-caption"]
        XCTAssertTrue(caption.waitForExistence(timeout: 10))
        let drawn = expectation(for: preview, evaluatedWith: caption)
        wait(for: [drawn], timeout: 60)
        return caption
    }

    func testTheExportScreen() throws { try exportScreen(nil, tag: "") }
    func testTheExportScreenAtLargestText() throws { try exportScreen(largest, tag: ", AX5") }

    private func exportScreen(_ textSize: String?, tag: String) throws {
        let app = try finished(textSize)
        open("See it first, and choose more", in: app)
        let caption = waitForPreview(app)
        XCTAssertTrue(caption.label.contains("page"), caption.label)
        check(app, "export screen" + tag)
        let court = app.buttons["For court"]
        press(court, in: app)
        XCTAssertTrue(court.isSelected)
        XCTAssertFalse(app.staticTexts.matching(NSPredicate(format: "label CONTAINS[c] 'admissible' OR label CONTAINS[c] 'certified'")).firstMatch.exists)
        for title in ["How it looks", "What it says about the people", "Pages and numbers", "Case details"] { open(title, in: app) }
        check(app, "export screen, every choice" + tag)
        let sheet = app.buttons["For a spreadsheet"]
        press(sheet, in: app)
        XCTAssertTrue(app.buttons["Make the CSV"].waitForExistence(timeout: 5))
        XCTAssertTrue(waitForPreview(app).label.contains("90 messages"))
        // What was chosen is there the next time, and the quick rows don't change with it.
        leave(app, by: "Close")
        open("See it first, and choose more", in: app)
        XCTAssertTrue(app.buttons["For a spreadsheet"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.buttons["For a spreadsheet"].isSelected)
        let make = app.buttons["Make the CSV"]
        press(make, in: app)
        XCTAssertTrue(app.otherElements["ActivityListView"].firstMatch.waitForExistence(timeout: 30) || app.navigationBars.firstMatch.waitForExistence(timeout: 5), "it reaches the share sheet")
    }

    /// The buttons stand at the foot, or on the page in larger text: at every size in one of them.
    func testMakeIsThereAtEveryTextSize() throws {
        defer { XCUIDevice.shared.orientation = .portrait }
        // Only an iPad on its side has room for the choices beside the preview.
        let ways: [UIDeviceOrientation] = UIDevice.current.userInterfaceIdiom == .pad ? [.portrait, .landscapeLeft] : [.portrait]
        for size in [nil, "UICTContentSizeCategoryXL", "UICTContentSizeCategoryXXXL"] {
            let app = try finished(size)
            for way in ways {
                let screen = "export screen, \(size ?? "usual size")" + (way.isLandscape ? ", landscape" : "")
                turn(app, to: way)
                open("See it first, and choose more", in: app)
                _ = waitForPreview(app)
                let make = app.buttons["make-file"]
                if make.waitForExistence(timeout: 5) {
                    bring(make, into: app)
                    XCTAssertTrue(inReach(app, make), "\(screen): the file can be made")
                } else {
                    XCTFail("\(screen): nothing makes the file")
                }
                attach(app, screen)
                leave(app, by: "Close")
            }
            turn(app, to: .portrait)
        }
    }

    func testPrintAndCopy() throws {
        let app = try finished()
        open("See it first, and choose more", in: app)
        _ = waitForPreview(app)
        app.buttons["Copy text"].tap()
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH '90 messages copied'")).firstMatch.waitForExistence(timeout: 10))
        app.buttons["Print"].tap()
        // Apple's print screen names its printer row, or says there is none.
        XCTAssertTrue(app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'Printer' OR label CONTAINS 'Print Options'")).firstMatch.waitForExistence(timeout: 30))
        attach(app, "print")
    }

    func testPeople() throws { try people(nil, tag: "") }
    func testPeopleAtLargestText() throws { try people(largest, tag: ", AX5") }

    private func people(_ textSize: String?, tag: String) throws {
        let app = try finished(textSize)
        open("People", in: app)
        XCTAssertTrue(app.staticTexts["Who is who"].waitForExistence(timeout: 5))
        check(app, "people" + tag)
        let field = app.textFields["their-detail"]
        press(field, in: app)
        field.typeText("not a number\n")
        XCTAssertTrue(app.staticTexts["That is not a phone number or an email."].waitForExistence(timeout: 5))
        // The keyboard is still up, so it can be put right without looking for the box.
        XCTAssertTrue(app.keyboards.firstMatch.waitForExistence(timeout: 3))
        field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: 14) + "alex@example.com\n")
        XCTAssertTrue(app.staticTexts["Added alex@example.com."].waitForExistence(timeout: 5))
        let remove = app.buttons["Remove alex@example.com"]
        XCTAssertTrue(remove.exists)
        check(app, "people, one added" + tag)
        press(remove, in: app)
        XCTAssertFalse(remove.waitForExistence(timeout: 2))
    }

    func testAPackageAndTheExhibitList() throws { try package(nil, tag: "") }
    func testAPackageAndTheExhibitListAtLargestText() throws { try package(largest, tag: ", AX5") }

    private func package(_ textSize: String?, tag: String) throws {
        let app = try finished(textSize)
        open("Evidence package", in: app)
        XCTAssertTrue(app.staticTexts["package-ready"].waitForExistence(timeout: 60))
        XCTAssertTrue(app.staticTexts["sum"].firstMatch.exists)
        check(app, "package" + tag)
        open("Add it to the exhibit list", in: app)
        XCTAssertTrue(app.staticTexts["Added as Exhibit A."].waitForExistence(timeout: 5))
        leave(app)
        // The number stays on the page after the result is closed.
        let sum = app.staticTexts["sum"].firstMatch
        XCTAssertTrue(sum.waitForExistence(timeout: 5))
        open("Exhibit list", in: app)
        XCTAssertTrue(app.staticTexts["1 exhibit"].waitForExistence(timeout: 5))
        check(app, "exhibits" + tag)
        open("Edit or move Exhibit A", in: app)
        app.buttons["Edit"].tap()
        XCTAssertTrue(app.buttons["Save"].waitForExistence(timeout: 5))
        check(app, "edit an exhibit" + tag)
        XCTAssertEqual(unsaidWords(app), [], "every word on the page is told to VoiceOver" + tag)
        app.buttons["Save"].tap()
        XCTAssertTrue(app.staticTexts["1 exhibit"].waitForExistence(timeout: 5))
    }

    func testStorage() throws { try storage(nil, tag: "") }
    func testStorageAtLargestText() throws { try storage(largest, tag: ", AX5") }

    private func storage(_ textSize: String?, tag: String) throws {
        let app = try finished(textSize)
        open("Storage", in: app)
        let total = app.staticTexts["storage-total"]
        XCTAssertTrue(total.waitForExistence(timeout: 5))
        wait(for: [expectation(for: NSPredicate(format: "label CONTAINS 'B'"), evaluatedWith: total)], timeout: 10)
        check(app, "storage" + tag)
        confirm(app, deleting: "Delete the whole export")
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label CONTAINS 'No chat has been read.'")).firstMatch.waitForExistence(timeout: 5)
                      || app.otherElements.matching(NSPredicate(format: "label CONTAINS 'No chat has been read.'")).firstMatch.exists)
        leave(app)
        XCTAssertTrue(app.buttons["Start export"].waitForExistence(timeout: 5))
    }

    func testCheckScreen() throws {
        for size in [nil, largest] {
            let app = launch(["-ub-clear"], textSize: size)
            open("Check an export", in: app)
            XCTAssertTrue(app.staticTexts["Has anything in it changed?"].waitForExistence(timeout: 5))
            check(app, "check" + (size == nil ? "" : ", AX5"))
        }
    }

    /// A month, asked for on the first screen; paused on the way; and said when it is done.
    func testReadingBackAMonthWithAPause() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token, "-ub-idle"])
        open("How far back", in: app)
        app.buttons["1 month"].tap()
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Reading stops at'")).firstMatch.waitForExistence(timeout: 5))
        check(app, "how far back")
        app.buttons["Start export"].tap()
        // Shortcuts comes forward for the run, and this test is the Shortcut.
        Thread.sleep(forTimeInterval: 2)
        app.activate()
        try play(app, messages: 60, finish: false)
        let pause = app.buttons["Pause"]
        XCTAssertTrue(pause.waitForExistence(timeout: 10))
        bring(pause, into: app)
        check(app, "reading with a day to stop at")
        pause.tap()
        XCTAssertTrue(app.staticTexts["Paused"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Resume in Shortcuts"].exists)
        XCTAssertFalse(app.buttons["Skip this stretch"].exists, "nothing is stuck")
        check(app, "paused by the reader")
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Finish with these'")).firstMatch.tap()
        XCTAssertTrue(app.buttons["CSV"].waitForExistence(timeout: 10))
        let further = app.buttons["Read further back"]
        bring(further, into: app)
        XCTAssertTrue(further.exists)
        check(app, "where reading stopped")
    }

    /// Two runs that end on one stretch: it can be skipped, is listed, and can be tried again.
    func testSkippingAStretch() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        try play(app, messages: 60, finish: false)
        let skip = app.buttons["Skip this stretch"]
        // The app gives a quiet run its time before it calls it ended.
        for _ in 0..<12 where !skip.exists { _ = skip.waitForExistence(timeout: 60) }
        guard skip.exists else { return XCTFail("a run that keeps ending never offered to skip") }
        bring(skip, into: app)
        check(app, "stuck on a stretch")
        skip.tap()
        app.buttons["Skip it and go on"].tap()
        Thread.sleep(forTimeInterval: 2)
        app.activate()
        try post("finalize", [:])
        let again = app.buttons["Try the skipped parts again"]
        XCTAssertTrue(again.waitForExistence(timeout: 10))
        bring(again, into: app)
        check(app, "finished with a skipped part")
    }

    /// A page once scrolled a whole screen past its last line and stood there black.
    func testNoPageScrollsIntoNothing() throws {
        for (textSize, tag) in [(nil, ""), (largest, ", AX5")] {
            let app = try finished(textSize)
            for row in ["See it first, and choose more", "People", "Exhibit list", "Storage", "Check an export"] {
                open(row, in: app)
                let bar = app.navigationBars.firstMatch
                XCTAssertTrue(bar.waitForExistence(timeout: 5), row + tag)
                for _ in 0..<(textSize == nil ? 5 : 12) { app.swipeUp(velocity: .fast) }
                Thread.sleep(forTimeInterval: 2)
                XCTAssertTrue(showsSomething(app), "\(row) ends at its last line" + tag)
                attach(app, "end of \(row)" + tag)
                leave(app, by: bar.buttons["Close"].exists ? "Close" : "Done")
            }
        }
    }

    func testTheNewScreensInLandscape() throws {
        defer { XCUIDevice.shared.orientation = .portrait }
        let app = try finished()
        turn(app, to: .landscapeLeft)
        for (row, screen) in [("See it first, and choose more", "export screen"), ("People", "people"), ("Exhibit list", "exhibits"), ("Storage", "storage")] {
            open(row, in: app)
            Thread.sleep(forTimeInterval: 2)
            check(app, screen + ", landscape")
            leave(app, by: app.navigationBars.buttons["Close"].exists ? "Close" : "Done")
        }
    }
}
