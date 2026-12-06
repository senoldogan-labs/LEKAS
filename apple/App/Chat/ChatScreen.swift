import SwiftUI

/// The chat column on the solid canvas. Empty for now: the face and the opening question (components.md, Empty
/// states); the transcript and the composer follow.
struct ChatScreen: View {
    var body: some View {
        VStack(spacing: 16) {
            Face(pose: .idle, size: 56)
            Text("Ne yapalım?")
                .font(.title3.weight(.semibold))
                .foregroundStyle(Tokens.inkPrimary)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Tokens.bgCanvas)
    }
}
