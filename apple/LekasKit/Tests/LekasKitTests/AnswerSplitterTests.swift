import Testing

@testable import LekasKit

private let answer = """
    # Özet

    Bunu **şöyle** yaptım:
    sonra kontrol ettim.
    - birinci
      devamı
    - ikinci

    1. bir
    2. iki
    ```swift
    # yorum, başlık değil

    let x = 1
    ```
    | Ad | Değer |
    |:---|---:|
    | a \\| b | 1 |
    | c |
    Bitti.
    """

private func blocksWithoutSettling(_ text: String) -> [AnswerBlock] {
    var lines = text.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
    let partial = lines.removeLast()
    let all = partial.isEmpty ? lines : lines + [partial]
    return AnswerBlockParser.parse(lines: all, completeCount: lines.count).map(\.block)
}

@Test func theAnswerSplitsIntoItsBlocks() {
    let table = AnswerBlock.table(header: ["Ad", "Değer"], rows: [["a | b", "1"], ["c", ""]], isOpen: false)
    #expect(
        AnswerSplitter.split(answer) == [
            .heading(level: 1, text: "Özet"),
            .paragraph("Bunu **şöyle** yaptım:\nsonra kontrol ettim."),
            .list([
                ListItem(indent: 0, number: nil, text: "birinci\ndevamı"),
                ListItem(indent: 0, number: nil, text: "ikinci"),
            ]),
            .list([ListItem(indent: 0, number: 1, text: "bir"), ListItem(indent: 0, number: 2, text: "iki")]),
            .code(language: "swift", text: "# yorum, başlık değil\n\nlet x = 1", isOpen: false),
            table,
            .paragraph("Bitti."),
        ])
}

@Test func anUnfinishedFenceAndAnUnfinishedTableStayOpen() {
    #expect(AnswerSplitter.split("```py\nprint(1)\n") == [.code(language: "py", text: "print(1)", isOpen: true)])
    #expect(AnswerSplitter.split("```py\nprint(1)\n```") == [.code(language: "py", text: "print(1)", isOpen: false)])
    let open = AnswerBlock.table(header: ["a", "b"], rows: [["1", "2"]], isOpen: true)
    #expect(AnswerSplitter.split("| a | b |\n|---|---|\n| 1 | 2 |\n") == [open])
    #expect(AnswerSplitter.split("| a | b |\n|---|---|\n| 1 | 2 |\n\n") == [.table(header: ["a", "b"], rows: [["1", "2"]], isOpen: false)])
}

@Test func anAnswerFedOneCharacterAtATimeEndsEqualToTheWholeSplitAtOnce() {
    var splitter = AnswerSplitter()
    var seen = ""
    var settled: [AnswerBlock] = []
    for character in answer {
        seen.append(character)
        splitter.feed(String(character))
        // Every prefix gives what a parse of the whole prefix gives, and settled blocks never change.
        #expect(splitter.blocks == blocksWithoutSettling(seen), "after \(seen.count) characters")
        #expect(Array(splitter.blocks.prefix(settled.count)) == settled)
        #expect(splitter.settledCount >= splitter.blocks.count - 2)
        settled = Array(splitter.blocks.prefix(splitter.settledCount))
    }
    #expect(splitter.blocks == AnswerSplitter.split(answer))
}
