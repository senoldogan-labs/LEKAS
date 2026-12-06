import PhotosUI
import SwiftUI
import os

/// The composer's `plus` (components.md, Composer): Fotoğraflar (images and videos), Dosyalar.
/// Each pick becomes a `ComposerAttachment` handed to `add`; photos are downscaled to JPEG, videos and files go as
/// they are.
struct AttachMenu: View {
    let add: (ComposerAttachment) -> Void
    @State private var isPickingPhotos = false
    @State private var isPickingFiles = false
    @State private var photos: [PhotosPickerItem] = []
    @State private var problem: String?
    private static let log = Logger(subsystem: "com.senoldogan.lekas", category: "attachments")

    var body: some View {
        Menu {
            Button("Fotoğraflar", systemImage: "photo.on.rectangle") { isPickingPhotos = true }
            Button("Dosyalar", systemImage: "folder") { isPickingFiles = true }
        } label: {
            Label("Ekle", systemImage: "plus")
                .labelStyle(.iconOnly)
                .font(.system(size: Self.glyph, weight: .regular))
                .foregroundStyle(Tokens.inkPrimary)
                .frame(width: Self.hit, height: Self.hit)
                .contentShape(.circle)
        }
        .menuStyle(.button)
        .buttonStyle(.plain)
        .menuIndicator(.hidden)
        .photosPicker(isPresented: $isPickingPhotos, selection: $photos, matching: .any(of: [.images, .videos]))
        .onChange(of: photos) { _, picked in
            guard !picked.isEmpty else { return }
            photos = []
            Task { await load(picked) }
        }
        .fileImporter(isPresented: $isPickingFiles, allowedContentTypes: [.item], allowsMultipleSelection: true) {
            result in
            do {
                for url in try result.get() { add(try attachment(fromFile: url)) }
            } catch {
                report(error)
            }
        }
        .alert("Ek eklenemedi", isPresented: .constant(problem != nil)) {
            Button("Tamam") { problem = nil }
        } message: {
            Text(verbatim: problem ?? "")
        }
    }

    private func load(_ items: [PhotosPickerItem]) async {
        for (index, item) in items.enumerated() {
            do {
                guard let data = try await item.loadTransferable(type: Data.self) else {
                    throw CocoaError(.fileReadNoSuchFile)
                }
                let type = item.supportedContentTypes.first ?? .data
                let stem = "foto-\(index + 1)"
                if type.conforms(to: .image) {
                    add(try photoAttachment(stem: stem, data: data))
                } else {
                    let ext = type.preferredFilenameExtension ?? "bin"
                    add(ComposerAttachment(name: "\(stem).\(ext)", type: type, data: data))
                }
            } catch {
                report(error)
            }
        }
    }

    private func report(_ error: any Error) {
        Self.log.error("attachment failed: \(String(describing: error), privacy: .public)")
        problem = error.localizedDescription
    }

    #if os(iOS)
        private static let glyph: CGFloat = 20
        private static let hit: CGFloat = 36
    #else
        private static let glyph: CGFloat = 15
        private static let hit: CGFloat = 28
    #endif
}
