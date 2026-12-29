import Foundation

/// Which side each message is on. Apple's Message has no "is from me", so sides come
/// from the sender labels. What they look like, checked against Messages' own database
/// and about 180 real exports (2026-12-12):
/// - a saved contact's messages carry the chat's name;
/// - a contact who isn't saved, or who writes from a number or email missing from their
///   card, has a blank label;
/// - the reader's carry the reader's own name, or their own number or email when no card
///   holds it, or nothing at all.
///
/// So a label is not the reader's just because it isn't the chat's name. The reader's own
/// name is learned from their other chats (`OtherChats.readers`), a label left over is
/// placed by who it answers, and two names that nothing tells apart are asked about.
struct Sides: Sendable, Equatable {
    enum Side: String, Codable, Sendable { case me, them, unknown }
    /// How a side is known. Never from iPhone, which doesn't say.
    enum Basis: String, Codable, Sendable, CaseIterable {
        /// The name on the message is the conversation's own.
        case contact
        /// The reader said so.
        case picked
        /// Worked out from the other names, the phone's other chats, or who answers whom.
        case inferred
        case unknown
    }

    private let sides: [String: Side]
    private let bases: [String: Basis]
    /// iPhone signs the reader's own messages the way it signs this contact's: with the
    /// contact's name, or with nothing when neither of them has a card.
    let oneName: Bool
    /// Two senders, and nothing says which of them is the reader.
    let toAsk: [String]

    init(labels: some Sequence<String>, recipients: [String], chat: String) {
        self.init(labels: Dictionary(labels.map { ($0, 1) }, uniquingKeysWith: +), names: [chat] + recipients)
    }

    /// `labels` are normalized sender labels, every one the chat has, with how many
    /// messages carry each. `names` are the chat's name, its recipients, and any other
    /// name it was found under. `own` are labels known to be the reader's: `picked` is one by
    /// their own word, and `confirmed` are the names they said are this person. `conversation`
    /// is what the chat itself goes by, when `names` holds others the app joined to it.
    init(labels: [String: Int], names: [String], own: Set<String> = [], beside: Beside = Beside(), picked: String? = nil, confirmed: [String] = [],
         conversation: [String]? = nil) {
        // An unsaved contact's chat is named by their number, and their messages by nothing.
        // A second number found for a saved contact doesn't make them one: there a blank is
        // still the reader, when nothing else in the chat could be.
        let matches = Self.matcher(names)
        let isUnsaved = names.contains(where: Self.isHandle) && (names.first.map(Self.isHandle) == true
            || labels.keys.contains { !$0.isEmpty && $0 != Self.noSender && !matches($0) && !Self.alike($0, names) })
        let isNamed = { (label: String) in matches(label) || (label.isEmpty && isUnsaved) }
        var sides: [String: Side] = [:]
        var rest: [String] = []
        var oneName = false
        var toAsk: [String] = []
        for label in labels.keys where label != Self.noSender {
            switch (Self.selfLabels.contains(label) || own.contains(label), isNamed(label)) {
            case (true, true): sides[label] = .unknown; oneName = true
            case (true, false): sides[label] = .me
            case (false, true): sides[label] = .them
            case (false, false): rest.append(label)
            }
        }
        // Busiest first, so the same chat always reads the same way.
        rest.sort { labels[$0, default: 0] != labels[$1, default: 0] ? labels[$0, default: 0] > labels[$1, default: 0] : $0 < $1 }
        func has(_ side: Side) -> Bool { sides.values.contains(side) }

        if !has(.them), !oneName {
            let alike = rest.filter { Self.alike($0, names) }
            let people = rest.filter { !Self.isHandle($0) }
            if alike.count == 1 {
                sides[alike[0]] = .them
            } else if has(.me) {
                if let contact = people.first { sides[contact] = .them }
            } else if rest.contains(""), rest.count > 1 {
                sides[""] = .them
            } else if people.count > 1 {
                toAsk = Array(people.prefix(2))
                for label in people { sides[label] = .unknown }
            } else if let contact = people.first, rest.count > 1 {
                sides[contact] = .them
            } else if let only = rest.first {
                sides[only] = only.isEmpty ? .them : .me
            }
        }
        if has(.them), !has(.me), !oneName {
            // Another form of the contact's name is the reader only when nothing else is
            // left, and a blank label only on a phone that gives the reader no name.
            var left = rest.filter { sides[$0] == nil }
            let unlike = left.filter { !Self.alike($0, names) }
            if !unlike.isEmpty { left = unlike }
            let blanks = labels["", default: 0]
            if let reader = left.first(where: { !$0.isEmpty && labels[$0, default: 0] * 20 >= blanks }) ?? left.first {
                sides[reader] = .me
            }
        }
        // Whatever is left is a second name for one of the two. A raw number or email is the
        // reader's own: an unsaved contact's comes back blank. A blank is the reader too when
        // all else they have is a number; beside their real name it could be either's.
        let mine = sides.filter { $0.value == .me }.map(\.key)
        let theirs = sides.filter { $0.value == .them }.map(\.key)
        let isNameless = !mine.isEmpty && mine.allSatisfy(Self.isHandle)
        for label in rest where sides[label] == nil {
            let usual: Side = label.isEmpty ? (isNameless ? .me : .unknown)
                : Self.alike(label, names) ? .them : Self.isHandle(label) ? .me : .unknown
            sides[label] = beside.side(of: label, mine: mine, theirs: theirs) ?? usual
        }
        self.sides = sides
        let isConfirmed = Self.matcher(confirmed)
        let isContact = Self.matcher(conversation ?? names.filter { !isConfirmed($0) })
        bases = Dictionary(uniqueKeysWithValues: sides.map { label, side in
            let basis: Basis = switch side {
            case .unknown: .unknown
            case .me: label == picked ? .picked : .inferred
            case .them: isContact(label) ? .contact : isConfirmed(label) ? .picked : .inferred
            }
            return (label, basis)
        })
        self.oneName = oneName
        self.toAsk = toAsk
    }

    func side(of label: String) -> Side { sides[Self.normalized(label)] ?? .unknown }
    func basis(of label: String) -> Basis { bases[Self.normalized(label)] ?? .unknown }

    /// Which labels sit next to each other in the chat, within ten minutes. People
    /// answer each other, so a label whose neighbours are nearly all the reader's is the
    /// contact's, and the other way round. Two of 180 real exports gave the reader
    /// messages the contact had sent under a second name (2026-12-12).
    struct Beside: Codable, Sendable, Equatable {
        static let reach: TimeInterval = 600
        private(set) var counts: [String: [String: Int]] = [:]

        /// One window's messages in the chat, in time order.
        mutating func add(_ run: [(time: TimeInterval, label: String)]) {
            for (a, b) in zip(run, run.dropFirst()) where b.time - a.time <= Self.reach {
                counts[a.label, default: [:]][b.label, default: 0] += 1
                counts[b.label, default: [:]][a.label, default: 0] += 1
            }
        }

        func side(of label: String, mine: [String], theirs: [String]) -> Side? {
            func count(_ a: [String], _ b: [String]) -> Double {
                Double(a.reduce(0) { sum, x in b.reduce(sum) { $0 + (counts[x]?[$1] ?? 0) } })
            }
            /// Of the messages next to these, the share that is the reader's.
            func share(_ labels: [String]) -> Double? {
                let me = count(labels, mine), all = me + count(labels, theirs)
                return all > 0 ? me / all : nil
            }
            let seen = count([label], mine) + count([label], theirs)
            guard seen >= 5, let found = share([label]) else { return nil }
            let usual = [share(mine), share(theirs)].compactMap { $0 }
            let margin = max(0.1, 1.2 / seen.squareRoot())
            if found >= min(1, (usual.max() ?? 0.5) + margin) { return .them }
            if found <= max(0, (usual.min() ?? 0.5) - margin) { return .me }
            return nil
        }
    }

    /// Three people or more. The Shortcut can't read a chat's recipients on iOS 26, or for
    /// one picked from Recent chats, so a group shows itself in its senders. One stray name
    /// doesn't make a group, and neither does a contact with two names.
    static func isGroup(labels: [String: Int], names: [String], own: Set<String>) -> Bool {
        let isNamed = matcher(names)
        let total = labels.values.reduce(0, +)
        let people = labels.filter { label, count in
            !label.isEmpty && label != noSender && !selfLabels.contains(label) && !own.contains(label) && !isHandle(label) && !isNamed(label)
                && count >= 3 && count * 50 >= total
        }
        let knowsReader = labels.keys.contains { selfLabels.contains($0) || own.contains($0) }
        return people.count >= (knowsReader ? 2 : 3)
    }

    // MARK: Names

    static let selfLabels: Set<String> = ["me", "myself", "you"]
    /// Stands for a sender Shortcuts sent no usable label for: kept, never placed.
    static let noSender = "\u{FFFD}"
    private static let bidiMarks = CharacterSet(charactersIn: "\u{200E}\u{200F}\u{202A}\u{202B}\u{202C}\u{202D}\u{202E}\u{2066}\u{2067}\u{2068}\u{2069}")

    static func normalized(_ value: String) -> String {
        let plain = String(String.UnicodeScalarView(value.precomposedStringWithCompatibilityMapping.unicodeScalars.filter { !bidiMarks.contains($0) }))
        return plain.split(whereSeparator: \.isWhitespace).joined(separator: " ").lowercased()
    }

    /// Whether a name is one of these: the same name, or the same number in another format.
    static func matcher(_ names: [String]) -> (String) -> Bool {
        let keys = Set(names.flatMap(aliasKeys))
        return { name in aliasKeys(name).contains { keys.contains($0) } }
    }

    /// Whether two numbers or emails are one. `matcher` goes by a number's last nine digits, as
    /// a name's number may lack its country, and so takes (212) 555-0100 for (312) 555-0100.
    static func isSame(_ a: String, _ b: String) -> Bool {
        let (a, b) = (normalized(a), normalized(b))
        guard a != b else { return true }
        guard matcher([a])(b) else { return false }
        guard isPhoneLike(a), isPhoneLike(b) else { return true }
        // "+44 (0)7700" has a zero that is only dialed inside the country.
        let (x, y) = (a.replacingOccurrences(of: "(0)", with: "").filter(\.isNumber), b.replacingOccurrences(of: "(0)", with: "").filter(\.isNumber))
        if x == y { return true }
        if a.hasPrefix("+"), b.hasPrefix("+") { return false }
        // Ten digits are a number with its area. With fewer, or a zero in front where the
        // country goes, the last nine are all there is to go by.
        return x.suffix(10) == y.suffix(10) || min(x.count, y.count) < 10 || x.hasPrefix("0") || y.hasPrefix("0")
    }

    /// One number or one email. A group named after its people can have an email in it.
    static func isHandle(_ label: String) -> Bool {
        (label.contains("@") && label.allSatisfy { $0.isASCII && !$0.isWhitespace }) || isPhoneLike(label)
    }

    private static func isPhoneLike(_ value: String) -> Bool {
        value.count >= 7 && value.allSatisfy { "+0123456789 ().-".contains($0) }
    }

    /// "+1 (555) 010-2000" in one place and "+15550102000" in another are one number.
    private static func aliasKeys(_ value: String) -> [String] {
        var base = normalized(value)
        for scheme in ["tel:", "sms:", "mailto:", "imessage:"] where base.hasPrefix(scheme) {
            base.removeFirst(scheme.count)
            break
        }
        guard !base.isEmpty else { return [] }
        var keys = [base]
        let digits = base.filter(\.isNumber)
        if digits.count >= 7, base.allSatisfy({ "+0123456789 ().-".contains($0) }) {
            keys.append("tel:\(digits)")
            if digits.count == 11, digits.hasPrefix("1") { keys.append("tel:\(digits.dropFirst())") }
            if digits.count == 10 { keys.append("tel:1\(digits)") }
            if digits.count >= 9 { keys.append("tel-tail:\(digits.suffix(9))") }
        }
        return keys
    }

    /// A name's words, without emoji, punctuation, accents or anything too short to tell
    /// people apart: "Jordan R. 😀" is ["jordan"].
    static func words(_ name: String) -> Set<String> {
        let plain = normalized(name).folding(options: [.diacriticInsensitive, .widthInsensitive], locale: nil)
        return Set(plain.split { !$0.isLetter && !$0.isNumber }.map(String.init).filter { word in
            !word.allSatisfy(\.isNumber) && (word.count > 2 || !word.allSatisfy(\.isASCII))
        })
    }

    /// Whether a label reads like another form of one of these names: "Jordan Reyes" for
    /// "Jordan 😀", "trisha@example.com" for "Trisha". Two people who share a surname don't.
    static func alike(_ label: String, _ names: [String]) -> Bool {
        let label = words(label)
        return !label.isEmpty && names.contains { name in
            let name = words(name)
            return !name.isEmpty && (name.isSubset(of: label) || label.isSubset(of: name))
        }
    }
}

/// What a chat that came through with only one side is missing. Under 50 messages a
/// one-sided chat is plausible (a short note, a verification text), and so is a person who
/// never got an answer, so neither raises anything.
enum OneSided: Equatable, Sendable {
    /// Both people's messages are here under one name, so nobody can say who wrote what.
    case oneName
    /// Only one person's messages are here. iPhone files the other's under a number or
    /// email that isn't on the contact's card: in 3 of 4 one-sided exports (2026-12-12)
    /// the reactions quoted messages that were nowhere in the file.
    case onlyMine, onlyTheirs
    /// One name on everything, and nothing says whose.
    case unclear
    /// Both sides are here, and most reactions answer a message by the person who reacted:
    /// iPhone signs some of one person's messages with the other's name (1 of 185 exports;
    /// in the others under 2 in 100 reactions do that).
    case mixed

    static let minimumMessages = 50

    /// `quotes` says how many messages that reactions quote are in the chat and how many
    /// are not: a chat that lost a person is missing nearly all of them.
    init?(mine: Int, theirs: Int, unknown: Int = 0, oneName: Bool = false, knowsReader: Bool = false, quotes: Quotes? = nil) {
        if oneName { self = .oneName; return }
        let most = max(mine, theirs)
        guard most >= Self.minimumMessages, unknown * 10 <= most, min(mine, theirs) * 200 <= most else {
            guard quotes?.areMixed == true else { return nil }
            self = .mixed
            return
        }
        if quotes?.areHere == true { self = .oneName; return }
        if quotes?.areMissing == true { self = mine > theirs ? .onlyMine : .onlyTheirs; return }
        // Messages nobody answered are a real record when the phone's other chats say who
        // the reader is, and so is a business that was written to once.
        if min(mine, theirs) > 0 || (knowsReader && mine < theirs) { return nil }
        self = .unclear
    }

    /// Nothing is written down as sent or received when that can't be told.
    var hidesSides: Bool { self == .oneName || self == .unclear }

    func message(chat: String) -> String {
        let chat = chat.isEmpty ? "this person" : chat
        return switch self {
        case .oneName:
            "\(deviceName) signs your messages and \(chat)'s the same way, so this export can't say who wrote what. In Contacts, give \(chat) a card with only their own numbers and emails, and check that Settings > Apps > Contacts > My Info is your card. Then export again."
        case .onlyMine:
            "Only your own messages came through. \(deviceName) files the other half under a number or email that isn't on \(chat)'s card. Add every number and email they write from to that card in Contacts, then export again."
        case .onlyTheirs:
            "Only \(chat)'s messages came through, though they answer yours. \(deviceName) files your half under a number or email that isn't on \(chat)'s card. Add every number and email they use to that card in Contacts, then export again."
        case .unclear:
            "Every message here is signed the same way. In Contacts, make sure \(chat)'s card holds every number and email they write from and none of yours, and that Settings > Apps > Contacts > My Info is your card. Then export again."
        case .mixed:
            "Some messages here may be on the wrong side: most reactions answer a message by the same person. In Contacts, make sure \(chat)'s card holds none of your own numbers or emails, and that Settings > Apps > Contacts > My Info is your card. Then export again."
        }
    }

    /// Reactions quote the message they answer ("Loved “see you at 8”"), and people react to
    /// each other, hardly ever to themselves.
    struct Quotes: Codable, Equatable, Sendable {
        /// Quoted messages that came from the person who reacted, that came from the other
        /// one, and that are nowhere in the chat.
        var found = 0
        var other = 0
        var missing = 0
        var areHere: Bool { found >= 3 && found >= missing * 3 }
        var areMissing: Bool { missing >= 3 && missing >= found * 3 }
        var areMixed: Bool { found >= 10 && found > other }

        init(found: Int = 0, other: Int = 0, missing: Int = 0) {
            (self.found, self.other, self.missing) = (found, other, missing)
        }

        /// Collects a chat's texts and what its reactions quote, a message at a time.
        struct Reader {
            private static let sides: [Sides.Side: UInt8] = [.me: 1, .them: 2]
            /// Who wrote a text, by its hash: a chat can hold half a million.
            private var writers: [Int: UInt8] = [:]
            private var quoted: [(side: UInt8, texts: [Int])] = []

            mutating func add(_ message: ExportedMessage, _ side: Sides.Side) {
                guard let side = Self.sides[side] else { return }
                if message.isReaction {
                    let texts = Quotes.quoted(message.text)
                    if !texts.isEmpty { quoted.append((side, texts.map(\.hashValue))) }
                } else {
                    let text = Quotes.start(message.text)
                    if text.count >= 8 { writers[text.hashValue, default: 0] |= side }
                }
            }

            var quotes: Quotes {
                var quotes = Quotes()
                for (side, texts) in quoted {
                    switch texts.lazy.compactMap({ writers[$0] }).first {
                    case nil: quotes.missing += 1
                    case side: quotes.found += 1
                    // A text both have sent says nothing.
                    case 3: break
                    default: quotes.other += 1
                    }
                }
                return quotes
            }
        }

        /// Enough of a text to know it by. A long one is quoted cut short.
        private static func start(_ text: some StringProtocol) -> String {
            String(text.lowercased().filter { $0.isLetter || $0.isNumber }.prefix(24))
        }

        /// What a reaction quotes. Some languages quote the emoji before the message, and a
        /// message can hold quotes of its own, so each opening mark starts a reading.
        static func quoted(_ text: String) -> [String] {
            let close = text.lastIndex { "”\"“»」』›’".contains($0) } ?? text.endIndex
            return text[..<close].indices.filter { "“\"„«「『‹‘".contains(text[$0]) }.prefix(4).compactMap { open in
                let start = start(text[text.index(after: open)..<close])
                return start.count >= 8 ? start : nil
            }
        }
    }
}
