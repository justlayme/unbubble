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
        if !progress.gaps.isEmpty {
            lines.append("what Shortcuts failed to read from " + Exporter.gaps(progress.gaps))
        }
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
