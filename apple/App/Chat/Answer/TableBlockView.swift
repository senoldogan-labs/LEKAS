import SwiftUI

/// A pipe table (components.md, Table): `hairline.strong` outline, a `bg.code` header row, horizontal hairlines
/// between rows only, numbers trailing with monospaced digits; scrolls sideways when wider than the column.
struct TableBlockView: View {
    let header: [String]
    let rows: [[String]]
    @Environment(\.displayScale) private var displayScale

    var body: some View {
        // Hugs a narrow table; a wide one scrolls inside the column.
        ViewThatFits(in: .horizontal) {
            grid
            ScrollView(.horizontal) { grid }.scrollIndicators(.hidden)
        }
        .clipShape(.rect(cornerRadius: Tokens.Radius.table, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Tokens.Radius.table, style: .continuous)
                .strokeBorder(Tokens.hairlineStrong, lineWidth: Tokens.hairlineWidth(displayScale))
        }
    }

    private var grid: some View {
        let numeric = header.indices.map { column in
            !rows.isEmpty && rows.allSatisfy { Self.isNumber($0[column]) }
        }
        return Grid(alignment: .leading, horizontalSpacing: 0, verticalSpacing: 0) {
            GridRow {
                ForEach(header.indices, id: \.self) { column in
                    cell(header[column], numeric: numeric[column])
                        .font(Typography.tableHeader)
                        .foregroundStyle(Tokens.inkSecondary)
                }
            }
            .background(Tokens.bgCode)
            ForEach(rows.indices, id: \.self) { row in
                Rectangle().fill(Tokens.hairline).frame(height: Tokens.hairlineWidth(displayScale))
                    .gridCellUnsizedAxes(.horizontal)
                GridRow {
                    ForEach(header.indices, id: \.self) { column in
                        cell(rows[row][column], numeric: numeric[column])
                            .font(Typography.tableCell)
                            .foregroundStyle(Tokens.inkPrimary)
                    }
                }
            }
        }
        .fixedSize()
    }

    private func cell(_ markdown: String, numeric: Bool) -> some View {
        Text(InlineText.styled(markdown))
            .frame(maxWidth: .infinity, minHeight: Self.rowMinHeight, alignment: numeric ? .trailing : .leading)
            .padding(.vertical, Self.cellPadding.height)
            .padding(.horizontal, Self.cellPadding.width)
            .gridColumnAlignment(numeric ? .trailing : .leading)
    }

    /// `1.234`, `-12,5 %`, `▲ 18 €`: a number with an optional sign, direction glyph and unit.
    static func isNumber(_ cell: String) -> Bool {
        let core = cell.trimmingCharacters(in: CharacterSet(charactersIn: " ▲▼+-−%€$£").union(.letters))
        return !core.isEmpty && core.allSatisfy { $0.isNumber || ".,  ".contains($0) }
    }

    #if os(iOS)
        private static let cellPadding = CGSize(width: 12, height: 10)
        private static let rowMinHeight: CGFloat = 20
    #else
        private static let cellPadding = CGSize(width: 10, height: 6)
        private static let rowMinHeight: CGFloat = 16
    #endif
}
