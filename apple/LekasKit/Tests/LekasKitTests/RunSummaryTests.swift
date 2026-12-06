import Foundation
import Testing

@testable import LekasKit

@Test func theRunListDecodesAsTheDaemonSendsIt() throws {
    let body = """
        [{"run_id":"r2","prompt":"Oulu'da hava?","started_at":1765000000.5,"state":"running"},
         {"run_id":"r1","prompt":"Faturaları bul","started_at":1764990000,"state":"stopped"}]
        """
    let runs = try runSummaries(from: Data(body.utf8))
    #expect(runs == [
        RunSummary(runId: "r2", prompt: "Oulu'da hava?", startedAt: 1_765_000_000.5, state: .running),
        RunSummary(runId: "r1", prompt: "Faturaları bul", startedAt: 1_764_990_000, state: .stopped),
    ])
}

@Test func anUnknownRunStateIsAnError() {
    let body = #"[{"run_id":"r1","prompt":"x","started_at":1,"state":"paused"}]"#
    #expect(throws: DecodingError.self) { try runSummaries(from: Data(body.utf8)) }
}

@Test func aStartedRunGivesItsId() throws {
    #expect(try startedRunId(from: Data(#"{"run_id":"abc"}"#.utf8)) == "abc")
}
