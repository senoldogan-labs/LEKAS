import Foundation
import Testing

@testable import LekasKit

@Test func anEventAtOrBelowTheCursorChangesNothing() throws {
    var cursors = SyncCursors()
    #expect(try [0, 1, 2].map { try cursors.merge(seq: $0, of: "r1") } == [.fresh, .fresh, .fresh])
    let before = cursors
    #expect(try cursors.merge(seq: 2, of: "r1") == .duplicate)
    #expect(try cursors.merge(seq: 0, of: "r1") == .duplicate)
    #expect(cursors == before)
    #expect(try cursors.merge(seq: 3, of: "r1") == .fresh)
    #expect(try cursors.merge(seq: 0, of: "r2") == .fresh)
    #expect(cursors.seq(of: "r1") == 3 && cursors.seq(of: "r2") == 0 && cursors.seq(of: "r3") == nil)
}

@Test func aSkippedSeqIsAnErrorAndLeavesTheCursor() throws {
    var cursors = SyncCursors()
    #expect(throws: CursorGapError(runId: "r1", expected: 0, got: 4)) { try cursors.merge(seq: 4, of: "r1") }
    try cursors.merge(seq: 0, of: "r1")
    #expect(throws: CursorGapError(runId: "r1", expected: 1, got: 3)) { try cursors.merge(seq: 3, of: "r1") }
    #expect(cursors.seq(of: "r1") == 0)
}

@Test func theRevisionOnlyMovesForwardAndMaySkip() {
    var cursors = SyncCursors()
    #expect([5, 5, 3, 9].map { cursors.merge(revision: $0) } == [.fresh, .duplicate, .duplicate, .fresh])
    #expect(cursors.revision == 9)
}

@Test func cursorsSurviveEncodingAndForgetAClosedRun() throws {
    var cursors = SyncCursors()
    try cursors.merge(seq: 0, of: "r1")
    cursors.merge(revision: 4)
    #expect(try JSONDecoder().decode(SyncCursors.self, from: JSONEncoder().encode(cursors)) == cursors)
    cursors.forget(runId: "r1")
    #expect(cursors.seq(of: "r1") == nil)
}

@Test func theCatchUpGoesChangesThenOpenRunsThenTheOutbox() throws {
    var cursors = SyncCursors()
    try cursors.merge(seq: 0, of: "r1")
    cursors.merge(revision: 7)
    var outbox = Outbox()
    #expect(resumeSteps(cursors: cursors, openRuns: ["r1", "r2", "r1"], outbox: outbox) == [
        .changes(after: 7), .runEvents(runId: "r1", after: 0), .runEvents(runId: "r2", after: nil),
    ])
    try outbox.enqueue(prompt: "Merhaba", attachmentIds: [], key: "k1")
    #expect(resumeSteps(cursors: SyncCursors(), openRuns: [], outbox: outbox) == [.changes(after: nil), .sendOutbox])
}
