import SwiftUI

#if os(macOS)
    import AppKit
#else
    import UIKit
#endif

/// A fenced code block (components.md, Code block): `bg.code`, hairline border, a header with the language and a
/// copy button, SF Mono that never wraps and scrolls sideways. Over 24 lines it shows 12 until expanded.
struct CodeBlockView: View {
    let language: String?
    let text: String
    let isOpen: Bool
    @State private var isExpanded = false
    @State private var copied = false
    @Environment(\.displayScale) private var displayScale

    private static let foldAfter = 24
    private static let foldedLines = 12

    var body: some View {
        let lines = text.split(separator: "\n", omittingEmptySubsequences: false)
        let folds = !isOpen && lines.count > Self.foldAfter
        let shown = folds && !isExpanded ? lines.prefix(Self.foldedLines).joined(separator: "\n") : text
        VStack(alignment: .leading, spacing: 0) {
            header
            Rectangle().fill(Tokens.hairline).frame(height: Tokens.hairlineWidth(displayScale))
            ScrollView(.horizontal) {
                Text(verbatim: shown)
                    .font(Typography.code)
                    .lineSpacing(Typography.codeLineSpacing)
                    .foregroundStyle(Tokens.codeText)
                    .fixedSize()
                    .padding(12)
            }
            .scrollIndicators(.hidden)
            .overlay(alignment: .bottom) {
                if folds && !isExpanded {
                    LinearGradient(colors: [Tokens.bgCode.opacity(0), Tokens.bgCode], startPoint: .top, endPoint: .bottom)
                        .frame(height: 24).allowsHitTesting(false)
                }
            }
            if folds { foldButton }
        }
        .background(Tokens.bgCode, in: .rect(cornerRadius: Tokens.Radius.codeBlock, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Tokens.Radius.codeBlock, style: .continuous)
                .strokeBorder(Tokens.hairline, lineWidth: Tokens.hairlineWidth(displayScale))
        }
    }

    private var header: some View {
        HStack {
            Text(verbatim: language ?? "")
                .font(Typography.meta)
                .foregroundStyle(Tokens.inkSecondary)
            Spacer()
            if !isOpen {
                Button(copied ? "Kopyalandı" : "Kopyala", systemImage: copied ? "checkmark" : "doc.on.doc", action: copy)
                    .labelStyle(.iconOnly)
                    .buttonStyle(.plain)
                    .foregroundStyle(Tokens.inkSecondary)
                    .contentTransition(.symbolEffect(.replace))
                    .frame(minWidth: Self.hit, minHeight: Self.hit)
            }
        }
        .padding(.leading, 12)
        .frame(height: Self.headerHeight)
    }

    private var foldButton: some View {
        Button(isExpanded ? "Daralt" : "Tümünü göster") {
            withAnimation(Tokens.house(0.18)) { isExpanded.toggle() }
        }
        .buttonStyle(.plain)
        .font(Typography.meta.weight(.medium))
        .foregroundStyle(Tokens.inkPrimary)
        .padding(.horizontal, 12)
        .padding(.bottom, 10)
    }

    private func copy() {
        #if os(macOS)
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(text, forType: .string)
        #else
            UIPasteboard.general.string = text
        #endif
        AccessibilityNotification.Announcement("Kopyalandı").post()
        copied = true
        Task {
            do { try await Task.sleep(for: .seconds(1.5)) } catch { return }
            copied = false
        }
    }

    #if os(iOS)
        private static let headerHeight: CGFloat = 32
        private static let hit: CGFloat = 44
    #else
        private static let headerHeight: CGFloat = 28
        private static let hit: CGFloat = 28
    #endif
}
