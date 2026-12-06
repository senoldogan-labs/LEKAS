struct ParsedBlock {
    let block: AnswerBlock
    let startLine: Int
}

/// Splits whole lines into blocks. A block always starts on a line where no other block is open, so parsing can
/// start at any block start and give the same blocks from there on.
struct AnswerBlockParser {
    private let lines: [String]
    /// The lines before this index end with a newline; a line at this index is still being written.
    private let completeCount: Int
    private var next = 0
    private var parsed: [ParsedBlock] = []

    static func parse(lines: [String], completeCount: Int) -> [ParsedBlock] {
        var parser = AnswerBlockParser(lines: lines, completeCount: completeCount)
        while parser.next < lines.count {
            let start = parser.next
            if AnswerLine.isBlank(lines[start]) {
                parser.next += 1
            } else {
                parser.parsed.append(ParsedBlock(block: parser.block(at: start), startLine: start))
            }
        }
        return parser.parsed
    }

    private init(lines: [String], completeCount: Int) {
        self.lines = lines
        self.completeCount = completeCount
    }

    private mutating func block(at start: Int) -> AnswerBlock {
        let line = lines[start]
        if let fence = AnswerLine.fence(line) { return code(fence, from: start) }
        if let heading = AnswerLine.heading(line) {
            next = start + 1
            return .heading(level: heading.level, text: heading.text)
        }
        if startsTable(at: start) { return table(from: start) }
        if let first = AnswerLine.listItem(line) { return list(from: start, first: first) }
        return paragraph(from: start)
    }

    private mutating func code(_ fence: Fence, from start: Int) -> AnswerBlock {
        var body: [String] = []
        var end = start + 1
        var isOpen = true
        while end < lines.count {
            end += 1
            if AnswerLine.closes(lines[end - 1], fence) {
                isOpen = false
                break
            }
            let line = lines[end - 1]
            body.append(String(line.dropFirst(min(fence.indent, AnswerLine.indent(line)))))
        }
        next = end
        return .code(language: fence.language, text: body.joined(separator: "\n"), isOpen: isOpen)
    }

    private mutating func paragraph(from start: Int) -> AnswerBlock {
        var end = start + 1
        while end < lines.count, !AnswerLine.isBlank(lines[end]), !interrupts(at: end) { end += 1 }
        next = end
        return .paragraph(lines[start..<end].map(\.trimmed).joined(separator: "\n"))
    }

    /// Whether the line at `index` ends a paragraph: a fence, heading, table or list start.
    private func interrupts(at index: Int) -> Bool {
        let line = lines[index]
        if AnswerLine.fence(line) != nil || AnswerLine.heading(line) != nil || startsTable(at: index) { return true }
        guard let item = AnswerLine.listItem(line) else { return false }
        return item.number == nil || item.number == 1
    }

    /// A table starts at a header row whose delimiter row is already complete and has as many cells.
    private func startsTable(at index: Int) -> Bool {
        guard index + 1 < completeCount, lines[index].contains("|"), AnswerLine.isDelimiterRow(lines[index + 1]) else {
            return false
        }
        return AnswerLine.cells(lines[index]).count == AnswerLine.cells(lines[index + 1]).count
    }

    private mutating func table(from start: Int) -> AnswerBlock {
        let header = AnswerLine.cells(lines[start])
        var rows: [[String]] = []
        var end = start + 2
        while end < lines.count, isTableRow(lines[end]) {
            let cells = AnswerLine.cells(lines[end]) + Array(repeating: "", count: header.count)
            rows.append(Array(cells.prefix(header.count)))
            end += 1
        }
        next = end
        return .table(header: header, rows: rows, isOpen: end == lines.count)
    }

    private func isTableRow(_ line: String) -> Bool {
        line.contains("|") && AnswerLine.fence(line) == nil && AnswerLine.heading(line) == nil
            && AnswerLine.listItem(line) == nil
    }

    private mutating func list(from start: Int, first: ListItem) -> AnswerBlock {
        var items = [first]
        var end = start + 1
        while end < lines.count {
            let line = lines[end]
            if AnswerLine.isBlank(line) {
                // A blank line only ends the list when no item follows it.
                guard let following = lines[end...].firstIndex(where: { !AnswerLine.isBlank($0) }),
                    AnswerLine.listItem(lines[following]) != nil
                else { break }
                end = following
            } else if let item = AnswerLine.listItem(line) {
                if item.indent == first.indent, (item.number == nil) != (first.number == nil) { break }
                items.append(item)
                end += 1
            } else if AnswerLine.indent(line) >= 2, AnswerLine.fence(line) == nil {
                items[items.count - 1].text += "\n" + line.trimmed
                end += 1
            } else {
                break
            }
        }
        next = end
        return .list(items)
    }
}
