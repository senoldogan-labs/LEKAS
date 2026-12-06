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
            if let end = turn.end {
                FinishedLine(end: end, steps: turn.tools.count)
                if case .failed(let reason, _) = end { FailureNote(reason: reason) }
            } else if turn.status != .writing {
                // From send until the first text, and again while a tool runs (lead's decision on the slice).
                StatusLine(status: turn.status ?? .thinking, startedAt: turn.startedAt)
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

/// Why a run failed, in the daemon's words, under the finished line.
struct FailureNote: View {
    let reason: String

    var body: some View {
        Text(verbatim: reason)
            .font(Typography.answerBody)
            .foregroundStyle(Tokens.inkPrimary)
            .padding(Self.padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Tokens.bgRaised, in: .rect(cornerRadius: Tokens.Radius.card, style: .continuous))
    }

    #if os(iOS)
        private static let padding: CGFloat = 16
    #else
        private static let padding: CGFloat = 14
    #endif
}
