import Foundation

/// How much of the phone each part of an export takes up.
struct StorageUse: Equatable, Sendable {
    /// The messages themselves, with their place, their log and how files were last made.
    var messages = 0
    var photos = 0
    /// Files that were made and are waiting in the app, whether or not a copy was shared.
    var files = 0
    var notes = 0
    var notesFiles = 0
    var exhibits = 0

    var total: Int { messages + photos + files + notes + notesFiles + exhibits }

    /// Goes through every file there is. Call off the main thread.
    static func measure(export: URL = ExportEngine.folder, notes: URL = NotesEngine.folder, exhibits: URL = ExhibitList.usualURL) -> StorageUse {
        let photos = size(export.appending(path: "attachments", directoryHint: .isDirectory))
        return StorageUse(messages: size(export) - photos, photos: photos, files: [TemporaryFiles.messages, TemporaryFiles.incoming, TemporaryFiles.checking, TemporaryFiles.handedOver].map(size).reduce(0, +),
                          notes: size(notes), notesFiles: size(TemporaryFiles.notes), exhibits: size(exhibits))
    }

    /// A file's size, or that of everything in a folder, hidden files too.
    static func size(_ url: URL) -> Int {
        func bytes(_ url: URL) -> Int { (try? url.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey])).flatMap { $0.isRegularFile == true ? $0.fileSize : nil } ?? 0 }
        guard let inside = FileManager.default.enumerator(at: url, includingPropertiesForKeys: [.fileSizeKey, .isRegularFileKey]) else { return bytes(url) }
        var total = bytes(url)
        for case let file as URL in inside { total += bytes(file) }
        return total
    }

    static func words(_ bytes: Int) -> String { bytes == 0 ? "Nothing" : ByteCountFormatter.string(fromByteCount: Int64(bytes), countStyle: .file) }
}
