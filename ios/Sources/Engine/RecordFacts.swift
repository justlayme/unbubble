import Foundation

/// What a file says about itself before its messages: the span, the counts, the people, what
/// is missing and how to check it. The PDF's cover, the plain text and the web page all say
/// it from here, so none of them can say less than another.
extension ExportDocument {
    struct Fact {
        let label: String
        let value: String
        /// Asked for by the reader, or true only because of something they chose. Without any
        /// of these the PDF's cover is the one page it always was.
        var isExtra = false
    }

    /// Pages are the PDF's own; the other files have none.
    struct Paging {
        let pages: Int
        let volumes: Int
        /// False in a preview that is still being measured.
        var isCounted = true
    }

    var isOwnZone: Bool { options.timeZone != nil }

    /// Dates as the reader's phone writes them, in this file's time zone and clock.
    func format(_ date: DateFormatter.Style, _ time: DateFormatter.Style = .none) -> DateFormatter {
        let format = DateFormatter()
        (format.dateStyle, format.timeStyle) = (date, time)
        if isOwnZone { format.timeZone = zone }
        if options.clock != .phone { format.locale = options.clock.locale }
        return format
    }

    /// "Exhibit B" for "B", and nothing twice for "Exhibit B".
    var exhibit: String {
        let label = options.exhibit.trimmingCharacters(in: .whitespacesAndNewlines)
        return label.isEmpty || label.lowercased().hasPrefix("exhibit") ? label : "Exhibit \(label)"
    }

    /// In place of a number a preview hasn't got to yet.
    static let uncounted = "\u{2026}"

    /// The short form of the CSV's SHA-256 that stands on a page.
    static func documentID(_ fingerprint: String) -> String { String(fingerprint.prefix(12)) }

    /// The first three are the span and the count, which The Grey Mirror reads on the cover.
    func facts(fingerprint: String, paging: Paging? = nil) -> [Fact] {
        let long = format(.long, .short), day = format(.long)
        func date(_ time: TimeInterval) -> String { long.string(from: Date(timeIntervalSince1970: time)) }
        let messages = record.messages, span = span
        var facts: [Fact] = []
        func add(_ label: String, _ value: String, isExtra: Bool = false) { facts.append(Fact(label: label, value: value, isExtra: isExtra)) }
        add("First message", span.map { date($0.first) } ?? "None")
        add("Last message", span.map { date($0.last) } ?? "None")
        // Grey Mirror reads this line (`parseCover`) and nothing more may stand in it.
        add("Messages", "\(messages.count.formatted()) (\(counts.sent.formatted()) sent, \(counts.received.formatted()) received)")

        // What the reader typed or picked.
        for (label, value) in [("Prepared by", options.exporter), ("Case", options.caseName), ("Case number", options.caseNumber), ("Exhibit", options.exhibit)] {
            let value = value.trimmingCharacters(in: .whitespacesAndNewlines)
            if !value.isEmpty { add(label, value, isExtra: true) }
        }
        if options.people.contains(.sideBasis) {
            let parts = Sides.Basis.allCases.compactMap { basis in counts.byBasis[basis].map { "\(Exporter.words(basis)): \($0.formatted())" } }
            add("Sent or received", "\(deviceName) does not say which messages are its owner's. How each side is known: \(parts.joined(separator: "; "))", isExtra: true)
        }
        if options.numbering == .wholeChat, let first = record.numbers?.min(), let last = record.numbers?.max() {
            add("Message numbers", "As in the whole chat, as far as it had been read when this file was made: No. \(first.formatted()) to No. \(last.formatted())"
                + " of \(record.wholeCount.formatted())", isExtra: true)
        }
        if let paging, paging.volumes > 1 {
            add("Volumes", "This record is in \(paging.volumes.formatted()) files. Messages and pages are numbered on from one to the next", isExtra: true)
        }
        if let bates = options.bates, let paging { add("Page labels", "\(bates.label(page: 0)) to \(paging.isCounted ? bates.label(page: paging.pages - 1) : Self.uncounted)", isExtra: true) }
        if counts.scheduled > 0 { add("Scheduled", "\(counts.scheduled.formatted()) set to be sent later, which had not gone out when the chat was read", isExtra: true) }

        if counts.unknown > 0 {
            let why = record.sides.oneName || record.oneSided == .oneName ? "\(deviceName) signs both people's messages the same way"
                : record.oneSided == .unclear ? "\(deviceName) signs every message the same way" : "nothing on \(deviceName) says which of the two people sent them"
            add("Sender unknown", "\(counts.unknown.formatted()) messages: \(why)")
        }
        if record.oneSided == .mixed { add("Senders", "Some may be wrong: most reactions answer a message by the same person") }
        if counts.reactions > 0 { add("Of these, reactions", counts.reactions.formatted()) }
        if let part = filter {
            // Messages not sent yet are in neither number.
            add("Dates chosen", "\(day.string(from: part.from)) to \(day.string(from: part.to)): \((messages.count - counts.scheduled).formatted()) of the \(part.total.formatted()) messages read")
        }
        if let floor { add("Read from", "\(long.string(from: floor)): anything older was not asked for") }
        if let stopped = record.stoppedAt { add("Read back to", "\(long.string(from: stopped)), where the export was stopped; anything older is not in this file") }
        if let edge = record.historyEdge {
            add("Phone's history", "Nearly all the messages \(deviceName) handed over, from every chat, begin on \(Self.phoneDay.string(from: edge)). After an iOS update or on a new phone "
                + "it hands over the newest first, for hours or days, so older messages may be missing")
        }
        if let name = record.owedName { add("Not included", "The newest messages filed under \(name), which were not read yet when the export was stopped") }
        // What iOS handed over that is not in this file, so the count can be checked.
        if record.unread > 0 { add("Not included", "Up to \(record.unread.formatted()) messages \(deviceName) returned in a form that could not be read, counted across all chats") }
        let later = scheduledLeftOut
        if later > 0 { add("Not included", "\(later == 1 ? "1 message" : "\(later.formatted()) messages") set to be sent later, which had not gone out when the chat was read") }
        switch record.oneSided {
        case .onlyMine: add("Not included", "The other person's messages: \(deviceName) did not hand them over under this name")
        case .onlyTheirs: add("Not included", "The sent messages: \(deviceName) did not hand them over under this name")
        default: break
        }
        if !gaps.isEmpty { add("Not read", Exporter.gaps(gaps, zone: isOwnZone ? zone : nil)) }
        let passed = skipped.filter { $0.what == .messages }.map { Stretch(from: $0.from, to: $0.to) }
        if !passed.isEmpty { add("Skipped", "By choice of the person exporting: " + Exporter.gaps(passed, zone: isOwnZone ? zone : nil)) }
        if options.attachments != .left {
            let (chosen, stopped) = (photosSkipped(byChoice: true), photosSkipped(byChoice: false))
            if !chosen.isEmpty { add("Photos skipped", "By choice of the person exporting, the photos and files from: " + Exporter.gaps(chosen, zone: isOwnZone ? zone : nil)) }
            if !stopped.isEmpty { add("Photos not read", "\(deviceName) stopped each time on the photos and files from: " + Exporter.gaps(stopped, zone: isOwnZone ? zone : nil)) }
        }
        if record.capped > 0 { add("Busy stretches", "\(record.capped.formatted()) stretches reached iOS's limit per search and may be missing messages") }
        if counts.attachments > 0 {
            let without = counts.attachmentsWithout
            add("Photos and files", "\(counts.attachments.formatted()) saved"
                + (without > 0 ? ". About \(without.formatted()) more are marked in the messages: not looked for yet, no longer on this \(deviceName), or not handed over" : ""))
        } else if counts.attachmentsShown > 0 {
            add("Photos and files", "Not in this file. About \(counts.attachmentsShown.formatted()) are marked in the messages")
        }
        let changes = record.clockChanges, time = format(.none, .short)
        if changes.contains(where: { $0.zone.identifier != zone.identifier }) {
            // Written in another zone's time, so each night is given in full, and whose clock it was.
            let zones = changes.map(\.zone.identifier).reduce(into: [String]()) { if !$0.contains($1) { $0.append($1) } }
            add("Clocks went back", "\(deviceName)'s own clock, set to \(zones.joined(separator: " and ")), repeated an hour, and \(deviceName) gives messages from that hour the earlier time. "
                + "Those here from \(changes.map { "\(date($0.from.timeIntervalSince1970)) to \(time.string(from: $0.to.addingTimeInterval(-1)))" }.joined(separator: "; ")) may have been sent an hour later")
        } else if let change = changes.last {
            add("Clocks went back", changes.map { day.string(from: $0.to) }.joined(separator: "; ")
                + ". \(deviceName) gives messages from the repeated hour the earlier time, so those from \(time.string(from: change.from)) to \(time.string(from: change.to.addingTimeInterval(-1))) may have been sent an hour later")
        }
        if let paging { add("Pages", paging.isCounted ? paging.pages.formatted() : Self.uncounted) }
        if let read = record.readAt { add("Messages read on", long.string(from: read)) }
        add("File made on", long.string(from: Date()))
        add("Time zone", zone.identifier)
        add("SHA-256 of the CSV", fingerprint)
        return facts
    }

    /// Days as the phone counted them while it was read, whatever zone the file is in.
    private static var phoneDay: DateFormatter {
        let format = DateFormatter()
        (format.dateStyle, format.timeStyle) = (.long, .none)
        return format
    }

    /// Stretches whose photos and files are not here, by whose doing.
    func photosSkipped(byChoice: Bool) -> [Stretch] {
        skipped.filter { $0.what == .files && $0.isByChoice == byChoice }.map { Stretch(from: $0.from, to: $0.to) }
    }

    private static let doubtLabels: Set<String> = [
        "Sender unknown", "Senders", "Dates chosen", "Read from", "Read back to", "Phone's history", "Not included", "Not read", "Skipped",
        "Photos skipped", "Photos not read", "Busy stretches", "Photos and files", "Clocks went back", "Scheduled",
    ]

    /// The facts that say what isn't there, or isn't sure.
    var doubts: [Fact] { facts(fingerprint: "").filter { Self.doubtLabels.contains($0.label) } }

    /// Whether the CSV this SHA-256 is of was made with anything but today's choices.
    private var changesSpreadsheet: Bool { options.moreColumns || options.days != nil || options.numbering != .file || options.includesScheduled }

    /// Who made the file, what it holds and what its SHA-256 is of.
    func note(for kind: ExportOptions.Format) -> String {
        // "Exported by the Unbubble app" is how Grey Mirror recognises the PDF
        // (`grey-mirror-unbubble-pdf.js`): keep those words first.
        var note = "Exported by the Unbubble app from Messages on this \(deviceName), through Apple's Shortcuts."
        let hasFiles = counts.attachments > 0
        switch options.attachments {
        case _ where !hasFiles: note += " Messages without text are marked."
        case .appendix where kind == .pdf:
            note += " Photos are after the messages, each with the number of its message, and the files \(deviceName) handed over are listed by name."
        case .shown where kind == .pdf || kind == .html, .appendix where kind == .html:
            note += " Photos are shown in place, and the files \(deviceName) handed over are listed by name."
        default: note += " The photos and files \(deviceName) handed over are listed by name."
        }
        note += changesSpreadsheet
            ? " The SHA-256 above is that of the CSV made from this same export with the same choices: keep the two files together to check this record."
            : " The SHA-256 above is that of the CSV made from this same export, with the same photos and time zone: keep the two files together to check this record."
        return note
    }

    /// What a SHA-256 can and can't say. In every file that has room for it, in the same words.
    static let hashMeaning = "If a file still gives the SHA-256 written down for it, it has not changed since that was written. "
        + "A SHA-256 does not show what was on the \(deviceName), who wrote a message, or whether anything was deleted before the export."
    static let hashHowTo = "On a Mac, type shasum -a 256 in Terminal and drag the file in. On Windows, type certutil -hashfile, the file's name and SHA256 in Command Prompt."

    /// The app, the Shortcut and the phone that read the messages, from the log, when it has
    /// them. A read can go on after an update, so there can be more than one.
    var readWith: String? {
        let runs = log.filter { $0.event != ExportLog.Event.fileMade.rawValue }.compactMap(\.versions).map(Self.words).reduce(into: [String]()) { if !$0.contains($1) { $0.append($1) } }
        return runs.isEmpty ? nil : runs.joined(separator: "; then ")
    }

    /// The app and the phone that made this file, which can be days and an update later.
    var madeWith: String? { maker.map(Self.words) }

    /// Both, each with what it did.
    var versions: [(label: String, value: String)] {
        [("Messages read with", readWith), ("File made with", madeWith)].compactMap { label, value in value.map { (label, $0) } }
    }

    static func words(_ v: ExportLog.Versions) -> String {
        "Unbubble \(v.app) (\(v.build))" + (v.shortcut.map { ", Shortcut version \($0)" } ?? "") + ", \(v.system) on \(v.model)"
    }

    // MARK: People

    /// The people as a table: a first row of headings, then one for each. A number or an email
    /// is in it only when it was asked for.
    func peopleTable(_ fields: [ExportOptions.PersonField]) -> [[String]] {
        var rows = [["Name", "Role"]]
        if fields.contains(.contact) { rows[0].append("Number or email") }
        if fields.contains(.messageCount) { rows[0].append("Messages") }
        let order: [Sides.Side] = [.me, .them, .unknown]
        for person in order.flatMap({ side in people.filter { $0.side == side } }) where person.side != .unknown || person.messages > 0 {
            var name = person.name.isEmpty ? "Unknown" : person.name
            if fields.contains(.givenNames), person.given.map(\.label) != [name] {
                let names = person.given.prefix(6).map { $0.label.isEmpty ? "no name" : $0.label }
                name += "\n\(deviceName)'s names: " + names.joined(separator: ", ") + (person.given.count > 6 ? " and \(person.given.count - 6) more" : "")
            }
            var row = [name, role(person)]
            if fields.contains(.contact) {
                row.append(person.details.isEmpty ? "None known" : person.details.prefix(8).map { "\($0.value) (\(Exporter.words($0.source)))" }.joined(separator: "\n"))
            }
            if fields.contains(.messageCount) { row.append(person.messages.formatted()) }
            rows.append(row)
        }
        return rows
    }

    /// Who somebody is, and how that is known: iPhone itself never says.
    private func role(_ person: Person) -> String {
        let bases = Sides.Basis.allCases.filter { basis in person.given.contains { $0.basis == basis } }.map { Exporter.words($0).lowercased() }.joined(separator: ", ")
        switch person.side {
        case .me: return "\(deviceName)'s owner (\(bases))"
        case .them: return "Other person (\(bases))"
        case .unknown: return "Not known"
        }
    }

    // MARK: One message

    /// The kind of message, in the words after the sender's name. " · Reaction" is what Grey Mirror looks for.
    func kind(_ item: Item) -> String { item.message.isReaction ? " · Reaction" : item.isPending ? " · Scheduled, not sent yet" : "" }

    /// Who sent it, or that both people come under this one name.
    func senderLine(_ item: Item) -> String {
        guard item.isShared else { return item.sender }
        return item.message.label.isEmpty ? "Unknown" : "Unknown (iPhone's name: \(item.sender))"
    }

    /// Its photos and files by name, or that it shows one that isn't here.
    func files(_ item: Item) -> [String] {
        let saved = item.attachments
        if saved.isEmpty { return item.lacksAttachment ? ["Attachment: \(Exporter.notIncluded)"] : [] }
        return saved.map { "Attachment: \($0.file)" }
    }
}
