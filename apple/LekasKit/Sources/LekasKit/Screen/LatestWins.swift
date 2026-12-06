import Synchronization

/// A one-slot buffer for a producer that is faster than its consumer: only the newest element is kept, so a
/// renderer that falls behind never draws a stale picture and never builds a queue. Pure; see `LatestWinsMailbox`
/// for the thread-safe wrapper.
public struct LatestWins<Element: Sendable>: Sendable {
    private var pending: Element?
    /// How many elements were replaced before anyone took them.
    public private(set) var dropped = 0

    public init() {}

    public var hasPending: Bool { pending != nil }

    public mutating func offer(_ element: Element) {
        if pending != nil {
            dropped += 1
        }
        pending = element
    }

    /// The newest element offered since the last take, or nil when there is none.
    public mutating func take() -> Element? {
        defer { pending = nil }
        return pending
    }
}

/// `LatestWins` for two threads: the stream task offers, the renderer takes on its own tick.
public final class LatestWinsMailbox<Element: Sendable>: Sendable {
    private let slot = Mutex(LatestWins<Element>())

    public init() {}

    public func offer(_ element: Element) {
        slot.withLock { $0.offer(element) }
    }

    public func take() -> Element? {
        slot.withLock { $0.take() }
    }

    public var dropped: Int {
        slot.withLock { $0.dropped }
    }
}
