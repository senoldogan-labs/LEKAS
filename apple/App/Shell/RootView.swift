import SwiftUI

/// What the sidebar can select.
enum SidebarItem: Hashable {
    case chat
}

/// The shell: one `NavigationSplitView` for both platforms (components.md, Navigation). The iPhone opens on the
/// chat and pushes back to the list; the Mac shows the list as a sidebar beside the chat.
struct RootView: View {
    @State private var column = NavigationSplitViewColumn.detail
    @State private var selection: SidebarItem? = .chat

    var body: some View {
        NavigationSplitView(preferredCompactColumn: $column) {
            Sidebar(selection: $selection) { item in
                selection = item
                column = .detail
            }
            .navigationSplitViewColumnWidth(min: 200, ideal: 240, max: 320)
        } detail: {
            #if os(iOS)
                ChatScreen().toolbar { menu }
            #else
                ChatScreen().navigationTitle("Sohbet").toolbarBackgroundVisibility(.hidden, for: .windowToolbar)
            #endif
        }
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
    @Binding var selection: SidebarItem?
    let choose: (SidebarItem) -> Void

    var body: some View {
        List {
            SidebarRow(isSelected: selection == .chat, action: { choose(.chat) }) {
                Label("Sohbet", systemImage: "bubble.left")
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
