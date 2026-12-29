import UIKit

/// Plain pages of words, one after another: a list of exhibits, a draft to fill in. The same
/// pieces can be written as text that Pages and Word can edit.
struct FlowPDF {
    enum Block: Equatable, Sendable {
        case title(String)
        case heading(String)
        case text(String)
        /// Set in and smaller: what the reader is told, and not part of what they say.
        case note(String)
        case row(String, String)
        case line
        case space
    }

    let blocks: [Block]
    var paper = ExportOptions.Paper.letter
    /// At the top of every page.
    var header = ""
    /// At the foot of every page, before its number.
    var footer = ""

    private let margin = Exporter.margin
    private let labelWidth: CGFloat = 132
    private var width: CGFloat { paper.size.width - margin * 2 }
    private var bottom: CGFloat { paper.size.height - margin - 16 }

    private static func font(_ block: Block) -> UIFont {
        switch block {
        case .title: .systemFont(ofSize: 20, weight: .bold)
        case .heading: .systemFont(ofSize: 12, weight: .bold)
        case .note: .italicSystemFont(ofSize: 9.5)
        default: Exporter.bodyFont
        }
    }

    private static func after(_ block: Block) -> CGFloat {
        switch block {
        case .title: 14
        case .heading: 5
        case .text: 9
        case .note: 9
        case .row: 5
        case .line: 10
        case .space: 0
        }
    }

    private func height(_ text: String, _ font: UIFont, _ width: CGFloat) -> CGFloat {
        guard !text.isEmpty else { return 0 }
        return ceil(PDFText.Layout(NSAttributedString(string: text, attributes: [.font: font]), width: width).height)
    }

    /// A SHA-256 stays on one line, a little smaller if it has to be: cut in two, it can't be
    /// found or copied as one.
    private func valueFont(_ value: String) -> UIFont {
        guard value.count > 40, !value.contains(where: \.isWhitespace) else { return Exporter.bodyFont }
        // The system font sets small letters further apart, so the size is tried and not worked out.
        var font = Exporter.bodyFont
        while font.pointSize > 6, (value as NSString).size(withAttributes: [.font: font]).width > width - labelWidth - 1 { font = .systemFont(ofSize: font.pointSize - 0.25) }
        return font
    }

    private func height(_ block: Block) -> CGFloat {
        let font = Self.font(block)
        switch block {
        case .title(let text), .heading(let text), .text(let text): return height(text, font, width)
        case .note(let text): return height(text, font, width - 18)
        case .row(let label, let value): return max(height(label, Exporter.metaFont, labelWidth - 10), height(value, valueFont(value), width - labelWidth))
        case .line: return 1
        case .space: return 14
        }
    }

    /// Words too long for one page, cut between two of them.
    private func cut(_ block: Block) -> [Block] {
        guard height(block) > (bottom - margin) * 0.9 else { return [block] }
        func halves(_ text: String) -> (String, String)? {
            let middle = text.index(text.startIndex, offsetBy: text.count / 2)
            guard let at = text[middle...].firstIndex(where: \.isWhitespace) ?? (text.count > 1 ? middle : nil), at > text.startIndex else { return nil }
            return (String(text[..<at]), text[at...].trimmingCharacters(in: .whitespacesAndNewlines))
        }
        switch block {
        case .title(let text): return halves(text).map { cut(.title($0)) + cut(.title($1)) } ?? [block]
        case .heading(let text): return halves(text).map { cut(.heading($0)) + cut(.heading($1)) } ?? [block]
        case .text(let text): return halves(text).map { cut(.text($0)) + cut(.text($1)) } ?? [block]
        case .note(let text): return halves(text).map { cut(.note($0)) + cut(.note($1)) } ?? [block]
        case .row(let label, let value): return halves(value).map { cut(.row(label, $0)) + cut(.row("", $1)) } ?? [block]
        default: return [block]
        }
    }

    private func pages() -> [[(block: Block, y: CGFloat)]] {
        var pages: [[(block: Block, y: CGFloat)]] = [[]], y = margin
        let blocks = blocks.flatMap(cut)
        for (index, block) in blocks.enumerated() {
            let height = height(block)
            // A heading goes to the next page with what it is over.
            var needed = height
            switch block {
            case .heading: needed += blocks[(index + 1)...].prefix(2).reduce(0) { $0 + min(self.height($1), 40) }
            case .line:
                // What stands between two lines belongs together, where a page can hold it.
                let whole = blocks[(index + 1)...].prefix { $0 != .line && $0 != .space }.reduce(0) { $0 + self.height($1) + Self.after($1) }
                needed += Self.after(block) + (whole < (bottom - margin) * 0.7 ? whole : 60)
            default: break
            }
            if y + needed > bottom, pages.last?.isEmpty == false {
                pages.append([])
                y = margin
                if block == .space { continue }
            }
            pages[pages.count - 1].append((block, y))
            y += height + Self.after(block)
        }
        return pages
    }

    func write(to url: URL, title: String, author: String = "") throws {
        let format = UIGraphicsPDFRendererFormat()
        var info = [kCGPDFContextTitle as String: title, kCGPDFContextCreator as String: "Unbubble"]
        if !author.isEmpty { info[kCGPDFContextAuthor as String] = author }
        format.documentInfo = info
        let pages = pages()
        try UIGraphicsPDFRenderer(bounds: CGRect(origin: .zero, size: paper.size), format: format).writePDF(to: url) { context in
            PDFText.$shapes.withValue(PDFText.Shapes()) {
                for (index, page) in pages.enumerated() where !Task.isCancelled {
                    context.beginPage()
                    for (block, y) in page { draw(block, at: y) }
                    edge(header, at: margin - 24)
                    edge([footer, "Page \(index + 1) of \(pages.count)"].filter { !$0.isEmpty }.joined(separator: " · "), at: paper.size.height - margin + 6)
                }
            }
        }
        try Exporter.check(url, pages: pages.count)
        Exporter.protect(url)
    }

    private func draw(_ block: Block, at y: CGFloat) {
        func words(_ text: String, x: CGFloat = 0, width: CGFloat, _ font: UIFont, _ color: UIColor = .black) {
            PDFText.block(text, in: CGRect(x: margin + x, y: y, width: width, height: height(text, font, width) + 1), [.font: font, .foregroundColor: color])
        }
        let font = Self.font(block)
        switch block {
        case .title(let text), .heading(let text), .text(let text): words(text, width: width, font)
        case .note(let text):
            UIColor(white: 0.75, alpha: 1).setFill()
            UIRectFill(CGRect(x: margin + 4, y: y, width: 1.5, height: height(block)))
            words(text, x: 18, width: width - 18, font, .darkGray)
        case .row(let label, let value):
            let drop = font.ascender - Exporter.metaFont.ascender
            PDFText.block(label, in: CGRect(x: margin, y: y + drop, width: labelWidth - 10, height: height(block)), [.font: Exporter.metaFont, .foregroundColor: UIColor.darkGray])
            words(value, x: labelWidth, width: width - labelWidth, valueFont(value))
        case .line:
            UIColor(white: 0.7, alpha: 1).setFill()
            UIRectFill(CGRect(x: margin, y: y, width: width, height: 0.5))
        case .space: break
        }
    }

    private func edge(_ text: String, at y: CGFloat) {
        guard !text.isEmpty else { return }
        var size: CGFloat = 8
        var attributes: [NSAttributedString.Key: Any] = [.font: UIFont.systemFont(ofSize: size), .foregroundColor: UIColor.gray]
        var wide = (text as NSString).size(withAttributes: attributes).width
        if wide > width {
            size = max(5, size * width / wide - 0.1)
            attributes[.font] = UIFont.systemFont(ofSize: size)
            wide = (text as NSString).size(withAttributes: attributes).width
        }
        PDFText.line(text, at: CGPoint(x: margin + max(0, (width - wide) / 2), y: y), attributes)
    }

    /// The same words as rich text, which opens for editing in Pages, Word and Google Docs.
    func richText() throws -> Data {
        let whole = NSMutableAttributedString()
        let all = (header.isEmpty ? [] : [Block.note(header)]) + blocks
        for block in all {
            let style = NSMutableParagraphStyle()
            style.paragraphSpacing = Self.after(block)
            if case .note = block { style.headIndent = 18; style.firstLineHeadIndent = 18 }
            // Named fonts: another computer has no iPhone system font to open it with.
            let own = Self.font(block)
            let isBold = switch block { case .title, .heading: true; default: false }
            let isNote = if case .note = block { true } else { false }
            let font = UIFont(name: isBold ? "Helvetica-Bold" : isNote ? "Helvetica-Oblique" : "Helvetica", size: own.pointSize + 1) ?? own
            let text = switch block {
            case .title(let text), .heading(let text), .text(let text), .note(let text): text
            case .row(let label, let value): label.isEmpty ? value : "\(label): \(value)"
            case .line, .space: ""
            }
            whole.append(NSAttributedString(string: text + "\n", attributes: [.font: font, .paragraphStyle: style, .foregroundColor: isNote ? UIColor.darkGray : UIColor.black]))
        }
        return try whole.data(from: NSRange(location: 0, length: whole.length), documentAttributes: [.documentType: NSAttributedString.DocumentType.rtf])
    }
}
