import Foundation

/// A failed request or stream, already sorted by what docs/connectivity.md says to do about it.
public enum StreamFailure: Equatable, Sendable {
    /// Timeout, connection reset or lost, 408, 5xx (502/503 from Tailscale serve included): retry with backoff.
    case transient
    /// 401: the daemon no longer knows this device.
    case unauthorized
    /// 429, with the `Retry-After` seconds when the daemon sent them.
    case rateLimited(retryAfter: Double?)
    /// A 4xx other than 401, 408 and 429: retrying cannot help.
    case rejected(status: Int, detail: String)

    /// Sorts an HTTP error status by the reconnect table. `Retry-After` counts only as whole seconds: the HTTP-date
    /// form is not read, so that 429 backs off like any other. Any status the table does not name is `rejected`.
    public static func http(status: Int, retryAfterHeader: String?, detail: String) -> StreamFailure {
        switch status {
        case 401: .unauthorized
        case 408, 500...599: .transient
        case 429: .rateLimited(retryAfter: retryAfterHeader.flatMap { Int($0) }.map { Double($0) })
        default: .rejected(status: status, detail: detail)
        }
    }
}

/// What the transport tells the policy. One policy per stream; path and app state are fed to each of them.
public enum ReconnectInput: Equatable, Sendable {
    /// The response headers arrived: the daemon answered. Backoff stays until data arrives.
    case connected
    /// Bytes arrived on the stream, an event or a `: ping`. Resets the backoff.
    case eventReceived
    case failed(StreamFailure)
    /// The stream has been silent for this many seconds.
    case silent(seconds: Double)
    /// The timer of a `connectAfter` action elapsed; a timer that is no longer wanted gets no answer.
    case retryTimerFired
    /// NWPathMonitor reports a usable path (a change, not every update), or Tailscale reconnected.
    case pathBecameUsable
    case pathBecameUnusable
    /// Also the start: the app sends it at launch.
    case enteredForeground
    case enteredBackground
}

public enum ReconnectAction: Equatable, Sendable {
    /// Close any open stream and connect.
    case connectNow
    /// Start a timer; feed `retryTimerFired` when it elapses.
    case connectAfter(seconds: Double)
    /// Close the stream, stop retrying, and wait for `pathBecameUsable`.
    case waitForPath
    /// Close the stream; the app is in the background.
    case disconnect
    /// Stop for good and offer pairing again.
    case stopAndAskToPair
    /// Change the state line; nil clears it.
    case show(ConnectionNotice?)
}

/// The state line. The cases map to the app's string catalog; `text` is the Turkish wording of docs/connectivity.md.
public enum ConnectionNotice: Equatable, Sendable {
    case offline
    case pairingRemoved
    /// More than a minute without the daemon; `lastReached` is when it last answered, if it ever did.
    case macUnreachable(lastReached: Date?)
    case rejected(status: Int, detail: String)

    public var text: String {
        switch self {
        case .offline: "Bağlantı yok"
        case .pairingRemoved: "Bu cihazın bağlantısı kaldırıldı"
        case .macUnreachable: "Mac'e ulaşılamıyor"
        case .rejected(let status, let detail): "Hata \(status): \(detail)"
        }
    }

    /// The likely cause shown under the line, when there is one.
    public var cause: String? {
        if case .macUnreachable = self { "Mac uyuyor olabilir ya da telefonda Tailscale kapalı." } else { nil }
    }
}

public enum ReconnectPhase: Equatable, Sendable {
    case idle  // not started, or in the background
    case connecting, connected, backingOff, waitingForPath
    case needsPairing, halted(status: Int, detail: String)

    /// Only a new policy leaves these two: the owner paired again or asked to retry.
    var isFinal: Bool {
        switch self {
        case .needsPairing, .halted: true
        default: false
        }
    }

    var isLive: Bool { self == .connecting || self == .connected }
}

/// The numbers of the reconnect table, in seconds.
public struct ReconnectSettings: Equatable, Sendable {
    public let baseDelay: Double
    public let maxDelay: Double
    public let silenceLimit: Double
    public let unreachableAfter: Double

    public static let daemon = ReconnectSettings(baseDelay: 0.5, maxDelay: 30, silenceLimit: 35, unreachableAfter: 60)
}
