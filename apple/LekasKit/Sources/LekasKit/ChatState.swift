/// The one-line status beside LEKAS's face. The app turns each case into a Turkish string from its catalog;
/// `working` carries the daemon's own Turkish text.
public enum ChatStatus: Equatable, Sendable {
    /// Asked, or a tool came back: the model is thinking.
    case thinking
    /// Answer text is streaming in.
    case writing
    /// A tool is running: the daemon's status line ("Sayfa açılıyor") and its target ("duunitori.fi"), if any.
    case working(String, target: String?)
    /// The plan's usage limit was hit; the run resumes at `resetsAt` (Unix seconds) when known.
    case waitingForLimit(resetsAt: Int?)
    /// The owner is driving the agent's browser ("Sen kullanıyorsun"); the agent waits.
    case heldByOwner
}

/// A tool call shown as a chip under LEKAS's answer.
public struct ToolChip: Equatable, Sendable, Identifiable {
    public enum Progress: Equatable, Sendable {
        case running, succeeded, failed
    }

    public let id: String
    public let tool: String
    public let summary: String
    public var progress: Progress
}

/// Who wrote a message.
public enum ChatRole: Equatable, Sendable {
    case owner, lekas
}

/// Where LEKAS's answer stands.
public enum ChatOutcome: Equatable, Sendable {
    case streaming
    case answered(costUsd: Double?)
    case failed(reason: String)
}

/// One message of the chat. LEKAS's answer to a run has the run id as its id.
public struct ChatMessage: Equatable, Sendable, Identifiable {
    public let id: String
    public let role: ChatRole
    public var text: String
    public var tools: [ToolChip]
    public var outcome: ChatOutcome
    /// The last run event folded into this answer: the follower resumes with `?after=lastSeq`.
    public var lastSeq: Int
}

/// The whole chat: messages, the status line of the run in flight, and which run that is.
public struct ChatState: Equatable, Sendable {
    public var messages: [ChatMessage]
    public var status: ChatStatus?
    public var activeRunId: String?

    public static let empty = ChatState(messages: [], status: nil, activeRunId: nil)
}

/// A run event for a run the chat never asked about.
public struct UnknownRunError: Error, Equatable, CustomStringConvertible {
    public let runId: String
    public let seq: Int

    public var description: String { "run event \(seq) for run \(runId), which this chat did not start" }
}

/// The chat after the owner asked `prompt` and the daemon started `runId` for it.
public func asking(_ state: ChatState, prompt: String, runId: String) -> ChatState {
    var next = state
    next.messages.append(
        ChatMessage(id: "\(runId)/ask", role: .owner, text: prompt, tools: [], outcome: .answered(costUsd: nil), lastSeq: -1))
    next.messages.append(ChatMessage(id: runId, role: .lekas, text: "", tools: [], outcome: .streaming, lastSeq: -1))
    next.status = .thinking
    next.activeRunId = runId
    return next
}

/// What the chat did with one event of a run.
public enum EventOutcome: Equatable, Sendable {
    /// The event was next in line: the chat after it.
    case applied(ChatState)
    /// The event is at or before the answer's `lastSeq`, a replay: nothing changed.
    case duplicate
    /// Events were skipped: the answer wants `expected` (its `lastSeq + 1`) and got `actual`. Nothing changed; the
    /// connection resumes the run with `?after=lastSeq` instead of folding the later event in.
    case gap(expected: Int, actual: Int)
}

/// The chat after one event of `runId`. Only the event right after the answer's `lastSeq` is folded in: an older
/// one is a `duplicate`, a later one is a `gap`, and neither changes the chat.
public func applying(_ state: ChatState, _ numbered: NumberedRunEvent, runId: String) throws -> EventOutcome {
    guard let index = state.messages.lastIndex(where: { $0.id == runId && $0.role == .lekas }) else {
        throw UnknownRunError(runId: runId, seq: numbered.seq)
    }
    let expected = state.messages[index].lastSeq + 1
    if numbered.seq < expected {
        return .duplicate
    }
    if numbered.seq > expected {
        return .gap(expected: expected, actual: numbered.seq)
    }
    var next = state
    next.messages[index] = answer(state.messages[index], after: numbered.event)
    next.messages[index].lastSeq = numbered.seq
    if state.activeRunId == runId {
        next.status = status(after: numbered.event, current: state.status)
        next.activeRunId = isEnd(numbered.event) ? nil : runId
    }
    return .applied(next)
}

/// LEKAS's answer after one event.
func answer(_ message: ChatMessage, after event: RunEvent) -> ChatMessage {
    var next = message
    switch event {
    case .status, .limit, .held, .released, .steered, .steerDropped, .unknown:
        break
    case .delta(let text):
        next.text += text
    case .tool(let toolId, let tool, let summary):
        next.tools.append(ToolChip(id: toolId, tool: tool, summary: summary, progress: .running))
    case .toolDone(let toolId, let ok):
        if let chip = next.tools.lastIndex(where: { $0.id == toolId }) {
            next.tools[chip].progress = ok ? .succeeded : .failed
        }
    case .finished(let finished):
        next = settled(next, finished: finished)
    }
    return next
}

/// The answer once its run ended: the daemon's final answer replaces the stream, and running chips stop.
func settled(_ message: ChatMessage, finished: RunFinished) -> ChatMessage {
    var next = message
    next.tools = message.tools.map { chip in
        var stopped = chip
        if stopped.progress == .running {
            stopped.progress = finished.ok ? .succeeded : .failed
        }
        return stopped
    }
    if finished.ok {
        next.text = finished.answer.isEmpty ? message.text : finished.answer
        next.outcome = .answered(costUsd: finished.costUsd)
    } else {
        next.outcome = .failed(reason: finished.answer)
    }
    return next
}

/// The status line after one event of the active run; nil once the run ended.
func status(after event: RunEvent, current: ChatStatus?) -> ChatStatus? {
    switch event {
    case .status(let text, let target): .working(text, target: target)
    case .delta: .writing
    case .tool: current
    case .toolDone: .thinking
    case .limit(let resetsAt): .waitingForLimit(resetsAt: resetsAt)
    case .held: .heldByOwner
    case .released: .thinking
    case .steered, .steerDropped, .unknown: current
    case .finished: nil
    }
}

func isEnd(_ event: RunEvent) -> Bool {
    if case .finished = event {
        return true
    }
    return false
}
