import Foundation
import LekasKit
import Observation

/// Something the app could not do, in the owner's words, with the technical detail behind it.
struct ChatProblem: Equatable {
    let title: LocalizedStringResource
    let detail: String
}

/// The chat on screen: the turns the feed commits, the run list of the sidebar, and the owner's commands.
@MainActor
@Observable
final class ChatModel {
    private(set) var turns: [Turn] = []
    private(set) var runs: [RunSummary] = []
    private(set) var problem: ChatProblem?
    @ObservationIgnored private var client: DaemonClient?
    @ObservationIgnored private var feed: ChatFeed?
    @ObservationIgnored private var follows: [String: Task<Void, Never>] = [:]

    /// How many runs the sidebar lists.
    static let historyLength = 20

    /// Drops what is shown and reads the chat again from the daemon at `address`.
    func connect(to address: String) async {
        follows.values.forEach { $0.cancel() }
        (follows, turns, runs, problem) = ([:], [], [], nil)
        guard let base = URL(string: address), ["http", "https"].contains(base.scheme), base.host() != nil else {
            problem = ChatProblem(title: "Mac adresi geçersiz", detail: address)
            return
        }
        let client = DaemonClient(base: base)
        let feed = ChatFeed { [weak self] turns in self?.turns = turns }
        (self.client, self.feed) = (client, feed)
        do {
            runs = try await client.runs(limit: Self.historyLength)
        } catch {
            show(error)
        }
        await feed.startPublishing()
    }

    /// Starts a run for `prompt` and follows it.
    func send(_ prompt: String) async {
        guard let client, let feed else { return }
        problem = nil
        do {
            let runId = try await client.startRun(prompt: prompt, idempotencyKey: UUID())
            await feed.ask(prompt: prompt, runId: runId, startedAt: .now)
            follow(runId, client: client, feed: feed)
            runs = try await client.runs(limit: Self.historyLength)
        } catch {
            show(error)
        }
    }

    private func follow(_ runId: String, client: DaemonClient, feed: ChatFeed) {
        follows[runId] = Task { [weak self] in
            do {
                try await feed.follow(runId, client: client)
                self?.runs = try await client.runs(limit: Self.historyLength)
            } catch is CancellationError {
                return
            } catch {
                self?.show(error)
            }
        }
    }

    private func show(_ error: any Error) {
        let unreachable = (error as? DaemonError).map { $0.status == nil } ?? false
        problem = ChatProblem(
            title: unreachable ? "Mac'e ulaşılamıyor" : "LEKAS isteği yanıtlamadı", detail: String(describing: error))
    }
}
