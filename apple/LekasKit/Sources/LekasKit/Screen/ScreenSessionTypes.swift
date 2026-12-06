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
