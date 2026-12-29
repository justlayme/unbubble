import Foundation

/// How a file is made. Everything here starts out as the app has always made its files: a
/// value nobody touched gives the same file as before, byte for byte in the CSV, which The
/// Grey Mirror reads.
struct ExportOptions: Codable, Equatable, Sendable {
    enum Format: String, Codable, CaseIterable, Sendable {
        case pdf, csv, bundle, text, html, json
        /// All of them in one zip, with a list to check them by.
        case package

        var title: String {
            switch self {
            case .pdf: "PDF"
            case .csv: "CSV"
            case .bundle: "CSV with attachments"
            case .text: "text file"
            case .html: "web page"
            case .json: "JSON"
            case .package: "evidence package"
            }
        }
    }

    enum Layout: String, Codable, CaseIterable, Sendable {
        /// One message under another, as a record is read. How every PDF was made before 1.4.
        case transcript
        /// As Messages shows them: sent on the right, received on the left.
        case bubbles
    }

    enum Paper: String, Codable, CaseIterable, Sendable {
        case letter, a4, legal

        /// In points, 72 to an inch.
        var size: CGSize {
            switch self {
            case .letter: CGSize(width: 612, height: 792)
            case .a4: CGSize(width: 595, height: 842)
            case .legal: CGSize(width: 612, height: 1008)
            }
        }

        /// What printers hold where the phone is set to be: Letter in North America and the
        /// countries that share its paper, A4 everywhere else.
        static func usual(in region: Locale.Region? = Locale.current.region) -> Paper {
            guard let region else { return .letter }
            let letter: Set<Locale.Region> = [.unitedStates, .canada, .mexico, .guatemala, .belize, .elSalvador, .honduras, .nicaragua, .costaRica, .panama,
                                              .colombia, .venezuela, .chile, .dominicanRepublic, .puertoRico, .philippines, .guam, Locale.Region("VI"),
                                              .americanSamoa, .northernMarianaIslands]
            return letter.contains(region) ? .letter : .a4
        }
    }

    enum Ink: String, Codable, CaseIterable, Sendable { case color, blackAndWhite }

    enum TextSize: String, Codable, CaseIterable, Sendable {
        case small, standard, large, extraLarge

        var scale: CGFloat {
            switch self {
            case .small: 0.85
            case .standard: 1
            case .large: 1.25
            case .extraLarge: 1.6
            }
        }
    }

    /// How a PDF writes the time of day. The spreadsheet always counts to 24.
    enum Clock: String, Codable, CaseIterable, Sendable {
        case phone, twelve, twentyFour

        var locale: Locale {
            guard self != .phone else { return .current }
            var parts = Locale.Components(locale: .current)
            parts.hourCycle = self == .twelve ? .oneToTwelve : .zeroToTwentyThree
            return Locale(components: parts)
        }
    }

    /// What can stand at the top or the foot of every page.
    enum PageField: String, Codable, CaseIterable, Sendable { case caseName, caseNumber, exhibit, conversation, days, page, documentID }

    /// Which numbers the messages carry when only some dates are exported.
    enum Numbering: String, Codable, CaseIterable, Sendable {
        /// 1, 2, 3 in every file.
        case file
        /// The number each message has in the whole chat, as far as that has been read.
        case wholeChat
    }

    /// What the cover says about each person.
    enum PersonField: String, Codable, CaseIterable, Sendable {
        /// Their number or email, and where it came from.
        case contact
        /// Every name iPhone gave their messages.
        case givenNames
        case messageCount
        /// How the app knows which side they are on.
        case sideBasis
    }

    enum Attachments: String, Codable, CaseIterable, Sendable {
        /// Photos in place, and everything by name.
        case shown
        /// Photos after the messages, larger, each with the number of its message.
        case appendix
        case names
        /// As if none had been fetched.
        case left
    }

    /// A number stamped on every page, as US courts ask of documents: "SMITH000123".
    struct Bates: Codable, Equatable, Sendable {
        enum Position: String, Codable, CaseIterable, Sendable { case topLeft, topRight, bottomLeft, bottomRight }

        var prefix = ""
        var start = 1
        var digits = 6
        var position = Position.bottomRight

        init(prefix: String = "", start: Int = 1, digits: Int = 6, position: Position = .bottomRight) {
            (self.prefix, self.start, self.digits, self.position) = (prefix, start, digits, position)
        }

        init(from decoder: any Decoder) throws {
            let values = try decoder.container(keyedBy: CodingKeys.self)
            self.init(prefix: values.lenient(.prefix, ""), start: values.lenient(.start, 1), digits: values.lenient(.digits, 6),
                      position: values.lenient(.position, .bottomRight))
        }

        /// The number on one page, the first being 0.
        func label(page: Int) -> String {
            let number = String(max(0, start) + page)
            return prefix + String(repeating: "0", count: max(0, min(digits, 12) - number.count)) + number
        }
    }

    /// The first and last day to export, as days and not moments: January 5 is January 5 in
    /// whatever time zone the file is written.
    struct Days: Codable, Equatable, Sendable {
        var from: String
        var to: String

        /// Days as "2026-01-05", in either order.
        init(from: String, to: String) { (self.from, self.to) = (min(from, to), max(from, to)) }

        init(from: Date, to: Date, zone: TimeZone = .current) {
            let day = Exporter.fixed("yyyy-MM-dd", zone: zone)
            self.init(from: day.string(from: from), to: day.string(from: to))
        }

        /// The middle of each day, which every day has: some lose their midnight to a clock change.
        func dates(in zone: TimeZone) -> (from: Date, to: Date)? {
            let noon = Exporter.fixed("yyyy-MM-dd HH", zone: zone)
            guard let from = noon.date(from: from + " 12"), let to = noon.date(from: to + " 12") else { return nil }
            return (from, to)
        }
    }

    /// Fewest and most pages a volume can be asked to have.
    static let volumePages = 20...2_000

    static let usualFooter: [PageField] = [.conversation, .days, .page]

    var format = Format.pdf
    var layout = Layout.transcript
    var paper = Paper.letter
    var ink = Ink.color
    var textSize = TextSize.standard
    /// A time zone's identifier. Nil is the phone's own, wherever it is.
    var timeZone: String?
    var clock = Clock.phone
    var header: [PageField] = []
    var footer = ExportOptions.usualFooter
    var numbering = Numbering.file
    /// Nil until somebody chooses, and then what was chosen, even if that is none of them.
    private var chosenPeople: [PersonField]?
    /// Until it is chosen a package says everything about the people, and any other file their names.
    var people: [PersonField] {
        get { chosenPeople ?? (format == .package ? PersonField.allCases : []) }
        set { chosenPeople = newValue }
    }
    var attachments = Attachments.shown
    /// Whether a photo saved with the export goes into the file, and not only its name.
    var holdsPhotos: Bool {
        switch format {
        case .csv, .text, .json: false
        case .bundle, .package: attachments != .left
        case .pdf, .html: attachments == .shown || attachments == .appendix
        }
    }
    /// The columns after the first eight. Off, because The Grey Mirror knows Unbubble's
    /// spreadsheet by having exactly those eight.
    var moreColumns = false
    /// Messages set to be sent later that had not gone out when the chat was read.
    var includesScheduled = false
    /// Web addresses in a PDF open when they are tapped. Nothing is fetched to make them.
    var links = true
    /// The most pages in one PDF. Longer ones come as several, numbered on from each other.
    var pagesPerVolume: Int?
    /// A last page with the whole SHA-256 and what it does and doesn't show.
    var closingPage = false
    /// The PDF comes in a zip with its CSV and a list of both with their SHA-256.
    var manifest = false

    // These belong to one chat, and are never carried over to the next.
    /// Who made the export, as they want it written.
    var exporter = ""
    var caseName = ""
    var caseNumber = ""
    var exhibit = ""
    var bates: Bates?
    var days: Days?

    /// As every file was made before there was anything to choose, wherever the phone is.
    init() {}

    /// What a phone that has chosen nothing starts with: the usual file, on its region's paper.
    static func first(in region: Locale.Region? = Locale.current.region) -> ExportOptions {
        var options = ExportOptions()
        options.paper = .usual(in: region)
        return options
    }

    private enum CodingKeys: String, CodingKey {
        case format, layout, paper, ink, textSize, timeZone, clock, header, footer, numbering, chosenPeople = "people", attachments, moreColumns
        case includesScheduled, links, pagesPerVolume, closingPage, manifest, exporter, caseName, caseNumber, exhibit, bates, days
    }

    /// Anything missing, or written by a version that knew more, falls back by itself: what
    /// was chosen for the rest still counts.
    init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        format = values.lenient(.format, .pdf)
        layout = values.lenient(.layout, .transcript)
        paper = values.lenient(.paper, .letter)
        ink = values.lenient(.ink, .color)
        textSize = values.lenient(.textSize, .standard)
        timeZone = values.lenient(.timeZone, nil)
        clock = values.lenient(.clock, .phone)
        header = values.lenient(.header, [String]()).compactMap(PageField.init)
        footer = (values.lenient(.footer, nil) as [String]?)?.compactMap(PageField.init) ?? Self.usualFooter
        numbering = values.lenient(.numbering, .file)
        chosenPeople = (values.lenient(.chosenPeople, nil) as [String]?)?.compactMap(PersonField.init)
        attachments = values.lenient(.attachments, .shown)
        moreColumns = values.lenient(.moreColumns, false)
        includesScheduled = values.lenient(.includesScheduled, false)
        links = values.lenient(.links, true)
        pagesPerVolume = values.lenient(.pagesPerVolume, nil)
        closingPage = values.lenient(.closingPage, false)
        manifest = values.lenient(.manifest, false)
        exporter = values.lenient(.exporter, "")
        caseName = values.lenient(.caseName, "")
        caseNumber = values.lenient(.caseNumber, "")
        exhibit = values.lenient(.exhibit, "")
        bates = values.lenient(.bates, nil)
        days = values.lenient(.days, nil)
    }

    var zone: TimeZone { timeZone.flatMap(TimeZone.init(identifier:)) ?? .current }

    /// What a package holds whatever was chosen: the longer spreadsheet, which its column
    /// guide is about, and the page that says how to check it.
    var forPackage: ExportOptions {
        var options = self
        (options.format, options.moreColumns, options.closingPage, options.manifest) = (.package, true, true, false)
        return options
    }

    // MARK: Presets

    /// A place to start from. Each sets how the file looks and what it holds, and leaves what
    /// was typed or picked for this chat: its dates, its case, and the paper in the printer.
    enum Preset: String, CaseIterable, Sendable { case simple, court, spreadsheet, everything }

    func applying(_ preset: Preset) -> ExportOptions {
        var next = ExportOptions()
        next.paper = paper
        (next.exporter, next.caseName, next.caseNumber, next.exhibit, next.days) = (exporter, caseName, caseNumber, exhibit, days)
        switch preset {
        case .simple: break
        case .spreadsheet: (next.format, next.moreColumns) = (.csv, true)
        case .court, .everything:
            next.header = [.caseName, .caseNumber, .exhibit, .documentID]
            next.numbering = .wholeChat
            next.people = PersonField.allCases
            next.attachments = .appendix
            next.closingPage = true
            // Written another way for its own reasons, a time zone stays on a record.
            (next.timeZone, next.bates) = (timeZone, bates)
            if preset == .everything { (next.format, next.moreColumns, next.includesScheduled) = (.package, true, true) }
        }
        return next
    }

    /// The preset these choices come to, or nil once one of them was changed.
    var preset: Preset? { Preset.allCases.first { applying($0).spelledOut == spelledOut } }

    /// With the people said outright: chosen, or left as they come, it is the same file.
    private var spelledOut: ExportOptions {
        var options = self
        options.people = people
        return options
    }

    /// The file as the app has always made it, for the days that were picked: what one tap on
    /// a format gives, whatever was chosen for a file made another way.
    func usual(_ format: Format) -> ExportOptions {
        var options = applying(.simple).forAnyChat
        (options.format, options.days) = (format, days)
        return options
    }

    // MARK: Remembered

    /// Without what belongs to one chat. Its dates or its case number on another chat's file
    /// would leave messages out, or be plain wrong, with nobody having asked for it.
    var forAnyChat: ExportOptions {
        var options = self
        (options.exporter, options.caseName, options.caseNumber, options.exhibit) = ("", "", "", "")
        (options.bates, options.days) = (nil, nil)
        return options
    }

    private static let key = "export.options"
    private static func url(_ folder: URL) -> URL { folder.appending(path: "options.json") }

    /// What was chosen for this chat, or else how files were last made.
    static func remembered(folder: URL, defaults: UserDefaults = .standard, region: Locale.Region? = Locale.current.region) -> ExportOptions {
        let decoder = JSONDecoder()
        if let data = try? Data(contentsOf: url(folder)), let options = try? decoder.decode(ExportOptions.self, from: data) { return options }
        return defaults.data(forKey: key).flatMap { try? decoder.decode(ExportOptions.self, from: $0) }?.forAnyChat ?? first(in: region)
    }

    /// The whole of it beside the chat, which goes when the chat is deleted; the rest for the next one.
    func remember(folder: URL, defaults: UserDefaults = .standard) {
        let encoder = JSONEncoder()
        if let data = try? encoder.encode(self) { try? data.write(to: Self.url(folder), options: [.atomic, .completeFileProtectionUnlessOpen]) }
        if let data = try? encoder.encode(forAnyChat) { defaults.set(data, forKey: Self.key) }
    }

    #if DEBUG
    /// UI tests: as on a new iPhone, so no test starts from what another chose.
    static func forgetLastMade() { UserDefaults.standard.removeObject(forKey: key) }
    #endif

    static func forget(folder: URL) { try? FileManager.default.removeItem(at: url(folder)) }
}

extension KeyedDecodingContainer {
    /// The value, or `missing` when there is none or it can't be read.
    func lenient<T: Decodable>(_ key: Key, _ missing: T) -> T { ((try? decodeIfPresent(T.self, forKey: key)) ?? nil) ?? missing }
}
