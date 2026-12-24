import Foundation

/// Everything the app puts in its temporary folder is in one of these, so deleting an export
/// removes all of it: a finished file waiting for the share sheet, the folder a zip is made
/// from, a file still arriving. Messages and notes are apart, because each is deleted alone.
enum TemporaryFiles {
    static var messages: URL { folder("export-messages") }
    static var notes: URL { folder("export-notes") }
    static var incoming: URL { folder("incoming") }

    private static func folder(_ name: String) -> URL {
        let url = URL.temporaryDirectory.appending(path: name, directoryHint: .isDirectory)
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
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
        for folder in [messages, notes, incoming] { empty(folder) }
        let temporary = URL.temporaryDirectory
        for name in (try? FileManager.default.contentsOfDirectory(atPath: temporary.path)) ?? []
        where name.hasPrefix("Unbubble - ") || name.contains("CoordinatedZipFile") || UUID(uuidString: name) != nil {
            try? FileManager.default.removeItem(at: temporary.appending(path: name))
        }
    }
}
