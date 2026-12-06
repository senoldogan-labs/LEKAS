import LekasKit
import SwiftUI

/// Back to the newest message, shown above the composer once the owner has scrolled more than a screen up
/// (decision 5). A glass circle with `arrow.down`; while a run works it widens into a capsule that carries the run's
/// status, the only place the status shows when its line is off screen (decision 1). The text changes with the
/// status, never per frame: no shimmer here.
struct JumpButton: View {
    let status: ChatStatus?
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                if let status {
                    Face(pose: StatusLine.isWaiting(status) ? .waiting : .working, size: Self.faceSize)
                    StatusLine.label(of: status)
                        .font(Typography.statusLine)
                        // Only `ink.primary` on glass (tokens.md, Liquid Glass); the face's dot says waiting.
                        .foregroundStyle(Tokens.inkPrimary)
                        .lineLimit(1)
                }
                Image(systemName: "arrow.down")
                    .font(.system(size: Self.glyph, weight: .semibold))
                    .foregroundStyle(Tokens.inkPrimary)
            }
            .padding(.horizontal, status == nil ? 0 : 14)
            .frame(minWidth: Self.size, minHeight: Self.size)
            .contentShape(.capsule)
        }
        .buttonStyle(.plain)
        .modifier(GlassSurface(glass: .regular.interactive(), shape: Capsule()))
        .accessibilityLabel(Text("En yeni mesaja git"))
    }

    private static let size = Tokens.Radius.jumpButton
    #if os(iOS)
        private static let glyph: CGFloat = 15
        private static let faceSize: CGFloat = 16
    #else
        private static let glyph: CGFloat = 12
        private static let faceSize: CGFloat = 14
    #endif
}
