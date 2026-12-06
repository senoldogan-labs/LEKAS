import SwiftUI

/// The attachments of the next message, above the composer's field: thumbnails for images, a tile with the file's
/// name otherwise, each with a remove button. A tile dims under a spinner while it uploads; a failed one shows a
/// warning and uploads again when tapped.
struct AttachmentStrip: View {
    let attachments: [ComposerAttachment]
    let remove: (ComposerAttachment.ID) -> Void
    let retry: (ComposerAttachment.ID) -> Void

    var body: some View {
        ScrollView(.horizontal) {
            HStack(spacing: 8) {
                ForEach(attachments) { item in
                    tile(item)
                        .overlay { upload(item) }
                        .overlay(alignment: .topTrailing) {
                            Button("Kaldır", systemImage: "xmark.circle.fill") { remove(item.id) }
                                .labelStyle(.iconOnly)
                                .symbolRenderingMode(.palette)
                                .foregroundStyle(Tokens.bgRaised, Tokens.inkPrimary)
                                .font(.system(size: 18))
                                .buttonStyle(.plain)
                                .offset(x: 6, y: -6)
                        }
                }
            }
            .padding(.top, 8)
            .padding(.trailing, 8)
        }
        .scrollIndicators(.hidden)
    }

    @ViewBuilder
    private func upload(_ item: ComposerAttachment) -> some View {
        let shape = RoundedRectangle(cornerRadius: Tokens.Radius.thumbnail, style: .continuous)
        switch item.upload {
        case .sending:
            ProgressView()
                .controlSize(.small)
                .frame(width: Self.size, height: Self.size)
                .background(Tokens.bgRaised.opacity(0.6), in: shape)
                .accessibilityLabel(Text("Yükleniyor"))
        case .failed:
            Button { retry(item.id) } label: {
                Image(systemName: "exclamationmark.triangle.fill")
                    .font(.system(size: 18))
                    .foregroundStyle(Tokens.signalError)
                    .frame(width: Self.size, height: Self.size)
                    .background(Tokens.bgRaised.opacity(0.8), in: shape)
                    .contentShape(shape)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(Text("Yüklenemedi, yeniden dene"))
        case .sent:
            EmptyView()
        }
    }

    @ViewBuilder
    private func tile(_ item: ComposerAttachment) -> some View {
        let shape = RoundedRectangle(cornerRadius: Tokens.Radius.thumbnail, style: .continuous)
        if let thumbnail = item.thumbnail {
            thumbnail.resizable().scaledToFill()
                .frame(width: Self.size, height: Self.size)
                .clipShape(shape)
                .accessibilityLabel(Text(verbatim: item.name))
        } else {
            VStack(spacing: 4) {
                Image(systemName: item.type.conforms(to: .movie) ? "film" : "doc")
                    .font(.system(size: 18))
                Text(verbatim: item.name)
                    .font(Typography.meta)
                    .lineLimit(1)
                    .truncationMode(.middle)
            }
            .foregroundStyle(Tokens.inkPrimary)
            .padding(6)
            .frame(width: Self.size, height: Self.size)
            .background(Tokens.bgCode, in: shape)
        }
    }

    #if os(iOS)
        private static let size: CGFloat = 64
    #else
        private static let size: CGFloat = 56
    #endif
}
