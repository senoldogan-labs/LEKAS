import LekasKit
import SwiftUI
import os

/// The chat column: the transcript on the solid canvas, the composer under it. With no turns yet, the face and the
/// opening question (components.md, Empty states).
struct ChatScreen: View {
    let model: ChatModel
    /// A run picked in the sidebar: the transcript scrolls to its turn.
    let focus: String?
    /// Kept across restarts (components.md, Composer).
    @AppStorage("composerDraft") private var draft = ""
    @FocusState private var isComposing: Bool
    @Namespace private var glassSpace
    @State private var position = ScrollPosition(edge: .bottom)
    @State private var isFarFromBottom = false
    @State private var sends = 0
    @State private var dictation = Dictation()
    @State private var attachments: [ComposerAttachment] = []
    /// How far the keyboard reaches into the window (0 while it is down); the bar ignores the home indicator's inset.
    @State private var keyboardOverlap: CGFloat = 0
    private static let log = Logger(subsystem: "com.senoldogan.lekas", category: "attachments")

    var body: some View {
        Group {
            if model.hasLoaded, !model.turns.isEmpty {
                Transcript(turns: model.turns, focus: focus, position: $position, isFarFromBottom: $isFarFromBottom)
                    .environment(model)
                #if os(iOS)
                    .scrollDismissesKeyboard(.interactively)
                    .onTapGesture { isComposing = false }
                #endif
            } else {
                empty
            }
        }
        .background(Tokens.bgCanvas)
        .safeAreaBar(edge: .bottom, spacing: 0) { bottomBar }
        .onChange(of: model.editing) { _, text in
            guard let text else { return }
            (draft, isComposing) = (text, true)
            model.takeEditing()
        }
        .alert(
            dictationAlertTitle, isPresented: .constant(dictation.problem != nil),
            actions: { Button("Tamam") { dictation.dismissProblem() } },
            message: { Text(dictationAlertMessage) })
        #if os(iOS)
            .sensoryFeedback(.impact(weight: .light), trigger: sends)
        #endif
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
        #if os(iOS)
            .contentShape(.rect)
            .onTapGesture { isComposing = false }
        #endif
    }

    /// The composer with the jump button above it, in one glass container: on the iPhone the button morphs out of
    /// the composer's glass; on the Mac it fades (tokens.md, Motion).
    private var bottomBar: some View {
        GlassEffectContainer(spacing: 12) {
            // The button is laid out inside the bar, not offset above it: on the iPhone a bar takes touches only
            // within its own frame, so an offset button showed but never received the tap.
            VStack(spacing: 10) {
                if isFarFromBottom {
                    JumpButton(status: runningStatus, action: jumpToLatest)
                        .glassEffectID("jump", in: glassSpace)
                    #if os(macOS)
                        .transition(.opacity)
                    #endif
                }
                Composer(
                    draft: $draft, attachments: $attachments, canAttach: model.acceptsAttachments, attach: attach,
                    retryUpload: retryUpload,
                    isFocused: $isComposing, isRunning: model.activeRunId != nil,
                    isRecording: dictation.isRecording, send: send, stop: { Task { await model.stop() } },
                    dictate: dictate
                )
                .glassEffectID("composer", in: glassSpace)
            }
        }
        #if os(iOS)
            .animation(.smooth, value: isFarFromBottom)
        #else
            .animation(Tokens.house(0.18), value: isFarFromBottom)
        #endif
        .frame(maxWidth: Tokens.Spacing.macColumnMaxWidth)
        .padding(.horizontal, Self.sideInset)
        .padding(.bottom, Self.bottomInset(keyboardOverlap: keyboardOverlap))
        .padding(.top, 8)
        #if os(iOS)
            .onGeometryChange(for: CGFloat.self, of: \.safeAreaInsets.bottom) { keyboardOverlap = $1 }
            .ignoresSafeArea(.container, edges: .bottom)
        #endif
    }

    /// The status of the run in flight; while text streams the capsule says `Yazıyor`.
    private var runningStatus: ChatStatus? {
        guard let turn = model.turns.last(where: { $0.end == nil }) else { return nil }
        return turn.status ?? .thinking
    }

    private func jumpToLatest() {
        withAnimation(Tokens.house(0.35)) { position.scrollTo(edge: .bottom) }
    }

    private func dictate() {
        if dictation.isRecording {
            dictation.stop()
        } else {
            Task { await dictation.start { draft = $0 } }
        }
    }

    private var dictationAlertTitle: LocalizedStringResource {
        switch dictation.problem {
        case .microphoneDenied: "Mikrofon izni yok"
        case .speechDenied: "Konuşma tanıma izni yok"
        case .unavailable: "Türkçe dikte şu an kullanılamıyor"
        case .failed, nil: "Dikte durdu"
        }
    }

    private var dictationAlertMessage: String {
        switch dictation.problem {
        case .microphoneDenied: String(localized: "Ayarlar › Gizlilik › Mikrofon'dan LEKAS'a izin ver.")
        case .speechDenied: String(localized: "Ayarlar › Gizlilik › Konuşma Tanıma'dan LEKAS'a izin ver.")
        case .unavailable: String(localized: "Konuşma tanıma bu cihazda ya da şu an hazır değil.")
        case .failed(let detail): detail
        case nil: ""
        }
    }

    private func send() {
        if dictation.isRecording { dictation.stop() }
        let prompt = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        // Return on the Mac reaches here even while send is off: the same rule as the button.
        let ids = attachments.compactMap(\.uploadedId)
        guard !prompt.isEmpty, ids.count == attachments.count, ids.isEmpty || model.activeRunId == nil else { return }
        (draft, attachments) = ("", [])
        sends += 1
        position.scrollTo(edge: .bottom)
        Task { await model.send(prompt, attachmentIds: ids) }
    }

    /// Adds a picked file and uploads it at once; its tile shows how that goes.
    private func attach(_ item: ComposerAttachment) {
        attachments.append(item)
        Task { await upload(item) }
    }

    private func retryUpload(_ id: ComposerAttachment.ID) {
        guard let index = attachments.firstIndex(where: { $0.id == id }) else { return }
        attachments[index].upload = .sending
        let item = attachments[index]
        Task { await upload(item) }
    }

    private func upload(_ item: ComposerAttachment) async {
        let result: ComposerAttachment.Upload
        do {
            result = .sent(id: try await model.upload(name: item.name, mime: item.mime, data: item.data).id)
        } catch {
            Self.log.error("upload failed: name=\(item.name, privacy: .public) error=\(String(describing: error), privacy: .public)")
            result = .failed
        }
        // The owner may have removed it meanwhile.
        guard let index = attachments.firstIndex(where: { $0.id == item.id }) else { return }
        attachments[index].upload = result
    }

    #if os(iOS)
        private static let sideInset: CGFloat = 12
        /// 21 above the screen's bottom edge, 8 above the keyboard (components.md, Composer). The bar sits at
        /// `max(21, keyboard + 8)` from the screen's bottom edge: continuous while a swipe drags the keyboard down, so
        /// the composer always rides above it and never slides under it.
        private static func bottomInset(keyboardOverlap: CGFloat) -> CGFloat {
            max(8, 21 - keyboardOverlap)
        }
    #else
        private static let sideInset: CGFloat = 16
        private static func bottomInset(keyboardOverlap: CGFloat) -> CGFloat { 16 }
    #endif
}

/// The turns keyed by run id. It appears once it sits at the bottom (no visible jump when the chat opens), follows the
/// bottom without animation, and stays put once the owner has scrolled up. A plain `VStack`: on macOS 26 a
/// `LazyVStack` scrolled away from a growing bottom turn spins in layout at 100 % CPU and never recovers (reproduced
/// 6 times; gone with `VStack`). The chat holds the last 20 runs, and each turn is equatable.
struct Transcript: View {
    let turns: [Turn]
    let focus: String?
    @Binding var position: ScrollPosition
    /// More than one screen above the bottom: the jump button shows.
    @Binding var isFarFromBottom: Bool
    @State private var isFollowing = true
    @State private var isPlaced = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Tokens.Spacing.betweenTurns) {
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
        .onScrollGeometryChange(for: ScrollFacts.self, of: ScrollFacts.init) { old, new in
            follow(from: old, to: new)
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

    /// Following stops only when the bottom moves away while the content and the visible area keep their heights,
    /// which the owner's own scroll (any input device, a Mac wheel reports no phase) or a picked run does; text
    /// growing, a block re-flowing, the window settling or the composer growing (attachments, more lines) never stops
    /// it. Back within 80 pt of the bottom, it resumes.
    private func follow(from old: ScrollFacts, to new: ScrollFacts) {
        let resized = new.contentHeight != old.contentHeight || new.visibleHeight != old.visibleHeight
        if !resized, new.distanceFromBottom > old.distanceFromBottom + 0.5 {
            isFollowing = false
        }
        if new.distanceFromBottom < 80 {
            (isFollowing, isPlaced) = (true, true)
        }
        let far = new.distanceFromBottom > new.visibleHeight
        if far != isFarFromBottom { isFarFromBottom = far }
        // The size-change anchor alone misses late height corrections (a table measured after it lands).
        if resized, isFollowing { position.scrollTo(edge: .bottom) }
    }
}

/// What following reads from the scroll view.
struct ScrollFacts: Equatable {
    let distanceFromBottom: CGFloat
    let contentHeight: CGFloat
    let visibleHeight: CGFloat

    init(_ geometry: ScrollGeometry) {
        distanceFromBottom = geometry.contentSize.height - geometry.visibleRect.maxY
        contentHeight = geometry.contentSize.height
        visibleHeight = geometry.visibleRect.height
    }
}
