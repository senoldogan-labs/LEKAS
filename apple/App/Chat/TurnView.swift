import LekasKit
import SwiftUI

/// One exchange: the owner's bubble, then LEKAS's answer and, while the run works, its status. Equatable, so a
/// commit redraws only the turn whose snapshot changed.
struct TurnView: View, Equatable {
    let turn: Turn

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            UserBubble(text: turn.prompt)
            if !turn.answer.isEmpty {
                AnswerView(blocks: turn.answer)
            }
            if turn.end == nil {
                Text("Çalışıyor").font(Typography.statusLine).foregroundStyle(Tokens.inkSecondary)
            }
        }
    }
}

/// The owner's message: a trailing `bg.raised` bubble, no tail, no border (components.md, Messages).
struct UserBubble: View {
    let text: String

    /// The bubble hugs short text and wraps long text at its maximum width, kept trailing by the spacer.
    var body: some View {
        HStack(spacing: 0) { Spacer(minLength: 0); bubble }
        .containerRelativeFrame(.horizontal, alignment: .trailing) { width, _ in
            min(width * Self.maxShare, Self.maxWidth)
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
    }

    private var bubble: some View {
        Text(verbatim: text)
            .font(Typography.answerBody)
            .lineSpacing(Typography.answerLineSpacing)
            .foregroundStyle(Tokens.inkPrimary)
            .padding(.vertical, Self.padding.height)
            .padding(.horizontal, Self.padding.width)
            .background(Tokens.bgRaised, in: .rect(cornerRadius: Tokens.Radius.userBubble, style: .continuous))
    }

    #if os(iOS)
        private static let padding = CGSize(width: 14, height: 10)
        private static let maxShare: CGFloat = 0.8
        private static let maxWidth: CGFloat = .infinity
    #else
        private static let padding = CGSize(width: 12, height: 8)
        private static let maxShare: CGFloat = 0.7
        private static let maxWidth: CGFloat = 520
    #endif
}
