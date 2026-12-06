import Testing

@testable import LekasKit

@Test func aSlowConsumerOnlyEverSeesTheNewestFrame() {
    var slot = LatestWins<Int>()
    for frame in 1...5 {
        slot.offer(frame)
    }
    #expect(slot.take() == 5)
    #expect(slot.take() == nil)
    #expect(slot.dropped == 4)
}

@Test func aConsumerThatKeepsUpSeesEveryFrameAndDropsNone() {
    var slot = LatestWins<Int>()
    var seen: [Int] = []
    for frame in 1...5 {
        slot.offer(frame)
        if let next = slot.take() {
            seen.append(next)
        }
    }
    #expect(seen == [1, 2, 3, 4, 5])
    #expect(slot.dropped == 0)
}

@Test func anEmptySlotHasNothingPending() {
    var slot = LatestWins<String>()
    #expect(!slot.hasPending)
    #expect(slot.take() == nil)
    slot.offer("a")
    #expect(slot.hasPending)
}

@Test func theMailboxKeepsTheNewestFrameOfManyThreads() async {
    let mailbox = LatestWinsMailbox<Int>()
    await withTaskGroup(of: Void.self) { group in
        for producer in 0..<8 {
            group.addTask {
                for step in 0..<1000 {
                    mailbox.offer(producer * 1000 + step)
                }
            }
        }
    }
    #expect(mailbox.take() != nil)
    #expect(mailbox.take() == nil)
    #expect(mailbox.dropped == 8 * 1000 - 1)
}
