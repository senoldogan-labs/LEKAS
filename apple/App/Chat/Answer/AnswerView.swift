import LekasKit
import SwiftUI

/// LEKAS's answer: one view per block, no bubble, full column width (components.md, Messages). A block view is
/// equatable, so a commit redraws only the blocks whose value changed: in practice the open tail.
struct AnswerView: View {
    let blocks: [AnswerBlock]

    var body: some View {
        VStack(alignment: .leading, spacing: Typography.paragraphSpacing) {
            ForEach(blocks.indices, id: \.self) { index in
                BlockView(block: blocks[index]).equatable()
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct BlockView: View, Equatable {
    let block: AnswerBlock

    var body: some View {
        switch block {
        case .paragraph(let text):
            InlineText(markdown: text, font: Typography.answerBody)
        case .heading(let level, let text):
            InlineText(markdown: text, font: level == 1 ? Typography.answerHeading1 : Typography.answerHeading2)
                .padding(.top, 6)
        case .list(let items):
            ListBlockView(items: items)
        case .code(let language, let text, let isOpen):
            CodeBlockView(language: language, text: text, isOpen: isOpen)
        case .table(let header, let rows, _):
            TableBlockView(header: header, rows: rows)
        }
    }
}

/// A line of answer text with inline Markdown: bold, italic, `code`, links (ink with a 35 % underline, never blue).
struct InlineText: View {
    let markdown: String
    let font: Font

    var body: some View {
        Text(Self.styled(markdown))
            .font(font)
            .lineSpacing(Typography.answerLineSpacing)
            .foregroundStyle(Tokens.inkPrimary)
            .tint(Tokens.inkPrimary)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// The text with its inline Markdown applied; text that is not valid Markdown shows as written.
    static func styled(_ markdown: String) -> AttributedString {
        let options = AttributedString.MarkdownParsingOptions(interpretedSyntax: .inlineOnlyPreservingWhitespace)
        guard var text = try? AttributedString(markdown: markdown, options: options) else {
            return AttributedString(markdown)
        }
        for run in text.runs {
            if run.link != nil {
                text[run.range].underlineStyle = Text.LineStyle(pattern: .solid, color: Tokens.inkPrimary.opacity(0.35))
            }
            if run.inlinePresentationIntent?.contains(.code) == true {
                text[run.range].backgroundColor = Tokens.bgCode
            }
        }
        return text
    }
}

/// A list: bullets or the written numbers in `ink.secondary`, nested by indent, 4 pt between items.
struct ListBlockView: View {
    let items: [ListItem]

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(items.indices, id: \.self) { index in
                let item = items[index]
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text(verbatim: item.number.map { "\($0)." } ?? "•")
                        .font(Typography.answerBody.monospacedDigit())
                        .foregroundStyle(Tokens.inkSecondary)
                    InlineText(markdown: item.text, font: Typography.answerBody)
                }
                .padding(.leading, CGFloat(min(item.indent / 2, 3)) * Self.indent)
            }
        }
    }

    #if os(iOS)
        static let indent: CGFloat = 20
    #else
        static let indent: CGFloat = 16
    #endif
}
