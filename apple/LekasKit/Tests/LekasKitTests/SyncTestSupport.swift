import Foundation

@testable import LekasKit

struct FakeClock {
    private(set) var now = Date(timeIntervalSince1970: 1_000_000)

    mutating func advance(_ seconds: Double) -> Date {
        now = now.addingTimeInterval(seconds)
        return now
    }
}

struct CyclingGenerator: RandomNumberGenerator {
    let values: [UInt64]
    private var index = 0

    init(_ values: [UInt64]) { self.values = values }

    static let zero = CyclingGenerator([0])
    static let half = CyclingGenerator([1 << 63])
    static let highest = CyclingGenerator([.max])

    mutating func next() -> UInt64 {
        defer { index += 1 }
        return values[index % values.count]
    }
}
