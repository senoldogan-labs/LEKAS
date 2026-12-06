import SwiftUI

/// The quiet line a run leaves when it ends (components.md, Finished line): `Tamamlandı · 3 adım · 0:42`, with
/// `Başarısız` in `signal.error` and a glyph so no outcome depends on colour alone.
struct FinishedLine: View {
    let end: TurnEnd
    let steps: Int

    var body: some View {
        HStack(spacing: 4) {
            Image(systemName: glyph)
                .foregroundStyle(isFailure ? Tokens.signalError : Tokens.inkSecondary)
                .imageScale(.small)
            outcome.foregroundStyle(isFailure ? Tokens.signalError : Tokens.inkSecondary)
            if steps > 0 { Text(verbatim: "·"); Text("\(steps) adım") }
            Text(verbatim: "·")
            Text(verbatim: Self.duration(seconds))
        }
        .font(Typography.meta)
        .foregroundStyle(Tokens.inkSecondary)
        .lineLimit(1)
        .accessibilityElement(children: .combine)
    }

    /// `m:ss`, or `h:mm:ss` from one hour.
    static func duration(_ seconds: Int) -> String {
        let pattern: Duration.TimeFormatStyle.Pattern = seconds >= 3600 ? .hourMinuteSecond : .minuteSecond
        return Duration.seconds(seconds).formatted(.time(pattern: pattern))
    }

    private var isFailure: Bool {
        if case .failed = end { true } else { false }
    }

    private var seconds: Int {
        switch end {
        case .done(let seconds), .failed(_, let seconds), .stopped(let seconds): seconds
        }
    }

    private var glyph: String {
        switch end {
        case .done: "checkmark"
        case .failed: "exclamationmark.triangle.fill"
        case .stopped: "stop.circle"
        }
    }

    private var outcome: Text {
        switch end {
        case .done: Text("Tamamlandı")
        case .failed: Text("Başarısız")
        case .stopped: Text("Durduruldu")
        }
    }
}
