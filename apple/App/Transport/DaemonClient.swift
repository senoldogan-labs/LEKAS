import Foundation
import LekasKit
import os

/// A daemon call that failed, with what was asked and what came back.
struct DaemonError: Error, CustomStringConvertible {
    let request: String
    let status: Int?
    let body: String

    var description: String { "\(request) failed (status \(status.map(String.init) ?? "none")): \(body)" }

    /// Whether asking again can help: no answer at all, a timeout, a 5xx or a 429.
    var isTransient: Bool {
        guard let status else { return true }
        return status == 408 || status == 429 || status >= 500
    }
}

/// The Darwin-only transport to `lekasd` (docs/connectivity.md): REST over URLSession, and run events over SSE fed
/// line by line to LekasKit's `ServerSentEventParser`; LekasKit decodes the bodies.
struct DaemonClient: Sendable {
    let base: URL
    private let session: URLSession
    private static let log = Logger(subsystem: "com.senoldogan.lekas", category: "daemon")

    init(base: URL) {
        self.base = base
        let configuration = URLSessionConfiguration.default
        // Also the longest silence a stream may have: the daemon pings every 15 s, a stream silent 35 s is dead.
        configuration.timeoutIntervalForRequest = 35
        configuration.waitsForConnectivity = false
        session = URLSession(configuration: configuration)
    }

    /// Starts a run for `prompt` and returns its id. Sent once: a retry could start a second run until the daemon
    /// honours `Idempotency-Key` (docs/connectivity.md); the key is sent already so the seam is in place.
    func startRun(prompt: String, attachmentIds: [String], idempotencyKey: UUID) async throws -> String {
        var request = URLRequest(url: base.appending(path: "runs"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(idempotencyKey.uuidString, forHTTPHeaderField: "Idempotency-Key")
        request.httpBody = try startRunBody(prompt: prompt, attachmentIds: attachmentIds)
        return try startedRunId(from: try await send(request, expecting: 201))
    }

    /// What the daemon can do, from `GET /health`.
    func health() async throws -> DaemonHealth {
        let request = URLRequest(url: base.appending(path: "health"))
        return try daemonHealth(from: try await retrying(label: "GET /health") { try await send(request, expecting: 200) })
    }

    /// Uploads a file for a later run. Retried like a read: a lost answer leaves at most an unused copy behind.
    func upload(name: String, mime: String, data: Data) async throws -> UploadedAttachment {
        let request = urlRequest(try AttachmentRequests.upload(name: name, mime: mime, data: data))
        return try AttachmentRequests.uploaded(
            from: try await retrying(label: "POST /attachments") { try await send(request, expecting: 201) })
    }

    /// The newest `limit` runs, newest first.
    func runs(limit: Int) async throws -> [RunSummary] {
        let url = base.appending(path: "runs").appending(queryItems: [URLQueryItem(name: "limit", value: "\(limit)")])
        let request = URLRequest(url: url)
        return try runSummaries(from: try await retrying(label: "GET /runs") { try await send(request, expecting: 200) })
    }

    /// Stops `runId`. A run that already ended answers 409: stopping is done either way.
    func stopRun(_ runId: String) async throws {
        var request = URLRequest(url: base.appending(path: "runs/\(runId)/stop"))
        request.httpMethod = "POST"
        do {
            _ = try await send(request, expecting: 200)
        } catch let error as DaemonError where error.status == 409 {
            Self.log.info("stop of an ended run: \(runId, privacy: .public)")
        }
    }

    /// Every event of `runId` after `after`, as the daemon streams them. Ends after `finished`, or early when the
    /// daemon closes the stream (the caller resumes with the last seq).
    func events(runId: String, after: Int) -> AsyncThrowingStream<NumberedRunEvent, any Error> {
        let url = base.appending(path: "runs/\(runId)/events")
            .appending(queryItems: [URLQueryItem(name: "after", value: "\(after)")])
        let session = session
        return AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    try await Self.stream(url: url, session: session) { continuation.yield($0) }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    private static func stream(
        url: URL, session: URLSession, yield: (NumberedRunEvent) -> Void
    ) async throws {
        var request = URLRequest(url: url)
        request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
        let (bytes, response) = try await transported("GET \(url.path())") { try await session.bytes(for: request) }
        let status = (response as? HTTPURLResponse)?.statusCode
        guard status == 200 else {
            var body = Data()
            for try await byte in bytes { body.append(byte) }
            throw DaemonError(request: "GET \(url)", status: status, body: String(decoding: body, as: UTF8.self))
        }
        var parser = ServerSentEventParser()
        var line: [UInt8] = []
        for try await byte in bytes {
            line.append(byte)
            guard byte == 0x0A else { continue }
            for frame in parser.feed(String(decoding: line, as: UTF8.self)) {
                yield(try numberedRunEvent(from: frame))
            }
            line.removeAll(keepingCapacity: true)
        }
    }

    private func urlRequest(_ value: DaemonRequest) -> URLRequest {
        var request = URLRequest(url: base.appending(path: String(value.path.dropFirst())))
        request.httpMethod = value.method.rawValue
        value.headers.forEach { request.setValue($0.value, forHTTPHeaderField: $0.key) }
        request.httpBody = value.body
        return request
    }

    private func send(_ request: URLRequest, expecting expected: Int) async throws -> Data {
        let label = "\(request.httpMethod ?? "GET") \(request.url?.path() ?? "")"
        let (data, response) = try await Self.transported(label) { try await session.data(for: request) }
        let status = (response as? HTTPURLResponse)?.statusCode
        guard status == expected else {
            throw DaemonError(request: label, status: status, body: String(decoding: data, as: UTF8.self))
        }
        return data
    }

    /// `call`, with a transport failure (refused, reset, timed out) turned into a `DaemonError` without a status.
    private static func transported<T>(_ label: String, _ call: () async throws -> T) async throws -> T {
        do {
            return try await call()
        } catch let error as URLError where error.code != .cancelled {
            throw DaemonError(request: label, status: nil, body: error.localizedDescription)
        }
    }

    /// `call` up to three times, 0.5 s then 1 s apart while the failure is transient; logs each failed attempt and
    /// throws the last error.
    private func retrying<T: Sendable>(label: String, _ call: () async throws -> T) async throws -> T {
        var attempt = 1
        while true {
            do {
                return try await call()
            } catch let error as DaemonError where error.isTransient && attempt < 3 {
                Self.log.warning(
                    "daemon call failed: \(label, privacy: .public) attempt=\(attempt) error=\(error.description, privacy: .public)"
                )
                try await Task.sleep(for: .milliseconds(500 << (attempt - 1)))
                attempt += 1
            }
        }
    }
}
