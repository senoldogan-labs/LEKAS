import ImageIO
import SwiftUI
import UniformTypeIdentifiers

/// A file the owner added to the next message. It is uploaded as soon as it is picked; the message names it by the
/// id the daemon gave it.
struct ComposerAttachment: Identifiable, Sendable {
    enum Upload: Equatable, Sendable {
        case sending
        case sent(id: String)
        case failed
    }

    let id = UUID()
    let name: String
    let type: UTType
    let data: Data
    let thumbnail: Image?
    var upload = Upload.sending

    init(name: String, type: UTType, data: Data) {
        self.name = name
        self.type = type
        self.data = data
        thumbnail = type.conforms(to: .image) ? Self.downscaled(data, longEdge: 160).map { Image(decorative: $0, scale: 2) } : nil
    }

    var mime: String { type.preferredMIMEType ?? "application/octet-stream" }

    var uploadedId: String? {
        guard case .sent(let id) = upload else { return nil }
        return id
    }

    /// `data` decoded by ImageIO at most `longEdge` px on its long edge (never upscaled), upright.
    static func downscaled(_ data: Data, longEdge: Int) -> CGImage? {
        let options: [CFString: NSNumber] = [
            kCGImageSourceCreateThumbnailFromImageAlways: NSNumber(value: true),
            kCGImageSourceCreateThumbnailWithTransform: NSNumber(value: true),
            kCGImageSourceThumbnailMaxPixelSize: NSNumber(value: longEdge),
        ]
        guard let source = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
        return CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
    }
}

/// A photo that cannot be read as an image.
struct UnreadablePhotoError: Error, CustomStringConvertible {
    let name: String

    var description: String { "\(name) could not be read as an image" }
}

/// A photo (Photos or the camera) as it is sent: at most 2048 px on its long edge, as a JPEG, whatever it was taken
/// as (HEIC included). `stem` is the name without an extension.
func photoAttachment(stem: String, data: Data) throws -> ComposerAttachment {
    let jpeg = NSMutableData()
    guard let image = ComposerAttachment.downscaled(data, longEdge: 2048),
        let destination = CGImageDestinationCreateWithData(jpeg, UTType.jpeg.identifier as CFString, 1, nil)
    else { throw UnreadablePhotoError(name: stem) }
    let quality: [CFString: NSNumber] = [kCGImageDestinationLossyCompressionQuality: NSNumber(value: 0.85)]
    CGImageDestinationAddImage(destination, image, quality as CFDictionary)
    guard CGImageDestinationFinalize(destination) else { throw UnreadablePhotoError(name: stem) }
    return ComposerAttachment(name: "\(stem).jpg", type: .jpeg, data: jpeg as Data)
}

/// Reads a file the owner picked in Files (or the Mac's open panel), inside its security scope, as it is.
func attachment(fromFile url: URL) throws -> ComposerAttachment {
    let scoped = url.startAccessingSecurityScopedResource()
    defer { if scoped { url.stopAccessingSecurityScopedResource() } }
    let data = try Data(contentsOf: url)
    return ComposerAttachment(name: url.lastPathComponent, type: UTType(filenameExtension: url.pathExtension) ?? .data, data: data)
}
