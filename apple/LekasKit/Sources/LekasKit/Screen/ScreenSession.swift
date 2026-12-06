/// The state of one run's live screen as a pure state machine: feed what happened, get what to do.
/// Watching (`mini`, then `expanded`) leads to the owner holding the browser, and back to the agent.
public struct ScreenSession: Sendable {
    public private(set) var presentation = ScreenPresentation.mini
    public private(set) var control = ScreenControl.agent
    /// The newest picture.
    public private(set) var frame: ScreenFrame?
    /// The daemon says there is nothing to show right now.
    public private(set) var isIdle = false
    public private(set) var notice: ScreenNotice?

    public init() {}

    /// Touches may be sent: the owner holds the browser and there is a picture to aim at.
    public var acceptsInput: Bool { control == .owner && frame != nil && !isIdle }

    /// The button to offer now, if any.
    public var action: ScreenAction? {
        switch control {
        case .agent, .handedBack: return frame == nil ? nil : .takeover
        case .owner: return .handback
        case .takingOver, .handingBack: return nil
        }
    }

    /// The Turkish line under the picture, most important first.
    public var statusLine: String? {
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
        case .frame(let picture): show(picture)
        case .idle: isIdle = true
        case .held: becomeHeld()
        case .released: becomeReleased()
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

    private mutating func show(_ picture: ScreenFrame) {
        frame = picture
        isIdle = false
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
