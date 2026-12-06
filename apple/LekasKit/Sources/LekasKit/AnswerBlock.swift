/// One piece of a streamed answer. A renderer draws one view per block and, while text streams in, redraws only the
/// blocks at and after `AnswerSplitter.settledCount`.
public enum AnswerBlock: Equatable, Sendable {
    case paragraph(String)
    case heading(level: Int, text: String)
    case list([ListItem])
    /// A fenced code block. `isOpen` until its closing fence has arrived.
    case code(language: String?, text: String, isOpen: Bool)
    /// A pipe table; every row has as many cells as the header. `isOpen` until a line that is not a row ends it.
    case table(header: [String], rows: [[String]], isOpen: Bool)
}

/// One item of a list block. `number` is the written number of an ordered item, nil for a bullet; `indent` counts
/// the leading spaces, so a renderer can nest.
public struct ListItem: Equatable, Sendable {
    public let indent: Int
    public let number: Int?
    public internal(set) var text: String
}
