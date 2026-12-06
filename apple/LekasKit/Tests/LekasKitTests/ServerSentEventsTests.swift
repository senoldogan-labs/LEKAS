import Testing

@testable import LekasKit

@Test func anEventSplitAcrossChunksArrivesWhole() {
    var parser = ServerSentEventParser()
    #expect(parser.feed("event: status\nda").isEmpty)
    #expect(parser.feed("ta: Araştırıyor\n\n") == [ServerSentEvent(event: "status", data: "Araştırıyor", id: nil)])
}

@Test func dataLinesJoinAndCommentsAreSkipped() {
    var parser = ServerSentEventParser()
    let events = parser.feed(": keep-alive\r\nid: 7\r\ndata: a\r\ndata: b\r\n\r\n")
    #expect(events == [ServerSentEvent(event: "message", data: "a\nb", id: "7")])
}

@Test func theLastIdCarriesOverToLaterEvents() {
    var parser = ServerSentEventParser()
    let events = parser.feed("id: 3\ndata: x\n\ndata: y\n\n")
    #expect(events.map(\.id) == ["3", "3"])
}

@Test func aCarriageReturnAndItsLineFeedMayArriveInDifferentChunks() {
    var parser = ServerSentEventParser()
    #expect(parser.feed("data: a\r").isEmpty)
    #expect(parser.feed("\ndata: b\r\n\r").isEmpty)
    #expect(parser.feed("\n") == [ServerSentEvent(event: "message", data: "a\nb", id: nil)])
}

@Test func aVeryLongLineInSmallChunksStaysLinear() {
    // Rescanning the open line on every chunk would take minutes here; a single pass takes milliseconds.
    let line = "data: " + String(repeating: "A", count: 2_000_000) + "\n\n"
    var parser = ServerSentEventParser()
    var events: [ServerSentEvent] = []
    var rest = Substring(line)
    let elapsed = ContinuousClock().measure {
        while !rest.isEmpty {
            events += parser.feed(String(rest.prefix(1024)))
            rest = rest.dropFirst(1024)
        }
    }
    #expect(events.count == 1)
    #expect(events.first?.data.count == 2_000_000)
    #expect(elapsed < .seconds(10))
}
