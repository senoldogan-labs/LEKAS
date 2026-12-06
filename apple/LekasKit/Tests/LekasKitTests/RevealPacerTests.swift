import Testing

@testable import LekasKit

@Test func aBurstIsSpreadOverSeveralCommitsButNeverLagsPastTheLimit() {
    let pacer = RevealPacer(maxLag: 0.25, finishWithin: 0.15)
    var backlog = 400
    var shown: [Int] = []
    for _ in 0..<5 {
        let step = pacer.release(backlog: backlog, after: 0.05, finishedFor: nil)
        shown.append(step)
        backlog -= step
    }
    #expect(shown.first == 80)  // a fifth of the backlog per 50 ms commit, not all 400 at once
    #expect(shown == shown.sorted(by: >))  // the pace eases out as the backlog shrinks
    #expect(backlog < 400 / 2)
}

@Test func aSteadyStreamIsShownAtItsOwnRate() {
    var pacer = RevealPacer(maxLag: 0.25, finishWithin: 0.15)
    for _ in 0..<20 { pacer.arrived(10, over: 0.05) }  // 200 characters a second
    #expect(abs(pacer.rate - 200) < 1)
    #expect(pacer.release(backlog: 30, after: 0.05, finishedFor: nil) == 10)
}

@Test func afterTheRunFinishesTheRestDrainsWithinTheFinishTime() {
    let pacer = RevealPacer(maxLag: 0.25, finishWithin: 0.15)
    var backlog = 900
    var commits = 0
    while backlog > 0 {
        commits += 1
        backlog -= pacer.release(backlog: backlog, after: 0.05, finishedFor: 0.05 * Double(commits))
    }
    #expect(commits <= 3)
}

@Test func nothingIsReleasedWithoutBacklogOrTime() {
    let pacer = RevealPacer(maxLag: 0.25, finishWithin: 0.15)
    #expect(pacer.release(backlog: 0, after: 0.05, finishedFor: nil) == 0)
    #expect(pacer.release(backlog: 10, after: 0, finishedFor: nil) == 0)
}
