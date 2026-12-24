import XCTest
@testable import Unbubble

/// Who sent what, from shapes seen in real exports (2026-12-12).
final class SidesTests: XCTestCase {
    private func sides(_ labels: [String: Int], _ names: [String], own: Set<String> = [], beside: Sides.Beside = .init()) -> Sides {
        Sides(labels: labels, names: names, own: own, beside: beside)
    }

    /// Job 605c1852: 6,075 messages from two people, every one marked Unknown, because
    /// neither name is exactly the chat's and the chat's recipients weren't known.
    func testAContactWhoseNameIsNotExactlyTheChats() {
        let sides = sides(["jordan reyes": 2_531, "sam lee": 3_544], ["Jordan 😀"])
        XCTAssertEqual(sides.side(of: "Jordan Reyes"), .them)
        XCTAssertEqual(sides.side(of: "Sam Lee"), .me)
    }

    func testTwoNamesNothingTellsApartAreAskedAbout() {
        let unsure = sides(["bob": 400, "jo": 380], ["+1 (555) 010-2000"])
        XCTAssertEqual(unsure.side(of: "Bob"), .unknown)
        XCTAssertEqual(unsure.toAsk, ["bob", "jo"])
        let told = sides(["bob": 400, "jo": 380], ["+1 (555) 010-2000"], own: ["jo"])
        XCTAssertEqual(told.side(of: "Bob"), .them)
        XCTAssertEqual(told.side(of: "Jo"), .me)
        XCTAssertTrue(told.toAsk.isEmpty)
    }

    /// Two people with one surname are not two forms of a name.
    func testASharedSurnameIsNotAMatch() {
        let family = sides(["jordan rivera": 10, "lex": 12], ["Alex Rivera"])
        XCTAssertEqual(family.toAsk, ["lex", "jordan rivera"])
        let matched = sides(["jordan rivera": 10, "alex rivera": 12], ["Alex Rivera"])
        XCTAssertEqual(matched.side(of: "Jordan Rivera"), .me)
        XCTAssertEqual(matched.side(of: "Alex Rivera"), .them)
    }

    /// Job 3bf2eef4: the contact wrote 78 messages from a number missing from their card,
    /// which come with no name, and the file gave them to the reader.
    func testABlankNameBesideTheReadersIsTheContact() {
        var beside = Sides.Beside()
        for i in 0..<40 { beside.add([(Double(i) * 10_000, "sam lee"), (Double(i) * 10_000 + 30, "")]) }
        let labels = ["sam lee": 16_069, "trisha": 16_704, "": 78]
        XCTAssertEqual(sides(labels, ["Trisha"], beside: beside).side(of: ""), .them)
        XCTAssertEqual(sides(labels, ["Trisha"]).side(of: ""), .unknown, "with nothing to go by, never the reader")
        XCTAssertEqual(sides(["+15550102000": 900, "trisha": 1_000, "": 40], ["Trisha"]).side(of: ""), .me, "a reader whose only other label is a number")
        XCTAssertEqual(sides(["": 2_221, "trisha": 3_932], ["Trisha"]).side(of: ""), .me, "a phone that gives the reader no name")
    }

    /// Job f0d4f0e1: no card of the reader's own, so their messages carry their number, then
    /// their email.
    func testTheReadersOwnNumberAndEmail() {
        let sides = sides(["+15550102000": 1_188, "jo@example.com": 77, "trisha": 1_653], ["Trisha"])
        XCTAssertEqual(sides.side(of: "+15550102000"), .me)
        XCTAssertEqual(sides.side(of: "jo@example.com"), .me)
    }

    /// Job 2752f77c: 179 messages under a third name that answer the reader, not the contact.
    func testAThirdNameIsPlacedByWhoItAnswers() {
        var beside = Sides.Beside()
        // The usual back and forth, then bursts where the third name sits among the reader's.
        for i in 0..<400 { beside.add([(Double(i) * 10_000, "jo"), (Double(i) * 10_000 + 20, "jo"), (Double(i) * 10_000 + 40, "trisha"), (Double(i) * 10_000 + 60, "trisha")]) }
        for i in 0..<30 { beside.add([(Double(i) * 10_000, "jo"), (Double(i) * 10_000 + 20, "patricia"), (Double(i) * 10_000 + 40, "jo")]) }
        let labels = ["jo": 27_330, "trisha": 23_120, "patricia": 179]
        XCTAssertEqual(sides(labels, ["Trisha"], beside: beside).side(of: "Patricia"), .them)
        XCTAssertEqual(sides(labels, ["Trisha"]).side(of: "Patricia"), .unknown, "with nothing to go by, nobody is named")
    }

    func testThePhoneSignsTheReaderWithTheContactsName() {
        let sides = sides(["trisha": 3_176], ["Trisha"], own: ["trisha"])
        XCTAssertTrue(sides.oneName)
        XCTAssertEqual(sides.side(of: "Trisha"), .unknown)
    }

    /// A phone that gives the reader no name, and a contact who isn't saved: both blank.
    func testNeitherPersonHasACard() {
        let both = sides(["": 40], ["+1 (555) 010-2000"], own: [""])
        XCTAssertTrue(both.oneName)
        XCTAssertEqual(both.side(of: ""), .unknown)
        XCTAssertEqual(sides(["": 40], ["+1 (555) 010-2000"]).side(of: ""), .them)
        XCTAssertEqual(sides(["": 40, "trisha": 30], ["Trisha"], own: [""]).side(of: ""), .me)
    }

    func testAMessageWithNoUsableSender() {
        let sides = sides(["jo": 5, "trisha": 5, Sides.noSender: 2], ["Trisha"])
        XCTAssertEqual(sides.side(of: Sides.noSender), .unknown)
        XCTAssertEqual(sides.side(of: "jo"), .me)
    }

    // MARK: Groups

    func testAGroupShowsInItsSenders() {
        XCTAssertTrue(Sides.isGroup(labels: ["sam": 4, "alex": 3, "jo": 3], names: ["Sam & Alex"], own: []))
        XCTAssertTrue(Sides.isGroup(labels: ["sam": 4, "alex": 3, "": 5], names: ["Family"], own: [""]))
        XCTAssertFalse(Sides.isGroup(labels: ["sam": 4, "jo": 3], names: ["+1 555 010 2000"], own: []))
    }

    /// Before 1.3.1 any third name, on one message, deleted the export as a group chat.
    func testOneStrayNameIsNotAGroup() {
        XCTAssertFalse(Sides.isGroup(labels: ["trisha": 3_623, "jo": 9_776, "jo m": 1], names: ["Trisha"], own: []))
        XCTAssertFalse(Sides.isGroup(labels: ["trisha": 900, "jo": 800, "patricia": 60], names: ["Trisha"], own: []))
    }
}

/// What the phone's other chats give away.
final class OtherChatsTests: XCTestCase {
    private typealias Passing = OtherChats.Passing

    /// A phone whose reader is "Jo": two saved people, one unsaved, a group and a short code.
    private func phone() -> OtherChats {
        var others = OtherChats()
        others.add([Passing(time: 1, label: "mom", chat: "Mom"), Passing(time: 2, label: "jo", chat: "Mom"),
                    Passing(time: 3, label: "lee", chat: "Lee"), Passing(time: 4, label: "jo", chat: "Lee"),
                    Passing(time: 5, label: "", chat: "+1 (555) 010-7777"), Passing(time: 6, label: "jo", chat: "+1 (555) 010-7777"),
                    Passing(time: 7, label: "mom", chat: "Mom & Lee"), Passing(time: 8, label: "lee", chat: "Mom & Lee"),
                    Passing(time: 9, label: "", chat: "24273")], chosen: [])
        return others
    }

    func testTheReaderIsTheOtherSenderInEveryOneToOneChat() {
        XCTAssertEqual(phone().readers(), ["jo": 3])
    }

    /// The contact writes from a number that isn't on their card: their messages are in a
    /// conversation named by it, with no sender, between the reader's own.
    private func splitChat(own: [Double], theirs: [Double], label: String = "", name: String = "+1 (555) 010-3000") -> OtherChats {
        var others = phone()
        others.add(theirs.map { Passing(time: $0, label: label, chat: name) }, chosen: own.map { ($0, .me) })
        return others
    }

    func testTheMissingHalfIsFound() throws {
        let own = (0..<40).map { Double($0) * 120 }
        let others = splitChat(own: own, theirs: own.map { $0 + 60 })
        let match = try XCTUnwrap(others.missingHalf(names: ["Trisha"], own: ["jo"], refused: []))
        XCTAssertEqual(match.name, "+1 (555) 010-3000")
        XCTAssertEqual(match.count, 40)
        XCTAssertTrue(match.fits)
        XCTAssertNil(others.missingHalf(names: ["Trisha"], own: ["jo"], refused: [OtherChats.mark(match.id)]), "no means no")
        XCTAssertNil(others.missingHalf(names: ["Trisha", "+15550103000"], own: ["jo"], refused: []), "already part of the chat")
    }

    func testAlertsAtOtherTimesAreNotTheMissingHalf() {
        let own = (0..<40).map { Double($0) * 120 }
        XCTAssertNil(splitChat(own: own, theirs: (0..<40).map { 900_000 + Double($0) * 5_000 }).missingHalf(names: ["Trisha"], own: ["jo"], refused: []))
        XCTAssertNil(splitChat(own: own, theirs: [100, 900, 3_000]).missingHalf(names: ["Trisha"], own: ["jo"], refused: []), "three texts from a bank")
    }

    func testAChatWithBothSidesIsMissingNothing() {
        var others = phone()
        let own = (0..<40).map { Double($0) * 120 }
        others.add(own.map { Passing(time: $0 + 60, label: "", chat: "+1 (555) 010-3000") },
                   chosen: own.map { ($0, .me) } + own.map { ($0 + 30, .them) })
        XCTAssertNil(others.missingHalf(names: ["Trisha"], own: ["jo"], refused: []))
    }

    /// The reader's own half can be the one filed elsewhere.
    func testTheReadersHalfIsFoundToo() {
        var others = phone()
        let theirs = (0..<40).map { Double($0) * 120 }
        others.add(theirs.map { Passing(time: $0 + 60, label: "jo", chat: "trisha@example.com") }, chosen: theirs.map { ($0, .them) })
        XCTAssertEqual(others.missingHalf(names: ["Trisha"], own: ["jo"], refused: [])?.name, "trisha@example.com")
    }

    func testANumberSignedWithTheContactsNameIsTheContact() {
        var others = phone()
        others.add([Passing(time: 1, label: "trisha", chat: "+1 (555) 010-3000"), Passing(time: 2, label: "jo", chat: "+1 (555) 010-3000"),
                    Passing(time: 3, label: "trisha", chat: "Trisha & Lee"), Passing(time: 3, label: "trisha", chat: "Book club")], chosen: [])
        XCTAssertEqual(others.samePerson(names: ["Trisha"], own: ["jo"]), ["+1 (555) 010-3000"], "a group she is in is not her chat")
    }

    /// A group named after its people, one of them only an email, is not one person's number.
    func testAGroupWithAnEmailInItsNameIsNotThePerson() {
        for name in ["Trisha & bob@example.com", "Trisha, bob@example.com & Lee", "Trisha和bob@example.com", "Trisha & +1 (555) 010-3000"] {
            var others = OtherChats()
            others.add((0..<30).map { .init(time: Double($0) * 60, label: ["trisha", "jo", ""][$0 % 3], chat: name) }, chosen: [])
            XCTAssertTrue(others.samePerson(names: ["Trisha"], own: ["jo"]).isEmpty, name)
        }
        XCTAssertTrue(Sides.isHandle("trisha@example.com"))
    }

    /// Finding the contact's second number must not turn the reader's blank messages into theirs.
    func testASecondNumberLeavesTheReaderAlone() {
        let labels = ["trisha": 3_932, "": 2_221], names = ["Trisha", "+1 (555) 010-3000"]
        XCTAssertEqual(Sides(labels: labels, names: names).side(of: ""), .me)
        let own = Sides(labels: labels, names: names, own: [""])
        XCTAssertEqual(own.side(of: ""), .me)
        XCTAssertFalse(own.oneName)
        // With the reader's name in the chat, a blank is the contact writing from that number.
        XCTAssertEqual(Sides(labels: ["trisha": 50, "jo": 90, "": 70], names: names).side(of: ""), .them)
    }

    func testLookalikesPutTheSameNameFirst() {
        var others = phone()
        others.add((0..<9).map { Passing(time: Double($0), label: $0 % 2 == 0 ? "jordan reyes" : "jo", chat: "Jordan Reyes") }
                   + (0..<30).map { Passing(time: Double($0), label: $0 % 2 == 0 ? "" : "jo", chat: "+1 (555) 010-9000") }, chosen: [])
        XCTAssertEqual(others.lookalikes(names: ["Jordan 😀"], own: ["jo"], refused: []).map(\.name), ["Jordan Reyes", "+1 (555) 010-9000", "+1 (555) 010-7777"])
    }
}

/// When the phone hands over only its newest months.
final class PhoneHistoryTests: XCTestCase {
    private func day(_ back: Int) -> String {
        Exporter.fixed("yyyy-MM-dd").string(from: Date(timeIntervalSince1970: 1_796_000_000 - Double(back) * 86_400))
    }

    /// The shape of one phone's export the day after an iOS update: everything for three
    /// weeks, then a handful of messages over the months before.
    func testARecentEdgeWithStraysBeforeIt() throws {
        var days = Dictionary(uniqueKeysWithValues: (0..<21).map { (day($0), 90) })
        for back in [83, 84, 99, 105, 160] { days[day(back)] = 2 }
        let edge = try XCTUnwrap(PhoneHistory.edge(days))
        XCTAssertEqual(Exporter.fixed("yyyy-MM-dd").string(from: edge), day(20))
        XCTAssertNotNil(PhoneHistory.edge(days, chat: [day(19): 40, day(84): 1]))
        XCTAssertNil(PhoneHistory.edge(days, chat: [day(3): 40]), "this chat began after the edge")
    }

    func testAnOrdinaryPhoneHasNoEdge() {
        XCTAssertNil(PhoneHistory.edge(Dictionary(uniqueKeysWithValues: (0..<1_500).map { (day($0), 20 + $0 % 7) })))
        XCTAssertNil(PhoneHistory.edge(Dictionary(uniqueKeysWithValues: (0..<400).map { (day($0), max(1, 60 - $0 / 5)) })), "thinning out is a life, not an edge")
        XCTAssertNil(PhoneHistory.edge([day(0): 12]))
    }
}

/// An update must not lose the export a reader has on their phone.
final class ProgressFileTests: XCTestCase {
    func testAProgressFileFromAnEarlierVersion() throws {
        let old = #"{"chat":"Trisha","recipients":["Trisha"],"token":"","endMs":1700000000000,"spanMs":1036800000,"emptyMs":0,"density":0.0001,"runRead":12,"runPasses":3,"cleanHop":false,"hopTarget":2000,"read":900,"labels":{"jo":4,"trisha":5},"days":{"2026-12-01":9},"oldest":1,"newest":2,"unread":0,"capped":0,"finished":true,"files":{"windows":[{"from":1,"to":2}],"index":0,"tries":0,"skipped":0,"saved":0,"bytes":0,"runBytes":0,"runWindows":0,"stoppedEarly":false}}"#
        let progress = try JSONDecoder().decode(ExportProgress.self, from: Data(old.utf8))
        XCTAssertEqual(progress.chat, "Trisha")
        XCTAssertEqual(progress.labels, ["jo": 4, "trisha": 5])
        XCTAssertEqual(progress.files?.windows.count, 1)
        XCTAssertTrue(progress.also.isEmpty)
        XCTAssertEqual(progress.sides.side(of: "jo"), .me)
        let again = try JSONDecoder().decode(ExportProgress.self, from: JSONEncoder().encode(progress))
        XCTAssertEqual(again.labels, progress.labels)
    }

    func testTheReadersNameNeedsMoreThanOneChatToSaySo() {
        var progress = ExportProgress()
        progress.chat = "Trisha"
        progress.labels = ["jo": 4, "trisha": 5]
        progress.readers = ["jo": 1]
        XCTAssertTrue(progress.own.isEmpty)
        progress.readers = ["jo": 20, "trisha": 2]
        XCTAssertEqual(progress.own, ["jo"], "two odd chats don't make the contact the reader")
        progress.readers = ["trisha": 6]
        XCTAssertTrue(progress.sides.oneName)
    }

    func testAStretchThatStopsARunIsTakenApart() {
        let windows = FilePass.apart(times: [100.4, 101.2, 500, 2_000.9])
        XCTAssertEqual(windows, [.init(from: 1_998_000, to: 2_002_000), .init(from: 498_000, to: 502_000), .init(from: 98_000, to: 103_000)])
    }
}
