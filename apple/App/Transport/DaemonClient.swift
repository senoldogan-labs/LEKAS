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

/// The Darwin-only transport to `lekasd` (docs/connectivity.md): REST over URLSession; LekasKit decodes the bodies.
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

    /// The newest `limit` runs, newest first.
    func runs(limit: Int) async throws -> [RunSummary] {
        let url = base.appending(path: "runs").appending(queryItems: [URLQueryItem(name: "limit", value: "\(limit)")])
        let request = URLRequest(url: url)
        return try runSummaries(from: try await retrying(label: "GET /runs") { try await send(request, expecting: 200) })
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
