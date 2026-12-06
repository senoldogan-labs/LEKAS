import Foundation
import Testing

@testable import LekasKit

/// A started policy with a fake clock; `send` feeds an input some seconds after the last one.
private struct Rig {
    var policy = ReconnectPolicy(settings: .daemon, pathUsable: true)
    var clock = FakeClock()
    var generator: CyclingGenerator

    init(_ generator: CyclingGenerator) {
        self.generator = generator
        send(.enteredForeground)
    }

    @discardableResult
    mutating func send(_ input: ReconnectInput, after seconds: Double = 0) -> [ReconnectAction] {
        policy.handle(input, at: clock.advance(seconds), using: &generator)
    }

    /// The stream dies: returns the delay of the retry, then lets its timer fire.
    mutating func failAndRetry() -> Double {
        guard case .connectAfter(let seconds)? = send(.failed(.transient)).first else {
            Issue.record("a failure did not schedule a retry")
            return -1
        }
        send(.retryTimerFired, after: seconds)
        return seconds
    }
}

@Test func anEventResetsTheBackoff() {
    var rig = Rig(.highest)
    rig.send(.connected)
    _ = rig.failAndRetry()
    _ = rig.failAndRetry()
    rig.send(.eventReceived)
    #expect(abs(rig.failAndRetry() - 0.5) < 1e-9)
}

@Test func theCeilingDoublesFromHalfASecondToThirtyAndStaysThere() {
    var rig = Rig(.highest)
    for (failure, expected) in [0.5, 1, 2, 4, 8, 16, 30, 30, 30].enumerated() {
        #expect(abs(rig.failAndRetry() - expected) < 1e-6, "failure \(failure)")
    }
}

@Test func fullJitterSpansZeroToTheCeiling() {
    var low = Rig(.zero)
    var middle = Rig(.half)
    #expect([low.failAndRetry(), low.failAndRetry()] == [0, 0])
    #expect([middle.failAndRetry(), middle.failAndRetry()] == [0.25, 0.5])
    for value: UInt64 in [1, 1 << 40, 1 << 62, 3 << 62, .max] {
        var rig = Rig(CyclingGenerator([value]))
        for failure in 0..<40 {
            let delay = rig.failAndRetry()
            #expect(delay >= 0 && delay <= min(30, 0.5 * pow(2, Double(failure))))
        }
    }
}

@Test func thirtyFiveSecondsOfSilenceIsDeadAndLessIsNot() {
    var rig = Rig(.half)
    rig.send(.connected)
    #expect(rig.send(.silent(seconds: 34.9)).isEmpty)
    #expect(rig.send(.silent(seconds: 35)) == [.connectAfter(seconds: 0.25)])
}

@Test func withoutAPathThereAreNoRetriesAndTheLineSaysSo() {
    var rig = Rig(.zero)
    #expect(rig.send(.pathBecameUnusable) == [.waitForPath, .show(.offline)])
    #expect(rig.send(.failed(.transient)).isEmpty)
    #expect(rig.send(.retryTimerFired, after: 600).isEmpty)
    #expect(rig.send(.pathBecameUsable) == [.connectNow, .show(nil)])
}

@Test func aFlappingPathConnectsOncePerUsableEdgeAndNeverWhileDown() {
    var rig = Rig(CyclingGenerator([0, 1 << 62, 1 << 63, .max, 12345]))
    var connects = 0
    for _ in 0..<500 {
        rig.send(.connected)
        rig.send(.failed(.transient), after: 0.1)
        #expect(rig.send(.pathBecameUnusable, after: 0.1).first == .waitForPath)
        #expect(rig.send(.retryTimerFired, after: 40).isEmpty)
        connects += rig.send(.pathBecameUsable, after: 0.1).filter { $0 == .connectNow }.count
    }
    #expect(connects == 500)
}

@Test func a401StopsForGoodAndOffersPairing() {
    var rig = Rig(.zero)
    #expect(rig.send(.failed(.unauthorized)) == [.stopAndAskToPair, .show(.pairingRemoved)])
    #expect(ConnectionNotice.pairingRemoved.text == "Bu cihazın bağlantısı kaldırıldı")
    #expect(rig.send(.pathBecameUsable).isEmpty && rig.send(.enteredForeground).isEmpty)
}

@Test func otherFourHundredsStopAndShowTheirDetail() {
    var rig = Rig(.zero)
    let failure = StreamFailure.rejected(status: 422, detail: "bad cursor")
    #expect(rig.send(.failed(failure)) == [.show(.rejected(status: 422, detail: "bad cursor"))])
    #expect(rig.policy.notice?.text == "Hata 422: bad cursor")
    #expect(rig.send(.enteredForeground).isEmpty)
}

@Test func a429WaitsForRetryAfterWithoutJitterAndWithoutGrowingTheBackoff() {
    var rig = Rig(.highest)
    #expect(rig.send(.failed(.rateLimited(retryAfter: 12))) == [.connectAfter(seconds: 12)])
    rig.send(.retryTimerFired, after: 12)
    #expect(rig.send(.failed(.rateLimited(retryAfter: nil))).first == .connectAfter(seconds: 0.5 * (1 - 0x1p-53)))
}

@Test func theMacIsUnreachableOnlyAfterMoreThanAMinute() {
    var rig = Rig(.zero)
    rig.send(.connected, after: 1)
    let reached = rig.clock.now
    #expect(rig.send(.failed(.transient), after: 5) == [.connectAfter(seconds: 0)])
    rig.send(.retryTimerFired)
    #expect(rig.send(.failed(.transient), after: 60) == [.connectAfter(seconds: 0)])
    rig.send(.retryTimerFired)
    #expect(rig.send(.failed(.transient), after: 0.5).last == .show(.macUnreachable(lastReached: reached)))
    #expect(ConnectionNotice.macUnreachable(lastReached: reached).text == "Mac'e ulaşılamıyor")
    rig.send(.retryTimerFired)
    #expect(rig.send(.connected) == [.show(nil)])
}

@Test func backgroundClosesTheStreamAndForegroundReconnectsWithoutBackoff() {
    var rig = Rig(.highest)
    _ = rig.failAndRetry()
    rig.send(.failed(.transient))
    #expect(rig.send(.enteredBackground) == [.disconnect])
    #expect(rig.send(.pathBecameUsable).isEmpty)
    #expect(rig.send(.retryTimerFired, after: 30).isEmpty)
    #expect(rig.send(.enteredForeground) == [.connectNow])
}

@Test func statusCodesAreSortedByTheTable() {
    func classify(_ status: Int, _ header: String? = nil) -> StreamFailure {
        .http(status: status, retryAfterHeader: header, detail: "d")
    }
    #expect(classify(401) == .unauthorized)
    #expect([408, 500, 502, 503].map { classify($0) } == Array(repeating: StreamFailure.transient, count: 4))
    #expect(classify(429, "7") == .rateLimited(retryAfter: 7))
    #expect(classify(429) == .rateLimited(retryAfter: nil))
    #expect(classify(429, "Wed, 21 Oct 2026 07:28:00 GMT") == .rateLimited(retryAfter: nil))
    #expect([400, 403, 404, 422].map { classify($0) } == [400, 403, 404, 422].map { StreamFailure.rejected(status: $0, detail: "d") })
}
