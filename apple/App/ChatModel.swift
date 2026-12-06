import Foundation
import LekasKit
import Observation

/// The chat on screen: LekasKit's pure `ChatState`, driven by the daemon's run events.
@MainActor
@Observable
final class ChatModel {
    private(set) var state = ChatState.empty
    /// The last thing that went wrong talking to the daemon, shown above the composer.
    private(set) var problem: String?

    /// Asks the daemon at `address` to run `prompt` and follows the run until it finishes.
    func send(_ prompt: String, address: String) async {
        problem = nil
        guard let base = URL(string: address), base.scheme != nil else {
            problem = String(localized: "Daemon adresi geçersiz: \(address)")
            return
        }
        let client = DaemonClient(base: base)
        do {
            let runId = try await client.startRun(prompt: prompt)
            state = asking(state, prompt: prompt, runId: runId)
            try await follow(runId: runId, client: client)
        } catch {
            problem = String(describing: error)
        }
    }

    /// Follows `runId` to its end, reconnecting with `?after=lastSeq` when the stream drops (three tries in a row).
    private func follow(runId: String, client: DaemonClient) async throws {
        var failures = 0
        while state.activeRunId == runId {
            let after = state.messages.last(where: { $0.id == runId })?.lastSeq ?? -1
            var dropped: any Error = DaemonError(
                request: "GET /runs/\(runId)/events", status: 200, body: "the stream ended before the run finished")
            do {
                for try await numbered in client.events(runId: runId, after: after) {
                    state = try applying(state, numbered, runId: runId)
                    failures = 0
                }
            } catch let error as RunEventFrameError {
                throw error
            } catch {
                dropped = error
            }
            guard state.activeRunId == runId else { return }
            failures += 1
            if failures >= 3 {
                throw dropped
            }
            try await Task.sleep(for: .milliseconds(500 << (failures - 1)))
        }
    }
}
