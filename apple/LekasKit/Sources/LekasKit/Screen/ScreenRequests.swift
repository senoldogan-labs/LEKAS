import Foundation

/// An HTTP request to the daemon as a plain value. The app adds the base URL and the device token and makes a
/// `URLRequest` of it (`FoundationNetworking` is not available to LekasKit, which must build on Linux).
public struct DaemonRequest: Equatable, Sendable {
    public enum Method: String, Equatable, Sendable {
        case get = "GET"
        case post = "POST"
    }

    public let method: Method
    /// Starts with a slash and has no query: "/runs/r1/takeover".
    public let path: String
    public let headers: [String: String]
    public let body: Data?
}

/// A request that cannot be sent because the daemon would refuse it.
public struct ScreenRequestError: Error, Equatable, CustomStringConvertible {
    public let reason: String

    public var description: String { "bad screen request: \(reason)" }
}

/// The requests of the live screen: `GET /runs/{id}/screen`, takeover, handback and input.
public enum ScreenRequests {
    public static func stream(runId: String) throws -> DaemonRequest {
        DaemonRequest(
            method: .get, path: try path(runId, "screen"), headers: ["Accept": "text/event-stream"], body: nil)
    }

    /// 409 when the run is not running.
    public static func takeover(runId: String) throws -> DaemonRequest {
        DaemonRequest(method: .post, path: try path(runId, "takeover"), headers: [:], body: nil)
    }

    public static func handback(runId: String) throws -> DaemonRequest {
        DaemonRequest(method: .post, path: try path(runId, "handback"), headers: [:], body: nil)
    }

    /// 1...64 events (`ScreenInputEncoder.batches` makes such lists); 409 when the owner does not hold the browser.
    public static func input(runId: String, events: [ScreenInputEvent]) throws -> DaemonRequest {
        guard (1...ScreenInputEncoder.maxBatch).contains(events.count) else {
            throw ScreenRequestError(
                reason: "\(events.count) input events, the daemon takes 1 to \(ScreenInputEncoder.maxBatch)")
        }
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        let body = try encoder.encode(InputBody(events: events))
        return DaemonRequest(
            method: .post, path: try path(runId, "input"), headers: ["Content-Type": "application/json"], body: body)
    }

    private struct InputBody: Encodable {
        let events: [ScreenInputEvent]
    }

    private static func path(_ runId: String, _ action: String) throws -> String {
        var allowed = CharacterSet.urlPathAllowed
        allowed.remove("/")
        guard !runId.isEmpty, let escaped = runId.addingPercentEncoding(withAllowedCharacters: allowed) else {
            throw ScreenRequestError(reason: "run id \"\(runId)\" cannot be part of a path")
        }
        return "/runs/\(escaped)/\(action)"
    }
}

/// `POST /runs/{id}/takeover`: whether the owner now holds the browser, and the page it shows.
public struct TakeoverResult: Equatable, Sendable, Decodable {
    public let held: Bool
    public let url: String?
}

/// `POST /runs/{id}/handback`.
public struct HandbackResult: Equatable, Sendable, Decodable {
    public let held: Bool
}

/// `POST /runs/{id}/input`: how many events the page took, and the page now (it may have navigated or resized).
public struct InputResult: Equatable, Sendable, Decodable {
    public let accepted: Int
    public let url: String?
    public let width: Int
    public let height: Int
}

/// What the daemon answered; the transport fills it in.
public struct DaemonResponse: Equatable, Sendable {
    public let status: Int
    public let body: Data

    public init(status: Int, body: Data) {
        self.status = status
        self.body = body
    }
}

/// An answer that is not a 2xx with the expected JSON: the request, the status and the body, as AGENTS.md asks.
public struct ScreenResponseError: Error, Equatable, CustomStringConvertible {
    public let request: DaemonRequest
    public let response: DaemonResponse
    public let reason: String

    public var description: String {
        let body = String(decoding: response.body.prefix(500), as: UTF8.self)
        return "\(request.method.rawValue) \(request.path) answered \(response.status) (\(reason)): \(body)"
    }
}

/// The typed result of a successful answer to `request`, or the error that says what came back instead.
public func screenResult<Result: Decodable>(
    _ type: Result.Type, for request: DaemonRequest, response: DaemonResponse
) throws -> Result {
    guard (200..<300).contains(response.status) else {
        throw ScreenResponseError(request: request, response: response, reason: "not a success")
    }
    do {
        return try JSONDecoder().decode(type, from: response.body)
    } catch {
        throw ScreenResponseError(request: request, response: response, reason: "\(error)")
    }
}
