import CryptoKit
import Foundation

/// Compares a package, or files picked out of one, with the list of SHA-256 that came with
/// them. On this phone, without the internet, and without taking anything out of a zip.
///
/// What it can say is narrow, and it says so: the files match the list beside them, or they
/// don't. Whoever makes a package makes its list too. Only the list's own number, written down
/// when the export was made, ties a package to that export, so the reader can type it in.
enum PackageCheck {
    enum Status: Sendable, Equatable {
        case matches
        case changed
        /// On the list, and not here.
        case missing
        /// On the list, and not among the files the reader picked.
        case notPicked
        /// Here, and not on the list. It may be a copy of a file that is.
        case added(copyOf: String?)
        /// The file on the list is here under another name.
        case renamed(to: String)
        /// More than one file has this name, so there is no telling which one is meant.
        case twice
        case unreadable(String)
        /// Something a Mac adds to zips and folders by itself.
        case macLeftover
    }

    struct Item: Sendable, Equatable, Identifiable {
        let path: String
        let status: Status
        /// The SHA-256 it has here, when it could be read.
        var sha256: String?
        var id: String { "\(path)\u{0}\(status)" }

        var isProblem: Bool {
            switch status {
            case .matches, .notPicked, .macLeftover: false
            default: true
            }
        }
    }

    /// What a package says about itself. Its own words, and only as good as its list.
    struct Claims: Sendable, Equatable {
        var rows: [(label: String, value: String)] = []
        static func == (a: Claims, b: Claims) -> Bool { a.rows.map(\.label) == b.rows.map(\.label) && a.rows.map(\.value) == b.rows.map(\.value) }
    }

    struct Report: Sendable {
        enum Result: Sendable, Equatable {
            /// Everything on the list is here and the same, and nothing else is.
            case allMatch
            /// Everything picked matches. Some of what is on the list was not picked.
            case pickedMatch
            case problems
            /// There is no list to compare with.
            case noList
            /// Several packages, side by side.
            case severalLists([String])
        }

        let name: String
        let result: Result
        let items: [Item]
        /// About the package as a whole.
        var warnings: [String] = []
        /// The list's name and its own SHA-256.
        var list: String?
        var listSHA256: String?
        var claims = Claims()

        var problems: [Item] { items.filter(\.isProblem) }
        var matching: Int { items.count { $0.status == .matches } }
    }

    enum NumberMatch: Equatable, Sendable { case same, different, incomplete }

    enum Failure: LocalizedError {
        case nothing, listTooLong
        var errorDescription: String? {
            switch self {
            case .nothing: "There are no files in it."
            case .listTooLong: "Its list of files is too long to be one of Unbubble's."
            }
        }
    }

    /// Whether the number the reader wrote down is this list's.
    static func compare(_ typed: String, with sum: String) -> NumberMatch {
        let plain = typed.lowercased().filter { !$0.isWhitespace && !"-:.".contains($0) }
        guard plain.count == 64, plain.allSatisfy(\.isHexDigit) else { return .incomplete }
        return plain == sum.lowercased() ? .same : .different
    }

    // MARK: Checking

    /// Something the reader picked, or something in it.
    private struct Found {
        let path: String
        let bytes: UInt64
        var fault: String?
        /// Whether it is what a Mac leaves there by itself, and not only named like it.
        var isMacs = false
        /// Every byte of it, in pieces.
        let read: (_ body: (Data) throws -> Void) throws -> Void
    }

    /// Slow for a large package. Call off the main thread.
    static func run(_ urls: [URL], progress: @escaping @Sendable (Double) -> Void = { _ in }) throws -> Report {
        var found: [Found] = [], warnings: [String] = [], isWhole = true
        let name = urls.count == 1 ? urls[0].lastPathComponent : "\(urls.count.formatted()) files"
        if urls.count == 1, isFolder(urls[0]) {
            found = inside(urls[0])
        } else if urls.count == 1, isZip(urls[0]) {
            let zip = try ZipReader(urls[0])
            for entry in zip.entries where !(entry.isFolder && entry.fault == nil) {
                found.append(Found(path: entry.name, bytes: entry.size, fault: entry.isLink ? "it only points to another file" : nil) { try zip.read(entry, $0) })
            }
            if zip.hasStrayBytes { warnings.append("The zip holds something that is on neither list, its own or Unbubble's. A zip made by Unbubble doesn't. Another program may have packed it again, or something was put in out of sight.") }
        } else {
            isWhole = false
            for url in urls {
                if isFolder(url) { found += inside(url).map { file in Found(path: "\(url.lastPathComponent)/\(file.path)", bytes: file.bytes, fault: file.fault, read: file.read) } }
                else { found.append(file(url, as: url.lastPathComponent)) }
            }
        }
        guard !found.isEmpty else { throw Failure.nothing }
        for index in found.indices { found[index].isMacs = try isMacs(found[index]) }

        let total = Double(max(1, found.reduce(0) { $0 &+ min($1.bytes, 1 << 40) }))
        var done = 0.0, reported = 0.0
        func hash(_ file: Found) throws -> (sum: String?, fault: String?) {
            if let fault = file.fault { return (nil, fault) }
            var hash = SHA256()
            do {
                try file.read { piece in
                    hash.update(data: piece)
                    done += Double(piece.count)
                    if done / total - reported >= 0.005 { reported = done / total; progress(min(1, reported)) }
                }
            } catch let error as CancellationError {
                throw error
            } catch {
                return (nil, error.localizedDescription)
            }
            return (hash.finalize().map { String(format: "%02x", $0) }.joined(), nil)
        }

        // The list nearest the top is the package's. One further down came inside it as a file
        // like any other, and speaks for nothing around it.
        func depth(_ path: String) -> Int { path.count { $0 == "/" } }
        func isList(_ file: Found) -> Bool { [Exporter.PackageName.list, "manifest.txt"].contains(last(file.path).lowercased()) && !file.isMacs }
        let lists = found.indices.filter { isList(found[$0]) }
        guard let top = lists.map({ depth(found[$0].path) }).min() else {
            // Without one there is nothing to compare with, but each file's own number can still
            // be held against one that was printed or written down.
            let items = try found.map { file in
                let (sum, fault) = try hash(file)
                return Item(path: file.path, status: fault.map(Status.unreadable) ?? .added(copyOf: nil), sha256: sum)
            }
            return Report(name: name, result: .noList, items: items, warnings: warnings)
        }
        let nearest = lists.filter { depth(found[$0].path) == top }
        let folders = Set(nearest.map { parent(found[$0].path) })
        guard folders.count == 1 else { return Report(name: name, result: .severalLists(nearest.map { found[$0].path }.sorted()), items: [], warnings: warnings) }
        // Unbubble's own list goes before the older kind, if a folder has both.
        let ranked = nearest.sorted { (last(found[$0].path).lowercased() == Exporter.PackageName.list ? 0 : 1) < (last(found[$1].path).lowercased() == Exporter.PackageName.list ? 0 : 1) }
        let list = found[ranked[0]], folder = parent(list.path)
        if ranked.count > 1, last(found[ranked[1]].path).lowercased() == last(list.path).lowercased() {
            return Report(name: name, result: .problems, items: [Item(path: list.path, status: .twice)],
                          warnings: warnings + ["There are two lists of the same name, so nothing can be compared with either."])
        }

        var words = Data()
        guard list.bytes <= 64 << 20 else { throw Failure.listTooLong }
        do { try list.read { words.append($0) } } catch let error as CancellationError { throw error } catch {
            return Report(name: name, result: .problems, items: [Item(path: list.path, status: .unreadable(error.localizedDescription))], warnings: warnings)
        }
        let listed = parse(words, isOwn: last(list.path).lowercased() == Exporter.PackageName.list)
        if listed.odd > 0 { warnings.append("\(listed.odd == 1 ? "1 line" : "\(listed.odd.formatted()) lines") of the list can't be read, so it isn't as Unbubble wrote it.") }

        // MARK: Each file on the list

        /// The files here by their place under the list. Names that look the same are the same,
        /// however their accents are stored.
        var here: [String: [Int]] = [:]
        for index in found.indices where index != ranked[0] {
            let path = found[index].path
            here[path.hasPrefix(folder) ? String(path.dropFirst(folder.count)) : "/" + path, default: []].append(index)
        }
        var sums: [Int: (sum: String?, fault: String?)] = [:]
        func sum(_ index: Int) throws -> (sum: String?, fault: String?) {
            if let known = sums[index] { return known }
            let made = try hash(found[index])
            sums[index] = made
            return made
        }
        if !isWhole {
            // Picked one by one, a file has lost its folder.
            let isTaken = Set(listed.files.map(\.name))
            for file in listed.files where here[file.name] == nil {
                let name = last(file.name)
                guard name != file.name, !isTaken.contains(name), let loose = here[name] else { continue }
                here[name] = nil
                here[file.name] = loose
            }
        }
        var items: [Item] = [], used: Set<Int> = [ranked[0]], lost: [(name: String, sum: String)] = [], given: [String: String] = [:]
        for file in listed.files {
            if given.updateValue(file.sum, forKey: file.name) != nil {
                items.removeAll { $0.path == file.name }
                items.append(Item(path: file.name, status: .twice))
                warnings.append("The list has \(file.name) more than once.")
                continue
            }
            let places = here[file.name] ?? []
            used.formUnion(places)
            switch places.count {
            case 0: lost.append((file.name, file.sum))
            case 1:
                let (sum, fault) = try sum(places[0])
                items.append(Item(path: file.name, status: fault.map(Status.unreadable) ?? (sum == file.sum ? .matches : .changed), sha256: sum))
            default: items.append(Item(path: file.name, status: .twice))
            }
        }

        // MARK: What is here and not on the list

        var extra: [(index: Int, path: String, sum: String?, fault: String?)] = []
        for index in found.indices where !used.contains(index) {
            let path = found[index].path, (sum, fault) = try sum(index)
            extra.append((index, path.hasPrefix(folder) ? String(path.dropFirst(folder.count)) : path, sum, fault))
        }
        for file in lost {
            if let at = extra.firstIndex(where: { $0.sum == file.sum }) {
                items.append(Item(path: file.name, status: .renamed(to: extra[at].path), sha256: file.sum))
                extra.remove(at: at)
            } else {
                items.append(Item(path: file.name, status: isWhole ? .missing : .notPicked))
            }
        }
        let names = Dictionary(listed.files.map { ($0.sum, $0.name) }) { first, _ in first }
        for file in extra {
            let status: Status = found[file.index].isMacs ? .macLeftover : file.fault.map(Status.unreadable) ?? .added(copyOf: file.sum.flatMap { names[$0] })
            items.append(Item(path: file.path, status: status, sha256: file.sum))
        }

        // The longer list says the same as the short one, or somebody wrote one of them.
        var claims = Claims()
        let detailsMatch = items.contains { $0.path == Exporter.PackageName.details && $0.status == .matches }
        if detailsMatch, let index = here[Exporter.PackageName.details]?.first, found[index].bytes <= 64 << 20 {
            var data = Data()
            try? found[index].read { data.append($0) }
            if let details = try? JSONDecoder().decode(Exporter.PackageDetails.self, from: data) {
                let both = Dictionary(details.files.map { ($0.file, $0.sha256) }) { first, _ in first }
                var rest = given
                rest[Exporter.PackageName.details] = nil
                if both != rest || details.files.count != both.count { warnings.append("Its two lists, \(last(list.path)) and \(Exporter.PackageName.details), don't say the same. Unbubble writes them alike.") }
                claims.rows = [("Conversation", details.conversation), ("Case", details.caseName ?? ""), ("Case number", details.caseNumber ?? ""), ("Exhibit", details.exhibit ?? ""),
                               ("Prepared by", details.preparedBy ?? ""), ("Messages", details.messages.formatted()), ("Messages read on", details.messagesReadAt ?? ""),
                               ("Messages read with", details.messagesReadWith ?? ""),
                               ("Package made on", details.madeAt), ("Package made with", details.madeWith ?? "")].filter { !$0.1.isEmpty }
            }
        }
        if listed.files.isEmpty { warnings.append("The list is empty.") }
        try Task.checkCancellation()
        progress(1)
        items.sort { ($0.isProblem ? 0 : 1, $0.path) < ($1.isProblem ? 0 : 1, $1.path) }
        let isFine = !items.contains(where: \.isProblem) && warnings.isEmpty && !listed.files.isEmpty
        let isAll = !items.contains { $0.status == .notPicked }
        return Report(name: name, result: !isFine ? .problems : isAll ? .allMatch : .pickedMatch, items: items, warnings: warnings, list: last(list.path),
                      listSHA256: SHA256.hash(data: words).map { String(format: "%02x", $0) }.joined(), claims: claims)
    }

    /// The names and sums on a list as sha256sum writes it. In Manifest.txt, which comes with a
    /// PDF in volumes, they are the last lines, after words meant for people.
    static func parse(_ data: Data, isOwn: Bool = true) -> (files: [(name: String, sum: String)], odd: Int) {
        var files: [(name: String, sum: String)] = [], odd = 0
        var lines = String(decoding: data, as: UTF8.self).split(omittingEmptySubsequences: false) { $0 == "\n" || $0 == "\r\n" }[...]
        if !isOwn {
            guard let start = lines.lastIndex(of: "For shasum -a 256 -c:") else { return ([], 0) }
            lines = lines[(start + 1)...]
        }
        for line in lines where !line.isEmpty {
            let isSpelled = line.first == "\\", rest = isSpelled ? line.dropFirst() : line
            let sum = rest.prefix(64), after = rest.dropFirst(64)
            guard sum.utf8.count == 64, sum.allSatisfy(\.isHexDigit), after.hasPrefix("  ") || after.hasPrefix(" *"), after.count > 2 else { odd += 1; continue }
            var name = String(after.dropFirst(2))
            if isSpelled {
                var plain = "", isAfterSlash = false
                for character in name {
                    if isAfterSlash { plain.append(character == "n" ? "\n" : character == "r" ? "\r" : character); isAfterSlash = false }
                    else if character == "\\" { isAfterSlash = true }
                    else { plain.append(character) }
                }
                name = plain
            }
            if name.hasPrefix("./") { name.removeFirst(2) }
            // A list speaks for the files beside it and under it, and for no others.
            guard !name.hasPrefix("/"), !name.split(separator: "/").contains("..") else { odd += 1; continue }
            files.append((name, sum.lowercased()))
        }
        return (files, odd)
    }

    // MARK: Files

    private static func last(_ path: String) -> String { path.split(separator: "/").last.map(String.init) ?? path }
    private static func parent(_ path: String) -> String { path.lastIndex(of: "/").map { String(path[...$0]) } ?? "" }

    /// The most a Mac's own file is taken to be. How a folder's window looks is a few KB, and
    /// what goes with a file rarely more.
    private static let mostForMacs: UInt64 = 1 << 20

    /// Only what a Mac is known to add, by its name and by how it starts: anything else in the
    /// same folder, or under the same name, is a file like any other.
    private static func isMacs(_ file: Found) throws -> Bool {
        let name = last(file.path), start: Data
        if name == ".DS_Store" { start = Data([0, 0, 0, 1]) + Data("Bud1".utf8) }
        else if file.path.hasPrefix("__MACOSX/"), name.hasPrefix("._") { start = Data([0, 5, 0x16, 7]) }
        else { return false }
        guard file.fault == nil, file.bytes <= mostForMacs else { return false }
        if file.bytes == 0 { return true }
        struct Enough: Error {}
        var data = Data()
        do {
            try file.read { piece in
                data.append(piece)
                if data.count >= start.count { throw Enough() }
            }
        } catch is Enough {} catch let error as CancellationError { throw error } catch { return false }
        return data.prefix(start.count) == start
    }

    private static func isFolder(_ url: URL) -> Bool { (try? url.resourceValues(forKeys: [.isDirectoryKey]))?.isDirectory == true }

    private static func isZip(_ url: URL) -> Bool {
        guard let file = try? FileHandle(forReadingFrom: url) else { return false }
        defer { try? file.close() }
        guard let start = try? file.read(upToCount: 4), start.count == 4 else { return false }
        return start.number(0, 4) == 0x0403_4B50 || start.number(0, 4) == 0x0605_4B50 || url.pathExtension.lowercased() == "zip"
    }

    private static func file(_ url: URL, as path: String) -> Found {
        let values = try? url.resourceValues(forKeys: [.fileSizeKey, .isSymbolicLinkKey, .isRegularFileKey])
        let fault = values?.isSymbolicLink == true ? "it only points to another file" : values?.isRegularFile == false ? "it is not an ordinary file" : nil
        return Found(path: path, bytes: UInt64(max(0, values?.fileSize ?? 0)), fault: fault) { body in
            let handle = try FileHandle(forReadingFrom: url)
            defer { try? handle.close() }
            while true {
                try Task.checkCancellation()
                let isOver = try autoreleasepool { () -> Bool in
                    guard let piece = try handle.read(upToCount: 1 << 20), !piece.isEmpty else { return true }
                    try body(piece)
                    return false
                }
                if isOver { return }
            }
        }
    }

    /// Everything in a folder, hidden files too: what the Files app doesn't show is still there.
    private static func inside(_ folder: URL) -> [Found] {
        var found: [Found] = []
        func look(_ url: URL, _ path: String) {
            guard let names = try? FileManager.default.contentsOfDirectory(atPath: url.path) else {
                // Whatever is in there was not looked at, and that has to be said.
                let fault = "it is a folder that can't be opened, so what is in it was not checked"
                return found.append(Found(path: path.isEmpty ? folder.lastPathComponent : String(path.dropLast()), bytes: 0, fault: fault) { _ in })
            }
            for name in names.sorted() {
                let next = url.appending(path: name)
                let isLink = (try? next.resourceValues(forKeys: [.isSymbolicLinkKey]))?.isSymbolicLink == true
                if !isLink, isFolder(next) { look(next, path + name + "/") } else { found.append(file(next, as: path + name)) }
            }
        }
        look(folder, "")
        return found
    }

    // MARK: Words

    static func words(_ status: Status) -> String {
        switch status {
        case .matches: "Matches the list"
        case .changed: "Changed: it is not the file that was put on the list"
        case .missing: "Missing: it is on the list and not here"
        case .notPicked: "On the list, and not among the files you picked"
        case .added(let copy?): "Added: it is not on the list. It is a copy of \(copy)"
        case .added(nil): "Added: it is not on the list"
        case .renamed(let name): "Renamed: the same file is here as \(name)"
        case .twice: "Here more than once under one name, so there is no telling which is meant"
        case .unreadable(let why): "Could not be read: \(why)"
        case .macLeftover: "Not on the list: the kind of file a Mac adds by itself"
        }
    }

    static func headline(_ report: Report) -> String {
        let count = report.problems.count
        switch report.result {
        case .allMatch: return report.matching == 1 ? "The file matches the list" : "All \(report.matching.formatted()) files match the list"
        case .pickedMatch: return report.matching == 0 ? "None of the files on the list were picked"
            : report.matching == 1 ? "The file you picked matches the list" : "The \(report.matching.formatted()) files you picked match the list"
        case .problems where count == 0: return "The files match, but something else is wrong"
        case .problems: return count == 1 ? "1 file is not as the list says" : "\(count.formatted()) files are not as the list says"
        case .noList: return "There is no list to compare with"
        case .severalLists(let lists): return "There are \(lists.count.formatted()) packages in it"
        }
    }

    static func explanation(_ report: Report) -> String {
        switch report.result {
        case .noList: "Unbubble's packages have a file called \(Exporter.PackageName.list). It isn't here. If you picked single files, pick it with them. You can still compare the SHA-256 of a file below with one printed on a PDF or written down."
        case .severalLists: "Take them apart and check one at a time: each has a list of its own."
        case .pickedMatch where report.matching == 0: "Pick the list together with the files it came with, or the whole zip."
        default: limits
        }
    }

    /// What no result here can say.
    static let limits = "This compares the files with the list that came with them. Whoever makes a package makes its list too, so a match doesn't say who made it, or what was on a phone. "
        + "To know it is the package from one certain export, compare the number of the list with the one written down when that export was made."

    /// The result as words to keep or send.
    static func text(_ report: Report, at date: Date = Date()) -> String {
        var lines = ["Checked with Unbubble on \(Exporter.fixed("yyyy-MM-dd HH:mm:ss xxx").string(from: date))", report.name, "", headline(report)]
        lines += report.warnings
        if let sum = report.listSHA256 { lines.append("SHA-256 of \(report.list ?? "the list"): \(sum)") }
        lines += ["", explanation(report), ""]
        if case .severalLists(let lists) = report.result { lines += lists }
        for item in report.items {
            lines.append(item.path.components(separatedBy: .newlines).joined(separator: " "))
            lines.append("    " + (report.result == .noList && item.sha256 != nil ? "SHA-256 \(item.sha256 ?? "")" : words(item.status)))
        }
        return lines.joined(separator: "\n") + "\n"
    }
}
