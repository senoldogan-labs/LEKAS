import SwiftUI

/// Settings: for now the daemon's address (a Settings scene on the Mac, a sheet on the iPhone).
struct SettingsView: View {
    @AppStorage(DaemonAddress.key) private var address = DaemonAddress.standard
    @State private var draft = ""

    var body: some View {
        Form {
            Section {
                TextField("Mac adresi", text: $draft, prompt: Text(verbatim: DaemonAddress.standard))
                    .autocorrectionDisabled()
                    #if os(iOS)
                        .textInputAutocapitalization(.never)
                        .keyboardType(.URL)
                    #endif
                    .onSubmit(save)
            } footer: {
                Text("LEKAS'ın çalıştığı Mac. Bu Mac'te: \(DaemonAddress.standard)")
                    .foregroundStyle(Tokens.inkSecondary)
            }
        }
        .formStyle(.grouped)
        .scrollContentBackground(.hidden)
        .background(Tokens.bgGrouped)
        .onAppear { draft = address }
        .onDisappear(perform: save)
    }

    private func save() {
        let trimmed = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmed.isEmpty, trimmed != address { address = trimmed }
    }
}
