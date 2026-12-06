import Foundation
import Testing

@testable import LekasKit

/// A picture's bytes that cannot be mistaken for text, and its base64 as the daemon sends it.
let pictureBytes = Data((0..<600).map { UInt8(truncatingIfNeeded: $0 &* 7) })

func frameJSON(
    width: Int = 1280, height: Int = 720, jpeg: String = pictureBytes.base64EncodedString()
) -> String {
    #"{"url":"https://example.com/a?b=1","title":"Başlık \"x\"","width":\#(width),"height":\#(height),"jpeg":"\#(jpeg)"}"#
}

/// Frames as the daemon writes them: pings between events, a frame, an idle, the hand-over and back.
func screenStream() -> String {
    ": ping\n\n"
        + "event: frame\ndata: \(frameJSON())\n\n"
        + "event: idle\ndata: {}\n\n"
        + ": ping\n\n"
        + "event: held\ndata: {\"by\":\"owner\"}\n\n"
        + "event: released\ndata: {\"by\":\"owner\"}\n\n"
}

@Test func everyEventKindOfTheScreenStreamDecodes() throws {
    var parser = ServerSentEventParser()
    let events = try parser.feed(screenStream()).map(screenEvent(from:))
    let frame = ScreenFrame(
        url: "https://example.com/a?b=1", title: "Başlık \"x\"", width: 1280, height: 720, jpeg: pictureBytes)
    #expect(events == [.frame(frame), .idle, .held(by: .owner), .released(by: .owner)])
}

@Test func aStreamCutAnywhereDecodesTheSameEvents() throws {
    let whole = screenStream()
    for size in [1, 7, 64, 1000] {
        var parser = ServerSentEventParser()
        var events: [ScreenEvent] = []
        var rest = Substring(whole)
        while !rest.isEmpty {
            events += try parser.feed(String(rest.prefix(size))).map(screenEvent(from:))
            rest = rest.dropFirst(size)
        }
        #expect(events.count == 4, "chunks of \(size)")
        guard case .frame(let frame) = events[0] else {
            Issue.record("the first event is not a frame (chunks of \(size))")
            continue
        }
        #expect(frame.jpeg == pictureBytes)
    }
}

@Test func theViewportIsInCssPixelsAndNotThePicturesPixels() throws {
    let frame = ServerSentEvent(event: "frame", data: frameJSON(width: 390, height: 844), id: nil)
    guard case .frame(let decoded) = try screenEvent(from: frame) else {
        Issue.record("not a frame")
        return
    }
    #expect((decoded.width, decoded.height) == (390, 844))
}

@Test func anUnknownEventNameIsAnErrorThatShowsTheFrame() {
    let frame = ServerSentEvent(event: "zoom", data: #"{"level":2}"#, id: nil)
    #expect {
        try screenEvent(from: frame)
    } throws: { error in
        String(describing: error).contains("event=zoom") && String(describing: error).contains(#"{"level":2}"#)
    }
}

@Test func aBrokenFrameIsAnErrorAndNeverAPartialPicture() {
    let broken = [
        frameJSON(width: 0),
        frameJSON(height: -5),
        frameJSON(jpeg: ""),
        frameJSON(jpeg: "not base64 !!"),
        #"{"url":"u","title":"t","width":10,"height":10}"#,
        "not json",
    ]
    for data in broken {
        let frame = ServerSentEvent(event: "frame", data: data, id: nil)
        #expect(throws: ScreenEventFrameError.self, "\(data.prefix(60))") { try screenEvent(from: frame) }
    }
}

@Test func aHandOverNeedsAKnownController() {
    for data in [#"{"by":"agent"}"#, "{}"] {
        let frame = ServerSentEvent(event: "held", data: data, id: nil)
        #expect(throws: ScreenEventFrameError.self, "\(data)") { try screenEvent(from: frame) }
    }
}

@Test func anErrorMessageKeepsOnlyTheStartOfAHugePicture() {
    let huge = String(repeating: "A", count: 400_000)
    let frame = ServerSentEvent(event: "frame", data: frameJSON(width: 0, jpeg: huge), id: nil)
    do {
        _ = try screenEvent(from: frame)
        Issue.record("a zero-width frame decoded")
    } catch {
        let message = String(describing: error)
        #expect(message.count < 1000)
        #expect(message.contains("400"))
        #expect(message.contains("characters)"))
    }
}
