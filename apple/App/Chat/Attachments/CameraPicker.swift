#if os(iOS)
    import SwiftUI
    import UIKit

    /// The system camera: one photo, handed over downscaled as a JPEG attachment.
    struct CameraPicker: UIViewControllerRepresentable {
        let taken: (Result<ComposerAttachment, any Error>) -> Void
        @Environment(\.dismiss) private var dismiss

        func makeUIViewController(context: Context) -> UIImagePickerController {
            let picker = UIImagePickerController()
            picker.sourceType = .camera
            picker.delegate = context.coordinator
            return picker
        }

        func updateUIViewController(_ picker: UIImagePickerController, context: Context) {}

        func makeCoordinator() -> Coordinator { Coordinator(parent: self) }

        final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
            let parent: CameraPicker

            init(parent: CameraPicker) { self.parent = parent }

            // UIKit's own signature: the info dictionary is `[InfoKey: Any]`.
            func imagePickerController(
                _ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]
            ) {
                let stem = "kamera-\(Int(Date.now.timeIntervalSince1970))"
                parent.taken(
                    Result {
                        guard let image = info[.originalImage] as? UIImage, let data = image.jpegData(compressionQuality: 1)
                        else { throw UnreadablePhotoError(name: stem) }
                        return try photoAttachment(stem: stem, data: data)
                    })
                parent.dismiss()
            }

            func imagePickerControllerDidCancel(_ picker: UIImagePickerController) { parent.dismiss() }
        }
    }
#endif
