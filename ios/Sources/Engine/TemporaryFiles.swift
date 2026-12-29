import Foundation

/// Everything the app puts in its temporary folder is in one of these, so deleting an export
/// removes all of it: a finished file waiting for the share sheet, the folder a zip is made
/// from, a file still arriving. Messages and notes are apart, because each is deleted alone.
enum TemporaryFiles {
    static var messages: URL { folder("export-messages") }
    static var notes: URL { folder("export-notes") }
    static var incoming: URL { folder("incoming") }
    /// A copy another app handed over, while it is being checked: each in a folder of its own.
    static var checking: URL { folder("checking") }
    /// Where iOS puts a copy of a file another app opens in this one.
    static var handedOver: URL { URL.documentsDirectory.appending(path: "Inbox", directoryHint: .isDirectory) }

    private static func folder(_ name: String) -> URL {
        let url = URL.temporaryDirectory.appending(path: name, directoryHint: .isDirectory)
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    private static var leftovers: Set<String> = []

    /// Takes a copy iOS put in the Inbox out of it, into a folder that goes when its check is
    /// closed. A file that is the reader's own, opened where it is, is left alone.
    @MainActor static func claim(_ url: URL) -> URL {
        guard isHandedOver(url) else { return url }
        leftovers.remove(url.lastPathComponent)
        let own = checking.appending(path: UUID().uuidString, directoryHint: .isDirectory), target = own.appending(path: url.lastPathComponent)
        do {
            try FileManager.default.createDirectory(at: own, withIntermediateDirectories: true)
            try FileManager.default.moveItem(at: url, to: target)
            return target
        } catch { return url }
    }

    private static func isHandedOver(_ url: URL) -> Bool {
        url.isFileURL && url.deletingLastPathComponent().standardizedFileURL.resolvingSymlinksInPath().path == handedOver.standardizedFileURL.resolvingSymlinksInPath().path
    }

    /// The check of a claimed copy is over. Nothing else is touched.
    static func release(_ url: URL) {
        // It could not be taken out of the Inbox, on a full phone say, and was checked there.
        if isHandedOver(url) { try? FileManager.default.removeItem(at: url) }
        let own = url.deletingLastPathComponent()
        if own.deletingLastPathComponent().standardizedFileURL.path == checking.standardizedFileURL.path { try? FileManager.default.removeItem(at: own) }
    }

    /// Copies left from a check that iOS cut off, which nobody has opened since.
    @MainActor static func sweepHandedOver() {
        for name in leftovers { try? FileManager.default.removeItem(at: handedOver.appending(path: name)) }
        leftovers = []
    }

    /// Empties a folder and leaves it in place.
    static func empty(_ folder: URL) {
        let manager = FileManager.default
        for name in (try? manager.contentsOfDirectory(atPath: folder.path)) ?? [] {
            try? manager.removeItem(at: folder.appending(path: name))
        }
    }

    /// At launch nothing is being made, so anything left was cut off by iOS closing the app,
    /// including the folders iOS itself zips in and the names earlier versions used.
    static func sweep() {
        for folder in [messages, notes, incoming, checking] { empty(folder) }
        // iOS may have started the app to open a file, and put it here before the app ran: what
        // is here now is deleted once the app has had the time to be told of it.
        leftovers = Set((try? FileManager.default.contentsOfDirectory(atPath: handedOver.path)) ?? [])
        let temporary = URL.temporaryDirectory
        for name in (try? FileManager.default.contentsOfDirectory(atPath: temporary.path)) ?? []
        where name.hasPrefix("Unbubble - ") || name.contains("CoordinatedZipFile") || UUID(uuidString: name) != nil {
            try? FileManager.default.removeItem(at: temporary.appending(path: name))
        }
    }
}
