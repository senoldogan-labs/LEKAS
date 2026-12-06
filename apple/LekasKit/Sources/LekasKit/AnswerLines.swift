extension StringProtocol {
    var trimmed: String {
        let rest = drop(while: \.isWhitespace)
        guard let last = rest.lastIndex(where: { !$0.isWhitespace }) else { return "" }
        return String(rest[...last])
    }
}

struct Fence {
    let mark: Character
    let length: Int
    let indent: Int
    let language: String?
}

/// What a single line of an answer is, by Markdown's rules (the subset the daemon's answers use).
enum AnswerLine {
    static func indent(_ line: String) -> Int {
        line.prefix { $0 == " " }.count
    }

    static func isBlank(_ line: String) -> Bool {
        line.allSatisfy(\.isWhitespace)
    }

    static func fence(_ line: String) -> Fence? {
        let indent = indent(line)
        let rest = line.dropFirst(indent)
        guard indent <= 3, let mark = rest.first, mark == "`" || mark == "~" else { return nil }
        let length = rest.prefix { $0 == mark }.count
        let info = rest.dropFirst(length).trimmed
        guard length >= 3, mark == "~" || !info.contains("`") else { return nil }
        let language = info.split(whereSeparator: \.isWhitespace).first.map(String.init)
        return Fence(mark: mark, length: length, indent: indent, language: language)
    }

    static func closes(_ line: String, _ fence: Fence) -> Bool {
        let body = line.trimmed
        return indent(line) <= 3 && body.count >= fence.length && body.allSatisfy { $0 == fence.mark }
    }

    static func heading(_ line: String) -> (level: Int, text: String)? {
        let rest = line.drop { $0 == " " }
        let level = rest.prefix { $0 == "#" }.count
        guard indent(line) <= 3, (1...6).contains(level), rest.dropFirst(level).first == " " else { return nil }
        var text = rest.dropFirst(level).trimmed
        let closing = text.reversed().prefix { $0 == "#" }.count
        if closing > 0, closing == text.count || text.dropLast(closing).last == " " {
            text = text.dropLast(closing).trimmed
        }
        return text.isEmpty ? nil : (level, text)
    }

    static func listItem(_ line: String) -> ListItem? {
        let indent = indent(line)
        let rest = line.dropFirst(indent)
        let digits = rest.prefix { ("0"..."9").contains($0) }
        let number = Int(digits)
        let after: Substring
        if digits.isEmpty {
            guard let bullet = rest.first, "-*+".contains(bullet) else { return nil }
            after = rest.dropFirst()
        } else {
            guard digits.count <= 9, number != nil, [".", ")"].contains(rest.dropFirst(digits.count).first) else {
                return nil
            }
            after = rest.dropFirst(digits.count + 1)
        }
        guard after.first == " ", !isBlank(String(after)) else { return nil }
        return ListItem(indent: indent, number: number, text: after.trimmed)
    }

    /// The cells of a table row; `\|` is a pipe inside a cell.
    static func cells(_ line: String) -> [String] {
        var body = Substring(line.trimmed)
        if body.first == "|" { body = body.dropFirst() }
        if body.last == "|", !body.hasSuffix("\\|") { body = body.dropLast() }
        var cells: [String] = []
        var cell = ""
        var escaped = false
        for char in body {
            if escaped {
                cell += char == "|" ? "|" : "\\\(char)"
                escaped = false
            } else if char == "\\" {
                escaped = true
            } else if char == "|" {
                cells.append(cell)
                cell = ""
            } else {
                cell.append(char)
            }
        }
        cells.append(escaped ? cell + "\\" : cell)
        return cells.map(\.trimmed)
    }

    /// `|---|:-:|`: every cell is dashes with an optional colon at each end.
    static func isDelimiterRow(_ line: String) -> Bool {
        guard line.contains("|") else { return false }
        return cells(line).allSatisfy { cell in
            var dashes = Substring(cell)
            if dashes.first == ":" { dashes = dashes.dropFirst() }
            if dashes.last == ":" { dashes = dashes.dropLast() }
            return !dashes.isEmpty && dashes.allSatisfy { $0 == "-" }
        }
    }
}
