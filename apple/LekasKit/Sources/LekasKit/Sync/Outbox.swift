/// A new random UUID (version 4) for an `Idempotency-Key`, made when the owner presses Send.
public func makeIdempotencyKey<G: RandomNumberGenerator>(using generator: inout G) -> String {
    let high = (generator.next() & 0xFFFF_FFFF_FFFF_0FFF) | 0x4000
    let low = (generator.next() & 0x3FFF_FFFF_FFFF_FFFF) | 0x8000_0000_0000_0000
    let first = Array(hex16(high)), second = Array(hex16(low))
    let groups = [first[0..<8], first[8..<12], first[12..<16], second[0..<4], second[4..<16]]
    return groups.map { String($0) }.joined(separator: "-")
}

private func hex16(_ value: UInt64) -> String {
    let digits = String(value, radix: 16)
    return String(repeating: "0", count: 16 - digits.count) + digits
}

/// Where a message stands. The chat shows `waiting` as "Gönderilecek" and never as sent before `sent`.
public enum OutboxState: Equatable, Sendable, Codable {
    case waiting
    case sending
    /// The daemon answered with this run's id.
    case sent(runId: String)
    /// The daemon refused it for good; the owner can retry or delete it.
    case failed(error: String)
}

/// What the owner sent: the prompt, its uploads, and the key every attempt carries as `Idempotency-Key`.
public struct OutboxMessage: Equatable, Sendable, Codable, Identifiable {
    public let key: String
    public let prompt: String
    public let attachmentIds: [String]
    public fileprivate(set) var state: OutboxState

    public var id: String { key }
}

public struct OutboxError: Error, Equatable, CustomStringConvertible {
    public let reason: String

    public var description: String { "outbox: \(reason)" }
}

/// What the owner sent while the daemon was out of reach, in order. Encode it after every change.
/// One message goes at a time, so order holds; a failed message does not hold back the ones after it.
public struct Outbox: Equatable, Sendable, Codable {
    public private(set) var messages: [OutboxMessage]

    public init() { messages = [] }

    enum CodingKeys: String, CodingKey { case messages }

    /// A message stored as `sending` was cut off by a kill: whether the daemon got it is unknown, so it waits again
    /// and goes out with the same key, which the daemon answers once.
    public init(from decoder: any Decoder) throws {
        let stored = try decoder.container(keyedBy: CodingKeys.self).decode([OutboxMessage].self, forKey: .messages)
        messages = stored.map { message in
            var restored = message
            restored.state = message.state == .sending ? .waiting : message.state
            return restored
        }
    }

    public var hasWaiting: Bool { messages.contains { $0.state == .waiting } }

    @discardableResult
    public mutating func enqueue(prompt: String, attachmentIds: [String], key: String) throws -> OutboxMessage {
        guard !messages.contains(where: { $0.key == key }) else {
            throw OutboxError(reason: "key \(key) is already in the outbox")
        }
        let message = OutboxMessage(key: key, prompt: prompt, attachmentIds: attachmentIds, state: .waiting)
        messages.append(message)
        return message
    }

    /// The oldest waiting message, now `sending`; nil while one is in flight or none waits.
    public mutating func beginNext() -> OutboxMessage? {
        guard !messages.contains(where: { $0.state == .sending }),
            let index = messages.firstIndex(where: { $0.state == .waiting })
        else { return nil }
        messages[index].state = .sending
        return messages[index]
    }

    public mutating func markSent(key: String, runId: String) throws {
        try move(key, from: .sending, to: .sent(runId: runId))
    }

    public mutating func markFailed(key: String, error: String) throws {
        try move(key, from: .sending, to: .failed(error: error))
    }

    /// The attempt broke off (timeout, lost connection): it waits and retries with the same key.
    public mutating func markInterrupted(key: String) throws {
        try move(key, from: .sending, to: .waiting)
    }

    /// The owner retries a failed message: it waits again with the same key.
    public mutating func retry(key: String) throws {
        let at = try position(of: key)
        guard case .failed = messages[at].state else {
            throw OutboxError(reason: "message \(key) is \(messages[at].state), not failed; cannot retry")
        }
        messages[at].state = .waiting
    }

    /// The owner deletes a message that has not gone out (waiting, or failed for good).
    public mutating func delete(key: String) throws {
        let at = try position(of: key)
        switch messages[at].state {
        case .waiting, .failed: messages.remove(at: at)
        case .sending, .sent:
            throw OutboxError(reason: "message \(key) is \(messages[at].state) and cannot be deleted")
        }
    }

    /// Drops what the daemon has taken, once the chat shows its run.
    public mutating func removeSent() {
        messages.removeAll { if case .sent = $0.state { true } else { false } }
    }

    private func position(of key: String) throws -> Int {
        guard let at = messages.firstIndex(where: { $0.key == key }) else {
            throw OutboxError(reason: "no message with key \(key)")
        }
        return at
    }

    private mutating func move(_ key: String, from required: OutboxState, to next: OutboxState) throws {
        let at = try position(of: key)
        guard messages[at].state == required else {
            throw OutboxError(reason: "message \(key) is \(messages[at].state), not \(required); cannot become \(next)")
        }
        messages[at].state = next
    }
}
