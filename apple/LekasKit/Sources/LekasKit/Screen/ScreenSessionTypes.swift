/// How much of the screen the run view gives the picture.
public enum ScreenPresentation: Equatable, Sendable {
    case mini, expanded
}

/// Who drives the agent's browser. `handedBack` is `agent` right after the owner gave it back.
public enum ScreenControl: Equatable, Sendable {
    case agent
    /// "Devral" was tapped and the daemon has not answered.
    case takingOver
    case owner
    /// "Geri ver" was tapped and the daemon has not answered.
    case handingBack
    case handedBack
}

/// Whether the picture is current.
public enum ScreenConnection: Equatable, Sendable {
    case live
    /// The stream broke: the last picture stays, dimmed, under the notice's line.
    case lost(ConnectionNotice)
    /// The run ended; the last picture is final.
    case ended
}

/// A message about a request, shown until the owner dismisses it or does something else.
public enum ScreenNotice: Equatable, Sendable {
    /// 409: the run ended or someone else handed the browser back.
    case notYoursAnymore
    case requestFailed(status: Int)
    /// The daemon answered a takeover with `held: false`.
    case notTakenOver
    /// A timeout or a reset: the daemon never answered.
    case noAnswer

    public var text: String {
        switch self {
        case .notYoursAnymore: "Çalışma artık senin elinde değil"
        case .requestFailed(let status): "İstek başarısız (HTTP \(status))"
        case .notTakenOver: "Devralınamadı"
        case .noAnswer: "Yanıt alınamadı"
        }
    }
}

/// The one button the run view offers.
public enum ScreenAction: Equatable, Sendable {
    case takeover, handback

    public var title: String {
        switch self {
        case .takeover: "Devral"
        case .handback: "Geri ver"
        }
    }
}

public enum ScreenRequestKind: Equatable, Sendable {
    case takeover, handback, input
}

/// Everything that can happen to the screen of a run.
public enum ScreenSessionInput: Equatable, Sendable {
    // From the stream (`ScreenEvent`).
    case frame(ScreenFrame)
    case idle
    case held
    case released
    case streamEnded
    // From the connection (`ReconnectPolicy`): a break at once, then the policy's state line when it shows one. Only
    // data from the stream makes the picture current again, so `show(nil)` is not an input.
    case connectionLost
    case connectionNotice(ConnectionNotice)
    // From the owner.
    case expand, collapse, tapTakeover, tapHandback, dismissNotice
    // From the daemon's answers; a nil status means it never answered.
    case takeoverAnswered(TakeoverResult)
    case handbackAnswered(HandbackResult)
    case inputAnswered(InputResult)
    case requestFailed(ScreenRequestKind, status: Int?)
}

/// What the transport must do after an input.
public enum ScreenSessionEffect: Equatable, Sendable {
    case requestTakeover
    case requestHandback
}

/// What a `ReconnectPolicy` action means for the screen of a run: whenever the policy gives up the stream or waits
/// to reconnect, the picture is no longer current; its state line is shown as it decides it.
public func screenInputs(for action: ReconnectAction) -> [ScreenSessionInput] {
    switch action {
    case .connectNow: []
    case .connectAfter, .waitForPath, .disconnect, .stopAndAskToPair: [.connectionLost]
    case .show(let notice?): [.connectionNotice(notice)]
    case .show(nil): []
    }
}
