/// The state of one run's live screen as a pure state machine: feed what happened, get what to do.
/// Watching (`mini`, then `expanded`) leads to the owner holding the browser, and back to the agent.
public struct ScreenSession: Sendable {
    public private(set) var presentation = ScreenPresentation.mini
    public private(set) var control = ScreenControl.agent
    public private(set) var connection = ScreenConnection.live
    /// The newest picture; it stays when the stream breaks or the run ends.
    public private(set) var frame: ScreenFrame?
    /// The daemon says there is nothing to show right now.
    public private(set) var isIdle = false
    public private(set) var notice: ScreenNotice?

    public init() {}

    /// The last picture is not current: draw it dimmed.
    public var isDimmed: Bool {
        if case .lost = connection { true } else { false }
    }

    /// Touches may be sent: the owner holds the browser and the picture is current.
    public var acceptsInput: Bool { control == .owner && connection == .live && frame != nil && !isIdle }

    /// The button to offer now, if any.
    public var action: ScreenAction? {
        guard connection == .live else { return nil }
        switch control {
        case .agent, .handedBack: return frame == nil ? nil : .takeover
        case .owner: return .handback
        case .takingOver, .handingBack: return nil
        }
    }

    /// The Turkish line under the picture, most important first.
    public var statusLine: String? {
        if case .lost(let lost) = connection { return lost.text }
        if connection == .ended { return "Çalışma bitti" }
        if let notice { return notice.text }
        switch control {
        case .owner: return "Sen kullanıyorsun"
        case .takingOver: return "Devralınıyor…"
        case .handingBack: return "Geri veriliyor…"
        case .handedBack: return "Geri verildi"
        case .agent: return nil
        }
    }

    public mutating func handle(_ input: ScreenSessionInput) -> [ScreenSessionEffect] {
        switch input {
        case .frame(let picture): if heard() { show(picture) }
        case .idle: if heard() { isIdle = true }
        case .held: if heard() { becomeHeld() }
        case .released: if heard() { becomeReleased() }
        case .streamEnded: end()
        case .connectionLost: if connection == .live { connection = .lost(.offline) }
        case .connectionNotice(let line): if connection != .ended { connection = .lost(line) }
        case .expand: presentation = .expanded
        case .collapse: presentation = .mini
        case .dismissNotice: notice = nil
        case .tapTakeover: return tapTakeover()
        case .tapHandback: return tapHandback()
        case .takeoverAnswered(let answer): takeoverAnswered(held: answer.held)
        case .handbackAnswered: handbackAnswered()
        case .inputAnswered: break
        case .requestFailed(let kind, let status): failed(kind, status: status)
        }
        return []
    }

    /// Data from the stream proves it is live, unless the run already ended and the data is late.
    private mutating func heard() -> Bool {
        guard connection != .ended else { return false }
        connection = .live
        return true
    }

    private mutating func show(_ picture: ScreenFrame) {
        frame = picture
        isIdle = false
    }

    /// The run is over, so is any hold on its browser; an answer still on its way is ignored.
    private mutating func end() {
        connection = .ended
        switch control {
        case .takingOver: control = .agent
        case .owner, .handingBack: control = .handedBack
        case .agent, .handedBack: break
        }
    }

    /// The stream may settle a takeover before its answer arrives; the picture expands either way.
    private mutating func becomeHeld() {
        if control == .takingOver {
            presentation = .expanded
        }
        if control != .handingBack {
            control = .owner
        }
    }

    private mutating func becomeReleased() {
        if control == .owner || control == .handingBack {
            control = .handedBack
        }
    }

    private mutating func tapTakeover() -> [ScreenSessionEffect] {
        guard action == .takeover else { return [] }
        control = .takingOver
        notice = nil
        return [.requestTakeover]
    }

    private mutating func tapHandback() -> [ScreenSessionEffect] {
        guard action == .handback else { return [] }
        control = .handingBack
        notice = nil
        return [.requestHandback]
    }

    private mutating func takeoverAnswered(held: Bool) {
        guard control == .takingOver else { return }
        control = held ? .owner : .agent
        presentation = held ? .expanded : presentation
        notice = held ? nil : .notTakenOver
    }

    private mutating func handbackAnswered() {
        if control == .handingBack {
            control = .handedBack
        }
    }

    /// A refused or lost request puts control back where it was before the request, and a 409 means the browser is
    /// not the owner's any more. An answer to a request the stream already settled (a late failure after `held`) says
    /// nothing new.
    private mutating func failed(_ kind: ScreenRequestKind, status: Int?) {
        switch (kind, control) {
        case (.takeover, .takingOver): control = .agent
        case (.handback, .handingBack): control = .owner
        case (.input, _): break
        default: return
        }
        if status == 409 {
            control = .agent
            notice = .notYoursAnymore
        } else {
            notice = status.map { .requestFailed(status: $0) } ?? .noAnswer
        }
    }
}
