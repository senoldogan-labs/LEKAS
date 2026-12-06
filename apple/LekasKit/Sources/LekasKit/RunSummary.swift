import Foundation

/// Where a run stands (`RunState` in src/lekas/core/runs.py).
public enum RunState: String, Equatable, Sendable, Decodable {
    case running, done, failed, stopped, interrupted
}

/// One run in the list of runs (`RunSummary` in src/lekas/core/runs.py, `GET /runs`).
public struct RunSummary: Equatable, Sendable, Decodable, Identifiable {
    public let runId: String
    public let prompt: String
    /// Unix seconds.
    public let startedAt: Double
    public let state: RunState

    public var id: String { runId }

    public init(runId: String, prompt: String, startedAt: Double, state: RunState) {
        self.runId = runId
        self.prompt = prompt
        self.startedAt = startedAt
        self.state = state
    }

    enum CodingKeys: String, CodingKey {
        case prompt, state
        case runId = "run_id"
        case startedAt = "started_at"
    }
}

/// The body of `GET /runs`, newest first as the daemon sends it.
public func runSummaries(from body: Data) throws -> [RunSummary] {
    try JSONDecoder().decode([RunSummary].self, from: body)
}

/// The body of `POST /runs` (201): the id of the run that started.
public func startedRunId(from body: Data) throws -> String {
    try JSONDecoder().decode(RunStarted.self, from: body).runId
}

struct RunStarted: Decodable {
    let runId: String

    enum CodingKeys: String, CodingKey {
        case runId = "run_id"
    }
}
