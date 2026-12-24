import Foundation

/// iOS writes the names inside a zip as UTF-8 and leaves out the flag that says so. Windows
/// and anything else that goes by the zip standard then reads "Café.jpg" as "Cafe╠ü.jpg", and
/// the paths in the spreadsheet match nothing. This sets the flag, in both places a zip
/// keeps each name.
enum ZipNames {
    private static let utf8: UInt16 = 0x0800

    static func markUTF8(_ url: URL) throws {
        let file = try FileHandle(forUpdating: url)
        defer { try? file.close() }
        func read(_ offset: UInt64, _ count: Int) throws -> Data {
            try file.seek(toOffset: offset)
            guard let data = try file.read(upToCount: count), data.count == count else { throw CocoaError(.fileReadCorruptFile) }
            return Data(data)
        }
        func mark(_ offset: UInt64) throws {
            let flags = try read(offset, 2).number(0, 2) | UInt64(utf8)
            try file.seek(toOffset: offset)
            try file.write(contentsOf: Data([UInt8(flags & 0xFF), UInt8(flags >> 8)]))
        }

        // The directory is found from the end of the file, past a comment if there is one.
        let size = try file.seekToEnd()
        let tail = try read(size - min(size, 65_557), Int(min(size, 65_557)))
        guard tail.count >= 22,
              let end = stride(from: tail.count - 22, through: 0, by: -1).first(where: { tail.number($0, 4) == 0x0605_4B50 }) else { throw CocoaError(.fileReadCorruptFile) }
        var entries = tail.number(end + 10, 2), offset = tail.number(end + 16, 4)
        if entries == 0xFFFF || offset == 0xFFFF_FFFF, end >= 20, tail.number(end - 20, 4) == 0x0706_4B50 {
            let large = try read(tail.number(end - 12, 8), 56)
            entries = large.number(32, 8)
            offset = large.number(48, 8)
        }
        for _ in 0..<entries {
            let entry = try read(offset, 46)
            guard entry.number(0, 4) == 0x0201_4B50 else { throw CocoaError(.fileReadCorruptFile) }
            let name = Int(entry.number(28, 2)), extra = Int(entry.number(30, 2)), comment = Int(entry.number(32, 2))
            var local = entry.number(42, 4)
            if local == 0xFFFF_FFFF { local = try far(read(offset + 46 + UInt64(name), extra), entry) ?? local }
            try mark(offset + 8)
            try mark(local + 6)
            offset += UInt64(46 + name + extra + comment)
        }
    }

    /// Where an entry past 4 GB is, from its extra field.
    private static func far(_ extra: Data, _ entry: Data) -> UInt64? {
        var at = 0
        while at + 4 <= extra.count {
            let length = Int(extra.number(at + 2, 2))
            if extra.number(at, 2) == 1 {
                // The sizes come first, each only when it didn't fit either.
                let skip = [24, 20].count { entry.number($0, 4) == 0xFFFF_FFFF } * 8
                return skip + 8 <= length && at + 4 + skip + 8 <= extra.count ? extra.number(at + 4 + skip, 8) : nil
            }
            at += 4 + length
        }
        return nil
    }
}

private extension Data {
    /// A little-endian number of `count` bytes.
    func number(_ offset: Int, _ count: Int) -> UInt64 {
        (0..<count).reduce(0) { $0 | UInt64(self[startIndex + offset + $1]) << UInt64(8 * $1) }
    }
}
