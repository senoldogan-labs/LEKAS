import Foundation
import LekasKit
import os

/// A daemon call that failed, with what was asked and what came back.
struct DaemonError: Error, CustomStringConvertible {
    let request: String
    let status: Int?
    let body: String

    var description: String { "\(request) failed (status \(status.map(String.init) ?? "none")): \(body)" }
}

/// The bodies of `POST /runs` (both ways).
private struct StartRun: Encodable { let prompt: String }
private struct RunStarted: Decodable { let runId: String }

/// The Darwin-only transport to `lekasd`: REST over URLSession, run events over SSE fed to LekasKit's parser.
struct DaemonClient: Sendable {
    let base: URL
    private let session: URLSession

    init(base: URL) {
        self.base = base
        let configuration = URLSessionConfiguration.default
        configuration.timeoutIntervalForRequest = 300
        session = URLSession(configuration: configuration)
    }

    /// Starts a run for `prompt` and returns its id; retries a failed call twice with backoff.
    func startRun(prompt: String) async throws -> String {
        var request = URLRequest(url: base.appending(path: "runs"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(StartRun(prompt: prompt))
        let ready = request
        let data = try await retrying(label: "POST /runs", attempts: 3) {
            try await self.send(ready, expecting: 201)
        }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(RunStarted.self, from: data).runId
    }

    /// Every event of `runId` after `after`, as the daemon streams them; ends after `finished`.
    func events(runId: String, after: Int) -> AsyncThrowingStream<NumberedRunEvent, any Error> {
        let url = base.appending(path: "runs/\(runId)/events").appending(queryItems: [
            URLQueryItem(name: "after", value: String(after))
        ])
        return AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    try await stream(url: url) { continuation.yield($0) }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    private func stream(url: URL, yield: (NumberedRunEvent) -> Void) async throws {
        var request = URLRequest(url: url)
        request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
        let (bytes, response) = try await session.bytes(for: request)
        let status = (response as? HTTPURLResponse)?.statusCode
        if status != 200 {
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

    private func send(_ request: URLRequest, expecting expected: Int) async throws -> Data {
        let (data, response) = try await session.data(for: request)
        let status = (response as? HTTPURLResponse)?.statusCode
        guard status == expected else {
            let label = "\(request.httpMethod ?? "GET") \(request.url?.absoluteString ?? "")"
            throw DaemonError(request: label, status: status, body: String(decoding: data, as: UTF8.self))
        }
        return data
    }
}

/// Runs `call` up to `attempts` times, 0.5 s, 1 s, ... apart, logging each failure; throws the last error.
func retrying<T: Sendable>(
    label: String, attempts: Int, _ call: @Sendable () async throws -> T
) async throws -> T {
    var attempt = 1
    while true {
        do {
            return try await call()
        } catch {
            Logger(subsystem: "com.senoldogan.lekas", category: "daemon").warning(
                "call failed: \(label, privacy: .public) attempt \(attempt) error \(String(describing: error), privacy: .public)")
            if attempt >= attempts || error is CancellationError {
                throw error
            }
            try await Task.sleep(for: .milliseconds(500 << (attempt - 1)))
            attempt += 1
        }
    }
}
