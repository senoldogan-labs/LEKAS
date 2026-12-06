import SwiftUI

@main
struct LekasApp: App {
    var body: some Scene {
        WindowGroup {
            ChatView()
                .frame(minWidth: 360, minHeight: 480)
                .preferredColorScheme(.light)
        }
    }
}
