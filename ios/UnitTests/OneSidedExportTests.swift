import XCTest
@testable import Unbubble

/// A chat that came through with one side: what it is missing, and when that is nothing.
final class OneSidedExportTests: XCTestCase {
    private typealias Quotes = OneSided.Quotes

    func testOneNameOnEverythingAndNothingToGoBy() {
        XCTAssertEqual(OneSided(mine: 0, theirs: 3_176), .unclear)
        XCTAssertEqual(OneSided(mine: 37_285, theirs: 0), .unclear)
        XCTAssertTrue(OneSided.unclear.hidesSides)
    }

    func testAConversationBothPeopleWroteIn() {
        XCTAssertNil(OneSided(mine: 1, theirs: 5_000), "a business answered once")
        XCTAssertNil(OneSided(mine: 1_200, theirs: 900))
        XCTAssertNil(OneSided(mine: 60, theirs: 1))
        XCTAssertNil(OneSided(mine: 300, theirs: 1), "a person who answered once")
        XCTAssertNil(OneSided(mine: 300, theirs: 1, knowsReader: true))
    }

    func testTheFiftyMessageLine() {
        XCTAssertNil(OneSided(mine: 0, theirs: 49))
        XCTAssertNotNil(OneSided(mine: 0, theirs: 50))
        XCTAssertNil(OneSided(mine: 49, theirs: 0))
        XCTAssertNotNil(OneSided(mine: 50, theirs: 0))
        XCTAssertNil(OneSided(mine: 0, theirs: 0))
    }

    func testManyUnresolvedMessagesAreNotThisProblem() {
        XCTAssertNil(OneSided(mine: 0, theirs: 200, unknown: 400))
        XCTAssertNotNil(OneSided(mine: 0, theirs: 200, unknown: 3))
    }

    /// The real failure behind three of four one-sided exports (2026-12-12): 21,142 sent and
    /// 1 received, whose reactions quote 540 messages that are nowhere in the file.
    func testTheOtherHalfIsMissing() {
        let quotes = Quotes(found: 9, missing: 540)
        XCTAssertEqual(OneSided(mine: 21_142, theirs: 1, knowsReader: true, quotes: quotes), .onlyMine)
        XCTAssertEqual(OneSided(mine: 0, theirs: 900, knowsReader: true, quotes: Quotes(found: 0, missing: 30)), .onlyTheirs)
        XCTAssertFalse(OneSided.onlyMine.hidesSides, "the reader's own messages are still theirs")
    }

    /// The other failure: 3,176 messages all "Trisha", and 706 of 710 quotes are in the file.
    func testBothPeopleAreHereUnderOneName() {
        XCTAssertEqual(OneSided(mine: 0, theirs: 3_176, quotes: Quotes(found: 706, missing: 4)), .oneName)
        XCTAssertEqual(OneSided(mine: 10, theirs: 8, oneName: true), .oneName)
        XCTAssertTrue(OneSided.oneName.hidesSides)
    }

    /// Messages nobody answered are a real record, not a fault.
    func testAPersonWhoNeverGotAnAnswer() {
        XCTAssertNil(OneSided(mine: 0, theirs: 312, knowsReader: true))
    }

    func testTheMessageSaysWhereToLook() {
        for kind in [OneSided.oneName, .onlyMine, .onlyTheirs, .unclear, .mixed] {
            XCTAssertTrue(kind.message(chat: "Trisha").contains("Trisha"))
            XCTAssertTrue(kind.message(chat: "").contains("this person"))
            XCTAssertTrue(kind.message(chat: "Trisha").contains("export again"))
        }
        XCTAssertTrue(OneSided.oneName.message(chat: "A").contains("Settings > Apps > Contacts > My Info"))
    }

    func testQuotesAreReadInAnyLanguage() {
        XCTAssertEqual(Quotes.quoted("Loved “See you at 8 tonight”"), ["seeyouat8tonight"])
        XCTAssertEqual(Quotes.quoted("Gefällt „Bis später dann“"), ["bisspäterdann"])
        XCTAssertEqual(Quotes.quoted("「またあしたねおやすみ」を強調しました"), ["またあしたねおやすみ"])
        XCTAssertTrue(Quotes.quoted("Loved an image").isEmpty)
        XCTAssertTrue(Quotes.quoted("Loved “ok”").isEmpty, "too short to know it by")
        XCTAssertTrue(Quotes.quoted("A réagi avec « 😂 » à « On se voit demain »").contains("onsevoitdemain"), "French quotes the emoji first")
        XCTAssertEqual(Quotes.quoted("Loved “She said “come at eight” and left”").first, "shesaidcomeateightandlef")
    }

    private func quotes(_ rows: [(side: Sides.Side, text: String, kind: String)]) -> Quotes {
        var reader = Quotes.Reader()
        for (index, row) in rows.enumerated() {
            reader.add(ExportedMessage(time: Double(index), stamp: "", label: "", text: row.text, kind: row.kind), row.side)
        }
        return reader.quotes
    }

    func testWhoAReactionAnswers() {
        XCTAssertEqual(quotes([(.them, "Are we still on for Friday?", "Message"), (.them, "Loved “Are we still on for Friday?”", "Reaction"),
                               (.them, "Liked “I can pick you up at six”", "Reaction"), (.me, "I can pick you up at six", "Message"),
                               (.me, "Loved “Nobody ever wrote this one”", "Reaction"), (.me, "See you there then", "Message"),
                               (.them, "See you there then", "Message"), (.me, "Loved “See you there then”", "Reaction")]),
                       Quotes(found: 1, other: 1, missing: 1))
    }

    /// Job ae30ce90: both sides are there, but 138 of 203 reactions answer a message by the
    /// person who reacted, against 1 or 2 in 100 everywhere else.
    func testMessagesOnTheWrongSide() {
        XCTAssertEqual(OneSided(mine: 5_000, theirs: 4_800, quotes: Quotes(found: 138, other: 65)), .mixed)
        XCTAssertFalse(OneSided.mixed.hidesSides)
        XCTAssertNil(OneSided(mine: 5_000, theirs: 4_800, quotes: Quotes(found: 9, other: 600)))
        XCTAssertNil(OneSided(mine: 500, theirs: 480, quotes: Quotes(found: 6, other: 2)), "too few to say")
    }
}
