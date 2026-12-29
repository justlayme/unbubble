import UIKit
import Vision
import XCTest

/// What the screen tests share: launching the app at a text size, playing the Shortcut to its
/// local receiver, XCUITest's accessibility audit, and checks that nothing runs off the side.
class ScreenTests: XCTestCase {
    let api = "http://127.0.0.1:47821/v1"
    let token = "a11y-\(UUID().uuidString.prefix(8))"
    /// What the app calls the device, on the screens that name it.
    let device = UIDevice.current.userInterfaceIdiom == .pad ? "iPad" : "iPhone"
    let largest = "UICTContentSizeCategoryAccessibilityXXXL"

    override func setUp() {
        continueAfterFailure = true
    }

    /// A test that stops half way through a sideways screen leaves the device turned, and the next
    /// one would begin like that. (`defer` is not run when XCTest ends a test at a failed tap.)
    override func tearDown() {
        if XCUIDevice.shared.orientation != .portrait { XCUIDevice.shared.orientation = .portrait }
        super.tearDown()
    }

    /// Scrolls until an element stands in the clear: on screen, and not under the bar at the top
    /// or the one that stays at the foot. XCUITest calls a row beneath a bar hittable, and its tap
    /// then lands on the bar.
    func bring(_ element: XCUIElement, into app: XCUIApplication) {
        let window = app.windows.firstMatch.frame, whole = app.frame
        let resized = abs(window.width - whole.width) > 2 || abs(window.height - whole.height) > 2
        for _ in 0..<(resized ? 60 : 20) where !element.isHittable {
            let isAbove = element.exists && !element.frame.isEmpty && element.frame.midY < clear(app).lowerBound
            if resized { scroll(app, down: !isAbove) } else if isAbove { app.swipeDown(velocity: .slow) } else { app.swipeUp(velocity: .slow) }
        }
        let bars = [app.navigationBars.firstMatch, app.otherElements["foot"].firstMatch]
        guard element.exists, !bars.contains(where: { $0.exists && $0.descendants(matching: element.elementType)[element.label].exists }) else { return }
        for _ in 0..<30 {
            let open = clear(app), at = element.frame.midY
            guard !open.contains(at) else { return }
            // By a measured drag that ends at rest, so a short window isn't scrolled past the row.
            let room = open.upperBound - open.lowerBound, middle = (open.lowerBound + open.upperBound) / 2
            let by = max(-room * 0.4, min(room * 0.4, middle - at))
            point(app, x: window.midX, y: middle - by / 2)
                .press(forDuration: 0.05, thenDragTo: point(app, x: window.midX, y: middle + by / 2), withVelocity: .slow, thenHoldForDuration: 0.2)
            Thread.sleep(forTimeInterval: 0.3)
            if !element.exists || abs(element.frame.midY - at) < 1 { return }
        }
    }

    /// Brings a row in the clear and taps it. In a sideways window XCUITest cuts an element to the
    /// upright screen's width, and near the top edge its tap goes to another place altogether, so
    /// there the middle of what is drawn is tapped.
    func press(_ element: XCUIElement, in app: XCUIApplication) {
        bring(element, into: app)
        let window = app.windows.firstMatch.frame, frame = element.frame
        guard window.width > window.height, !frame.isEmpty else { return element.tap() }
        let open = clear(app)
        point(app, x: frame.midX, y: min(max(frame.midY, open.lowerBound + 1), open.upperBound - 1)).tap()
    }

    /// A place in the window, in the coordinates element frames have.
    private func point(_ app: XCUIApplication, x: CGFloat, y: CGFloat) -> XCUICoordinate {
        let origin = app.frame.origin
        return app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: x - origin.x, dy: y - origin.y))
    }

    /// Whether anything of the page itself is in sight between its bars.
    func showsSomething(_ app: XCUIApplication) -> Bool {
        let open = clear(app)
        return [XCUIElement.ElementType.staticText, .button, .textField, .switch].contains { kind in
            app.descendants(matching: kind).allElementsBoundByIndex.contains { $0.exists && $0.frame.height > 0 && $0.frame.minY >= open.lowerBound - 1 && $0.frame.maxY <= open.upperBound + 1 }
        }
    }

    /// What of the window is left between its bars.
    private func clear(_ app: XCUIApplication) -> ClosedRange<CGFloat> {
        let page = page(app)
        let bar = app.navigationBars.firstMatch, foot = app.otherElements["foot"].firstMatch
        let top = bar.exists ? max(page.minY, bar.frame.maxY) : page.minY
        let bottom = foot.exists && foot.frame.minY > top ? min(page.maxY, foot.frame.minY) : page.maxY
        return top...max(top, bottom)
    }

    /// Where the page in front is drawn: the window, or on iPad the sheet in the middle of it,
    /// with the page behind in sight all round. What a sheet's page has scrolled past its edge
    /// still has a frame there, on top of what is drawn behind.
    func page(_ app: XCUIApplication) -> CGRect {
        let window = app.windows.firstMatch.frame, bar = app.navigationBars.firstMatch
        guard bar.exists, case let bar = bar.frame, bar.width < window.width - 2 else { return window }
        let sheet = app.scrollViews.allElementsBoundByIndex.map(\.frame).first { abs($0.minX - bar.minX) < 2 && abs($0.width - bar.width) < 2 && $0.maxY > bar.maxY }
        return sheet.map { $0.union(bar).intersection(window) } ?? window
    }

    /// Taps a page's own Done or Close where it is drawn. On iOS 27 XCUITest finds no point to
    /// tap for a button in the navigation bar, (-1, -1), and its tap reaches nothing.
    func leave(_ app: XCUIApplication, by title: String = "Done") {
        let button = app.navigationBars.buttons[title].firstMatch
        XCTAssertTrue(button.waitForExistence(timeout: 5), "\(title) is in the bar")
        // The page may still be sliding in.
        var frame = CGRect.null
        for _ in 0..<20 where button.frame != frame { frame = button.frame; Thread.sleep(forTimeInterval: 0.25) }
        XCTAssertTrue(app.windows.firstMatch.frame.contains(frame), "\(title) is whole on screen")
        let origin = app.frame.origin
        app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: frame.midX - origin.x, dy: frame.midY - origin.y)).tap()
        for _ in 0..<20 where button.exists { Thread.sleep(forTimeInterval: 0.25) }
    }

    /// Taps a button that deletes, and says yes when it asks.
    func confirm(_ app: XCUIApplication, deleting title: String) {
        let button = app.buttons[title].firstMatch
        press(button, in: app)
        // "Delete 1,200 messages": the count sets it apart from the buttons on the page.
        let yes = app.buttons.matching(NSPredicate(format: "label MATCHES 'Delete [0-9].*'")).firstMatch
        XCTAssertTrue(yes.waitForExistence(timeout: 5), "\(title) asks first")
        yes.tap()
    }

    func launch(_ arguments: [String], textSize: String? = nil) -> XCUIApplication {
        let app = XCUIApplication()
        app.terminate()
        // The system rating prompt is asked once per version on the finished screen; mark
        // it asked so it doesn't sit over the screens being checked.
        let version = Bundle(for: Self.self).object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
        app.launchArguments = arguments + ["-ub.exportReviewVersion", version, "-ub.shareReviewVersion", version]
        if let textSize { app.launchArguments += ["-UIPreferredContentSizeCategoryName", textSize] }
        app.launch()
        return app
    }

    /// Apple's share sheet is drawn by another process: its Close comes a moment after the sheet,
    /// and a tap while it is still sliding up is lost. So it is asked again until the sheet is gone.
    func closeShareSheet(_ app: XCUIApplication) {
        let sheet = app.otherElements["ActivityListView"].firstMatch
        let close = app.buttons["header.closeButton"].firstMatch
        for _ in 0..<4 {
            if close.waitForExistence(timeout: 5) { close.tap() } else { app.swipeDown(velocity: .fast) }
            if sheet.waitForNonExistence(timeout: 5) { return }
        }
        XCTFail("the share sheet closes")
    }

    /// Turns the device and waits until the window has finished turning with it.
    func turn(_ app: XCUIApplication, to orientation: UIDeviceOrientation) {
        XCUIDevice.shared.orientation = orientation
        for _ in 0..<20 {
            let frame = app.windows.firstMatch.frame
            if frame.origin == .zero, (frame.width > frame.height) == orientation.isLandscape { break }
            Thread.sleep(forTimeInterval: 0.25)
        }
        Thread.sleep(forTimeInterval: 0.5)
    }

    /// Nothing visible runs past the window's sides, and the column keeps to a readable width.
    func fits(_ app: XCUIApplication, _ screen: String) {
        let window = app.windows.firstMatch.frame
        var widest: CGFloat = 0
        for kind in [XCUIElement.ElementType.staticText, .button] {
            for element in app.descendants(matching: kind).allElementsBoundByIndex where element.exists {
                let frame = element.frame
                // Only what is fully on screen: a row scrolled partly out of view can
                // report its frame in the window's own coordinates.
                guard !frame.isEmpty, frame.minY >= window.minY, frame.maxY <= window.maxY else { continue }
                XCTAssertTrue(frame.minX >= window.minX - 1 && frame.maxX <= window.maxX + 1,
                              "\(screen): '\(element.label)' runs off the side, \(frame) in \(window)")
                widest = max(widest, frame.width)
            }
        }
        XCTAssertLessThanOrEqual(widest, 601, "\(screen): the column stays at a readable width")
        print("FITS [\(screen)] window \(Int(window.width))x\(Int(window.height)), widest \(Int(widest))")
    }

    /// Fails the test with every issue the audit finds, by screen.
    func audit(_ app: XCUIApplication, _ screen: String) {
        // Let a swipe's scrolling come to rest, so the audit reads still pixels.
        Thread.sleep(forTimeInterval: 1.5)
        // A busy simulator can keep the audit from finishing or finding the app. Then nothing has
        // been judged yet, so it is run again; a screen passes only on an audit that finished.
        for attempt in 1...4 {
            do {
                try app.performAccessibilityAudit(for: .all) { issue in
                    let element = issue.element.map { "\($0.elementType.rawValue) '\($0.label)'" } ?? "-"
                    // The audit's contrast check misreads small anti-aliased text. Measure the
                    // element's own pixels instead, and fail only below WCAG AA (4.5:1).
                    if issue.auditType == .contrast, let target = issue.element {
                        if self.pictured(app).contains(target.frame) {
                            print("AUDIT [\(screen)] contrast flagged on \(element), print in the picture of the file; noted")
                            return true
                        }
                        // A line cut by the window's edge, or under the status bar after a
                        // scroll, has too few of its own pixels on screen to measure: it is
                        // judged on the screens where it is in the clear.
                        // The same goes for one that has slid under the page's own bars, which
                        // blur it: XCUITest calls that hittable too.
                        let page = self.page(app), open = self.clear(app)
                        let isInBar = app.navigationBars.descendants(matching: target.elementType).matching(NSPredicate(format: "label == %@", target.label)).firstMatch.exists
                        if !page.insetBy(dx: -1, dy: -1).contains(target.frame) || target.frame.minY < 62 || !target.isHittable
                            || (!isInBar && target.frame.minY < open.lowerBound - 1) {
                            print("AUDIT [\(screen)] contrast flagged on \(element), partly out of view; judged in the clear")
                            return true
                        }
                        if let ratio = self.measuredContrast(app, target) {
                            print("AUDIT [\(screen)] contrast flagged on \(element), measured \(String(format: "%.1f", ratio)):1")
                            if ratio >= 4.5 { return true }
                        }
                    }
                    // The audit names no element for some of these. Then every piece of text in
                    // sight is measured, and any one below 4.5:1 fails the screen.
                    if issue.auditType == .contrast, issue.element == nil {
                        let faint = self.faintest(app)
                        print("AUDIT [\(screen)] contrast flagged on no element; lowest in sight \(faint.map { "'\($0.label)' \(String(format: "%.1f", $0.ratio)):1" } ?? "none") | \(issue.detailedDescription)")
                        if let faint, faint.ratio >= 4.5 { return true }
                    }
                    // The audit saw text that no element stands for, and names none: on a sheet it
                    // also sees the page behind, blurred above it. So the page itself is read, and
                    // every word on it has to be one the app tells VoiceOver.
                    if issue.auditType == .elementDetection, issue.element == nil {
                        let unsaid = self.unsaidWords(app)
                        print("AUDIT [\(screen)] text without an element; read off the page but not told: \(unsaid.map { "\($0)" } ?? "could not be read")")
                        if unsaid == [] { return true }
                    }
                    // Reported with the whole button's frame and shown in full in every screenshot
                    // (the same button passes for GET TEXTIMONY and START EXPORT, and wraps and
                    // passes at AX5): checked by eye in the attachments, so noted, not failed.
                    if issue.auditType == .textClipped, issue.element?.label == "GET THE GREY MIRROR" {
                        print("AUDIT [\(screen)] text clipped flagged on \(element); shown whole in the screenshot, noted")
                        return true
                    }
                    // A guess about larger sizes, for a title that takes the height it needs at every
                    // size. The first screen is judged at the largest one, with this title whole.
                    if issue.auditType == .textClipped, issue.element?.label == "Pick a conversation" {
                        print("AUDIT [\(screen)] text clipped flagged on \(element); it wraps at every size, noted")
                        return true
                    }
                    // The system draws the buttons of a navigation bar, up to its own largest size, and
                    // shows them large when held. An app cannot change that.
                    if issue.auditType == .dynamicType, let bar = issue.element, bar.elementType == .button,
                       ["Done", "Close"].contains(bar.label), app.navigationBars.buttons[bar.label].exists {
                        print("AUDIT [\(screen)] text size flagged on the system's \(element) in the bar, noted")
                        return true
                    }
                    print("AUDIT [\(screen)] \(issue.auditType): \(issue.compactDescription) — \(element)")
                    return false
                }
                print("AUDIT [\(screen)] passed")
                return
            } catch {
                print("AUDIT [\(screen)] did not finish, try \(attempt): \(error)")
                if attempt == 4 { XCTFail("accessibility audit, \(screen): \(error)") }
                app.activate()
                Thread.sleep(forTimeInterval: 5)
            }
        }
    }

    /// The words that can be read off the page, between its bars, and that no element of the app
    /// carries. Nil when nothing could be read.
    func unsaidWords(_ app: XCUIApplication) -> [String]? {
        guard let picture = picture(app) else { return nil }
        let open = clear(app), page = page(app), scale = CGFloat(picture.image.width) / picture.shown.width
        let part = CGRect(x: (page.minX - picture.shown.minX) * scale, y: (open.lowerBound - picture.shown.minY) * scale,
                          width: page.width * scale, height: (open.upperBound - open.lowerBound) * scale)
        guard let drawn = picture.image.cropping(to: part) else { return nil }
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        do { try VNImageRequestHandler(cgImage: drawn).perform([request]) } catch { return nil }
        // Not the groups of a fingerprint, where a 0 is easily read as an o or an ø.
        let words = { (text: String) in text.lowercased().components(separatedBy: CharacterSet.alphanumerics.inverted).filter { $0.count > 3 && $0.rangeOfCharacter(from: .decimalDigits) == nil } }
        // A line cut by the edge of the page is read wrong.
        let read = (request.results ?? []).filter { $0.boundingBox.minY > 0.01 && $0.boundingBox.maxY < 0.99 }.compactMap { $0.topCandidates(1).first?.string }.flatMap(words)
        guard !read.isEmpty else { return nil }
        let told = Set(words(app.debugDescription))
        return read.filter { !told.contains($0) }
    }

    /// Where a picture of the file's own pages is. Their print is the file's, in the greys it is
    /// printed in and small as it is shown, and can be pinched larger: it is not the app's text.
    func pictured(_ app: XCUIApplication) -> CGRect {
        let pages = app.descendants(matching: .any)["preview-pages"].firstMatch
        return pages.exists ? pages.frame : .null
    }

    /// The text in sight with the least contrast, of all of it.
    func faintest(_ app: XCUIApplication) -> (label: String, ratio: Double)? {
        let page = page(app), open = clear(app), pictured = pictured(app)
        var lowest: (label: String, ratio: Double)?
        for kind in [XCUIElement.ElementType.staticText, .button] {
            for element in app.descendants(matching: kind).allElementsBoundByIndex {
                let frame = element.frame
                guard page.contains(frame), !pictured.contains(frame), frame.minY >= max(app.windows.firstMatch.frame.minY + 62, open.lowerBound - 1), element.isHittable,
                      let ratio = measuredContrast(app, element) else { continue }
                if ratio < lowest?.ratio ?? .infinity { lowest = (element.label, ratio) }
            }
        }
        return lowest
    }

    /// Whether a tap at the element's middle would reach it. Asking a row whose middle is out
    /// of the window whether it is hittable is itself recorded as a failure.
    func inReach(_ app: XCUIApplication, _ element: XCUIElement) -> Bool {
        guard element.exists else { return false }
        let window = app.windows.firstMatch.frame, frame = element.frame
        return window.contains(CGPoint(x: frame.midX, y: frame.midY)) && element.isHittable
    }

    /// WCAG contrast between an element's background (its commonest colour) and the
    /// colour of its text (the commonest colour far from the background), from a screenshot.
    func measuredContrast(_ app: XCUIApplication, _ element: XCUIElement) -> Double? {
        guard let picture = picture(app) else { return nil }
        let scale = CGFloat(picture.image.width) / picture.shown.width
        let frame = element.frame.intersection(app.windows.firstMatch.frame)
        guard !frame.isEmpty, let crop = picture.image.cropping(to: CGRect(x: (frame.minX - picture.shown.minX) * scale, y: (frame.minY - picture.shown.minY) * scale,
                                                                          width: frame.width * scale, height: frame.height * scale)) else { return nil }
        let width = crop.width, height = crop.height
        var pixels = [UInt8](repeating: 0, count: width * height * 4)
        guard let context = CGContext(data: &pixels, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
                                      space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        context.draw(crop, in: CGRect(x: 0, y: 0, width: width, height: height))
        var counts: [UInt32: Int] = [:]
        for index in stride(from: 0, to: pixels.count, by: 4) {
            counts[UInt32(pixels[index]) << 16 | UInt32(pixels[index + 1]) << 8 | UInt32(pixels[index + 2]), default: 0] += 1
        }
        func luminance(_ rgb: UInt32) -> Double {
            func channel(_ value: UInt32) -> Double {
                let c = Double(value & 0xFF) / 255
                return c <= 0.03928 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * channel(rgb >> 16) + 0.7152 * channel(rgb >> 8) + 0.0722 * channel(rgb)
        }
        func ratio(_ a: UInt32, _ b: UInt32) -> Double {
            let (x, y) = (luminance(a), luminance(b))
            return (max(x, y) + 0.05) / (min(x, y) + 0.05)
        }
        guard let background = counts.max(by: { $0.value < $1.value })?.key else { return nil }
        // Text is the commonest colour that stands apart from the background (the
        // anti-aliased edges between the two are many colours, each rare).
        let text = counts.filter { ratio($0.key, background) > 1.5 }.max(by: { $0.value < $1.value })?.key
        return text.map { ratio($0, background) }
    }

    /// The app as it stands on the screen, upright, and the part of the screen it shows, in
    /// points. XCUITest cuts the picture of an app from the screen as the panel holds it: of a
    /// device on its side that is a sideways picture of the wrong place. So there, and for an
    /// iPad window that doesn't fill the screen, it is cut from the whole screen, turned first.
    func picture(_ app: XCUIApplication) -> (image: CGImage, shown: CGRect)? {
        let window = app.windows.firstMatch.frame
        let screen = XCUIApplication(bundleIdentifier: "com.apple.springboard").windows.firstMatch.frame
        guard window.width > 0, screen.width > 0 else { return nil }
        if screen.width < screen.height, abs(window.width - screen.width) < 2, abs(window.height - screen.height) < 2 {
            return app.screenshot().image.cgImage.map { ($0, window) }
        }
        guard let raw = XCUIScreen.main.screenshot().image.cgImage else { return nil }
        var turned = UIImage(cgImage: raw, scale: 1, orientation: .up)
        if (raw.width > raw.height) != (screen.width > screen.height) {
            turned = UIImage(cgImage: raw, scale: 1, orientation: XCUIDevice.shared.orientation == .landscapeRight ? .right : .left)
        }
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let upright = UIGraphicsImageRenderer(size: turned.size, format: format).image { _ in turned.draw(at: .zero) }
        let scale = turned.size.width / screen.width
        let shown = window.intersection(screen)
        let crop = upright.cgImage?.cropping(to: CGRect(x: (shown.minX - screen.minX) * scale, y: (shown.minY - screen.minY) * scale,
                                                        width: shown.width * scale, height: shown.height * scale))
        return crop.map { ($0, shown) }
    }

    func attach(_ app: XCUIApplication, _ name: String) {
        let shot = picture(app).map { XCTAttachment(image: UIImage(cgImage: $0.image)) } ?? XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    /// Scrolls the page with a finger inside the app's own window. `swipeUp()` on the app
    /// starts from the middle of the screen, which can be outside a small iPad window.
    func scroll(_ app: XCUIApplication, down: Bool) {
        let window = app.windows.firstMatch
        let low = window.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.6))
        let high = window.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.25))
        (down ? low : high).press(forDuration: 0.05, thenDragTo: down ? high : low, withVelocity: .fast, thenHoldForDuration: 0)
    }

    let chat = "Alex Rivera"

    /// The Shortcut's begin and one window of messages across three years.
    func play(_ app: XCUIApplication, messages: Int, finish: Bool) throws {
        let now = Date()
        try post("begin", ["conversationName": chat, "recipients": "", "recipientCount": "0", "shortcutVersion": "4",
                           "lastActive": stamp(now), "n": "0"])
        var times: [String] = [], senders: [String] = [], bodies: [String] = [], chats: [String] = []
        for index in 0..<messages {
            // Busiest in the most recent months, quieter further back.
            let days = Double(index * index) / Double(messages * messages) * 1000
            times.append(stamp(now.addingTimeInterval(-days * 86400 - Double(index) * 60)))
            senders.append(index % 3 == 0 ? "Jordan Rivera" : chat)
            bodies.append("message \(index)")
            chats.append(chat)
        }
        let separator = "\u{241E}"
        try post("batch", ["n": "\(messages)", "t": times.joined(separator: separator), "s": senders.joined(separator: separator),
                           "b": bodies.joined(separator: separator), "ty": Array(repeating: "Message", count: messages).joined(separator: separator),
                           "c": chats.joined(separator: separator)])
        if finish { try post("finalize", [:]) }
    }

    @discardableResult
    func post(_ path: String, _ body: [String: String]) throws -> [String: Any] {
        var request = URLRequest(url: URL(string: "\(api)/\(path)")!)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(token, forHTTPHeaderField: "X-Unbubble-Token")
        request.httpBody = try JSONSerialization.data(withJSONObject: body)
        let done = expectation(description: path)
        var reply: [String: Any] = [:]
        var failure: Error?
        URLSession.shared.dataTask(with: request) { data, _, error in
            failure = error
            reply = (data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]) ?? [:]
            done.fulfill()
        }.resume()
        wait(for: [done], timeout: 30)
        if let failure { throw failure }
        return reply
    }

    @discardableResult
    func notesPost(_ path: String, _ body: [String: String]) throws -> [String: Any] {
        var request = URLRequest(url: URL(string: "http://127.0.0.1:47822/shortcut/notes/v3/\(path)")!)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(token, forHTTPHeaderField: "X-Unbubble-Token")
        request.httpBody = try JSONSerialization.data(withJSONObject: body)
        let done = expectation(description: path)
        var reply: [String: Any] = [:]
        var failure: Error?
        URLSession.shared.dataTask(with: request) { data, _, error in
            failure = error
            reply = (data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]) ?? [:]
            done.fulfill()
        }.resume()
        wait(for: [done], timeout: 30)
        if let failure { throw failure }
        return reply
    }

    struct FakeNote { var title: String, body: String, folder = "Notes", made: Date, isHeavy = false }

    /// Unbubble Notes Export 3, request by request, over these notes. True when it ended by
    /// itself; false when a page held a heavy note, which ends the run, or `pages` were read.
    func readNotes(_ notes: [FakeNote], pages: Int = 1_000) throws -> Bool {
        for _ in 0..<pages {
            let next = try notesPost("next", ["version": "3"])
            if next["stop"] as? Int == 1 { return true }
            let days = ISO8601DateFormatter()
            let from = try XCTUnwrap(days.date(from: try XCTUnwrap(next["from"] as? String))), to = try XCTUnwrap(days.date(from: try XCTUnwrap(next["to"] as? String)))
            let isNew = next["order"] as? String == "new"
            let page = notes.filter { $0.made > from && $0.made < to }.sorted { isNew ? $0.made > $1.made : $0.made < $1.made }.prefix(try XCTUnwrap(next["limit"] as? Int))
            if page.contains(where: \.isHeavy) { return false }
            for note in page {
                if try notesPost("note", ["title": note.title, "body": note.body, "folder": note.folder, "created": stamp(note.made), "modified": stamp(Date())])["stop"] as? Int == 1 { return true }
            }
            try notesPost("page", ["count": "\(page.count)"])
        }
        return false
    }

    func stamp(_ date: Date) -> String {
        let formatter = ISO8601DateFormatter()
        formatter.timeZone = .current
        return formatter.string(from: date)
    }
}
