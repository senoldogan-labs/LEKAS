import LekasKit
import SwiftUI

/// The chat column: the transcript on the solid canvas, the composer under it. With no turns yet, the face and the
/// opening question (components.md, Empty states).
struct ChatScreen: View {
    let model: ChatModel
    /// A run picked in the sidebar: the transcript scrolls to its turn.
    let focus: String?
    @State private var draft = ""

    var body: some View {
        Group {
            if model.hasLoaded, !model.turns.isEmpty {
                Transcript(turns: model.turns, focus: focus)
            } else {
                empty
            }
        }
        .background(Tokens.bgCanvas)
        .safeAreaInset(edge: .bottom, spacing: 0) { composer }
    }

    private var empty: some View {
        VStack(spacing: 16) {
            Face(pose: .idle, size: 56)
            Text("Ne yapalım?")
                .font(.title3.weight(.semibold))
                .foregroundStyle(Tokens.inkPrimary)
            if let problem = model.problem {
                Label { Text(problem.title) } icon: { Image(systemName: "exclamationmark.triangle.fill") }
                    .font(.footnote)
                    .foregroundStyle(Tokens.signalError)
                    .help(problem.detail)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .opacity(model.hasLoaded ? 1 : 0)
    }

    /// A plain composer until the designed one lands.
    private var composer: some View {
        HStack(alignment: .bottom, spacing: 8) {
            TextField("LEKAS'a yaz", text: $draft, axis: .vertical)
                .textFieldStyle(.plain)
                .lineLimit(1...10)
                .onSubmit(send)
            if model.activeRunId == nil {
                Button("Gönder", systemImage: "arrow.up", action: send).labelStyle(.iconOnly)
            } else {
                Button("Durdur", systemImage: "stop.fill") { Task { await model.stop() } }.labelStyle(.iconOnly)
            }
        }
        .padding(12)
        .background(Tokens.bgRaised, in: .rect(cornerRadius: Tokens.Radius.composer, style: .continuous))
        .padding(16)
        .frame(maxWidth: Tokens.Spacing.macColumnMaxWidth)
    }

    private func send() {
        let prompt = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !prompt.isEmpty else { return }
        draft = ""
        Task { await model.send(prompt) }
    }
}

/// The turns in a lazy stack keyed by run id. It appears once it sits at the bottom (no visible jump when the chat
/// opens), follows the bottom without animation while the owner is within 80 pt of it, and stays put when the owner
/// has scrolled up.
struct Transcript: View {
    let turns: [Turn]
    let focus: String?
    @State private var position = ScrollPosition(edge: .bottom)
    @State private var isFollowing = true
    @State private var isPlaced = false

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: Tokens.Spacing.betweenTurns) {
                ForEach(turns) { TurnView(turn: $0).equatable() }
            }
            .scrollTargetLayout()
            .padding(.horizontal, Tokens.Spacing.textInset)
            .padding(.vertical, 16)
            .frame(maxWidth: Tokens.Spacing.macColumnMaxWidth)
            .frame(maxWidth: .infinity)
        }
        .scrollPosition($position)
        #if os(iOS)
            // `.soft` on top draws its own layer on iOS 27 instead of sampling the content (lead's decision 6).
            .scrollEdgeEffectStyle(.automatic, for: .top)
        #else
            .scrollEdgeEffectStyle(.hard, for: .top)
        #endif
        .scrollEdgeEffectStyle(.soft, for: .bottom)
        .defaultScrollAnchor(.bottom, for: .initialOffset)
        .defaultScrollAnchor(isFollowing ? .bottom : .top, for: .sizeChanges)
        .onScrollGeometryChange(for: Bool.self, of: Self.isNearBottom) { _, near in
            isFollowing = near
            if near { isPlaced = true }
        }
        .opacity(isPlaced ? 1 : 0)
        .task {
            // Fallback when the first layout never reports the bottom (a transcript shorter than the window does).
            do { try await Task.sleep(for: .seconds(1)) } catch { return }
            isPlaced = true
        }
        .onChange(of: focus) { _, runId in
            if let runId { position.scrollTo(id: runId, anchor: .top) }
        }
    }

    private static func isNearBottom(_ geometry: ScrollGeometry) -> Bool {
        geometry.contentSize.height - geometry.visibleRect.maxY < 80
    }
}

/// A turn as plain text until the chat's own views land: the prompt, the answer blocks, the status word.
struct TurnView: View, Equatable {
    let turn: Turn

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(verbatim: turn.prompt)
                .padding(.vertical, 8).padding(.horizontal, 12)
                .background(Tokens.bgRaised, in: .rect(cornerRadius: Tokens.Radius.userBubble, style: .continuous))
                .frame(maxWidth: .infinity, alignment: .trailing)
            ForEach(turn.answer.indices, id: \.self) { index in
                Text(verbatim: plain(turn.answer[index]))
            }
            if turn.end == nil { Text("Çalışıyor").foregroundStyle(Tokens.inkSecondary) }
        }
        .foregroundStyle(Tokens.inkPrimary)
    }

    private func plain(_ block: AnswerBlock) -> String {
        switch block {
        case .paragraph(let text), .heading(_, let text), .code(_, let text, _): text
        case .list(let items): items.map(\.text).joined(separator: "\n")
        case .table(let header, let rows, _): ([header] + rows).map { $0.joined(separator: "  ") }.joined(separator: "\n")
        }
    }
}
