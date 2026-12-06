/// Splits an answer that arrives in pieces into blocks. Pure: feed text, read `blocks`.
///
/// Blocks before `settledCount` can never change again and are not parsed again; each `feed` re-parses only the
/// text from the first unsettled block. `blocks` after feeding a whole text in any chunking equals the blocks of
/// that text fed at once, so a renderer redraws only `blocks[settledCount...]` while the answer streams.
public struct AnswerSplitter: Sendable {
    public private(set) var blocks: [AnswerBlock] = []
    public private(set) var settledCount = 0
    /// The complete lines from the first unsettled block on.
    private var lines: [String] = []
    /// The line still being written, with no newline yet.
    private var partial = ""

    public init() {}

    /// The blocks of a whole answer text.
    public static func split(_ text: String) -> [AnswerBlock] {
        var splitter = AnswerSplitter()
        splitter.feed(text)
        return splitter.blocks
    }

    /// Adds the next piece of the answer.
    public mutating func feed(_ chunk: String) {
        partial += chunk
        while let newline = partial.firstIndex(where: { $0 == "\n" || $0 == "\r\n" }) {
            lines.append(String(partial[..<newline]))
            partial.removeSubrange(...newline)
        }
        let parsed = AnswerBlockParser.parse(lines: partial.isEmpty ? lines : lines + [partial], completeCount: lines.count)
        blocks.removeSubrange(settledCount...)
        blocks.append(contentsOf: parsed.map(\.block))
        let settling = settleable(parsed)
        if settling > 0 {
            lines.removeFirst(parsed[settling].startLine)
            settledCount += settling
        }
    }

    /// How many of the freshly parsed blocks are final: all but the last, and also not the one before it when the last
    /// one starts on the unfinished line (that line may still turn out to continue the earlier block).
    private func settleable(_ parsed: [ParsedBlock]) -> Int {
        guard let last = parsed.last else { return 0 }
        let startsOnPartialLine = last.startLine >= lines.count
        return max(0, parsed.count - (startsOnPartialLine ? 2 : 1))
    }
}
