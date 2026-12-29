import SwiftUI

/// Unbubble's look, taken from its icon: near-black ground, warm paper squares,
/// a thin seam and one cyan signal. Nothing here is rounded.
enum Theme {
    /// Contrast on `ground` (WCAG 2.x): ink 15.2:1, soft 9.9:1, dim 4.7:1, signal 11.2:1,
    /// so every text colour meets AA (4.5:1) as drawn. With Increase Contrast on, soft,
    /// dim and the seams brighten (dim 7.4:1, seams 3.7:1).
    static let ground = Color(red: 5 / 255, green: 6 / 255, blue: 7 / 255)
    static let ink = Color(red: 228 / 255, green: 223 / 255, blue: 210 / 255)
    static let soft = contrasting(Color(red: 185 / 255, green: 181 / 255, blue: 171 / 255),
                                  higher: Color(red: 214 / 255, green: 209 / 255, blue: 197 / 255))
    static let dim = contrasting(Color(red: 125 / 255, green: 122 / 255, blue: 114 / 255),
                                 higher: Color(red: 160 / 255, green: 156 / 255, blue: 146 / 255))
    static let signal = Color(red: 34 / 255, green: 211 / 255, blue: 238 / 255)
    static let line = contrasting(Color.white.opacity(0.13), higher: Color.white.opacity(0.4))
    static let label = Font.system(size: 11, weight: .semibold, design: .monospaced)
    static let action = Font.system(size: 14, weight: .bold, design: .monospaced)
    /// Textimony's own gold, for its card.
    static let gilt = Color(red: 212 / 255, green: 175 / 255, blue: 98 / 255)
    /// Lect's lilac, for its card (8.9:1 on ground).
    static let lilac = Color(red: 190 / 255, green: 160 / 255, blue: 255 / 255)

    /// UI tests and screenshots turn on Differentiate Without Color's shapes with
    /// `-ub-dwc` (the Simulator has no switch for it). Always off in a release build.
    static var testsShapes: Bool {
        #if DEBUG
        ProcessInfo.processInfo.arguments.contains("-ub-dwc")
        #else
        false
        #endif
    }

    /// The same colour, or a brighter one when Increase Contrast is on.
    private static func contrasting(_ normal: Color, higher: Color) -> Color {
        let normal = UIColor(normal), higher = UIColor(higher)
        return Color(UIColor { $0.accessibilityContrast == .high ? higher : normal })
    }
}

/// A fixed size that grows and shrinks with the reader's text size (Larger Text),
/// keeping its size at the default setting.
struct ScaledFont: ViewModifier {
    @ScaledMetric private var size: CGFloat
    private let weight: Font.Weight
    private let design: Font.Design

    init(_ size: CGFloat, weight: Font.Weight, design: Font.Design = .default, relativeTo style: Font.TextStyle) {
        _size = ScaledMetric(wrappedValue: size, relativeTo: style)
        self.weight = weight
        self.design = design
    }

    func body(content: Content) -> some View {
        content.font(.system(size: size, weight: weight, design: design))
    }
}

extension DynamicTypeSize {
    /// Whether the start, with what has to be read before it, can stay at the foot of the
    /// screen. In larger text it fills a small iPhone's, so it goes on the page.
    var pinsStart: Bool { self < .xLarge }
}

extension View {
    /// `Theme.label`, scaled with the text size.
    func labelFont() -> some View { modifier(ScaledFont(11, weight: .semibold, design: .monospaced, relativeTo: .caption2)) }
    /// `Theme.action`, scaled with the text size.
    func actionFont() -> some View { modifier(ScaledFont(14, weight: .bold, design: .monospaced, relativeTo: .subheadline)) }
}

/// A small heading in capitals.
struct SmallLabel: View {
    let text: String
    var color = Theme.dim

    var body: some View {
        // One line where it fits, and a second rather than a cut-off word where it doesn't:
        // "From the makers of The Grey Mirror" ran out of room at XXXL, which isn't one of
        // the accessibility sizes. VoiceOver reads the words as written, not spelt out in
        // capitals.
        Text(text.uppercased()).labelFont().kerning(1.6).foregroundStyle(color)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityLabel(text)
    }
}

struct Seam: View {
    var body: some View {
        Rectangle().fill(Theme.line).frame(height: 1)
    }
}

/// Every button presses the same way: a slight dim (and sink, unless Reduce Motion is on),
/// and a light tap you can feel.
extension View {
    /// For a thin bar: VoiceOver finds it under a finger as it would a button. It looks the same.
    func easyToTouch() -> some View { contentShape(.accessibility, Rectangle().inset(by: -20)) }
}

struct PressStyle: ButtonStyle {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .opacity(configuration.isPressed ? 0.78 : 1)
            .scaleEffect(configuration.isPressed && !reduceMotion ? 0.985 : 1)
            .animation(.easeOut(duration: 0.12), value: configuration.isPressed)
            .sensoryFeedback(.impact(weight: .light), trigger: configuration.isPressed) { _, pressed in pressed }
    }
}

struct PrimaryButton: View {
    let title: String
    var tint = Theme.signal
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack {
                Text(title.uppercased()).actionFont().kerning(1.4).multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer()
                PixelGlyph(shape: .arrow, color: Theme.ground).frame(width: 18)
            }
            .foregroundStyle(Theme.ground)
            .padding(.horizontal, 20)
            .padding(.vertical, 8)
            .frame(maxWidth: .infinity, minHeight: 60)
            .background(tint)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressStyle())
        // The name VoiceOver reads and Voice Control answers to is the title on the button.
        .accessibilityLabel(title)
    }
}

/// The second choice beside a primary one: the accent as an outline, not a fill.
struct SecondaryButton: View {
    let title: String
    var tint = Theme.signal
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack {
                Text(title.uppercased()).actionFont().kerning(1.4).multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer()
                PixelGlyph(shape: .arrow, color: tint).frame(width: 18)
            }
            .foregroundStyle(tint)
            .padding(.horizontal, 20)
            .padding(.vertical, 8)
            .frame(maxWidth: .infinity, minHeight: 56)
            .overlay(Rectangle().strokeBorder(tint, lineWidth: 1.5))
            .contentShape(Rectangle())
        }
        .buttonStyle(PressStyle())
        .accessibilityLabel(title)
    }
}

struct QuietButton: View {
    let title: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(title.uppercased()).actionFont().kerning(1.2).foregroundStyle(Theme.ink)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 12).padding(.vertical, 8)
                .frame(maxWidth: .infinity, minHeight: 52)
                .overlay(Rectangle().strokeBorder(Theme.line))
                .contentShape(Rectangle())
        }
        .buttonStyle(PressStyle())
        .accessibilityLabel(title)
    }
}

/// A card for an offer at the end of an export: lifted off the ground, with an accent edge.
struct OfferCard<Content: View>: View {
    var accent = Theme.signal
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 12) { content }
            .padding(.horizontal, 18)
            .padding(.vertical, 20)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.white.opacity(0.035))
            .overlay(Rectangle().strokeBorder(accent.opacity(0.45)))
            .overlay(alignment: .leading) { Rectangle().fill(accent).frame(width: 3) }
    }
}

/// What the app is running on, as its sentences call it.
let deviceName: String = {
    var system = utsname()
    uname(&system)
    let machine = withUnsafeBytes(of: &system.machine) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) }
    let model = ProcessInfo.processInfo.environment["SIMULATOR_MODEL_IDENTIFIER"] ?? machine
    return model.hasPrefix("iPad") ? "iPad" : "iPhone"
}()
