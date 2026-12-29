import PDFKit
import XCTest
@testable import Unbubble

/// Notes as Unbubble Notes Export 3 posts them, and the files made from them.
final class NotesExportTests: XCTestCase {

    private func body(_ title: String, _ text: String, folder: String = "Notes",
                      created: String = "2026-11-30T14:21:05-06:00", modified: String = "2026-12-01T09:00:00-06:00") -> [String: Any] {
        ["title": title, "body": text, "folder": folder, "created": created, "modified": modified]
    }

    func testReadsANoteAsTheShortcutSendsIt() throws {
        let note = try XCTUnwrap(NotesEngine.note(from: body("Groceries", "Groceries\r\nmilk\r\neggs", folder: "Lists")))
        XCTAssertEqual(note.title, "Groceries")
        XCTAssertEqual(note.text, "Groceries\nmilk\neggs")
        XCTAssertEqual(note.folder, "Lists")
        XCTAssertEqual(note.body, "milk\neggs", "the title line is not written twice")
        XCTAssertEqual(note.created, 1_796_070_065, accuracy: 0.5)
        XCTAssertEqual(note.createdStamp, "2026-11-30T14:21:05-06:00")
        XCTAssertNotNil(note.modified)
    }

    func testANoteWithNothingInItIsNotKept() {
        XCTAssertNil(NotesEngine.note(from: ["title": "", "body": "", "total": 4]))
        XCTAssertNil(NotesEngine.note(from: [:]))
    }

    func testANoteWhoseCreationDateFailsIsKeptUnderItsLastChange() throws {
        let note = try XCTUnwrap(NotesEngine.note(from: body("Odd", "text", created: "")))
        XCTAssertEqual(note.created, note.modified)
    }

    func testTheSameNoteSentTwiceIsRecognised() throws {
        let a = try XCTUnwrap(NotesEngine.note(from: body("A", "one")))
        let again = try XCTUnwrap(NotesEngine.note(from: body("A", "one")))
        let changed = try XCTUnwrap(NotesEngine.note(from: body("A", "one, changed")))
        XCTAssertEqual(NotesEngine.key(a), NotesEngine.key(again))
        XCTAssertNotEqual(NotesEngine.key(a), NotesEngine.key(changed))
    }

    @MainActor func testTheRunLinkSendsToThisPhoneAndComesBack() throws {
        let link = try XCTUnwrap(NotesEngine.runLink(token: "T0K3N")).absoluteString
        XCTAssertTrue(link.hasPrefix("shortcuts://x-callback-url/run-shortcut?"))
        XCTAssertTrue(link.contains("name=Unbubble%20Notes%20Export%203&"))
        XCTAssertTrue(link.contains("text=T0K3N&"))
        XCTAssertTrue(link.contains("x-success=unbubble%3A%2F%2Fnotes%3Frun%3DT0K3N%26result%3Dsuccess"))
        let items = try XCTUnwrap(URLComponents(string: link)?.queryItems)
        XCTAssertEqual(items.first { $0.name == "text" }?.value, "T0K3N")
    }

    func testRecordListsTheDefaultFolderFirstThenOldestFirst() throws {
        let notes = try [
            body("Later", "b", folder: "Work", created: "2026-02-01T10:00:00Z"),
            body("Earlier", "a", folder: "Work", created: "2026-01-01T10:00:00Z"),
            body("Home", "c", folder: "Notes", created: "2026-03-01T10:00:00Z"),
        ].map { try XCTUnwrap(NotesEngine.note(from: $0)) }
        let record = NotesRecord(notes: notes)
        XCTAssertEqual(record.notes.map(\.title), ["Home", "Earlier", "Later"])
        XCTAssertEqual(record.folders.map(\.name), ["Notes", "Work"])
        XCTAssertEqual(record.only(folders: [NotesFolders.key(folder: "Work", account: "")]).notes.count, 2)
    }

    func testCSVHasARowPerNoteAndNoColumnsTheShortcutCannotFill() throws {
        let notes = try [body("=SUM(A1)", "=SUM(A1)\nformula", folder: "Work"), body("Plain", "Plain\ntext")]
            .map { try XCTUnwrap(NotesEngine.note(from: $0)) }
        let url = try NotesExporter.csv(NotesRecord(notes: notes))
        defer { try? FileManager.default.removeItem(at: url) }
        let text = try String(contentsOf: url, encoding: .utf8)
        let lines = text.components(separatedBy: "\r\n").filter { !$0.isEmpty }
        XCTAssertEqual(lines.count, 3)
        XCTAssertTrue(lines[0].hasSuffix("Title,Folder,Created,Modified,Attachments,Words,Text"))
        XCTAssertFalse(lines[0].contains("Pinned"))
        XCTAssertTrue(text.contains("\"'=SUM(A1)\""), "a formula never runs when the file opens")
    }

    func testMarkdownZipHasAFilePerNoteInItsFolder() throws {
        let notes = try [body("Trip", "Trip\nday one", folder: "Travel"), body("Trip", "Trip\nother", folder: "Travel", created: "2026-01-02T00:00:00Z")]
            .map { try XCTUnwrap(NotesEngine.note(from: $0)) }
        let record = NotesRecord(notes: notes)
        let paths = NotesExporter.markdownPaths(record)
        XCTAssertEqual(Set(paths).count, 2, "two notes with one title get two files")
        XCTAssertTrue(paths.allSatisfy { $0.hasPrefix("Travel/") && $0.hasSuffix(".md") })
        let url = try NotesExporter.markdown(record)
        defer { try? FileManager.default.removeItem(at: url) }
        XCTAssertEqual(url.pathExtension, "zip")
        let entries = FilesTests.entries(try Data(contentsOf: url))
        XCTAssertEqual(entries.filter { $0.name.hasSuffix(".md") }.count, 2)
        XCTAssertTrue(entries.allSatisfy { $0.central & 0x0800 != 0 && $0.local & 0x0800 != 0 })
    }

    /// Notes sends a list item as a tab, its mark, a tab and its text: a code block in Markdown.
    func testListsAreLists() {
        XCTAssertEqual(NotesExporter.markdownLists("Pack\n\t◦\tsocks\n\t✓\tpassport\n\t•\tmaybe\n\t\t⁃\tsnorkel\n\t2.\tsecond\nplain\ttab"),
                       "Pack\n- [ ] socks\n- [x] passport\n- maybe\n    - snorkel\n2. second\nplain\ttab")
    }

    /// One title of 70 skin-tone thumbs used to cost everyone their whole file.
    func testATitleTooLongForAFileName() throws {
        let notes = try [body(String(repeating: "👍🏽", count: 70), "x"), body("Plain", "Plain\ntext")].map { try XCTUnwrap(NotesEngine.note(from: $0)) }
        let url = try NotesExporter.markdown(NotesRecord(notes: notes))
        defer { try? FileManager.default.removeItem(at: url) }
        XCTAssertEqual(FilesTests.entries(try Data(contentsOf: url)).filter { $0.name.hasSuffix(".md") }.count, 2)
    }

    func testANoteOfOneLineIsNotMarkedEmpty() throws {
        for (text, isMarked) in [("Buy milk", false), ("", true)] {
            let url = try NotesExporter.pdf(NotesRecord(notes: [try XCTUnwrap(NotesEngine.note(from: body("Buy milk", text)))])) { _ in }
            defer { try? FileManager.default.removeItem(at: url) }
            XCTAssertEqual(PDFDocument(url: url)?.string?.contains(NotesExporter.noText), isMarked)
        }
    }

    /// Notes hands over a locked note's title and keeps its text.
    func testLockedNotesAreCounted() throws {
        var progress = NotesProgress()
        for note in try [body("Locked", ""), body("One line", "One line"), body("Plain", "Plain\ntext")].map({ try XCTUnwrap(NotesEngine.note(from: $0)) }) { progress.add(note) }
        XCTAssertEqual(progress.blank, 1)
        XCTAssertEqual(progress.kept, 3)
        XCTAssertEqual(progress.days.values.reduce(0, +), 3)
    }

    func testAProgressFileFrom13StillReads() throws {
        let old = #"{"token":"t","total":9,"position":4,"folders":{"\u001fNotes":4},"days":{},"words":12,"unread":0,"doneReceived":false,"stoppedEarly":false,"finished":false}"#
        let progress = try JSONDecoder().decode(NotesProgress.self, from: Data(old.utf8))
        XCTAssertEqual(progress.kept, 4)
        XCTAssertNil(progress.blank)
        XCTAssertNil(progress.plan, "it goes on with a plan from the newest note")
    }

    /// A stopped export says what its files hold, and never "the newest ones" when some are missing.
    func testWhatAStoppedExportSays() throws {
        var progress = NotesProgress()
        progress.folders = ["a": 800]
        XCTAssertNil(progress.stoppedText)
        progress.stoppedEarly = true
        progress.total = 2_000
        XCTAssertTrue(try XCTUnwrap(progress.stoppedText).hasSuffix("newest changes first."), "a file from 1.3.2")
        progress.total = nil
        let made = (0..<20).map { 1_789_900_000 - $0 * 86_400 }
        var plan = NotesPlan(now: Date(timeIntervalSince1970: 1_790_000_000))
        plan.arrived(made, count: 20)
        progress.plan = plan
        XCTAssertTrue(try XCTUnwrap(progress.stoppedText).contains("the newest ones"))
        progress.isRestarted = true
        XCTAssertFalse(try XCTUnwrap(progress.stoppedText).contains("the newest ones"))
        progress.isRestarted = nil
        plan.resume(afterLongPause: true)
        progress.plan = plan
        XCTAssertTrue(try XCTUnwrap(progress.stoppedText).contains("since the export was paused may be missing"))
    }
}
