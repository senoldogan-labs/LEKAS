import Foundation
import Testing

@testable import LekasKit

/// Frames exactly as src/lekas/server/sse.py writes them.
let daemonStream = """
    id: 0
    event: status
    data: {"kind":"status","text":"Web'de arıyor"}

    id: 1
    event: tool
    data: {"kind":"tool","tool_id":"t1","tool":"WebSearch","summary":"{\\"query\\": \\"hava Oulu\\"}"}

    id: 2
    event: tool_done
    data: {"kind":"tool_done","tool_id":"t1","ok":true}

    id: 3
    event: delta
    data: {"kind":"delta","text":"Oulu'da "}

    id: 4
    event: delta
    data: {"kind":"delta","text":"-12 °C."}

    id: 5
    event: finished
    data: {"kind":"finished","ok":true,"answer":"Oulu'da -12 °C.","turns":2,"duration_ms":5300,"cost_usd":0.012,"session_id":"s1"}


    """

@Test func everyEventKindOfTheDaemonDecodes() throws {
    var parser = ServerSentEventParser()
    let events = try parser.feed(daemonStream).map(numberedRunEvent(from:))
    #expect(events.map(\.seq) == [0, 1, 2, 3, 4, 5])
    #expect(events[0].event == .status(text: "Web'de arıyor"))
    #expect(events[1].event == .tool(toolId: "t1", tool: "WebSearch", summary: "{\"query\": \"hava Oulu\"}"))
    #expect(events[2].event == .toolDone(toolId: "t1", ok: true))
    let finished = RunFinished(ok: true, answer: "Oulu'da -12 °C.", turns: 2, durationMs: 5300, costUsd: 0.012, sessionId: "s1")
    #expect(events[5].event == .finished(finished))
}

@Test func aLimitWithoutAResetTimeDecodes() throws {
    let frame = ServerSentEvent(event: "limit", data: #"{"kind":"limit","resets_at":null}"#, id: "9")
    #expect(try numberedRunEvent(from: frame) == NumberedRunEvent(seq: 9, event: .limit(resetsAt: nil)))
}

@Test func anUnknownKindIsAnErrorThatShowsTheFrame() {
    let frame = ServerSentEvent(event: "vote", data: #"{"kind":"vote"}"#, id: "2")
    #expect {
        try numberedRunEvent(from: frame)
    } throws: { error in
        String(describing: error).contains(#"data={"kind":"vote"}"#)
    }
}

@Test func aFrameWithoutASequenceNumberIsAnError() {
    let frame = ServerSentEvent(event: "delta", data: #"{"kind":"delta","text":"a"}"#, id: nil)
    #expect(throws: RunEventFrameError.self) { try numberedRunEvent(from: frame) }
}

@Test func runSummariesDecodeFromTheRestApi() throws {
    let json = #"[{"run_id":"r1","prompt":"merhaba","started_at":1765000000.5,"state":"done"}]"#
    let runs = try JSONDecoder().decode([RunSummary].self, from: Data(json.utf8))
    #expect(runs == [RunSummary(runId: "r1", prompt: "merhaba", startedAt: 1_765_000_000.5, state: .done)])
}
