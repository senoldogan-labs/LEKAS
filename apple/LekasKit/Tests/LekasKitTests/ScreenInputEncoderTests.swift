import Testing

@testable import LekasKit

private let page = ScreenSize(width: 1280, height: 720)
/// 1280x720 drawn 390 points wide, centred in a 390x844 portrait view.
private let portrait = ScreenRect(x: 0, y: 312.3125, width: 390, height: 219.375)

private func encoder(_ picture: ScreenRect = portrait, viewport: ScreenSize = page) throws -> ScreenInputEncoder {
    try ScreenInputEncoder(picture: picture, viewport: viewport)
}

private func center(of rect: ScreenRect) -> ScreenPoint {
    ScreenPoint(x: rect.x + rect.width / 2, y: rect.y + rect.height / 2)
}

// MARK: Where a touch lands

@Test func aTapAtTheMiddleOfThePictureAimsAtTheMiddleOfThePage() throws {
    let events = try encoder().events(for: .tap(at: center(of: portrait)))
    #expect(
        events == [
            .move(x: 0.5, y: 0.5),
            .down(x: 0.5, y: 0.5, button: .left, clicks: 1),
            .up(x: 0.5, y: 0.5, button: .left, clicks: 1),
        ])
}

@Test func theCornersOfThePictureAreTheCornersOfThePage() throws {
    let encoder = try encoder()
    let corners = [
        ScreenPoint(x: portrait.x, y: portrait.y),
        ScreenPoint(x: portrait.x + portrait.width, y: portrait.y + portrait.height),
    ]
    #expect(encoder.events(for: .hover(at: corners[0])) == [.move(x: 0, y: 0)])
    #expect(encoder.events(for: .hover(at: corners[1])) == [.move(x: 1, y: 1)])
}

@Test func theBarsAndTheOutsideAreNotThePage() throws {
    let encoder = try encoder()
    let outside = [
        ScreenPoint(x: 100, y: portrait.y - 0.01), ScreenPoint(x: 100, y: portrait.y + portrait.height + 0.01),
        ScreenPoint(x: -1, y: 400), ScreenPoint(x: 391, y: 400),
    ]
    for point in outside {
        for gesture in [ScreenGesture.hover(at: point), .tap(at: point), .doubleTap(at: point), .longPress(at: point)] {
            #expect(encoder.events(for: gesture) == [], "\(gesture)")
        }
        #expect(encoder.events(for: .drag(at: point, translation: ScreenVector(dx: 0, dy: -50))) == [])
    }
}

@Test func theSameSpotOnThePictureAimsTheSameInEitherOrientation() throws {
    let sideways = ScreenRect(x: 75.3, y: 0, width: 693.3, height: 390)
    for rect in [portrait, sideways] {
        let point = ScreenPoint(x: rect.x + rect.width * 0.75, y: rect.y + rect.height * 0.2)
        let events = try encoder(rect).events(for: .hover(at: point))
        guard case .move(let x, let y) = events.first else {
            Issue.record("no move for \(rect)")
            continue
        }
        #expect(near(x, 0.75) && near(y, 0.2))
    }
}

// MARK: Clicks

@Test func aDoubleTapIsTwoClicksCountedOneAndTwo() throws {
    let at = center(of: portrait)
    let kinds = try encoder().events(for: .doubleTap(at: at)).dropFirst()
    #expect(
        kinds == [
            .down(x: 0.5, y: 0.5, button: .left, clicks: 1), .up(x: 0.5, y: 0.5, button: .left, clicks: 1),
            .down(x: 0.5, y: 0.5, button: .left, clicks: 2), .up(x: 0.5, y: 0.5, button: .left, clicks: 2),
        ])
}

@Test func aLongPressIsARightClick() throws {
    let events = try encoder().events(for: .longPress(at: center(of: portrait)))
    #expect(
        events.dropFirst() == [
            .down(x: 0.5, y: 0.5, button: .right, clicks: 1), .up(x: 0.5, y: 0.5, button: .right, clicks: 1),
        ])
}

// MARK: Scrolling

@Test func draggingTheFingerUpScrollsThePageDown() throws {
    let drag = ScreenGesture.drag(at: center(of: portrait), translation: ScreenVector(dx: 0, dy: -10))
    let events = try encoder().events(for: drag)
    guard case .wheel(let x, let y, let dx, let dy)? = events.first, events.count == 1 else {
        Issue.record("expected one wheel, got \(events)")
        return
    }
    #expect(near(x, 0.5) && near(y, 0.5) && near(dx, 0))
    #expect(near(dy, 10 * 1280 / 390), "10 points are 32.8 CSS px when 1280 are drawn in 390")
}

@Test func theScaleIsCssPixelsPerPointOfThePictureOnEachAxis() throws {
    let big = ScreenRect(x: 0, y: 0, width: 1280, height: 720)
    let small = ScreenRect(x: 0, y: 0, width: 320, height: 180)
    let drag = ScreenGesture.drag(at: ScreenPoint(x: 5, y: 5), translation: ScreenVector(dx: 8, dy: 4))
    #expect(try encoder(big).events(for: drag) == [.wheel(x: 5.0 / 1280, y: 5.0 / 720, dx: -8, dy: -4)])
    #expect(try encoder(small).events(for: drag) == [.wheel(x: 5.0 / 320, y: 5.0 / 180, dx: -32, dy: -16)])
}

@Test func aDragThatDidNotMoveSendsNothing() throws {
    let still = ScreenGesture.drag(at: center(of: portrait), translation: ScreenVector(dx: 0, dy: 0))
    #expect(try encoder().events(for: still) == [])
}

@Test func aFlickSlowsDownAndStops() throws {
    let steps = try encoder().momentum(at: center(of: portrait), velocity: ScreenVector(dx: 0, dy: -2000))
    let distances = steps.compactMap { event -> Double? in
        if case .wheel(_, _, _, let dy) = event { dy } else { nil }
    }
    #expect(distances.count == steps.count && steps.count > 10 && steps.count <= 60)
    #expect(near(distances[0], 2000 / 60 * 1280 / 390), "the first step is one frame at the release speed")
    #expect(zip(distances, distances.dropFirst()).allSatisfy { $0 > $1 && $1 > 0 })
}

@Test func aFlickDownTheOtherWayAndSidewaysKeepsItsDirection() throws {
    let steps = try encoder().momentum(at: center(of: portrait), velocity: ScreenVector(dx: 900, dy: 500))
    guard case .wheel(_, _, let dx, let dy)? = steps.first else {
        Issue.record("no steps")
        return
    }
    #expect(dx < 0 && dy < 0)
}

@Test func noSpeedOrAFlickOffThePictureHasNoMomentum() throws {
    let encoder = try encoder()
    #expect(encoder.momentum(at: center(of: portrait), velocity: ScreenVector(dx: 0, dy: 0)) == [])
    #expect(encoder.momentum(at: center(of: portrait), velocity: ScreenVector(dx: 0, dy: -5)) == [])
    #expect(encoder.momentum(at: ScreenPoint(x: 5, y: 5), velocity: ScreenVector(dx: 0, dy: -2000)) == [])
}

@Test func aWildFlickNeverPassesTheDaemonsLimit() throws {
    let steps = try encoder().momentum(at: center(of: portrait), velocity: ScreenVector(dx: 0, dy: -5_000_000))
    #expect(steps.allSatisfy { if case .wheel(_, _, _, let dy) = $0 { abs(dy) <= 4000 } else { false } })
}

// MARK: Typing

@Test func typedTextAndKeysBecomeEvents() throws {
    let encoder = try encoder()
    #expect(encoder.events(for: .type("merhaba ğüşiöç")) == [.text("merhaba ğüşiöç")])
    #expect(encoder.events(for: .key(.enter)) == [.key("Enter")])
    #expect(encoder.events(for: .key(.backspace)) == [.key("Backspace")])
    #expect(encoder.events(for: .type("")) == [])
}

@Test func longTextIsCutIntoPiecesOfFiveHundredAndLosesNothing() throws {
    let text = String(repeating: "a", count: 1201) + "👨‍👩‍👧" + String(repeating: "ş", count: 499)
    let events = try encoder().events(for: .type(text))
    let pieces = events.compactMap { event -> String? in if case .text(let piece) = event { piece } else { nil } }
    #expect(pieces.count == events.count && pieces.allSatisfy { (1...500).contains($0.unicodeScalars.count) })
    #expect(pieces.joined() == text)
}
