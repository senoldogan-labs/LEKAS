/// What the owner does on the picture, in view points. The view reports these; it does no maths.
public enum ScreenGesture: Equatable, Sendable {
    /// The pointer moved over the picture (Mac).
    case hover(at: ScreenPoint)
    case tap(at: ScreenPoint)
    case doubleTap(at: ScreenPoint)
    /// A long press is a right click.
    case longPress(at: ScreenPoint)
    /// A step of a one-finger drag: the finger moved by `translation` since the last step.
    case drag(at: ScreenPoint, translation: ScreenVector)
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
    /// The daemon takes a wheel delta of at most 4000 CSS px per event.
    public static let maxWheel = 4000.0
    /// The daemon takes 1...500 characters per text event.
    public static let maxText = 500
    /// Send one `momentum` step per interval.
    public static let momentumInterval = 1.0 / 60
    private static let momentumDecay = 0.95
    private static let momentumSteps = 60
    private static let momentumFloor = 0.5

    public let picture: ScreenRect
    public let viewport: ScreenSize

    public init(picture: ScreenRect, viewport: ScreenSize) throws {
        guard picture.width > 0, picture.height > 0, viewport.isPositive else {
            throw ScreenInputGeometryError(picture: picture, viewport: viewport)
        }
        self.picture = picture
        self.viewport = viewport
    }

    /// The requests' event lists for gestures that piled up while the last request was in flight, in order: runs of
    /// moves become the last move, runs of wheels one wheel, and no list is longer than `maxBatch`.
    public func batches(for gestures: [ScreenGesture]) -> [[ScreenInputEvent]] {
        let events = coalesced(gestures.flatMap(events(for:)))
        return stride(from: 0, to: events.count, by: Self.maxBatch).map {
            Array(events[$0..<min($0 + Self.maxBatch, events.count)])
        }
    }

    /// The wheel steps of a flick after the finger lifts with `velocity` (view points per second): a scroll that
    /// slows down. The browser has no inertia of its own, so the caller sends one step per `momentumInterval`.
    public func momentum(at point: ScreenPoint, velocity: ScreenVector) -> [ScreenInputEvent] {
        guard let place = fraction(of: point) else { return [] }
        var steps: [ScreenInputEvent] = []
        var speed = velocity
        for _ in 0..<Self.momentumSteps {
            let dx = pageDistance(-speed.dx * Self.momentumInterval, along: viewport.width / picture.width)
            let dy = pageDistance(-speed.dy * Self.momentumInterval, along: viewport.height / picture.height)
            if max(abs(dx), abs(dy)) < Self.momentumFloor { break }
            steps.append(.wheel(x: place.x, y: place.y, dx: dx, dy: dy))
            speed = ScreenVector(dx: speed.dx * Self.momentumDecay, dy: speed.dy * Self.momentumDecay)
        }
        return steps
    }

    func events(for gesture: ScreenGesture) -> [ScreenInputEvent] {
        switch gesture {
        case .hover(let point): return fraction(of: point).map { [.move(x: $0.x, y: $0.y)] } ?? []
        case .tap(let point): return click(at: point, button: .left, count: 1)
        case .doubleTap(let point): return click(at: point, button: .left, count: 2)
        case .longPress(let point): return click(at: point, button: .right, count: 1)
        case .drag(let point, let translation): return scroll(at: point, by: translation)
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

    /// The finger drags the page along with it: moving up scrolls down, so the wheel goes the other way.
    private func scroll(at point: ScreenPoint, by translation: ScreenVector) -> [ScreenInputEvent] {
        guard let place = fraction(of: point), translation.dx != 0 || translation.dy != 0 else { return [] }
        return wheels(
            x: place.x, y: place.y,
            dx: -translation.dx * viewport.width / picture.width, dy: -translation.dy * viewport.height / picture.height
        )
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

    private func pageDistance(_ points: Double, along scale: Double) -> Double {
        min(Self.maxWheel, max(-Self.maxWheel, points * scale))
    }
}

/// Wheel events that add up to the delta, none past the daemon's limit.
func wheels(x: Double, y: Double, dx: Double, dy: Double) -> [ScreenInputEvent] {
    let parts = max(1, Int((max(abs(dx), abs(dy)) / ScreenInputEncoder.maxWheel).rounded(.up)))
    return Array(repeating: .wheel(x: x, y: y, dx: dx / Double(parts), dy: dy / Double(parts)), count: parts)
}

/// Adjacent moves collapse to the last, adjacent wheels to one that carries their sum at the last position.
func coalesced(_ events: [ScreenInputEvent]) -> [ScreenInputEvent] {
    var result: [ScreenInputEvent] = []
    for event in events {
        switch (result.last, event) {
        case (.move?, .move):
            result[result.count - 1] = event
        case (.wheel?, .wheel(let x, let y, var dx, var dy)):
            while case .wheel(_, _, let earlierDx, let earlierDy)? = result.last {
                dx += earlierDx
                dy += earlierDy
                result.removeLast()
            }
            result += wheels(x: x, y: y, dx: dx, dy: dy)
        default:
            result.append(event)
        }
    }
    return result
}
