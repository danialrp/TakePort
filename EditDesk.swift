import SwiftUI
import AVKit

struct EditInput: Identifiable {
    let id:String
    let name:String
    let ready:Bool
}

private struct ExportEvent: Decodable {
    let phase:String
    let message:String
    let fraction:Double?
    let location:String?
}

@MainActor final class EditDesk: ObservableObject {
    @Published private(set) var busy=false
    @Published private(set) var fraction=0.0
    @Published private(set) var message=""
    @Published private(set) var output:URL?
    @Published private(set) var failed=false
    @Published private(set) var automatic=false
    private var since:Double=0
    private var worker:Process?
    private let project:URL
    private var prefs:URL {project.appendingPathComponent("state/auto-proxy.json")}
    private var completed=Set<String>()
    @Published private(set) var stopped=false
    func retryAutomatic() {stopped=false;dismiss()}
    private struct Policy: Codable {let since:Double;let completed:Set<String>}
    init(project:URL) {
        self.project=project
        if let data=try? Data(contentsOf:prefs),let settings=try? JSONDecoder().decode(Policy.self,from:data),
           settings.since>0 {
            since=settings.since
            completed=settings.completed
            automatic=true
        }
    }

    private func persist() throws {
        let data=try JSONEncoder().encode(Policy(since:since,completed:completed))
        try data.write(to:prefs,options:.atomic)
        try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:prefs.path)
    }
    func enable(_ on:Bool) {
        guard !busy else {return}
        let previous=since
        since=on ? Date().timeIntervalSince1970 : 0
        do {
            try persist()
            automatic=on
            stopped=false
        } catch {
            since=previous
            failed=true
            message="Could not save proxy preferences."
        }
    }
    func next(_ entries:[(id:String,time:Double)]) {
        guard automatic,!busy,!stopped,
              let item=entries.last(where:{$0.time>since && !completed.contains($0.id)}) else {return}
        start(ids:[item.id],mode:"proxy",title:"Auto Proxy",proxies:true,autoID:item.id)
    }
    func dismiss() {
        guard !busy else {return}
        message=""
        output=nil
    }
    func cancel() {
        if let worker,worker.isRunning {worker.terminate()}
    }
    func start(ids:[String],mode:String,title:String,proxies:Bool,autoID:String?=nil) {
        guard !busy,!ids.isEmpty else {return}
        let request:[String:Any]=["ids":ids,"mode":mode,"title":title,"proxies":proxies]
        guard let data=try? JSONSerialization.data(withJSONObject:request) else {return}
        let process=Process(), input=Pipe(), events=Pipe()
        process.executableURL=project.appendingPathComponent(".venv/bin/python")
        process.arguments=[project.appendingPathComponent("edit_export.py").path]
        process.standardInput=input
        process.standardOutput=events
        process.standardError=FileHandle.nullDevice
        worker=process
        message="Preparing media…"
        output=nil
        busy=true
        failed=false
        fraction=0
        Task {
            defer {worker=nil; busy=false}
            var result:ExportEvent?
            do {
                try process.run()
                try input.fileHandleForWriting.write(contentsOf:data+Data([10]))
                try input.fileHandleForWriting.close()
                for try await line in events.fileHandleForReading.bytes.lines {
                    let event=try JSONDecoder().decode(ExportEvent.self,from:Data(line.utf8))
                    if event.phase=="working" {
                        message=event.message
                        fraction=event.fraction ?? 0
                    } else {result=event}
                }
            } catch { if process.isRunning {process.terminate()} }
            guard let result,result.phase=="complete",let path=result.location,
                  FileManager.default.fileExists(atPath:path) else {
                failed=true
                message=result?.message ?? "Export interrupted. Check the Edits folder."
                if autoID != nil {stopped=true;message+=" Auto Proxy paused."}
                return
            }
            let folder=URL(fileURLWithPath:path,isDirectory:true)
            output=folder
            message=(mode=="project" ? "Final Cut project ready" : mode=="trim" ? "Trim saved" : "Proxy ready")+" · "+folder.lastPathComponent
            fraction=1
            if let autoID {
                completed.insert(autoID)
                do {try persist()} catch {stopped=true;message+=" · Could not save proxy status."}
            }
        }
    }
}

struct EditStatus: View {
    @EnvironmentObject private var editor:EditDesk
    @State private var openError=false
    var body: some View {
        if !editor.message.isEmpty {
            HStack(spacing:10) {
                Image(systemName:editor.busy ? "film" : editor.failed ? "exclamationmark.triangle" : "checkmark.circle.fill")
                    .foregroundStyle(editor.busy ? Color.blue : editor.failed ? .orange : .green)
                Text(editor.message).font(.callout).lineLimit(2).help(editor.message)
                Spacer()
                if editor.busy {
                    ProgressView(value:editor.fraction).frame(width:100)
                    Text(editor.fraction,format:.percent.precision(.fractionLength(0))).monospacedDigit()
                    Button("Cancel"){editor.cancel()}
                } else {
                    if editor.stopped {Button("Retry Auto Proxy"){editor.retryAutomatic()}}
                    if let folder=editor.output {
                        Button("Show in Finder"){NSWorkspace.shared.open(folder)}.help(folder.path)
                        let xml=folder.appendingPathComponent("TakePort.fcpxml")
                        if FileManager.default.fileExists(atPath:xml.path) {
                            Button("Open in Final Cut Pro") {
                                guard let app=NSWorkspace.shared.urlForApplication(withBundleIdentifier:"com.apple.FinalCut")
                                else {openError=true;return}
                                NSWorkspace.shared.open([xml],withApplicationAt:app,configuration:.init()) { _,error in
                                    if error != nil {DispatchQueue.main.async{openError=true}}
                                }
                            }
                        }
                    }
                    Button {editor.dismiss()} label:{Image(systemName:"xmark")}.buttonStyle(.plain)
                }
            }.alert("Could not open Final Cut Pro",isPresented:$openError) {
                Button("OK"){}
            } message: {Text("Use Show in Finder to locate TakePort.fcpxml. Import it in Final Cut Pro on this Mac, or relink the media if the folder moves.")}
        }
    }
}

struct EditSetup: View {
    @EnvironmentObject var editor:EditDesk
    @Environment(\.dismiss) var dismiss
    @ObservedObject var reviews:ReviewStore
    let inputs:[EditInput]
    let root:URL
    @State var title:String
    @State private var proxies=true
    @State private var mode="project"
    private var validTitle:Bool {
        !title.isEmpty && title.utf8.count<=140 && !title.hasPrefix(".") &&
        title==title.trimmingCharacters(in:.whitespacesAndNewlines) &&
        title.rangeOfCharacter(from:.controlCharacters.union(CharacterSet(charactersIn:"/:\\")))==nil
    }

    var body:some View {
        VStack(alignment:.leading,spacing:15) {
            Label("Prepare for editing",systemImage:"film.stack").font(.title2.bold())
            Picker("Output",selection:$mode) {
                Text("Final Cut Pro").tag("project")
                Text("Proxies only").tag("proxy")
            }.pickerStyle(.segmented)
            TextField("Project name",text:$title).textFieldStyle(.roundedBorder)
            if !validTitle { Text("Choose a short name without slashes or colons.").foregroundStyle(.orange) }
            ScrollView {
                VStack(spacing:9) {
                    ForEach(inputs) { item in
                        HStack {
                            Image(systemName:item.ready ? "film":"clock").foregroundStyle(item.ready ? Color.blue : .orange)
                            Text(item.name).lineLimit(1).truncationMode(.middle)
                            Spacer()
                            let value=reviews[item.id]
                            if mode=="project" {
                                if value.rejected {Text("Rejected").foregroundStyle(.orange)}
                                if value.favorite {Image(systemName:"heart.fill").foregroundStyle(.pink)}
                                if value.stars>0 {Text("\(value.stars)★")}
                                Text("\(value.markers.count)").font(.caption)
                                Image(systemName:"bookmark")
                            }
                            Text(item.ready ? (mode=="proxy" ? "Full clip" : value.rangeText) : "Preview required")
                                .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                        }
                    }
                }.padding(12)
            }.frame(height:145).background(.quaternary,in:RoundedRectangle(cornerRadius:10))
            if mode=="project" {
                Toggle("Include half-size ProRes Proxy media",isOn:$proxies)
                Text("Creates a Final Cut event and timeline in the order shown. Full clips are copied. Marked ranges become ProRes 422 trims. Only markers inside each range are included.")
            } else {
                Text("Creates full-length ProRes Proxy files at half the original dimensions. Trims and ratings are ignored.")
            }
            if inputs.contains(where:{!$0.ready}) {
                Text("Open Preview and wait for Ready on each missing clip, or import it first.").foregroundStyle(.orange)
            }
            Label(root.appendingPathComponent("Edits").path,systemImage:"folder").font(.callout)
                .foregroundStyle(.secondary).textSelection(.enabled).lineLimit(2)
            HStack {
                Button("Cancel"){dismiss()}.keyboardShortcut(.cancelAction)
                Spacer()
                Button(mode=="project" ? "Export Project" : "Create Proxies"){
                    editor.start(ids:inputs.map(\.id),mode:mode,title:title,proxies:proxies)
                    dismiss()
                }.buttonStyle(.borderedProminent).tint(.blue)
                 .disabled(!validTitle || editor.busy || inputs.isEmpty || inputs.contains{!$0.ready} || !reviews.message.isEmpty)
            }
        }.frame(width:570).padding(24)
    }
}

struct MarkerName: View {
    let point:Int
    let label:String
    let save:(String)->Void
    @State private var draft=""
    @State private var editing=false
    var body:some View {
        Button {
            draft=label
            editing=true
        } label:{
            if label.isEmpty {Image(systemName:"pencil")}
            else {Text(label).lineLimit(1).frame(maxWidth:145)}
        }.buttonStyle(.plain).help("Name marker").accessibilityLabel("Name marker")
        .popover(isPresented:$editing) {
            VStack(alignment:.leading,spacing:10) {
                Text("Marker at "+reviewTime(Double(point)/1000,precise:true)).font(.headline)
                TextField("Marker name",text:$draft).textFieldStyle(.roundedBorder)
                HStack {
                    Button("Cancel"){editing=false}
                    Spacer()
                    Button("Save"){save(draft);editing=false}.keyboardShortcut(.defaultAction)
                        .disabled(draft.utf8.count>400)
                }
            }.frame(width:250).padding()
        }
    }
}

struct TrimBar:View {
    let player:AVPlayer?
    let value:ClipReview
    let apply:(ReviewAction)->Void
    let export:()->Void
    let disabled:Bool
    @State private var note=""
    @State private var rangeEnd:CMTime?
    private func resetPlayback() {
        player?.currentItem?.forwardPlaybackEndTime = .invalid
        rangeEnd=nil
    }
    private func point(_ start:Bool) {
        guard let player,let item=player.currentItem,item.status == .readyToPlay else {return}
        let current=player.currentTime().seconds
        let duration=item.duration.seconds
        guard current.isFinite && duration.isFinite && duration>0 && duration<86400 else {return}
        player.pause()
        resetPlayback()
        let ms=max(0,Int((min(current,duration)*1000).rounded()))
        if start ? ms >= (value.outMS ?? Int((duration*1000).rounded())) : ms <= (value.inMS ?? 0) {
            note="In must come before Out."
            return
        }
        note=""
        apply(start ? .setIn(ms) : .setOut(ms))
    }
    private func play() {
        guard let player else {return}
        resetPlayback()
        if let end=value.outMS {
            let time=CMTime(value:Int64(end),timescale:1000)
            player.currentItem?.forwardPlaybackEndTime=time
            rangeEnd=time
        }
        let start=CMTime(value:Int64(value.inMS ?? 0),timescale:1000)
        player.seek(to:start,toleranceBefore:.zero,toleranceAfter:.zero)
        player.play()
    }
    var body:some View {
        VStack(spacing:6) {
            HStack(spacing:8) {
                Button("Set In"){point(true)}.help("Set the start at the playhead")
                Button("Set Out"){point(false)}.help("Set the end at the playhead")
                Text(value.rangeText).font(.callout.monospacedDigit())
                Spacer()
                Button {player?.pause();player?.currentItem?.step(byCount:-1)} label:{Image(systemName:"backward.frame")}.help("Previous frame")
                Button {player?.pause();player?.currentItem?.step(byCount:1)} label:{Image(systemName:"forward.frame")}.help("Next frame")
                Button("Play Range"){play()}.disabled(!value.trimmed)
                Button("Reset"){resetPlayback();note="";apply(.resetTrim)}.disabled(!value.trimmed)
                Button("Import Trim"){player?.pause();export()}.disabled(!value.trimmed || disabled)
                    .buttonStyle(.borderedProminent).tint(.blue).help("Save only this range to Edits as ProRes 422")
            }.disabled(player?.currentItem?.status != .readyToPlay)
            if !note.isEmpty { Text(note).foregroundStyle(.orange).font(.caption) }
        }.onReceive(Timer.publish(every:0.1,on:.main,in:.common).autoconnect()){_ in
            if let end=rangeEnd,let player,player.currentTime()>=end {resetPlayback()}
        }.onDisappear {resetPlayback()}
    }
}
