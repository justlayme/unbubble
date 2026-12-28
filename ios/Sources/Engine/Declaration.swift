import Foundation

/// Drafts for the statement a person may be asked to sign about an export. The app fills in
/// what the export itself says and leaves a blank for everything only a person can know. It
/// never signs, and never says that a court will take it.
enum Declaration {
    /// Off until a lawyer has read both drafts for the owner. While it is off no screen offers
    /// them and `ExportEngine.declaration` makes none. Turning it on is a change to this line,
    /// in a new version of the app, and the words below are what the lawyer has to have read.
    static let isReviewed = false

    static var isOn: Bool {
        #if DEBUG
        isReviewed || ProcessInfo.processInfo.arguments.contains("-ub-declarations")
        #else
        isReviewed
        #endif
    }

    enum Kind: String, CaseIterable, Sendable {
        /// By the person whose phone it is, about what they know themselves.
        case personal
        /// For United States federal courts, by a person who can speak to the process.
        case qualified
    }

    enum Form: Sendable { case pdf, richText }

    enum Failure: LocalizedError {
        case off
        var errorDescription: String? { "Drafts of a declaration aren't part of this version." }
    }

    /// What the export says about itself, taken when its file was made: a draft is about that
    /// file, whatever is chosen afterwards.
    struct Facts: Sendable, Equatable {
        struct Line: Sendable, Equatable { let label: String; let value: String }

        var conversation: String
        /// What read the messages, and what made the file.
        var madeWith: String?
        var fileMadeWith: String?
        var readAt: String?
        var madeAt: String
        var timeZone: String
        var first, last: String
        var messages: Int
        var firstNumber, lastNumber: Int
        var pages: Int?
        var labels: String?
        var caseName, caseNumber, exhibit: String
        /// What the cover says is not there or can't be told.
        var missing: [Line]
        var file: String
        var sha256: String
        var manifest: String?
        var list: String?
        var paper: ExportOptions.Paper
    }

    static func facts(_ document: ExportDocument, file: ExportFile, sha256: String) -> Facts {
        let long = document.format(.long, .short), options = document.options, count = document.count
        func date(_ time: TimeInterval?) -> String { time.map { long.string(from: Date(timeIntervalSince1970: $0)) } ?? "" }
        return Facts(
            conversation: document.record.chat, madeWith: document.readWith, fileMadeWith: document.madeWith, readAt: document.record.readAt.map(long.string), madeAt: long.string(from: Date()),
            timeZone: document.zone.identifier, first: date(document.span?.first), last: date(document.span?.last), messages: count,
            firstNumber: count > 0 ? document[0].number : 0, lastNumber: count > 0 ? document[count - 1].number : 0, pages: file.pages,
            labels: options.bates.flatMap { bates in file.pages.map { "\(bates.label(page: 0)) to \(bates.label(page: $0 - 1))" } },
            caseName: options.caseName, caseNumber: options.caseNumber, exhibit: document.exhibit,
            missing: document.doubts.map { .init(label: $0.label, value: $0.value) },
            file: file.url.lastPathComponent, sha256: sha256, manifest: file.manifest, list: file.list, paper: options.paper)
    }

    static func file(_ kind: Kind, _ facts: Facts, as form: Form) throws -> ExportFile {
        let day = Exporter.fixed("yyyy-MM-dd").string(from: Date())
        let name = "Unbubble - DRAFT \(kind == .personal ? "declaration" : "statement of a qualified person") - \(day)"
        let pages = FlowPDF(blocks: blocks(kind, facts), paper: facts.paper, header: "DRAFT, not signed. Not legal advice.",
                            footer: [facts.caseName, facts.exhibit].filter { !$0.isEmpty }.joined(separator: " · "))
        switch form {
        case .pdf:
            let url = Exporter.destination(name, "pdf")
            try pages.write(to: url, title: "DRAFT")
            return ExportFile(url: url)
        case .richText:
            let words = try pages.richText(), url = Exporter.destination(name, "rtf")
            do { try words.write(to: url) } catch { try? FileManager.default.removeItem(at: url); throw error }
            Exporter.protect(url)
            return ExportFile(url: url)
        }
    }

    // MARK: The words

    private static let blank = String(repeating: "_", count: 30), long = String(repeating: "_", count: 58)

    static func blocks(_ kind: Kind, _ facts: Facts) -> [FlowPDF.Block] {
        var number = 0
        /// A numbered paragraph, as these are written.
        func item(_ text: String) -> FlowPDF.Block { number += 1; return .text("\(number). \(text)") }
        var blocks: [FlowPDF.Block] = []
        switch kind {
        case .personal:
            blocks += [
                .title("DRAFT declaration about exported messages"),
                .note("This is a draft to help you write your own statement. It is not legal advice. Courts ask for different things. Read every line, fill in the blanks, and change or strike out whatever is not true or you don't know yourself. Have a lawyer read it before you sign. Unbubble filled in only what the export says about itself, and signs nothing."),
            ]
            blocks += court(facts) + [
                item("My name is \(blank). I live in \(blank) (city, and state or country)."),
                item("I know what I say here myself. Where something comes from the app that made the export, I say so."),
                item("I use an \(deviceName) with the phone number or email \(blank). I have used it since \(blank). Other people who can use it: \(blank)."),
                item(made(facts, by: "I")),
                item("The person shown as “\(facts.conversation)” is \(blank) (full name). I know the messages under that name are from this person because \(long)."),
                item(holds(facts)),
                item("\(deviceName) does not say which messages its owner sent. The app worked that out from the names on them, and the file says how. I read \(blank) (all of the messages, or which). The ones marked as sent by me are mine, except \(blank) (none, or their numbers)."),
            ]
            blocks += missing(facts, number: &number)
            blocks += [
                item("Before the export I had deleted these messages from the conversation: \(blank) (none, or what and when)."),
                item("I compared \(blank) (which messages) with what Messages shows on the \(deviceName), and found \(long)."),
                item("Since the file was made I have \(blank) (not changed it, or how it was changed). It has been kept \(blank) (where, and by whom)."),
            ]
            blocks += files(facts, number: &number)
        case .qualified:
            blocks += [
                .title("DRAFT statement of a qualified person"),
                .text("For Rules 902(13) and 902(14) of the United States Federal Rules of Evidence"),
                .note("This is a draft for a qualified person and a lawyer to finish together. It is not legal advice, and it is about United States federal courts only: states and other countries have rules of their own. A qualified person is someone who can explain, from their own knowledge, how these messages were exported and how the files were checked. The owner of the \(deviceName) may not be one."),
                .note("For the lawyer. Both rules point to the certification requirements of Rule 902(11) or (12), and to the notice Rule 902(11) asks for. Please check the current text. Unbubble worked out a SHA-256 for each file it made. It did not and could not work out one for the messages on the \(deviceName), because apps can't open Messages' own storage. The numbers can match one copy of this export with another. They can't match the export with the phone. Whether that is enough for 902(14), or whether 902(13) or a witness fits better, is for you to decide."),
            ]
            blocks += court(facts) + [
                item("My name is \(blank). My work is \(blank), at \(blank)."),
                item("My training and experience with phones, data and exports like this one: \(long)."),
                item("My part in this export was \(blank) (I made it, I watched it being made, or I examined the files afterwards)."),
                item("The \(deviceName) was \(blank) (model, and serial number or other identifier). It belongs to \(blank), and I know that because \(blank)."),
                item(made(facts, by: blank)),
                item("How the app says it works: it hands an Apple Shortcut, which the person using the \(deviceName) allows, one stretch of time after another. Apple's Find Messages action returns the messages in each stretch. The app keeps those of the chosen conversation and writes them to files. Its log lists every stretch, what was asked for again and what could not be read. I know that it works this way because \(long)."),
                item("My reasons for saying that this process gives an accurate result, or where it does not: \(long)."),
                item(holds(facts)),
                item("\(deviceName) does not say which messages its owner sent. The app works that out from the names on them, and the file says how for each person."),
            ]
            blocks += missing(facts, number: &number)
            blocks += [
                item("On \(blank) I worked out the SHA-256 of \(blank) (which files) with \(blank) (program and version), and compared it with \(blank). The result: \(blank)."),
            ]
            blocks += files(facts, number: &number)
        }
        return blocks + [
            .space, .heading("Signing"),
            .note("The words a signed statement has to end with depend on the court. In United States federal courts, 28 U.S.C. § 1746 lets a statement signed inside the United States end with: “I declare under penalty of perjury that the foregoing is true and correct. Executed on (date).” Signed anywhere else, it adds “under the laws of the United States of America”. Ask your lawyer which words to use, and sign only what is true."),
            .row("Closing words", long), .space, .row("Date", blank), .row("Place", blank), .space, .row("Signature", blank), .row("Name in print", blank),
        ]
    }

    private static func court(_ facts: Facts) -> [FlowPDF.Block] {
        [.row("Court", blank), .row("Case", facts.caseName.isEmpty ? blank : facts.caseName), .row("Case number", facts.caseNumber.isEmpty ? blank : facts.caseNumber)]
            + (facts.exhibit.isEmpty ? [] : [.row("Exhibit", facts.exhibit)]) + [.space]
    }

    private static func made(_ facts: Facts, by who: String) -> String {
        "On \(facts.readAt ?? blank) (time zone \(facts.timeZone)), \(who) exported the conversation shown as “\(facts.conversation)” from Messages on that \(deviceName), with \(facts.madeWith ?? "the Unbubble app, version \(blank)"). "
            + "The file was made on \(facts.madeAt)" + (facts.fileMadeWith.map { $0 == facts.madeWith ? "" : ", with \($0)" } ?? "") + "."
    }

    private static func holds(_ facts: Facts) -> String {
        "The file holds \(facts.messages.formatted()) messages, No. \(facts.firstNumber.formatted()) to No. \(facts.lastNumber.formatted()), from \(facts.first) to \(facts.last)"
            + (facts.pages.map { ", on \($0.formatted()) pages" } ?? "") + (facts.labels.map { " labeled \($0)" } ?? "") + "."
    }

    private static func missing(_ facts: Facts, number: inout Int) -> [FlowPDF.Block] {
        number += 1
        guard !facts.missing.isEmpty else {
            return [.text("\(number). The export does not report anything it could not read. It can't tell whether anything was deleted before it was made.")]
        }
        return [.text("\(number). The export says this about what is missing or uncertain. It can't tell whether anything was deleted before it was made.")]
            + facts.missing.map { .row($0.label, $0.value) } + [.space]
    }

    private static func files(_ facts: Facts, number: inout Int) -> [FlowPDF.Block] {
        number += 1
        return [.text("\(number). This statement is about the file below."), .row("File", facts.file), .row("SHA-256 of the file", facts.sha256)]
            + (facts.manifest.map { [.row("SHA-256 of its \(facts.list ?? Exporter.PackageName.list)", $0)] } ?? []) + [.note(ExportDocument.hashMeaning)]
    }
}
