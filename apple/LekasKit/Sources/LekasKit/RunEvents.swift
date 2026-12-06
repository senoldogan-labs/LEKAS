import Foundation

/// The end of a run: its answer, whether it succeeded, and what it cost (`FinishedEvent` in src/lekas/core/runs.py).
public struct RunFinished: Equatable, Sendable, Decodable {
    public let ok: Bool
    public let answer: String
    public let turns: Int
    public let durationMs: Int
    public let costUsd: Double?
    public let sessionId: String

    enum CodingKeys: String, CodingKey {
        case ok, answer, turns
        case durationMs = "duration_ms"
        case costUsd = "cost_usd"
        case sessionId = "session_id"
    }
}

/// What a run tells the owner while it works; one case per event kind of src/lekas/core/runs.py.
public enum RunEvent: Equatable, Sendable, Decodable {
    /// The daemon's one-line Turkish status ("Sayfa açılıyor") and, when known, what it acts on: a host or an
    /// app name ("duunitori.fi", "Takvim"), never a full URL.
    case status(text: String, target: String?)
    /// A piece of the answer as it is written.
    case delta(text: String)
    /// A tool call started, with a short view of its input.
    case tool(toolId: String, tool: String, summary: String)
    /// A tool call came back.
    case toolDone(toolId: String, ok: Bool)
    /// The plan's usage limit was hit; work resumes at `resetsAt` (Unix seconds) when known.
    case limit(resetsAt: Int?)
    /// The owner took the agent's browser over by touch; the agent waits.
    case held
    /// The owner gave the browser back and the agent carries on.
    case released
    /// The run ended.
    /// The engine took in a message the owner sent while the run worked (`POST /runs/{id}/messages`).
    case steered(text: String)
    /// A message the owner sent that the run ended before taking in.
    case steerDropped(text: String)
    case finished(RunFinished)
    /// A kind this build does not know yet (the daemon is newer). It keeps its place in the run, so the seq still
    /// advances and a follower never stalls on it, and changes nothing else; the app logs it.
    case unknown(kind: String)

    enum CodingKeys: String, CodingKey {
        case kind, text, target, tool, summary, ok
        case toolId = "tool_id"
        case resetsAt = "resets_at"
    }

    public init(from decoder: any Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        let kind = try fields.decode(String.self, forKey: .kind)
        switch kind {
        case "status":
            self = .status(
                text: try fields.decode(String.self, forKey: .text),
                target: try fields.decodeIfPresent(String.self, forKey: .target))
        case "delta": self = .delta(text: try fields.decode(String.self, forKey: .text))
        case "tool":
            self = .tool(
                toolId: try fields.decode(String.self, forKey: .toolId),
                tool: try fields.decode(String.self, forKey: .tool),
                summary: try fields.decode(String.self, forKey: .summary))
        case "tool_done":
            self = .toolDone(toolId: try fields.decode(String.self, forKey: .toolId), ok: try fields.decode(Bool.self, forKey: .ok))
        case "limit": self = .limit(resetsAt: try fields.decodeIfPresent(Int.self, forKey: .resetsAt))
        case "held": self = .held
        case "released": self = .released
        case "steered": self = .steered(text: try fields.decode(String.self, forKey: .text))
        case "steer_dropped": self = .steerDropped(text: try fields.decode(String.self, forKey: .text))
        case "finished": self = .finished(try RunFinished(from: decoder))
        default: self = .unknown(kind: kind)
        }
    }
}

/// A run event with its place in the run (0, 1, 2, ...), so a follower can resume with `?after=seq`.
public struct NumberedRunEvent: Equatable, Sendable {
    public let seq: Int
    public let event: RunEvent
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
