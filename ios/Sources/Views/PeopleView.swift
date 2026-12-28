import SwiftUI

/// The two people in the chat: what they are called, how the app knows which is which, and
/// their numbers and emails. The reader can add some, and each says where it came from.
struct PeopleView: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        SheetPage(title: "People") {
            Text("Who is who").pageHeading()
            Note("\(deviceName) does not say which messages are its owner's. Unbubble works it out from the names, or you say so, and a record can print which it was.")
            if engine.readerChoices.count > 1 || engine.pickedName != nil { readerChoice }
            PersonCard(side: .me)
            PersonCard(side: .them)
            let unknown = engine.names(of: .unknown)
            if !unknown.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    SmallLabel(text: "Could be either").accessibilityAddTraits(.isHeader)
                    ForEach(unknown, id: \.name) { Text("\($0.name.isEmpty ? "No name" : $0.name), \($0.messages.formatted())").font(.subheadline) }
                    Note("These keep the name \(deviceName) gave them, and are marked Unknown.")
                }
            }
            Note("Numbers and emails are printed when a file is set to show them: every file made for court does. They change no message, and stay on this \(deviceName) with this export.")
        }
    }

    private var readerChoice: some View {
        VStack(alignment: .leading, spacing: 0) {
            Seam()
            ChoiceRow(title: "Which one is you?",
                      values: [(nil, "Work it out")] + engine.readerChoices.map { (Optional($0.label), "\($0.name), \($0.messages.formatted())") },
                      value: Binding(get: { engine.progress.picked }, set: { if $0 != engine.progress.picked { engine.pickReader($0) } }))
        }
    }
}

private struct PersonCard: View {
    @Environment(ExportEngine.self) private var engine
    let side: Sides.Side
    @State private var typed = ""
    @State private var picksContact = false
    @State private var said: (text: String, isGood: Bool)?
    @FocusState private var isTyping: Bool

    var body: some View {
        let names = engine.names(of: side), details = engine.details(of: side)
        OfferCard(accent: side == .me ? Theme.signal : Theme.ink) {
            SmallLabel(text: side == .me ? "You" : "The other person", color: side == .me ? Theme.signal : Theme.soft).accessibilityAddTraits(.isHeader)
            if names.isEmpty {
                Text(side == .me ? "None of the messages could be told to be yours." : "None of the messages could be told to be theirs.")
                    .font(.subheadline).fixedSize(horizontal: false, vertical: true)
            }
            ForEach(names, id: \.name) { name in
                VStack(alignment: .leading, spacing: 2) {
                    Text(name.name.isEmpty ? "No name given" : name.name).font(.title3.weight(.semibold))
                    Text("\(name.messages == 1 ? "1 message" : "\(name.messages.formatted()) messages"). \(words(name.basis))").font(.footnote).foregroundStyle(Theme.soft)
                }
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityElement(children: .combine)
            }
            if !details.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    Seam()
                    ForEach(details, id: \.value) { row($0) }
                }
            }
            VStack(alignment: .leading, spacing: 6) {
                let title = side == .me ? "Your number or email" : "Their number or email"
                Text(title).font(.subheadline.weight(.semibold)).fixedSize(horizontal: false, vertical: true).accessibilityHidden(true)
                TextField("", text: $typed)
                    .textInputAutocapitalization(.never).autocorrectionDisabled()
                    .keyboardType(.emailAddress).submitLabel(.done)
                    .focused($isTyping)
                    .onSubmit { add(typed, .typed) }
                    .fieldBox()
                    .accessibilityLabel(title)
                    .accessibilityIdentifier(side == .me ? "my-detail" : "their-detail")
                if let said {
                    Text(said.text).font(.footnote.weight(.semibold)).foregroundStyle(said.isGood ? Theme.signal : .orange).fixedSize(horizontal: false, vertical: true)
                }
            }
            if !typed.isEmpty { SecondaryButton(title: "Add") { add(typed, .typed) } }
            QuietButton(title: "Pick from Contacts") { picksContact = true }
                .contactPicker(isPresented: $picksContact) { add($0, .contacts) }
            Note("Apple's own picker opens. Unbubble gets the one number or email you tap, and never sees the rest of your contacts.")
        }
        .accessibilityElement(children: .contain)
    }

    private func words(_ basis: Sides.Basis) -> String {
        switch basis {
        case .contact: "The conversation goes by this name."
        case .picked: "You said so."
        case .inferred: "Worked out from the other names and chats."
        case .unknown: "Not known."
        }
    }

    private func row(_ detail: PersonDetail) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            VStack(alignment: .leading, spacing: 2) {
                Text(detail.value).font(.subheadline.weight(.semibold)).textSelection(.enabled)
                Text(Exporter.words(detail.source)).font(.footnote).foregroundStyle(Theme.soft)
            }
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityElement(children: .combine)
            Spacer(minLength: 8)
            if detail.source != .messages {
                Button {
                    engine.removeDetail(detail)
                    say("Taken off.", true)
                } label: { FootnoteLabel(text: "Remove") }
                .font(.footnote.weight(.semibold)).foregroundStyle(Theme.ink)
                .accessibilityLabel("Remove \(detail.value)")
            }
        }
        .padding(.vertical, 8)
        .overlay(alignment: .bottom) { Seam() }
    }

    private func add(_ value: String, _ source: PersonDetail.Source) {
        switch engine.addDetail(value, to: side, from: source) {
        case .added(let detail):
            typed = ""
            isTyping = false
            say("Added \(detail.value).", true)
            return
        case .known(let source): say("It is here already: \(Exporter.words(source).lowercased()).", false)
        case .belongsToOther: say("That one is the other person's.", false)
        case .notANumberOrEmail: say("That is not a phone number or an email.", false)
        }
        // What was typed is still in the box: the keyboard stays, to put it right.
        if source == .typed { isTyping = true }
    }

    private func say(_ text: String, _ isGood: Bool) {
        said = (text, isGood)
        AccessibilityNotification.Announcement(text).post()
    }
}
