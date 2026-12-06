import SwiftUI

/// The type roles of tokens.md (Type). iPhone: text styles, so Dynamic Type scales them. Mac: the `Orta` sizes
/// (the `Metin boyutu` setting is not built yet). `lineSpacing` is the extra leading that brings the font's own
/// line height to the role's line height.
enum Typography {
    #if os(iOS)
        static let answerBody = Font.body
        static let answerLineSpacing: CGFloat = 3
        static let answerHeading1 = Font.title3.weight(.semibold)
        static let answerHeading2 = Font.headline
        static let statusLine = Font.subheadline.weight(.medium)
        static let chipLabel = Font.footnote.weight(.medium)
        static let meta = Font.caption.monospacedDigit()
        static let tableCell = Font.subheadline.monospacedDigit()
        static let tableHeader = Font.footnote.weight(.semibold)
        static let code = Font.system(.footnote, design: .monospaced)
        static let codeLineSpacing: CGFloat = 4
        static let paragraphSpacing: CGFloat = 12
    #else
        static let answerBody = Font.system(size: 14)
        static let answerLineSpacing: CGFloat = 4
        static let answerHeading1 = Font.system(size: 18, weight: .semibold)
        static let answerHeading2 = Font.system(size: 15, weight: .semibold)
        static let statusLine = Font.system(size: 13, weight: .medium)
        static let chipLabel = Font.system(size: 12, weight: .medium)
        static let meta = Font.system(size: 11).monospacedDigit()
        static let tableCell = Font.system(size: 13).monospacedDigit()
        static let tableHeader = Font.system(size: 11, weight: .semibold)
        static let code = Font.system(size: 12, design: .monospaced)
        static let codeLineSpacing: CGFloat = 4
        static let paragraphSpacing: CGFloat = 10
    #endif
}
