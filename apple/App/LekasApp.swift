import SwiftUI

@main
struct LekasApp: App {
    var body: some Scene {
        WindowGroup {
            RootView()
                .preferredColorScheme(ScreenshotAppearance.forced)
                #if os(macOS)
                    .frame(minWidth: 720, minHeight: 480)
                    .containerBackground(Tokens.bgCanvas, for: .window)
                #endif
        }
    }
}

/// Debug builds take `-appearance light|dark` so screenshots of both appearances need no change to system settings.
enum ScreenshotAppearance {
    static var forced: ColorScheme? {
        #if DEBUG
            switch UserDefaults.standard.string(forKey: "appearance") {
            case "light": .light
            case "dark": .dark
            default: nil
            }
        #else
            nil
        #endif
    }
}
