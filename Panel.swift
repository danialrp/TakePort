import SwiftUI
import AppKit
import AVKit

let fm = FileManager.default
let home = fm.homeDirectoryForCurrentUser
// build.sh records the source root in the signed app bundle at build time.
let base = URL(fileURLWithPath: Bundle.main.object(forInfoDictionaryKey:"TakePortProjectRoot") as! String, isDirectory:true)
func file(_ name:String) -> URL { base.appendingPathComponent("state/"+name) }
func read<T:Decodable>(_ name:String) -> T? {
    guard let d = try? Data(contentsOf:file(name)) else {return nil}
    return try? JSONDecoder().decode(T.self,from:d)
}
func bytes(_ n:Int64) -> String { ByteCountFormatter.string(fromByteCount:n,countStyle:.file) }
func stamp(_ t:Double) -> String {
    let f=DateFormatter()
    f.dateFormat="yyyy-MM-dd  HH:mm:ss"
    f.locale=Locale(identifier:"en_US_POSIX")
    return f.string(from:Date(timeIntervalSince1970:t))
}
struct Item:Codable,Identifiable {
    let id,app,name,path,via:String
    let time,seconds:Double
    let size:Int64
    let trash:String?
    let duplicate:String?
    var exists:Bool {fm.fileExists(atPath:path)}
}
struct Last:Decodable {let connection:String; let errors:Int; let checked:Double}
struct Run:Decodable { let pid:Int32 }
struct Transfer:Decodable {let name,app:String; let done,total:Int64}
struct Clip: Decodable,Identifiable {
    let id,app,name,path:String
    let size:Int64
    let time:Double
    let imported:Bool
    var request:URL {file("request-"+id)}
}
enum Brand {
    static let deepGold = Color(red:0.55,green:0.37,blue:0.0)
    static let gold = Color(red:1,green:0.77,blue:0.12)
    static let icon = NSImage(contentsOf:Bundle.main.url(forResource:"TakePortMark",withExtension:"png")!)!
}
struct ImportButton: ButtonStyle {
    @Environment(\.isEnabled) private var enabled
    @Environment(\.colorScheme) private var scheme
    func makeBody(configuration: Configuration) -> some View {
        let text = scheme == .dark
            ? Color(red:0.61,green:0.80,blue:1)
            : Color(red:0.02,green:0.28,blue:0.58)
        return configuration.label.fontWeight(.medium)
            .foregroundStyle(enabled ? text : Color.secondary)
            .padding(.horizontal,14).padding(.vertical,4)
            .background((enabled ? Color.blue : Color.secondary)
                .opacity(configuration.isPressed ? 0.24 : (scheme == .dark ? 0.16 : 0.11)),
                in:RoundedRectangle(cornerRadius:7))
            .contentShape(Rectangle())
    }
}
struct DeleteControl: View {
    let clip:Clip
    let compact:Bool
    let confirmed:()->Void
    @State private var asking=false
    var warning:String {
        let source="“\(clip.name)” • \(clip.app) • \(bytes(clip.size))\n\(clip.path)"
        return source+"\n\nThis permanently deletes the original from your iPhone. There is no undo in TakePort. Any Mac copy stays untouched."
    }
    var body: some View {
        Button {
            asking=true
        } label:{
            if compact {
                Image(systemName:"trash").frame(width:24,height:24).contentShape(Rectangle())
            } else {
                Label("Delete from iPhone…",systemImage:"trash")
            }
        }
        .buttonStyle(.plain)
        .foregroundStyle(.red)
        .accessibilityLabel("Delete "+clip.name+" from iPhone")
        .help("Delete from iPhone…")
        .alert("Delete from iPhone?",isPresented:$asking) {
            Button("Cancel",role:.cancel){}.keyboardShortcut(.defaultAction)
            Button("Delete from iPhone",role:.destructive){confirmed()}
        } message:{
            Text(verbatim: warning)
        }
    }
}
struct CacheEntry:Decodable {
    let duplicate:Bool?
    let phase:String
    let done:Int64
    func label(_ size:Int64)->String {
        if phase=="Buffering" {return "Buffering  \(min(99,Int(100*Double(done)/Double(max(1,size)))))%"}
        if phase=="Ready" {return "Ready"}
        if done>0 && phase != "Verifying" {return "\(phase)  \(Int(100*Double(done)/Double(max(1,size))))%"}
        return phase
    }
}
struct CacheSnapshot:Decodable {
    let pid:Int32
    let boot:String
    let used:Int64?
    let entries:[String:CacheEntry]
    func url(_ clip:Clip)->URL? {
        guard entries[clip.id]?.phase=="Ready", UUID(uuidString:boot) != nil,
              clip.id.count==64,clip.id.allSatisfy({$0.isHexDigit}) else {return nil}
        let ext=(clip.name as NSString).pathExtension.lowercased()
        guard ["mov","mp4","m4v","mxf"].contains(ext) else {return nil}
        let url=fm.temporaryDirectory.appendingPathComponent("com.danial.takeport.previews")
            .appendingPathComponent(boot).appendingPathComponent(clip.id+"."+ext)
        guard let attrs=try? fm.attributesOfItem(atPath:url.path),
              attrs[.type] as? FileAttributeType == .typeRegular,
              (attrs[.size] as? NSNumber)?.int64Value==clip.size else{return nil}
        return url
    }
}
struct PlayerSurface:NSViewRepresentable {
    let player:AVPlayer
    func makeNSView(context:Context)->AVPlayerView {
        let view=AVPlayerView()
        view.controlsStyle = .inline
        view.showsFullScreenToggleButton=true
        view.player=player
        return view
    }
    func updateNSView(_ view:AVPlayerView,context:Context){
        if view.player !== player { view.player=player }
    }
}
struct ReviewDeck:View {
    let session: ReviewSession
    @Binding var selection: ClipSelection
    let saved: [String:URL]
    let online, canDelete: Bool
    let queued: Set<String>
    @Binding var cache: CacheSnapshot?
    @ObservedObject var reviews: ReviewStore
    let batch: ([String])->Void
    let delete: (Clip)->Void
    @State private var cursor: Int?
    var body: some View {
        let index = cursor ?? session.start
        let clip = session.clips[index]
        let waiting = queued.contains(clip.id)
        Preview(clip:clip,local:saved[clip.id],onImport:{batch([clip.id])},onDelete:{delete(clip)},
            canDelete:canDelete && !waiting,canImport:online && saved[clip.id] == nil && !waiting && !reviews[clip.id].rejected,
            cache:$cache,reviews:reviews,position:index,count:session.clips.count,
            step:{ delta in
                if session.clips.indices.contains(index + delta) {
                    cursor = index + delta
                    if selection.ids.count <= 1 {
                        selection.select(session.clips[index+delta].id,order:session.clips.map(\.id))
                    }
                }
            }).id(clip.id)
    }
}

struct Preview:View {
    let clip:Clip
    let local:URL?
    let onImport:()->Void
    let onDelete:()->Void
    let canDelete:Bool
    let canImport:Bool
    @Binding var cache:CacheSnapshot?
    @ObservedObject var reviews: ReviewStore
    let position, count: Int
    let step: (Int)->Void
    @Environment(\.dismiss) var dismiss
    @EnvironmentObject private var editor:EditDesk
    var value: ClipReview { reviews[clip.id] }
    func apply(_ action: ReviewAction) { reviews.apply(action,to:[clip.id]) }
    func marker() {
        if let player, player.currentItem?.status == .readyToPlay { apply(.mark(player.currentTime().seconds)) }
    }
    func handle(_ key: ReviewKey) -> Bool {
        switch key {
        case .previous: step(-1)
        case .next: step(1)
        case .favorite: apply(.favorite)
        case .reject: apply(.reject)
        case .rate(let stars): apply(.rate(stars))
        case .marker: marker()
        case .send: if canImport { onImport(); dismiss() }
        case .space:
            if let player {
                if player.rate == 0 {
                    if player.currentTime() >= player.currentItem?.duration ?? .positiveInfinity { player.seek(to:.zero) }
                    player.play()
                } else {player.pause()}
            }
        default: return false
        }
        return true
    }
    var reviewBar: some View {
        VStack(spacing:8) {
            HStack(spacing:14) {
                Button {step(-1)} label:{Image(systemName:"chevron.left")}.disabled(position == 0).help("Previous clip")
                Text("\(position+1) / \(count)").monospacedDigit()
                Button {step(1)} label:{Image(systemName:"chevron.right")}.disabled(position+1 >= count).help("Next clip")
                Divider().frame(height:18)
                ReviewToggles(value:value,apply:apply)
                if value.rejected { Text("Rejected").foregroundStyle(.orange).font(.caption) }
                ReviewStars(count:value.stars){apply(.rate($0))}
                Spacer()
                Button(action:marker) {Label("Add Marker",systemImage:"bookmark")}.disabled(busy || !failed.isEmpty).help("Mark this time (M)")
            }
            if !value.markers.isEmpty {
                ScrollView(.horizontal) {
                    HStack {
                        ForEach(value.markers,id:\.self) { point in
                            HStack(spacing:6) {
                                Button(reviewTime(Double(point)/1000,precise:true)) {
                                    player?.seek(to:CMTime(value:Int64(point),timescale:1000),toleranceBefore:.zero,toleranceAfter:.zero)
                                }.buttonStyle(.link).disabled(player == nil)
                                MarkerName(point:point,label:value.label(point)){apply(.name(point,$0))}
                                Button {apply(.remove(point))} label:{ Image(systemName:"xmark.circle") }
                                    .buttonStyle(.plain).help("Remove marker")
                            }.font(.caption.monospacedDigit()).padding(5).background(.quaternary,in:RoundedRectangle(cornerRadius:5))
                        }
                    }
                }.frame(height:32)
            }
            if !reviews.message.isEmpty {Text(reviews.message).foregroundStyle(.red)}
        }.frame(width:690)
    }
    @State var player:AVPlayer?
    @State var filename="preview-"+UUID().uuidString+".json"
    @State var failed=""
    @State var busy=true
    @State private var previewRate = TransferMeter()
    @State var began=Date()
    @EnvironmentObject var management: Management
    var buffer:CacheEntry? {cache?.entries[clip.id]}
    func play(_ url:URL) {
        began=Date()
        let p=AVPlayer(url:url)
        player=p
        p.isMuted=true
        p.play()
    }
    func connect(){
        if let path=local {play(path);return}
        let focus:[String:Any]=["pid":ProcessInfo.processInfo.processIdentifier,"id":clip.id]
        try? JSONSerialization.data(withJSONObject:focus).write(to:file("preview-focus.json"),options:.atomic)
        update()
    }
    func update(){
        if !failed.isEmpty{return}
        guard let p=player else{
            if let b = buffer, b.phase == "Buffering" { previewRate.sample(b.done) }
            else { previewRate = TransferMeter() }
            if let url=cache?.url(clip) {play(url)}
            else if let rows:[Clip]=read("clips.json"), !rows.contains(where:{$0.id==clip.id}){
                failed="This clip changed or was removed. Refresh the list."
            } else if cache==nil && Date().timeIntervalSince(began)>15 {
                failed="Preview service unavailable. Close and reopen the window."
            }
            return
        }
        if p.currentItem?.status == .failed {failed="Cannot play this format on this Mac.";return}
        if p.currentItem?.status == .readyToPlay {busy=false}
        if p.currentTime().seconds>0.1 && !fm.fileExists(atPath:file(filename+".playing").path){
            try? Data((local == nil ? "Cache" : "Local").utf8).write(to:file(filename+".playing"))
        }
        if busy && Date().timeIntervalSince(began)>35 {failed="The local player could not open this clip."}
    }
    var body:some View{
        VStack(spacing:14){
            HStack {
                VStack(alignment:.leading,spacing:5){
                    Text(clip.name).font(.headline).lineLimit(1).truncationMode(.middle)
                    Text(local==nil ? (player==nil ? "Preparing a temporary preview" : "Playing from preview cache") : "Playing the Mac copy").foregroundStyle(.secondary)
                }
                Spacer()
                Button("Close"){dismiss()}.keyboardShortcut(.cancelAction)
            }
            ZStack {
                Color.black
                if let p=player {PlayerSurface(player:p)}
                if failed.isEmpty && busy {
                    VStack(spacing:10){
                        if player==nil,let b=buffer {
                            Text(b.label(clip.size)).fontWeight(.medium)
                            ProgressView(value:Double(b.done),total:Double(clip.size)).tint(.blue).frame(width:260)
                            Text(bytes(b.done)+" / "+bytes(clip.size)).font(.caption.monospacedDigit())
                            if b.phase=="Buffering" {
                                Text(previewRate.summary(total:clip.size)).font(.caption.monospacedDigit())
                            }
                            if b.phase=="Low space" {Text("Free up space on your Mac. TakePort reserves 15 GiB.")}
                            if b.phase=="Offline" {Text("Waiting for your iPhone on Wi-Fi.")}
                            if b.phase=="Over limit" {Text("Increase the cache limit in Settings or import this clip.")}
                            if b.phase=="Paused" {
                                if management.held { Text("Transfers are paused. Resume from the menu bar.") }
                                else if management.options.paused { Button("Resume Buffering"){management.pausePreviews()} }
                                else { Text("Waiting for imports to finish.") }
                            }
                        } else {
                            ProgressView().controlSize(.regular)
                            Text(player == nil ? "Preparing preview…" : "Opening video…")
                        }
                    }.foregroundStyle(.white).colorScheme(.dark).padding(18).background(.black.opacity(0.76),in:RoundedRectangle(cornerRadius:12)).allowsHitTesting(false)
                }
                if !failed.isEmpty {Text(failed).foregroundStyle(.white).padding().background(.black.opacity(0.85))}
            }.frame(width:690,height:350).clipShape(RoundedRectangle(cornerRadius:10))
            reviewBar
            TrimBar(player:player,value:value,apply:apply,export:{
                editor.start(ids:[clip.id],mode:"trim",title:"Trim",proxies:editor.automatic)
                dismiss()
            },disabled:editor.busy || value.rejected || !reviews.message.isEmpty)
            HStack{
                Text(clip.app+"   ·   "+bytes(clip.size)).foregroundStyle(.secondary)
                Spacer()
                if canDelete {
                    DeleteControl(clip:clip,compact:false){dismiss();onDelete()}
                }
                if local==nil && canImport {Button(value.trimmed ? "Import Full Clip" : "Import to Mac"){onImport();dismiss()}.buttonStyle(ImportButton())}
            }
        }.frame(width:690).padding(20).onAppear{connect()}
        .background(ReviewKeys { key,_ in handle(key) }.frame(width:0,height:0))
        .onReceive(Timer.publish(every:0.4,on:.main,in:.common).autoconnect()){_ in update()}
        .onDisappear{
            player?.pause()
            player?.replaceCurrentItem(with:nil)
            struct Focus: Decodable { let id:String }
            if local == nil, let focus:Focus=read("preview-focus.json"),focus.id == clip.id {
                try? fm.removeItem(at:file("preview-focus.json"))
            }
            try? fm.removeItem(at:file(filename+".playing"))
        }
    }
}
struct Panel:View {
    @EnvironmentObject private var editor:EditDesk
    @State private var prepareHistory=false
    @State var items:[Item]=[]
    @State var clips:[Clip]=[]
    @State var last:Last?
    @State var progress:Transfer?
    @State var running=false
    @State var auto=false
    @State var cache:CacheSnapshot?
    @State var worker:Process?
    @State var retryAt=Date.distantPast
    func checkWorker(){
        if let job=worker,job.isRunning {
            if let snapshot:CacheSnapshot=read("preview-cache.json"),snapshot.pid==job.processIdentifier {cache=snapshot}
            return
        }
        guard Date()>=retryAt else {return}
        retryAt=Date().addingTimeInterval(5)
        let job=Process()
        job.executableURL=base.appendingPathComponent(".venv/bin/python")
        job.arguments=[base.appendingPathComponent("prefetch.py").path,String(ProcessInfo.processInfo.processIdentifier)]
        do {try job.run();worker=job} catch {self.error="Could not start the preview cache."}
    }
    var cacheSummary:some View {
        let pending=clips.filter{c in !items.contains(where:{$0.id==c.id && $0.exists})}
        let done=pending.filter{cache?.entries[$0.id]?.phase=="Ready"}.count
        let total=pending.reduce(Int64(0)){$0+$1.size}
        let filled=pending.reduce(Int64(0)){$0+(cache?.entries[$1.id]?.done ?? 0)}
        return HStack(spacing:8){
            Image(systemName:"internaldrive").foregroundStyle(brandColor)
            Text("Previews  "+String(done)+" / "+String(pending.count)).fontWeight(.medium)
            if total>0 {
                ProgressView(value:Double(filled),total:Double(total)).tint(.blue).frame(width:80)
                Text(bytes(filled)).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
            }
        }.help("Temporary previews · Newest first. Choose Preview to move a clip to the front.")
    }
    @State var queue=Set<String>()
    @State var query=""
    @Environment(\.colorScheme) private var scheme
    var brandColor:Color {scheme == .dark ? Brand.gold : Brand.deepGold}
    @State var removing:Clip?
    @State var notice=""
    @State var error=""
    @State var root=home.appendingPathComponent("Movies/iPhone")
    @State var tab=0
    @State private var quickControls=false
    @StateObject private var health = Diagnostics()
    @State private var download = TransferMeter()
    @ObservedObject var outgoing: PhotoQueue
    @ObservedObject var files: FileQueue
    @ObservedObject var management: Management
    @State var filter="All apps"
    @State var preview:ReviewSession?
    @State private var selection = ClipSelection()
    @StateObject private var reviews = ReviewStore(location:file("clip-reviews.json"))
    @State var detail:Item?
    @State var synced:Date?
    let clock=Timer.publish(every:1,on:.main,in:.common).autoconnect()
    let apps=["MoviePro","Final Cut Camera"]
    var visible:[Item] {items.filter { matches($0.name,$0.app) }}
    var available:[Clip] {clips.filter { matches($0.name,$0.app) }}
    func matches(_ name:String,_ app:String)->Bool {
        (filter=="All apps" || app==filter) && (query.isEmpty || (name+" "+app).localizedCaseInsensitiveContains(query))
    }
    func update(){
        auto=fm.fileExists(atPath:file("auto-since").path)
        let run:Run?=read("running.json")
        running=run.map{kill($0.pid,0)==0} ?? false
        last=read("last-check.json")
        let previous = progress
        progress=running ? read("progress.json") : nil
        if let p = progress {
            if previous?.name != p.name || previous?.app != p.app { download = TransferMeter() }
            download.sample(p.done)
            management.receiving = download.summary(total:p.total)
        }
        if progress == nil && management.receiving != "Idle" { management.receiving = "Idle" }
        if let dest=try? String(contentsOf:file("destination.txt"),encoding:.utf8){root=URL(fileURLWithPath:dest)}
        if let rows:[Item]=read("history.json"){
            items=rows
            if editor.automatic && !editor.busy && !management.held && progress==nil {
                editor.next(rows.filter{$0.exists}.map{(id:$0.id,time:$0.time)})
            }
        }
        if let rows:[Clip]=read("clips.json"){
            clips=rows
            synced=(try? fm.attributesOfItem(atPath:file("clips.json").path))?[.modificationDate] as? Date
        }
        let names=(try? fm.contentsOfDirectory(atPath:file("").path)) ?? []
        queue=Set(names.filter{$0.hasPrefix("request-")}.map{String($0.dropFirst(8))})
    }
    func refresh(){
        let job=Process()
        job.executableURL=URL(fileURLWithPath:"/bin/launchctl")
        job.arguments=["kickstart","gui/"+String(getuid())+"/com.danial.iphone-import"]
        do {
            try job.run(); job.waitUntilExit()
            error=job.terminationStatus==0 ? "" : "Could not start the service. Check the log."
        } catch {self.error=error.localizedDescription}
        update()
    }
    func toggle(_ value:Bool){
        let flag=file("auto-since")
        do {
            if value {
                try String(Date().timeIntervalSince1970).write(to:flag,atomically:true,encoding:.utf8)
            } else if fm.fileExists(atPath:flag.path) {try fm.removeItem(at:flag)}
            update()
            if !running {refresh()}
        } catch {self.error=error.localizedDescription}
    }
    func request(_ c:Clip){
        do {
            if queue.contains(c.id) {try fm.removeItem(at:c.request)}
            else {try Data().write(to:c.request,options:.atomic)}
            update()
            if !running {refresh()}
        } catch {self.error=error.localizedDescription}
    }
    func removeFromPhone(_ c:Clip){
        guard removing == nil else {return}
        guard !queue.contains(c.id),progress == nil,online else{
            error="Reconnect your iPhone or wait for imports to finish."
            return
        }
        removing=c
        error=""
        notice=""
        let job=Process()
        job.executableURL=base.appendingPathComponent(".venv/bin/python")
        job.arguments=[base.appendingPathComponent("delete_clip.py").path,"--confirmed-iphone-delete",c.id,c.app,c.path]
        job.terminationHandler={ completed in
            let code=completed.terminationStatus
            DispatchQueue.main.async {
                removing=nil
                update()
                if code==0 {
                    notice=c.name+" was deleted from "+c.app+" on iPhone."
                } else if code==2 {
                    error="The clip changed, is still recording, or is queued. Refresh and select it again."
                } else if code==3 {
                    error="TakePort is busy. Wait for the current transfer or scan to finish."
                } else {
                    error="Could not verify deletion of "+c.name+". Refresh and check your iPhone before trying again."
                }
            }
        }
        do {try job.run()} catch {
            removing=nil
            self.error="Could not start deletion. "+error.localizedDescription
        }
    }
    func choose(){
        let dialog=NSOpenPanel()
        dialog.canChooseDirectories=true
        dialog.canChooseFiles=false
        dialog.allowsMultipleSelection=false
        dialog.canCreateDirectories=true
        dialog.message="Choose a folder for future imports. Existing files stay where they are."
        dialog.directoryURL=root
        guard dialog.runModal() == .OK, let url=dialog.url else{return}
        do {
            for app in apps {try fm.createDirectory(at:url.appendingPathComponent(app),withIntermediateDirectories:true)}
            try url.path.write(to:file("destination.txt"),atomically:true,encoding:.utf8)
            error=""
            update()
        } catch {self.error=error.localizedDescription}
    }
    var online:Bool {
        guard let l=last else{return false}
        return progress != nil || (l.connection=="Network" && l.errors==0 && Date().timeIntervalSince1970-l.checked<70)
    }
    var status:String {
        if removing != nil {return "Deleting from iPhone…"}
        if progress != nil {return "Importing over Wi-Fi"}
        if running {return "Checking iPhone…"}
        if (last?.errors ?? 0)>0 {return "Check failed · See log"}
        return online ? "Connected via Wi-Fi" : "Offline · Last known list"
    }
    var header:some View{
        VStack(spacing:16){
            HStack(spacing:12){
                Image(nsImage:Brand.icon).resizable().interpolation(.high).scaledToFit().frame(width:54,height:54).accessibilityHidden(true)
                VStack(alignment:.leading,spacing:2){
                    Text("TakePort").font(.system(size:24,weight:.bold,design:.rounded)).foregroundStyle(brandColor)
                    Text("by Danial Panah").foregroundStyle(.secondary)
                }
                Button {quickControls.toggle()} label:{
                    Image(systemName:"movieclapper").font(.title3)
                }.buttonStyle(.plain).accessibilityLabel("Quick controls").help("Menu bar controls")
                    .popover(isPresented:$quickControls){TakePortMenu(model:management,queue:outgoing,files:files)}
                Spacer()
                if tab == 5 {
                    Label("Wi-Fi file exchange",systemImage:"folder").fontWeight(.medium)
                } else if tab == 3 {
                    Label("Device health",systemImage:"waveform.path.ecg").fontWeight(.medium)
                } else if tab == 2 {
                    VStack(alignment:.trailing,spacing:5){
                        Label("Mac to iPhone Photos",systemImage:"wifi").fontWeight(.medium)
                        Text(outgoing.active == nil ? "Wi-Fi only  ·  Connection checked on send" : "Wi-Fi only  ·  Transfer in progress")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                } else {
                    VStack(alignment:.trailing,spacing:5){
                        HStack(spacing:6){
                            Circle().fill(online ? Color.green:Color.orange).frame(width:8,height:8)
                            Text(status).fontWeight(.medium)
                        }
                        Text(synced.map{"Last sync  "+stamp($0.timeIntervalSince1970)} ?? "Waiting for iPhone")
                            .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                    }
                    Button{refresh()} label:{Label("Refresh",systemImage:"arrow.clockwise")}.buttonStyle(.bordered).disabled(running)
                }
            }
            if tab < 2 {
                HStack{
                    Toggle("Auto-import new clips",isOn:Binding(get:{auto},set:{toggle($0)})).toggleStyle(.checkbox).tint(.blue).fontWeight(.semibold)
                    Divider().frame(height:16)
                    Text(auto ? "New recordings only" : "Manual mode")
                        .foregroundStyle(.secondary)
                    Spacer()
                    cacheSummary
                    Button {management.pausePreviews()} label:{
                        Image(systemName:management.options.paused ? "play.circle":"pause.circle")
                    }.buttonStyle(.plain).help(management.options.paused ? "Resume Buffering" : "Pause Buffering")
                    .accessibilityLabel(management.options.paused ? "Resume Buffering" : "Pause Buffering")
                    Divider().frame(height:16)
                    Label {
                        Text("Wi-Fi only").fontWeight(.medium)
                    } icon: {
                        Image(systemName:"wifi").foregroundStyle(brandColor)
                    }
                }.padding(14).background(Color.primary.opacity(scheme == .dark ? 0.055 : 0.045),in:RoundedRectangle(cornerRadius:11))
            }
            if let p=progress {
                HStack {
                    Text(p.app+"  /  "+URL(fileURLWithPath:p.name).lastPathComponent).lineLimit(1).truncationMode(.middle).frame(maxWidth:290)
                    ProgressView(value:Double(p.done),total:Double(p.total)).tint(.blue)
                    Text(bytes(p.done)+" / "+bytes(p.total))
                    Text(download.summary(total:p.total)).font(.caption).foregroundStyle(.secondary)
                }.monospacedDigit()
            }
            if !error.isEmpty {Text(error).foregroundStyle(.red)}
            if !notice.isEmpty {
                HStack {
                    Label {Text(notice)} icon: {Image(systemName:"checkmark.circle.fill").foregroundStyle(.green)}
                    Spacer()
                    Button("Dismiss"){notice=""}.buttonStyle(.link).tint(.blue)
                }
            }
        }
    }
    var destinations:some View {
        VStack(alignment:.leading,spacing:9){
            HStack{
                Text("Save locations").font(.headline)
                Spacer()
                Button("Change folder…",action:choose).disabled(running || !queue.isEmpty || !files.pending.isEmpty)
                Button("Open in Finder"){ NSWorkspace.shared.open(root) }
            }
            ForEach(apps,id:\.self){app in
                let custom = management.options.folders != "{app}"
                let dir = custom ? root : root.appendingPathComponent(app)
                let location = custom ? root.path+"/"+management.options.folders.replacingOccurrences(of:"{app}",with:app).replacingOccurrences(of:"{project}",with:management.options.project) : dir.path
                HStack{
                    Image(systemName:"folder.fill").foregroundStyle(brandColor)
                    Text(app).fontWeight(.medium).frame(width:135,alignment:.leading)
                    Text(location).font(.system(size:12,design:.monospaced)).foregroundStyle(.secondary).textSelection(.enabled).truncationMode(.middle).lineLimit(1)
                    Spacer()
                    Button{NSWorkspace.shared.open(dir)} label:{Image(systemName:"arrow.up.forward.square")}.help(dir.path)
                }
            }
        }
    }
    var savedClips:[String:URL] {
        let ids = Set(clips.map(\.id))
        var result = [String:URL]()
        for item in items where ids.contains(item.id) && item.exists {
            result[item.id] = URL(fileURLWithPath:item.path)
        }
        return result
    }
    func batch(_ ids:[String]) {
        update()
        guard online,let catalog:[Clip]=read("clips.json"),
              !fm.fileExists(atPath:file("history.json").path) || (read("history.json") as [Item]?) != nil else {
            error="Refresh the iPhone list before importing."
            return
        }
        let eligible = ReviewImports.eligible(ids,catalog:Set(catalog.map(\.id)),
            saved:Set(savedClips.keys),queued:queue,
            rejected:Set(ids.filter{reviews[$0].rejected}),online:online)
        let result=ReviewImports.enqueue(eligible,in:file(""))
        update()
        if result.added > 0 && !running {refresh()}
        if result.failed > 0 {error="Could not queue \(result.failed) of the selected clips."}
        notice=result.added > 0 ? "Added \(result.added) to the import queue." : "No new eligible clips to import."
    }
    func row(_ item:Item) -> some View {
        HStack(spacing:10) {
            Image(systemName:"film").foregroundStyle(brandColor)
            VStack(alignment:.leading,spacing:3){
                Text(item.name).fontWeight(.semibold).lineLimit(1).truncationMode(.middle)
                Text(item.app+(item.duplicate.map{" · "+$0} ?? "")).foregroundStyle(.secondary).font(.caption)
            }.frame(minWidth:158,maxWidth:.infinity,alignment:.leading)
            Text(bytes(item.size)).frame(width:80,alignment:.leading)
            Text(item.via).frame(width:95,alignment:.leading)
            Text(stamp(item.time)).font(.system(size:12,design:.monospaced)).frame(width:151)
            HStack(spacing:4){
                if item.exists {
                    Image(systemName:"checkmark.circle.fill").foregroundStyle(.green).accessibilityHidden(true)
                }
                Text(item.exists ? "On Mac" : (item.trash != nil ? "Sent to Trash" : "Moved or removed"))
                    .foregroundStyle(item.exists ? Color.primary : Color.secondary)
            }.frame(width:130)
            Button("Details"){detail=item}
        }.padding(.horizontal,12).padding(.vertical,9)
    }
    var library:some View {
        VStack(spacing:10){
            HStack{
                Picker("",selection:$tab){
                    Text("On iPhone  ·  "+String(available.count)).tag(0)
                    Text("History  ·  "+String(visible.count)).tag(1)
                    Text("Send to iPhone" + (outgoing.jobs.isEmpty ? "" : "  ·  " + String(outgoing.jobs.count))).tag(2)
                    Text("Files").tag(5)
                    Text("Health").tag(3)
                    Image(systemName:"gearshape").accessibilityLabel("Settings").help("Settings").tag(4)
                }.labelsHidden().pickerStyle(.segmented).tint(.blue).frame(width:555)
                Spacer()
                if tab < 2 {
                    Picker("",selection:$filter){
                        Text("All apps").tag("All apps")
                        ForEach(apps,id:\.self){app in Text(app).tag(app)}
                    }.labelsHidden().frame(width:138)
                    TextField("Search clips",text:$query).textFieldStyle(.roundedBorder).frame(width:158)
                }
            }
            if tab == 5 {
                FileDesk(queue:files,root:root,busy:outgoing.active != nil || !health.busy.isEmpty || management.held)
            } else if tab == 4 {
                ManagementView(model:management,clips:clips,cache:cache)
            } else if tab == 3 {
                HealthDashboard(model:health,queue:outgoing).disabled(files.active != nil)
            } else if tab == 2 {
                SendPhotos(queue:outgoing, gold:brandColor)
                    .disabled(["renew","discard"].contains(health.busy) || management.held || files.active != nil)
            } else if tab == 0 {
                ReviewBrowser(root:root,clips:available,saved:savedClips,cache:cache,online:online,
                    allowDelete:online && progress == nil,queued:queue,reviews:reviews,
                    open:{preview=$0},request:request,delete:removeFromPhone,batch:batch,selection:$selection)
            } else {
                ScrollView {
                    LazyVStack(spacing:0){
                        if visible.isEmpty {Text("No matching imports.").foregroundStyle(.secondary).padding(32)}
                        ForEach(visible){item in row(item);Divider().padding(.horizontal,12)}
                    }
                }.frame(maxWidth:.infinity,maxHeight:.infinity).background(Color(nsColor:.textBackgroundColor),in:RoundedRectangle(cornerRadius:12))
            }
        }
    }
    var body:some View {
        VStack(spacing:16){
            header
            if !management.error.isEmpty {Text(management.error).foregroundStyle(.red)}
            if management.held {
                HStack {
                    Label("Transfers paused. Queued sends still require Send.",systemImage:"pause.circle")
                    Spacer()
                    Button("Resume Transfers"){management.toggleTransfers(outgoing);if !running {refresh()}}
                }
            }
            EditStatus()
            library
            if tab < 2 {
                destinations
                Divider()
                HStack{
                    Button { tab=2 } label: {Label("Drop photos or videos here to send to iPhone",systemImage:"square.and.arrow.up")}.buttonStyle(.plain)
                    Spacer()
                    Toggle("Auto Proxy",isOn:Binding(get:{editor.automatic},set:editor.enable))
                        .disabled(editor.busy).help("Create ProRes Proxy media in Edits for new camera imports and trims")
                    Text("Refreshes every 20 seconds   ·   "+String(queue.count)+" queued")
                    Button("View log"){ NSWorkspace.shared.open(file("import.log")) }
                }.font(.caption).foregroundStyle(.secondary)
            }
        }.padding(22).frame(minWidth:940,minHeight:625)
        .modifier(PhotoDrop(outgoing:outgoing,route:{ urls in
            if tab==5 || urls.contains(where:{ PhotoJob($0)==nil && FileJob.send($0,to:"") != nil }) {
                files.add(urls)
                tab=5
            } else {
                outgoing.add(urls)
                tab=2
            }
        },toFiles:tab==5,showQueue:{}))
        .disabled(removing != nil)
        .sheet(item:$preview){session in
            ReviewDeck(session:session,selection:$selection,saved:savedClips,online:online,
                canDelete:online && progress == nil && selection.ids.count <= 1,
                queued:queue,cache:$cache,reviews:reviews,batch:batch,delete:removeFromPhone)
        }
        .sheet(item:$detail){item in
            VStack(alignment:.leading,spacing:14) {
                Text(item.name).font(.title2.bold())
                Text(item.app+"   ·   "+item.via+"   ·   "+bytes(item.size)+"   ·   "+stamp(item.time))
                if let info=item.duplicate {Label(info,systemImage:"doc.on.doc")}
                Text("Original destination").font(.headline)
                Text(item.path).textSelection(.enabled).font(.system(.body,design:.monospaced))
                if let trash=item.trash {
                    Text("Recorded Trash location").font(.headline)
                    Text(trash).textSelection(.enabled).font(.system(.body,design:.monospaced))
                }
                HStack {
                    if item.exists {
                        Button("Show in Finder"){NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath:item.path)])}
                        Button("Prepare for Editing…"){prepareHistory=true}.disabled(editor.busy)
                    }
                    Spacer()
                    Button("Done"){detail=nil}.keyboardShortcut(.defaultAction)
                }
            }.frame(width:560,alignment:.leading).padding(24)
            .sheet(isPresented:$prepareHistory,onDismiss:{if editor.busy {detail=nil}}) {
                EditSetup(reviews:reviews,inputs:[EditInput(id:item.id,name:item.name,ready:item.exists)],
                          root:root,title:management.options.project)
            }
        }
        .environmentObject(management)
        .onChange(of:management.route,initial:true) { _, route in
            guard let route else {return}
            tab=route
            management.route=nil
            if management.chooseFiles {
                management.chooseFiles=false
                DispatchQueue.main.async {outgoing.choose()}
            }
        }
        .environment(\.layoutDirection,.leftToRight)
        .environment(\.locale,Locale(identifier:"en_US"))
        .onAppear{update();checkWorker();NSApp.activate(ignoringOtherApps:true); if !running{refresh()}}
        .onReceive(clock){_ in checkWorker();update() }
        .onDisappear{
            management.receiving = "Idle"
            if let job=worker,job.isRunning { job.terminate() }
            worker=nil
            retryAt=Date.distantPast
            try? fm.removeItem(at:file("preview-focus.json"))
        }
    }
}
@main struct TakePortApp:App {
    @Environment(\.openWindow) private var openWindow
    @NSApplicationDelegateAdaptor(FinderService.self) private var service
    @StateObject private var editor = EditDesk(project:base)
    @StateObject private var files = FileQueue(project:base)
    @StateObject private var queue = PhotoQueue(project:base)
    @StateObject private var model = Management()
    var body:some Scene{
        Window("TakePort",id:"main"){
            Panel(outgoing:queue,files:files,management:model)
                .environmentObject(editor)
                .onAppear {
                    service.receive = { [files,model,openWindow] urls in
                        files.add(urls)
                        model.route=5
                        openWindow(id:"main")
                        NSApp.activate(ignoringOtherApps:true)
                    }
                }
        }.defaultSize(width:975,height:790)
        .commands {
            CommandGroup(after:.appSettings) {
                Button("Settings…"){model.route=4;openWindow(id:"main");NSApp.activate(ignoringOtherApps:true)}.keyboardShortcut(",",modifiers:.command)
            }
        }
        MenuBarExtra("TakePort",systemImage:"movieclapper"){
            TakePortMenu(model:model,queue:queue,files:files)
        }.menuBarExtraStyle(.window)
    }
}
