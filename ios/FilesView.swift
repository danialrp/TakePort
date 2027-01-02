#if os(iOS)
import SwiftUI
import UniformTypeIdentifiers

struct FilesView: View {
    @State private var list:[URL] = []
    @State private var choose = false
    @State private var message = ""
    @State private var busy = false
    @Environment(\.scenePhase) private var phase

    private func refresh() {
        do {try SharedFiles.prepare(); list = try SharedFiles.list()}
        catch {message = "Could not read the Shared folder."}
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Label("On My iPhone → TakePort → Shared", systemImage:"folder.fill")
                    Text("Add files here. In TakePort on your Mac, open Files and click Refresh to download them over Wi-Fi.")
                        .font(.callout).foregroundStyle(.secondary)
                    Button {choose=true} label:{Label("Add Files…",systemImage:"plus.circle.fill")}.disabled(busy)
                    if busy {ProgressView()}
                    if !message.isEmpty {Text(message).font(.callout).foregroundStyle(.secondary)}
                }
                Section("Shared files · \(list.count)") {
                    if list.isEmpty {Text("No shared files yet").foregroundStyle(.secondary)}
                    ForEach(list,id:\.self) { url in
                        HStack {
                            Image(systemName:"doc")
                            Text(url.lastPathComponent).lineLimit(2).truncationMode(.middle)
                            Spacer()
                            ShareLink(item:url)
                        }
                    }
                }
            }
            .navigationTitle("Shared")
            .toolbar {Button("Refresh"){refresh()}}
            .refreshable {refresh()}
            .onAppear {refresh()}
            .onChange(of:phase) { _, next in if next == .active {refresh()} }
            .fileImporter(isPresented:$choose,allowedContentTypes:[.data],allowsMultipleSelection:true) { selection in
                guard case .success(let urls) = selection else {message="Selection unavailable."; return}
                busy=true
                Task {
                    let count = await Task.detached {
                        var count = 0
                        for url in urls {
                            let scoped = url.startAccessingSecurityScopedResource()
                            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
                            var error:NSError?
                            let coordinator=NSFileCoordinator()
                            coordinator.coordinate(readingItemAt:url,options:[],error:&error) { readable in
                                if (try? SharedFiles.copy(readable,name:url.lastPathComponent,to:SharedFiles.folder)) != nil { count += 1 }
                            }
                        }
                        return count
                    }.value
                    busy=false
                    message="Added \(count) of \(urls.count) to Shared."
                    refresh()
                }
            }
        }
    }
}
#endif
