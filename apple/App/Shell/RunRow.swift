import LekasKit
import SwiftUI

/// One run in the sidebar: a state slot, the prompt, and when it started (components.md, Sidebar and list rows).
struct RunRow: View {
    let run: RunSummary

    var body: some View {
        // A Label, so the state slot and the title line up with the sidebar's other rows.
        Label {
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: run.prompt).lineLimit(1).foregroundStyle(Tokens.inkPrimary)
                    stateText.font(.caption).foregroundStyle(Tokens.inkSecondary)
                }
                Spacer(minLength: 0)
                // Capped at now: the daemon's clock may run a little ahead, and a run never starts "in 1 s".
                Text(min(Date(timeIntervalSince1970: run.startedAt), .now), format: .relative(presentation: .named, unitsStyle: .narrow))
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(Tokens.inkSecondary)
            }
        } icon: {
            stateMark
        }
        .accessibilityElement(children: .combine)
    }

    /// Only states that need the owner's eye get a mark; a finished run has none.
    @ViewBuilder private var stateMark: some View {
        switch run.state {
        case .running: Face(pose: .working, size: 14)
        case .failed, .interrupted: Circle().fill(Tokens.signalError).frame(width: 6, height: 6)
        case .done, .stopped: Color.clear.frame(width: 6, height: 6)
        }
    }

    private var stateText: Text {
        switch run.state {
        case .running: Text("Çalışıyor")
        case .done: Text("Tamamlandı")
        case .failed: Text("Başarısız")
        case .stopped: Text("Durduruldu")
        case .interrupted: Text("Yarıda kaldı")
        }
    }
}
