import Foundation

/// The reconnect table of docs/connectivity.md as a pure state machine: feed what the transport saw, get what to do.
/// Time and randomness come from the caller (`at:` and `using:`), so a test drives it with a fake clock.
public struct ReconnectPolicy: Sendable {
    public private(set) var phase: ReconnectPhase = .idle
    public private(set) var notice: ConnectionNotice?
    private let settings: ReconnectSettings
    private var pathUsable: Bool
    private var failures = 0
    private var unreachableSince: Date?
    private var lastReached: Date?

    public init(settings: ReconnectSettings, pathUsable: Bool) {
        self.settings = settings
        self.pathUsable = pathUsable
    }

    /// The actions for one input, in the order to carry them out. A state line change comes last.
    public mutating func handle<G: RandomNumberGenerator>(
        _ input: ReconnectInput, at now: Date, using generator: inout G
    ) -> [ReconnectAction] {
        guard !phase.isFinal else { return [] }
        var actions = react(to: input, at: now, using: &generator)
        let wanted = wantedNotice(at: now)
        if wanted != notice {
            notice = wanted
            actions.append(.show(wanted))
        }
        return actions
    }

    private mutating func react<G: RandomNumberGenerator>(
        to input: ReconnectInput, at now: Date, using generator: inout G
    ) -> [ReconnectAction] {
        switch input {
        case .enteredForeground: return enterForeground()
        case .enteredBackground: return enterBackground()
        case .pathBecameUsable:
            pathUsable = true
            return phase == .idle ? [] : connect()
        case .pathBecameUnusable:
            pathUsable = false
            return phase == .idle ? [] : waitForPath()
        case .retryTimerFired: return phase == .backingOff ? connect() : []
        case .connected: return reached(at: now)
        case .eventReceived: return receive(at: now)
        case .silent(let seconds):
            return phase.isLive && seconds >= settings.silenceLimit ? backOff(at: now, using: &generator) : []
        case .failed(let failure): return phase.isLive ? fail(failure, at: now, using: &generator) : []
        }
    }

    private mutating func connect() -> [ReconnectAction] {
        phase = .connecting
        return [.connectNow]
    }

    private mutating func waitForPath() -> [ReconnectAction] {
        guard phase != .waitingForPath else { return [] }
        phase = .waitingForPath
        unreachableSince = nil
        return [.waitForPath]
    }

    private mutating func enterForeground() -> [ReconnectAction] {
        switch phase {
        case .idle, .backingOff, .waitingForPath: return pathUsable ? connect() : waitForPath()
        default: return []
        }
    }

    private mutating func enterBackground() -> [ReconnectAction] {
        guard phase != .idle else { return [] }
        phase = .idle
        unreachableSince = nil
        return [.disconnect]
    }

    private mutating func reached(at now: Date) -> [ReconnectAction] {
        guard phase.isLive else { return [] }
        phase = .connected
        lastReached = now
        unreachableSince = nil
        return []
    }

    /// Data arrived. Only data resets the backoff, so a stream that opens and dies keeps backing off.
    private mutating func receive(at now: Date) -> [ReconnectAction] {
        if phase.isLive { failures = 0 }
        return reached(at: now)
    }

    private mutating func fail<G: RandomNumberGenerator>(
        _ failure: StreamFailure, at now: Date, using generator: inout G
    ) -> [ReconnectAction] {
        switch failure {
        case .unauthorized:
            phase = .needsPairing
            return [.stopAndAskToPair]
        case .rejected(let status, let detail):
            phase = .halted(status: status, detail: detail)
            return []
        case .rateLimited(let retryAfter?):
            return schedule(after: max(0, retryAfter), at: now)
        case .rateLimited, .transient:
            return backOff(at: now, using: &generator)
        }
    }

    /// Full jitter: a random delay between zero and 0.5 s doubling per failure, up to 30 s.
    private mutating func backOff<G: RandomNumberGenerator>(at now: Date, using generator: inout G) -> [ReconnectAction] {
        let ceiling = min(settings.maxDelay, settings.baseDelay * pow(2, Double(min(failures, 30))))
        failures += 1
        return schedule(after: ceiling * unitFraction(&generator), at: now)
    }

    private mutating func schedule(after seconds: Double, at now: Date) -> [ReconnectAction] {
        phase = .backingOff
        unreachableSince = unreachableSince ?? now
        return [.connectAfter(seconds: seconds)]
    }

    private func wantedNotice(at now: Date) -> ConnectionNotice? {
        switch phase {
        case .waitingForPath: return .offline
        case .needsPairing: return .pairingRemoved
        case .halted(let status, let detail): return .rejected(status: status, detail: detail)
        case .backingOff, .connecting:
            guard let since = unreachableSince, now.timeIntervalSince(since) > settings.unreachableAfter else { return nil }
            return .macUnreachable(lastReached: lastReached)
        case .idle, .connected: return nil
        }
    }
}

/// A number in [0, 1) from the generator's top 53 bits, so a test can fix it exactly.
func unitFraction<G: RandomNumberGenerator>(_ generator: inout G) -> Double {
    Double(generator.next() >> 11) / 9_007_199_254_740_992
}
