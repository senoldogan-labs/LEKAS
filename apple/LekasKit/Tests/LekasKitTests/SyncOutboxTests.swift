import Foundation
import Testing

@testable import LekasKit

private func outbox(_ keys: String...) throws -> Outbox {
    var outbox = Outbox()
    for key in keys { try outbox.enqueue(prompt: "prompt \(key)", attachmentIds: [], key: key) }
    return outbox
}

private func roundTrip(_ outbox: Outbox) throws -> Outbox {
    try JSONDecoder().decode(Outbox.self, from: JSONEncoder().encode(outbox))
}

@Test func theKeyIsAVersion4UUID() {
    var zero = CyclingGenerator.zero
    var highest = CyclingGenerator.highest
    #expect(makeIdempotencyKey(using: &zero) == "00000000-0000-4000-8000-000000000000")
    #expect(makeIdempotencyKey(using: &highest) == "ffffffff-ffff-4fff-bfff-ffffffffffff")
    var mixed = CyclingGenerator([0x0123_4567_89AB_CDEF, 0x0123_4567_89AB_CDEF])
    let key = makeIdempotencyKey(using: &mixed)
    #expect(key == "01234567-89ab-4def-8123-456789abcdef")
    #expect(UUID(uuidString: key) != nil)
}

@Test func messagesGoOutOneAtATimeInOrder() throws {
    var box = try outbox("a", "b", "c")
    #expect(box.beginNext()?.key == "a")
    #expect(box.beginNext() == nil)
    try box.markSent(key: "a", runId: "r1")
    #expect(box.beginNext()?.key == "b")
    #expect(box.messages.map(\.state) == [.sent(runId: "r1"), .sending, .waiting])
}

@Test func aRetryKeepsTheKeyAndAFailureDoesNotBlockTheQueue() throws {
    var box = try outbox("a", "b")
    #expect(box.beginNext()?.key == "a")
    try box.markInterrupted(key: "a")
    #expect(box.beginNext()?.key == "a")
    try box.markFailed(key: "a", error: "413")
    #expect(box.beginNext()?.key == "b")
    try box.markSent(key: "b", runId: "r2")
    try box.retry(key: "a")
    #expect(box.beginNext()?.key == "a")
    #expect(box.messages.map(\.key) == ["a", "b"])
}

@Test func onlyAMessageThatHasNotGoneOutCanBeDeleted() throws {
    var box = try outbox("a", "b", "c")
    try box.delete(key: "c")
    _ = box.beginNext()
    #expect(throws: OutboxError.self) { try box.delete(key: "a") }
    try box.markFailed(key: "a", error: "400")
    try box.delete(key: "a")
    #expect(box.messages.map(\.key) == ["b"])
    #expect(throws: OutboxError.self) { try box.delete(key: "a") }
}

@Test func wrongTransitionsAndDuplicateKeysAreErrors() throws {
    var box = try outbox("a")
    #expect(throws: OutboxError.self) { try box.markSent(key: "a", runId: "r1") }
    #expect(throws: OutboxError.self) { try box.retry(key: "a") }
    #expect(throws: OutboxError.self) { try box.enqueue(prompt: "x", attachmentIds: [], key: "a") }
    #expect(throws: OutboxError.self) { try box.markInterrupted(key: "nope") }
}

@Test func aKillMidSendResendsWithTheSameKey() throws {
    var box = Outbox()
    try box.enqueue(prompt: "Hava nasıl?", attachmentIds: ["u1"], key: "k1")
    try box.enqueue(prompt: "Ve yarın?", attachmentIds: [], key: "k2")
    let next = box.beginNext()
    let sent = try #require(next)
    var restored = try roundTrip(box)
    #expect(restored.messages.map(\.state) == [.waiting, .waiting])
    let resent = restored.beginNext()
    let again = try #require(resent)
    #expect(again.key == sent.key && again.prompt == sent.prompt && again.attachmentIds == ["u1"])
    try restored.markSent(key: "k1", runId: "r1")
    #expect(try roundTrip(restored).messages.map(\.state) == [.sent(runId: "r1"), .waiting])
}

@Test func sentMessagesAreDroppedOnceTheChatShowsThem() throws {
    var box = try outbox("a", "b")
    _ = box.beginNext()
    try box.markSent(key: "a", runId: "r1")
    box.removeSent()
    #expect(box.messages.map(\.key) == ["b"] && box.hasWaiting)
}
