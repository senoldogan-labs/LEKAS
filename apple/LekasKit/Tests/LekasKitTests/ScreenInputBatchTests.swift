import Foundation
import Testing

@testable import LekasKit

private let drawn = ScreenRect(x: 0, y: 0, width: 640, height: 360)
private let encoder = try! ScreenInputEncoder(picture: drawn, viewport: ScreenSize(width: 1280, height: 720))

@Test func manyEventsAreSplitIntoRequestsOfAtMostSixtyFourInOrder() {
    let taps = (0..<70).map { ScreenGesture.tap(at: ScreenPoint(x: Double($0), y: 10)) }
    let batches = encoder.batches(for: taps)
    let flat = batches.flatMap { $0 }
    #expect(flat.count == 70 * 3)
    #expect(batches.map(\.count) == [64, 64, 64, 18])
    #expect(flat == taps.flatMap { encoder.events(for: $0) })
}

@Test func noGesturesAndOnlyMissesMakeNoRequest() {
    #expect(encoder.batches(for: []) == [])
    #expect(encoder.batches(for: [.tap(at: ScreenPoint(x: -5, y: -5)), .type("")]) == [])
}

@Test func everyEventKindEncodesAsTheContractSays() throws {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys]
    let events: [ScreenInputEvent] = [
        .move(x: 0.5, y: 0.25),
        .down(x: 0.5, y: 0.25, button: .left, clicks: 2),
        .up(x: 0.5, y: 0.25, button: .right, clicks: 1),
        .wheel(x: 0.5, y: 0.25, dx: 0, dy: 120.5),
        .key("Shift+Tab"),
        .text("a\"b"),
    ]
    let json = try events.map { String(decoding: try encoder.encode($0), as: UTF8.self) }
    #expect(
        json == [
            #"{"kind":"move","x":0.5,"y":0.25}"#,
            #"{"button":"left","clicks":2,"kind":"down","x":0.5,"y":0.25}"#,
            #"{"button":"right","clicks":1,"kind":"up","x":0.5,"y":0.25}"#,
            #"{"dx":0,"dy":120.5,"kind":"wheel","x":0.5,"y":0.25}"#,
            #"{"key":"Shift+Tab","kind":"key"}"#,
            #"{"kind":"text","text":"a\"b"}"#,
        ])
}
