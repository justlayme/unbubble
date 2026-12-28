import CryptoKit
import Foundation
import zlib

/// Writes a zip one piece at a time, straight from the files into the zip. iOS's own way
/// (`Exporter.zipped`) needs a folder with a copy of everything first, then a second copy of
/// the zip. This needs neither, and works out each file's SHA-256 from the very bytes it
/// puts in.
final class ZipWriter {
    struct Added: Sendable, Equatable {
        let name: String
        let bytes: Int
        let sha256: String
    }

    private struct Record {
        let name: Data
        let method: UInt16
        let stamp: UInt32
        let crc: UInt32
        let packed: UInt64
        let size: UInt64
        let offset: UInt64
    }

    static let piece = 1 << 18
    /// From here on a size or a place needs the zip format's longer fields. Short of the real
    /// limit, 4 GB, as deflating can make a file slightly longer.
    private static let far: UInt64 = 0xF000_0000

    private let file: FileHandle
    private var offset: UInt64 = 0
    private var records: [Record] = []
    private var names: Set<String> = []
    private let calendar: Calendar

    /// The file must be there already, and empty (`Exporter.destination`).
    init(_ url: URL, zone: TimeZone = .current) throws {
        file = try FileHandle(forWritingTo: url)
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        self.calendar = calendar
    }

    deinit { try? file.close() }

    @discardableResult
    func add(_ name: String, from source: URL, date: Date = Date(), deflates: Bool = true, report: (Int) -> Void = { _ in }) throws -> Added {
        let input = try FileHandle(forReadingFrom: source)
        defer { try? input.close() }
        let size = try input.seekToEnd()
        try input.seek(toOffset: 0)
        return try add(name, size: size, date: date, deflates: deflates, report: report) { try input.read(upToCount: Self.piece) ?? Data() }
    }

    @discardableResult
    func add(_ name: String, _ data: Data, date: Date = Date()) throws -> Added {
        var rest = data[...]
        return try add(name, size: UInt64(data.count), date: date, deflates: true, report: { _ in }) {
            defer { rest = rest.dropFirst(Self.piece) }
            return Data(rest.prefix(Self.piece))
        }
    }

    private func add(_ name: String, size expected: UInt64, date: Date, deflates: Bool, report: (Int) -> Void, _ read: () throws -> Data) throws -> Added {
        // Two files of one name in a zip: which one is taken out is up to the program.
        guard names.insert(name).inserted, let bytes = name.data(using: .utf8), bytes.count < 0xFFFF else { throw CocoaError(.fileWriteFileExists) }
        let start = offset, isFar = expected >= Self.far, method: UInt16 = deflates ? 8 : 0, stamp = stamp(date)
        func header(_ crc: UInt32, _ packed: UInt64, _ size: UInt64) -> Data {
            var data = Data()
            data.add(0x0403_4B50, 4); data.add(isFar ? 45 : 20, 2); data.add(0x0800, 2); data.add(UInt64(method), 2); data.add(UInt64(stamp), 4)
            data.add(UInt64(crc), 4); data.add(isFar ? 0xFFFF_FFFF : packed, 4); data.add(isFar ? 0xFFFF_FFFF : size, 4)
            data.add(UInt64(bytes.count), 2); data.add(isFar ? 20 : 0, 2)
            data.append(bytes)
            if isFar { data.add(1, 2); data.add(16, 2); data.add(size, 8); data.add(packed, 8) }
            return data
        }
        try write(header(0, 0, 0))

        var hash = SHA256(), crc = crc32(0, nil, 0), size: UInt64 = 0
        let before = offset
        let deflater = deflates ? try Deflater() : nil
        while true {
            let isOver = try autoreleasepool { () -> Bool in
                try Task.checkCancellation()
                let piece = try read()
                guard !piece.isEmpty else { return true }
                hash.update(data: piece)
                crc = piece.withUnsafeBytes { crc32(crc, $0.bindMemory(to: UInt8.self).baseAddress, UInt32($0.count)) }
                size += UInt64(piece.count)
                if let deflater { try deflater.add(piece, write) } else { try write(piece) }
                report(piece.count)
                return false
            }
            if isOver { break }
        }
        try deflater?.finish(write)
        let packed = offset - before
        guard isFar || max(size, packed) < 0xFFFF_FFFF else { throw CocoaError(.fileReadCorruptFile) }
        // The start of the entry was written before any of this was known.
        try file.seek(toOffset: start)
        try file.write(contentsOf: header(UInt32(crc), packed, size))
        try file.seek(toOffset: offset)
        records.append(Record(name: bytes, method: method, stamp: stamp, crc: UInt32(crc), packed: packed, size: size, offset: start))
        return Added(name: name, bytes: Int(size), sha256: hash.finalize().map { String(format: "%02x", $0) }.joined())
    }

    /// Writes the zip's own list of what is in it. Without this it isn't a zip yet.
    func finish() throws {
        let start = offset
        for record in records {
            var extra = Data()
            // Only the ones that don't fit, in this order.
            for value in [record.size, record.packed, record.offset] where value >= 0xFFFF_FFFF { extra.add(value, 8) }
            var data = Data()
            data.add(0x0201_4B50, 4); data.add(3 << 8 | 45, 2); data.add(extra.isEmpty ? 20 : 45, 2); data.add(0x0800, 2); data.add(UInt64(record.method), 2)
            data.add(UInt64(record.stamp), 4); data.add(UInt64(record.crc), 4)
            data.add(min(record.packed, 0xFFFF_FFFF), 4); data.add(min(record.size, 0xFFFF_FFFF), 4)
            data.add(UInt64(record.name.count), 2); data.add(extra.isEmpty ? 0 : UInt64(extra.count + 4), 2)
            data.add(0, 2); data.add(0, 2); data.add(0, 2)
            data.add(0o100644 << 16, 4) // a plain file
            data.add(min(record.offset, 0xFFFF_FFFF), 4)
            data.append(record.name)
            if !extra.isEmpty { data.add(1, 2); data.add(UInt64(extra.count), 2); data.append(extra) }
            try write(data)
        }
        let length = offset - start, count = UInt64(records.count)
        var end = Data()
        if count >= 0xFFFF || start >= 0xFFFF_FFFF || length >= 0xFFFF_FFFF {
            let at = offset
            end.add(0x0606_4B50, 4); end.add(44, 8); end.add(3 << 8 | 45, 2); end.add(45, 2); end.add(0, 4); end.add(0, 4)
            end.add(count, 8); end.add(count, 8); end.add(length, 8); end.add(start, 8)
            end.add(0x0706_4B50, 4); end.add(0, 4); end.add(at, 8); end.add(1, 4)
        }
        end.add(0x0605_4B50, 4); end.add(0, 4); end.add(min(count, 0xFFFF), 2); end.add(min(count, 0xFFFF), 2)
        end.add(min(length, 0xFFFF_FFFF), 4); end.add(min(start, 0xFFFF_FFFF), 4); end.add(0, 2)
        try write(end)
        try file.synchronize()
        try file.close()
    }

    private func write(_ data: Data) throws {
        do { try file.write(contentsOf: data) } catch CocoaError.fileWriteOutOfSpace { throw Exporter.Failure.noSpace }
        offset += UInt64(data.count)
    }

    /// A zip's dates have no time zone, count in twos and begin in 1980.
    private func stamp(_ date: Date) -> UInt32 {
        let at = calendar.dateComponents([.year, .month, .day, .hour, .minute, .second], from: date)
        let year = min(max((at.year ?? 1980) - 1980, 0), 127)
        let day = year << 9 | (at.month ?? 1) << 5 | (at.day ?? 1), time = (at.hour ?? 0) << 11 | (at.minute ?? 0) << 5 | (at.second ?? 0) / 2
        return UInt32(day << 16 | time)
    }
}

/// Reads a zip that anybody may have made. Nothing is taken out of it: a file is handed over a
/// piece at a time, so its name can't put it anywhere and its size can't fill the phone.
final class ZipReader {
    struct Entry: Sendable {
        let name: String
        let size: UInt64
        fileprivate let packed: UInt64
        fileprivate let method: UInt64
        fileprivate let crc: UInt32
        fileprivate var data: UInt64
        let isFolder: Bool
        /// A pointer to another file, and not one itself.
        let isLink: Bool
        /// Why it can't be read, when it can't.
        fileprivate(set) var fault: String?
    }

    enum Failure: LocalizedError {
        case notAZip, damaged(String)
        var errorDescription: String? {
            switch self {
            case .notAZip: "This is not a zip, or it is cut off."
            case .damaged(let why): why
            }
        }
    }

    private(set) var entries: [Entry] = []
    /// The zip holds bytes that belong to no file in its list, or a remark about one that a
    /// program would not show, where something could be kept out of sight.
    private(set) var hasStrayBytes = false
    private let file: FileHandle
    private let length: UInt64
    private static let mostEntries: UInt64 = 1_000_000

    init(_ url: URL) throws {
        file = try FileHandle(forReadingFrom: url)
        length = try file.seekToEnd()
        let tailLength = min(length, 65_557 + 76)
        let tail = try read(length - tailLength, Int(tailLength))
        let ends = tail.count < 22 ? [] : stride(from: tail.count - 22, through: 0, by: -1).filter { tail.number($0, 4) == 0x0605_4B50 }
        // The one whose comment runs exactly to the end is the real one: a comment may hold a copy.
        guard let end = ends.first(where: { $0 + 22 + Int(tail.number($0 + 20, 2)) == tail.count }) ?? ends.first else { throw Failure.notAZip }
        if end + 22 != tail.count { hasStrayBytes = true }
        var count = tail.number(end + 10, 2), size = tail.number(end + 12, 4), start = tail.number(end + 16, 4)
        var listEnd = length - tailLength + UInt64(end)
        if end >= 20, tail.number(end - 20, 4) == 0x0706_4B50 {
            let at = tail.number(end - 12, 8), large = try read(at, 56)
            guard large.number(0, 4) == 0x0606_4B50 else { throw Failure.notAZip }
            (count, size, start) = (large.number(32, 8), large.number(40, 8), large.number(48, 8))
            listEnd = at
        }
        guard count <= Self.mostEntries, start <= length, size <= length, start + size <= listEnd else { throw Failure.notAZip }
        if start + size != listEnd { hasStrayBytes = true }

        var places: [(offset: UInt64, end: UInt64, hasTail: Bool)] = []
        var at = start
        for _ in 0..<count {
            let head = try read(at, 46)
            guard head.number(0, 4) == 0x0201_4B50 else { throw Failure.damaged("The zip's own list of files is damaged.") }
            let nameLength = Int(head.number(28, 2)), extraLength = Int(head.number(30, 2)), comment = head.number(32, 2)
            let rest = try read(at + 46, nameLength + extraLength), name = rest.prefix(nameLength), extra = Data(rest.dropFirst(nameLength))
            at += 46 + UInt64(nameLength + extraLength) + comment
            var sizes = [head.number(24, 4), head.number(20, 4), head.number(42, 4)]
            Self.widen(&sizes, extra)
            let (full, packed, offset) = (sizes[0], sizes[1], sizes[2])
            if comment > 0 { hasStrayBytes = true }
            let flags = head.number(8, 2), method = head.number(10, 2), mode = head.number(38, 4) >> 16
            // A Windows program may write its own kind of slash.
            let text = (String(data: name, encoding: .utf8) ?? String(data: name, encoding: .isoLatin1) ?? "").replacingOccurrences(of: "\\", with: "/")
            var entry = Entry(name: text, size: full, packed: packed, method: method, crc: UInt32(head.number(16, 4)), data: 0,
                              isFolder: text.hasSuffix("/"), isLink: mode & 0o170000 == 0o120000)
            if flags & 0x2041 != 0 { entry.fault = "it is locked with a password" }
            else if method != 0, method != 8 { entry.fault = "it is packed in a way Unbubble can't read" }
            else if text.isEmpty || text.unicodeScalars.contains(where: { $0.value < 0x20 }) { entry.fault = "its name is damaged" }

            // The entry itself has its name and its method a second time. A program that reads
            // those instead of the list would take out something else, so they have to agree.
            guard offset <= start, start - offset >= 30 else { throw Failure.damaged("The zip's own list of files is damaged.") }
            let own = try read(offset, 30), ownName = Int(own.number(26, 2)), ownExtra = own.number(28, 2)
            let crc = head.number(16, 4)
            entry.data = offset + 30 + UInt64(ownName) + ownExtra
            if own.number(0, 4) != 0x0403_4B50 || ownName != nameLength || own.number(8, 2) != method || entry.data > start || packed > start - entry.data {
                entry.fault = "the zip contradicts itself about it"
            } else if try read(offset + 30, ownName) != Data(name) {
                entry.fault = "the zip has it under two names"
            } else {
                // The room each of the two places leaves for other programs' notes.
                for field in [extra, try read(offset + 30 + UInt64(ownName), Int(ownExtra))] {
                    let (isPlain, other) = Self.fields(field)
                    if !isPlain { hasStrayBytes = true }
                    if let other, other != text { entry.fault = "the zip has it under two names" }
                }
            }
            // A folder holds nothing itself, and a program that takes one out says nothing about
            // what it was given with it. Some pack that nothing, which comes to these two bytes.
            if entry.isFolder, entry.fault == nil, full != 0 || crc != 0 || packed != 0 {
                let isNothing = full == 0 && crc == 0 && method == 8 && packed == 2
                if try !isNothing || read(entry.data, 2) != Data([3, 0]) { entry.fault = "it is a folder with something kept in it" }
            }
            places.append((offset, entry.fault == nil ? entry.data + packed : min(entry.data, start), flags & 8 != 0))
            entries.append(entry)
        }
        // Every byte belongs to an entry, but for the sums some programs put after each.
        places.sort { $0.offset < $1.offset }
        var next: UInt64 = 0, hasTail = false
        for place in places + [(start, start, false)] {
            guard place.offset >= next else { throw Failure.damaged("Two files in the zip overlap, so it can't be trusted to hold either.") }
            let gap = place.offset - next
            if gap != 0, !(hasTail && [12, 16, 20, 24].contains(gap)) { hasStrayBytes = true }
            (next, hasTail) = (place.end, place.hasTail)
        }
    }

    deinit { try? file.close() }

    /// The file's bytes, in pieces. Stops with an error when there are more or fewer than the
    /// zip says, or they are not what was put in.
    func read(_ entry: Entry, _ body: (Data) throws -> Void) throws {
        if let fault = entry.fault { throw Failure.damaged(fault) }
        var crc = crc32(0, nil, 0), size: UInt64 = 0
        func take(_ piece: Data) throws {
            size += UInt64(piece.count)
            guard size <= entry.size else { throw Failure.damaged("it is longer than the zip says") }
            crc = piece.withUnsafeBytes { crc32(crc, $0.bindMemory(to: UInt8.self).baseAddress, UInt32($0.count)) }
            try body(piece)
        }
        let inflater = entry.method == 8 ? try Inflater() : nil
        var at = entry.data, left = entry.packed
        while left > 0 {
            try Task.checkCancellation()
            try autoreleasepool {
                let piece = try read(at, Int(min(left, UInt64(ZipWriter.piece))))
                at += UInt64(piece.count)
                left -= UInt64(piece.count)
                if let inflater { try inflater.add(piece, take) } else { try take(piece) }
            }
        }
        if let inflater, !inflater.isOver { throw Failure.damaged("it is cut off") }
        guard size == entry.size, UInt32(crc) == entry.crc else { throw Failure.damaged("it is damaged") }
    }

    private func read(_ offset: UInt64, _ count: Int) throws -> Data {
        guard count > 0 else { return Data() }
        // A made-up place can be past anything a file can hold.
        guard offset <= length, UInt64(count) <= length - offset else { throw Failure.notAZip }
        try file.seek(toOffset: offset)
        guard let data = try file.read(upToCount: count), data.count == count else { throw Failure.notAZip }
        return Data(data)
    }

    /// What else is written beside a name. Plain is only what zip programs are known to leave
    /// there, each no longer than it needs: long sizes, dates and a file's owner. Another name
    /// for the entry is given back: some programs take a file out under that one.
    private static func fields(_ extra: Data) -> (isPlain: Bool, name: String?) {
        let known: [UInt64: Int] = [0x0001: 28, 0x000A: 32, 0x5455: 13, 0x5855: 12, 0x7855: 4, 0x7875: 11]
        var at = 0, isPlain = true, name: String?
        while at + 4 <= extra.count {
            let id = extra.number(at, 2), length = Int(extra.number(at + 2, 2))
            guard at + 4 + length <= extra.count else { return (false, name) }
            if id == 0x7075 {
                if length >= 5 { name = String(decoding: extra.dropFirst(at + 9).prefix(length - 5), as: UTF8.self) } else { isPlain = false }
            } else if length > known[id] ?? 0 { isPlain = false }
            at += 4 + length
        }
        return (isPlain && at == extra.count, name)
    }

    /// The longer fields of a zip past 4 GB: each is there only when the short one is full.
    private static func widen(_ values: inout [UInt64], _ extra: Data) {
        var at = 0
        while at + 4 <= extra.count {
            let length = Int(extra.number(at + 2, 2))
            if extra.number(at, 2) == 1 {
                var place = at + 4
                for index in values.indices where values[index] == 0xFFFF_FFFF && place + 8 <= min(extra.count, at + 4 + length) {
                    values[index] = extra.number(place, 8)
                    place += 8
                }
                return
            }
            at += 4 + length
        }
    }
}

// MARK: Packing

/// What a zip packs with, from the zlib every iPhone has. No header of its own (-15).
private final class Deflater {
    private var stream = z_stream()
    private var buffer = [UInt8](repeating: 0, count: ZipWriter.piece)

    init() throws {
        guard deflateInit2_(&stream, 6, Z_DEFLATED, -15, 8, Z_DEFAULT_STRATEGY, ZLIB_VERSION, Int32(MemoryLayout<z_stream>.size)) == Z_OK else {
            throw CocoaError(.fileWriteUnknown)
        }
    }

    deinit { deflateEnd(&stream) }

    func add(_ piece: Data, _ write: (Data) throws -> Void) throws { try run(piece, Z_NO_FLUSH, write) }
    func finish(_ write: (Data) throws -> Void) throws { try run(Data(), Z_FINISH, write) }

    private func run(_ piece: Data, _ flush: Int32, _ write: (Data) throws -> Void) throws {
        try piece.withUnsafeBytes { input in
            stream.next_in = UnsafeMutablePointer(mutating: input.bindMemory(to: UInt8.self).baseAddress)
            stream.avail_in = UInt32(input.count)
            repeat {
                let made = buffer.withUnsafeMutableBufferPointer { out -> Int in
                    stream.next_out = out.baseAddress
                    stream.avail_out = UInt32(out.count)
                    _ = deflate(&stream, flush)
                    return out.count - Int(stream.avail_out)
                }
                if made > 0 { try write(Data(buffer.prefix(made))) }
            } while stream.avail_out == 0
        }
    }
}

private final class Inflater {
    private var stream = z_stream()
    private var buffer = [UInt8](repeating: 0, count: ZipWriter.piece)
    private(set) var isOver = false

    init() throws {
        guard inflateInit2_(&stream, -15, ZLIB_VERSION, Int32(MemoryLayout<z_stream>.size)) == Z_OK else { throw CocoaError(.fileReadUnknown) }
    }

    deinit { inflateEnd(&stream) }

    func add(_ piece: Data, _ body: (Data) throws -> Void) throws {
        try piece.withUnsafeBytes { input in
            stream.next_in = UnsafeMutablePointer(mutating: input.bindMemory(to: UInt8.self).baseAddress)
            stream.avail_in = UInt32(input.count)
            while stream.avail_in > 0 || stream.avail_out == 0 {
                guard !isOver else {
                    if stream.avail_in > 0 { throw ZipReader.Failure.damaged("it has something after its end") }
                    return
                }
                try Task.checkCancellation()
                let (status, made) = buffer.withUnsafeMutableBufferPointer { out -> (Int32, Int) in
                    stream.next_out = out.baseAddress
                    stream.avail_out = UInt32(out.count)
                    return (inflate(&stream, Z_NO_FLUSH), out.count - Int(stream.avail_out))
                }
                if status == Z_BUF_ERROR, made == 0 { return } // it needs the next piece
                guard status == Z_OK || status == Z_STREAM_END else { throw ZipReader.Failure.damaged("it is damaged") }
                isOver = status == Z_STREAM_END
                if made > 0 { try body(Data(buffer.prefix(made))) }
            }
        }
    }
}

extension Data {
    /// A little-endian number of `count` bytes.
    func number(_ offset: Int, _ count: Int) -> UInt64 {
        (0..<count).reduce(0) { $0 | UInt64(self[startIndex + offset + $1]) << UInt64(8 * $1) }
    }

    fileprivate mutating func add(_ value: UInt64, _ count: Int) {
        for index in 0..<count { append(UInt8(truncatingIfNeeded: value >> UInt64(8 * index))) }
    }
}
