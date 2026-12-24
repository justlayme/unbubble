import XCTest
@testable import Unbubble

/// The loopback receiver only takes a file from the current export's Shortcut.
final class ReceiverSecurityTests: XCTestCase {
    func testNoTokenNoFile() {
        let receiver = LocalReceiver()
        XCTAssertFalse(receiver.accepts(nil))
        XCTAssertFalse(receiver.accepts(""), "an empty token never matches, even with no export running")
    }

    func testOnlyTheCurrentToken() {
        let receiver = LocalReceiver()
        receiver.allow(token: "abc")
        XCTAssertTrue(receiver.accepts("abc"))
        XCTAssertFalse(receiver.accepts("abd"))
        receiver.allow(token: "")
        XCTAssertFalse(receiver.accepts("abc"), "a finished or cleared export takes nothing")
    }

    /// iOS can end the app while it zips, which leaves a whole conversation behind.
    func testOldExportsAreSwept() throws {
        let temporary = URL.temporaryDirectory, manager = FileManager.default
        let half = TemporaryFiles.messages.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        try manager.createDirectory(at: half, withIntermediateDirectories: true)
        let stale = [temporary.appending(path: "Unbubble - Test - 2026.csv"), temporary.appending(path: UUID().uuidString),
                     half.appending(path: "Messages.csv"), TemporaryFiles.notes.appending(path: "Unbubble - Notes.csv")]
        for url in stale { try Data("x".utf8).write(to: url) }
        let other = temporary.appending(path: "not-ours.txt")
        try Data("x".utf8).write(to: other)
        defer { try? manager.removeItem(at: other) }
        TemporaryFiles.sweep()
        for url in stale { XCTAssertFalse(manager.fileExists(atPath: url.path), url.lastPathComponent) }
        XCTAssertTrue(manager.fileExists(atPath: other.path))
    }

    func testDeletingMessagesLeavesNotes() throws {
        let messages = TemporaryFiles.messages.appending(path: "a.csv"), notes = TemporaryFiles.notes.appending(path: "b.csv")
        for url in [messages, notes] { try Data("x".utf8).write(to: url) }
        defer { TemporaryFiles.empty(TemporaryFiles.notes) }
        TemporaryFiles.empty(TemporaryFiles.messages)
        XCTAssertFalse(FileManager.default.fileExists(atPath: messages.path))
        XCTAssertTrue(FileManager.default.fileExists(atPath: notes.path))
    }
}
