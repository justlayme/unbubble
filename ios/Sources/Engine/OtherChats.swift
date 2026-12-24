import CryptoKit
import Foundation

/// What the phone's other chats say about the chosen one as they go past. Find Messages
/// can't filter by conversation, so every chat's messages reach this app and are dropped
/// on arrival; this keeps names and counts of them, in memory only, for two questions:
///
/// - What does this iPhone call the reader? In a chat with one other person, the sender
///   who isn't that person is the reader.
/// - Is part of the chosen chat filed somewhere else? iPhone names each message's
///   conversation after the number or email it went through, so a person who writes from
///   one that isn't on their card lands in a conversation of their own, while the reader's
///   side stays under the person's name. Half of the chat was lost that way in 3 of 4
///   one-sided exports (2026-12-12).
struct OtherChats: Sendable {
    struct Passing: Sendable {
        let time: TimeInterval
        /// The sender, normalized.
        let label: String
        /// The conversation's name as Messages prints it.
        let chat: String
    }

    /// Another name the chosen chat may be under.
    struct Match: Equatable, Sendable, Identifiable {
        let id: String
        let name: String
        let count: Int
        let from: Date
        let to: Date
        /// Its messages sit between the chosen chat's and hold exactly the side that is missing.
        let fits: Bool
    }

    private struct Tally: Sendable {
        let name: String
        var count = 0
        var labels: [String: Int] = [:]
        var first = TimeInterval.infinity
        var last = -TimeInterval.infinity
        /// Messages within ten minutes of one in the chosen chat.
        var near = 0
        /// The chosen chat's messages in the windows this one was in, by side.
        var mineAlongside = 0
        var theirsAlongside = 0
    }

    private static let most = 2_000
    private var tallies: [String: Tally] = [:]

    /// One window: what went past, and the times and sides of the chosen chat's messages in it.
    mutating func add(_ passing: [Passing], chosen: [(time: TimeInterval, side: Sides.Side)]) {
        let times = chosen.map(\.time).sorted()
        let mine = chosen.count { $0.side == .me }, theirs = chosen.count { $0.side == .them }
        var seen = Set<String>()
        for message in passing {
            let key = Sides.normalized(message.chat)
            guard tallies[key] != nil || tallies.count < Self.most else { continue }
            var tally = tallies[key] ?? Tally(name: message.chat.trimmingCharacters(in: .whitespacesAndNewlines))
            tally.count += 1
            tally.labels[message.label, default: 0] += 1
            tally.first = min(tally.first, message.time)
            tally.last = max(tally.last, message.time)
            if Self.isNear(message.time, times) { tally.near += 1 }
            if seen.insert(key).inserted {
                tally.mineAlongside += mine
                tally.theirsAlongside += theirs
            }
            tallies[key] = tally
        }
    }

    private static func isNear(_ time: TimeInterval, _ sorted: [TimeInterval]) -> Bool {
        var low = 0, high = sorted.count
        while low < high {
            let middle = (low + high) / 2
            if sorted[middle] < time { low = middle + 1 } else { high = middle }
        }
        return (low < sorted.count && sorted[low] - time <= Sides.Beside.reach) || (low > 0 && time - sorted[low - 1] <= Sides.Beside.reach)
    }

    /// Labels that are the reader's, by how many one-to-one chats say so: in a chat where
    /// the person it is named after has written, the only other sender. An unsaved person's
    /// own label is blank and their chat is named by number, so there the other one counts.
    func readers() -> [String: Int] {
        var votes: [String: Int] = [:]
        for (key, tally) in tallies where !key.isEmpty {
            let isNamed = Sides.matcher([tally.name])
            let isUnsaved = Sides.isHandle(key)
            let others = tally.labels.keys.filter { !isNamed($0) && !(isUnsaved && $0.isEmpty) }
            if others.count == 1, tally.labels.count > 1 { votes[others[0], default: 0] += 1 }
        }
        return votes
    }

    /// Conversations named by a number or email whose messages iPhone signs with the
    /// chosen contact's own name: the same person, by the phone's own contacts.
    func samePerson(names: [String], own: Set<String>) -> [String] {
        let isChosen = Sides.matcher(names)
        return tallies.compactMap { key, tally in
            guard Sides.isHandle(key), !isChosen(key), tally.labels.keys.contains(where: isChosen),
                  tally.labels.keys.allSatisfy({ isChosen($0) || $0.isEmpty || own.contains($0) || Sides.selfLabels.contains($0) }) else { return nil }
            return tally.name
        }
    }

    /// The conversation most likely to hold the side the chosen chat is missing.
    func missingHalf(names: [String], own: Set<String>, refused: Set<String>) -> Match? {
        let isChosen = Sides.matcher(names)
        let found = tallies.filter { key, tally in
            guard isOpen(key, tally, isChosen, own, refused), tally.count >= 8, tally.near * 2 >= tally.count else { return false }
            let isNamed = Sides.matcher([tally.name])
            let mine = tally.labels.reduce(0) { sum, label in
                let isTheirs = !own.contains(label.key) && (label.key.isEmpty || isNamed(label.key) || isChosen(label.key))
                return sum + (isTheirs ? 0 : label.value)
            }
            let theirs = tally.count - mine
            let (here, missing, filled) = tally.mineAlongside >= tally.theirsAlongside
                ? (tally.mineAlongside, tally.theirsAlongside, mine) : (tally.theirsAlongside, tally.mineAlongside, theirs)
            return here >= 8 && missing * 10 <= here && filled * 20 <= tally.count && tally.count * 10 >= here
        }
        return found.max { ($0.value.near, $1.key) < ($1.value.near, $0.key) }.map { match($0.key, $0.value, fits: true) }
    }

    /// For a chat that came through with next to nothing: conversations whose names read
    /// like the chosen one, then those named by a number or email, busiest first.
    func lookalikes(names: [String], own: Set<String>, refused: Set<String>, limit: Int = 4) -> [Match] {
        let isChosen = Sides.matcher(names)
        let open = tallies.filter { isOpen($0.key, $0.value, isChosen, own, refused) && $0.value.count >= 2 }
        let alike = open.filter { Sides.alike($0.key, names) }
        let handles = open.filter { Sides.isHandle($0.key) && alike[$0.key] == nil && $0.value.labels.keys.contains { own.contains($0) } }
        return [alike, handles].flatMap { group in
            group.sorted { ($0.value.count, $1.key) > ($1.value.count, $0.key) }.map { match($0.key, $0.value, fits: false) }
        }.prefix(limit).map { $0 }
    }

    /// One other person's conversation that the reader hasn't said no to.
    private func isOpen(_ key: String, _ tally: Tally, _ isChosen: (String) -> Bool, _ own: Set<String>, _ refused: Set<String>) -> Bool {
        guard !key.isEmpty, !isChosen(key), !refused.contains(Self.mark(key)) else { return false }
        let people = tally.labels.keys.filter { !$0.isEmpty && !own.contains($0) && !Sides.selfLabels.contains($0) && !Sides.isHandle($0) }
        return people.count <= (own.isEmpty ? 2 : 1)
    }

    private func match(_ key: String, _ tally: Tally, fits: Bool) -> Match {
        Match(id: key, name: tally.name, count: tally.count, from: Date(timeIntervalSince1970: tally.first),
              to: Date(timeIntervalSince1970: tally.last), fits: fits)
    }

    /// How a name the reader said no to is remembered: not as the name.
    static func mark(_ name: String) -> String {
        SHA256.hash(data: Data(Sides.normalized(name).utf8)).prefix(8).map { String(format: "%02x", $0) }.joined()
    }
}
