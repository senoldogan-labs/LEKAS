import Foundation
import LekasKit
import Observation

/// Something the app could not do, in the owner's words, with the technical detail behind it.
struct ChatProblem: Equatable {
    let title: LocalizedStringResource
    let detail: String
}

/// What the app shows from the daemon: the run list of the sidebar, and what went wrong reaching it.
@MainActor
@Observable
final class ChatModel {
    private(set) var runs: [RunSummary] = []
    private(set) var problem: ChatProblem?
    @ObservationIgnored private var client: DaemonClient?

    /// How many runs the sidebar lists.
    static let historyLength = 20

    /// Drops what is shown and reads it again from the daemon at `address`.
    func connect(to address: String) async {
        (runs, problem) = ([], nil)
        guard let base = URL(string: address), ["http", "https"].contains(base.scheme), base.host() != nil else {
            problem = ChatProblem(title: "Mac adresi geçersiz", detail: address)
            return
        }
        let client = DaemonClient(base: base)
        self.client = client
        do {
            runs = try await client.runs(limit: Self.historyLength)
        } catch {
            show(error)
        }
    }

    private func show(_ error: any Error) {
        let unreachable = (error as? DaemonError).map { $0.status == nil } ?? false
        problem = ChatProblem(
            title: unreachable ? "Mac'e ulaşılamıyor" : "LEKAS isteği yanıtlamadı", detail: String(describing: error))
    }
}
