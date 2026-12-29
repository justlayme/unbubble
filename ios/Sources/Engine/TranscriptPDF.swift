import ImageIO
import UIKit

/// The numbered messages as a PDF, one under another or as bubbles, in three steps that can be
/// used apart: measuring every message, breaking them into pages, and drawing a page. A
/// preview needs only the first two to say how many pages there are, and draws the one it shows.
/// The pages around the messages (cover, a volume's first page, the last one) are in `RecordPages.swift`.
///
/// With nothing chosen, every page looks and reads as it did before there was anything to
/// choose: The Grey Mirror reads this file (`grey-mirror-unbubble-pdf.js`).
struct TranscriptPDF {
    let document: ExportDocument
    let style: Style
    private let dayFormat = DateFormatter()
    private let timeFormat = DateFormatter()
    private let footerDay = DateFormatter()

    init(_ document: ExportDocument) {
        self.document = document
        style = Style(document.options)
        if document.options.clock != .phone { timeFormat.locale = document.options.clock.locale }
        dayFormat.dateStyle = .full
        timeFormat.setLocalizedDateFormatFromTemplate("jmmss")
        footerDay.dateStyle = .medium
        if document.options.timeZone != nil { for format in [dayFormat, timeFormat, footerDay] { format.timeZone = document.zone } }
    }

    /// Sizes and colours, all from the options.
    struct Style {
        let page: CGRect
        let scale: CGFloat
        let isGray: Bool
        let isBubbles: Bool
        let margin = Exporter.margin
        let bodyFont, metaFont, dayFont: UIFont
        /// How much a message's own line, a day's heading and the space after a message take.
        let metaLine, dayLine, dayDrop, gap: CGFloat

        init(_ options: ExportOptions) {
            page = CGRect(origin: .zero, size: options.paper.size)
            let scale = options.textSize.scale
            self.scale = scale
            isGray = options.ink == .blackAndWhite
            isBubbles = options.layout == .bubbles
            bodyFont = scale == 1 ? Exporter.bodyFont : .systemFont(ofSize: 10.5 * scale)
            metaFont = scale == 1 ? Exporter.metaFont : .systemFont(ofSize: 8.5 * scale, weight: .semibold)
            dayFont = .systemFont(ofSize: 11 * scale, weight: .bold)
            (metaLine, dayLine, dayDrop, gap) = (ceil(13 * scale), ceil(26 * scale), 6 * scale, 7)
        }

        var width: CGFloat { page.width - margin * 2 }
        /// Where the messages end and the foot of the page begins.
        var bottom: CGFloat { page.height - margin - 16 }
        /// How wide a message's text may run, and the room a bubble leaves around it.
        var textWidth: CGFloat { isBubbles ? floor(width * 0.74) - bubble.dx * 2 : width }
        var bubble: CGVector { isBubbles ? CGVector(dx: 10, dy: 6) : .zero }
        /// The tallest piece of one message's text.
        var pieceHeight: CGFloat { page.height - margin * 2 - 16 - metaLine - gap - 40 - bubble.dy * 2 }
    }

    // MARK: Measured

    struct Picture {
        let url: URL
        let size: CGSize
        /// Which of its message's attachments it is.
        let place: Int
    }

    /// One line of the layout. Only positions and heights are kept for the whole
    /// chat; each row's words are made again when its page is drawn, so a long chat
    /// costs a few bytes a message here instead of a copy of every message.
    struct Row {
        /// The message's position in the document, or -1 for a day heading
        /// (whose day is that of the message after it).
        let message: Int32
        /// Which page-sized piece of a long message this is, or which of its photos or
        /// file names: each has a row of its own, so it can go on the next page.
        let piece: Int32
        /// How many pieces the text has; 0 for a photo, -1 for a file's name.
        let pieces: Int32
        let height: Float

        static let photo: Int32 = 0, file: Int32 = -1

        /// A photo or file name that opens a page gets its message's number over it again.
        var carriesOn: Bool { message >= 0 && pieces <= 0 }
    }

    struct Measured {
        let rows: [Row]
        let pictures: [Int: [Picture]]
        let nameHeight: CGFloat
    }

    /// A photo after the messages.
    struct Shot {
        let message: Int
        let picture: Picture
    }

    /// What a page is. Numbers count from 0 through the whole record, whatever file it is in.
    enum Sheet: Equatable {
        case cover(Int)
        /// The first page of every volume but the first.
        case opening(volume: Int)
        /// Which of `breaks` it begins at.
        case messages(Int)
        case photos(Range<Int>)
        case closing
    }

    /// Everything a page needs to be drawn, and how many there are.
    struct Pages {
        let measured: Measured
        /// The first row of each page of messages.
        let breaks: [Int]
        let shots: [Shot]
        let sheets: [Sheet]
        /// The pages of each file. One, unless the record was asked for in volumes.
        let volumes: [Range<Int>]
        let fingerprint: String
        /// False for the first pages of a long chat while the rest is still being measured.
        let isWhole: Bool
        /// The first photo of each message that has any after the messages, and the page each photo is on.
        fileprivate let firstShot: [Int: Int]
        fileprivate let shotPages: [Int]

        var count: Int { sheets.count }
        var paging: ExportDocument.Paging { .init(pages: count, volumes: volumes.count, isCounted: isWhole) }
        func volume(of page: Int) -> Int { volumes.firstIndex { $0.contains(page) } ?? 0 }

        func rows(_ at: Int) -> Range<Int> { breaks[at]..<(at + 1 < breaks.count ? breaks[at + 1] : measured.rows.count) }
    }

    private static let pictureBox: CGFloat = 230
    private static let pictureGap: CGFloat = 6
    static let pictureKinds: Set<String> = ["jpg", "jpeg", "png", "heic", "heif", "gif", "tiff", "webp"]

    /// Every message, or only the first few.
    func measure(first most: Int = .max, _ report: (Double) -> Void = { _ in }) throws -> Measured {
        let count = min(most, document.count)
        // Measured once: a photo that can't be read again later still has its place.
        let isAppendix = document.options.attachments == .appendix
        let box = isAppendix ? shotBox : CGSize(width: Self.pictureBox, height: Self.pictureBox)
        var pictures: [Int: [Picture]] = [:]
        if document.options.attachments == .shown || isAppendix {
            for (index, saved) in document.record.attachments where index < count {
                // Every photo is opened for its size, which takes a while with thousands.
                try Task.checkCancellation()
                pictures[index] = saved.enumerated().compactMap { place, item -> Picture? in
                    Self.pictureSize(item.url, in: box).map { Picture(url: item.url, size: $0, place: place) }
                }
            }
        }
        // Measuring words is nearly all of the work, so every core takes a share of it. Between
        // rounds, a few hundredths of a second apart, is when it can be stopped.
        let nameHeight = textHeight("Attachment"), share = 250, atOnce = max(1, ProcessInfo.processInfo.activeProcessorCount) * 2
        var rows: [Row] = []
        rows.reserveCapacity(count + count / 20)
        for start in stride(from: 0, to: count, by: share * atOnce) {
            try Task.checkCancellation()
            let end = min(count, start + share * atOnce), parts = (end - start + share - 1) / share
            var made = [[Row]](repeating: [], count: parts)
            made.withUnsafeMutableBufferPointer { made in
                // Each share writes its own place and no other.
                nonisolated(unsafe) let made = made
                DispatchQueue.concurrentPerform(iterations: parts) { part in
                    let from = start + part * share
                    made[part] = self.rows(from..<min(end, from + share), isAppendix ? [:] : pictures, nameHeight)
                }
            }
            for part in made { rows += part }
            report(Double(end) / Double(max(count, 1)))
        }
        return Measured(rows: rows, pictures: pictures, nameHeight: nameHeight)
    }

    /// The rows of some messages, the first with its day's heading unless the message before had it.
    private func rows(_ range: Range<Int>, _ pictures: [Int: [Picture]], _ nameHeight: CGFloat) -> [Row] {
        var rows: [Row] = []
        var lastDay = range.lowerBound > 0 ? dayFormat.string(from: document[range.lowerBound - 1].date) : ""
        for index in range {
            autoreleasepool {
                let item = document[index], day = dayFormat.string(from: item.date)
                if day != lastDay { rows.append(Row(message: -1, piece: 0, pieces: 1, height: Float(style.dayLine))); lastDay = day }
                let parts = split(item.body), photos = pictures[index] ?? [], names = document.files(item), first = rows.count
                func add(_ piece: Int, _ pieces: Int32, _ height: CGFloat) {
                    rows.append(Row(message: Int32(index), piece: Int32(piece), pieces: pieces, height: Float(height)))
                }
                for (part, piece) in parts.enumerated() { add(part, Int32(parts.count), style.metaLine + piece.height + (piece.text.isEmpty ? 0 : style.bubble.dy * 2)) }
                for (part, photo) in photos.enumerated() { add(part, Row.photo, photo.size.height + Self.pictureGap) }
                for part in names.indices { add(part, Row.file, nameHeight) }
                // The space under a message belongs to the last thing in it.
                if rows.count > first, let last = rows.popLast() { rows.append(Row(message: last.message, piece: last.piece, pieces: last.pieces, height: last.height + Float(style.gap))) }
            }
        }
        return rows
    }

    private func textHeight(_ text: String) -> CGFloat {
        guard !text.isEmpty else { return 0 }
        let tall = height(text, style.bodyFont, style.textWidth)
        // UIKit measures some scripts short, which only shows with a bubble round them.
        guard style.isBubbles, PDFText.isBuilt(text) else { return tall }
        return max(tall, ceil(PDFText.Layout(NSAttributedString(string: text, attributes: [.font: style.bodyFont]), width: style.textWidth).height))
    }

    func height(_ text: String, _ font: UIFont, _ width: CGFloat) -> CGFloat {
        ceil((text as NSString).boundingRect(with: CGSize(width: width, height: .greatestFiniteMagnitude), options: [.usesLineFragmentOrigin],
                                             attributes: [.font: font], context: nil).height)
    }

    /// A message taller than a page would be cut off at its foot, so it is
    /// split into page-sized pieces, each after the first marked continued.
    private func pieces(_ text: String) -> [String] { split(text).map(\.text) }

    private func split(_ text: String) -> [(text: String, height: CGFloat)] { Self.split(text, most: style.pieceHeight, height: textHeight) }

    /// Any text in pieces no taller than `most`, by whoever measures it.
    static func split(_ text: String, most: CGFloat, height: (String) -> CGFloat) -> [(text: String, height: CGFloat)] {
        var rest = Substring(text)
        var out: [(text: String, height: CGFloat)] = []
        var tall = height(text)
        while tall > most {
            // The most characters that fit, found by halving; text with no
            // spaces (Chinese, Japanese, a long link) splits there too.
            var low = 1, high = rest.count
            while low < high {
                let middle = (low + high + 1) / 2
                if height(String(rest.prefix(middle))) <= most { low = middle } else { high = middle - 1 }
            }
            var cut = rest.index(rest.startIndex, offsetBy: low)
            if let space = rest[..<cut].lastIndex(where: \.isWhitespace),
               rest.distance(from: rest.startIndex, to: space) > low / 2 {
                cut = rest.index(after: space)
            }
            let piece = String(rest[..<cut])
            out.append((piece, height(piece)))
            rest = rest[cut...]
            tall = height(String(rest))
        }
        out.append((String(rest), tall))
        return out
    }

    /// The line over a message. "No. ", " · Reaction" and "(continued)" are what Grey Mirror looks for.
    private func meta(_ item: ExportDocument.Item, piece: Int) -> String {
        let number = item.number.formatted()
        guard piece == 0 else { return "No. \(number) (continued)" }
        return "No. \(number) · \(timeFormat.string(from: item.date)) · \(document.senderLine(item))\(document.kind(item))"
    }

    /// The size a photo is drawn at, read without decoding it.
    private static func pictureSize(_ url: URL, in box: CGSize) -> CGSize? {
        guard pictureKinds.contains(url.pathExtension.lowercased()),
              let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              var width = (properties[kCGImagePropertyPixelWidth] as? NSNumber)?.doubleValue,
              var height = (properties[kCGImagePropertyPixelHeight] as? NSNumber)?.doubleValue,
              width > 0, height > 0 else { return nil }
        if ((properties[kCGImagePropertyOrientation] as? NSNumber)?.intValue ?? 1) >= 5 { swap(&width, &height) }
        let scale = min(box.width / width, box.height / height, 1)
        return CGSize(width: ceil(width * scale), height: ceil(height * scale))
    }

    // MARK: Pages

    /// Settled before anything is drawn, so every page can say "of N".
    func paginate(_ measured: Measured) throws -> Pages { bind(measured, breaks(measured), try Exporter.digest(document)) }

    /// The first pages of a chat, from its first messages alone. They fall just as they do in the
    /// whole file; how many there will be, and the SHA-256, are left open.
    func firstPages(_ most: Int) throws -> Pages? {
        let measured = try measure(first: most * 80), found = breaks(measured)
        // The last page may go on with messages that weren't measured.
        guard found.count > 1, let end = found.last else { return nil }
        return bind(Measured(rows: Array(measured.rows[..<end]), pictures: measured.pictures, nameHeight: measured.nameHeight), found.dropLast(), ExportDocument.uncounted, isWhole: false)
    }

    private func breaks(_ measured: Measured) -> [Int] {
        let rows = measured.rows, room = style.bottom - style.margin
        var breaks: [Int] = [0]
        var y = style.margin
        for (index, row) in rows.enumerated() {
            let needed = min(CGFloat(row.height), room)
            // A day heading goes to the next page with the message under it.
            let next = row.message < 0 && index + 1 < rows.count ? min(CGFloat(rows[index + 1].height), room - needed) : 0
            if y + needed + next > style.bottom { breaks.append(index); y = style.margin + (row.carriesOn ? style.metaLine : 0) }
            y += needed
        }
        return breaks
    }

    private static let shotsOnPage = 4

    /// Puts the pages of messages together with the ones around them, in one file or in several.
    private func bind(_ measured: Measured, _ breaks: [Int], _ fingerprint: String, isWhole: Bool = true) -> Pages {
        var shots: [Shot] = [], firstShot: [Int: Int] = [:]
        /// How many photos there are up to the end of each page of messages.
        var shown: [Int] = []
        if document.options.attachments == .appendix {
            // A photo follows the page that names it, so it is always in the same volume.
            for at in breaks.indices {
                let end = at + 1 < breaks.count ? breaks[at + 1] : measured.rows.count
                for row in measured.rows[breaks[at]..<end] where row.pieces == Row.file {
                    let message = Int(row.message)
                    guard let picture = measured.pictures[message]?.first(where: { $0.place == Int(row.piece) }) else { continue }
                    if firstShot[message] == nil { firstShot[message] = shots.count }
                    shots.append(Shot(message: message, picture: picture))
                }
                shown.append(shots.count)
            }
        }
        func photoPages(_ photos: Range<Int>) -> Int { (photos.count + Self.shotsOnPage - 1) / Self.shotsOnPage }
        let most = !isWhole ? .max : document.options.pagesPerVolume.map { min(max($0, ExportOptions.volumePages.lowerBound), ExportOptions.volumePages.upperBound) } ?? .max
        let last = document.options.closingPage && isWhole ? 1 : 0

        func bound(covers: Int) -> (sheets: [Sheet], volumes: [Range<Int>]) {
            var parts: [(messages: Range<Int>, photos: Range<Int>)] = []
            var start = 0, photos = 0, front = covers
            for at in breaks.indices {
                let through = shown.isEmpty ? 0 : shown[at]
                let needed = front + at - start + 1 + photoPages(photos..<through) + (at == breaks.count - 1 ? last : 0)
                if needed > most, at > start {
                    let before = shown.isEmpty ? 0 : shown[at - 1]
                    parts.append((start..<at, photos..<before))
                    (start, photos, front) = (at, before, 1)
                }
            }
            parts.append((start..<breaks.count, photos..<shots.count))
            var sheets: [Sheet] = [], volumes: [Range<Int>] = []
            for (volume, part) in parts.enumerated() {
                let first = sheets.count
                sheets += volume == 0 ? (0..<covers).map(Sheet.cover) : [.opening(volume: volume)]
                sheets += part.messages.map(Sheet.messages)
                sheets += stride(from: part.photos.lowerBound, to: part.photos.upperBound, by: Self.shotsOnPage).map {
                    .photos($0..<min($0 + Self.shotsOnPage, part.photos.upperBound))
                }
                if volume == parts.count - 1, last > 0 { sheets.append(.closing) }
                volumes.append(first..<sheets.count)
            }
            return (sheets, volumes)
        }
        // The cover says how many pages there are, and takes one or more of them itself.
        var covers = coverPages(.init(pages: breaks.count + 1, volumes: 1, isCounted: isWhole), fingerprint: fingerprint).count
        var whole = bound(covers: covers)
        for _ in 0..<4 {
            let needed = coverPages(.init(pages: whole.sheets.count, volumes: whole.volumes.count, isCounted: isWhole), fingerprint: fingerprint).count
            if needed == covers { break }
            covers = needed
            whole = bound(covers: covers)
        }
        var shotPages = [Int](repeating: 0, count: shots.count)
        for (page, sheet) in whole.sheets.enumerated() { if case .photos(let range) = sheet { for shot in range { shotPages[shot] = page } } }
        return Pages(measured: measured, breaks: breaks, shots: shots, sheets: whole.sheets, volumes: whole.volumes, fingerprint: fingerprint, isWhole: isWhole,
                     firstShot: firstShot, shotPages: shotPages)
    }

    func laidOut(_ report: (Double) -> Void = { _ in }) throws -> Pages { 
        try paginate(document.measurements?.rows(for: document) { try measure(report) } ?? measure(report))
    }

    // MARK: Drawing

    /// One file for each volume, given its place from 1 and how many there are.
    func write(progress: @escaping @Sendable (Double) -> Void, to url: (_ pages: Pages, _ volume: Int) throws -> URL) throws -> (pages: Pages, files: [URL]) {
        // Progress goes to the screen in half-percent steps, not once a page.
        var reported = -1.0
        func report(_ value: Double) {
            guard value - reported >= 0.005 else { return }
            reported = value
            progress(value)
        }
        let pages = try laidOut { report(0.5 * $0) }
        var files: [URL] = []
        for (volume, range) in pages.volumes.enumerated() {
            let file = try url(pages, volume)
            try write(range, of: pages, to: file) { report(0.5 + 0.5 * Double($0) / Double(max(pages.count, 1))) }
            files.append(file)
        }
        return (pages, files)
    }

    private func write(_ range: Range<Int>, of pages: Pages, to url: URL, _ report: (Int) -> Void) throws {
        let options = document.options, format = UIGraphicsPDFRendererFormat()
        var info = [kCGPDFContextTitle as String: "Messages with \(document.record.chat)", kCGPDFContextCreator as String: "Unbubble"]
        if !options.exporter.isEmpty { info[kCGPDFContextAuthor as String] = options.exporter }
        if !options.caseName.isEmpty { info[kCGPDFContextSubject as String] = options.caseName }
        format.documentInfo = info
        try UIGraphicsPDFRenderer(bounds: style.page, format: format).writePDF(to: url) { context in
            PDFText.$shapes.withValue(PDFText.Shapes()) {
                for page in range where !Task.isCancelled {
                    autoreleasepool {
                        context.beginPage()
                        draw(page, of: pages, in: context.cgContext)
                        report(page)
                    }
                }
            }
            CGPDFContextSetOutline(context.cgContext, outline(range, of: pages) as CFDictionary)
        }
        try Exporter.check(url, pages: range.count)
        Exporter.protect(url)
    }

    /// The list a PDF reader shows beside the pages: the cover, each month, the photos. A
    /// label stamped on the pages is in it too.
    private func outline(_ range: Range<Int>, of pages: Pages) -> [String: Any] {
        let month = DateFormatter(), year = DateFormatter()
        for format in [month, year] {
            if document.isOwnZone { format.timeZone = document.zone }
            if document.options.clock != .phone { format.locale = document.options.clock.locale }
        }
        month.setLocalizedDateFormatFromTemplate("MMMMyyyy")
        year.setLocalizedDateFormatFromTemplate("yyyy")
        func entry(_ title: String, _ page: Int, _ children: [[String: Any]] = []) -> [String: Any] {
            let label = document.options.bates.map { " · " + $0.label(page: page) } ?? ""
            var entry: [String: Any] = [kCGPDFOutlineTitle as String: title + label, kCGPDFOutlineDestination as String: page - range.lowerBound + 1]
            if !children.isEmpty { entry[kCGPDFOutlineChildren as String] = children }
            return entry
        }
        var months: [(year: String, title: String, page: Int)] = [], ends: [[String: Any]] = [], starts: [[String: Any]] = []
        for page in range {
            switch pages.sheets[page] {
            case .cover(0): starts.append(entry("Message record", page))
            case .opening(let volume): starts.append(entry("Volume \((volume + 1).formatted())", page))
            case .messages(let at):
                // Only a day's heading can begin a month, or a page that opens a volume.
                let rows = pages.measured.rows, own = pages.rows(at)
                for index in own where rows[index].message < 0 || (index == own.lowerBound && months.isEmpty) {
                    guard let message = rows[index...].first(where: { $0.message >= 0 }) else { continue }
                    let date = document[Int(message.message)].date, title = month.string(from: date)
                    if title != months.last?.title { months.append((year.string(from: date), title, page)) }
                }
            case .photos(let shots): if shots.lowerBound == 0 || ends.isEmpty { ends.append(entry("Photos", page)) }
            case .closing: ends.append(entry("Checking this record", page))
            case .cover: break
            }
        }
        var middle: [[String: Any]] = []
        if months.count <= 24 {
            middle = months.map { entry($0.title, $0.page) }
        } else {
            // Years of messages: the months stand under their years.
            var at = 0
            while at < months.count {
                let end = months[at...].firstIndex { $0.year != months[at].year } ?? months.count
                middle.append(entry(months[at].year, months[at].page, months[at..<end].map { entry($0.title, $0.page) }))
                at = end
            }
        }
        return [kCGPDFOutlineChildren as String: starts + middle + ends]
    }

    var pageSize: CGSize { style.page.size }

    /// One page, the cover being 0, into UIKit's current context.
    func draw(_ page: Int, of pages: Pages, in context: CGContext) {
        // A page's emoji are pictures in colour. Over white, a layer that takes the colour out
        // of what is under it leaves the words as words.
        if style.isGray { UIColor.white.setFill(); context.fill(style.page) }
        defer {
            if style.isGray {
                context.saveGState()
                context.setBlendMode(.saturation)
                context.setFillColor(gray: 0.5, alpha: 1)
                context.fill(style.page)
                context.restoreGState()
            }
        }
        switch pages.sheets[page] {
        case .cover(let at): cover(at, pages: pages)
        case .opening(let volume): opening(volume, pages: pages)
        case .messages(let at): messages(pages.rows(at), pages, in: context)
        case .photos(let range): photos(range, pages, in: context)
        case .closing: closing(pages: pages)
        }
        edges(page, of: pages)
    }

    private func messages(_ range: Range<Int>, _ pages: Pages, in context: CGContext) {
        let measured = pages.measured, rows = measured.rows, margin = style.margin, bottom = style.bottom
        var y = margin
        func isMine(_ item: ExportDocument.Item) -> Bool { style.isBubbles && item.side == .me }
        func heading(_ item: ExportDocument.Item, piece: Int) {
            let text = meta(item, piece: piece), attributes: [NSAttributedString.Key: Any] = [.font: style.metaFont, .foregroundColor: UIColor.darkGray]
            // As it always was, for the page it always was: only new looks and sizes can need it cut.
            guard style.isBubbles || style.scale != 1 else { return PDFText.line(text, at: CGPoint(x: margin, y: y), attributes) }
            line(text, at: y, attributes, isRight: isMine(item))
        }
        for at in range {
            let row = rows[at]
            if row.message < 0 {
                // A heading names the day of the message that follows it.
                let next = rows[(at + 1)...].first { $0.message >= 0 }.map { Int($0.message) } ?? 0
                let day = dayFormat.string(from: document[next].date), attributes: [NSAttributedString.Key: Any] = [.font: style.dayFont, .foregroundColor: UIColor.black]
                let x = style.isBubbles ? (style.page.width - (day as NSString).size(withAttributes: attributes).width) / 2 : margin
                PDFText.line(day, at: CGPoint(x: x, y: y + style.dayDrop), attributes)
                y += style.dayLine
                continue
            }
            let item = document[Int(row.message)], part = Int(row.piece)
            if at == range.lowerBound, row.carriesOn {
                heading(item, piece: 1)
                y += style.metaLine
            }
            switch row.pieces {
            case Row.photo:
                let picture = measured.pictures[item.index]?[part]
                if let picture, let photo = photo(picture.url) {
                    let frame = CGRect(origin: CGPoint(x: isMine(item) ? style.page.width - margin - picture.size.width : margin, y: y + Self.pictureGap / 2), size: picture.size)
                    draw(photo, in: frame, context)
                } else {
                    write("[This photo could not be opened]", in: CGRect(x: margin, y: y + Self.pictureGap / 2, width: style.width, height: bottom - y), .darkGray)
                }
            case Row.file:
                // One line: what wraps would read as part of the message.
                var name = document.files(item)[part]
                let attributes: [NSAttributedString.Key: Any] = [.font: style.bodyFont, .foregroundColor: UIColor.darkGray]
                if let first = pages.firstShot[item.index], let place = measured.pictures[item.index]?.firstIndex(where: { $0.place == part }) {
                    let shot = first + place
                    name += " (Photo \((shot + 1).formatted()), page \((pages.shotPages[shot] + 1).formatted()))"
                    if place == 0 { context.addDestination("message-\(item.index)" as CFString, at: context.convertToDeviceSpace(CGPoint(x: 0, y: max(0, y - 40)))) }
                    context.setDestination("photo-\(shot + 1)" as CFString, for: context.convertToDeviceSpace(CGRect(x: margin, y: y, width: style.width, height: measured.nameHeight)))
                }
                line(name, at: y, attributes, isRight: isMine(item), breaking: .byTruncatingMiddle, tall: measured.nameHeight)
            default:
                heading(item, piece: part)
                let text = row.pieces == 1 ? item.body : pieces(item.body)[part]
                if !text.isEmpty { words(text, of: item, at: y + style.metaLine, in: context) }
            }
            y += min(CGFloat(row.height), bottom - margin)
        }
    }

    /// A message's words, on the page or in a bubble.
    private func words(_ text: String, of item: ExportDocument.Item, at top: CGFloat, in context: CGContext) {
        let links = document.options.links ? PDFText.links(in: text) : []
        var frame = CGRect(x: style.margin, y: top, width: style.width, height: max(0, style.bottom - top))
        var attributes: [NSAttributedString.Key: Any] = [.font: style.bodyFont, .foregroundColor: UIColor.black]
        if style.isBubbles {
            let size = (text as NSString).boundingRect(with: CGSize(width: style.textWidth, height: .greatestFiniteMagnitude), options: [.usesLineFragmentOrigin],
                                                       attributes: [.font: style.bodyFont], context: nil).size
            let tall = textHeight(text), isRightToLeft = PDFText.isRightToLeft(text)
            var bubble = CGRect(x: style.margin, y: top, width: ceil(size.width) + style.bubble.dx * 2, height: tall + style.bubble.dy * 2)
            if item.side == .me { bubble.origin.x = style.page.width - style.margin - bubble.width }
            fill(bubble, for: item)
            // Wrapped to the width it was measured at: a hair less can turn a line.
            frame = CGRect(x: isRightToLeft ? bubble.maxX - style.bubble.dx - style.textWidth : bubble.minX + style.bubble.dx, y: top + style.bubble.dy,
                           width: style.textWidth, height: tall)
            if isRightToLeft {
                let paragraph = NSMutableParagraphStyle()
                (paragraph.alignment, paragraph.baseWritingDirection) = (.right, .rightToLeft)
                attributes[.paragraphStyle] = paragraph
            }
            if item.text.isEmpty { attributes[.foregroundColor] = UIColor.darkGray }
        }
        // On the plain page a link looks like the rest of the words, as it always did.
        PDFText.block(text, in: frame, attributes, underlined: style.isBubbles ? links : [])
        PDFText.open(links, of: text, in: frame, attributes, in: context)
    }

    /// Sent on the right and filled, received on the left, and a broken outline where nobody
    /// knows. The three can be told apart without any colour.
    private func fill(_ frame: CGRect, for item: ExportDocument.Item) {
        let isMine = item.side == .me, radius = min(12, frame.height / 2)
        // The corner by the sender is nearly square.
        let path = UIBezierPath(roundedRect: frame.insetBy(dx: 0.4, dy: 0.4), byRoundingCorners: isMine ? [.topLeft, .topRight, .bottomLeft] : [.topLeft, .topRight, .bottomRight],
                                cornerRadii: CGSize(width: radius, height: radius))
        path.lineWidth = 0.8
        let isPlain = item.message.isReaction || item.side == .unknown || item.isPending
        switch item.side {
        case _ where isPlain: UIColor.white.setFill()
        case .me: (style.isGray ? UIColor(white: 0.86, alpha: 1) : UIColor(red: 0.80, green: 0.945, blue: 0.975, alpha: 1)).setFill()
        default: (style.isGray ? UIColor.white : UIColor(white: 0.93, alpha: 1)).setFill()
        }
        path.fill()
        if isPlain || style.isGray {
            if item.side == .unknown || item.isPending { path.setLineDash([3, 2], count: 2, phase: 0) }
            UIColor(white: 0.45, alpha: 1).setStroke()
            path.stroke()
        }
    }

    /// Photos in a bubble have its round corners, and an edge, so a white one can be seen.
    private func draw(_ photo: UIImage, in frame: CGRect, _ context: CGContext) {
        guard style.isBubbles else { return photo.draw(in: frame) }
        let edge = UIBezierPath(roundedRect: frame, cornerRadius: 10)
        context.saveGState()
        edge.addClip()
        photo.draw(in: frame)
        context.restoreGState()
        edge.lineWidth = 0.5
        UIColor(white: 0.7, alpha: 1).setStroke()
        edge.stroke()
    }

    func write(_ text: String, in frame: CGRect, _ color: UIColor, _ font: UIFont? = nil) {
        PDFText.block(text, in: frame, [.font: font ?? style.bodyFont, .foregroundColor: color])
    }

    /// One line on the left or the right of the page, cut where it doesn't fit.
    func line(_ text: String, at y: CGFloat, _ attributes: [NSAttributedString.Key: Any], isRight: Bool = false, x: CGFloat? = nil, width: CGFloat? = nil,
              breaking: NSLineBreakMode = .byTruncatingTail, tall: CGFloat? = nil) {
        let room = width ?? style.width, left = x ?? style.margin, size = (text as NSString).size(withAttributes: attributes)
        guard size.width > room else {
            return PDFText.line(text, at: CGPoint(x: isRight ? left + room - size.width : left, y: y), attributes)
        }
        let cut = NSMutableParagraphStyle()
        cut.lineBreakMode = breaking
        (text as NSString).draw(in: CGRect(x: left, y: y, width: room, height: tall ?? ceil(size.height)), withAttributes: attributes.merging([.paragraphStyle: cut]) { $1 })
    }

    // MARK: Photos after the messages

    private var shotGap: CGFloat { 16 }
    private var shotTop: CGFloat { style.margin + style.dayLine }
    /// The room for one photo, two across and two down, over its three lines.
    private var shotCell: CGSize { CGSize(width: (style.width - shotGap) / 2, height: (style.bottom - shotTop - shotGap) / 2) }
    private var shotBox: CGSize { CGSize(width: shotCell.width, height: shotCell.height - style.metaLine * 3 - 6) }

    private func photos(_ range: Range<Int>, _ pages: Pages, in context: CGContext) {
        PDFText.line("Photos", at: CGPoint(x: style.margin, y: style.margin), [.font: style.dayFont, .foregroundColor: UIColor.black])
        let cell = shotCell, box = shotBox
        let bold: [NSAttributedString.Key: Any] = [.font: style.metaFont, .foregroundColor: UIColor.black]
        let plain: [NSAttributedString.Key: Any] = [.font: UIFont.systemFont(ofSize: style.metaFont.pointSize), .foregroundColor: UIColor.darkGray]
        let when = document.format(.medium, .medium)
        for (place, index) in range.enumerated() {
            let shot = pages.shots[index], item = document[shot.message], size = shot.picture.size
            let x = style.margin + CGFloat(place % 2) * (cell.width + shotGap), top = shotTop + CGFloat(place / 2) * (cell.height + shotGap)
            let frame = CGRect(x: x, y: top + box.height - size.height, width: size.width, height: size.height)
            context.addDestination("photo-\(index + 1)" as CFString, at: context.convertToDeviceSpace(CGPoint(x: 0, y: max(0, frame.minY - 20))))
            context.setDestination("message-\(shot.message)" as CFString, for: context.convertToDeviceSpace(CGRect(x: x, y: top, width: cell.width, height: cell.height)))
            if let photo = photo(shot.picture.url, pixels: 1_000) {
                photo.draw(in: frame)
            } else {
                write("[This photo could not be opened]", in: CGRect(x: x, y: top + box.height - 40, width: cell.width, height: 40), .darkGray)
            }
            var y = top + box.height + 5
            line("Photo \((index + 1).formatted()) · No. \(item.number.formatted())", at: y, bold, x: x, width: cell.width)
            y += style.metaLine
            line("\(when.string(from: item.date)) · \(document.senderLine(item))", at: y, plain, x: x, width: cell.width)
            y += style.metaLine
            line(item.attachments[shot.picture.place].file, at: y, plain, x: x, width: cell.width, breaking: .byTruncatingMiddle)
        }
    }

    private func photo(_ url: URL, pixels: Int = 720) -> UIImage? {
        let options: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true,
                                        kCGImageSourceThumbnailMaxPixelSize: pixels]
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              var picture = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else { return nil }
        if style.isGray, let context = CGContext(data: nil, width: picture.width, height: picture.height, bitsPerComponent: 8, bytesPerRow: 0,
                                                 space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue) {
            let whole = CGRect(x: 0, y: 0, width: picture.width, height: picture.height)
            context.setFillColor(gray: 1, alpha: 1)
            context.fill(whole)
            context.draw(picture, in: whole)
            picture = context.makeImage() ?? picture
        }
        // As JPEG data, which a PDF keeps as it is instead of storing every pixel.
        return UIImage(cgImage: picture).jpegData(compressionQuality: 0.75).flatMap(UIImage.init(data:))
    }

    // MARK: Head and foot of a page

    /// The day a page's messages were sent, or its first and last.
    private func days(_ page: ArraySlice<Row>) -> String {
        let sent = [page.first { $0.message >= 0 }, page.last { $0.message >= 0 }].compactMap { $0 }
            .map { footerDay.string(from: document[Int($0.message)].date) }
        return sent.first == sent.last ? sent.first ?? "" : sent.joined(separator: " to ")
    }

    private func edges(_ page: Int, of pages: Pages) {
        let options = document.options, volumes = pages.volumes.count
        var days = ""
        if case .messages(let at) = pages.sheets[page] { days = self.days(pages.measured.rows[pages.rows(at)]) }
        func text(_ fields: [ExportOptions.PageField], longest: Int) -> String {
            func short(_ name: String, least: Int = 0) -> String { name.count > max(longest, least) ? name.prefix(max(longest, least)) + "…" : name }
            return fields.map { field in
                switch field {
                case .caseName: return short(options.caseName)
                case .caseNumber: return options.caseNumber.isEmpty ? "" : "Case \(short(options.caseNumber, least: 14))"
                case .exhibit: return short(document.exhibit, least: 20) // cut to eight letters, only "Exhibit" would be left
                case .conversation: return "Conversation with \(short(document.record.chat))"
                case .days: return days
                case .page:
                    return (volumes > 1 ? "Volume \(pages.volume(of: page) + 1) of \(volumes) · " : "") + "Page \(page + 1) of \(pages.isWhole ? String(pages.count) : ExportDocument.uncounted)"
                case .documentID: return "ID \(ExportDocument.documentID(pages.fingerprint))"
                }
            }.filter { !$0.isEmpty }.joined(separator: " · ")
        }
        let size = min(10, 8 * max(1, style.scale))
        func line(_ fields: [ExportOptions.PageField], at y: CGFloat) {
            // Long names give way first: the page, the days and the ID are never cut for them.
            // The usual foot stays as it is.
            let isUsual = fields == ExportOptions.usualFooter && volumes == 1 && style.scale == 1
            var words = "", width: CGFloat = 0
            var attributes: [NSAttributedString.Key: Any] = [.font: UIFont.systemFont(ofSize: size), .foregroundColor: UIColor.gray]
            for longest in isUsual ? [50] : [50, 36, 24, 14, 8] {
                words = text(fields, longest: longest)
                width = (words as NSString).size(withAttributes: attributes).width
                if width <= style.width { break }
            }
            guard !words.isEmpty else { return }
            if !isUsual, width > style.width {
                // Everything at once is set a little smaller before anything more is cut.
                attributes[.font] = UIFont.systemFont(ofSize: max(6, size * style.width / width - 0.1))
                width = (words as NSString).size(withAttributes: attributes).width
            }
            if isUsual || width <= style.width {
                PDFText.line(words, at: CGPoint(x: (style.page.width - width) / 2, y: y), attributes)
            } else {
                self.line(words, at: y, attributes, breaking: .byTruncatingMiddle)
            }
        }
        line(options.header, at: style.margin - 22)
        line(options.footer, at: style.page.height - style.margin + 6)
        if let bates = options.bates {
            let label = bates.label(page: page) as NSString
            let attributes: [NSAttributedString.Key: Any] = [.font: UIFont.monospacedSystemFont(ofSize: 9, weight: .semibold), .foregroundColor: UIColor.black]
            let width = label.size(withAttributes: attributes).width
            let isLeft = bates.position == .topLeft || bates.position == .bottomLeft, isTop = bates.position == .topLeft || bates.position == .topRight
            label.draw(at: CGPoint(x: isLeft ? style.margin : style.page.width - style.margin - width, y: isTop ? 18 : style.page.height - 32), withAttributes: attributes)
        }
    }
}
