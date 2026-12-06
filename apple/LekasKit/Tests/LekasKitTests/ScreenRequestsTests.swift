import Foundation
import Testing

@testable import LekasKit

@Test func theFourRequestsGoToTheContractsPaths() throws {
    let stream = try ScreenRequests.stream(runId: "r1")
    #expect((stream.method, stream.path) == (.get, "/runs/r1/screen"))
    #expect(stream.headers == ["Accept": "text/event-stream"] && stream.body == nil)
    let takeover = try ScreenRequests.takeover(runId: "r1")
    #expect((takeover.method, takeover.path, takeover.body) == (.post, "/runs/r1/takeover", nil))
    let handback = try ScreenRequests.handback(runId: "r1")
    #expect((handback.method, handback.path, handback.body) == (.post, "/runs/r1/handback", nil))
    let input = try ScreenRequests.input(runId: "r1", events: [.key("Enter")])
    #expect((input.method, input.path) == (.post, "/runs/r1/input"))
    #expect(input.headers == ["Content-Type": "application/json"])
}

@Test func theInputBodyIsTheEventsAsJson() throws {
    let events: [ScreenInputEvent] = [.move(x: 0.5, y: 0.5), .text("a")]
    let body = try #require(try ScreenRequests.input(runId: "r1", events: events).body)
    #expect(
        String(decoding: body, as: UTF8.self)
            == #"{"events":[{"kind":"move","x":0.5,"y":0.5},{"kind":"text","text":"a"}]}"#)
    let parsed = try #require(try JSONSerialization.jsonObject(with: body) as? [String: [[String: Any]]])
    #expect(parsed["events"]?.count == 2)
}

@Test func theDaemonTakesOneToSixtyFourEvents() throws {
    let one = ScreenInputEvent.key("Enter")
    #expect(throws: ScreenRequestError.self) { try ScreenRequests.input(runId: "r1", events: []) }
    #expect(throws: ScreenRequestError.self) {
        try ScreenRequests.input(runId: "r1", events: Array(repeating: one, count: 65))
    }
    _ = try ScreenRequests.input(runId: "r1", events: Array(repeating: one, count: 64))
}

@Test func aRunIdCannotEscapeItsPathSegment() throws {
    #expect(try ScreenRequests.takeover(runId: "a/b?c d").path == "/runs/a%2Fb%3Fc%20d/takeover")
    #expect(throws: ScreenRequestError.self) { try ScreenRequests.takeover(runId: "") }
}

@Test func theThreeAnswersDecode() throws {
    let ok = { (json: String) in DaemonResponse(status: 200, body: Data(json.utf8)) }
    let request = try ScreenRequests.takeover(runId: "r1")
    #expect(
        try screenResult(TakeoverResult.self, for: request, response: ok(#"{"held":true,"url":"https://a.b/"}"#))
            == TakeoverResult(held: true, url: "https://a.b/"))
    #expect(
        try screenResult(TakeoverResult.self, for: request, response: ok(#"{"held":true,"url":null}"#))
            == TakeoverResult(held: true, url: nil))
    #expect(
        try screenResult(HandbackResult.self, for: request, response: ok(#"{"held":false}"#))
            == HandbackResult(held: false))
    let input = ok(#"{"accepted":3,"url":"https://a.b/c","width":1280,"height":720}"#)
    #expect(
        try screenResult(InputResult.self, for: request, response: input)
            == InputResult(accepted: 3, url: "https://a.b/c", width: 1280, height: 720))
}

@Test func aRefusalNamesTheRequestTheStatusAndTheBody() throws {
    let request = try ScreenRequests.input(runId: "r1", events: [.key("Enter")])
    let refusal = DaemonResponse(status: 409, body: Data(#"{"detail":"not held"}"#.utf8))
    #expect {
        try screenResult(InputResult.self, for: request, response: refusal)
    } throws: { error in
        let message = String(describing: error)
        return message.contains("POST /runs/r1/input") && message.contains("409")
            && message.contains(#"{"detail":"not held"}"#)
    }
}

@Test func anAnswerThatIsNotTheExpectedJsonIsAnError() throws {
    let request = try ScreenRequests.handback(runId: "r1")
    for body in ["", "{}", "not json"] {
        let answer = DaemonResponse(status: 200, body: Data(body.utf8))
        #expect(throws: ScreenResponseError.self, "\(body)") {
            try screenResult(HandbackResult.self, for: request, response: answer)
        }
    }
}
