import Foundation
import LekasKit
import os

/// Folds run events into turns off the main thread and hands the main actor at most one snapshot per 50 ms: one
/// commit is one state change on screen (components.md, Streaming). Text deltas wait for the commit, and each commit
/// reveals only a paced share of them (`RevealPacer`): the daemon's chunks come in bursts, the text on screen flows
/// at a steady pace and is never more than about 250 ms behind; after the run ends the rest shows within 150 ms.
actor ChatFeed {
    typealias Sink = @MainActor @Sendable ([Turn]) -> Void

    private var state = ChatState.empty
    private var turns: [Turn] = []
    private var index: [String: Int] = [:]
    private var splitters: [String: AnswerSplitter] = [:]
    /// Text that arrived but is not shown yet, per run.
    private var pending: [String: String] = [:]
    private var arrived: [String: Int] = [:]
    private var pacers: [String: RevealPacer] = [:]
    /// Runs whose `finished` event came while text was still waiting to be shown.
    private var finishing: [String: Finishing] = [:]
    private var dirty: Set<String> = []
    private var publishing = false
    private var publishScheduled = false
    private var lastPublish = ContinuousClock.now
    private let interval = Duration.milliseconds(50)
    private let sink: Sink

    init(sink: @escaping Sink) {
        self.sink = sink
    }

    /// Starts handing snapshots to the main actor, beginning with the whole history folded so far.
    func startPublishing() async {
        publishing = true
        await publish()
    }

    /// Adds the turn of a run the owner started (or an earlier run read back from the daemon).
    func ask(prompt: String, runId: String, startedAt: Date) {
        state = asking(state, prompt: prompt, runId: runId)
        index[runId] = turns.count
        splitters[runId] = AnswerSplitter()
        turns.append(
            Turn(
                id: runId, prompt: prompt, startedAt: startedAt, answer: [], answerText: "", settledBlocks: 0, tools: [],
                status: .thinking, end: nil))
        changed()
    }

    /// The seq to resume `runId` after, or nil when the run has ended.
    func resumePoint(of runId: String) -> Int? {
        guard let message = answer(of: runId), message.outcome == .streaming else { return nil }
        return message.lastSeq
    }

    /// Folds one event of `runId`. A replayed event (at or before the last seq) changes nothing. Returns false when an
    /// event was skipped (a gap): nothing is folded in and the caller reconnects after the last seq.
    func apply(_ numbered: NumberedRunEvent, runId: String) throws -> Bool {
        let before = answer(of: runId)
        switch try applying(state, numbered, runId: runId) {
        case .gap: return false
        case .duplicate: return true
        case .applied(let next): state = next
        }
        guard index[runId] != nil else { return true }
        switch numbered.event {
        case .delta(let text):
            pending[runId, default: ""] += text
            arrived[runId, default: 0] += text.count
        case .finished(let finished):
            finishing[runId] = Finishing(event: finished, streamed: before?.text ?? "", since: .now)
        case .unknown(let kind):
            Self.log.warning(
                "skipped a run event kind this build does not know: run=\(runId, privacy: .public) seq=\(numbered.seq) kind=\(kind, privacy: .public)"
            )
        default:
            break
        }
        dirty.insert(runId)
        changed()
        return true
    }

    private func answer(of runId: String) -> ChatMessage? {
        state.messages.last { $0.id == runId && $0.role == .lekas }
    }

    /// Shows the paced share of `runId`'s waiting text; `seconds` since the last commit.
    private func reveal(_ runId: String, after seconds: Double) {
        var pacer = pacers[runId] ?? RevealPacer(maxLag: 0.25, finishWithin: 0.15)
        pacer.arrived(arrived.removeValue(forKey: runId) ?? 0, over: seconds)
        pacers[runId] = pacer
        guard let text = pending[runId], !text.isEmpty else { return }
        let finishedFor = finishing[runId].map { ContinuousClock.now - $0.since }.map(Self.seconds)
        let count = pacer.release(backlog: text.count, after: seconds, finishedFor: finishedFor)
        let shown = text.prefix(count)
        pending[runId] = String(text.dropFirst(count))
        splitters[runId, default: AnswerSplitter()].feed(String(shown))
    }

    /// Ends a finished run once its text is all shown. The daemon's final answer wins over the stream; it is split
    /// again only when the two differ.
    private func finish(_ runId: String, position: Int) {
        guard let done = finishing[runId], pending[runId]?.isEmpty ?? true else { return }
        if done.event.ok, !done.event.answer.isEmpty, done.event.answer != done.streamed {
            var fresh = AnswerSplitter()
            fresh.feed(done.event.answer)
            splitters[runId] = fresh
        }
        turns[position].end = .of(done.event, startedAt: turns[position].startedAt, now: .now)
        (finishing[runId], pending[runId], pacers[runId]) = (nil, nil, nil)
    }

    /// Brings the changed turns up to date: their text is revealed and split, chips and status copied over.
    private func materialize(after seconds: Double) {
        for runId in dirty {
            guard let position = index[runId] else { continue }
            reveal(runId, after: seconds)
            finish(runId, position: position)
            let split = splitters[runId] ?? AnswerSplitter()
            var turn = turns[position]
            turn.answer = split.blocks
            turn.settledBlocks = turn.end == nil ? split.settledCount : split.blocks.count
            turn.tools = answer(of: runId)?.tools ?? []
            turn.answerText = answer(of: runId)?.text ?? ""
            let status = state.activeRunId == runId ? state.status : nil
            turn.status = turn.end != nil ? nil : finishing[runId] != nil ? .writing : status
            turns[position] = turn
        }
        // Runs with text still to show stay dirty, so the next commit carries on revealing it.
        dirty = Set(dirty.filter { !(pending[$0]?.isEmpty ?? true) || finishing[$0] != nil })
    }

    private static func seconds(_ duration: Duration) -> Double {
        Double(duration.components.seconds) + Double(duration.components.attoseconds) / 1e18
    }

    private func changed() {
        guard publishing, !publishScheduled else { return }
        publishScheduled = true
        let wait = interval - (ContinuousClock.now - lastPublish)
        Task {
            if wait > .zero {
                do { try await Task.sleep(for: wait) } catch { return }
            }
            await publish()
        }
    }

    private func publish() async {
        // Paced as if commits were on time: after a quiet spell, the first chunk must not show all at once.
        let seconds = min(Self.seconds(ContinuousClock.now - lastPublish), 2 * Self.seconds(interval))
        materialize(after: seconds)
        publishScheduled = false
        lastPublish = .now
        await sink(turns)
        if !dirty.isEmpty { changed() }
    }
}

/// A run that ended while some of its text was still waiting to be shown.
struct Finishing {
    let event: RunFinished
    /// The answer as streamed, to compare with the final one.
    let streamed: String
    let since: ContinuousClock.Instant
}

extension ChatFeed {
    /// Follows `runId` until it ends: resumes after the last seq whenever the stream breaks, waiting a full-jitter
    /// backoff (0.5 s doubling to 30 s) between tries. Throws only what retrying cannot fix (a 4xx, a bad frame).
    /// The connection owner of docs/connectivity.md (path monitor, foreground, 401) replaces this loop later.
    func follow(_ runId: String, client: DaemonClient) async throws {
        var failures = 0
        while let after = resumePoint(of: runId) {
            do {
                for try await numbered in client.events(runId: runId, after: after) {
                    guard try apply(numbered, runId: runId) else {
                        Self.log.warning("run stream skipped an event: run=\(runId, privacy: .public) after=\(after)")
                        break
                    }
                    failures = 0
                }
                guard resumePoint(of: runId) != nil else { return }
                Self.log.warning("run stream ended early: run=\(runId, privacy: .public) after=\(after)")
            } catch let error as DaemonError where error.isTransient {
                Self.log.warning("run stream failed: run=\(runId, privacy: .public) error=\(error.description, privacy: .public)")
            } catch let error as URLError where error.code != .cancelled {
                Self.log.warning("run stream broke: run=\(runId, privacy: .public) code=\(error.code.rawValue)")
            }
            let ceiling = min(30, 0.5 * pow(2, Double(min(failures, 6))))
            failures += 1
            try await Task.sleep(for: .seconds(Double.random(in: 0...ceiling)))
        }
    }

    static let log = Logger(subsystem: "com.senoldogan.lekas", category: "feed")
}
