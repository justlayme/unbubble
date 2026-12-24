import Foundation

/// Why a run ended, as Shortcuts reports it through the run link's x-error. Its own
/// messages are in the phone's language, so what can be told apart is told by code.
struct RunFailure: Equatable, Sendable {
    enum Kind: Equatable, Sendable {
        /// There is no Shortcut by that name on the phone.
        case missing
        /// Shortcuts' own switch against sharing more than a few notes is off, as it is on
        /// every iPhone to begin with (tested 2026-12-13: of 40 notes none arrived).
        case sharingOff
        /// The reader tapped Don't Allow.
        case refused
        /// A request got no answer: iOS had put this app to sleep.
        case lost
        /// Anything else, an action that took too long above all.
        case other
    }

    let kind: Kind
    let message: String

    init(domain: String?, code: Int?, message: String?) {
        kind = switch (domain, code) {
        case ("WFSmartPromptErrorDomain", 1): .sharingOff
        case ("WFSmartPromptErrorDomain", _): .refused
        case ("NSCocoaErrorDomain", 4): .missing
        case ("NSURLErrorDomain", _): .lost
        default: .other
        }
        self.message = (message ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    }

    func text(shortcut: String) -> String {
        switch kind {
        case .missing: "Shortcuts couldn't find \(shortcut). Add it, then try again. If Shortcuts shows it twice, delete both first: \(deviceName) runs neither."
        case .sharingOff: "\(deviceName) stops a Shortcut that reads more than a few notes until you allow it. Open Settings > Apps > Shortcuts > Advanced and turn on Allow Sharing Large Amounts of Data, then try again. You can turn it off afterwards."
        case .refused: "\(deviceName) didn't let the Shortcut go on. Try again, and tap Always Allow whenever it asks."
        case .lost: "Shortcuts lost touch with Unbubble before the end."
        case .other: message.isEmpty ? "Shortcuts stopped before the end." : "Shortcuts stopped: \(message)"
        }
    }
}

/// How a run came back through its link: "unbubble://messages?run=…&result=error&errorDomain=…".
struct RunReturn: Equatable, Sendable {
    /// The token of the run. One that has been replaced is not the current run's business.
    let run: String
    let result: String
    let failure: RunFailure?

    init(_ url: URL) {
        let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        func value(_ name: String) -> String? { items.first { $0.name.lowercased() == name.lowercased() }?.value }
        run = value("run") ?? ""
        result = value("result") ?? ""
        failure = result == "error"
            ? RunFailure(domain: value("errorDomain"), code: value("errorCode").flatMap(Int.init), message: value("errorMessage")) : nil
    }

    /// `shortcuts://x-callback-url/run-shortcut`, with text for the Shortcut and the ways back.
    static func link(shortcut: String, text: String, back: String, run: String, results: [String]) -> URL? {
        var allowed = CharacterSet.alphanumerics
        // Nothing is left bare: a plus could be read as a space, and a phone number can start with one.
        allowed.insert(charactersIn: "-._~")
        let params = [("name", shortcut), ("input", "text"), ("text", text)]
            + results.map { ("x-\($0)", "unbubble://\(back)?run=\(run)&result=\($0)") }
        let query = params.map { "\($0.0)=\($0.1.addingPercentEncoding(withAllowedCharacters: allowed) ?? "")" }.joined(separator: "&")
        return URL(string: "shortcuts://x-callback-url/run-shortcut?" + query)
    }
}
