import XCTest

/// The cards that ask or warn before a file is made: part of a chat filed under another
/// name, two names and no telling which is the reader, one side missing, next to nothing
/// under the chosen name, a phone whose history stops short, and Shortcuts gone quiet.
/// The test plays the Shortcut, as in AccessibilityTests.
final class ChatChecksTests: ScreenTests {
    private let number = "+1 (555) 010-3000"
    /// One clock for the whole test: a message read twice keeps its date.
    private let now = Date()
    private struct Message { let back: Double; let sender: String; let text: String; let chat: String }

    func testPartOfTheChatUnderAnotherName() throws {
        for textSize in [nil, largest] {
            let tag = textSize == nil ? "" : " AX5"
            let mine = (0..<40).map { Message(back: 3_000 + Double($0) * 120, sender: "Jordan Rivera", text: "mine \($0)", chat: chat) }
            let theirs = (0..<40).map { Message(back: 3_060 + Double($0) * 120, sender: "", text: "theirs \($0)", chat: number) }
            let app = launch(["-ub-clear", "-ub-added", "-ub-token", token], textSize: textSize)
            XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
            try begin(chat)
            _ = try batch(mine + theirs)
            let yes = app.buttons["Yes, add them"]
            XCTAssertTrue(app.staticTexts["Is \(number) also \(chat)?"].waitForExistence(timeout: 10))
            bring(yes, into: app)
            audit(app, "same person" + tag)
            fits(app, "same person" + tag)
            attach(app, "same person" + tag)
            yes.tap()
            XCTAssertTrue(app.staticTexts["Is \(number) also \(chat)?"].waitForNonExistence(timeout: 5))
            // The rest of the phone is empty; then the top is read once more, with both names.
            XCTAssertEqual(try playOut(again: mine + theirs), 1, "the stretch read before the answer is read again")
            XCTAssertTrue(app.buttons["CSV"].waitForExistence(timeout: 10))
            let count = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH '80, messages'")).firstMatch
            XCTAssertTrue(count.exists, "both halves are in the export")
            XCTAssertTrue(app.staticTexts["You sent 40. \(chat) sent 40."].exists)
        }
    }

    /// Stopped while going back over the chat for the added name: what is still missing is
    /// said, and reading on gets it.
    func testStoppedOnTheWayOverTheTopAgain() throws {
        let mine = (0..<40).map { Message(back: 3_000 + Double($0) * 120, sender: "Jordan Rivera", text: "mine \($0)", chat: chat) }
        let theirs = (0..<40).map { Message(back: 3_060 + Double($0) * 120, sender: "", text: "theirs \($0)", chat: number) }
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        try begin(chat)
        _ = try batch(mine + theirs)
        let yes = app.buttons["Yes, add them"]
        XCTAssertTrue(yes.waitForExistence(timeout: 10))
        bring(yes, into: app)
        yes.tap()
        var reply = try batch([]), last = reply["wt"] as? String ?? ""
        while let top = reply["wt"] as? String, top <= last {
            last = top
            if reply["hop"] as? Int == 1 { try begin(chat) }
            reply = try batch([])
        }
        let finish = app.buttons["Finish with these 40"]
        bring(finish, into: app)
        finish.tap()
        let owed = app.staticTexts.matching(NSPredicate(format: "label CONTAINS 'The newest messages from \(number)'")).firstMatch
        XCTAssertTrue(owed.waitForExistence(timeout: 10))
        bring(app.buttons["Keep reading"], into: app)
        attach(app, "stopped over the top")
        app.buttons["Keep reading"].tap()
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        try begin(chat)
        _ = try batch(mine + theirs)
        _ = try playOut(again: [])
        XCTAssertTrue(app.staticTexts["You sent 40. \(chat) sent 40."].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["Keep reading"].exists)
    }

    func testNoMeansNo() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        try begin(chat)
        _ = try batch((0..<40).flatMap { [Message(back: 3_000 + Double($0) * 120, sender: "Jordan Rivera", text: "mine \($0)", chat: chat),
                                          Message(back: 3_060 + Double($0) * 120, sender: "", text: "theirs \($0)", chat: number)] })
        let no = app.buttons["No, someone else"]
        XCTAssertTrue(no.waitForExistence(timeout: 10))
        bring(no, into: app)
        no.tap()
        XCTAssertTrue(no.waitForNonExistence(timeout: 5))
        XCTAssertEqual(try playOut(again: []), 0)
        XCTAssertTrue(app.buttons["CSV"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["No, someone else"].exists)
    }

    func testWhichOneIsYou() throws {
        for textSize in [nil, largest] {
            let tag = textSize == nil ? "" : " AX5"
            let app = launch(["-ub-clear", "-ub-added", "-ub-token", token], textSize: textSize)
            try begin(number)
            _ = try batch((0..<60).map { Message(back: 3_000 + Double($0) * 120, sender: $0 % 3 == 0 ? "Jo Park" : "Bob", text: "m \($0)", chat: number) })
            try post("finalize", [:])
            let me = app.buttons["Jo Park"]
            XCTAssertTrue(me.waitForExistence(timeout: 10))
            bring(me, into: app)
            audit(app, "which one is you" + tag)
            fits(app, "which one is you" + tag)
            attach(app, "which one is you" + tag)
            me.tap()
            XCTAssertTrue(me.waitForNonExistence(timeout: 5))
            XCTAssertTrue(app.staticTexts["You sent 20. \(number) sent 40."].waitForExistence(timeout: 5))
        }
    }

    func testOneNameOnEverything() throws {
        for textSize in [nil, largest] {
            let tag = textSize == nil ? "" : " AX5"
            let app = launch(["-ub-clear", "-ub-added", "-ub-token", token], textSize: textSize)
            try begin(chat)
            _ = try batch((0..<60).map { Message(back: 3_000 + Double($0) * 120, sender: chat, text: "m \($0)", chat: chat) })
            try post("finalize", [:])
            let again = app.buttons["Delete and start again"]
            XCTAssertTrue(again.waitForExistence(timeout: 10))
            bring(again, into: app)
            audit(app, "one name" + tag)
            fits(app, "one name" + tag)
            attach(app, "one name" + tag)
            confirm(app, deleting: "Delete and start again")
            XCTAssertTrue(app.buttons["Start export"].waitForExistence(timeout: 5))
        }
    }

    func testNextToNothingUnderThatName() throws {
        for textSize in [nil, largest] {
            let tag = textSize == nil ? "" : " AX5"
            let app = launch(["-ub-clear", "-ub-added", "-ub-token", token], textSize: textSize)
            try begin(chat)
            var messages = [Message(back: 3_000, sender: chat, text: "hi", chat: chat)]
            for (name, count) in [("Alex", 30), ("Mom", 6)] {
                for index in 0..<count {
                    messages.append(Message(back: 90_000 + Double(index) * 600, sender: index % 2 == 0 ? name : "Jordan Rivera", text: "m \(index)", chat: name))
                }
            }
            _ = try batch(messages)
            try post("finalize", [:])
            let other = app.buttons["Alex (30)"]
            XCTAssertTrue(app.staticTexts["Only 1 message came through as \(chat), of the 37 iPhone handed over."].waitForExistence(timeout: 10))
            bring(other, into: app)
            XCTAssertFalse(app.buttons["Mom (6)"].exists, "someone else's chat is not offered")
            audit(app, "lookalikes" + tag)
            fits(app, "lookalikes" + tag)
            attach(app, "lookalikes" + tag)
        }
    }

    func testThePhonesHistoryStopsShort() throws {
        for textSize in [nil, largest] {
            let tag = textSize == nil ? "" : " AX5"
            let app = launch(["-ub-clear", "-ub-added", "-ub-token", token], textSize: textSize)
            try begin(chat)
            _ = try batch((0..<200).map { Message(back: 3_000 + Double($0) * 8_000, sender: $0 % 2 == 0 ? chat : "Jordan Rivera", text: "m \($0)", chat: chat) })
            XCTAssertEqual(try playOut(again: []), 0)
            let title = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Nearly everything iPhone handed over is from'")).firstMatch
            XCTAssertTrue(title.waitForExistence(timeout: 10))
            bring(title, into: app)
            audit(app, "history edge" + tag)
            fits(app, "history edge" + tag)
            attach(app, "history edge" + tag)
        }
    }

    func testShortcutsGoneQuiet() throws {
        let app = launch(["-ub-clear", "-ub-added", "-ub-token", token])
        XCTAssertTrue(app.staticTexts["Opening Shortcuts"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["Start the run again"].exists)
        let hint = app.buttons["Start the run again"]
        XCTAssertTrue(hint.waitForExistence(timeout: 80), "nothing from Shortcuts for a while")
        bring(hint, into: app)
        audit(app, "opening, quiet")
        attach(app, "opening, quiet")
        try begin(chat)
        XCTAssertTrue(app.buttons["Open Shortcuts"].waitForExistence(timeout: 40), "begun, and waiting on a permission")
        bring(app.buttons["Open Shortcuts"], into: app)
        audit(app, "reading, quiet")
        attach(app, "reading, quiet")
        _ = try batch([Message(back: 3_000, sender: chat, text: "hi", chat: chat)])
        XCTAssertTrue(app.buttons["Open Shortcuts"].waitForNonExistence(timeout: 10))
    }

    // MARK: The Shortcut

    private func begin(_ name: String) throws {
        try post("begin", ["conversationName": name, "recipients": "", "recipientCount": "0", "shortcutVersion": "5", "lastActive": "", "n": "0"])
    }

    private func batch(_ messages: [Message]) throws -> [String: Any] {
        let separator = "\u{241E}"
        return try post("batch", ["n": "\(messages.count)", "t": messages.map { stamp(now.addingTimeInterval(-$0.back)) }.joined(separator: separator),
                                  "s": messages.map(\.sender).joined(separator: separator), "b": messages.map(\.text).joined(separator: separator),
                                  "ty": messages.map { _ in "Message" }.joined(separator: separator), "c": messages.map(\.chat).joined(separator: separator)])
    }

    /// Empty windows to the end of the phone's history, and the messages again whenever the
    /// app goes back to the top. Returns how often it did.
    private func playOut(again messages: [Message]) throws -> Int {
        var reply = try batch([]), returns = 0, last = reply["wt"] as? String ?? ""
        for _ in 0..<400 where reply["next"] as? String == "batch" {
            if reply["hop"] as? Int == 1 { try begin(chat) }
            let top = reply["wt"] as? String ?? ""
            let isBack = top > last
            last = top
            if isBack { returns += 1 }
            reply = try batch(isBack ? messages : [])
        }
        try post("finalize", [:])
        return returns
    }
}
