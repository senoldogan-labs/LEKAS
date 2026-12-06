/// What a merge did: took the new position, or found it at or below the cursor and changed nothing.
public enum CursorMerge: Equatable, Sendable {
    case fresh, duplicate
}

/// A run event that skips a seq. The daemon's seqs have no gaps, so events were lost: resume from the cursor.
public struct CursorGapError: Error, Equatable, CustomStringConvertible {
    public let runId: String
    public let expected: Int
    public let got: Int

    public var description: String { "run \(runId): event \(got) arrived but \(expected) was next; resume from the cursor" }
}

/// How far the client has read: the last seq of each run and the last revision of the run list.
/// Persist it with the outbox; after a reconnect it says where to resume.
public struct SyncCursors: Equatable, Sendable, Codable {
    public private(set) var seqs: [String: Int] = [:]
    public private(set) var revision: Int?

    public init() {}

    public func seq(of runId: String) -> Int? { seqs[runId] }

    /// Takes event `seq` of a run. At or below the cursor it is a replay and nothing changes. Seqs start at 0.
    @discardableResult
    public mutating func merge(seq: Int, of runId: String) throws -> CursorMerge {
        let last = seqs[runId] ?? -1
        if seq <= last {
            return .duplicate
        }
        guard seq == last + 1 else {
            throw CursorGapError(runId: runId, expected: last + 1, got: seq)
        }
        seqs[runId] = seq
        return .fresh
    }

    /// Takes a run list revision. The change feed sends the latest summary per run, so revisions may skip.
    @discardableResult
    public mutating func merge(revision next: Int) -> CursorMerge {
        if let current = revision, next <= current {
            return .duplicate
        }
        revision = next
        return .fresh
    }

    /// The run is deleted or closed for good.
    public mutating func forget(runId: String) { seqs[runId] = nil }
}

/// One request of the catch-up after a reconnect. The transport maps each to its request.
public enum ResumeStep: Equatable, Sendable {
    /// `GET /changes?after=`; nil asks for everything.
    case changes(after: Int?)
    /// `GET /runs/{id}/events?after=`; nil asks from the first event.
    case runEvents(runId: String, after: Int?)
    /// Send the waiting messages of the outbox, oldest first.
    case sendOutbox
}

/// The catch-up in the order of docs/connectivity.md: the changes, each open run's events, then the outbox.
public func resumeSteps(cursors: SyncCursors, openRuns: [String], outbox: Outbox) -> [ResumeStep] {
    var seen = Set<String>()
    let runs = openRuns.filter { seen.insert($0).inserted }
    var steps: [ResumeStep] = [.changes(after: cursors.revision)]
    steps += runs.map { .runEvents(runId: $0, after: cursors.seq(of: $0)) }
    if outbox.hasWaiting {
        steps.append(.sendOutbox)
    }
    return steps
}
