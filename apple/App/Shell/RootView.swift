import LekasKit
import SwiftUI

/// What the sidebar can select.
enum SidebarItem: Hashable {
    case chat
    /// One run: the chat scrolls to its turn.
    case run(String)
}

/// The shell: one `NavigationSplitView` for both platforms (components.md, Navigation). The iPhone opens on the
/// chat and pushes back to the list; the Mac shows the list as a sidebar beside the chat.
struct RootView: View {
    @State private var model = ChatModel()
    @AppStorage(DaemonAddress.key) private var address = DaemonAddress.standard
    @State private var column = NavigationSplitViewColumn.detail
    @State private var selection: SidebarItem? = .chat
    @State private var showsSettings = false

    var body: some View {
        NavigationSplitView(preferredCompactColumn: $column) {
            Sidebar(runs: model.runs, selection: $selection) { item in
                selection = item
                column = .detail
            }
            .navigationSplitViewColumnWidth(min: 200, ideal: 240, max: 320)
        } detail: {
            #if os(iOS)
                ChatScreen(model: model, focus: focusedRun).toolbar { menu }
            #else
                ChatScreen(model: model, focus: focusedRun).navigationTitle("Sohbet").toolbarBackgroundVisibility(.hidden, for: .windowToolbar)
            #endif
        }
        .task(id: address) { await model.connect(to: address) }
        #if os(iOS)
            .sheet(isPresented: $showsSettings) {
                NavigationStack {
                    SettingsView()
                        .navigationTitle("Ayarlar")
                        .toolbar { Button("Bitti", role: .confirm) { showsSettings = false } }
                }
            }
        #endif
    }

    private var focusedRun: String? {
        if case .run(let runId) = selection { runId } else { nil }
    }

    #if os(iOS)
        /// One item per side, so the system draws glass circles rather than a capsule group.
        @ToolbarContentBuilder
        private var menu: some ToolbarContent {
            ToolbarItem(placement: .principal) {
                Text(verbatim: "LEKAS").font(.headline).foregroundStyle(Tokens.inkPrimary)
            }
            ToolbarItem(placement: .topBarTrailing) {
                Menu {
                    Button("Çalışmalar", systemImage: "list.bullet") { column = .sidebar }
                    Button("Ayarlar", systemImage: "gearshape") { showsSettings = true }
                } label: {
                    Label("Daha fazla", systemImage: "ellipsis")
                }
            }
        }
    #endif
}

/// The list column: the chat, then (once the daemon is reached) the newest runs. Selection is drawn by LEKAS, not
/// the system: the system fills a focused Mac sidebar row with the accent (ink), and tokens.md wants a quiet
/// `signal.selectionFill` with the text staying ink.
struct Sidebar: View {
    let runs: [RunSummary]
    @Binding var selection: SidebarItem?
    let choose: (SidebarItem) -> Void

    var body: some View {
        List {
            SidebarRow(isSelected: selection == .chat, action: { choose(.chat) }) {
                Label("Sohbet", systemImage: "bubble.left")
            }
            if !runs.isEmpty {
                Section("Çalışmalar") {
                    ForEach(runs) { run in
                        SidebarRow(isSelected: selection == .run(run.runId), action: { choose(.run(run.runId)) }) {
                            RunRow(run: run)
                        }
                    }
                }
            }
        }
        .navigationTitle(Text(verbatim: "LEKAS"))
    }
}

/// A sidebar row with LEKAS's selection fill (components.md, Sidebar and list rows).
struct SidebarRow<Content: View>: View {
    let isSelected: Bool
    let action: () -> Void
    @ViewBuilder let content: Content

    var body: some View {
        Button(action: action) {
            content
                .foregroundStyle(Tokens.inkPrimary)
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
        .listRowBackground(
            RoundedRectangle(cornerRadius: 6, style: .continuous)
                .fill(isSelected ? Tokens.signalSelectionFill : .clear)
                .padding(.horizontal, 10)
        )
    }
}
