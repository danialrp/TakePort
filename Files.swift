import SwiftUI
import CryptoKit
import UniformTypeIdentifiers

struct SharedItem: Codable, Identifiable {
    let name:String
    let size:Int64
    let modified:Double
    var id:String { name }
}

struct FileJob: Codable, Identifiable {
    let id:String
    let action:String
    let name:String
    let size:Int64
    let modified:Double
    let path:String?
    let inode:UInt64?
    let destination:String
    var phase="queued"
    var done:Int64=0
    var message=""
    var location:String?

    static func allowed(_ name:String) -> Bool {
        !name.isEmpty && !name.hasPrefix(".") && name.utf8.count<=255 &&
        name.rangeOfCharacter(from:.controlCharacters.union(CharacterSet(charactersIn:"/:\\")))==nil
    }
    static func send(_ url:URL, to destination:String) -> FileJob? {
        guard url.isFileURL, [nil,"","localhost"].contains(url.host), allowed(url.lastPathComponent),
              let attrs=try? FileManager.default.attributesOfItem(atPath:url.path),
              attrs[.type] as? FileAttributeType == .typeRegular,
              let size=attrs[.size] as? NSNumber,let inode=attrs[.systemFileNumber] as? NSNumber,
              let modified=attrs[.modificationDate] as? Date else {return nil}
        return FileJob(id:UUID().uuidString,action:"send",name:url.lastPathComponent,
                       size:size.int64Value,modified:modified.timeIntervalSince1970,
                       path:url.standardizedFileURL.path,inode:inode.uint64Value,destination:destination)
    }
}

private struct FileEvent:Decodable {
    let phase:String
    let done:Int64?
    let items:[SharedItem]?
    let message,location:String?
}

@MainActor final class FileQueue: ObservableObject {
    @Published private(set) var jobs:[FileJob]=[]
    @Published private(set) var items:[SharedItem]=[]
    @Published private(set) var active:String?
    @Published private(set) var meter=TransferMeter()
    @Published var note=""
    @Published var error=""
    @Published var checked:Date?
    @Published var pausing=false
    private let project:URL
    private let destination:String
    private var state:URL {project.appendingPathComponent("state",isDirectory:true)}
    private var store:URL {state.appendingPathComponent("files-queue.json")}
    private var writable=true
    var pending:[FileJob] {jobs.filter{$0.phase != "complete"}}
    var held:Bool { FileManager.default.fileExists(atPath:state.appendingPathComponent("transfer-hold").path) }
    private func pauseFile(_ id:String)->URL {state.appendingPathComponent("file-pause-"+id)}
    private static func identity(_ project:URL) -> String {
        struct Config:Decodable {let serial:String}
        guard let data=try? Data(contentsOf:project.appendingPathComponent("device.json")),
              let config=try? JSONDecoder().decode(Config.self,from:data),!config.serial.isEmpty else {return ""}
        return SHA256.hash(data:Data(config.serial.utf8)).map{String(format:"%02x",$0)}.joined()
    }
    init(project:URL) {
        self.project=project
        destination=Self.identity(project)
        guard FileManager.default.fileExists(atPath:store.path) else {return}
        do {
            let old=try JSONDecoder().decode([FileJob].self,from:Data(contentsOf:store))
            guard Set(old.map(\.id)).count == old.count,old.allSatisfy({
                UUID(uuidString:$0.id)?.uuidString == $0.id && $0.size>=0 && $0.destination==destination &&
                FileJob.allowed($0.name) && ["send","get"].contains($0.action)
            }) else {throw CocoaError(.fileReadCorruptFile)}
            jobs=old.map { job in
                var next=job
                if job.phase == "active" { next.phase="blocked";next.message="Interrupted. Resume when ready." }
                return next
            }
        } catch {writable=false; self.error="The saved Files queue is unreadable or belongs to another iPhone. The original is preserved."}
    }

    private func configured() -> Bool {
        guard writable else {return false}
        guard !destination.isEmpty, destination==Self.identity(project) else {
            error="Check your paired device configuration and reopen TakePort."
            return false
        }
        return true
    }
    @discardableResult private func persist()->Bool {
        guard configured() else {return false}
        do {
            try FileManager.default.createDirectory(at:state,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
            try JSONEncoder().encode(jobs).write(to:store,options:.atomic)
            try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:store.path)
            return true
        } catch {writable=false;self.error="Cannot save the Files queue. Check disk space and reopen TakePort.";return false}
    }
    func add(_ urls:[URL]) {
        guard configured() else {return}
        var paths=Set(pending.compactMap(\.path))
        var count=0
        for url in urls {
            guard let job=FileJob.send(url,to:destination),let path=job.path,paths.insert(path).inserted else {continue}
            jobs.append(job)
            count+=1
        }
        note="Queued \(count) of \(urls.count). Folders, links and repeated paths are skipped."
        persist()
    }
    func receive(_ selected:[SharedItem]) {
        guard configured() else {return}
        for item in selected where FileJob.allowed(item.name) {
            if pending.contains(where:{$0.action=="get" && $0.name==item.name}) {continue}
            jobs.append(FileJob(id:UUID().uuidString,action:"get",name:item.name,size:item.size,
                modified:item.modified,path:nil,inode:nil,destination:destination))
        }
        persist()
    }
    func choose() {
        let picker=NSOpenPanel()
        picker.canChooseDirectories=false
        picker.allowsMultipleSelection=true
        picker.resolvesAliases=false
        picker.prompt="Add to Files Queue"
        if picker.runModal() == .OK {add(picker.urls)}
    }
    func remove(_ id:String) {
        guard active==nil,configured(),jobs.contains(where:{$0.id==id}) else {return}
        try? FileManager.default.removeItem(at:pauseFile(id))
        jobs.removeAll{$0.id==id}
        persist()
    }
    func clear() {
        guard active==nil,configured() else {return}
        jobs.removeAll{$0.phase=="complete"}
        persist()
    }
    func pause() {
        guard let active,active != "list" else {return}
        do {try Data().write(to:pauseFile(active),options:.atomic); pausing=true}
        catch {self.error="Pause failed. Check free space."}
    }
    func refresh() { start(list:true) }
    func start(list:Bool=false,only:String?=nil) {
        guard active==nil,configured(),!held else {return}
        let batch=list ? ["list"] : pending.filter{only==nil || only==$0.id}.map(\.id)
        guard let first=batch.first else {return}
        active=first
        error=""
        note=""
        Task {
            defer {active=nil;pausing=false}
            for id in batch {
                guard !held,!pausing,configured() else {break}
                active=id
                meter=TransferMeter()
                if id=="list" {
                    let request=["action":"list","destination":destination]
                    if let data=try? JSONEncoder().encode(request) {_ = await execute(data,index:nil)}
                    break
                }
                guard let i=jobs.firstIndex(where:{$0.id==id}) else {break}
                try? FileManager.default.removeItem(at:pauseFile(id))
                jobs[i].phase="active"
                jobs[i].message=""
                guard persist(),let data=try? JSONEncoder().encode(jobs[i]) else {break}
                let result=await execute(data,index:i)
                guard persist(),result else {break}
            }
        }
    }

    private func execute(_ data:Data,index:Int?) async -> Bool {
        let process=Process(), input=Pipe(), output=Pipe()
        process.executableURL=project.appendingPathComponent(".venv/bin/python")
        process.arguments=[project.appendingPathComponent("shared_files.py").path]
        process.standardInput=input
        process.standardOutput=output
        process.standardError=FileHandle.nullDevice
        var terminal:FileEvent?
        do {
            try process.run()
            try input.fileHandleForWriting.write(contentsOf:data+Data([10]))
            try input.fileHandleForWriting.close()
            for try await line in output.fileHandleForReading.bytes.lines {
                let event=try JSONDecoder().decode(FileEvent.self,from:Data(line.utf8))
                if event.phase=="progress",let i=index,let done=event.done {
                    meter.sample(done)
                    jobs[i].done=done
                } else {terminal=event}
            }
        } catch { if process.isRunning {process.terminate()} }
        if let i=index {
            if terminal?.phase=="complete",terminal?.done==jobs[i].size,
               let path=terminal?.location,!path.isEmpty {
                jobs[i].phase="complete"
                jobs[i].done=jobs[i].size
                jobs[i].location=path
                if jobs[i].action=="send" { checked=nil }
                return true
            }
            jobs[i].phase="blocked"
            jobs[i].message=terminal?.message ?? "Interrupted. Resume to verify the copy."
        } else if terminal?.phase=="list",let rows=terminal?.items {
            items=rows
            checked=Date()
            return true
        } else {error=terminal?.message ?? "Unable to open Shared. Check your iPhone."}
        return false
    }
}

struct FileDesk:View {
    @ObservedObject var queue:FileQueue
    let root:URL
    let busy:Bool
    @State private var selection=Set<String>()
    private var locked:Bool {busy || queue.active != nil}
    private var selected:[SharedItem] {queue.items.filter{selection.contains($0.id)}}
    var body:some View {
        VStack(alignment:.leading,spacing:12) {
            HStack {
                Label("On My iPhone → TakePort → Shared",systemImage:"iphone").font(.headline)
                Spacer()
                Button("Choose Files…"){queue.choose()}
                Button("Refresh"){queue.refresh()}.disabled(locked)
            }
            Text("Drop files here to send them to Files. On iPhone, save to Shared, then refresh here and select files to bring back.")
                .foregroundStyle(.secondary)
            if !queue.error.isEmpty { Text(queue.error).foregroundStyle(.red) }
            if !queue.note.isEmpty { Text(queue.note).foregroundStyle(.secondary) }
            HStack(alignment:.top,spacing:14) {
                VStack(alignment:.leading) {
                    HStack {
                        Text("Shared on iPhone").font(.headline)
                        Spacer()
                        Button("Queue Downloads (\(selected.count))"){queue.receive(selected);selection=[]}.disabled(selected.isEmpty || locked)
                    }
                    if queue.active=="list" {ProgressView().frame(maxWidth:.infinity,maxHeight:.infinity)}
                    else if queue.items.isEmpty {
                        Text(queue.checked == nil ? "Click Refresh to list the shared folder." : "This folder is empty.")
                            .foregroundStyle(.secondary).frame(maxWidth:.infinity,maxHeight:.infinity)
                    } else {
                        List(queue.items,selection:$selection) { item in
                            HStack {
                                Image(systemName:"doc")
                                Text(item.name).truncationMode(.middle).lineLimit(1).help(item.name)
                                Spacer()
                                Text(bytes(item.size)).font(.caption).foregroundStyle(.secondary)
                            }.padding(.vertical,4).tag(item.id)
                        }.listStyle(.plain)
                    }
                    Text(queue.checked.map{"Updated "+stamp($0.timeIntervalSince1970)} ?? "Refresh after adding files.").font(.caption).foregroundStyle(.secondary)
                }.frame(minWidth:305,maxWidth:.infinity).padding(14).background(Color(nsColor:.textBackgroundColor),in:RoundedRectangle(cornerRadius:12))
                VStack(alignment:.leading) {
                    HStack {
                        Text("Transfer queue").font(.headline)
                        Spacer()
                        Button("Clear Completed"){queue.clear()}.disabled(locked || !queue.jobs.contains{$0.phase=="complete"})
                    }
                    ScrollView {
                        if queue.jobs.isEmpty {Text("No files queued").foregroundStyle(.secondary).padding(30)}
                        LazyVStack(spacing:10) {
                            ForEach(queue.jobs) { job in row(job);Divider() }
                        }
                    }.frame(maxWidth:.infinity,maxHeight:.infinity)
                    HStack {
                        Text("\(queue.pending.count) pending").foregroundStyle(.secondary)
                        Spacer()
                        if queue.active != nil && queue.active != "list" {
                            Button(queue.pausing ? "Pausing…" : "Pause"){queue.pause()}.disabled(queue.pausing)
                        } else {
                            Button("Start Transfers"){queue.start()}.disabled(locked || queue.pending.isEmpty)
                                .buttonStyle(.borderedProminent).tint(.blue)
                        }
                    }
                }.frame(minWidth:405,maxWidth:.infinity).padding(14).background(Color(nsColor:.textBackgroundColor),in:RoundedRectangle(cornerRadius:12))
            }
            HStack {
                Label(root.appendingPathComponent("Shared").path,systemImage:"folder").lineLimit(1).truncationMode(.middle).textSelection(.enabled)
                Spacer()
                Button("Open in Finder"){
                    let dir=root.appendingPathComponent("Shared")
                    NSWorkspace.shared.open(FileManager.default.fileExists(atPath:dir.path) ? dir : root)
                }
            }.foregroundStyle(.secondary)
        }.onChange(of:queue.checked){_,_ in selection=[]}
    }

    private func row(_ job:FileJob)->some View {
        HStack {
            Image(systemName:job.action=="send" ? "arrow.up.circle":"arrow.down.circle").foregroundStyle(.blue)
            VStack(alignment:.leading,spacing:4) {
                Text(job.name).fontWeight(.medium).lineLimit(1).truncationMode(.middle)
                Text((job.action=="send" ? "To iPhone" : "To Mac")+" · "+bytes(job.size)).font(.caption).foregroundStyle(.secondary)
                if job.phase=="active" {
                    ProgressView(value:Double(job.done),total:Double(max(1,job.size)))
                    Text(job.done==job.size ? "Verifying copy…" : queue.meter.summary(total:job.size)).font(.caption)
                }
                if !job.message.isEmpty {Text(job.message).font(.caption).foregroundStyle(.secondary)}
                if let path=job.location {Text(path).font(.caption).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle).help(path)}
            }
            Spacer()
            if job.phase=="blocked" {Button("Resume"){queue.start(only:job.id)}.disabled(locked)}
            if job.phase=="complete" {
                Image(systemName:"checkmark.circle.fill").foregroundStyle(.green)
                if job.action=="get",let path=job.location {
                    Button {NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath:path)])} label:{Image(systemName:"folder")}
                }
            }
            Button {queue.remove(job.id)} label:{Image(systemName:"xmark.circle")}.disabled(locked).buttonStyle(.plain).help("Remove queue entry only")
        }.padding(.vertical,4)
    }
}

@MainActor final class FinderService: NSObject, NSApplicationDelegate {
    var receive: (([URL])->Void)? {
        didSet { if !waiting.isEmpty,let receive {let urls=waiting;waiting=[];receive(urls)} }
    }
    private var waiting=[URL]()
    func applicationDidFinishLaunching(_ notification:Notification) {
        NSApp.servicesProvider=self
        NSUpdateDynamicServices()
    }
    @objc func sendViaTakePort(_ pasteboard:NSPasteboard,userData:String?,error:AutoreleasingUnsafeMutablePointer<NSString?>) {
        let options:[NSPasteboard.ReadingOptionKey:Any] = [.urlReadingFileURLsOnly:true]
        var urls = (pasteboard.readObjects(forClasses:[NSURL.self],options:options) as? [URL]) ?? []
        if urls.isEmpty,let paths=pasteboard.propertyList(forType:NSPasteboard.PasteboardType("NSFilenamesPboardType")) as? [String] {
            urls=paths.filter{$0.hasPrefix("/")}.map{URL(fileURLWithPath:$0)}
        }
        guard !urls.isEmpty else {error.pointee="Select files in Finder.";return}
        if let receive {receive(urls)} else {waiting.append(contentsOf:urls)}
    }
}
