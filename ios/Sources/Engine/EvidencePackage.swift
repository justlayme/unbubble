import CryptoKit
import Foundation

/// Everything one export can say, in one zip: the PDF, the spreadsheet, JSON, the photos and
/// files, how the export was made, and a list of all of it with the SHA-256 of each. Each file
/// goes into the zip as it is made and is then let go, so a long chat takes no more memory
/// than a short one.
extension Exporter {
    enum PackageName {
        static let list = "manifest.sha256", olderList = "Manifest.txt", details = "manifest.json", readMe = "Read me first.txt", attachments = "attachments/"
    }

    /// `manifest.json`: the list again, with what each file is and where it came from.
    struct PackageDetails: Codable, Sendable {
        struct File: Codable, Sendable, Equatable {
            var file: String
            var bytes: Int
            var sha256: String
            var what: String
            /// For a photo or file: the number of the message it came with, and its own name.
            var message: Int?
            var name: String?
        }

        var format = "unbubble.package", version = 1
        var conversation: String
        var preparedBy, caseName, caseNumber, exhibit: String?
        /// The app and phone that made the package, and what read the messages.
        var madeWith, messagesReadWith, messagesReadAt: String?
        var madeAt: String
        var timeZone: String
        var messages, firstMessageNumber, lastMessageNumber: Int
        var pageLabels: String?
        var files: [File]
        /// Photos and files that were saved with the export and could not be read for this package.
        var couldNotBeRead: [String]
        var about: [String: String]
    }

    static func package(_ document: ExportDocument, progress: @escaping @Sendable (Double) -> Void = { _ in }) throws -> ExportFile {
        guard document.count > 0 else { throw Failure.nothing }
        let options = document.options, name = base(document), url = destination(name + " - package", "zip")
        let work = workFolder()
        defer { try? FileManager.default.removeItem(at: work) }
        do {
            try FileManager.default.createDirectory(at: work, withIntermediateDirectories: true)
            let zip = try ZipWriter(url, zone: document.zone), folder = name + "/", now = Date()
            var files: [PackageDetails.File] = []
            func note(_ added: ZipWriter.Added, _ what: String, message: Int? = nil, name: String? = nil) {
                files.append(.init(file: String(added.name.dropFirst(folder.count)), bytes: added.bytes, sha256: added.sha256, what: what, message: message, name: name))
            }
            /// Into the zip, and off the phone's storage.
            func move(_ source: URL, as name: String, _ what: String) throws {
                note(try zip.add(folder + name, from: source, date: now), what)
                try? FileManager.default.removeItem(at: source)
            }

            let saved = document.record.attachments.sorted { $0.key < $1.key }.flatMap { index, files in files.map { (index: index, file: $0) } }
            let bytes = max(1, saved.reduce(0) { $0 + $1.file.bytes })
            // The PDF is nearly all of the work, unless there are gigabytes of video.
            let share = saved.isEmpty ? 0.9 : 0.9 * 1 / (1 + Double(bytes) / 2_000_000_000)

            let made = try volumes(document, named: "Messages", in: work) { progress(share * $0) }
            for (file, what) in made.files { try move(file, as: file.lastPathComponent, "The record to read and print. \(what)") }
            try move(try csv(document), as: "Messages.csv", "The same messages as a spreadsheet. Its SHA-256 is the one printed in the PDF")
            try move(try json(document), as: "Messages.json", "The same messages for other programs")
            note(try zip.add(folder + "Column guide.txt", Data(columnGuide(document).utf8), date: now), "What each column of the spreadsheet means")
            note(try zip.add(folder + "Export log.txt", Data(ExportLog.text(document.log, zone: document.zone).utf8), date: now), "How the export was made, step by step. It has no message text")
            let encoder = JSONEncoder()
            encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
            note(try zip.add(folder + "Export log.json", try encoder.encode(document.log), date: now), "The same log for other programs")

            var lost: [String] = [], seen: Set<String> = [], done = 0, reported = 0.0
            for (index, file) in saved where seen.insert(file.file).inserted {
                let source = file.url, item = document[index]
                guard FileManager.default.isReadableFile(atPath: source.path) else { lost.append(file.file); continue }
                let added = try zip.add(folder + PackageName.attachments + file.file, from: source, date: item.date, deflates: false) { count in
                    done += count
                    let value = min(1, share + (0.98 - share) * Double(done) / Double(bytes))
                    if value - reported >= 0.005 { reported = value; progress(value) }
                }
                note(added, "Handed over by \(deviceName) with this message", message: item.number, name: file.givenName)
            }

            note(try zip.add(folder + PackageName.readMe, Data(readMe(document, lost: lost).utf8), date: now), "What is here and how to check it")

            let stamp = fixed("yyyy-MM-dd'T'HH:mm:ssxxx", zone: document.zone)
            func given(_ text: String) -> String? { text.isEmpty ? nil : text }
            let details = PackageDetails(
                conversation: document.record.chat, preparedBy: given(options.exporter), caseName: given(options.caseName), caseNumber: given(options.caseNumber),
                exhibit: given(options.exhibit), madeWith: document.madeWith, messagesReadWith: document.readWith, messagesReadAt: document.record.readAt.map(stamp.string), madeAt: stamp.string(from: now),
                timeZone: document.zone.identifier, messages: document.count, firstMessageNumber: document[0].number,
                lastMessageNumber: document[document.count - 1].number, pageLabels: options.bates.map { "\($0.label(page: 0)) to \($0.label(page: made.pages - 1))" },
                files: files, couldNotBeRead: lost,
                about: ["sha256": ExportDocument.hashMeaning,
                        "manifest.sha256": "Lists every file here but itself, this one too, as sha256sum and shasum read it. Its own SHA-256 is shown in Unbubble when the package is made, to be written down apart from the package.",
                        "what": "Everything but the attachments folder was made by Unbubble. The files in it are as \(deviceName) handed them over."])
            note(try zip.add(folder + PackageName.details, try encoder.encode(details), date: now), "This list with more about each file")
            let list = Data(files.map { sumLine($0.sha256, $0.file) }.joined().utf8)
            let manifest = try zip.add(folder + PackageName.list, list, date: now).sha256
            try zip.finish()
            protect(url)
            progress(1)
            return ExportFile(url: url, manifest: manifest, list: PackageName.list, pages: made.pages)
        } catch {
            // Half a package would look like a whole one with files missing.
            try? FileManager.default.removeItem(at: url)
            if case CocoaError.fileWriteOutOfSpace = error { throw Failure.noSpace }
            throw error
        }
    }

    /// One line as sha256sum writes it. A name with a line break or a backslash in it is
    /// marked and spelled out, so it can't pass for two files.
    static func sumLine(_ sum: String, _ name: String) -> String {
        let plain = name.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\n", with: "\\n").replacingOccurrences(of: "\r", with: "\\r")
        return "\(plain == name ? "" : "\\")\(sum)  \(plain)\n"
    }

    private static func readMe(_ document: ExportDocument, lost: [String]) -> String {
        let hasFiles = document.counts.attachments > 0
        var lines = [
            "Messages exported with Unbubble", "Conversation with \(document.record.chat)", "",
            "WHAT IS HERE", "",
            "Messages.pdf: the record to read and print. The first page says what is in it and what is missing. A long record is in several volumes.",
            "Messages.csv: the same messages as a spreadsheet. Column guide.txt says what each column means.",
            "Messages.json: the same messages for other programs.",
        ]
        if hasFiles { lines.append("attachments: the photos and files \(deviceName) handed over, as it handed them over. A photo or video can hold where and when it was taken.") }
        if !lost.isEmpty {
            lines.append("Not here: \(lost.count.formatted()) of the photos and files that the PDF and the spreadsheet name. They could not be read on this \(deviceName) when the package was made. manifest.json names them.")
        }
        lines += [
            "Export log.txt and Export log.json: how the export was made, step by step. They end just before this package was put together.",
            "manifest.sha256: every file here with its SHA-256. manifest.json has the same list, with what each file is.", "",
            "HOW TO CHECK THAT NOTHING HAS CHANGED", "",
            "In Unbubble on an iPhone or iPad: choose Check an export and pick the zip. It works without the internet.",
            "On a Mac: open the zip, open Terminal in the folder, and type shasum -a 256 -c manifest.sha256",
            "On Linux: the same with sha256sum -c manifest.sha256",
            "On Windows, one file at a time: type certutil -hashfile, the file's name and SHA256 in Command Prompt, and compare the answer with manifest.sha256.", "",
            "That shows whether the files still match the list. To know that the list is the one made with this export, work out the SHA-256 of manifest.sha256 itself and compare it with the number that was written down when the export was made. "
                + "Whoever changes a file can make a new list to go with it, but not one with the old number.", "",
            "WHAT THIS CAN'T SHOW", "",
            ExportDocument.hashMeaning,
            "\(deviceName) does not say which messages are its owner's. Unbubble works it out, and the Side Basis column says how for each message.",
        ]
        return lines.joined(separator: "\r\n") + "\r\n"
    }
}
