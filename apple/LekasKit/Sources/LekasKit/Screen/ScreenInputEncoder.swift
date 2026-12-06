/// What the owner does on the picture, in view points. The view reports these; it does no maths.
public enum ScreenGesture: Equatable, Sendable {
    /// The pointer moved over the picture (Mac).
    case hover(at: ScreenPoint)
    case tap(at: ScreenPoint)
    case doubleTap(at: ScreenPoint)
    /// A long press is a right click.
    case longPress(at: ScreenPoint)
    case type(String)
    case key(ScreenKey)
}

/// The keys a phone keyboard has that `type` cannot say.
public enum ScreenKey: String, Equatable, Sendable {
    case enter = "Enter"
    case backspace = "Backspace"
}

/// A picture or a viewport with no area: nothing can be aimed at it.
public struct ScreenInputGeometryError: Error, Equatable, CustomStringConvertible {
    public let picture: ScreenRect
    public let viewport: ScreenSize

    public var description: String {
        "cannot aim input: picture \(picture), page viewport \(viewport) must have an area"
    }
}

/// Turns gestures on the drawn picture into the page input the daemon takes. Pure: it knows where the picture is
/// drawn (`picture`, view points) and how big the page is (`viewport`, the frame's CSS px), nothing else.
public struct ScreenInputEncoder: Equatable, Sendable {
    /// The daemon takes 1...64 events per request.
    public static let maxBatch = 64
    /// The daemon takes 1...500 characters per text event.
    public static let maxText = 500

    public let picture: ScreenRect
    public let viewport: ScreenSize

    public init(picture: ScreenRect, viewport: ScreenSize) throws {
        guard picture.width > 0, picture.height > 0, viewport.isPositive else {
            throw ScreenInputGeometryError(picture: picture, viewport: viewport)
        }
        self.picture = picture
        self.viewport = viewport
    }

    /// The requests' event lists for gestures that piled up while the last request was in flight, in order, none
    /// longer than `maxBatch`.
    public func batches(for gestures: [ScreenGesture]) -> [[ScreenInputEvent]] {
        let events = gestures.flatMap(events(for:))
        return stride(from: 0, to: events.count, by: Self.maxBatch).map {
            Array(events[$0..<min($0 + Self.maxBatch, events.count)])
        }
    }

    func events(for gesture: ScreenGesture) -> [ScreenInputEvent] {
        switch gesture {
        case .hover(let point): return fraction(of: point).map { [.move(x: $0.x, y: $0.y)] } ?? []
        case .tap(let point): return click(at: point, button: .left, count: 1)
        case .doubleTap(let point): return click(at: point, button: .left, count: 2)
        case .longPress(let point): return click(at: point, button: .right, count: 1)
        case .type(let text): return typed(text)
        case .key(let key): return [.key(key.rawValue)]
        }
    }

    /// Where `point` is on the picture as fractions 0...1, or nil when it is outside the picture.
    func fraction(of point: ScreenPoint) -> (x: Double, y: Double)? {
        guard picture.contains(point) else { return nil }
        return (
            min(1, max(0, (point.x - picture.x) / picture.width)),
            min(1, max(0, (point.y - picture.y) / picture.height))
        )
    }

    private func click(at point: ScreenPoint, button: MouseButton, count: Int) -> [ScreenInputEvent] {
        guard let place = fraction(of: point) else { return [] }
        let presses = (1...count).flatMap { clicks in
            [
                ScreenInputEvent.down(x: place.x, y: place.y, button: button, clicks: clicks),
                .up(x: place.x, y: place.y, button: button, clicks: clicks),
            ]
        }
        return [.move(x: place.x, y: place.y)] + presses
    }

    /// Split into events the daemon accepts; splitting a grapheme between two events types the same text.
    private func typed(_ text: String) -> [ScreenInputEvent] {
        let scalars = Array(text.unicodeScalars)
        return stride(from: 0, to: scalars.count, by: Self.maxText).map {
            var piece = String.UnicodeScalarView()
            piece.append(contentsOf: scalars[$0..<min($0 + Self.maxText, scalars.count)])
            return .text(String(piece))
        }
    }
}
