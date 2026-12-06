import Foundation

/// One picture of the agent's browser, as `event: frame` of `GET /runs/{id}/screen` carries it.
/// `width` and `height` are the page viewport in CSS px (what input coordinates are scaled by), not the JPEG's pixels.
public struct ScreenFrame: Equatable, Sendable, Decodable {
    public let url: String
    public let title: String
    public let width: Int
    public let height: Int
    public let jpeg: Data

    public init(url: String, title: String, width: Int, height: Int, jpeg: Data) {
        self.url = url
        self.title = title
        self.width = width
        self.height = height
        self.jpeg = jpeg
    }

    enum CodingKeys: String, CodingKey {
        case url, title, width, height, jpeg
    }

    /// Decodes the base64 `jpeg` into bytes right here, once, so the main actor only ever sees ready bytes.
    /// A zero-sized viewport or an empty picture is an error: nothing could be drawn or aimed at.
    public init(from decoder: any Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        url = try fields.decode(String.self, forKey: .url)
        title = try fields.decode(String.self, forKey: .title)
        width = try fields.decode(Int.self, forKey: .width)
        height = try fields.decode(Int.self, forKey: .height)
        jpeg = try fields.decode(Data.self, forKey: .jpeg)
        if width <= 0 || height <= 0 {
            throw DecodingError.dataCorruptedError(
                forKey: .width, in: fields, debugDescription: "the viewport must be positive, got \(width)x\(height)")
        }
        if jpeg.isEmpty {
            throw DecodingError.dataCorruptedError(forKey: .jpeg, in: fields, debugDescription: "the picture is empty")
        }
    }
}
