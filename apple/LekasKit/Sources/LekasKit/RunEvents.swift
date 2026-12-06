import Foundation

/// The end of a run: its answer, whether it succeeded, and what it cost (`FinishedEvent` in src/lekas/core/runs.py).
public struct RunFinished: Equatable, Sendable, Decodable {
    public let ok: Bool
    public let answer: String
    public let turns: Int
    public let durationMs: Int
    public let costUsd: Double?
    public let sessionId: String

    public init(ok: Bool, answer: String, turns: Int, durationMs: Int, costUsd: Double?, sessionId: String) {
        self.ok = ok
        self.answer = answer
        self.turns = turns
        self.durationMs = durationMs
        self.costUsd = costUsd
        self.sessionId = sessionId
    }

    enum CodingKeys: String, CodingKey {
        case ok, answer, turns
        case durationMs = "duration_ms"
        case costUsd = "cost_usd"
        case sessionId = "session_id"
    }
}

/// What a run tells the owner while it works; one case per event kind of src/lekas/core/runs.py.
public enum RunEvent: Equatable, Sendable, Decodable {
    /// The daemon's one-line Turkish status ("Web'de arıyor").
    case status(text: String)
    /// A piece of the answer as it is written.
    case delta(text: String)
    /// A tool call started, with a short view of its input.
    case tool(toolId: String, tool: String, summary: String)
    /// A tool call came back.
    case toolDone(toolId: String, ok: Bool)
    /// The plan's usage limit was hit; work resumes at `resetsAt` (Unix seconds) when known.
    case limit(resetsAt: Int?)
    /// The run ended.
    case finished(RunFinished)

    enum CodingKeys: String, CodingKey {
        case kind, text, tool, summary, ok
        case toolId = "tool_id"
        case resetsAt = "resets_at"
    }

    public init(from decoder: any Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        let kind = try fields.decode(String.self, forKey: .kind)
        switch kind {
        case "status": self = .status(text: try fields.decode(String.self, forKey: .text))
        case "delta": self = .delta(text: try fields.decode(String.self, forKey: .text))
        case "tool":
            self = .tool(
                toolId: try fields.decode(String.self, forKey: .toolId),
                tool: try fields.decode(String.self, forKey: .tool),
                summary: try fields.decode(String.self, forKey: .summary))
        case "tool_done":
            self = .toolDone(toolId: try fields.decode(String.self, forKey: .toolId), ok: try fields.decode(Bool.self, forKey: .ok))
        case "limit": self = .limit(resetsAt: try fields.decodeIfPresent(Int.self, forKey: .resetsAt))
        case "finished": self = .finished(try RunFinished(from: decoder))
        default:
            throw DecodingError.dataCorruptedError(
                forKey: .kind, in: fields, debugDescription: "unknown run event kind \(kind)")
        }
    }
}

/// A run event with its place in the run (0, 1, 2, ...), so a follower can resume with `?after=seq`.
public struct NumberedRunEvent: Equatable, Sendable {
    public let seq: Int
    public let event: RunEvent

    public init(seq: Int, event: RunEvent) {
        self.seq = seq
        self.event = event
    }
}

/// A server-sent event that is not a well-formed run event.
public struct RunEventFrameError: Error, Equatable, CustomStringConvertible {
    public let reason: String
    public let frame: ServerSentEvent

    public var description: String {
        "bad run event frame (\(reason)): id=\(frame.id ?? "none") event=\(frame.event) data=\(frame.data)"
    }
}

/// Reads one SSE frame of `GET /runs/{id}/events`: `id` is the seq, `data` the event as JSON.
public func numberedRunEvent(from frame: ServerSentEvent) throws -> NumberedRunEvent {
    guard let id = frame.id, let seq = Int(id) else {
        throw RunEventFrameError(reason: "the id is not a sequence number", frame: frame)
    }
    let event: RunEvent
    do {
        event = try JSONDecoder().decode(RunEvent.self, from: Data(frame.data.utf8))
    } catch {
        throw RunEventFrameError(reason: "\(error)", frame: frame)
    }
    return NumberedRunEvent(seq: seq, event: event)
}

/// The state of a run in the list of runs.
public enum RunState: String, Equatable, Sendable, Decodable {
    case running, done, failed
}

/// One run in `GET /runs` and `GET /runs/{id}`.
public struct RunSummary: Equatable, Sendable, Decodable {
    public let runId: String
    public let prompt: String
    public let startedAt: Double
    public let state: RunState

    enum CodingKeys: String, CodingKey {
        case prompt, state
        case runId = "run_id"
        case startedAt = "started_at"
    }
}

/// The body of `POST /runs`.
public struct StartRun: Equatable, Sendable, Encodable {
    public let prompt: String

    public init(prompt: String) {
        self.prompt = prompt
    }
}

/// The answer of `POST /runs`.
public struct RunStarted: Equatable, Sendable, Decodable {
    public let runId: String

    enum CodingKeys: String, CodingKey {
        case runId = "run_id"
    }
}
