import CoreText
import UIKit

/// Text in a PDF that can be found, copied and read aloud in every script.
///
/// iOS draws most text into a PDF with the characters behind it, and that is used as it is.
/// Arabic, Persian, Urdu, Hindi, Tamil, Thai and others are different: the system font builds
/// their letters out of parts (a stem, then its dots), and the PDF then holds the parts and
/// not the letters. The page looks right, and nothing on it can be found: "مرحبا" comes out
/// with its dots as stray signs. Here such words are drawn as shapes, with the letters
/// themselves over them, laid out in place and fully transparent.
enum PDFText {
    /// Has letters iOS would put in a PDF as parts.
    static func isBuilt(_ text: String) -> Bool {
        // Nearly every message is over with here.
        guard text.utf16.contains(where: { $0 >= 0x0591 }) else { return false }
        return text.unicodeScalars.contains { isBuilt($0.value) }
    }

    private static func isBuilt(_ scalar: UInt32) -> Bool {
        switch scalar {
        case 0x0660...0x0669, 0x06F0...0x06F9: false // Arabic's digits are drawn whole
        case 0x0591...0x05C7, // Hebrew's points; its letters are fine
             0x0600...0x109F, // Arabic to Burmese, by way of India, Thailand and Tibet
             0x1780...0x17FF, // Khmer
             0xFB50...0xFDFF, 0xFE70...0xFEFC: true
        default: false
        }
    }

    // MARK: Drawing

    /// One line, not wrapped, from its top left corner.
    static func line(_ text: String, at point: CGPoint, _ attributes: [NSAttributedString.Key: Any]) {
        guard isBuilt(text), let context = UIGraphicsGetCurrentContext(), let font = attributes[.font] as? UIFont else {
            return (text as NSString).draw(at: point, withAttributes: attributes)
        }
        // The first line's baseline is where UIKit puts it, whatever fonts are in the line.
        let baseline = Layout(NSAttributedString(string: text, attributes: attributes), width: 100_000, isLoose: true).lines.first?.baseline ?? font.ascender
        draw(CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: attributes)),
             text as NSString, at: CGPoint(x: point.x, y: point.y + baseline), attributes, in: context)
    }

    /// Wrapped to the width of `rect`, cut off at its foot.
    static func block(_ text: String, in rect: CGRect, _ attributes: [NSAttributedString.Key: Any], underlined links: [Link] = []) {
        let styled = NSMutableAttributedString(string: text, attributes: attributes)
        for link in links { styled.addAttribute(.underlineStyle, value: NSUnderlineStyle.single.rawValue, range: link.range) }
        guard isBuilt(text), let context = UIGraphicsGetCurrentContext() else {
            return styled.draw(with: rect, options: [.usesLineFragmentOrigin, .truncatesLastVisibleLine], context: nil)
        }
        let layout = Layout(styled, width: rect.width), whole = text as NSString
        for line in layout.lines where line.frame.minY < rect.height - 1 {
            // A line's own direction is its paragraph's, so the paragraph is what is set.
            let paragraph = whole.paragraphRange(for: NSRange(location: line.range.location, length: 0))
            let setter = CTTypesetterCreateWithAttributedString(styled.attributedSubstring(from: paragraph))
            let words = whole.substring(with: line.range)
            let kept = (words as NSString).length - words.reversed().prefix(while: \.isWhitespace).reduce(0) { $0 + $1.utf16.count }
            guard kept > 0 else { continue }
            let set = CTTypesetterCreateLine(setter, CFRange(location: line.range.location - paragraph.location, length: kept))
            // The space a line ends with has no place at the start of one set from the right.
            let isRight = (attributes[.paragraphStyle] as? NSParagraphStyle)?.alignment == .right
            let left = isRight ? rect.width - CTLineGetTypographicBounds(set, nil, nil, nil) : line.left
            draw(set, whole.substring(with: paragraph) as NSString, at: CGPoint(x: rect.minX + left, y: rect.minY + line.baseline),
                 attributes, in: context)
        }
        // CoreText leaves the lines under links to whoever asked for them.
        (attributes[.foregroundColor] as? UIColor ?? .black).setFill()
        for link in links { for frame in layout.frames(of: link.range) { UIRectFill(CGRect(x: rect.minX + frame.minX, y: rect.minY + frame.maxY - 1, width: frame.width, height: 0.5)) } }
    }

    /// A line set by CoreText, part by part: what a PDF keeps as text goes in as text.
    private static func draw(_ line: CTLine, _ text: NSString, at origin: CGPoint, _ attributes: [NSAttributedString.Key: Any], in context: CGContext) {
        let color = (attributes[.foregroundColor] as? UIColor ?? .black).cgColor
        context.saveGState()
        defer { context.restoreGState() }
        context.translateBy(x: origin.x, y: origin.y)
        context.scaleBy(x: 1, y: -1)
        context.textMatrix = .identity
        context.setFillColor(color)
        for run in CTLineGetGlyphRuns(line) as? [CTRun] ?? [] {
            let range = CTRunGetStringRange(run)
            let units = Array(text.substring(with: NSRange(location: range.location, length: range.length)).utf16)
            guard isBuilt(String(decoding: units, as: UTF16.self)), let value = (CTRunGetAttributes(run) as NSDictionary)[kCTFontAttributeName] else {
                context.textPosition = .zero
                CTRunDraw(run, context, CFRange())
                continue
            }
            let font = value as! CTFont, count = CTRunGetGlyphCount(run)
            var glyphs = [CGGlyph](repeating: 0, count: count), places = [CGPoint](repeating: .zero, count: count)
            CTRunGetGlyphs(run, CFRange(), &glyphs)
            CTRunGetPositions(run, CFRange(), &places)
            var indices = [CFIndex](repeating: 0, count: count), advances = [CGSize](repeating: .zero, count: count)
            CTRunGetStringIndices(run, CFRange(), &indices)
            CTRunGetAdvances(run, CFRange(), &advances)
            var letters = [CGGlyph](repeating: 0, count: units.count)
            // A font without one of the letters on its own keeps what iOS makes of the run.
            guard CTFontGetGlyphsForCharacters(font, units, &letters, units.count) else {
                context.textPosition = .zero
                CTRunDraw(run, context, CFRange())
                continue
            }
            if let shapes {
                for index in 0..<count { shapes.draw(glyphs[index], of: font, color, at: places[index], in: context) }
            } else {
                let outline = CGMutablePath()
                for index in 0..<count {
                    if let shape = CTFontCreatePathForGlyph(font, glyphs[index], nil) {
                        outline.addPath(shape, transform: CGAffineTransform(translationX: places[index].x, y: places[index].y))
                    }
                }
                context.addPath(outline)
                context.fillPath()
            }

            // Each word's letters side by side over the word, in the order they are seen in:
            // readers of a PDF put them back in the order they are read in.
            var widths = [CGSize](repeating: .zero, count: units.count)
            CTFontGetAdvancesForGlyphs(font, .horizontal, letters, &widths, units.count)
            let isRightToLeft = CTRunGetStatus(run).contains(.rightToLeft)
            context.saveGState()
            if let clear = color.copy(alpha: 0) { context.setFillColor(clear) }
            var from = 0
            while from < units.count {
                var to = from + 1
                while to < units.count, (units[to] == 0x20) == (units[from] == 0x20) { to += 1 }
                defer { from = to }
                guard units[from] != 0x20 else { continue }
                // Where the word was drawn, from its own shapes: asked for a place in the text, a
                // line answers with either end where the direction turns.
                let own = (0..<count).filter { (from..<to).contains(indices[$0] - range.location) }
                guard let left = own.map({ places[$0].x }).min(), let right = own.map({ places[$0].x + advances[$0].width }).max() else { continue }
                let natural = (from..<to).reduce(0) { $0 + widths[$1].width }
                // The letters on their own are wider or narrower than joined up, and are set to
                // the word's width: where two of the same overlap, a reader takes them for one.
                let ratio = natural > 0 ? (right - left) / natural : 0
                guard ratio > 0 else { continue }
                var x: CGFloat = 0
                var order: [CGGlyph] = [], at: [CGPoint] = []
                for index in isRightToLeft ? Array((from..<to).reversed()) : Array(from..<to) {
                    order.append(letters[index])
                    at.append(CGPoint(x: x, y: 0))
                    x += widths[index].width
                }
                context.saveGState()
                context.translateBy(x: left, y: 0)
                context.scaleBy(x: ratio, y: 1)
                CTFontDrawGlyphs(font, order, at, order.count, context)
                context.restoreGState()
            }
            context.restoreGState()
        }
    }

    /// The letters one PDF has drawn so far. Each is put in the file once and pointed to after
    /// that: written out every time, 40,000 messages in Arabic were half a gigabyte.
    final class Shapes {
        private struct Key: Hashable { let glyph: CGGlyph; let font: CTFont; let color: CGColor }
        private var layers: [Key: (layer: CGLayer, origin: CGPoint)?] = [:]

        func draw(_ glyph: CGGlyph, of font: CTFont, _ color: CGColor, at place: CGPoint, in context: CGContext) {
            let key = Key(glyph: glyph, font: font, color: color)
            if layers[key] == nil { layers[key] = .some(made(glyph, font, color, context)) }
            guard case let (layer, origin)?? = layers[key] else { return }
            context.draw(layer, at: CGPoint(x: place.x + origin.x, y: place.y + origin.y))
        }

        /// Nothing for a letter without a shape, such as a space.
        private func made(_ glyph: CGGlyph, _ font: CTFont, _ color: CGColor, _ context: CGContext) -> (layer: CGLayer, origin: CGPoint)? {
            guard let path = CTFontCreatePathForGlyph(font, glyph, nil), !path.isEmpty else { return nil }
            let box = path.boundingBoxOfPath.insetBy(dx: -1, dy: -1)
            guard let layer = CGLayer(context, size: box.size, auxiliaryInfo: nil), let inside = layer.context else { return nil }
            inside.translateBy(x: -box.minX, y: -box.minY)
            inside.setFillColor(color)
            inside.addPath(path)
            inside.fillPath()
            return (layer, box.origin)
        }
    }

    /// Set while a PDF is written. A page drawn on the screen has none, as a layer there is a picture.
    @TaskLocal static var shapes: Shapes?

    // MARK: Links

    struct Link {
        let range: NSRange
        let url: URL
    }

    private static let detector = try? NSDataDetector(types: NSTextCheckingResult.CheckingType.link.rawValue)

    /// The web and email addresses in a message. Found by their looks alone: nothing is opened.
    static func links(in text: String) -> [Link] {
        guard text.utf16.contains(where: { $0 == 0x2E || $0 == 0x3A }), let detector else { return [] }
        return detector.matches(in: text, range: NSRange(location: 0, length: (text as NSString).length)).compactMap { match in
            guard let url = match.url, ["http", "https", "mailto"].contains(url.scheme?.lowercased()) else { return nil }
            return Link(range: match.range, url: url)
        }
    }

    /// Puts a link over each line of the words it is in, once `block` has drawn them.
    static func open(_ links: [Link], of text: String, in rect: CGRect, _ attributes: [NSAttributedString.Key: Any], in context: CGContext) {
        guard !links.isEmpty else { return }
        let layout = Layout(NSAttributedString(string: text, attributes: attributes), width: rect.width)
        for link in links {
            for frame in layout.frames(of: link.range) where frame.minY < rect.height - 1 {
                context.setURL(link.url as CFURL, for: context.convertToDeviceSpace(frame.offsetBy(dx: rect.minX, dy: rect.minY)))
            }
        }
    }

    // MARK: Lines

    /// The same lines as UIKit's string drawing makes, with where each one stands.
    struct Layout {
        struct Line {
            let range: NSRange
            let frame: CGRect
            let left: CGFloat
            let baseline: CGFloat
        }

        private(set) var lines: [Line] = []
        private(set) var height: CGFloat = 0
        private let storage: NSTextStorage
        private let manager = NSLayoutManager()
        private let container: NSTextContainer

        /// `isLoose` is how a single line is drawn, with the font's own leading over it.
        init(_ text: NSAttributedString, width: CGFloat, isLoose: Bool = false) {
            storage = NSTextStorage(attributedString: text)
            container = NSTextContainer(size: CGSize(width: min(width, 100_000), height: .greatestFiniteMagnitude))
            container.lineFragmentPadding = 0
            manager.usesFontLeading = isLoose
            manager.addTextContainer(container)
            storage.addLayoutManager(manager)
            var found: [Line] = []
            manager.enumerateLineFragments(forGlyphRange: manager.glyphRange(for: container)) { [manager] frame, used, _, glyphs, _ in
                found.append(Line(range: manager.characterRange(forGlyphRange: glyphs, actualGlyphRange: nil), frame: frame, left: used.minX,
                                  baseline: frame.minY + manager.location(forGlyphAt: glyphs.location).y))
            }
            lines = found
            height = manager.usedRect(for: container).height
        }

        func frames(of range: NSRange) -> [CGRect] {
            var frames: [CGRect] = []
            let glyphs = manager.glyphRange(forCharacterRange: range, actualCharacterRange: nil)
            manager.enumerateEnclosingRects(forGlyphRange: glyphs, withinSelectedGlyphRange: NSRange(location: NSNotFound, length: 0), in: container) { frame, _ in frames.append(frame) }
            return frames
        }
    }

    /// A text's direction is that of its first letter that has one.
    static func isRightToLeft(_ text: String) -> Bool {
        guard text.utf16.contains(where: { $0 >= 0x0590 }) else { return false }
        for scalar in text.unicodeScalars where scalar.properties.isAlphabetic {
            switch scalar.value {
            case 0x0590...0x08FF, 0xFB1D...0xFDFF, 0xFE70...0xFEFC, 0x10800...0x10FFF, 0x1E800...0x1EFFF: return true
            default: return false
            }
        }
        return false
    }
}
