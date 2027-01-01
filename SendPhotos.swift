import SwiftUI
import UniformTypeIdentifiers

struct PhotoJob: Identifiable, Encodable {
    let id = UUID().uuidString
    let path: String
    let size: Int64
    let inode: UInt64
    let modified: Double
    let background = true
    var check = false
    var phase = "queued"
    var done: Int64 = 0
    var message = ""
    var url: URL { URL(fileURLWithPath: path) }
    var movie: Bool { ["mov","mp4","m4v"].contains(url.pathExtension.lowercased()) }
    enum CodingKeys: String, CodingKey { case id, path, size, inode, modified, check, background }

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
        path = url.standardizedFileURL.path
        size = bytes.int64Value
        inode = number.uint64Value
        modified = date.timeIntervalSince1970
    }

    var status: String {
        switch phase {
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

@MainActor final class PhotoQueue: ObservableObject {
    @Published var jobs: [PhotoJob] = []
    @Published var skipped = 0
    @Published var active: String?
    @Published var stopping = false
    private let project: URL
    private var process: Process?
    init(project: URL) { self.project = project }
    var pending: [PhotoJob] { jobs.filter { $0.phase == "queued" || $0.phase == "blocked" } }

    func add(_ urls: [URL]) {
        skipped = 0
        var seen = Set(jobs.map(\.path))
        for url in urls {
            guard let item = PhotoJob(url), seen.insert(item.path).inserted else {
                skipped += 1
                continue
            }
            jobs.append(item)
        }
    }

    // Finder can finish loading the individual file URLs in any order.
    // Start all requests while the drop is live and restore their source order.
    func accept(_ providers: [NSItemProvider]) -> Bool {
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

    func send(check id: String? = nil) {
        guard active == nil else { return }
        stopping = false
        let batch = id.map { [$0] } ?? pending.map(\.id)
        guard let first = batch.first else { return }
        active = first
        Task {
            defer { active = nil; stopping = false }
            for key in batch {
                if stopping { break }
                guard let i = jobs.firstIndex(where: { $0.id == key }) else { continue }
                active = key
                jobs[i].phase = "connecting"
                jobs[i].check = id != nil
                jobs[i].message = ""
                jobs[i].done = 0
                let result = await sendOne(jobs[i])
                if result != "saved" && result != "failed" { break }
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
                jobs[i].phase = event.phase
                jobs[i].message = event.message
                jobs[i].done = event.done
                if ["saved","failed","blocked","unknown"].contains(event.phase) { return event.phase }
            }
        } catch {
            if task.isRunning { task.terminate() }
        }
        if let i = jobs.firstIndex(where: { $0.id == job.id }) {
            jobs[i].phase = "unknown"
            jobs[i].message = "Transfer interrupted. Check iPhone before resending."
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
            }.padding(18).background(Color.blue.opacity(0.045), in: RoundedRectangle(cornerRadius: 12))
                .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(.secondary.opacity(0.55), style: StrokeStyle(lineWidth: 1, dash: [5,4])))
            HStack {
                Label("Send to Photos over Wi-Fi, even when iPhone is locked. Requires TakePort 1.3 and Device Hub.", systemImage: "iphone")
                    .foregroundStyle(.secondary)
                Spacer()
                Button("Setup guide") { setup = true }
                    .sheet(isPresented: $setup) {
                        VStack(alignment: .leading, spacing: 16) {
                            Label("Set up TakePort on iPhone", systemImage: "iphone").font(.title2.bold())
                            Text("1. Install TakePort 1.3 on the paired iPhone with Xcode. Open it once to allow adding to Photos.")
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
                            Button {
                                queue.jobs.removeAll { $0.id == job.id }
                            } label: { Image(systemName: "xmark.circle") }
                                .buttonStyle(.plain).foregroundStyle(.secondary).help("Remove from queue")
                                .disabled(queue.active == job.id)
                        }.padding(12)
                        Divider().padding(.horizontal,12)
                    }
                }
            }.frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Color(nsColor: .textBackgroundColor), in: RoundedRectangle(cornerRadius: 12))
            HStack {
                Text("\(queue.pending.count) pending  ·  \(queue.jobs.filter { $0.phase == "saved" }.count) saved to Photos")
                Spacer()
                Button("Clear Queue") { queue.jobs.removeAll(); queue.skipped = 0 }
                    .disabled(queue.active != nil || queue.jobs.isEmpty)
                if queue.active != nil {
                    Button(queue.stopping ? "Stopping…" : "Stop After Current") { queue.stopping = true }.disabled(queue.stopping)
                } else {
                    Button("Send to iPhone") { queue.send() }.buttonStyle(.borderedProminent)
                        .tint(.blue).disabled(queue.pending.isEmpty)
                }
            }
        }
    }
}

struct PhotoDrop: ViewModifier {
    @ObservedObject var outgoing: PhotoQueue
    var showQueue: () -> Void
    @State private var targeting = false
    func body(content: Content) -> some View {
        content
        .contentShape(Rectangle())
        .onDrop(of: [UTType.fileURL.identifier], isTargeted: $targeting) { providers in
            guard outgoing.accept(providers) else { return false }
            showQueue()
            return true
        }
        .overlay {
            if targeting {
                RoundedRectangle(cornerRadius:16).fill(.blue.opacity(0.08))
                    .overlay(RoundedRectangle(cornerRadius:16).strokeBorder(.blue,lineWidth:3))
                    .overlay(Label("Add to iPhone queue",systemImage:"plus.circle.fill").font(.title2.bold())
                        .padding(24).background(.regularMaterial,in:RoundedRectangle(cornerRadius:14)))
                    .padding(6).allowsHitTesting(false)
            }
        }
    }
}
