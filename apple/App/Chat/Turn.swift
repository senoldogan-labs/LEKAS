import Foundation
import LekasKit

/// One exchange as the transcript draws it: the owner's prompt, then LEKAS's chips, answer and status or end line.
/// Values are immutable snapshots; the transcript redraws a turn only when its snapshot changes.
struct Turn: Identifiable, Equatable, Sendable {
    /// The run id.
    let id: String
    let prompt: String
    let startedAt: Date
    var answer: [AnswerBlock]
    /// The answer as Markdown, for Kopyala.
    var answerText: String
    /// `answer[..<settledBlocks]` can never change again.
    var settledBlocks: Int
    var tools: [ToolChip]
    /// The live status while the run works; nil once it ended.
    var status: ChatStatus?
    /// How the run ended; nil while it works.
    var end: TurnEnd?
}

/// How a run ended, for the finished line (`Tamamlandı · 3 adım · 0:42`).
enum TurnEnd: Equatable, Sendable {
    case done(seconds: Int)
    case failed(reason: String, seconds: Int)
    case stopped(seconds: Int)
}

extension TurnEnd {
    /// The end of a run from its `finished` event. The daemon marks a stop and an interruption only by their answer
    /// text (src/lekas/core/runs.py), and gives them no duration: the app's own clock fills it in.
    static func of(_ finished: RunFinished, startedAt: Date, now: Date) -> TurnEnd {
        let measured = finished.durationMs > 0 ? finished.durationMs / 1000 : Int(now.timeIntervalSince(startedAt))
        let seconds = max(0, measured)
        if finished.ok { return .done(seconds: seconds) }
        if finished.answer == "Durduruldu" { return .stopped(seconds: seconds) }
        return .failed(reason: finished.answer, seconds: seconds)
    }
}
