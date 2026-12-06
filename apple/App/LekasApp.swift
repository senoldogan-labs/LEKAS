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
        #if os(macOS)
            Settings {
                SettingsView().frame(width: 640)
            }
        #endif
    }
}

/// Where the daemon answers. On the Mac the app talks to the loopback port directly (docs/connectivity.md); the
/// iPhone has no default and asks for the Mac's Tailscale address.
enum DaemonAddress {
    static let key = "daemonAddress"
    static let loopback = "http://127.0.0.1:8790"
    #if os(macOS)
        static let standard = loopback
    #else
        static let standard = ""
    #endif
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
