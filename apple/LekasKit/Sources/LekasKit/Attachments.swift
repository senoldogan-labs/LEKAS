import Foundation

/// What `GET /health` says (`Health` in src/lekas/core/models.py). `attachments` is true once the daemon takes
/// uploads (`POST /attachments`); a daemon that leaves it out does not, and the app hides "+".
public struct DaemonHealth: Equatable, Sendable, Decodable {
    public let version: String
    public let acceptsAttachments: Bool

    public init(version: String, acceptsAttachments: Bool) {
        self.version = version
        self.acceptsAttachments = acceptsAttachments
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        version = try container.decode(String.self, forKey: .version)
        acceptsAttachments = try container.decodeIfPresent(Bool.self, forKey: .attachments) == true
    }

    enum CodingKeys: String, CodingKey {
        case version, attachments
    }
}

/// The body of `GET /health`.
public func daemonHealth(from body: Data) throws -> DaemonHealth {
    try JSONDecoder().decode(DaemonHealth.self, from: body)
}

/// A file the daemon keeps after `POST /attachments` (201): a new run names it by `id`.
public struct UploadedAttachment: Equatable, Sendable, Decodable {
    public let id: String
    public let name: String
    public let mime: String
    public let size: Int
}

/// A file that cannot be uploaded because the daemon would refuse it.
public struct AttachmentRequestError: Error, Equatable, CustomStringConvertible {
    public let reason: String

    public var description: String { "bad attachment upload: \(reason)" }
}

public enum AttachmentRequests {
    /// The daemon's limit; a bigger file answers 413.
    public static let maxBytes = 50 * 1024 * 1024

    /// `POST /attachments`: the raw bytes as the body, the media type in `Content-Type` and the name, percent-encoded
    /// UTF-8, in `X-Lekas-Filename`.
    public static func upload(name: String, mime: String, data: Data) throws -> DaemonRequest {
        guard !name.isEmpty, let escaped = name.addingPercentEncoding(withAllowedCharacters: filenameAllowed) else {
            throw AttachmentRequestError(reason: "the file has no name")
        }
        guard data.count <= maxBytes else {
            throw AttachmentRequestError(reason: "\(name) is \(data.count) bytes, the daemon takes up to \(maxBytes)")
        }
        return DaemonRequest(
            method: .post, path: "/attachments", headers: ["Content-Type": mime, "X-Lekas-Filename": escaped],
            body: data)
    }

    /// The body of a 201 from `POST /attachments`.
    public static func uploaded(from body: Data) throws -> UploadedAttachment {
        try JSONDecoder().decode(UploadedAttachment.self, from: body)
    }

    /// RFC 3986 unreserved characters: everything else is percent-encoded, so any name is a valid header value.
    private static let filenameAllowed = CharacterSet(
        charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
}

/// The body of `POST /runs`: the prompt, and `attachments` (upload ids) only when there are any, so a daemon without
/// attachments gets exactly the body it knows.
public func startRunBody(prompt: String, attachmentIds: [String]) throws -> Data {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
    return try encoder.encode(StartRun(prompt: prompt, attachments: attachmentIds.isEmpty ? nil : attachmentIds))
}

struct StartRun: Encodable {
    let prompt: String
    let attachments: [String]?
}
