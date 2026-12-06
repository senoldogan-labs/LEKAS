import SwiftUI

/// The design tokens of docs/design/tokens.md. Colours, radii and spacing are generated from tokens.json into
/// Generated/TokenValues.swift and Generated/Tokens.xcassets (apple/scripts/generate-tokens.swift); views use these names,
/// never a hex value or a system colour.
enum Tokens {
    /// House curve of tokens.md, Motion.
    static func house(_ duration: Double) -> Animation {
        .timingCurve(0.22, 1, 0.36, 1, duration: duration)
    }

    /// One physical pixel.
    static func hairlineWidth(_ displayScale: CGFloat) -> CGFloat {
        1 / max(displayScale, 1)
    }
}
