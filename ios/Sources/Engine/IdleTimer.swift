import UIKit

/// The screen stays awake while an export is reading or a file is being made, and only
/// then. Each holds it under its own name, so one finishing never lets the screen sleep
/// under another.
@MainActor
enum IdleTimer {
    private static var holders: Set<String> = []

    static func hold(_ holder: String, _ on: Bool) {
        if on { holders.insert(holder) } else { holders.remove(holder) }
        UIApplication.shared.isIdleTimerDisabled = !holders.isEmpty
    }
}
