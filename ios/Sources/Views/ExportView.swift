import SwiftUI

/// A file made another way than the usual one: what it will look like, and every choice there
/// is about it. The choices are kept for the next time.
struct ExportView: View {
    @Environment(ExportEngine.self) private var engine
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var textSize
    @Environment(Pages.self) private var pages
    @State private var copied: String?
    @State private var open: Set<Part> = []

    private enum Part: String { case look, people, pages, matter }

    private var options: ExportOptions {
        var options = engine.options
        options.days = engine.chosenDays
        return options
    }

    /// The page's own size, whether or not the keyboard is up: the preview doesn't shrink
    /// while a case name is typed.
    @State private var window = CGSize(width: 390, height: 700)
    /// What makes the file stays in sight, unless it would cover what it is about.
    private var pinsFoot: Bool { textSize.pinsStart && window.height >= 500 }
    /// Beside each other in a wide iPad window, one over the other anywhere else.
    private var isWide: Bool { window.width >= 820 && window.height >= 600 && !textSize.isAccessibilitySize }

    var body: some View {
        NavigationStack {
            Group {
                if isWide {
                    HStack(alignment: .top, spacing: 0) {
                        PreviewPane(options: options, height: max(260, window.height - 300)).padding(22)
                            .frame(width: window.width * 0.52)
                        Rectangle().fill(Theme.line).frame(width: 1)
                        ScrollView {
                            VStack(alignment: .leading, spacing: 20) {
                                footOnPage
                                choices
                            }
                            .padding(22)
                        }
                        .scrollDismissesKeyboard(.interactively)
                        // The bar is one bar over both sides. Left to itself it takes a tint
                        // over this side alone, through the middle of the title.
                        .scrollEdgeEffectHidden(true, for: .top)
                        .clipped()
                    }
                } else {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 20) {
                            PreviewPane(options: options, height: min(460, max(220, window.height * 0.46)))
                            footOnPage
                            choices
                        }
                        .frame(maxWidth: 600, alignment: .leading)
                        .padding(22)
                        .frame(maxWidth: .infinity)
                    }
                    .scrollDismissesKeyboard(.interactively)
                }
            }
            .safeAreaInset(edge: .bottom, spacing: 0) { if pinsFoot { Foot { foot } } }
            .background(Theme.ground.ignoresSafeArea())
            .foregroundStyle(Theme.ink)
            .navigationTitle("Your file")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } } }
        }
        .background { Color.clear.ignoresSafeArea(.keyboard).onGeometryChange(for: CGSize.self) { $0.size } action: { window = $0 } }
        .modifier(SheetEdge())
        .presentationSizing(.page)
        .preferredColorScheme(.dark)
        // Before the preview asks for it. It ends once this page has closed, and a file made
        // from here has begun.
        .onAppear { engine.beginSitting() }
    }

    // MARK: Making it

    /// Every layout of the page holds this: where the foot isn't pinned, it is here.
    @ViewBuilder private var footOnPage: some View {
        if !pinsFoot { VStack(alignment: .leading, spacing: 10) { foot } }
    }

    private var foot: some View {
        Group {
            PrimaryButton(title: "Make the \(name)") { send(isForPrinter: false) }
                .accessibilityIdentifier("make-file")
            HStack {
                // Several volumes or a zip can't go to a printer: the pages do, as one PDF.
                if isPaged { QuietButton(title: "Print") { send(isForPrinter: true) } }
                QuietButton(title: "Copy text") { copy() }
            }
            if let copied { Note(copied) }
        }
        .disabled(engine.maker.isBusy)
    }

    private func send(isForPrinter: Bool) {
        var options = options
        if isForPrinter {
            // A package says more of the people than a PDF does until that is chosen.
            let people = options.people
            (options.format, options.manifest, options.pagesPerVolume, options.people) = (.pdf, false, nil, people)
        }
        // It is made under the screen that opened this one, where it can be waited for and
        // cancelled while the rest of the app goes on.
        pages.order = .make(options, isForPrinter ? .print : nil)
        dismiss()
    }

    private func copy() {
        let engine = engine, chosen = options
        copied = "Copying…"
        Task {
            copied = await Clipboard.copy(engine, chosen)
            if let copied { AccessibilityNotification.Announcement(copied).post() }
        }
    }

    private var format: ExportOptions.Format { engine.options.format }
    private var name: String { format.title }
    private var formats: [ExportOptions.Format] {
        [.pdf, .csv, .bundle, .text, .html, .json, .package].filter { $0 != .bundle || $0 == format || engine.savedFiles > 0 }
    }
    private var isPaged: Bool { format == .pdf || format == .package }
    private var isWeb: Bool { format == .html }

    // MARK: Choices

    @ViewBuilder private var choices: some View {
        @Bindable var engine = engine
        VStack(alignment: .leading, spacing: 18) {
            presets
            VStack(alignment: .leading, spacing: 0) {
                Seam()
                ChoiceRow(title: "File", values: formats.map { ($0, $0.title.prefix(1).uppercased() + $0.title.dropFirst()) }, value: $engine.options.format)
                DatesChoice().padding(.vertical, 10)
                Seam()
            }
            if engine.options.holdsPhotos, engine.hasNoPhotosYet {
                OfferCard(accent: .orange) {
                    Text("About \(engine.attachmentsShown.formatted()) photos and files haven't been added.").font(.headline).foregroundStyle(Theme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Note("The \(name) will only say where they were. Unbubble can go back through this chat for them first, then you come back here.")
                    NumbersMoveNote()
                    SecondaryButton(title: "Add them first", tint: .orange) {
                        pages.order = .fetchPhotos
                        dismiss()
                    }
                }
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier("photos-not-added")
            }
            if isPaged || isWeb {
                section(.look, "How it looks", lookNow) { look }
            }
            if format != .csv, format != .bundle, format != .json {
                section(.people, "What it says about the people", engine.options.people.isEmpty ? "Names only" : "\(engine.options.people.count) of 4") { people }
            }
            section(.pages, isPaged ? "Pages and numbers" : "What it holds", nil) { holds }
            section(.matter, "Case details", matterNow) { matter }
            if engine.options.preset == nil { Note("Your own choices. They are kept for the next file.") }
        }
        .animation(.easeOut(duration: 0.15), value: open)
    }

    private var presets: some View {
        VStack(alignment: .leading, spacing: 10) {
            SmallLabel(text: "Start from").accessibilityAddTraits(.isHeader)
            // Two beside each other, or one under another in large text. Not a lazy grid: that lets go
            // of the choices below the edge while the text grows, and they are four in all.
            let pair = textSize >= .xxLarge ? AnyLayout(VStackLayout(spacing: 10)) : AnyLayout(HStackLayout(alignment: .top, spacing: 10))
            pair { choice(.simple); choice(.court) }.fixedSize(horizontal: false, vertical: true)
            pair { choice(.spreadsheet); choice(.everything) }.fixedSize(horizontal: false, vertical: true)
            if engine.options.preset == .court {
                Note("These are the things courts often ask for. Every court has its own rules, and Unbubble can't say what yours will take: ask a lawyer or the clerk.")
            }
        }
    }

    private func choice(_ preset: ExportOptions.Preset) -> some View {
        let isChosen = engine.options.preset == preset
        return Button { engine.options = engine.options.applying(preset) } label: {
            VStack(alignment: .leading, spacing: 3) {
                Text(preset.title).font(.subheadline.weight(.semibold)).foregroundStyle(isChosen ? Theme.signal : Theme.ink)
                Text(preset.detail).font(.caption).foregroundStyle(Theme.soft)
            }
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            .padding(12)
            .frame(maxWidth: .infinity, minHeight: 74, maxHeight: .infinity, alignment: .topLeading)
            .overlay(Rectangle().strokeBorder(isChosen ? Theme.signal : Theme.line, lineWidth: isChosen ? 2 : 1))
            .contentShape(Rectangle())
        }
        .buttonStyle(PressStyle())
        .accessibilityLabel(preset.title)
        .accessibilityHint(preset.detail)
        .accessibilityAddTraits(isChosen ? .isSelected : [])
    }

    /// A heading that opens. What is inside is summed up beside it while it is shut.
    private func section(_ part: Part, _ title: String, _ now: String?, @ViewBuilder _ content: @escaping () -> some View) -> some View {
        let isOpen = open.contains(part)
        return VStack(alignment: .leading, spacing: 0) {
            Button { if isOpen { open.remove(part) } else { open.insert(part) } } label: {
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    VStack(alignment: .leading, spacing: 3) {
                        Text(title).font(.headline).foregroundStyle(Theme.ink)
                        if let now, !isOpen { Text(now).font(.footnote).foregroundStyle(Theme.soft) }
                    }
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 8)
                    PixelGlyph(shape: .arrow, color: Theme.dim).frame(width: 12).rotationEffect(.degrees(isOpen ? -90 : 90))
                }
                .padding(.vertical, 10)
                .frame(maxWidth: .infinity, minHeight: 48)
                .contentShape(Rectangle())
            }
            .buttonStyle(PressStyle())
            .accessibilityLabel(title)
            .accessibilityValue(isOpen ? "Open" : "Closed" + (now.map { ", \($0)" } ?? ""))
            .accessibilityAddTraits(.isHeader)
            Seam()
            if isOpen { VStack(alignment: .leading, spacing: 0) { content() } }
        }
    }

    private var lookNow: String {
        let options = engine.options
        return [options.layout.title, isPaged ? options.paper.title : nil, options.ink == .color ? nil : options.ink.title, options.textSize == .standard ? nil : "\(options.textSize.title) text"]
            .compactMap { $0 }.joined(separator: ", ")
    }

    private var matterNow: String {
        let options = engine.options, typed = [options.caseName, options.caseNumber, options.exhibit.isEmpty ? "" : "Exhibit \(ExhibitList.plain(options.exhibit))", options.exporter].filter { !$0.isEmpty }
        return typed.isEmpty ? "None" : typed.joined(separator: ", ")
    }

    @ViewBuilder private var look: some View {
        @Bindable var engine = engine
        ChoiceRow(title: "Messages", values: ExportOptions.Layout.allCases.map { ($0, $0.title) }, value: $engine.options.layout)
        if isPaged { ChoiceRow(title: "Paper", values: ExportOptions.Paper.allCases.map { ($0, $0.title) }, value: $engine.options.paper) }
        ChoiceRow(title: "Color", values: ExportOptions.Ink.allCases.map { ($0, $0.title) }, value: $engine.options.ink)
        ChoiceRow(title: "Text size", values: ExportOptions.TextSize.allCases.map { ($0, $0.title) }, value: $engine.options.textSize)
        ChoiceRow(title: "Clock", values: ExportOptions.Clock.allCases.map { ($0, $0.title) }, value: $engine.options.clock)
        SwitchRow(title: "Links can be tapped", detail: "Web addresses in the messages. Unbubble never opens them.", isOn: $engine.options.links)
    }

    @ViewBuilder private var people: some View {
        @Bindable var engine = engine
        ForEach(ExportOptions.PersonField.allCases, id: \.self) { field in
            SwitchRow(title: field.title, detail: field.detail, isOn: $engine.options.people.contains(field, in: ExportOptions.PersonField.allCases))
        }
        if engine.options.people.contains(.contact), engine.details(of: .me).isEmpty || engine.details(of: .them).isEmpty {
            Note("Add missing numbers and emails under People, on the finished screen.").padding(.vertical, 10)
        }
    }

    @ViewBuilder private var holds: some View {
        @Bindable var engine = engine
        NavigationLink { TimeZonePicker(chosen: $engine.options.timeZone) } label: {
            RowLabel(title: "Time zone", value: engine.options.timeZone.map(TimeZonePicker.name) ?? "This \(deviceName)'s")
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Time zone")
        .accessibilityValue(engine.options.timeZone.map(TimeZonePicker.name) ?? "This \(deviceName)'s")
        ChoiceRow(title: "Message numbers", values: ExportOptions.Numbering.allCases.map { ($0, $0.title) }, value: $engine.options.numbering)
        if engine.savedFiles > 0 {
            ChoiceRow(title: "Photos and files", values: ExportOptions.Attachments.allCases.map { ($0, $0.title) }, value: $engine.options.attachments)
        }
        if engine.progress.scheduled > 0 {
            SwitchRow(title: "Scheduled messages", detail: "\(engine.progress.scheduled.formatted()) had not gone out when the chat was read. They are marked.", isOn: $engine.options.includesScheduled)
        }
        if format == .csv || format == .bundle {
            SwitchRow(title: "More columns", detail: "Numbers, how each side is known, contact details. The Grey Mirror needs the usual columns: leave this off for it.", isOn: $engine.options.moreColumns)
        }
        if isPaged {
            NavigationLink { FieldPicker(title: "Top of every page", fields: $engine.options.header) } label: { RowLabel(title: "Top of every page", value: words(engine.options.header)) }
                .buttonStyle(.plain).accessibilityLabel("Top of every page").accessibilityValue(words(engine.options.header))
            NavigationLink { FieldPicker(title: "Foot of every page", fields: $engine.options.footer) } label: { RowLabel(title: "Foot of every page", value: words(engine.options.footer)) }
                .buttonStyle(.plain).accessibilityLabel("Foot of every page").accessibilityValue(words(engine.options.footer))
            if format == .pdf {
                SwitchRow(title: "A last page on checking it", detail: "The whole SHA-256, and what it does and doesn't show.", isOn: $engine.options.closingPage)
                SwitchRow(title: "Its CSV and a list beside it", detail: "A .zip with the PDF, the spreadsheet it can be checked against, and their SHA-256.", isOn: $engine.options.manifest)
            }
            ChoiceRow(title: "Pages in one file", values: [(nil, "All of them")] + [50, 100, 250, 500].map { (Optional($0), "At most \($0)") }, value: $engine.options.pagesPerVolume)
            BatesChoice(bates: $engine.options.bates)
        }
    }

    private func words(_ fields: [ExportOptions.PageField]) -> String { fields.isEmpty ? "Nothing" : fields.map(\.title).joined(separator: ", ") }

    @ViewBuilder private var matter: some View {
        @Bindable var engine = engine
        VStack(alignment: .leading, spacing: 12) {
            field("Prepared by", $engine.options.exporter)
            field("Case", $engine.options.caseName)
            field("Case number", $engine.options.caseNumber)
            field("Exhibit", $engine.options.exhibit, example: engine.exhibits.nextLabel)
            if !engine.exhibits.entries.isEmpty { Note("\(engine.exhibits.nextLabel) is next on your exhibit list.") }
            Note("Printed on the first page. They stay with this chat, and aren't carried over to the next one.")
        }
        .padding(.vertical, 12)
    }

    private func field(_ title: String, _ text: Binding<String>, example: String = "") -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.subheadline.weight(.semibold))
            TextField("", text: text, prompt: hint(example)).autocorrectionDisabled().fieldBox().accessibilityLabel(title)
        }
    }
}

/// Everything, or only the days the reader picks: the same days wherever they are picked.
struct DatesChoice: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        @Bindable var engine = engine
        if let first = engine.progress.oldest, let last = engine.progress.newest {
            let oldest = Date(timeIntervalSince1970: first), newest = Date(timeIntervalSince1970: last)
            if !Calendar.current.isDate(oldest, inSameDayAs: newest) {
                VStack(alignment: .leading, spacing: 8) {
                    Toggle(isOn: $engine.someDates.animation()) {
                        Text("Only export some dates").font(.headline).foregroundStyle(Theme.ink)
                    }
                    .tint(Theme.signal)
                    .onChange(of: engine.someDates) { _, on in
                        if on { engine.fromDate = oldest; engine.toDate = newest }
                    }
                    if engine.someDates {
                        DatePicker("From", selection: $engine.fromDate, in: oldest...newest, displayedComponents: .date)
                            .foregroundStyle(Theme.ink)
                        DatePicker("To", selection: $engine.toDate, in: oldest...newest, displayedComponents: .date)
                            .foregroundStyle(Theme.ink)
                        Note("Every file holds only the messages from these days, until you turn this off.")
                    }
                }
            }
        }
    }
}

/// Page labels as US courts ask of documents, with where the last file of the matter ended.
private struct BatesChoice: View {
    @Environment(ExportEngine.self) private var engine
    @Binding var bates: ExportOptions.Bates?

    var body: some View {
        SwitchRow(title: "A label on every page", detail: "Bates numbers, as in SMITH000123.",
                  isOn: Binding(get: { bates != nil }, set: { bates = $0 ? .init(start: engine.exhibits.nextStart(prefix: "") ?? 1) : nil }))
        if let label = bates {
            VStack(alignment: .leading, spacing: 12) {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Letters in front").font(.subheadline.weight(.semibold))
                    TextField("", text: Binding(get: { bates?.prefix ?? "" }, set: { bates?.prefix = String($0.prefix(24)) }), prompt: hint("SMITH"))
                        .textInputAutocapitalization(.characters).autocorrectionDisabled().fieldBox().accessibilityLabel("Letters in front")
                }
                VStack(alignment: .leading, spacing: 6) {
                    Text("First number").font(.subheadline.weight(.semibold))
                    TextField("", text: Binding(get: { bates.map { String($0.start) } ?? "" }, set: { bates?.start = min(Int($0.filter(\.isNumber)) ?? 0, 999_999_999) }), prompt: hint("1"))
                        .keyboardType(.numberPad).fieldBox().accessibilityLabel("First number")
                }
                if let next = engine.exhibits.nextStart(prefix: label.prefix), next != label.start {
                    QuietButton(title: "Go on from your exhibit list: \(next)") { bates?.start = next }
                }
                VStack(spacing: 0) {
                    ChoiceRow(title: "Digits", values: (4...10).map { ($0, "\($0)") }, value: Binding(get: { bates?.digits ?? 6 }, set: { bates?.digits = $0 }))
                    ChoiceRow(title: "Where", values: ExportOptions.Bates.Position.allCases.map { ($0, $0.title) }, value: Binding(get: { bates?.position ?? .bottomRight }, set: { bates?.position = $0 }))
                }
                Note("The first page will say \(label.label(page: 0)).")
            }
            .padding(.vertical, 12)
        }
    }
}

/// What stands at the top or the foot of every page, in the order it is printed.
private struct FieldPicker: View {
    let title: String
    @Binding var fields: [ExportOptions.PageField]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(ExportOptions.PageField.allCases, id: \.self) { field in
                    SwitchRow(title: field.title, isOn: $fields.contains(field, in: ExportOptions.PageField.allCases))
                }
                Note("One that has nothing to say, such as a case number nobody typed, is left out.").padding(.vertical, 14)
            }
            .frame(maxWidth: 600, alignment: .leading).padding(22).frame(maxWidth: .infinity)
        }
        .background(Theme.ground.ignoresSafeArea())
        .navigationTitle(title)
    }
}

private struct TimeZonePicker: View {
    @Binding var chosen: String?
    @Environment(\.dismiss) private var dismiss
    @State private var search = ""

    static func name(_ identifier: String) -> String {
        let place = identifier.replacingOccurrences(of: "_", with: " ")
        guard let zone = TimeZone(identifier: identifier) else { return place }
        return "\(place) (\(zone.localizedName(for: .shortGeneric, locale: .current) ?? zone.abbreviation() ?? ""))"
    }

    private var found: [String] {
        let words = search.lowercased().split(separator: " ")
        return TimeZone.knownTimeZoneIdentifiers.filter { zone in
            let name = Self.name(zone).lowercased()
            return words.allSatisfy { name.contains($0) }
        }
    }

    var body: some View {
        List {
            if search.isEmpty { row(nil, "This \(deviceName)'s (\(Self.name(TimeZone.current.identifier)))") }
            ForEach(found, id: \.self) { row($0, Self.name($0)) }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .background(Theme.ground.ignoresSafeArea())
        .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always), prompt: "A city, or a zone")
        .navigationTitle("Time zone")
    }

    private func row(_ value: String?, _ name: String) -> some View {
        Button {
            chosen = value
            dismiss()
        } label: {
            Text(name).font(.subheadline).foregroundStyle(chosen == value ? Theme.signal : Theme.ink)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading).contentShape(Rectangle())
        }
        .listRowBackground(Theme.ground)
        .accessibilityAddTraits(chosen == value ? .isSelected : [])
    }
}

private extension Binding {
    /// Whether a list has a value, kept in the order the values are offered in.
    func contains<T: Hashable>(_ value: T, in order: [T]) -> Binding<Bool> where Value == [T] {
        Binding<Bool>(get: { wrappedValue.contains(value) }, set: { on in
            let kept = Set(wrappedValue).subtracting([value]).union(on ? [value] : [])
            wrappedValue = order.filter(kept.contains)
        })
    }
}

extension Clipboard {
    /// Copies the messages, and says how that went.
    @MainActor static func copy(_ engine: ExportEngine, _ options: ExportOptions) async -> String {
        do {
            let (text, count) = try await engine.copied(options)
            copy(text)
            return "\(count == 1 ? "1 message" : "\(count.formatted()) messages") copied. You can paste on this \(deviceName) only."
        } catch {
            return "Couldn't copy the messages: \(error.localizedDescription)"
        }
    }
}

// MARK: Names

extension ExportOptions.Preset {
    var title: String {
        switch self { case .simple: "Simple"; case .court: "For court"; case .spreadsheet: "For a spreadsheet"; case .everything: "Everything" }
    }
    var detail: String {
        switch self {
        case .simple: "The usual PDF"
        case .court: "PDF with the case on every page, who is who, and how to check it"
        case .spreadsheet: "CSV with every column there is"
        case .everything: "One zip with every kind of file"
        }
    }
}

private extension ExportOptions.Layout {
    var title: String { self == .transcript ? "One under another" : "Bubbles" }
}
private extension ExportOptions.Paper {
    var title: String { switch self { case .letter: "Letter"; case .a4: "A4"; case .legal: "Legal" } }
}
private extension ExportOptions.Ink {
    var title: String { self == .color ? "Color" : "Black and white" }
}
private extension ExportOptions.TextSize {
    var title: String { switch self { case .small: "Small"; case .standard: "Standard"; case .large: "Large"; case .extraLarge: "Extra large" } }
}
private extension ExportOptions.Clock {
    var title: String { switch self { case .phone: "As on this \(deviceName)"; case .twelve: "12 hours"; case .twentyFour: "24 hours" } }
}
private extension ExportOptions.Numbering {
    var title: String { self == .file ? "From 1 in this file" : "As in the whole chat" }
}
private extension ExportOptions.Attachments {
    var title: String { switch self { case .shown: "In place"; case .appendix: "After the messages"; case .names: "Names only"; case .left: "Leave out" } }
}
private extension ExportOptions.Bates.Position {
    var title: String { switch self { case .topLeft: "Top left"; case .topRight: "Top right"; case .bottomLeft: "Bottom left"; case .bottomRight: "Bottom right" } }
}
private extension ExportOptions.PersonField {
    var title: String {
        switch self { case .contact: "Number or email"; case .givenNames: "Every name they came under"; case .messageCount: "How many messages"; case .sideBasis: "How the app knows which side" }
    }
    var detail: String {
        switch self {
        case .contact: "With where it came from: the messages, your contacts, or typed."
        case .givenNames: "As \(deviceName) gave them."
        case .messageCount: "Each person's share."
        case .sideBasis: "Matched, worked out, or picked by you."
        }
    }
}
private extension ExportOptions.PageField {
    var title: String {
        switch self {
        case .caseName: "Case"
        case .caseNumber: "Case number"
        case .exhibit: "Exhibit"
        case .conversation: "Conversation"
        case .days: "Dates on the page"
        case .page: "Page number"
        case .documentID: "Document ID"
        }
    }
}
