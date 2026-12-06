import Testing

@testable import LekasKit

func near(_ a: Double, _ b: Double) -> Bool { abs(a - b) < 1e-9 }

private let page = ScreenSize(width: 1280, height: 720)

@Test func aWidePictureInATallViewHasBarsAboveAndBelow() throws {
    let rect = try #require(aspectFit(page, in: ScreenSize(width: 390, height: 844)))
    #expect(near(rect.x, 0) && near(rect.width, 390))
    #expect(near(rect.height, 219.375) && near(rect.y, (844 - 219.375) / 2))
}

@Test func turningThePhoneSidewaysMovesTheBarsToTheSides() throws {
    let rect = try #require(aspectFit(page, in: ScreenSize(width: 844, height: 390)))
    #expect(near(rect.height, 390) && near(rect.y, 0))
    #expect(near(rect.width, 390 * 1280 / 720) && near(rect.x, (844 - 390 * 1280 / 720) / 2))
}

@Test func aViewOfTheSameProportionsIsFilled() throws {
    let rect = try #require(aspectFit(page, in: ScreenSize(width: 640, height: 360)))
    #expect(rect == ScreenRect(x: 0, y: 0, width: 640, height: 360))
}

@Test func anEmptySizeHasNoPlace() {
    #expect(aspectFit(page, in: ScreenSize(width: 0, height: 844)) == nil)
    #expect(aspectFit(ScreenSize(width: 1280, height: 0), in: ScreenSize(width: 390, height: 844)) == nil)
}

@Test func anEncoderNeedsAPictureAndAViewportWithArea() {
    let flat = ScreenRect(x: 0, y: 0, width: 100, height: 0)
    #expect(throws: ScreenInputGeometryError.self) { try ScreenInputEncoder(picture: flat, viewport: page) }
    let drawn = ScreenRect(x: 0, y: 0, width: 100, height: 56)
    #expect(throws: ScreenInputGeometryError.self) {
        try ScreenInputEncoder(picture: drawn, viewport: ScreenSize(width: 0, height: 720))
    }
}
