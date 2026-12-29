import XCTest

/// Every screen of Unbubble through XCUITest's accessibility audit (VoiceOver labels,
/// hit areas, contrast, Dynamic Type, clipped text), at the default text size and at
/// the largest accessibility size, plus the tasks themselves done by name the way
/// VoiceOver and Voice Control reach them. The Shortcut is played by the test: it posts
/// to the app's local receiver as Unbubble Export 4 would.
final class AccessibilityTests: ScreenTests {

    // MARK: Screens

    func testHome() throws {
        let app = launch(["-ub-clear"])
        XCTAssertTrue(app.staticTexts["Get your messages out of their bubbles."].waitForExistence(timeout: 10))
        // Visible title = accessibility label, so "Tap Start export" works in Voice Control.
        XCTAssertTrue(app.buttons["Start export"].isHittable, "in sight without scrolling")
        XCTAssertTrue(app.staticTexts["From the makers of The Grey Mirror"].exists)
        let step = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH 'Step 2, Pick a conversation'")).firstMatch
        XCTAssertTrue(step.exists, "each step is one element read as Step N, title, detail")
        audit(app, "home")
        attach(app, "home")

        let added = launch(["-ub-clear", "-ub-added"])
        XCTAssertTrue(added.buttons["Add the Shortcut again"].waitForExistence(timeout: 10))
        XCTAssertTrue(added.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH 'Done'")).firstMatch.exists)
        audit(added, "home, Shortcut added")
    }

    func testHomeLargestText() throws {
        let app = launch(["-ub-clear", "-ub-added"], textSize: largest)
        XCTAssertTrue(app.buttons["Start export"].waitForExistence(timeout: 10))
        audit(app, "home at AX5")
        attach(app, "home AX5")
        let again = app.buttons["Add the Shortcut again"]
        for _ in 0..<16 where !again.isHittable { app.swipeUp() }
        XCTAssertTrue(again.isHittable)
        audit(app, "home at AX5, scrolled")
        attach(app, "home AX5 scrolled")
    }

    func testReadingAndFinished() throws {
        try readAndFinish(textSize: nil, tag: "")
    }

    func testReadingAndFinishedLargestText() throws {
        try readAndFinish(textSize: largest, tag: " AX5")
    }

    func testDifferentiateWithoutColor() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-dwc", "-ub-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        try play(app, messages: 260, finish: false)
        XCTAssertTrue(app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH 'History'")).firstMatch.waitForExistence(timeout: 10))
        attach(app, "reading, Differentiate Without Color")
        audit(app, "reading, Differentiate Without Color")
    }

    // MARK: Notes

    /// The Notes screens, played as Unbubble Notes Export 3 would: a page asked for, then one note per request to
    /// 127.0.0.1:47822. Home, reading, stopped early and finished, at the default and the
    /// largest text, and the stop reaching the Shortcut.
    func testNotesScreens() throws {
        for textSize in [nil, largest] {
            let tag = textSize == nil ? "" : " AX5"
            let home = launch(["-ub-clear", "-ub-notes-added"], textSize: textSize)
            XCTAssertTrue(home.buttons["Notes"].waitForExistence(timeout: 10))
            home.buttons["Notes"].tap()
            XCTAssertTrue(home.buttons["Start notes export"].waitForExistence(timeout: 10))
            XCTAssertTrue(home.buttons["Start notes export"].isHittable || textSize != nil, "in sight without scrolling")
            fits(home, "notes home" + tag)
            audit(home, "notes home" + tag)
            attach(home, "notes home" + tag)

            let app = launch(["-ub-clear", "-ub-notes-added", "-ub-notes-token", token], textSize: textSize)
            XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
            let folders = ["Notes", "Work", "Recipes", "Travel"]
            let notes = (0..<40).map { FakeNote(title: "Note \($0)", body: "Note \($0)\nSome words for note number \($0).", folder: folders[$0 % folders.count],
                                                made: Date(timeIntervalSinceNow: -Double($0) * 86400 * 9)) }
            XCTAssertFalse(try readNotes(notes, pages: 1))
            XCTAssertTrue(app.staticTexts["Reading your notes"].waitForExistence(timeout: 10))
            fits(app, "notes reading" + tag)
            audit(app, "notes reading" + tag)
            attach(app, "notes reading" + tag)
            let stop = app.buttons["Stop and use the 20 that arrived"]
            for _ in 0..<8 where !stop.isHittable { app.swipeUp() }
            stop.tap()
            XCTAssertTrue(app.buttons["Markdown"].waitForExistence(timeout: 10))
            // The run still going is told to stop at its next note.
            XCTAssertEqual(try notesPost("note", ["title": "Late", "body": "Late"])["stop"] as? Int, 1)
            fits(app, "notes finished" + tag)
            audit(app, "notes finished" + tag)
            attach(app, "notes finished" + tag)
            let last = app.buttons["Delete this notes export and start over"]
            for _ in 0..<12 where !last.isHittable { app.swipeUp() }
            XCTAssertTrue(last.isHittable, "the end of the notes finished screen is reachable" + tag)
            XCTAssertTrue(app.staticTexts.containing(NSPredicate(format: "label BEGINSWITH 'The export was stopped early.'")).firstMatch.exists)
            audit(app, "notes finished, end" + tag)
            attach(app, "notes finished end" + tag)
        }
    }

    // MARK: Any width

    /// Every screen turned to landscape and back, at the default and largest text:
    /// nothing runs off the side, the column stays readable, and the audit passes.
    func testEveryScreenInLandscape() throws {
        for textSize in [nil, largest] {
            let tag = textSize == nil ? "" : " AX5"
            let app = launch(["-ub-clear", "-ub-added"], textSize: textSize)
            XCTAssertTrue(app.buttons["Start export"].waitForExistence(timeout: 10))
            for orientation in [UIDeviceOrientation.landscapeLeft, .portrait] {
                turn(app, to: orientation)
                fits(app, "home \(orientation.rawValue)" + tag)
                audit(app, "home, orientation \(orientation.rawValue)" + tag)
                attach(app, "home \(orientation.rawValue)" + tag)
            }
            let reading = launch(["-ub-clear", "-ub-added", "-ub-token", token], textSize: textSize)
            turn(reading, to: .landscapeLeft)
            XCTAssertTrue(reading.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
            try play(reading, messages: 260, finish: false)
            XCTAssertTrue(reading.staticTexts["Reading \(chat)"].waitForExistence(timeout: 10))
            fits(reading, "reading landscape" + tag)
            audit(reading, "reading, landscape" + tag)
            attach(reading, "reading landscape" + tag)
            try post("finalize", [:])
            XCTAssertTrue(reading.buttons["CSV"].waitForExistence(timeout: 10))
            fits(reading, "finished landscape" + tag)
            audit(reading, "finished, landscape" + tag)
            attach(reading, "finished landscape" + tag)
            // The finished screen scrolls in landscape down to its last control.
            let last = reading.buttons["Delete this export and start over"]
            // On its side at the largest text the screen is some twenty windows long.
            for _ in 0..<40 where !last.isHittable { reading.swipeUp() }
            XCTAssertTrue(last.isHittable, "the end of the finished screen is reachable" + tag)
            fits(reading, "finished landscape end" + tag)
            audit(reading, "finished, landscape, end" + tag)
            attach(reading, "finished landscape end" + tag)
            XCUIDevice.shared.orientation = .portrait
        }
    }

    /// iPad: the app at the full screen, then resized as Split View sizes it, half and
    /// a third of a landscape screen (iPadOS 26 Windowed Apps, the window dragged by its
    /// corner), at the default and largest text, home and finished screens each.
    func testIPadWidths() throws { try widths(textSize: nil) }
    func testIPadWidthsAtLargestText() throws { try widths(textSize: largest) }

    private func widths(textSize: String?) throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad, "iPad only")
        XCUIDevice.shared.orientation = .landscapeLeft
        let settings = XCUIApplication(bundleIdentifier: "com.apple.Preferences")
        func choose(_ mode: String) {
            // From the Home Screen: opened over another app, it shows the way back to that app
            // where its window's controls would be.
            XCUIDevice.shared.press(.home)
            sleep(1)
            settings.launch()
            let multitasking = settings.staticTexts["Multitasking & Gestures"]
            for _ in 0..<6 where !multitasking.isHittable { settings.tables.firstMatch.swipeUp() }
            multitasking.tap()
            settings.staticTexts[mode].tap()
            sleep(2)
        }
        // Put back even when this fails halfway: the next test would start in windows.
        addTeardownBlock { @MainActor in
            choose("Full Screen Apps")
            settings.terminate()
            XCUIDevice.shared.orientation = .portrait
        }
        choose("Windowed Apps")
        // Closed, not only ended: a window left standing behind the app is audited with it.
        let desk = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let whole = desk.windows.firstMatch.frame
        // A window that fills the screen keeps its controls hidden.
        resize(settings, to: whole.width * 0.7, height: whole.height * 0.8)
        let controls = desk.buttons["window-controls:com.apple.Preferences"]
        XCTAssertTrue(controls.waitForExistence(timeout: 5), "Settings is in a window")
        controls.press(forDuration: 1)
        desk.buttons["Close-button"].tap()
        sleep(1)
        settings.terminate()

        let tag = textSize == nil ? "" : " AX5"
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token], textSize: textSize)
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        try play(app, messages: 260, finish: true)
        XCTAssertTrue(app.buttons["CSV"].waitForExistence(timeout: 10))
        let screen = XCUIApplication(bundleIdentifier: "com.apple.springboard").windows.firstMatch.frame
        // The last two are a folding iPhone's screens in points: the outer one
        // (466 by 678) and the inner one opened out (669 by 951).
        let sizes: [(String, CGSize)] = [
            ("full", screen.size), ("half", CGSize(width: screen.width * 0.5, height: screen.height)),
            ("third", CGSize(width: screen.width / 3, height: screen.height)),
            ("folded 466x678", CGSize(width: 466, height: 678)), ("open 669x951", CGSize(width: 669, height: 951)),
        ].filter {
            // No window is taller than its screen: the inner one takes a 13-inch iPad on its side.
            let fits = $0.1.height <= screen.height
            if !fits { print("WINDOW [\($0.0)\(tag)] is taller than this iPad, not judged here") }
            return fits
        }
        for (name, size) in sizes {
            resize(app, to: size.width, height: size.height)
            let width = Int(app.windows.firstMatch.frame.width)
            print("WINDOW [\(name)\(tag)] \(width) of \(Int(screen.width))")
            fits(app, "iPad \(name) finished" + tag)
            audit(app, "iPad \(name), finished" + tag)
            attach(app, "iPad \(name) finished" + tag)
            let last = app.buttons["Delete this export and start over"]
            for _ in 0..<60 where !inReach(app, last) { scroll(app, down: true) }
            XCTAssertTrue(inReach(app, last), "iPad \(name): the end is reachable" + tag)
            fits(app, "iPad \(name) finished end" + tag)
            attach(app, "iPad \(name) finished end" + tag)
            for _ in 0..<60 where !inReach(app, app.buttons["CSV"]) { scroll(app, down: false) }
        }
        confirm(app, deleting: "Delete this export and start over")
        XCTAssertTrue(app.buttons["Start export"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.buttons["Start export"].isHittable || textSize != nil, "the way in is in sight")
        XCTAssertTrue(inReach(app, app.buttons["Messages"]), "the first screen starts at its top" + tag)
        for (name, size) in sizes.dropFirst(2) {
            resize(app, to: size.width, height: size.height)
            let window = app.windows.firstMatch.frame, tab = app.buttons["Messages"].frame
            XCTAssertGreaterThanOrEqual(tab.minY - window.minY, 66, "iPad \(name): the tabs are clear of the window's buttons" + tag)
            fits(app, "iPad \(name) home" + tag)
            audit(app, "iPad \(name), home" + tag)
            attach(app, "iPad \(name) home" + tag)
        }
        resize(app, to: screen.width, height: screen.height)
    }

    /// Drags the window's bottom-right corner so the window is `width` by `height`, moving it
    /// up first when there is no room below. Fails if the window never gets there, so a
    /// screen is only ever judged at the size it is named for.
    private func resize(_ app: XCUIApplication, to width: CGFloat, height: CGFloat) {
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let origin = springboard.coordinate(withNormalizedOffset: .zero)
        let screen = springboard.windows.firstMatch.frame
        func drag(_ from: CGPoint, _ to: CGPoint) {
            origin.withOffset(CGVector(dx: from.x, dy: from.y))
                .press(forDuration: 0.4, thenDragTo: origin.withOffset(CGVector(dx: to.x, dy: to.y)), withVelocity: .slow, thenHoldForDuration: 0.4)
            sleep(1)
        }
        func there(_ frame: CGRect) -> Bool { abs(frame.width - width) < 12 && abs(frame.height - height) < 40 }
        // A window as tall as the screen grows and shrinks from both sides at once, so it moves
        // twice as far as the finger: each drag is scaled by how far the last one really went.
        var gain = CGSize(width: 1, height: 1)
        for _ in 0..<8 {
            let frame = app.windows.firstMatch.frame
            print("RESIZE to \(Int(width))x\(Int(height)): \(frame)")
            if there(frame) { return }
            if width >= screen.width, height >= screen.height {
                // The window's own Zoom button, from any size and place.
                springboard.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'window-controls'")).firstMatch.press(forDuration: 1)
                springboard.buttons["Zoom-button"].tap()
                sleep(2)
                continue
            }
            if frame.minY + height > screen.height + 20 || frame.minX + width > screen.width + 20 {
                // By the top edge, clear of the window's own controls at its left.
                let grip = CGPoint(x: frame.midX, y: frame.minY + 10)
                drag(grip, CGPoint(x: grip.x - max(0, frame.minX + width - screen.width), y: grip.y - max(0, frame.minY + height - screen.height)))
            }
            let now = app.windows.firstMatch.frame
            let corner = CGPoint(x: now.maxX - 4, y: now.maxY - 4)
            let target = CGPoint(x: min(screen.maxX - 4, corner.x + (width - now.width) / gain.width),
                                 y: min(screen.maxY - 4, corner.y + (height - now.height) / gain.height))
            drag(corner, target)
            let after = app.windows.firstMatch.frame
            func went(_ asked: CGFloat, _ moved: CGFloat, _ last: CGFloat) -> CGFloat {
                abs(asked) < 20 || moved / asked < 0.25 ? last : min(moved / asked, 2)
            }
            gain = CGSize(width: went(target.x - corner.x, after.width - now.width, gain.width),
                          height: went(target.y - corner.y, after.height - now.height, gain.height))
        }
        let frame = app.windows.firstMatch.frame
        XCTAssertTrue(there(frame), "the window is \(Int(frame.width))x\(Int(frame.height)), not \(Int(width))x\(Int(height))")
    }

    // MARK: The export, by name

    private func readAndFinish(textSize: String?, tag: String) throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token], textSize: textSize)
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        audit(app, "opening" + tag)

        try play(app, messages: 260, finish: false)
        XCTAssertTrue(app.staticTexts["Reading \(chat)"].waitForExistence(timeout: 10))
        // Reading progress: the count with what it counts, and the history grid summarised.
        let count = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'messages found'")).firstMatch
        XCTAssertTrue(count.exists)
        let grid = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH 'History'")).firstMatch
        XCTAssertTrue(grid.exists)
        let summary = grid.value as? String ?? ""
        XCTAssertTrue(summary.contains("260 messages"), summary)
        XCTAssertTrue(summary.contains("busiest month"), summary)
        XCTAssertTrue(summary.contains("read back to"), summary)
        XCTAssertTrue(app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH 'You'")).firstMatch.exists)
        XCTAssertTrue(app.buttons["Finish with these 260"].exists)
        audit(app, "reading" + tag)
        attach(app, "reading" + tag)

        try post("finalize", [:])
        XCTAssertTrue(app.buttons["CSV"].waitForExistence(timeout: 10))
        let history = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH 'History'")).firstMatch
        XCTAssertTrue((history.value as? String ?? "").contains("busiest month"))
        for title in ["CSV", "PDF", "Add photos and files", "Open Textimony",
                      "Delete this export and start over"] {
            XCTAssertTrue(app.buttons[title].exists, "\(title) is a button by its visible title")
        }
        // "Open in The Grey Mirror" when that app is on the Simulator, "Get" otherwise.
        XCTAssertTrue(app.buttons["Get The Grey Mirror"].exists || app.buttons["Open in The Grey Mirror"].exists,
                      "The Grey Mirror's card has a button by its visible title")
        XCTAssertEqual(app.buttons["CSV"].value as? String, "Best for The Grey Mirror")
        audit(app, "finished" + tag)
        attach(app, "finished" + tag)
        app.swipeUp()
        audit(app, "finished, scrolled" + tag)
        attach(app, "finished scrolled" + tag)
        app.swipeUp()
        audit(app, "finished, end" + tag)
        attach(app, "finished end" + tag)
        app.swipeDown(); app.swipeDown(); app.swipeDown()

        // Sharing: the CSV, then the PDF, each to the share sheet.
        for title in ["CSV", "PDF"] {
            let button = app.buttons[title]
            if !button.isHittable { app.swipeDown() }
            // The share sheet before it may still be sliding away.
            for _ in 0..<20 where !button.isHittable { Thread.sleep(forTimeInterval: 0.25) }
            button.tap()
            let sheet = app.otherElements["ActivityListView"].firstMatch
            let shown = sheet.waitForExistence(timeout: 30) || app.navigationBars.firstMatch.waitForExistence(timeout: 5)
            XCTAssertTrue(shown, "\(title) reaches the share sheet")
            attach(app, "share \(title)" + tag)
            closeShareSheet(app)
            // The file stays offered at the foot of the screen until the reader is done with it.
            let save = app.buttons["Save to Files"]
            XCTAssertTrue(save.waitForExistence(timeout: 10), "\(title) stays ready to save after the share sheet closes")
            XCTAssertTrue(app.buttons["Share"].exists, "and to share again")
            app.buttons["Done"].tap()
            XCTAssertTrue(app.buttons[title].waitForExistence(timeout: 10))
        }
    }
}
