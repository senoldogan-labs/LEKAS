public enum MouseButton: String, Equatable, Sendable, Encodable {
    case left, right
}

/// One input event of `POST /runs/{id}/input`. `x` and `y` are fractions 0...1 of the picture, so they stay right
/// when the picture is scaled; wheel deltas are CSS px of the page.
public enum ScreenInputEvent: Equatable, Sendable {
    case move(x: Double, y: Double)
    case down(x: Double, y: Double, button: MouseButton, clicks: Int)
    case up(x: Double, y: Double, button: MouseButton, clicks: Int)
    case wheel(x: Double, y: Double, dx: Double, dy: Double)
    /// A Playwright key name: "Enter", "Backspace", "Shift+Tab".
    case key(String)
    case text(String)
}

extension ScreenInputEvent: Encodable {
    enum CodingKeys: String, CodingKey {
        case kind, x, y, button, clicks, dx, dy, key, text
    }

    public func encode(to encoder: any Encoder) throws {
        var fields = encoder.container(keyedBy: CodingKeys.self)
        switch self {
        case .move(let x, let y):
            try fields.encode("move", forKey: .kind)
            try fields.encode(x, forKey: .x)
            try fields.encode(y, forKey: .y)
        case .down(let x, let y, let button, let clicks):
            try fields.encode("down", forKey: .kind)
            try encodeClick(x, y, button, clicks, into: &fields)
        case .up(let x, let y, let button, let clicks):
            try fields.encode("up", forKey: .kind)
            try encodeClick(x, y, button, clicks, into: &fields)
        case .wheel(let x, let y, let dx, let dy):
            try fields.encode("wheel", forKey: .kind)
            try fields.encode(x, forKey: .x)
            try fields.encode(y, forKey: .y)
            try fields.encode(dx, forKey: .dx)
            try fields.encode(dy, forKey: .dy)
        case .key(let key):
            try fields.encode("key", forKey: .kind)
            try fields.encode(key, forKey: .key)
        case .text(let text):
            try fields.encode("text", forKey: .kind)
            try fields.encode(text, forKey: .text)
        }
    }

    private func encodeClick(
        _ x: Double, _ y: Double, _ button: MouseButton, _ clicks: Int,
        into fields: inout KeyedEncodingContainer<CodingKeys>
    ) throws {
        try fields.encode(x, forKey: .x)
        try fields.encode(y, forKey: .y)
        try fields.encode(button, forKey: .button)
        try fields.encode(clicks, forKey: .clicks)
    }
}
