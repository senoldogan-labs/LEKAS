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
