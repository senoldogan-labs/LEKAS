import LekasKit
import SwiftUI

/// One message: the owner's question on the right, LEKAS's answer full width.
struct MessageRow: View {
    let message: ChatMessage

    var body: some View {
        switch message.role {
        case .owner:
            Text(message.text)
                .textSelection(.enabled)
                .padding(EdgeInsets(top: 8, leading: 12, bottom: 8, trailing: 12))
                .background(Color.ownerBubble, in: RoundedRectangle(cornerRadius: 10))
                .frame(maxWidth: .infinity, alignment: .trailing)
        case .lekas:
            VStack(alignment: .leading, spacing: 6) {
                if !message.text.isEmpty {
                    AnswerText(text: message.text)
                }
                if case .failed(let reason) = message.outcome {
                    Text("Olmadı: \(reason)")
                        .font(.footnote)
                        .foregroundStyle(.red)
                        .textSelection(.enabled)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

/// LEKAS's answer text, with inline Markdown.
struct AnswerText: View {
    let text: String

    var body: some View {
        Text(Self.rendered(text))
            .textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    static func rendered(_ text: String) -> AttributedString {
        let options = AttributedString.MarkdownParsingOptions(interpretedSyntax: .inlineOnlyPreservingWhitespace)
        return (try? AttributedString(markdown: text, options: options)) ?? AttributedString(text)
    }
}
