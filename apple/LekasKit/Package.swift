// swift-tools-version: 6.0
import PackageDescription

// LekasKit: the platform-free part of the LEKAS apps (models, stream parsing, view state).
// It must build and test on Linux: no SwiftUI, AppKit, UIKit, Combine or os imports here.
let package = Package(
    name: "LekasKit",
    platforms: [.macOS(.v15), .iOS(.v18)],
    products: [.library(name: "LekasKit", targets: ["LekasKit"])],
    targets: [
        .target(name: "LekasKit"),
        .testTarget(name: "LekasKitTests", dependencies: ["LekasKit"]),
    ],
    swiftLanguageModes: [.v6]
)
