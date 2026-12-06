import SwiftUI

/// Where the owner writes (components.md, Composer): Liquid Glass on the iPhone, solid `bg.raised` on the Mac. The
/// field grows to 6 / 10 lines; the trailing slot holds send, or stop while a run works (stop and send once text is
/// typed, since a new message starts its own run).
struct Composer: View {
    @Binding var draft: String
    var isFocused: FocusState<Bool>.Binding
    let isRunning: Bool
    let send: () -> Void
    let stop: () -> Void

    var body: some View {
        HStack(alignment: .bottom, spacing: 8) {
            field
            if isRunning, hasText {
                stopButton.buttonStyle(OutlinedCircleButtonStyle())
            } else if isRunning {
                stopButton.buttonStyle(FilledCircleButtonStyle())
            }
            if !isRunning || hasText {
                Button("Gönder", systemImage: "arrow.up", action: send)
                    .buttonStyle(FilledCircleButtonStyle())
                    .disabled(!hasText)
            }
        }
        .padding(.leading, Self.fieldInset)
        .padding([.vertical, .trailing], Self.slotInset)
        .composerSurface(isFocused: isFocused.wrappedValue)
    }

    private var field: some View {
        TextField("LEKAS'a yaz", text: $draft, axis: .vertical)
            .textFieldStyle(.plain)
            .font(Typography.answerBody)
            .foregroundStyle(Tokens.inkPrimary)
            .lineLimit(Self.lines)
            .focused(isFocused)
            .frame(minHeight: CircleButton.size)
        #if os(macOS)
            // Return sends, ⇧Return starts a new line, Esc stops a run when the field is empty.
            .onSubmit(send)
            .onKeyPress(.return, phases: .down) { press in
                guard press.modifiers.contains(.shift) else { return .ignored }
                // The field editor inserts the newline at the caret, as ⌥Return does natively.
                NSApp.sendAction(#selector(NSResponder.insertNewlineIgnoringFieldEditor(_:)), to: nil, from: nil)
                return .handled
            }
            .onKeyPress(.escape) {
                guard isRunning, draft.isEmpty else { return .ignored }
                stop()
                return .handled
            }
        #endif
    }

    private var stopButton: some View {
        Button(action: stop) {
            Label("Durdur", systemImage: "stop.fill").font(.system(size: CircleButton.stopGlyph))
        }
        .keyboardShortcut(".", modifiers: .command)
    }

    private var hasText: Bool { !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    #if os(iOS)
        private static let lines = 1...6
        private static let fieldInset: CGFloat = 16
        private static let slotInset: CGFloat = 7
    #else
        private static let lines = 1...10
        private static let fieldInset: CGFloat = 12
        private static let slotInset: CGFloat = 8
    #endif
}

/// The composer's send (and lone stop) button: a solid `accent` circle inside the glass, never glass on glass.
struct FilledCircleButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .circleButtonLabel(isPressed: configuration.isPressed)
            .foregroundStyle(Tokens.onAccent)
            .background(isEnabled ? Tokens.accent : Tokens.inkDisabled, in: .circle)
    }
}

/// Stop next to send: no fill, a 1.5 pt `ink.secondary` ring.
struct OutlinedCircleButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .circleButtonLabel(isPressed: configuration.isPressed)
            .foregroundStyle(Tokens.inkPrimary)
            .overlay { Circle().strokeBorder(Tokens.inkSecondary, lineWidth: 1.5) }
    }
}

enum CircleButton {
    static let size = Tokens.Radius.circleButton
    #if os(iOS)
        static let glyph: CGFloat = 15
        static let stopGlyph: CGFloat = 11
    #else
        static let glyph: CGFloat = 12
        static let stopGlyph: CGFloat = 9
    #endif
}

extension View {
    fileprivate func circleButtonLabel(isPressed: Bool) -> some View {
        labelStyle(.iconOnly)
            .font(.system(size: CircleButton.glyph, weight: .bold))
            .frame(width: CircleButton.size, height: CircleButton.size)
            .contentShape(.circle)
            .scaleEffect(isPressed ? 0.92 : 1)
            .animation(Tokens.house(0.12), value: isPressed)
    }

    /// Glass on the iPhone; on the Mac `bg.raised` with a hairline that turns `hairline.strong` with focus.
    @ViewBuilder
    fileprivate func composerSurface(isFocused: Bool) -> some View {
        let shape = RoundedRectangle(cornerRadius: Tokens.Radius.composer, style: .continuous)
        #if os(iOS)
            modifier(GlassSurface(glass: .regular, shape: shape))
        #else
            background(Tokens.bgRaised, in: shape)
                .overlay { shape.strokeBorder(isFocused ? Tokens.hairlineStrong : Tokens.hairline, lineWidth: 1) }
        #endif
    }
}
