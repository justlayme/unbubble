import Foundation

/// A number or email the reader adds for one of the two people, typed or taken from a card in
/// Contacts. iPhone says only what name a message came under, so this is never treated as read
/// from Messages: every file that prints it says where it came from.
enum PersonEntry {
    enum Outcome: Equatable, Sendable {
        case added(PersonDetail)
        /// It is known for this person already, and from where.
        case known(PersonDetail.Source)
        /// The other person has it.
        case belongsToOther
        case notANumberOrEmail
    }

    /// The number or email in what was typed or pasted, or nil when it is neither. Contacts
    /// copies a number with marks in it that can't be seen, and other keyboards have other digits.
    static func cleaned(_ typed: String) -> String? {
        let hidden = CharacterSet(charactersIn: "\u{200B}\u{200E}\u{200F}\u{202A}\u{202B}\u{202C}\u{202D}\u{202E}\u{2060}\u{2066}\u{2067}\u{2068}\u{2069}\u{FEFF}")
        var text = String(String.UnicodeScalarView(typed.precomposedStringWithCompatibilityMapping.unicodeScalars.filter { !hidden.contains($0) }))
            .split(whereSeparator: \.isWhitespace).joined(separator: " ")
        for scheme in ["tel:", "sms:", "mailto:", "imessage:"] where text.lowercased().hasPrefix(scheme) { text.removeFirst(scheme.count) }
        if text.contains("@") {
            let parts = text.split(separator: "@", omittingEmptySubsequences: false)
            guard parts.count == 2, !parts[0].isEmpty, text.utf8.count <= 254, !text.contains(where: { $0.isWhitespace || "<>,;:\"()".contains($0) }),
                  parts[1].contains("."), parts[1].split(separator: ".", omittingEmptySubsequences: false).allSatisfy({ !$0.isEmpty }) else { return nil }
            return text
        }
        let dashes: Set<Character> = ["\u{2010}", "\u{2011}", "\u{2012}", "\u{2013}", "\u{2212}"]
        text = String(text.map { character in
            if dashes.contains(character) { return "-" }
            return character.wholeNumberValue.flatMap { (0...9).contains($0) ? Character(String($0)) : nil } ?? character
        })
        let digits = text.count(where: \.isNumber)
        // A short code has as few as three digits, and no number has more than fifteen.
        guard (3...15).contains(digits), text.allSatisfy({ "+0123456789 ().-/".contains($0) }), !text.dropFirst().contains("+") else { return nil }
        return text
    }

    /// Adds it to `details`, unless it is there or in what the messages came with.
    static func add(_ typed: String, to side: Sides.Side, source: PersonDetail.Source, in details: inout [PersonDetail],
                    known: [PersonDetail] = [], at date: Date = Date()) -> Outcome {
        guard side != .unknown, let value = cleaned(typed) else { return .notANumberOrEmail }
        if let same = (known + details).first(where: { isSame($0.value, value) }) { return same.side == side ? .known(same.source) : .belongsToOther }
        let detail = PersonDetail(side: side, value: value, source: source, added: date.timeIntervalSince1970)
        details.append(detail)
        return .added(detail)
    }

    static func remove(_ detail: PersonDetail, from details: inout [PersonDetail]) {
        details.removeAll { $0.side == detail.side && isSame($0.value, detail.value) }
    }

    private static func isSame(_ a: String, _ b: String) -> Bool { a.lowercased() == b.lowercased() || Sides.matcher([a])(b) }
}
