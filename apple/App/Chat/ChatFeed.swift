import Foundation
import LekasKit
import os

/// Folds run events into turns off the main thread and hands the main actor at most one snapshot per 50 ms: one
/// commit is one state change on screen (components.md, Streaming). Text deltas wait for the commit and are split
/// into blocks then, so the open tail of an answer is re-parsed 20 times a second at most, not once per token.
actor ChatFeed {
    typealias Sink = @MainActor @Sendable ([Turn]) -> Void

    private var state = ChatState.empty
    private var turns: [Turn] = []
    private var index: [String: Int] = [:]
    private var splitters: [String: AnswerSplitter] = [:]
    /// Text that arrived since the last commit, per run.
    private var pending: [String: String] = [:]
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
                id: runId, prompt: prompt, startedAt: startedAt, answer: [], settledBlocks: 0, tools: [],
                status: .thinking, end: nil))
        changed()
    }

    /// The seq to resume `runId` after, or nil when the run has ended.
    func resumePoint(of runId: String) -> Int? {
        guard let message = answer(of: runId), message.outcome == .streaming else { return nil }
        return message.lastSeq
    }

    /// Folds one event of `runId`. A replayed event (at or before the last seq) changes nothing.
    func apply(_ numbered: NumberedRunEvent, runId: String) throws {
        let before = answer(of: runId)
        state = try applying(state, numbered, runId: runId)
        guard numbered.seq > before?.lastSeq ?? -1, let position = index[runId] else { return }
        switch numbered.event {
        case .delta(let text):
            pending[runId, default: ""] += text
        case .finished(let finished):
            flushText(of: runId)
            // The daemon's final answer wins over the stream; it is split again only when the two differ.
            if finished.ok, !finished.answer.isEmpty, finished.answer != before?.text {
                var fresh = AnswerSplitter()
                fresh.feed(finished.answer)
                splitters[runId] = fresh
            }
            turns[position].end = .of(finished, startedAt: turns[position].startedAt, now: .now)
        default:
            break
        }
        dirty.insert(runId)
        changed()
    }

    private func answer(of runId: String) -> ChatMessage? {
        state.messages.last { $0.id == runId && $0.role == .lekas }
    }

    private func flushText(of runId: String) {
        guard let text = pending.removeValue(forKey: runId) else { return }
        splitters[runId, default: AnswerSplitter()].feed(text)
    }

    /// Brings the changed turns up to date: their text is split, chips and status copied from the chat state.
    private func materialize() {
        for runId in dirty {
            guard let position = index[runId] else { continue }
            flushText(of: runId)
            let settled = splitters[runId] ?? AnswerSplitter()
            var turn = turns[position]
            turn.answer = settled.blocks
            turn.settledBlocks = turn.end == nil ? settled.settledCount : settled.blocks.count
            turn.tools = answer(of: runId)?.tools ?? []
            turn.status = turn.end == nil && state.activeRunId == runId ? state.status : nil
            turns[position] = turn
        }
        dirty = []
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
        materialize()
        publishScheduled = false
        lastPublish = .now
        await sink(turns)
    }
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
                    try apply(numbered, runId: runId)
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
