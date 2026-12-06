import LekasKit
import SwiftUI

/// The run's one live line at the end of its turn (components.md, Status line): the face, the status with its
/// target, a shimmer, and the elapsed time after 5 s. Content layer, never glass.
struct StatusLine: View {
    let status: ChatStatus
    let startedAt: Date
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var isOnScreen = true

    var body: some View {
        HStack(spacing: Self.faceGap) {
            Face(pose: Self.isWaiting(status) ? .waiting : .working, size: Self.faceSize)
            ShimmerText(
                text: Self.label(of: status), color: Self.isWaiting(status) ? Tokens.signalWaiting : Tokens.inkSecondary,
                isAnimating: !Self.isWaiting(status) && !reduceMotion && isOnScreen && scenePhase == .active)
            Spacer(minLength: 8)
            TimelineView(.periodic(from: startedAt, by: 1)) { context in
                let seconds = Int(context.date.timeIntervalSince(startedAt))
                if seconds >= 5 {
                    Text(verbatim: Duration.seconds(seconds).formatted(.time(pattern: .minuteSecond)))
                        .font(Typography.meta)
                        .foregroundStyle(Tokens.inkSecondary)
                }
            }
        }
        .onScrollVisibilityChange(threshold: 0.1) { isOnScreen = $0 }
        .accessibilityElement(children: .combine)
    }

    /// Whether the run waits on something outside it (the usage limit, the owner): the face waits, no shimmer.
    static func isWaiting(_ status: ChatStatus) -> Bool {
        switch status {
        case .waitingForLimit, .heldByOwner: true
        case .thinking, .writing, .working: false
        }
    }

    /// The status in the owner's words, with the target the daemon names.
    static func label(of status: ChatStatus) -> Text {
        switch status {
        case .thinking: Text("Düşünüyor")
        case .writing: Text("Yazıyor")
        case .working(let text, let target?): Text(verbatim: "\(text) · \(target)")
        case .working(let text, nil): Text(verbatim: text)
        case .waitingForLimit(let resetsAt?):
            Text("Kullanım sınırı doldu · \(Date(timeIntervalSince1970: TimeInterval(resetsAt)), style: .time)'de sürer")
        case .waitingForLimit(nil): Text("Kullanım sınırı doldu")
        case .heldByOwner: Text("Tarayıcı sende")
        }
    }

    #if os(iOS)
        private static let faceSize: CGFloat = 20
        private static let faceGap: CGFloat = 8
    #else
        private static let faceSize: CGFloat = 16
        private static let faceGap: CGFloat = 6
    #endif
}

/// The status text with a band of `ink.primary` sweeping over it: 1.35 s sweep, 1.45 s rest, at most 30 frames a
/// second and none at all during the rest or while paused (decision 3).
struct ShimmerText: View {
    let text: Text
    let color: Color
    let isAnimating: Bool
    @State private var start = Date.now

    var body: some View {
        TimelineView(ShimmerSchedule(start: start, isPaused: !isAnimating)) { context in
            let base = text.font(Typography.statusLine).foregroundStyle(color).lineLimit(1)
            if let progress = ShimmerSchedule.sweep(at: context.date, start: start), isAnimating {
                base.overlay {
                    base.foregroundStyle(Tokens.inkPrimary).mask {
                        LinearGradient(
                            colors: [.clear, .black, .clear],
                            startPoint: UnitPoint(x: progress * 1.3 - 0.3, y: 0.5),
                            endPoint: UnitPoint(x: progress * 1.3, y: 0.5))
                    }
                }
            } else {
                base
            }
        }
    }
}

/// Frame dates for the shimmer: every 1/30 s during a sweep, then nothing until the next sweep starts.
struct ShimmerSchedule: TimelineSchedule {
    static let sweepSeconds = 1.35
    static let cycleSeconds = 1.35 + 1.45
    let start: Date
    let isPaused: Bool

    /// How far the band has swept (0...1) at `date`, or nil during the rest.
    static func sweep(at date: Date, start: Date) -> Double? {
        let phase = date.timeIntervalSince(start).truncatingRemainder(dividingBy: cycleSeconds)
        return phase < sweepSeconds ? max(0, phase) / sweepSeconds : nil
    }

    func entries(from startDate: Date, mode: TimelineScheduleMode) -> AnyIterator<Date> {
        var next: Date? = startDate
        let paused = isPaused || mode == .lowFrequency
        return AnyIterator {
            guard let current = next else { return nil }
            if paused {
                next = nil
                return current
            }
            let phase = current.timeIntervalSince(start).truncatingRemainder(dividingBy: Self.cycleSeconds)
            let step = 1.0 / 30
            next = phase + step < Self.sweepSeconds ? current + step : current + (Self.cycleSeconds - phase) + 0.001
            return current
        }
    }
}
