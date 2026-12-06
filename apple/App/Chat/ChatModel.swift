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
    /// False until the history is folded and handed over, so the transcript appears once, already at the bottom.
    private(set) var hasLoaded = false
    /// Whether the daemon takes uploads (`/health` `attachments`); "+" hides while it does not.
    private(set) var acceptsAttachments = false
    /// A message the owner chose to edit (long-press › Düzenle), for the composer to take.
    private(set) var editing: String?
    @ObservationIgnored private var client: DaemonClient?
    @ObservationIgnored private var feed: ChatFeed?
    @ObservationIgnored private var follows: [String: Task<Void, Never>] = [:]

    /// How many earlier runs the chat shows and the sidebar lists.
    static let historyLength = 20

    /// The run in flight, if any.
    var activeRunId: String? { turns.last(where: { $0.end == nil })?.id }

    /// Drops what is shown and reads the chat again from the daemon at `address`.
    func connect(to address: String) async {
        follows.values.forEach { $0.cancel() }
        (follows, turns, runs, problem, hasLoaded, acceptsAttachments) = ([:], [], [], nil, false, false)
        defer { hasLoaded = true }
        guard !address.isEmpty else {
            problem = ChatProblem(title: "Ayarlar'dan Mac adresini gir", detail: "Ayarlar → Mac adresi")
            return
        }
        guard let base = URL(string: address), ["http", "https"].contains(base.scheme), base.host() != nil else {
            problem = ChatProblem(title: "Mac adresi geçersiz", detail: address)
            return
        }
        let client = DaemonClient(base: base)
        let feed = ChatFeed { [weak self] turns in self?.turns = turns }
        (self.client, self.feed) = (client, feed)
        do {
            acceptsAttachments = try await client.health().acceptsAttachments
            let recent = try await client.runs(limit: Self.historyLength)
            runs = recent
            try await readHistory(recent.reversed(), client: client, feed: feed)
        } catch {
            show(error)
        }
        await feed.startPublishing()
    }

    /// Uploads a picked file; its chip shows the failure, so the error goes to the caller.
    func upload(name: String, mime: String, data: Data) async throws -> UploadedAttachment {
        guard let client else { throw DaemonError(request: "POST /attachments", status: nil, body: "no daemon address") }
        return try await client.upload(name: name, mime: mime, data: data)
    }

    /// Starts a run for `prompt` with the uploads `attachmentIds` and follows it.
    func send(_ prompt: String, attachmentIds: [String]) async {
        guard let client, let feed else { return }
        problem = nil
        do {
            let runId = try await client.startRun(prompt: prompt, attachmentIds: attachmentIds, idempotencyKey: UUID())
            await feed.ask(prompt: prompt, runId: runId, startedAt: .now)
            follow(runId, client: client, feed: feed)
            runs = try await client.runs(limit: Self.historyLength)
        } catch {
            show(error)
        }
    }

    /// Hands `text` to the composer.
    func edit(_ text: String) {
        editing = text
    }

    func takeEditing() {
        editing = nil
    }

    /// Stops the run in flight; its `finished` event arrives on the stream.
    func stop() async {
        guard let client, let runId = activeRunId else { return }
        do {
            try await client.stopRun(runId)
        } catch {
            show(error)
        }
    }

    /// Ended runs are read whole before the chat appears; running ones are followed in the background.
    private func readHistory(_ history: [RunSummary], client: DaemonClient, feed: ChatFeed) async throws {
        for run in history {
            await feed.ask(prompt: run.prompt, runId: run.runId, startedAt: Date(timeIntervalSince1970: run.startedAt))
        }
        try await withThrowingTaskGroup(of: Void.self) { group in
            for run in history where run.state != .running {
                group.addTask { try await feed.follow(run.runId, client: client) }
            }
            try await group.waitForAll()
        }
        for run in history where run.state == .running {
            follow(run.runId, client: client, feed: feed)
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
