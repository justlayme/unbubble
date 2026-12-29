import UIKit

/// The pages of a PDF that are not messages: the cover, the first page of every volume after
/// the first, and the one that says how to check the record.
extension TranscriptPDF {
    /// One line of a table: a label and what it says, or a line of the table of people.
    private enum TableRow {
        case fact(ExportDocument.Fact)
        /// `goesOn` when the next line is more of the same person.
        case cells([String], isHead: Bool, goesOn: Bool)
    }

    private var noteFont: UIFont { .systemFont(ofSize: 9.5 * style.scale) }
    private var titleFont: UIFont { .systemFont(ofSize: 26, weight: .bold) }
    private var chatFont: UIFont { .systemFont(ofSize: 15 * style.scale) }
    private var tableLeft: CGFloat { min(200, 132 * style.scale) }
    private var tableTop: CGFloat { style.margin + 84 }
    /// What keeps the table of people apart from the list over it.
    private var headSpace: CGFloat { 8 }
    /// A name too long for a heading is whole in the table under it.
    private var isLongName: Bool { document.record.chat.count > 300 }
    private var title: String { "Conversation with \(isLongName ? document.record.chat.prefix(300) + "\u{2026}" : document.record.chat)" }

    // MARK: Cover

    /// The rows under the first three, and whether any of them were asked for: without any of
    /// those the cover is the one page it always was.
    private func coverTable(_ facts: [ExportDocument.Fact]) -> (rows: [TableRow], hasExtras: Bool) {
        var rows = facts.dropFirst(3).map(TableRow.fact)
        if isLongName { rows.insert(.fact(.init(label: "Conversation", value: document.record.chat)), at: 0) }
        let fields = document.options.people
        guard !fields.isEmpty else { return (rows.flatMap(parts), facts.contains(where: \.isExtra)) }
        // The people come after the case they are in and before how the rest is known.
        let typed: Set<String> = ["Prepared by", "Case", "Case number", "Exhibit"]
        let at = facts.dropFirst(3).prefix { $0.isExtra && typed.contains($0.label) }.count + (isLongName ? 1 : 0)
        rows.insert(contentsOf: document.peopleTable(fields).enumerated().map { .cells($1, isHead: $0 == 0, goesOn: false) }, at: at)
        return (rows.flatMap(parts), true)
    }

    /// A value too tall to be moved about in one piece, in shorter ones: they fill the page they
    /// begin on and go on over the next.
    static func coverPieces(_ text: String, height: (String) -> CGFloat) -> [(text: String, height: CGFloat)] {
        let tall = height(text)
        return tall > 400 ? split(text, most: 200, height: height) : [(text, tall)]
    }

    /// A row as it is, or in pieces.
    private func parts(_ row: TableRow) -> [TableRow] {
        func split(_ text: String, _ width: CGFloat) -> [String] { Self.coverPieces(text) { height($0, style.bodyFont, width) }.map(\.text) }
        switch row {
        case .fact(let fact):
            return split(fact.value, style.width - tableLeft).enumerated().map { .fact(.init(label: $0 == 0 ? fact.label : "\(fact.label), continued", value: $1, isExtra: fact.isExtra)) }
        case .cells(_, isHead: true, _): return [row]
        case .cells(let cells, _, _):
            let columns = zip(cells, columns(cells.count)).map { split($0, $1.width) }, count = columns.map(\.count).max() ?? 0
            return (0..<count).map { part in .cells(columns.map { part < $0.count ? $0[part] : "" }, isHead: false, goesOn: part < count - 1) }
        }
    }

    /// Where each column of the people begins and how wide it is.
    private func columns(_ count: Int) -> [(x: CGFloat, width: CGFloat)] {
        let fields = document.options.people
        var shares: [CGFloat] = [3, 3]
        if fields.contains(.contact) { shares.append(4) }
        if fields.contains(.messageCount) { shares.append(1.7) }
        let whole = shares.reduce(0, +)
        var widths = shares.map { style.width * $0 / whole }
        if fields.contains(.messageCount), let last = widths.last {
            // "Messages" stays one word at every size, at the cost of the columns that wrap.
            let least = ceil(("Messages" as NSString).size(withAttributes: [.font: style.metaFont]).width) + 10
            if least > last { widths = widths.dropLast().map { $0 * (style.width - least) / (style.width - last) } + [least] }
        }
        var x: CGFloat = 0
        return widths.prefix(count).map { width in
            defer { x += width }
            return (x, width - 8)
        }
    }

    private func height(_ row: TableRow) -> CGFloat {
        switch row {
        case .fact(let fact):
            return max(height(fact.label, style.metaFont, tableLeft - 10), height(fact.value, style.bodyFont, style.width - tableLeft))
        case .cells(let cells, let isHead, _):
            return (zip(cells, columns(cells.count)).map { height($0, isHead ? style.metaFont : style.bodyFont, $1.width) }.max() ?? 0) + (isHead ? headSpace : 0)
        }
    }

    private func draw(_ row: TableRow, at y: CGFloat, height: CGFloat) {
        switch row {
        case .fact(let fact):
            write(fact.label, in: CGRect(x: style.margin, y: y + style.bodyFont.ascender - style.metaFont.ascender, width: tableLeft - 10, height: height), .darkGray, style.metaFont)
            write(fact.value, in: CGRect(x: style.margin + tableLeft, y: y, width: style.width - tableLeft, height: height), .black)
        case .cells(let cells, let isHead, let goesOn):
            for (cell, column) in zip(cells, columns(cells.count)) {
                write(cell, in: CGRect(x: style.margin + column.x, y: y + (isHead ? headSpace : 0), width: column.width, height: height), isHead ? .darkGray : .black, isHead ? style.metaFont : style.bodyFont)
            }
            guard !goesOn else { return }
            // A line under each: the cells wrap, and one person's must not read as another's.
            UIColor(white: isHead ? 0.45 : 0.8, alpha: 1).setFill()
            UIRectFill(CGRect(x: style.margin, y: y + height + 2.5, width: style.width, height: 0.5))
        }
    }

    /// Which rows of the table under the first three stand on which page of the cover.
    func coverPages(_ paging: ExportDocument.Paging, fingerprint: String) -> [Range<Int>] {
        let facts = document.facts(fingerprint: fingerprint, paging: paging)
        let (table, hasExtras) = coverTable(facts)
        let heights = table.map(height), noteHeight = height(document.note(for: .pdf), noteFont, style.width) + 12
        let first = headHeight(facts)
        // With nothing chosen the rows stand closer, and may come as near as the foot of the page.
        let isUsual = !hasExtras && style.scale == 1
        if first + heights.reduce(0, +) + CGFloat(table.count) * (isUsual ? 1 : 3) + noteHeight <= (isUsual ? style.page.height - style.margin : style.bottom) { return [0..<table.count] }
        var ranges: [Range<Int>] = [], start = 0, y = first
        for (index, height) in heights.enumerated() {
            // The first page can be left with no row at all, under a long name.
            if y + height > style.bottom, index > start || ranges.isEmpty {
                ranges.append(start..<index)
                (start, y) = (index, style.margin + 40)
            }
            y += height + 7
        }
        ranges.append(start..<heights.count)
        // The note goes under the last row, on a page of its own if it must.
        if y + noteHeight > style.bottom { ranges.append(heights.count..<heights.count) }
        return ranges
    }

    /// Where the table begins, under the title and the three lines that stand on their own.
    private func headHeight(_ facts: [ExportDocument.Fact]) -> CGFloat {
        var y = tableTop
        y += height("Message record", titleFont, style.width) + 8
        y += height(title, chatFont, style.width) + 28
        for fact in facts.prefix(3) { y += height(fact.label, style.metaFont, style.width) + 2 + height(fact.value, style.bodyFont, style.width) + 12 }
        return y + 4
    }

    /// Words over the whole width, and how far down they reach.
    private func paragraph(_ text: String, _ font: UIFont, at y: CGFloat, color: UIColor = .black) -> CGFloat {
        let tall = height(text, font, style.width)
        write(text, in: CGRect(x: style.margin, y: y, width: style.width, height: tall), color, font)
        return y + tall
    }

    func cover(_ page: Int, pages: Pages) {
        let ranges = coverPages(pages.paging, fingerprint: pages.fingerprint)
        let facts = document.facts(fingerprint: pages.fingerprint, paging: pages.paging)
        let (table, _) = coverTable(facts)
        var y: CGFloat
        if page == 0 {
            y = head()
            // The span and the count stand on their own, label above value, as Grey Mirror reads
            // them. The rest is a list of two columns: with everything there is to say, one above
            // the other would run off the page.
            for fact in facts.prefix(3) {
                y = paragraph(fact.label, style.metaFont, at: y, color: .darkGray) + 2
                y = paragraph(fact.value, style.bodyFont, at: y) + 12
            }
            y += 4
        } else {
            _ = paragraph("Message record, continued", .systemFont(ofSize: 15 * style.scale, weight: .bold), at: style.margin)
            y = style.margin + 40
        }
        guard page < ranges.count else { return }
        let rows = table[ranges[page]], heights = rows.map(height), note = document.note(for: .pdf)
        let noteHeight = style.scale == 1 && document.options.people.isEmpty ? 60 : height(note, noteFont, style.width) + 12
        let gap = ranges.count > 1 ? 7
            : min(7, max(1, (style.bottom - noteHeight - y - heights.reduce(0, +)) / CGFloat(max(table.count, 1))))
        for (row, height) in zip(rows, heights) {
            draw(row, at: y, height: height)
            y += height + gap
        }
        if page == ranges.count - 1 { _ = paragraph(note, noteFont, at: y + 12, color: .darkGray) }
    }

    /// The mark, "Message record" and whose conversation it is, as every volume begins.
    private func head() -> CGFloat {
        Exporter.mark(at: CGPoint(x: style.margin, y: style.margin), pitch: 3.2, isGray: style.isGray)
        let y = paragraph("Message record", titleFont, at: tableTop) + 8
        return paragraph(title, chatFont, at: y) + 28
    }

    /// Each label over its value. Side by side, a PDF reader copies a short list down one
    /// column and then the other, and the SHA-256 is cut in two.
    ///
    /// What the reader typed is whole on the cover. Where it would push the rest off this page,
    /// `under` being what comes after the list, only its beginning is here.
    private func list(_ rows: [(String, String)], from top: CGFloat, under: CGFloat = 0) -> CGFloat {
        let typed: Set<String> = ["Prepared by", "Case", "Case number", "Exhibit"]
        var y = top, shown = rows
        for longest in [Int.max, 400, 200, 100, 40] {
            shown = rows.map { typed.contains($0.0) && $0.1.count > longest ? ($0.0, "\($0.1.prefix(longest))\u{2026} (whole on the cover)") : $0 }
            let tall = shown.filter { !$0.1.isEmpty }.reduce(0) { $0 + height($1.0, style.metaFont, style.width) + height($1.1, style.bodyFont, style.width) + 9 }
            if top + tall + under <= style.page.height - style.margin { break }
        }
        for (label, value) in shown where !value.isEmpty {
            y = paragraph(label, style.metaFont, at: y, color: .darkGray) + 1
            y = paragraph(value, style.bodyFont, at: y) + 8
        }
        return y
    }

    // MARK: A volume after the first

    /// Says what this file holds. What the whole record holds, and lacks, is in volume 1.
    func opening(_ volume: Int, pages: Pages) {
        let range = pages.volumes[volume], options = document.options
        let note = "Exported by the Unbubble app. This volume goes on from volume \(volume). The first page of volume 1 says what the whole record holds and what is missing from it. "
            + "The SHA-256 above is that of the CSV of the whole record."
        var y = head()
        y = paragraph("Volume \(volume + 1) of \(pages.volumes.count)", .systemFont(ofSize: 15 * style.scale, weight: .bold), at: y) + 16
        let held = held(pages, volume), day = document.format(.long)
        let days = [held.first, held.last].map { day.string(from: document[$0].date) }
        y = list([
            ("Case", options.caseName), ("Case number", options.caseNumber), ("Exhibit", options.exhibit),
            ("Messages", "No. \(document[held.first].number.formatted()) to No. \(document[held.last].number.formatted())"),
            ("Dates", days[0] == days[1] ? days[0] : "\(days[0]) to \(days[1])"),
            ("Pages", "\((range.lowerBound + 1).formatted()) to \(range.upperBound.formatted()) of \(pages.count.formatted())"),
            ("Page labels", options.bates.map { "\($0.label(page: range.lowerBound)) to \($0.label(page: range.upperBound - 1))" } ?? ""),
            ("Time zone", document.zone.identifier),
            ("SHA-256 of the CSV", pages.fingerprint),
        ], from: y, under: 12 + height(note, noteFont, style.width))
        _ = paragraph(note, noteFont, at: y + 12, color: .darkGray)
    }

    /// The first and last message with anything on the pages of one volume.
    func held(_ pages: Pages, _ volume: Int) -> (first: Int, last: Int) {
        var first: Int?, last = 0
        for page in pages.volumes[volume] {
            guard case .messages(let at) = pages.sheets[page] else { continue }
            let rows = pages.measured.rows[pages.rows(at)]
            if first == nil { first = rows.first { $0.message >= 0 }.map { Int($0.message) } }
            if let row = rows.last(where: { $0.message >= 0 }) { last = Int(row.message) }
        }
        return (first ?? 0, last)
    }

    // MARK: The last page

    /// The whole SHA-256, what the short one on the pages is, and what neither can show.
    func closing(pages: Pages) {
        let y = paragraph("Checking this record", .systemFont(ofSize: 18 * min(style.scale, 1.25), weight: .bold), at: style.margin) + 18
        let first = document[0].number, last = document[document.count - 1].number
        var id = "\(ExportDocument.documentID(pages.fingerprint)), the first 12 characters of the SHA-256 below."
        if (document.options.header + document.options.footer).contains(.documentID) { id += " It is on every page, so a loose page can be matched to this record" }
        _ = list([
            ("Prepared by", document.options.exporter),
            ("Messages", "\(document.count.formatted()), No. \(first.formatted()) to No. \(last.formatted())"),
            ("Pages", pages.count.formatted() + (pages.volumes.count > 1 ? " in \(pages.volumes.count.formatted()) volumes" : "")),
            ("Document ID", id),
            ("SHA-256 of the CSV", pages.fingerprint),
            ("Messages read with", document.readWith ?? ""),
            ("File made with", document.madeWith ?? ""),
            ("How to check", "Work out the SHA-256 of the CSV that was made with this PDF and compare it with the one above. " + ExportDocument.hashHowTo),
            ("What it shows", ExportDocument.hashMeaning),
            ("This PDF's own SHA-256", "A file cannot hold its own." + (document.options.format == .package ? " This one's is in \(Exporter.PackageName.list), beside it"
                : document.options.manifest || pages.volumes.count > 1 ? " This one's is in Manifest.txt, beside it" : "")),
        ], from: y)
    }
}
