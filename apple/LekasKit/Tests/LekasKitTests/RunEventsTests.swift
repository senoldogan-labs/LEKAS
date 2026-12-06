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
    #expect(events[0].event == .status(text: "Web'de arıyor", target: nil))
    #expect(events[1].event == .tool(toolId: "t1", tool: "WebSearch", summary: "{\"query\": \"hava Oulu\"}"))
    #expect(events[2].event == .toolDone(toolId: "t1", ok: true))
    let finished = RunFinished(ok: true, answer: "Oulu'da -12 °C.", turns: 2, durationMs: 5300, costUsd: 0.012, sessionId: "s1")
    #expect(events[5].event == .finished(finished))
}

@Test func aLimitWithoutAResetTimeDecodes() throws {
    let frame = ServerSentEvent(event: "limit", data: #"{"kind":"limit","resets_at":null}"#, id: "9")
    #expect(try numberedRunEvent(from: frame) == NumberedRunEvent(seq: 9, event: .limit(resetsAt: nil)))
}

@Test func aFrameWithoutASequenceNumberIsAnError() {
    let frame = ServerSentEvent(event: "delta", data: #"{"kind":"delta","text":"a"}"#, id: nil)
    #expect(throws: RunEventFrameError.self) { try numberedRunEvent(from: frame) }
}

@Test func theOwnerTakingOverAndHandingBackDecode() throws {
    let held = ServerSentEvent(event: "held", data: #"{"kind":"held","by":"owner"}"#, id: "7")
    let released = ServerSentEvent(event: "released", data: #"{"kind":"released"}"#, id: "8")
    #expect(try numberedRunEvent(from: held) == NumberedRunEvent(seq: 7, event: .held))
    #expect(try numberedRunEvent(from: released) == NumberedRunEvent(seq: 8, event: .released))
}

@Test func aStatusCarriesItsTargetWhenTheDaemonNamesOne() throws {
    var parser = ServerSentEventParser()
    let frame = """
        id: 3
        event: status
        data: {"kind":"status","text":"Sayfa açılıyor","target":"duunitori.fi"}


        """
    let events = try parser.feed(frame).map(numberedRunEvent(from:))
    #expect(events.map(\.event) == [.status(text: "Sayfa açılıyor", target: "duunitori.fi")])
}

@Test func aMessageTakenInAndOneDroppedDecode() throws {
    let taken = ServerSentEvent(event: "steered", data: #"{"kind":"steered","text":"Sadece Oulu"}"#, id: "9")
    let dropped = ServerSentEvent(event: "steer_dropped", data: #"{"kind":"steer_dropped","text":"Bir de Kemi"}"#, id: "12")
    #expect(try numberedRunEvent(from: taken) == NumberedRunEvent(seq: 9, event: .steered(text: "Sadece Oulu")))
    #expect(try numberedRunEvent(from: dropped) == NumberedRunEvent(seq: 12, event: .steerDropped(text: "Bir de Kemi")))
}

@Test func aKindThisBuildDoesNotKnowKeepsItsPlaceAndChangesNothing() throws {
    var parser = ServerSentEventParser()
    let frames = parser.feed("id: 0\nevent: delta\ndata: {\"kind\":\"delta\",\"text\":\"Merhaba\"}\n\nid: 1\nevent: thinking_v9\ndata: {\"kind\":\"thinking_v9\",\"text\":\"…\"}\n\n")
    let events = try frames.map(numberedRunEvent(from:))
    #expect(events[1] == NumberedRunEvent(seq: 1, event: .unknown(kind: "thinking_v9")))
    var state = asking(.empty, prompt: "Selam", runId: "r1")
    for event in events {
        guard case .applied(let next) = try applying(state, event, runId: "r1") else {
            Issue.record("event \(event.seq) was not applied")
            return
        }
        state = next
    }
    #expect(state.messages[1].text == "Merhaba")
    #expect(state.messages[1].lastSeq == 1)
    #expect(state.status == .writing)
}
