import Foundation

/// Who holds the agent's browser. Today only the owner can take it over.
public enum ScreenController: String, Equatable, Sendable, Decodable {
    case owner
}

/// What `GET /runs/{id}/screen` streams: pictures, a quiet moment, and the hand-over of the browser.
public enum ScreenEvent: Equatable, Sendable {
    case frame(ScreenFrame)
    /// Nothing is being shown right now (no page, or the run is between steps).
    case idle
    /// The owner took the browser over.
    case held(by: ScreenController)
    /// The browser went back to the agent.
    case released(by: ScreenController)
}

/// A server-sent event that is not a well-formed screen event.
public struct ScreenEventFrameError: Error, Equatable, CustomStringConvertible {
    public let reason: String
    public let frame: ServerSentEvent

    public var description: String {
        // A frame's data is a whole picture in base64: the message keeps its start and its size.
        let preview = frame.data.prefix(200)
        let more = frame.data.count > preview.count ? "... (\(frame.data.count) characters)" : ""
        return "bad screen event frame (\(reason)): event=\(frame.event) data=\(preview)\(more)"
    }
}

private struct Handover: Decodable {
    let by: ScreenController
}

/// Reads one SSE frame of `GET /runs/{id}/screen`. Run it where the stream is read, off the main actor: for a
/// `frame` it decodes the JSON and the base64 picture, which is the expensive part.
public func screenEvent(from frame: ServerSentEvent) throws -> ScreenEvent {
    let data = Data(frame.data.utf8)
    do {
        switch frame.event {
        case "frame": return .frame(try JSONDecoder().decode(ScreenFrame.self, from: data))
        case "idle": return .idle
        case "held": return .held(by: try JSONDecoder().decode(Handover.self, from: data).by)
        case "released": return .released(by: try JSONDecoder().decode(Handover.self, from: data).by)
        default: throw ScreenEventFrameError(reason: "unknown event name", frame: frame)
        }
    } catch let error as ScreenEventFrameError {
        throw error
    } catch {
        throw ScreenEventFrameError(reason: "\(error)", frame: frame)
    }
}
