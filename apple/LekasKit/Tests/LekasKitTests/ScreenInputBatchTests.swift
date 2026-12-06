import Foundation
import Testing

@testable import LekasKit

private let drawn = ScreenRect(x: 0, y: 0, width: 640, height: 360)
private let encoder = try! ScreenInputEncoder(picture: drawn, viewport: ScreenSize(width: 1280, height: 720))

private func hover(_ x: Double) -> ScreenGesture { .hover(at: ScreenPoint(x: x, y: 100)) }

private func drag(_ dy: Double) -> ScreenGesture {
    .drag(at: ScreenPoint(x: 320, y: 180), translation: ScreenVector(dx: 0, dy: dy))
}

@Test func aRunOfMovesBecomesTheLastMove() {
    let batches = encoder.batches(for: (1...100).map { hover(Double($0)) })
    #expect(batches == [[.move(x: 100.0 / 640, y: 100.0 / 360)]])
}

@Test func aRunOfDragStepsBecomesOneWheelWithTheirSum() {
    let batches = encoder.batches(for: [drag(-5), drag(-3), drag(2)])
    #expect(batches == [[.wheel(x: 0.5, y: 0.5, dx: 0, dy: 12)]])
}

@Test func aSumPastTheLimitIsSplitAndKeepsItsTotal() {
    let batches = encoder.batches(for: [drag(-2000), drag(-2000), drag(-1000)])
    let wheels = batches.flatMap { $0 }
    #expect(wheels.count == 3)
    var total = 0.0
    for case .wheel(_, _, _, let dy) in wheels {
        #expect(abs(dy) <= 4000)
        total += dy
    }
    #expect(near(total, 10_000))
    #expect(encoder.batches(for: [drag(-2000), drag(-2000), drag(-1000), drag(500)]).flatMap { $0 }.count == 3)
}

@Test func aClickKeepsTheMovesAndWheelsOnEitherSideOfItApart() {
    let tap = ScreenGesture.tap(at: ScreenPoint(x: 64, y: 36))
    let moves = encoder.batches(for: [hover(5), tap, hover(6)]).flatMap { $0 }
    // The move before the tap is the tap's own move; the one after it stays.
    #expect(
        moves == [
            .move(x: 0.1, y: 0.1), .down(x: 0.1, y: 0.1, button: .left, clicks: 1),
            .up(x: 0.1, y: 0.1, button: .left, clicks: 1),
            .move(x: 6.0 / 640, y: 100.0 / 360),
        ])
    let wheels = encoder.batches(for: [drag(-5), .key(.enter), drag(-5)]).flatMap { $0 }
    #expect(wheels.count == 3)
}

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
