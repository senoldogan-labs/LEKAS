import Testing

@testable import LekasKit

private func folded(_ events: [NumberedRunEvent], into state: ChatState, runId: String) throws -> ChatState {
    try events.reduce(state) { try applying($0, $1, runId: runId) }
}

private func daemonEvents() throws -> [NumberedRunEvent] {
    var parser = ServerSentEventParser()
    return try parser.feed(daemonStream).map(numberedRunEvent(from:))
}

@Test func askingAddsTheQuestionAndAThinkingAnswer() {
    let state = asking(.empty, prompt: "Hava nasıl?", runId: "r1")
    #expect(state.messages.map(\.role) == [.owner, .lekas])
    #expect(state.messages[0].text == "Hava nasıl?")
    #expect(state.messages[1].outcome == .streaming)
    #expect(state.status == .thinking)
    #expect(state.activeRunId == "r1")
}

@Test func theStatusLineFollowsTheRun() throws {
    let events = try daemonEvents()
    var state = asking(.empty, prompt: "Hava nasıl?", runId: "r1")
    var lines: [ChatStatus?] = []
    for event in events {
        state = try applying(state, event, runId: "r1")
        lines.append(state.status)
    }
    let searching = ChatStatus.working("Web'de arıyor", target: nil)
    #expect(lines == [searching, searching, .thinking, .writing, .writing, nil])
    #expect(state.activeRunId == nil)
}

@Test func aFinishedRunShowsTheAnswerChipsAndCost() throws {
    let state = try folded(daemonEvents(), into: asking(.empty, prompt: "Hava nasıl?", runId: "r1"), runId: "r1")
    let answer = state.messages[1]
    #expect(answer.text == "Oulu'da -12 °C.")
    #expect(answer.tools == [ToolChip(id: "t1", tool: "WebSearch", summary: "{\"query\": \"hava Oulu\"}", progress: .succeeded)])
    #expect(answer.outcome == .answered(costUsd: 0.012))
    #expect(answer.lastSeq == 5)
}

@Test func replayedEventsAfterAResumeChangeNothing() throws {
    let events = try daemonEvents()
    let halfway = try folded(Array(events[0...3]), into: asking(.empty, prompt: "?", runId: "r1"), runId: "r1")
    let resumed = try folded(Array(events[2...]), into: halfway, runId: "r1")
    let straight = try folded(events, into: asking(.empty, prompt: "?", runId: "r1"), runId: "r1")
    #expect(resumed == straight)
}

@Test func aFailedRunKeepsWhatStreamedAndStopsItsTools() throws {
    let failure = RunFinished(ok: false, answer: "TimeoutError: step cut", turns: 0, durationMs: 0, costUsd: nil, sessionId: "")
    let events = [
        NumberedRunEvent(seq: 0, event: .tool(toolId: "t1", tool: "Bash", summary: "ls")),
        NumberedRunEvent(seq: 1, event: .delta(text: "Bakıyorum")),
        NumberedRunEvent(seq: 2, event: .finished(failure)),
    ]
    let state = try folded(events, into: asking(.empty, prompt: "?", runId: "r1"), runId: "r1")
    #expect(state.messages[1].text == "Bakıyorum")
    #expect(state.messages[1].tools.map(\.progress) == [.failed])
    #expect(state.messages[1].outcome == .failed(reason: "TimeoutError: step cut"))
    #expect(state.status == nil)
}

@Test func aLimitShowsWhenWorkResumes() throws {
    let limit = NumberedRunEvent(seq: 0, event: .limit(resetsAt: 1_765_000_000))
    let state = try applying(asking(.empty, prompt: "?", runId: "r1"), limit, runId: "r1")
    #expect(state.status == .waitingForLimit(resetsAt: 1_765_000_000))
}

@Test func anOlderRunFinishingLeavesTheActiveRunsStatusAlone() throws {
    let both = asking(asking(.empty, prompt: "bir", runId: "r1"), prompt: "iki", runId: "r2")
    let delta = NumberedRunEvent(seq: 0, event: .delta(text: "x"))
    let state = try applying(both, delta, runId: "r1")
    #expect(state.status == .thinking)
    #expect(state.activeRunId == "r2")
    #expect(state.messages[1].text == "x")
}

@Test func anEventForARunTheChatNeverStartedIsAnError() {
    let delta = NumberedRunEvent(seq: 0, event: .delta(text: "x"))
    #expect(throws: UnknownRunError(runId: "r9", seq: 0)) { try applying(.empty, delta, runId: "r9") }
}

@Test func theStatusLineSaysTheOwnerHoldsTheBrowserUntilTheyHandItBack() throws {
    let events = [
        NumberedRunEvent(seq: 0, event: .status(text: "Sayfayı açıyor", target: "duunitori.fi")),
        NumberedRunEvent(seq: 1, event: .held),
        NumberedRunEvent(seq: 2, event: .released),
    ]
    var state = asking(.empty, prompt: "?", runId: "r1")
    var lines: [ChatStatus?] = []
    for event in events {
        state = try applying(state, event, runId: "r1")
        lines.append(state.status)
    }
    #expect(lines == [.working("Sayfayı açıyor", target: "duunitori.fi"), .heldByOwner, .thinking])
    #expect(state.activeRunId == "r1")
    #expect(state.messages[1].text == "")
}
