import SwiftUI

struct ImportOptions: Codable, Equatable {
    var version = 1
    var limit = 0
    var count = -1
    var paused = false
    var priority = ""
    var project = "Project"
    var folders = "{app}"
    var filename = "{name}"
    var reuse = false

    static let tokens = ["{project}", "{date}", "{app}", "{name}", "{take}"]

    func render(_ format:String, app:String = "MoviePro") -> String {
        var result = format
        for (key,value) in zip(Self.tokens, [project,"YYYY-MM-DD",app,"Clip","001"]) {
            result = result.replacingOccurrences(of:key,with:value)
        }
        return result
    }
    var sample: String {
        (folders.isEmpty ? "" : render(folders)+"/") + render(filename) + ".mov"
    }
    var valid: Bool {
        func allowed(_ name:String) -> Bool {
            !name.isEmpty && !name.hasPrefix(".") && name.utf8.count <= 255 &&
            name == name.trimmingCharacters(in:.whitespacesAndNewlines) &&
            name.rangeOfCharacter(from:.controlCharacters.union(CharacterSet(charactersIn:"/\\:{}"))) == nil
        }
        let parts = folders.isEmpty ? [] : folders.components(separatedBy:"/")
        return version == 1 && [0,10,25,50,100].contains(limit) && (-1...999).contains(count)
            && (priority.isEmpty || ReviewStore.validKey(priority)) && allowed(project)
            && parts.count <= 5 && parts.allSatisfy{allowed(render($0,app:"Final Cut Camera"))}
            && allowed(render(filename,app:"Final Cut Camera")+".mov")
            && !filename.isEmpty && allowed(render(filename))
    }
}

struct PhoneStorage: Decodable { let free:Int64; let checked:Double }
struct SigningStatus: Decodable { let expires:Double }

@MainActor final class Management: ObservableObject {
    @Published private(set) var options = ImportOptions()
    @Published private(set) var held = false
    @Published private(set) var error = ""
    @Published var route: Int?
    @Published var chooseFiles = false
    @Published var receiving = "Idle"
    private var writable = true

    init() {
        held = fm.fileExists(atPath:file("transfer-hold").path)
        if fm.fileExists(atPath:file("management.json").path) {
            if let stored: ImportOptions = read("management.json"), stored.valid {
                options = stored
            } else {
                writable = false
                error = "Settings unreadable. The original file is preserved."
            }
        }
    }

    @discardableResult func save(_ value:ImportOptions) -> Bool {
        guard writable, value.valid else { return false }
        do {
            let path = file("management.json")
            try JSONEncoder().encode(value).write(to:path,options:.atomic)
            try fm.setAttributes([.posixPermissions:0o600],ofItemAtPath:path.path)
            options = value
            error = ""
            return true
        } catch { self.error = "Unable to save settings."; return false }
    }
    func pausePreviews() {
        var next = options
        next.paused.toggle()
        save(next)
    }
    func priority(_ key:String) {
        var next = options
        next.priority = key == options.priority ? "" : key
        save(next)
    }
    func clear() {
        var next = options
        next.paused = true
        next.priority = ""
        guard save(next) else { return }
        do { try Data().write(to:file("clear-cache"),options:.atomic) }
        catch { self.error = "Could not request cache cleanup." }
    }
    func toggleTransfers(_ queue:PhotoQueue) {
        let path = file("transfer-hold")
        do {
            if held { if fm.fileExists(atPath:path.path) { try fm.removeItem(at:path) } }
            else {
                try Data().write(to:path,options:.atomic)
                if queue.active != nil { queue.stopping = true; queue.pause() }
            }
            held.toggle()
        } catch { self.error = "Could not change transfer state." }
    }
}

struct StorageSnapshot {
    var online = false
    var phone = "Unavailable"
    var mac = "Unavailable"
    var cache = "—"
    var signing = "Unknown"
    var queued = 0
    var receiving = "Idle"

    init(now:Double = Date().timeIntervalSince1970) {
        let last: Last? = read("last-check.json")
        let transfer: Transfer? = read("progress.json")
        let run: Run? = read("running.json")
        let active = run.map {kill($0.pid,0)==0} ?? false
        online = (active && transfer != nil) || (last.map{$0.connection == "Network" && $0.errors == 0 && now-$0.checked < 70} ?? false)
        if let status:PhoneStorage = read("phone-storage.json"), online, now-status.checked < 70 {
            phone = bytes(status.free) + " free"
        }
        let root = (try? String(contentsOf:file("destination.txt"),encoding:.utf8)) ?? home.appendingPathComponent("Movies/iPhone").path
        if let attr = try? fm.attributesOfFileSystem(forPath:root),let free = attr[.systemFreeSize] as? NSNumber {
            mac = bytes(free.int64Value) + " free"
        }
        if let value:CacheSnapshot = read("preview-cache.json"),let used = value.used {
            cache = bytes(used)
        }
        if let status:SigningStatus = read("renewal/status.json") {
            let h = Int(max(0,status.expires-now)/3600)
            signing = status.expires <= now ? "Expired" : (h == 0 ? "Under 1h" : "\(h / 24)d \(h % 24)h left")
        }
        queued = ((try? fm.contentsOfDirectory(atPath:file("").path)) ?? []).filter{$0.hasPrefix("request-")}.count
        if active, let transfer { receiving = bytes(transfer.done)+" / "+bytes(transfer.total) }
    }
}

struct TakePortMenu: View {
    @Environment(\.openWindow) private var openWindow
    @Environment(\.dismiss) private var dismiss
    @ObservedObject var model: Management
    @ObservedObject var queue: PhotoQueue
    @ObservedObject var files: FileQueue
    private func open(_ index:Int, choose:Bool = false) {
        dismiss()
        model.chooseFiles = choose
        model.route = index
        openWindow(id:"main")
        NSApp.activate(ignoringOtherApps:true)
    }
    private func line(_ name:String,_ value:String,_ icon:String) -> some View {
        HStack {
            Image(systemName:icon).frame(width:17).foregroundStyle(.secondary)
            Text(name)
            Spacer()
            Text(value).monospacedDigit().foregroundStyle(.secondary).font(.caption).lineLimit(1)
        }
    }
    var body: some View {
        TimelineView(.periodic(from:.now,by:1)) { context in
            let data = StorageSnapshot(now:context.date.timeIntervalSince1970)
            let active = queue.jobs.first { $0.id == queue.active }
            VStack(alignment:.leading,spacing:11) {
                HStack {
                    Image(nsImage:Brand.icon).resizable().frame(width:26,height:26)
                    Text("TakePort").font(.headline)
                    Spacer()
                    Circle().fill(data.online ? Color.green : Color.orange).frame(width:8,height:8)
                    Text(data.online ? "Connected" : "Offline").font(.callout)
                }
                Divider()
                line("iPhone",data.phone,"iphone")
                line("Mac destination",data.mac,"internaldrive")
                line("Preview cache",data.cache,"film.stack")
                line("Queued files",String(data.queued + queue.pending.count + files.pending.count),"tray.full")
                line("Receiving",data.receiving == "Idle" ? "Idle" : (model.receiving == "Idle" ? data.receiving : model.receiving),"arrow.down")
                line("Sending",active.map{$0.phase == "sending" ? queue.meter.summary(total:$0.size) : $0.status} ?? "Idle","arrow.up")
                if let job=files.jobs.first(where:{$0.id==files.active}) {
                    line(job.action == "send" ? "Files to iPhone" : "Files to Mac",files.meter.summary(total:job.size),"folder")
                }
                line("Receiver signing",data.signing,"checkmark.seal")
                Divider()
                HStack {
                    Button("Send to Photos…"){open(2,choose:true)}.disabled(model.held).buttonStyle(.borderedProminent).tint(.blue)
                    Button("Open TakePort"){open(0)}
                    Spacer()
                    Button {open(4)} label:{Image(systemName:"gearshape")}.help("Settings").accessibilityLabel("Settings")
                }
                Button("Shared Files…"){open(5)}
                HStack {
                    Button(model.held ? "Resume Transfers":"Pause Transfers"){model.toggleTransfers(queue); if model.held {files.pause()}}
                    Spacer()
                    Button("Quit"){NSApp.terminate(nil)}.disabled(queue.active != nil || files.active != nil)
                }
                if model.held { Text("Queued sends still require Send.").font(.caption).foregroundStyle(.secondary) }
                if !model.error.isEmpty { Text(model.error).foregroundStyle(.red) }
            }.padding(16).frame(width:335)
        }
    }
}

struct ManagementView: View {
    @ObservedObject var model: Management
    let clips: [Clip]
    let cache: CacheSnapshot?
    @State private var draft = ImportOptions()
    @State private var confirm = false
    private func metric(_ label:String,_ value:String,_ icon:String) -> some View {
        VStack(alignment:.leading,spacing:6) {
            Label(label,systemImage:icon).font(.callout).foregroundStyle(.secondary)
            Text(value).font(.title3.weight(.semibold)).monospacedDigit()
        }.frame(maxWidth:.infinity,alignment:.leading).padding(13)
            .background(Color(nsColor:.textBackgroundColor),in:RoundedRectangle(cornerRadius:10))
    }
    private var controls: some View {
        VStack(alignment:.leading,spacing:13) {
            Label("Smart Cache",systemImage:"film.stack").font(.headline)
            Picker("Cache limit",selection:$draft.limit) {
                Text("No limit").tag(0)
                ForEach([10,25,50,100],id:\.self){ Text("\($0) GB").tag($0) }
            }
            HStack {
                Text("Preload")
                Spacer()
                Stepper(draft.count == -1 ? "All clips" : (draft.count == 0 ? "On demand" : "\(draft.count) newest"),value:$draft.count,in:-1...999)
                Menu {
                    ForEach([-1,0,1,3,5,10,20,50,100],id:\.self) { i in
                        Button(i == -1 ? "All clips" : i == 0 ? "On demand" : String(i)) {draft.count=i}
                    }
                } label:{Image(systemName:"chevron.down")}.menuStyle(.borderlessButton).fixedSize()
            }
            let priority = clips.first{$0.id == model.options.priority}
            Picker("Buffer first",selection:Binding(get:{priority?.id ?? ""},set:{model.priority($0)})) {
                Text("Newest first").tag("")
                ForEach(clips){ Text($0.name).tag($0.id) }
            }
            Text("Opening a preview takes priority. Older, less recently used previews are removed as needed. TakePort reserves 15 GiB of free space.")
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
            Divider()
            HStack {
                Button(model.options.paused ? "Resume Buffering" : "Pause Buffering"){model.pausePreviews()}
                Button("Clear Cache…"){confirm=true}
            }
            if fm.fileExists(atPath:file("clear-cache").path) {Text("Waiting for the preview worker…")}
            else if model.options.paused {Text("Buffering paused. Ready clips still play.").foregroundStyle(.secondary)}
            let active = clips.first {cache?.entries[$0.id]?.phase == "Buffering"}
            if let active, let entry = cache?.entries[active.id] {
                Text(active.name).lineLimit(1).truncationMode(.middle)
                ProgressView(value:Double(entry.done),total:Double(active.size)).tint(.blue)
            }
        }
    }
    private var naming: some View {
        VStack(alignment:.leading,spacing:11) {
            Label("Smart Organization",systemImage:"folder.badge.gearshape").font(.headline)
            Grid(alignment:.leading,horizontalSpacing:12,verticalSpacing:9) {
                GridRow {Text("Project");TextField("Project",text:$draft.project)}
                GridRow {Text("Folders");TextField("Destination root",text:$draft.folders)}
                GridRow {Text("Filename");TextField("{name}",text:$draft.filename)}
            }.textFieldStyle(.roundedBorder)
            Text("{project}   {date}   {app}   {name}   {take}").font(.system(.caption,design:.monospaced))
            Text("Use / between folders. The date comes from the recording. Take numbers are global. The original extension is preserved.")
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
            HStack {
                Button("Original names"){draft.folders="{app}";draft.filename="{name}"}
                Button("Project & date"){draft.folders="{project}/{date}/{app}";draft.filename="Take-{take}"}
            }
            Text(draft.valid ? draft.sample : "Check the names and template tokens.")
                .font(.system(.callout,design:.monospaced)).foregroundStyle(draft.valid ? Color.primary : Color.red)
                .textSelection(.enabled).padding(9).frame(maxWidth:.infinity,alignment:.leading).background(.quaternary,in:RoundedRectangle(cornerRadius:6))
            Divider()
            Toggle("Reuse identical Mac copies across folders",isOn:$draft.reuse)
            Text("History labels identical imports. Reuse points both entries at one verified file. Previously confirmed sends are skipped unless you choose Send Again.")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
        }
    }
    private var changes: ImportOptions {
        var result = draft
        result.priority = model.options.priority
        result.paused = model.options.paused
        return result
    }
    var body: some View {
        VStack {
            ScrollView {
                let storage = StorageSnapshot()
                HStack {
                    metric("iPhone",storage.phone,"iphone")
                    metric("Mac destination",storage.mac,"internaldrive")
                    metric("Preview cache",storage.cache,"film")
                }
                HStack(alignment:.top,spacing:12) {
                    controls.padding(16).frame(maxWidth:.infinity,alignment:.leading)
                        .background(Color(nsColor:.textBackgroundColor),in:RoundedRectangle(cornerRadius:12))
                    naming.padding(16).frame(maxWidth:.infinity,alignment:.leading)
                        .background(Color(nsColor:.textBackgroundColor),in:RoundedRectangle(cornerRadius:12))
                }
            }
            HStack {
                Text(!model.error.isEmpty ? "Check settings" : changes == model.options ? "Settings saved" : "Apply changes to future imports and preview buffering.").foregroundStyle(.secondary)
                Spacer()
                Button("Revert"){draft=model.options}.disabled(changes == model.options)
                Button("Apply Settings"){model.save(changes)}.disabled(!changes.valid || changes == model.options)
                    .buttonStyle(.borderedProminent).tint(.blue)
            }
        }.onAppear{draft=model.options}
        .alert("Clear temporary previews?",isPresented:$confirm) {
            Button("Cancel",role:.cancel){}
            Button("Clear Cache",role:.destructive){model.clear()}
        } message:{Text("Pauses buffering and removes temporary previews and partial previews. Active previews, queued imports, saved files and iPhone originals are preserved.")}
    }
}
