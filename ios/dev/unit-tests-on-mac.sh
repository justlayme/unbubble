#!/bin/zsh
# Runs UnitTests on this Mac as a Mac Catalyst program: no Xcode project and no Simulator.
#   dev/unit-tests-on-mac.sh [TestClass ...]
# The engine is compiled as it is, but for what a command-line program has none of: an
# application object, iOS's background tasks, and file protection. Its ports are moved, so a
# Simulator in use elsewhere is left alone. The screens are not covered.
set -e
ROOT=${0:a:h:h}; WORK=$(mktemp -d)
# macOS keeps a program's defaults in the real home whatever it is told.
trap 'rm -rf $WORK; defaults delete unbubble-unit-tests >/dev/null 2>&1' EXIT
SDK=$(xcrun --sdk macosx --show-sdk-path); XCT=$(xcrun --sdk macosx --show-sdk-platform-path)/Developer
mkdir -p $WORK/engine $WORK/home
for file in $ROOT/Sources/Engine/*.swift; do
  [ ${file:t} = BackgroundRun.swift ] && continue
  sed 's/UIApplication\.shared/StandInApp.shared/g; s/= 47821$/= 47941/; s/= 47822$/= 47942/
       s/FileProtectionType\.completeUnlessOpen/FileProtectionType.none/g; s/, \.completeFileProtectionUnlessOpen//' $file > $WORK/engine/${file:t}
done
sed -n '1,/^}/p' $ROOT/Sources/Views/Pixels.swift > $WORK/engine/Logo.swift
cat > $WORK/engine/StandIns.swift <<'SWIFT'
import UIKit
let deviceName = "iPhone"
enum ExportSource: String { case messages, notes }
@MainActor final class BackgroundRun {
    var onExpired: (() -> Void)?
    func start(title: String) {}
    func report(fraction: Double, title: String, subtitle: String) {}
    func tick() {}
    func finish() {}
}
@MainActor final class StandInApp {
    static let shared = StandInApp()
    var applicationState = UIApplication.State.background
    var isIdleTimerDisabled = false
    func open(_ url: URL) async -> Bool { true }
    func canOpenURL(_ url: URL) -> Bool { true }
    func beginBackgroundTask(expirationHandler: (() -> Void)?) -> UIBackgroundTaskIdentifier { .invalid }
    func endBackgroundTask(_ identifier: UIBackgroundTaskIdentifier) {}
}
SWIFT
cat > $WORK/main.swift <<'SWIFT'
import XCTest
final class Watcher: NSObject, XCTestObservation {
    var ran = 0, failures = 0
    func testCaseDidFinish(_ testCase: XCTestCase) { ran += 1 }
    func testCase(_ testCase: XCTestCase, didRecord issue: XCTIssue) {
        failures += 1
        print("FAILED \(testCase.name) line \(issue.sourceCodeContext.location?.lineNumber ?? 0): \(issue.compactDescription)")
    }
}
@main struct Main {
    static func main() {
        let watcher = Watcher(), only = Array(CommandLine.arguments.dropFirst())
        XCTestObservationCenter.shared.addTestObserver(watcher)
        run(XCTestSuite.default, only)
        print("Ran \(watcher.ran) tests, \(watcher.failures) failures")
        exit(watcher.failures == 0 && watcher.ran > 0 ? 0 : 1)
    }
    static func run(_ test: XCTest, _ only: [String]) {
        if only.isEmpty || only.contains(test.name) { return test.run() }
        (test as? XCTestSuite)?.tests.forEach { run($0, only) }
    }
}
SWIFT
swift=(xcrun swiftc -swift-version 5 -enable-bare-slash-regex -parse-as-library -suppress-warnings -D DEBUG -sdk $SDK
       -target $(uname -m)-apple-ios26.0-macabi -Fsystem $SDK/System/iOSSupport/System/Library/Frameworks)
$swift -enable-testing -module-name Unbubble -emit-library -emit-module -emit-module-path $WORK/Unbubble.swiftmodule \
  -o $WORK/libUnbubble.dylib -Xlinker -install_name -Xlinker @rpath/libUnbubble.dylib $WORK/engine/*.swift
$swift -module-name UnbubbleTests -I $WORK -L $WORK -lUnbubble -F $XCT/Library/Frameworks -I $XCT/usr/lib -L $XCT/usr/lib -framework XCTest \
  -Xlinker -rpath -Xlinker @executable_path -Xlinker -rpath -Xlinker $XCT/Library/Frameworks -Xlinker -rpath -Xlinker $XCT/usr/lib \
  -o $WORK/unbubble-unit-tests $WORK/main.swift $ROOT/UnitTests/*.swift
# A run that dies before it prints anything leaves grep with no line and an error of its own.
set +e
CFFIXED_USER_HOME=$WORK/home $WORK/unbubble-unit-tests "$@" 2>&1 | grep -E "^FAILED|^Ran |Fatal error|dyld"
exit ${pipestatus[1]}
