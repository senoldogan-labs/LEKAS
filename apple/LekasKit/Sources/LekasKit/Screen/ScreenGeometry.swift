/// A point in the view's own coordinates (points, origin top left).
public struct ScreenPoint: Equatable, Sendable {
    public var x: Double
    public var y: Double

    public init(x: Double, y: Double) {
        self.x = x
        self.y = y
    }
}

/// A movement in view points.
public struct ScreenVector: Equatable, Sendable {
    public var dx: Double
    public var dy: Double

    public init(dx: Double, dy: Double) {
        self.dx = dx
        self.dy = dy
    }
}

public struct ScreenSize: Equatable, Sendable {
    public var width: Double
    public var height: Double

    public init(width: Double, height: Double) {
        self.width = width
        self.height = height
    }

    var isPositive: Bool { width > 0 && height > 0 }
}

public struct ScreenRect: Equatable, Sendable {
    public var x: Double
    public var y: Double
    public var width: Double
    public var height: Double

    public init(x: Double, y: Double, width: Double, height: Double) {
        self.x = x
        self.y = y
        self.width = width
        self.height = height
    }

    /// Edges count as inside: a tap on the picture's last pixel is a tap on the page.
    func contains(_ point: ScreenPoint) -> Bool {
        point.x >= x && point.x <= x + width && point.y >= y && point.y <= y + height
    }
}

/// Where a picture of `picture`'s proportions is drawn when it is scaled to fit inside `container` and centred
/// (the bars on the long sides are letterboxing). Nil while either size is empty, e.g. before the first layout.
public func aspectFit(_ picture: ScreenSize, in container: ScreenSize) -> ScreenRect? {
    guard picture.isPositive, container.isPositive else { return nil }
    let scale = min(container.width / picture.width, container.height / picture.height)
    let width = picture.width * scale
    let height = picture.height * scale
    return ScreenRect(
        x: (container.width - width) / 2, y: (container.height - height) / 2, width: width, height: height)
}
