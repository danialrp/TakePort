import SwiftUI
import CryptoKit
import UniformTypeIdentifiers

struct PhotoJob: Identifiable, Codable {
    let id: String
    let path: String
    let size: Int64
    let inode: UInt64
    let modified: Double
    var background = true
    var durable = true
    var detectDuplicates: Bool? = true
    var allowDuplicate: Bool?
    var check = false
    var phase = "queued"
    var done: Int64 = 0
    var message = ""
    var url: URL { URL(fileURLWithPath: path) }
    var movie: Bool { ["mov","mp4","m4v"].contains(url.pathExtension.lowercased()) }


    init?(_ url: URL) {
        guard url.isFileURL, url.host == nil || url.host == "" || url.host == "localhost",
              ["jpg","jpeg","png","gif","heic","heif","mov","mp4","m4v"].contains(url.pathExtension.lowercased()),
              !url.lastPathComponent.hasPrefix("."),
              !url.lastPathComponent.contains(where: { "\\:".contains($0) || $0.isNewline }),
              let attrs = try? FileManager.default.attributesOfItem(atPath: url.path),
              attrs[.type] as? FileAttributeType == .typeRegular,
              let bytes = attrs[.size] as? NSNumber, bytes.int64Value > 0,
              let number = attrs[.systemFileNumber] as? NSNumber,
              let date = attrs[.modificationDate] as? Date else { return nil }
        id = UUID().uuidString
        path = url.standardizedFileURL.path
        size = bytes.int64Value
        inode = number.uint64Value
        modified = date.timeIntervalSince1970
    }

    var status: String {
        switch phase {
        case "duplicate": return "Duplicate"
        case "queued": return "Queued"
        case "connecting": return check ? "Checking…" : "Connecting…"
        case "sending": return done == 0 ? "Sending over Wi-Fi…" : "Sending  " + String(Int(Double(done) / Double(size) * 100)) + "%"
        case "saving": return "Verifying & saving…"
        case "saved": return "Saved to Photos"
        case "unknown": return "Unconfirmed"
        case "blocked": return "Paused"
        default: return "Failed"
        }
    }
}

struct SendEvent: Decodable {
    let phase, message: String
    let done: Int64
}

struct TransferMeter {
    private var last: (Int64, TimeInterval)?
    private(set) var rate: Double = 0

    mutating func sample(_ done: Int64, now: TimeInterval = ProcessInfo.processInfo.systemUptime) {
        guard let (previous, start) = last, done >= previous, now > start else {
            last = (done, now)
            rate = 0
            return
        }
        if done == previous { return }
        let instant = Double(done - previous) / (now - start)
        rate = rate > 0 ? 0.65 * rate + 0.35 * instant : instant
        last = (done, now)
    }

    func summary(total: Int64, now: TimeInterval = ProcessInfo.processInfo.systemUptime) -> String {
        guard let (done, time) = last, rate > 0, rate.isFinite else { return "Measuring…" }
        if now - time > 20 && done < total { return "Waiting for data…" }
        let seconds = Int(min(9999999, ceil(Double(max(0, total - done)) / rate)))
        let eta = seconds >= 3600 ? String(format:"%dh %02dm", seconds / 3600, seconds / 60 % 60)
            : String(format:"%d:%02d", seconds / 60, seconds % 60)
        return String(format:"%.1f MB/s",rate / 1e6) + (done < total ? "  ·  ETA " + eta : "")
    }
}

private struct QueueFile: Codable {
    let version: Int
    let destination: String
    let jobs: [PhotoJob]
}

@MainActor final class PhotoQueue: ObservableObject {
    @Published private(set) var jobs: [PhotoJob] = []
    @Published var skipped = 0
    @Published var active: String?
    @Published var stopping = false
    @Published private(set) var pausing = false
    @Published private(set) var storageError = ""
    @Published private(set) var meter = TransferMeter()
    private let project: URL
    private let destination: String
    private var process: Process?
    private var store: URL { project.appendingPathComponent("state/send-queue.json") }
    private func journal(_ id: String, _ ext: String) -> URL {
        project.appendingPathComponent("state/outgoing/").appendingPathComponent(id + "." + ext)
    }

    private static func destination(_ project: URL) -> String {
        struct Config: Decodable { let serial: String }
        guard let data = try? Data(contentsOf:project.appendingPathComponent("device.json")),
              let serial = try? JSONDecoder().decode(Config.self, from:data).serial else { return "" }
        return SHA256.hash(data: Data(serial.utf8)).map {String(format:"%02x",$0)}.joined()
    }

    init(project: URL) {
        self.project = project
        destination = Self.destination(project)
        guard FileManager.default.fileExists(atPath: store.path) else { return }
        do {
            let state = try JSONDecoder().decode(QueueFile.self,from:Data(contentsOf:store))
            guard state.version == 1, Set(state.jobs.map(\.id)).count == state.jobs.count,
                  state.jobs.allSatisfy({UUID(uuidString:$0.id)?.uuidString == $0.id && $0.size > 0 && $0.path.hasPrefix("/")})
            else { throw CocoaError(.fileReadCorruptFile) }
            if !state.jobs.isEmpty && state.destination != destination {
                storageError = "Queue belongs to a different iPhone. Restore the original configuration."
                return
            }
            jobs = state.jobs.map { job in
                var item = job
                guard !["failed","saved","queued","duplicate"].contains(job.phase) else { return item }
                let published = FileManager.default.fileExists(atPath:journal(job.id,"published").path)
                if job.check || published || ["saving","unknown"].contains(job.phase) {
                    item.phase = "unknown"
                    item.message = "Check the receipt before sending again."
                } else {
                    item.phase = "blocked"
                    item.message = "Paused. Resume when ready."
                }
                return item
            }
            _ = persist()
        } catch {
            storageError = "Saved queue unreadable. Preserved on disk. Check the local queue file."
        }
    }

    @discardableResult private func persist() -> Bool {
        guard storageError.isEmpty else { return false }
        do {
            let file = QueueFile(version:1, destination:destination, jobs:jobs)
            try FileManager.default.createDirectory(at:store.deletingLastPathComponent(),withIntermediateDirectories:true,
                                                    attributes:[.posixPermissions:0o700])
            let data = try JSONEncoder().encode(file)
            try data.write(to:store,options:.atomic)
            try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:store.path)
            return true
        } catch {
            storageError = "Cannot save the queue. Check free space and reopen TakePort."
            return false
        }
    }

    func remove(_ id: String) {
        guard active == nil, storageError.isEmpty else { return }
        jobs.removeAll { $0.id == id && $0.phase != "unknown" }
        persist()
    }

    func dismissReviewed(_ id: String) {
        guard active == nil, storageError.isEmpty else { return }
        jobs.removeAll { $0.id == id && $0.phase == "unknown" && $0.check }
        persist()
    }

    func clear() {
        guard active == nil, storageError.isEmpty else { return }
        jobs.removeAll { ["queued","saved","failed","duplicate"].contains($0.phase) }
        skipped = 0
        persist()
    }

    func pause() {
        guard let id = active, jobs.contains(where: {$0.id == id && $0.phase == "sending"}) else { return }
        do {
            try Data().write(to: journal(id,"pause"), options:.atomic)
            pausing = true
            stopping = true
        } catch { storageError = "Could not pause safely. Check local disk space." }
    }

    var pending: [PhotoJob] { jobs.filter { $0.phase == "queued" || $0.phase == "blocked" } }
    var unresolved: Bool { jobs.contains { $0.phase == "unknown" } }

    func add(_ urls: [URL]) {
        guard storageError.isEmpty else { return }
        skipped = 0
        var seen = Set(jobs.map(\.path))
        for url in urls {
            guard let item = PhotoJob(url), seen.insert(item.path).inserted else {
                skipped += 1
                continue
            }
            jobs.append(item)
        }
        persist()
    }

    // Finder can finish loading the individual file URLs in any order.
    // Start all requests while the drop is live and restore their source order.
    func accept(_ providers: [NSItemProvider], route: (([URL])->Void)? = nil) -> Bool {
        let type = UTType.fileURL.identifier
        let items = providers.filter { $0.hasItemConformingToTypeIdentifier(type) }
        guard !items.isEmpty else { return false }
        let group = DispatchGroup()
        var urls = Array<URL?>(repeating: nil, count: items.count)
        for (index, item) in items.enumerated() {
            group.enter()
            item.loadDataRepresentation(forTypeIdentifier: type) { data, _ in
                let url = data.flatMap { URL(dataRepresentation: $0, relativeTo: nil) }
                DispatchQueue.main.async {
                    urls[index] = url
                    group.leave()
                }
            }
        }
        group.notify(queue: .main) {
            let files = urls.compactMap { $0 }
            if let route {route(files); return}
            self.add(files)
            self.skipped += items.count - files.count
        }
        return true
    }

    func choose() {
        let panel = NSOpenPanel()
        panel.title = "Send photos and videos to iPhone"
        panel.prompt = "Add to Queue"
        panel.allowsMultipleSelection = true
        panel.canChooseDirectories = false
        panel.resolvesAliases = false
        panel.allowedContentTypes = [.image, .movie]
        if panel.runModal() == .OK { add(panel.urls) }
    }

    func sendAgain(_ id:String) {
        guard active == nil, !unresolved, storageError.isEmpty,
              let i = jobs.firstIndex(where:{$0.id == id && $0.phase == "duplicate"}) else { return }
        jobs[i].allowDuplicate = true
        jobs[i].phase = "queued"
        send(resume:id)
    }

    func send(check id: String? = nil, resume: String? = nil) {
        guard active == nil, storageError.isEmpty, id != nil || !unresolved else { return }
        guard destination == Self.destination(project) else {
            storageError = "Device configuration changed. Reopen TakePort."
            return
        }
        if let resume, !pending.contains(where:{$0.id == resume}) { return }
        stopping = false
        let batch = (id ?? resume).map { [$0] } ?? pending.map(\.id)
        guard let first = batch.first else { return }
        active = first
        Task {
            defer { active = nil; stopping = false; pausing = false; persist() }
            for key in batch {
                if stopping { break }
                guard destination == Self.destination(project) else {
                    storageError = "Device configuration changed. Reopen TakePort."
                    break
                }
                guard let i = jobs.firstIndex(where: { $0.id == key }) else { continue }
                active = key
                meter = TransferMeter()
                try? FileManager.default.removeItem(at:journal(key,"pause"))
                jobs[i].detectDuplicates = true
                jobs[i].phase = "connecting"
                jobs[i].check = id != nil
                jobs[i].message = ""
                jobs[i].done = 0
                guard persist() else { break }
                let result = await sendOne(jobs[i])
                guard persist() else { break }
                if result != "saved" && result != "failed" && result != "duplicate" { break }
            }
        }
    }

    private func sendOne(_ job: PhotoJob) async -> String {
        let task = Process(), input = Pipe(), output = Pipe()
        process = task
        defer { process = nil }
        task.executableURL = project.appendingPathComponent(".venv/bin/python")
        task.arguments = [project.appendingPathComponent("send_photos.py").path]
        task.standardInput = input
        task.standardOutput = output
        task.standardError = FileHandle.nullDevice
        do {
            let data = try JSONEncoder().encode(job)
            try task.run()
            try input.fileHandleForWriting.write(contentsOf: data + Data([10]))
            try input.fileHandleForWriting.close()
            for try await line in output.fileHandleForReading.bytes.lines {
                let event = try JSONDecoder().decode(SendEvent.self, from: Data(line.utf8))
                guard let i = jobs.firstIndex(where: { $0.id == job.id }) else { break }
                let change = jobs[i].phase != event.phase
                if event.phase == "sending" { meter.sample(event.done) }
                jobs[i].phase = event.phase
                jobs[i].message = event.message
                if event.phase != "blocked" { jobs[i].done = event.done }
                if change { persist() }
                if ["saved","failed","blocked","unknown","duplicate"].contains(event.phase) { return event.phase }
            }
        } catch {
            if task.isRunning { task.terminate() }
        }
        if let i = jobs.firstIndex(where: { $0.id == job.id }) {
            let check = job.check || FileManager.default.fileExists(atPath:journal(job.id,"published").path)
            jobs[i].phase = check ? "unknown" : "blocked"
            jobs[i].message = check ? "Transfer interrupted. Check iPhone before resending." : "Interrupted. Resume when ready."
        }
        return "unknown"
    }

    func stop() {
        stopping = true
        if let process, process.isRunning { process.terminate() }
    }
}

struct SendPhotos: View {
    @ObservedObject var queue: PhotoQueue
    let gold: Color
    @State private var setup = false
    @State private var review: PhotoJob?
    var body: some View {
        VStack(spacing: 14) {
            HStack(spacing: 14) {
                Image(systemName: "photo.stack").font(.system(size: 29)).foregroundStyle(gold)
                VStack(alignment: .leading, spacing: 4) {
                    Text("Drop photos and videos anywhere in this window").font(.headline)
                    Text("JPG, PNG, HEIC, HEIF, GIF, MOV, MP4 and M4V").foregroundStyle(.secondary)
                }
                Spacer()
                Button("Choose Files…") { queue.choose() }
                    .alert("Already checked Photos?",isPresented:Binding(get:{review != nil},set:{if !$0 {review=nil}}),presenting:review) { job in
                        Button("Cancel",role:.cancel) {}
                        Button("Dismiss Unconfirmed Row",role:.destructive) {queue.dismissReviewed(job.id)}
                    } message:{ job in
                        Text("Only dismiss " + job.url.lastPathComponent + " after checking Photos on iPhone. This removes the local row and its Check button. It cannot cancel a published save. Sending another copy could create a duplicate.")
                    }
            }.padding(18).background(Color.blue.opacity(0.045), in: RoundedRectangle(cornerRadius: 12))
                .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(.secondary.opacity(0.55), style: StrokeStyle(lineWidth: 1, dash: [5,4])))
            HStack {
                Label("Send to Photos over Wi-Fi, even when iPhone is locked. Use receiver 1.4 or later for Resume.", systemImage: "iphone")
                    .foregroundStyle(.secondary)
                Spacer()
                Button("Setup guide") { setup = true }
                    .sheet(isPresented: $setup) {
                        VStack(alignment: .leading, spacing: 16) {
                            Label("Set up TakePort on iPhone", systemImage: "iphone").font(.title2.bold())
                            Text("1. Install TakePort 2.0 on the paired iPhone with Xcode. Open it once to allow adding to Photos.")
                            Text("2. Connect both devices to the same Wi-Fi. Keep Xcode installed and the iPhone paired in Device Hub. Unlock once after a restart.")
                            Text("3. Drop files here and click Send to iPhone. Leave the iPhone locked. If Device Hub is unavailable, open TakePort on iPhone for foreground delivery.")
                            HStack {
                                Button("Show setup files") {
                                    NSWorkspace.shared.activateFileViewerSelecting([base.appendingPathComponent("ios/README.md"),base.appendingPathComponent("ios/TakePort.xcodeproj")])
                                }
                                Spacer()
                                Button("Done") { setup = false }.keyboardShortcut(.defaultAction)
                            }
                        }.padding(24).frame(width:460)
                    }
            }
            if !queue.storageError.isEmpty {
                Label(queue.storageError,systemImage:"exclamationmark.triangle").foregroundStyle(.red)
            }
            if queue.unresolved {
                Label("Check unconfirmed transfers before resuming the queue.",systemImage:"exclamationmark.circle")
                    .font(.callout).foregroundStyle(.secondary)
            }
            if queue.skipped > 0 {
                Text("Skipped \(queue.skipped) duplicate, unsupported or unreadable item(s).").foregroundStyle(.secondary)
            }
            ScrollView {
                LazyVStack(spacing: 0) {
                    if queue.jobs.isEmpty {
                        Text("Your queue is empty. Files stay on this Mac until you click Send.")
                            .foregroundStyle(.secondary).padding(36)
                    }
                    ForEach(queue.jobs) { job in
                        HStack(spacing: 12) {
                            Image(systemName: job.movie ? "film" : "photo").foregroundStyle(gold).frame(width: 20)
                            VStack(alignment: .leading, spacing: 3) {
                                Text(job.url.lastPathComponent).fontWeight(.medium).lineLimit(1).truncationMode(.middle).help(job.path)
                                if job.phase == "sending" {
                                    Text(bytes(job.done) + " / " + bytes(job.size) + "  ·  " + queue.meter.summary(total: job.size))
                                        .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                                }
                                if !job.message.isEmpty { Text(job.message).font(.caption).foregroundStyle(.secondary) }
                            }
                            Spacer()
                            Text(bytes(job.size)).foregroundStyle(.secondary)
                            if job.phase == "sending" {
                                if job.done == 0 {
                                    ProgressView().controlSize(.small)
                                } else {
                                    ProgressView(value: Double(job.done), total: Double(job.size)).frame(width: 90).tint(.blue)
                                }
                            }
                            if job.phase == "saved" { Image(systemName: "checkmark.circle.fill").foregroundStyle(.green) }
                            Text(job.status).monospacedDigit()
                            if job.phase == "unknown" {
                                Button("Check") { queue.send(check: job.id) }.disabled(queue.active != nil)
                            }
                            if job.phase == "duplicate" {
                                Button("Send Again") {queue.sendAgain(job.id)}.disabled(queue.active != nil || queue.unresolved)
                            }
                            if job.phase == "blocked" {
                                Button("Resume") { queue.send(resume:job.id) }.disabled(queue.active != nil || queue.unresolved)
                            }
                            if job.phase == "unknown" && job.check {
                                Button("Review…") {review = job}.disabled(queue.active != nil)
                            } else {
                            Button {
                                queue.remove(job.id)
                            } label: { Image(systemName: "xmark.circle") }
                                .buttonStyle(.plain).foregroundStyle(.secondary).help("Remove from queue")
                                .disabled(queue.active != nil || job.phase == "unknown")
                            }
                        }.padding(12)
                        Divider().padding(.horizontal,12)
                    }
                }
            }.frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Color(nsColor: .textBackgroundColor), in: RoundedRectangle(cornerRadius: 12))
            HStack {
                Text("\(queue.pending.count) pending  ·  \(queue.jobs.filter { $0.phase == "saved" }.count) saved to Photos")
                Spacer()
                Button("Clear Queue") { queue.clear() }.help("Keeps paused and unconfirmed transfers.")
                    .disabled(queue.active != nil || queue.jobs.isEmpty)
                if queue.active != nil {
                    if queue.jobs.contains(where:{$0.id == queue.active && $0.phase == "sending"}) {
                        Button(queue.pausing ? "Pausing…" : "Pause") {queue.pause()}.disabled(queue.pausing)
                    }
                    Button(queue.stopping ? "Stopping…" : "Stop After Current") { queue.stopping = true }.disabled(queue.stopping)
                } else {
                    Button("Send to iPhone") { queue.send() }.buttonStyle(.borderedProminent)
                        .tint(.blue).disabled(queue.pending.isEmpty || queue.unresolved || !queue.storageError.isEmpty)
                }
            }
        }
    }
}

struct PhotoDrop: ViewModifier {
    @ObservedObject var outgoing: PhotoQueue
    var route: (([URL])->Void)? = nil
    var toFiles = false
    var showQueue: () -> Void
    @State private var targeting = false
    func body(content: Content) -> some View {
        content
        .contentShape(Rectangle())
        .onDrop(of: [UTType.fileURL.identifier], isTargeted: $targeting) { providers in
            guard outgoing.accept(providers,route:route) else { return false }
            if route == nil {showQueue()}
            return true
        }
        .overlay {
            if targeting {
                RoundedRectangle(cornerRadius:16).fill(.blue.opacity(0.08))
                    .overlay(RoundedRectangle(cornerRadius:16).strokeBorder(.blue,lineWidth:3))
                    .overlay(Label(toFiles ? "Add to Files queue" : "Add to iPhone queue",systemImage:"plus.circle.fill").font(.title2.bold())
                        .padding(24).background(.regularMaterial,in:RoundedRectangle(cornerRadius:14)))
                    .padding(6).allowsHitTesting(false)
            }
        }
    }
}
