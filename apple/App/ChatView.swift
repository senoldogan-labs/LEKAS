import LekasKit
import SwiftUI

/// The one chat: LEKAS's face with its live status line, the messages, and the composer.
struct ChatView: View {
    @State private var model = ChatModel()
    @State private var draft = ""
    @State private var sending = false
    @AppStorage("daemonAddress") private var address = "http://127.0.0.1:8765"

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider()
            messages
            if let problem = model.problem {
                Text(problem)
                    .font(.footnote)
                    .foregroundStyle(.red)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(EdgeInsets(top: 8, leading: 16, bottom: 0, trailing: 16))
            }
            composer
        }
        .background(Color.chatBackground)
    }

    private var header: some View {
        HStack(spacing: 10) {
            Face(busy: model.state.status != nil)
            VStack(alignment: .leading, spacing: 1) {
                Text(verbatim: "LEKAS").font(.headline)
                StatusLine(status: model.state.status)
            }
            Spacer()
        }
        .padding(EdgeInsets(top: 10, leading: 16, bottom: 10, trailing: 16))
    }

    private var messages: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 14) {
                ForEach(model.state.messages) { message in
                    MessageRow(message: message)
                }
            }
            .padding(16)
        }
        .defaultScrollAnchor(.bottom)
    }

    private var composer: some View {
        HStack(alignment: .bottom, spacing: 8) {
            TextField("LEKAS'a yaz", text: $draft, axis: .vertical)
                .textFieldStyle(.plain)
                .lineLimit(1...6)
                .padding(10)
                .background(Color.composerFill, in: RoundedRectangle(cornerRadius: 8))
                .onSubmit(send)
            Button("Gönder", action: send)
                .buttonStyle(.borderedProminent)
                .buttonBorderShape(.roundedRectangle(radius: 8))
                .disabled(sending || draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }
        .padding(12)
    }

    private func send() {
        let prompt = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !prompt.isEmpty, !sending else { return }
        draft = ""
        sending = true
        Task {
            await model.send(prompt, address: address)
            sending = false
        }
    }
}

/// LEKAS's face: a plain mark that breathes while a run works.
struct Face: View {
    let busy: Bool

    var body: some View {
        Circle()
            .fill(Color.primary)
            .frame(width: 28, height: 28)
            .overlay(Circle().fill(Color.chatBackground).frame(width: 10, height: 10))
            .opacity(busy ? 0.75 : 1)
            .accessibilityHidden(true)
    }
}

/// The one-line status: the daemon's own Turkish text, or a catalog string for the app's own states.
struct StatusLine: View {
    let status: ChatStatus?

    var body: some View {
        Group {
            switch status {
            case nil: Text("Hazır")
            case .thinking: Text("Düşünüyor")
            case .writing: Text("Yazıyor")
            case .working(let text): Text(verbatim: text)
            case .waitingForLimit(let resetsAt?):
                Text("Kullanım sınırı doldu, \(Date(timeIntervalSince1970: TimeInterval(resetsAt)), style: .time) devam eder")
            case .waitingForLimit(nil): Text("Kullanım sınırı doldu")
            }
        }
        .font(.subheadline)
        .foregroundStyle(.secondary)
        .lineLimit(1)
        .animation(.easeOut(duration: 0.15), value: status)
    }
}

extension Color {
    /// The owner's neutral light theme: plain white page, light gray fills.
    static let chatBackground = Color(white: 1)
    static let composerFill = Color(white: 0.95)
    static let ownerBubble = Color(white: 0.93)
}
