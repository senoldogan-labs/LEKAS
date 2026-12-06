/// One event of a Server-Sent Events stream (the daemon streams runs this way).
public struct ServerSentEvent: Equatable, Sendable {
    public let event: String
    public let data: String
    public let id: String?

    public init(event: String, data: String, id: String?) {
        self.event = event
        self.data = data
        self.id = id
    }
}

/// Parses an SSE byte stream that arrives in arbitrary chunks. Pure: feed text, get the events it completes.
/// Work is linear in the bytes fed: a screen frame is one line of a few hundred kilobytes that arrives in many chunks,
/// so a line that is still open is never scanned twice.
public struct ServerSentEventParser: Sendable {
    private var buffer: [UInt8]
    private var dataLines: [String]
    private var eventName: String?
    private var lastId: String?

    public init() {
        buffer = []
        dataLines = []
        eventName = nil
        lastId = nil
    }

    /// Adds a chunk of the stream and returns every event that the chunk completed, in order.
    public mutating func feed(_ chunk: String) -> [ServerSentEvent] {
        let alreadyScanned = buffer.count
        buffer.append(contentsOf: chunk.utf8)
        var events: [ServerSentEvent] = []
        var lineStart = 0
        var searchFrom = alreadyScanned
        while let newline = buffer[searchFrom...].firstIndex(of: Self.lineFeed) {
            let end = newline > lineStart && buffer[newline - 1] == Self.carriageReturn ? newline - 1 : newline
            if let event = take(String(decoding: buffer[lineStart..<end], as: UTF8.self)) {
                events.append(event)
            }
            lineStart = newline + 1
            searchFrom = lineStart
        }
        buffer.removeSubrange(0..<lineStart)
        return events
    }

    private static let lineFeed = UInt8(ascii: "\n")
    private static let carriageReturn = UInt8(ascii: "\r")

    private mutating func take(_ line: String) -> ServerSentEvent? {
        if line.isEmpty {
            return dispatch()
        }
        if line.hasPrefix(":") {
            return nil
        }
        let (field, value) = split(line)
        switch field {
        case "data": dataLines.append(value)
        case "event": eventName = value
        case "id": lastId = value
        default: break
        }
        return nil
    }

    private mutating func dispatch() -> ServerSentEvent? {
        defer {
            dataLines = []
            eventName = nil
        }
        if dataLines.isEmpty {
            return nil
        }
        return ServerSentEvent(event: eventName ?? "message", data: dataLines.joined(separator: "\n"), id: lastId)
    }

    private func split(_ line: String) -> (String, String) {
        guard let colon = line.firstIndex(of: ":") else {
            return (line, "")
        }
        var value = line[line.index(after: colon)...]
        if value.hasPrefix(" ") {
            value = value.dropFirst()
        }
        return (String(line[..<colon]), String(value))
    }
}
