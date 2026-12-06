import SwiftUI

/// Settings: for now the daemon's address (a Settings scene on the Mac, a sheet on the iPhone).
struct SettingsView: View {
    @AppStorage(DaemonAddress.key) private var address = DaemonAddress.standard
    @State private var draft = ""

    var body: some View {
        Form {
            Section {
                TextField("Mac adresi", text: $draft, prompt: prompt)
                    .autocorrectionDisabled()
                    #if os(iOS)
                        .textInputAutocapitalization(.never)
                        .keyboardType(.URL)
                    #endif
                    .onSubmit(save)
            } footer: {
                Text("LEKAS'ın çalıştığı Mac. Mac'in kendisinde: \(DaemonAddress.loopback)")
                    .foregroundStyle(Tokens.inkSecondary)
            }
        }
        .formStyle(.grouped)
        .scrollContentBackground(.hidden)
        .background(Tokens.bgGrouped)
        .onAppear { draft = address }
        .onDisappear(perform: save)
    }

    private var prompt: Text {
        #if os(macOS)
            Text(verbatim: DaemonAddress.loopback)
        #else
            Text("Mac'in Tailscale adresi")
        #endif
    }

    private func save() {
        let trimmed = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmed.isEmpty, trimmed != address { address = trimmed }
    }
}
