import XCTest

/// The ways a reader got stuck before 1.3.1: a start button below the fold, reasons printed
/// off the screen, a file lost by looking at the other tab, one tap that deleted everything,
/// and photos that began again from the top. The test plays the Shortcut.
final class FlowTests: ScreenTests {
    private let now = Date()
    private let separator = "\u{241E}"

    private func begin(_ name: String? = nil) throws -> [String: Any] {
        try post("begin", ["conversationName": name ?? chat, "recipients": "", "recipientCount": "0", "shortcutVersion": "5", "lastActive": "", "n": "0"])
    }

    /// One window: `back` seconds ago, who, and what.
    private func batch(_ messages: [(back: Double, sender: String, text: String)], chat: String? = nil) throws -> [String: Any] {
        func column(_ values: [String]) -> String { values.joined(separator: separator) }
        return try post("batch", ["n": "\(messages.count)", "t": column(messages.map { stamp(now.addingTimeInterval(-$0.back)) }), "s": column(messages.map(\.sender)),
                                  "b": column(messages.map(\.text)), "ty": column(messages.map { _ in "Message" }), "c": column(messages.map { _ in chat ?? self.chat })])
    }

    private func talk(_ count: Int, from back: Double = 3_000, every step: Double = 120) -> [(back: Double, sender: String, text: String)] {
        (0..<count).map { index -> (back: Double, sender: String, text: String) in
            (back + Double(index) * step, index % 2 == 0 ? "Jordan Rivera" : chat, index % 10 == 9 ? "" : "message \(index)")
        }
    }

    func testTheWayInIsInSight() {
        let app = launch(["-ub-clear"])
        XCTAssertTrue(app.buttons["Start export"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.buttons["Start export"].isHittable)
        XCTAssertTrue(app.staticTexts["loopback-notice"].firstMatch.isHittable, "and the 127.0.0.1 notice over it")
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'First time: tap Add Shortcut'")).firstMatch.isHittable)
        attach(app, "first launch")
        app.buttons["Notes"].tap()
        XCTAssertTrue(app.buttons["Start notes export"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Start notes export"].isHittable)
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Turn this on first: Settings'")).firstMatch.isHittable)
        attach(app, "first launch, notes")
    }

    func testWhyAGroupWasRefused() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        _ = try begin("Sam, Alex & Riley")
        let people = ["Sam", "Alex", "Riley", "Jo"]
        _ = try batch((0..<60).map { index -> (back: Double, sender: String, text: String) in (3_000 + Double(index) * 60, people[index % 4], "hi") }, chat: "Sam, Alex & Riley")
        let line = app.staticTexts["error-line"]
        XCTAssertTrue(line.waitForExistence(timeout: 10))
        XCTAssertTrue(line.isHittable, "said where it can be read")
        audit(app, "a group refused")
        attach(app, "a group refused")
    }

    func testDeletingAsksFirst() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        _ = try begin()
        _ = try batch(talk(60))
        let cancel = app.buttons["Cancel and delete"]
        XCTAssertTrue(cancel.waitForExistence(timeout: 10))
        press(cancel, in: app)
        XCTAssertTrue(app.buttons["Delete 60 messages"].waitForExistence(timeout: 5))
        attach(app, "delete asks first")
        // Outside the question, which is the same as no.
        let keep = app.buttons["Keep"]
        if keep.exists { keep.tap() } else { app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.1)).tap() }
        XCTAssertTrue(app.buttons["Finish with these 60"].waitForExistence(timeout: 5), "nothing was lost")
        confirm(app, deleting: "Cancel and delete")
        XCTAssertTrue(app.buttons["Start export"].waitForExistence(timeout: 5))
    }

    /// Deleted from the foot of a long page, an export gives way to the first screen's top.
    func testTheFirstScreenStartsAtItsTop() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        try play(app, messages: 260, finish: true)
        XCTAssertTrue(app.buttons["CSV"].waitForExistence(timeout: 10))
        confirm(app, deleting: "Delete this export and start over")
        XCTAssertTrue(app.buttons["Start export"].waitForExistence(timeout: 10))
        Thread.sleep(forTimeInterval: 1)
        XCTAssertTrue(inReach(app, app.buttons["Messages"]), "the tabs at the top are in sight")
    }

    /// A long PDF takes a while, and the share sheet has to open whatever tab is up by then.
    func testAFileSurvivesTheOtherTab() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        _ = try begin()
        // Long enough that the PDF is still being written when the other tab comes up.
        for part in 0..<72 { _ = try batch(talk(400, from: 3_000 + Double(part) * 400 * 60, every: 60)) }
        try post("finalize", [:])
        let pdf = app.buttons["PDF"]
        XCTAssertTrue(pdf.waitForExistence(timeout: 10))
        press(pdf, in: app)
        // The chat shows photos that haven't been fetched, and a PDF without them is a choice.
        XCTAssertTrue(app.buttons["Add photos and files first"].waitForExistence(timeout: 5))
        app.buttons["Make the PDF without them"].tap()
        XCTAssertTrue(app.progressIndicators["Making your PDF"].waitForExistence(timeout: 5), "the tap shows at once")
        XCTAssertTrue(app.windows.firstMatch.frame.contains(app.progressIndicators["Making your PDF"].frame), "where it can be seen")
        attach(app, "making a PDF")
        // A swipe down on an open share sheet closes it, so stop at the first one that is enough.
        for _ in 0..<6 where !app.buttons["Notes"].isHittable { app.swipeDown(velocity: .fast) }
        XCTAssertTrue(app.progressIndicators["Making your PDF"].exists, "still being made, so the tab changes first")
        app.buttons["Notes"].tap()
        let shown = app.otherElements["ActivityListView"].firstMatch.waitForExistence(timeout: 90) || app.navigationBars.firstMatch.waitForExistence(timeout: 5)
        XCTAssertTrue(shown)
        attach(app, "shared from the other tab")
    }

    /// Stopping a look for photos keeps its place, and going on does not begin again.
    func testPhotosCarryOnWhereTheyStopped() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        _ = try begin()
        // Photos an hour apart, so each has a stretch of its own.
        _ = try batch((0..<60).map { index -> (back: Double, sender: String, text: String) in
            let isPhoto = index % 2 == 0
            return (3_000 + Double(index) * 3_600, isPhoto ? "Jordan Rivera" : chat, isPhoto ? "" : "message \(index)")
        })
        try post("finalize", [:])
        let add = app.buttons["Add photos and files"]
        XCTAssertTrue(add.waitForExistence(timeout: 10))
        press(add, in: app)
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 5))
        var reply = try begin(), seen: [String] = []
        for _ in 0..<5 {
            let from = try XCTUnwrap(reply["wf"] as? String)
            seen.append(from)
            try file(at: try XCTUnwrap(middle(reply)))
            reply = try post("files", ["n": "1"])
        }
        XCTAssertTrue(app.buttons["Stop and keep these"].waitForExistence(timeout: 5))
        app.buttons["Stop and keep these"].tap()
        let rest = app.buttons["Get the rest of the files"]
        XCTAssertTrue(rest.waitForExistence(timeout: 10))
        XCTAssertTrue(app.buttons["CSV with attachments"].exists, "what came is offered")
        // The run still going is sent on its way, and its next file is not an error for it.
        XCTAssertEqual(try post("files", ["n": "1"])["next"] as? String, "finalize")
        try file(at: now.addingTimeInterval(-50_000))
        bring(rest, into: app)
        attach(app, "photos, stopped")
        rest.tap()
        reply = try begin()
        XCTAssertFalse(seen.contains(try XCTUnwrap(reply["wf"] as? String)), "not from the newest again")
        while reply["next"] as? String == "files" {
            try file(at: try XCTUnwrap(middle(reply)))
            reply = try post("files", ["n": "1"])
        }
        try post("finalize", [:])
        let zip = app.buttons["CSV with attachments"]
        XCTAssertTrue(zip.waitForExistence(timeout: 10))
        XCTAssertTrue(app.descendants(matching: .any).matching(NSPredicate(format: "label == 'CSV with attachments'")).firstMatch.exists)
        bring(zip, into: app)
        attach(app, "photos, all of them")
        XCTAssertFalse(app.buttons["Get the rest of the files"].exists)
    }

    /// The bar for a finished file too big for most mail, with every button it has, on the smallest
    /// phone as well: at the largest text it was taller than the screen it was pinned to.
    func testABigFileIsReadyAtEveryTextSize() throws {
        for textSize in [nil, "UICTContentSizeCategoryXXXL", largest] {
            let app = launch(["-ub-clear", "-ub-added", "-ub-token", token], textSize: textSize), tag = textSize ?? "usual text"
            _ = try begin()
            _ = try batch(talk(60))
            try post("finalize", [:])
            // Asked for before its photos are here: the package asks about them, as the PDF does.
            let package = app.buttons["Evidence package"].firstMatch
            XCTAssertTrue(package.waitForExistence(timeout: 10))
            press(package, in: app)
            let first = app.buttons["Add photos and files first"]
            XCTAssertTrue(first.waitForExistence(timeout: 5))
            first.tap()
            XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 5))
            var reply = try begin(), isBig = true
            while reply["next"] as? String == "files" {
                try file(at: try XCTUnwrap(middle(reply)), bytes: isBig ? 24_000_000 : 2_000)
                isBig = false
                reply = try post("files", ["n": "1"])
            }
            try post("finalize", [:])
            let zip = app.buttons["CSV with attachments"].firstMatch
            XCTAssertTrue(zip.waitForExistence(timeout: 10))
            press(zip, in: app)
            XCTAssertTrue(app.otherElements["ActivityListView"].firstMatch.waitForExistence(timeout: 60) || app.navigationBars.firstMatch.waitForExistence(timeout: 5))
            closeShareSheet(app)
            let save = app.buttons["save-to-files"].firstMatch
            XCTAssertTrue(save.waitForExistence(timeout: 10))
            XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label CONTAINS 'too big for many mail services'")).firstMatch.exists)
            fits(app, "a big file ready, \(tag)")
            audit(app, "a big file ready, \(tag)")
            attach(app, "a big file ready, \(tag)")
            for button in [save, app.buttons["share-again"].firstMatch, app.buttons["Done"].firstMatch] {
                bring(button, into: app)
                XCTAssertTrue(button.isHittable, "\(button.label) can be reached, \(tag)")
            }
            press(app.buttons["Done"].firstMatch, in: app)
            XCTAssertFalse(save.waitForExistence(timeout: 2))
        }
    }

    /// A page that is open when a package is finished stays open, and the result follows it.
    func testAFinishedPackageWaitsForTheOpenPage() throws {
        // Held back, so that the page is open first however busy the Mac is.
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token, "-ub-hold", "60"])
        _ = try begin()
        for part in 0..<3 { _ = try batch(talk(400, from: 3_000 + Double(part) * 400 * 60, every: 60)) }
        try post("finalize", [:])
        let package = app.buttons["Evidence package"].firstMatch
        XCTAssertTrue(package.waitForExistence(timeout: 10))
        press(package, in: app)
        app.buttons["Make the evidence package without them"].tap()
        let storage = app.buttons["Storage"].firstMatch
        press(storage, in: app)
        XCTAssertTrue(app.navigationBars["Storage"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.staticTexts["package-ready"].waitForExistence(timeout: 75))
        XCTAssertTrue(app.navigationBars["Storage"].exists, "still the page that was open")
        leave(app)
        XCTAssertTrue(app.staticTexts["package-ready"].waitForExistence(timeout: 10), "it was finished, and waiting")
        XCTAssertTrue(app.descendants(matching: .any)["package-photos"].firstMatch.exists, "and it says what is not in it")
        attach(app, "package without its photos")
    }

    private func middle(_ reply: [String: Any]) -> Date? {
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.dateFormat = "yyyy-MM-dd HH:mm:ss"
        guard let from = (reply["wf"] as? String).flatMap(format.date), let to = (reply["wt"] as? String).flatMap(format.date) else { return nil }
        return Date(timeIntervalSince1970: (from.timeIntervalSince1970 + to.timeIntervalSince1970) / 2)
    }

    private func file(at date: Date, bytes: Int = 2_000) throws {
        var request = URLRequest(url: URL(string: "\(api)/file")!)
        request.httpMethod = "POST"
        for (name, value) in ["X-Unbubble-Token": token, "X-Unbubble-Date": stamp(date), "X-Unbubble-Chat": chat.addingPercentEncoding(withAllowedCharacters: .alphanumerics)!,
                              "X-Unbubble-Name": "IMG_\(Int(date.timeIntervalSince1970)).HEIC"] { request.setValue(value, forHTTPHeaderField: name) }
        request.httpBody = Data(repeating: 7, count: bytes)
        let done = expectation(description: "file")
        var status = 0
        URLSession.shared.dataTask(with: request) { _, response, _ in
            status = (response as? HTTPURLResponse)?.statusCode ?? 0
            done.fulfill()
        }.resume()
        wait(for: [done], timeout: 30)
        XCTAssertEqual(status, 200)
    }

    // MARK: How Shortcuts comes back

    private func comeBack(_ app: XCUIApplication, _ host: String, _ query: String, run: String? = nil) throws {
        // Not app.open, which starts the app over with its launch arguments.
        XCUIDevice.shared.system.open(try XCTUnwrap(URL(string: "unbubble://\(host)?run=\(run ?? token)&result=\(query)")))
        let allow = XCUIApplication(bundleIdentifier: "com.apple.springboard").buttons["Open"]
        if allow.waitForExistence(timeout: 2) { allow.tap() }
    }

    func testAShortcutThatIsNotThere() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        try comeBack(app, "messages", "error&errorDomain=NSCocoaErrorDomain&errorCode=4", run: "an-older-run")
        XCTAssertFalse(app.staticTexts["error-line"].waitForExistence(timeout: 3), "an older run's end is not this one's")
        try comeBack(app, "messages", "error&errorDomain=NSCocoaErrorDomain&errorCode=4")
        let line = app.staticTexts["error-line"]
        XCTAssertTrue(line.waitForExistence(timeout: 10))
        XCTAssertTrue(line.label.hasPrefix("Shortcuts couldn't find Unbubble Export 5"))
        XCTAssertTrue(app.buttons["Start export"].isHittable)
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'First time: tap Add Shortcut'")).firstMatch.exists, "it has to be added")
        audit(app, "no Shortcut")
        attach(app, "no Shortcut")
    }

    /// A run that ends is started again by the app itself. A stretch that took too long is
    /// asked for in smaller pieces; one Shortcuts only lost touch over, as it was.
    func testARunThatEndedGoesOn() throws {
        func span(_ reply: [String: Any]) throws -> TimeInterval {
            let format = DateFormatter()
            format.locale = Locale(identifier: "en_US_POSIX")
            format.dateFormat = "yyyy-MM-dd HH:mm:ss"
            let from = try XCTUnwrap((reply["wf"] as? String).flatMap(format.date)), to = try XCTUnwrap((reply["wt"] as? String).flatMap(format.date))
            return to.timeIntervalSince(from)
        }
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        _ = try begin()
        let asked = try span(try batch(talk(60)))
        try comeBack(app, "messages", "error&errorDomain=NSURLErrorDomain&errorCode=-1004")
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10), "started again without a tap")
        XCTAssertEqual(try span(try begin()), asked, accuracy: 2)
        try comeBack(app, "messages", "error&errorDomain=WFWorkflowErrorDomain&errorCode=7&errorMessage=took%20too%20long")
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        XCTAssertLessThan(try span(try begin()), asked / 3)
        XCTAssertFalse(app.staticTexts["error-line"].exists)
    }

    /// Cancelled before anything was read: back to the start, with nothing to explain.
    func testARunTheReaderCancelled() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        try comeBack(app, "messages", "cancel")
        XCTAssertTrue(app.buttons["Start export"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.staticTexts["error-line"].exists)
    }

    /// iPhone refuses a Shortcut more than a few notes until a setting is on. It used to say
    /// "tap Always Allow", which had nothing to do with it.
    func testTheSettingNotesNeeds() throws {
        let app = launch(["-ub-clear", "-ub-notes-added", "-ub-notes-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        try comeBack(app, "notes", "error&errorDomain=WFSmartPromptErrorDomain&errorCode=1&errorMessage=This%20action%20is%20trying%20to%20share%2011%20Notes%20items")
        let line = app.staticTexts["error-line"]
        XCTAssertTrue(line.waitForExistence(timeout: 10))
        XCTAssertTrue(line.label.contains("Allow Sharing Large Amounts of Data"))
        XCTAssertTrue(app.buttons["Start notes export"].isHittable)
        audit(app, "notes, the setting")
        attach(app, "notes, the setting")
    }

    /// One note edited and one moved while a run was stopped: the files hold each once.
    func testNotesEditedBetweenTwoRuns() throws {
        var notes = (0..<30).map { FakeNote(title: "Note \($0)", body: "Note \($0)\nWords", made: now.addingTimeInterval(-Double($0) * 86_400)) }
        let app = launch(["-ub-clear", "-ub-notes-added", "-ub-notes-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        // Stopped eighteen notes into the first page.
        XCTAssertEqual(try notesPost("next", ["version": "3"])["stop"] as? Int, 0)
        for note in notes.prefix(18) { try notesPost("note", ["title": note.title, "body": note.body, "folder": note.folder, "created": stamp(note.made), "modified": stamp(now)]) }
        try comeBack(app, "notes", "error&errorDomain=NSURLErrorDomain&errorCode=-1004")
        XCTAssertTrue(app.staticTexts["Paused"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.staticTexts["error-line"].label.contains("stay in Shortcuts"))
        attach(app, "notes, paused")
        let resume = app.buttons["Resume in Shortcuts"]
        press(resume, in: app)
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        notes[3].body += " and more"
        notes[5].folder = "Work"
        XCTAssertTrue(try readNotes(notes))
        XCTAssertTrue(app.buttons["Markdown"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH '30, notes'")).firstMatch.exists, "30 notes, not 32")
        attach(app, "notes, resumed and done")
    }

    /// iOS stops Notes when one note holds more than 10 MB, and the run with it (the owner's
    /// iPhone, 2026-12-27). Every other note still comes through, with no tap, and the reader
    /// is told which day the one left out was made.
    func testOneHeavyNoteDoesNotStopTheRest() throws {
        let notes = (0..<60).map { FakeNote(title: "Note \($0)", body: "Note \($0)\nWords", made: now.addingTimeInterval(-Double($0) * 86_400 * 3), isHeavy: $0 == 27) }
        let app = launch(["-ub-clear", "-ub-notes-added", "-ub-notes-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        var runs = 1
        while try !readNotes(notes), runs < 20 {
            runs += 1
            try comeBack(app, "notes", "error&errorDomain=WFLinkErrorDomain&errorCode=1&errorMessage=Notes%20stopped")
            XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10), "it starts again by itself")
            XCTAssertFalse(app.staticTexts["error-line"].exists)
            if runs == 3 { audit(app, "notes, around a heavy note"); attach(app, "notes, around a heavy note") }
        }
        XCTAssertTrue(app.buttons["Markdown"].waitForExistence(timeout: 10), "after \(runs) runs")
        XCTAssertTrue(app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH '59, notes'")).firstMatch.exists)
        let line = app.staticTexts.containing(NSPredicate(format: "label BEGINSWITH %@", "Notes wouldn't hand over every note")).firstMatch
        XCTAssertTrue(line.exists)
        bring(line, into: app)
        audit(app, "notes, one left out")
        attach(app, "notes, one left out")
    }

    /// Shortcuts that fails at everything: the app stops trying, says so and offers to go on.
    func testNotesThatNeverComeStop() throws {
        let app = launch(["-ub-clear", "-ub-notes-added", "-ub-notes-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        let line = app.staticTexts["error-line"], failure = "error&errorDomain=WFLinkErrorDomain&errorCode=1&errorMessage=Notes%20stopped"
        for _ in 0..<20 where !line.exists {
            XCTAssertEqual(try notesPost("next", ["version": "3"])["stop"] as? Int, 0)
            try comeBack(app, "notes", failure)
        }
        XCTAssertTrue(line.waitForExistence(timeout: 10))
        attach(app, "notes that never come")
        // Asked for once more with nothing to show for it, it says so and ends.
        let again = app.buttons["Start the run again"]
        bring(again, into: app)
        again.tap()
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        XCTAssertEqual(try notesPost("next", ["version": "3"])["stop"] as? Int, 0)
        try comeBack(app, "notes", failure)
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        XCTAssertEqual(try notesPost("next", ["version": "3"])["stop"] as? Int, 1)
        XCTAssertTrue(app.staticTexts["No notes came through"].waitForExistence(timeout: 10))
        // With nothing read there are no files and no dates to speak of, only the likely reason.
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format: "label BEGINSWITH %@", "If you did allow it, a single note")).firstMatch.exists)
        XCTAssertFalse(app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "in these files")).firstMatch.exists)
        attach(app, "no notes came through")
    }

    /// Long past the chat's oldest message, finishing is offered and not forced.
    func testALongQuietOffersToFinish() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        _ = try begin()
        var reply = try batch(talk(60))
        let finish = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Nothing from Alex Rivera in the'")).firstMatch
        for _ in 0..<40 where !finish.exists {
            guard reply["next"] as? String == "batch" else { break }
            if reply["hop"] as? Int == 1 { reply = try begin() }
            reply = try batch([])
        }
        XCTAssertTrue(finish.waitForExistence(timeout: 5))
        bring(app.buttons["Keep going"], into: app)
        audit(app, "a long quiet")
        attach(app, "a long quiet")
        app.buttons["Keep going"].tap()
        XCTAssertTrue(finish.waitForNonExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Finish with these 60"].exists)
    }
}
