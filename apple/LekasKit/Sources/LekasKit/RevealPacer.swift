/// How much of a streaming answer's waiting text to show at each UI commit, so text flows at a steady pace instead
/// of jumping by whatever chunk the daemon sent. Pure: the caller passes the time.
///
/// The pace follows the arrival rate (smoothed), and the backlog is drained with a time constant of `maxLag`, so
/// the shown text is never far behind what arrived. Once the run has finished, the rest drains within
/// `finishWithin`.
public struct RevealPacer: Equatable, Sendable {
    /// Characters per second the text has been arriving at, smoothed over commits.
    public private(set) var rate: Double = 0
    public let maxLag: Double
    public let finishWithin: Double
    /// Weight of the newest commit in the smoothed rate.
    let smoothing = 0.3

    public init(maxLag: Double, finishWithin: Double) {
        self.maxLag = maxLag
        self.finishWithin = finishWithin
    }

    /// Records that `count` characters arrived over the last `seconds`.
    public mutating func arrived(_ count: Int, over seconds: Double) {
        guard seconds > 0 else { return }
        rate = (1 - smoothing) * rate + smoothing * Double(count) / seconds
    }

    /// How many of the `backlog` waiting characters to show after `seconds` since the last commit. Once the run has
    /// finished, `finishedFor` is how long ago (counting this commit), and the backlog drains evenly to be gone by
    /// `finishWithin`.
    public func release(backlog: Int, after seconds: Double, finishedFor: Double?) -> Int {
        guard backlog > 0, seconds > 0 else { return 0 }
        let window = finishedFor.map { max(seconds, finishWithin - $0 + seconds) } ?? maxLag
        let drain = Double(backlog) * min(1, seconds / window)
        let steady = rate * seconds
        return min(backlog, max(1, Int(max(drain, steady).rounded(.up))))
    }
}
