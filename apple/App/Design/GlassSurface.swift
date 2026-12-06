import SwiftUI

/// One of LEKAS's own glass shapes (tokens.md, Liquid Glass): untinted `glass` in `shape`, or, with Reduce
/// Transparency, solid `bg.raised` with a hairline, as the Mac composer is.
struct GlassSurface<S: Shape>: ViewModifier {
    let glass: Glass
    let shape: S
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.displayScale) private var displayScale

    func body(content: Content) -> some View {
        if reduceTransparency {
            content
                .background(Tokens.bgRaised, in: shape)
                .overlay { shape.stroke(Tokens.hairline, lineWidth: Tokens.hairlineWidth(displayScale)) }
        } else {
            content.glassEffect(glass, in: shape)
        }
    }
}
