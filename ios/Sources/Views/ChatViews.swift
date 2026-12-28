import SwiftUI

/// iPhone can file part of a chat under another number, email or name. Only the reader
/// knows whether it is the same person, so they are asked, and nothing is added without a yes.
struct SamePersonCard: View {
    @Environment(ExportEngine.self) private var engine
    let match: OtherChats.Match

    var body: some View {
        OfferCard(accent: .orange) {
            SmallLabel(text: "Same person?", color: .orange).accessibilityAddTraits(.isHeader)
            Text("Is \(match.name) also \(engine.chatName)?")
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text("This chat has only one side so far, and \(match.count.formatted()) messages under that name fall right between the ones here.")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            SecondaryButton(title: "Yes, add them", tint: .orange) { engine.answer(match, same: true) }
            QuietButton(title: "No, someone else") { engine.answer(match, same: false) }
        }
        .accessibilityElement(children: .contain)
    }
}

/// Two names in the chat, and nothing on the phone says which is the reader.
struct WhoIsYouCard: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        OfferCard {
            SmallLabel(text: "Which one is you?", color: Theme.signal).accessibilityAddTraits(.isHeader)
            Text("Pick your own name, so the export can say who sent what.")
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(engine.whoToAsk, id: \.label) { person in
                SecondaryButton(title: person.name) { engine.pickReader(person.label) }
            }
        }
        .accessibilityElement(children: .contain)
    }
}

/// Next to nothing came through under the chosen name: the rest may be under one of these.
struct LookalikesCard: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        let count = engine.messageCount
        OfferCard(accent: .orange) {
            SmallLabel(text: "Not the whole chat?", color: .orange).accessibilityAddTraits(.isHeader)
            Text((count == 0 ? "Nothing" : "Only \(count.formatted()) \(count == 1 ? "message" : "messages")")
                 + " came through as \(engine.chatName), of the \(engine.progress.read.formatted()) \(deviceName) handed over.")
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text("\(deviceName) may file the rest under another name, number or email. If it's one of these, tap it and Unbubble goes back for those messages.")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            ForEach(engine.lookalikes) { match in
                SecondaryButton(title: "\(match.name) (\(match.count.formatted()))", tint: .orange) { engine.answer(match, same: true) }
            }
        }
        .accessibilityElement(children: .contain)
    }
}

/// Only one side of the chat came through, or both sides under one name.
struct OneSidedCard: View {
    @Environment(ExportEngine.self) private var engine
    let oneSided: OneSided

    var body: some View {
        OfferCard(accent: .orange) {
            SmallLabel(text: "Check before you export", color: .orange).accessibilityAddTraits(.isHeader)
            Text(oneSided.message(chat: engine.progress.chat))
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            DeleteButton(title: "Delete and start again", what: engine.countText, tint: .orange) { engine.clear() }
        }
        .accessibilityElement(children: .contain)
    }
}

/// The read has gone a long way past the chat's oldest message without another. That is
/// usually the whole chat, and reading on can take half an hour more; but a few people fall
/// silent for years and pick up again, so the reader is asked.
struct WholeChatCard: View {
    @Environment(ExportEngine.self) private var engine
    let quiet: TimeInterval

    var body: some View {
        let years = max(1, Int(quiet / (365 * 86_400)))
        OfferCard {
            SmallLabel(text: "Is this the whole chat?", color: Theme.signal).accessibilityAddTraits(.isHeader)
            Text("Nothing from \(engine.chatName) in the \(years == 1 ? "year" : "\(years) years") before the oldest message here.")
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text("If that's where the chat began, you're done. If you talked before that, keep going.")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
            SecondaryButton(title: "Finish with these \(engine.messageCount.formatted())") { engine.finishWhole() }
            QuietButton(title: "Keep going") { engine.keepsGoing = true }
        }
        .accessibilityElement(children: .contain)
    }
}

/// The phone's history stops where this chat does (see `PhoneHistory`).
struct HistoryEdgeCard: View {
    let edge: Date

    var body: some View {
        OfferCard(accent: .orange) {
            SmallLabel(text: "Missing older messages?", color: .orange).accessibilityAddTraits(.isHeader)
            Text("Nearly everything \(deviceName) handed over is from \(edge.formatted(date: .abbreviated, time: .omitted)) on.")
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text("It reads from the Messages search index, which takes hours or days to rebuild after an iOS update or on a new \(deviceName). Leave the \(deviceName) charging on Wi-Fi overnight, then export again. If searching in Messages doesn't find your older texts either, it isn't done yet.")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .contain)
    }
}

/// The reader stopped before the phone's history ran out, or before Unbubble had gone back
/// over the chat with a name they added. The place is kept, so it can go on.
struct UnfinishedCard: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        OfferCard {
            SmallLabel(text: "You stopped here", color: Theme.signal).accessibilityAddTraits(.isHeader)
            Text(text)
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            SecondaryButton(title: "Keep reading") { Task { await engine.keepReading() } }
        }
        .accessibilityElement(children: .contain)
    }

    private var text: String {
        var lines: [String] = []
        if engine.progress.isCut, let back = engine.reachedBack {
            lines.append("Read back to \(back.formatted(date: .abbreviated, time: .omitted)). Anything older isn't in this export.")
        }
        if let name = engine.owedName { lines.append("The newest messages from \(name) haven't been read yet.") }
        return lines.joined(separator: " ")
    }
}

/// Stretches no messages, or no photos, came from. One more try is worth it once the rest is in.
struct MissedCard: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        let messages = engine.missedMessages, files = engine.missedFiles, chosen = engine.skippedFiles
        if messages + files > 0 {
            OfferCard(accent: .orange) {
                SmallLabel(text: "Skipped parts", color: .orange).accessibilityAddTraits(.isHeader)
                Text(messages > 0 ? (messages == 1 ? "1 part of this chat isn't in this export." : "\(messages.formatted()) parts of this chat aren't in this export.")
                     : chosen == 0 ? couldNot(files) : skipped(chosen))
                    .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if messages > 0, chosen > 0 { Note(skipped(chosen)) }
                if messages > 0 || chosen > 0, files > chosen { Note(couldNot(files - chosen)) }
                Note("Unbubble goes back for \(messages + files == 1 ? "it" : "them") and nothing else. Until then the first page of a PDF, text file or web page says what is missing. A plain CSV has no room for it.")
                NumbersMoveNote()
                SecondaryButton(title: "Try the skipped parts again", tint: .orange) { Task { await engine.trySkippedAgain() } }
            }
            .disabled(engine.maker.isBusy)
            .accessibilityElement(children: .contain)
        }
    }

    private func skipped(_ parts: Int) -> String { "You skipped the photos and files from \(parts == 1 ? "1 part" : "\(parts.formatted()) parts") of this chat." }
    private func couldNot(_ moments: Int) -> String {
        moments == 1 ? "The photos or files of 1 moment could not be copied: Shortcuts stopped there each time."
            : "The photos or files of \(moments.formatted()) moments could not be copied: Shortcuts stopped there each time."
    }
}

/// Said before anything that can put messages in the middle, once a file with numbers counted
/// through the whole chat has been made: somebody may have quoted one.
struct NumbersMoveNote: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        if engine.hasNumbersOut {
            Text("You have made a file with numbers counted through the whole chat. What is added here can move them, so a number you have already quoted may be another message in the next file.")
                .font(.footnote).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// Messages came after the last look for photos, or were outside the days it was for.
struct OwedPhotosCard: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        let count = engine.photosOwed.count
        OfferCard {
            SmallLabel(text: "More photos and files", color: Theme.signal).accessibilityAddTraits(.isHeader)
            Text(count == 1 ? "1 message shows a photo or file that Unbubble hasn't gone back for." : "\(count.formatted()) messages show photos or files that Unbubble hasn't gone back for.")
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Note("They came in after the last look, or are from days it wasn't for. Unbubble goes back for these and nothing else.")
            NumbersMoveNote()
            SecondaryButton(title: "Get these photos and files") { Task { await engine.fetchOwedFiles() } }
        }
        .disabled(engine.maker.isBusy)
        .accessibilityElement(children: .contain)
    }
}

/// The read stopped at the day the reader picked. The first page of every record says so too.
struct FloorCard: View {
    @Environment(ExportEngine.self) private var engine

    var body: some View {
        if let floor = engine.progress.floorMs {
            let day = Date(timeIntervalSince1970: floor / 1000)
            OfferCard {
                SmallLabel(text: "Where reading stopped", color: Theme.signal).accessibilityAddTraits(.isHeader)
                Text("You asked for messages from \(day.formatted(date: .abbreviated, time: .omitted)) on.")
                    .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Note("Anything older isn't in this export, and every file with a first page says so there. If you read further back, message numbers start again from the new first message.")
                Menu {
                    let now = Date()
                    ForEach([Reach.threeMonths, .year], id: \.self) { reach in
                        if let back = reach.floor(now: now), back < day { Button("Back \(reach.title.lowercased())") { read(to: reach) } }
                    }
                    Button("Read everything") { read(to: .everything) }
                } label: {
                    Text("READ FURTHER BACK").actionFont().kerning(1.2).foregroundStyle(Theme.ink)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 12).padding(.vertical, 8)
                        .frame(maxWidth: .infinity, minHeight: 52).overlay(Rectangle().strokeBorder(Theme.line)).contentShape(Rectangle())
                }
                .accessibilityLabel("Read further back")
            }
            .disabled(engine.maker.isBusy)
            .accessibilityElement(children: .contain)
        }
    }

    private func read(to reach: Reach) { Task { await engine.readFurther(to: reach) } }
}

/// Stuck on one stretch, whatever is tried: the reader can go on without it.
struct SkipCard: View {
    @Environment(ExportEngine.self) private var engine
    let stretch: Stretch
    @State private var asks = false

    private var isFiles: Bool { engine.isFetchingFiles }

    var body: some View {
        OfferCard(accent: .orange) {
            SmallLabel(text: "Stuck here?", color: .orange).accessibilityAddTraits(.isHeader)
            Text("Shortcuts keeps stopping on \(isFiles ? "the photos and files" : "the messages") from \(Exporter.gaps([stretch])).")
                .font(.title3.weight(.semibold)).foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Note("Resume tries once more. You can also go on without this stretch and try it again at the end.")
            SecondaryButton(title: "Skip this stretch", tint: .orange) { asks = true }
                .confirmationDialog("Skip \(Exporter.gaps([stretch]))?", isPresented: $asks, titleVisibility: .visible) {
                    Button("Skip it and go on") { Task { await engine.skipStretch() } }
                    Button("Cancel", role: .cancel) {}
                } message: {
                    Text(isFiles ? "Its photos and files won't be in the export, and the messages will be marked." : "Its messages won't be in the export. The first page of a PDF, text file or web page says so. A plain CSV has no room for it.")
                }
        }
        .accessibilityElement(children: .contain)
    }
}

/// How far back to read. Everything, unless the reader picks less.
struct ReachChoice: View {
    @Environment(ExportEngine.self) private var engine
    @State private var day = Calendar.current.date(byAdding: .month, value: -6, to: Date()) ?? Date()

    var body: some View {
        @Bindable var engine = engine
        VStack(alignment: .leading, spacing: 10) {
            VStack(spacing: 0) {
                Seam()
                ChoiceRow(title: "How far back", values: [Reach.everything, .month, .threeMonths, .year, .since(day)].map { ($0, $0.title) }, value: $engine.reach)
            }
            if case .since = engine.reach {
                DatePicker("First day", selection: Binding(get: { day }, set: { day = $0; engine.reach = .since($0) }),
                           in: Date(timeIntervalSince1970: ExportProgress.historyStartMs / 1000)...Date(), displayedComponents: .date)
                    .foregroundStyle(Theme.ink)
            }
            if let floor = engine.reach.floor() {
                Note("Reading stops at \(floor.formatted(date: .abbreviated, time: .omitted)), which is quicker. Anything older is left out, and the export says so. You can read further back later.")
            }
        }
        .onAppear { if case .since(let chosen) = engine.reach { day = chosen } }
    }
}

extension Reach {
    var title: String {
        switch self {
        case .everything: "Everything"
        case .month: "1 month"
        case .threeMonths: "3 months"
        case .year: "1 year"
        case .since: "A day you pick"
        }
    }
}

/// What iPhone or Shortcuts did not hand over, said on the screen as it is on the PDF.
struct MissingNote: View {
    let progress: ExportProgress

    var body: some View {
        if !lines.isEmpty {
            Text("Not in this export: " + lines.joined(separator: "; ") + ".")
                .font(.footnote).foregroundStyle(Theme.soft).fixedSize(horizontal: false, vertical: true)
        }
    }

    private var lines: [String] {
        var lines: [String] = []
        if progress.unread > 0 {
            lines.append("up to \(progress.unread == 1 ? "1 message" : "\(progress.unread.formatted()) messages") \(deviceName) returned in a form that can't be read, counted across all chats")
        }
        if progress.scheduled > 0 {
            lines.append(progress.scheduled == 1 ? "1 message set to be sent later" : "\(progress.scheduled.formatted()) messages set to be sent later")
        }
        if !progress.gaps.isEmpty {
            lines.append("what Shortcuts failed to read from " + Exporter.gaps(progress.gaps))
        }
        let skipped = progress.skipped.filter { $0.what == .messages }.map { Stretch(from: $0.from, to: $0.to) }
        if !skipped.isEmpty { lines.append("what you chose to skip, from " + Exporter.gaps(skipped)) }
        if progress.capped > 0 {
            lines.append(progress.capped == 1 ? "possibly some of 1 stretch too busy for \(deviceName) to return whole"
                         : "possibly some of \(progress.capped.formatted()) stretches too busy for \(deviceName) to return whole")
        }
        return lines
    }
}

/// Shown once Shortcuts has been quiet for a while: it is waiting on the reader, or it
/// never started.
struct WaitingHint: View {
    @Environment(ExportEngine.self) private var engine
    @Environment(\.openURL) private var openURL
    let since: Date

    var body: some View {
        TimelineView(.periodic(from: since, by: 5)) { context in
            // Shortcuts took 32 to 47 seconds to start on one iPhone; a question it asks
            // once it is reading shows sooner.
            if context.date.timeIntervalSince(since) >= (engine.phase == .opening ? 60 : 20) {
                VStack(alignment: .leading, spacing: 12) {
                    Text(engine.phase == .opening
                         ? "Nothing from Shortcuts yet. If it is asking you something, answer it there. Otherwise start the run again."
                         : "Still waiting for Shortcuts. If \(deviceName) is asking to allow something, open Shortcuts and tap Always Allow.")
                        .font(.subheadline.weight(.semibold)).foregroundStyle(.orange)
                        .fixedSize(horizontal: false, vertical: true)
                    QuietButton(title: "Open Shortcuts") { openURL(URL(string: "shortcuts://")!) }
                    QuietButton(title: "Start the run again") { Task { await engine.resume() } }
                }
            }
        }
    }
}
