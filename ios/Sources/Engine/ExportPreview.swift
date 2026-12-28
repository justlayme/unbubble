import UIKit

/// The first of a file, made the way the file itself is, to look at before it is made.
enum ExportPreview: Sendable {
    /// Some of a PDF's pages, and how many it will have. The pages are the PDF's own.
    /// Nil while the rest is still being measured.
    case pages(Data, shown: Int, of: Int?, volumes: Int)
    /// The first rows of a spreadsheet, its headings first, and how many messages it holds.
    case table([[String]], messages: Int)
    case text(String, isCut: Bool)
    /// A web page, cut short after a message.
    case web(String, isCut: Bool)

    /// Enough to see how a file looks, and quick to draw.
    static let firstPages = 8
    private static let rows = 40

    /// What to make the document of. A web page's photos are named and not shown: hundreds of
    /// them inside a preview would be the whole file.
    static func options(_ options: ExportOptions) -> ExportOptions {
        var options = options
        if options.format == .html, options.attachments != .left { options.attachments = .names }
        return options
    }

    /// Measuring a long chat takes seconds. `soon` is given its first pages at once, when there is
    /// a wait for the rest. Call off the main thread; a cancelled task stops it.
    static func make(_ document: ExportDocument, soon: (ExportPreview) -> Void = { _ in }) throws -> ExportPreview {
        guard document.count > 0 else { throw Exporter.Failure.nothing }
        switch document.options.format {
        case .pdf, .package: return try pages(document, soon)
        case .csv, .bundle: return try table(document)
        case .text, .html, .json: return try words(document)
        }
    }

    /// A chat longer than this keeps somebody waiting.
    private static let long = 2_000

    private static func pages(_ document: ExportDocument, _ soon: (ExportPreview) -> Void) throws -> ExportPreview {
        let pdf = TranscriptPDF(document)
        if document.count > long, document.measurements?.hasRows(for: document) != true, let first = try pdf.firstPages(firstPages) {
            let shown = Array(0..<min(firstPages, first.count))
            soon(.pages(try drawn(shown, of: first, pdf), shown: shown.count, of: nil, volumes: 1))
        }
        let pages = try pdf.laidOut { _ in }
        // The first pages, then the first with photos after the messages and the last one, when
        // they are further on: somebody who has just asked for either wants to see it.
        var chosen = Array(0..<min(firstPages, pages.count))
        for index in [pages.sheets.firstIndex { if case .photos = $0 { true } else { false } }, pages.sheets.firstIndex(of: .closing)].compactMap({ $0 }) where !chosen.contains(index) {
            chosen.append(index)
        }
        return .pages(try drawn(chosen, of: pages, pdf), shown: chosen.count, of: pages.count, volumes: pages.volumes.count)
    }

    private static func drawn(_ chosen: [Int], of pages: TranscriptPDF.Pages, _ pdf: TranscriptPDF) throws -> Data {
        let data = UIGraphicsPDFRenderer(bounds: pdf.style.page).pdfData { context in
            PDFText.$shapes.withValue(PDFText.Shapes()) {
                for page in chosen where !Task.isCancelled {
                    autoreleasepool {
                        context.beginPage()
                        pdf.draw(page, of: pages, in: context.cgContext)
                    }
                }
            }
        }
        try Task.checkCancellation()
        return data
    }

    private struct Enough: Error {}

    private static func table(_ document: ExportDocument) throws -> ExportPreview {
        var data = Data()
        do {
            try Exporter.spreadsheet(document) { piece in
                data.append(piece)
                if data.count > 1 << 16 { throw Enough() }
            }
        } catch is Enough {}
        try Task.checkCancellation()
        let whole = document.count
        var table = cells(String(decoding: data.dropFirst(3), as: UTF8.self))
        // What was cut off in the middle is no row.
        if table.count <= whole { table.removeLast() }
        return .table(Array(table.prefix(rows + 1)), messages: whole)
    }

    /// The rows and cells of a CSV as Unbubble writes it.
    static func cells(_ csv: String) -> [[String]] {
        var rows: [[String]] = [], row: [String] = [], cell = "", isQuoted = false
        var characters = csv.unicodeScalars.makeIterator(), held = characters.next()
        while let scalar = held {
            held = characters.next()
            switch scalar {
            case "\"" where isQuoted && held == "\"":
                cell.append("\"")
                held = characters.next()
            case "\"": isQuoted.toggle()
            case "," where !isQuoted:
                row.append(cell)
                cell = ""
            case "\r" where !isQuoted: break
            case "\n" where !isQuoted:
                rows.append(row + [cell])
                (row, cell) = ([], "")
            default: cell.unicodeScalars.append(scalar)
            }
        }
        if !row.isEmpty || !cell.isEmpty { rows.append(row + [cell]) }
        return rows
    }

    private static func words(_ document: ExportDocument) throws -> ExportPreview {
        let folder = TemporaryFiles.messages.appending(path: "preview-\(UUID().uuidString)", directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let isWeb = document.options.format == .html
        let url = try Exporter.$place.withValue(folder) { try Exporter.file(document).url }
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        let most = isWeb ? 200_000 : 12_000
        let data = try handle.read(upToCount: most) ?? Data()
        try Task.checkCancellation()
        let isCut = data.count == most
        var text = String(decoding: data, as: UTF8.self)
        guard isCut else { return isWeb ? .web(text, isCut: false) : .text(text, isCut: false) }
        if isWeb {
            if let end = text.range(of: "</article>", options: .backwards) { text = text[..<end.upperBound] + "\n</main>\n</body>\n</html>\n" }
            return .web(text, isCut: true)
        }
        if let end = text.lastIndex(where: \.isNewline) { text = String(text[..<end]) }
        return .text(text, isCut: true)
    }
}
