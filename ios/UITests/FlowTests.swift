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
        bring(cancel, into: app)
        cancel.tap()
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
        bring(pdf, into: app)
        pdf.tap()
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
        bring(add, into: app)
        add.tap()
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

    private func middle(_ reply: [String: Any]) -> Date? {
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.dateFormat = "yyyy-MM-dd HH:mm:ss"
        guard let from = (reply["wf"] as? String).flatMap(format.date), let to = (reply["wt"] as? String).flatMap(format.date) else { return nil }
        return Date(timeIntervalSince1970: (from.timeIntervalSince1970 + to.timeIntervalSince1970) / 2)
    }

    private func file(at date: Date) throws {
        var request = URLRequest(url: URL(string: "\(api)/file")!)
        request.httpMethod = "POST"
        for (name, value) in ["X-Unbubble-Token": token, "X-Unbubble-Date": stamp(date), "X-Unbubble-Chat": chat.addingPercentEncoding(withAllowedCharacters: .alphanumerics)!,
                              "X-Unbubble-Name": "IMG_\(Int(date.timeIntervalSince1970)).HEIC"] { request.setValue(value, forHTTPHeaderField: name) }
        request.httpBody = Data(repeating: 7, count: 2_000)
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
        func note(_ index: Int, _ change: String = "", folder: String? = nil) -> [String: String] {
            ["title": "Note \(index)", "body": "Note \(index)\nWords\(change)", "folder": folder ?? "Notes", "total": "30",
             "created": stamp(now.addingTimeInterval(-Double(index) * 86_400)), "modified": stamp(now)]
        }
        let app = launch(["-ub-clear", "-ub-notes-added", "-ub-notes-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        for index in 0..<18 { try notesPost("note", note(index)) }
        try comeBack(app, "notes", "error&errorDomain=NSURLErrorDomain&errorCode=-1004")
        XCTAssertTrue(app.staticTexts["Paused"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.staticTexts["error-line"].label.contains("stay in Shortcuts"))
        attach(app, "notes, paused")
        let resume = app.buttons["Resume in Shortcuts"]
        bring(resume, into: app)
        resume.tap()
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        for index in 0..<30 { try notesPost("note", note(index, index == 3 ? " and more" : "", folder: index == 5 ? "Work" : nil)) }
        try notesPost("done", ["version": "2"])
        XCTAssertTrue(app.buttons["Markdown"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH '30, notes'")).firstMatch.exists, "30 notes, not 32")
        attach(app, "notes, resumed and done")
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
