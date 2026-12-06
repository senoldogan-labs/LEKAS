import LekasKit
import SwiftUI

/// One exchange: the owner's bubble, then LEKAS's answer and, while the run works, its status. Equatable, so a
/// commit redraws only the turn whose snapshot changed.
struct TurnView: View, Equatable {
    let turn: Turn
    @Environment(ChatModel.self) private var model

    nonisolated static func == (lhs: TurnView, rhs: TurnView) -> Bool { lhs.turn == rhs.turn }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            UserBubble(text: turn.prompt)
                .contextMenu {
                    Button("Kopyala", systemImage: "doc.on.doc") { Clipboard.copy(turn.prompt) }
                    Button("Düzenle", systemImage: "pencil") { model.edit(turn.prompt) }
                    retry
                }
            if !turn.answer.isEmpty {
                AnswerView(blocks: turn.answer)
                    .contextMenu {
                        Button("Kopyala", systemImage: "doc.on.doc") { Clipboard.copy(turn.answerText) }
                        if turn.end != nil { retry }
                    }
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

extension TurnView {
    /// Sends the same prompt again as a new run.
    private var retry: some View {
        Button("Yeniden dene", systemImage: "arrow.clockwise") {
            Task { await model.send(turn.prompt, attachmentIds: []) }
        }
    }
}

/// The owner's message: a trailing `bg.raised` bubble, no tail, no border (components.md, Messages). Past 12 lines
/// it folds, with `Devamını göster` (decision 8).
struct UserBubble: View {
    let text: String
    @State private var isExpanded = false
    @State private var shownHeight: CGFloat = 0
    @State private var fullHeight: CGFloat = 0

    /// The bubble hugs short text and wraps long text at its maximum width, kept trailing by the spacer.
    var body: some View {
        HStack(spacing: 0) { Spacer(minLength: 0); bubble }
        .containerRelativeFrame(.horizontal, alignment: .trailing) { width, _ in
            min(width * Self.maxShare, Self.maxWidth)
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
    }

    private var bubble: some View {
        VStack(alignment: .leading, spacing: 6) {
            styled(Text(verbatim: text))
                .lineLimit(isExpanded ? nil : Self.foldedLines)
                .onGeometryChange(for: CGFloat.self, of: \.size.height) { shownHeight = $0 }
                .background {
                    // The whole text, measured but not drawn: taller than the shown text means it is folded.
                    styled(Text(verbatim: text))
                        .fixedSize(horizontal: false, vertical: true)
                        .hidden()
                        .onGeometryChange(for: CGFloat.self, of: \.size.height) { fullHeight = $0 }
                }
            if isExpanded || fullHeight > shownHeight + 1 {
                Button(isExpanded ? "Daralt" : "Devamını göster") { isExpanded.toggle() }
                    .buttonStyle(.plain)
                    .font(Typography.meta.weight(.medium))
                    .foregroundStyle(Tokens.inkPrimary)
            }
        }
        .padding(.vertical, Self.padding.height)
            .padding(.horizontal, Self.padding.width)
            .background(Tokens.bgRaised, in: .rect(cornerRadius: Tokens.Radius.userBubble, style: .continuous))
    }

    private func styled(_ text: Text) -> some View {
        text.font(Typography.answerBody)
            .lineSpacing(Typography.answerLineSpacing)
            .foregroundStyle(Tokens.inkPrimary)
    }

    private static let foldedLines = 12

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
