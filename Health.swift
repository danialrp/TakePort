import SwiftUI

struct HealthReport: Decodable {
    struct Row: Decodable, Identifiable {
        let title, detail: String
        let ok: Bool
        var id: String { title }
    }
    struct Partial: Decodable, Identifiable {
        let id, kind: String
        let size: Int64
        let count: Int
        let canDiscard: Bool
    }
    let rows: [Row]?
    let jobs: [Partial]?
    let cleanup: Bool?
    let expires, window, renewed, checked: Double?
    let renewal, removed, error: String?
}

@MainActor final class Diagnostics: ObservableObject {
    @Published var report: HealthReport?
    @Published var busy = ""
    @Published var message = ""
    @Published var updated: Date?
    private static func execute(_ args: [String]) async throws -> Data {
        let task = Process(), pipe = Pipe()
        task.executableURL = base.appendingPathComponent(".venv/bin/python")
        task.currentDirectoryURL = base
        task.arguments = [base.appendingPathComponent(args[0]).path] + args.dropFirst()
        task.standardInput = FileHandle.nullDevice
        task.standardOutput = pipe
        task.standardError = FileHandle.nullDevice
        try task.run()
        var output = Data()
        for try await byte in pipe.fileHandleForReading.bytes { output.append(byte) }
        return output
    }
    func run(_ action: String = "scan", id: String = "", queue: PhotoQueue) {
        guard busy.isEmpty, action == "scan" || queue.active == nil else { return }
        busy = action
        message = ""
        Task {
            defer { busy = "" }
            do {
                if action == "renew" {
                    let out = try await Self.execute(["tools/renew_receiver.py","--renew-now"])
                    message = String(decoding:out,as:UTF8.self).split(separator:"\n").first.map(String.init)
                        ?? "Renewal not confirmed. Review signing status."
                } else if action == "discard" {
                    let raw = try await Self.execute(["health.py","--discard",id])
                    let result = try JSONDecoder().decode(HealthReport.self,from:raw)
                    if result.removed == id {
                        queue.remove(id)
                        message = "Discarded incomplete upload. The Mac original is unchanged."
                    } else {
                        message = result.error ?? "Cleanup not confirmed. Refresh the inbox."
                    }
                }
                let data = try await Self.execute(["health.py"])
                let result = try JSONDecoder().decode(HealthReport.self,from:data)
                report = result
                updated = Date()
                if let error = result.error { message = error }
            } catch { message = "Could not complete diagnostics. Check the local environment." }
        }
    }
}

struct HealthDashboard: View {
    @ObservedObject var model: Diagnostics
    @ObservedObject var queue: PhotoQueue
    @State private var renewing = false
    @State private var discarding: HealthReport.Partial?
    private var locked: Bool { !model.busy.isEmpty || queue.active != nil }
    private func date(_ value: Double?) -> String {
        value.map { Date(timeIntervalSince1970:$0).formatted(date:.abbreviated,time:.shortened) } ?? "—"
    }
    private func card<Content:View>(_ name:String, icon:String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment:.leading,spacing:12) {
            Label(name,systemImage:icon).font(.headline)
            Divider()
            content()
        }.frame(maxWidth:.infinity,alignment:.topLeading)
            .padding(16).background(Color(nsColor:.textBackgroundColor),in:RoundedRectangle(cornerRadius:12))
    }

    private var profile: some View {
        card("Receiver signing",icon:"checkmark.seal") {
            if let report = model.report, let end = report.expires {
                let days = Int(max(0,end - Date().timeIntervalSince1970)/3600)
                Text(end < Date().timeIntervalSince1970 ? "Expired" : "\(days / 24)d \(days % 24)h remaining")
                    .font(.title2.bold()).monospacedDigit()
                Grid(alignment:.leading,horizontalSpacing:15,verticalSpacing:7) {
                    GridRow {Text("Expires"); Text(date(end))}
                    GridRow {Text("Window opens"); Text(date(report.window))}
                    GridRow {Text("Last renewal"); Text(date(report.renewed))}
                    GridRow {Text("Last check"); Text(date(report.checked))}
                }.font(.callout).foregroundStyle(.secondary)
                Text(report.renewal ?? "Unknown").font(.callout)
                HStack {
                    Button("Renew Now…") {renewing = true}.disabled(locked)
                    Button("Setup guide") {NSWorkspace.shared.open(base.appendingPathComponent("ios/README.md"))}
                }
            } else {
                Text("Automatic renewal is optional. Configure the signed iPhone receiver to track its expiration.")
                    .foregroundStyle(.secondary)
                Button("Setup guide") { NSWorkspace.shared.open(base.appendingPathComponent("docs/OPERATIONS.md")) }
            }
        }
    }

    private var recovery: some View {
        card("Transfer recovery",icon:"arrow.counterclockwise.circle") {
            if let report = model.report, let jobs = report.jobs,
               report.rows?.contains(where:{$0.title == "Receiver inbox" && $0.ok}) == true {
                if jobs.isEmpty {Text("No incomplete uploads found.").foregroundStyle(.secondary)}
                ForEach(jobs) { partial in
                    let job = queue.jobs.first(where:{$0.id == partial.id})
                    HStack {
                        VStack(alignment:.leading,spacing:4) {
                            Text(job?.url.lastPathComponent ?? "Upload " + partial.id.prefix(8)).lineLimit(1)
                            Text(partial.kind + (partial.size > 0 ? "  ·  " + bytes(partial.size) : ""))
                                .font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer()
                        if job?.phase == "unknown" {
                            Button("Check") {queue.send(check:partial.id)}.disabled(locked)
                        } else if partial.canDiscard {
                            if job?.phase == "blocked" && partial.kind != "Legacy payload" {
                                Button("Resume") {queue.send(resume:partial.id)}.disabled(locked || queue.unresolved)
                            }
                            if report.cleanup == true {
                                Button("Discard…",role:.destructive) {discarding = partial}.disabled(locked)
                            } else {Text("Update receiver to manage staging.").font(.caption)}
                        }
                    }
                }
                Text("Resume uses completed blocks. Published transfers can only be checked. Refresh after a transfer.")
                    .font(.caption).foregroundStyle(.secondary)
            } else { Text("Connect the paired iPhone over Wi-Fi and run diagnostics.").foregroundStyle(.secondary) }
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment:.leading,spacing:14) {
                HStack {
                    Text(model.updated.map {"Last scan  " + $0.formatted(date:.omitted,time:.standard)} ?? "Checking services…")
                        .foregroundStyle(.secondary)
                    Spacer()
                    if !model.busy.isEmpty {
                        ProgressView().controlSize(.small)
                        Text(model.busy == "renew" ? "Renewing…" : model.busy == "discard" ? "Discarding…" : "Checking…")
                    }
                    Button("Run Diagnostics") {model.run(queue:queue)}.disabled(!model.busy.isEmpty)
                }
                if !model.message.isEmpty { Text(model.message).fontWeight(.medium).textSelection(.enabled) }
                HStack(alignment:.top,spacing:14) {
                    card("Connectivity & services",icon:"waveform.path.ecg") {
                        ForEach(model.report?.rows ?? []) { row in
                            HStack(alignment:.top,spacing:9) {
                                Image(systemName:row.ok ? "checkmark.circle.fill":"exclamationmark.circle")
                                    .foregroundStyle(row.ok ? Color.green:Color.orange)
                                VStack(alignment:.leading,spacing:1) {
                                    Text(row.title).fontWeight(.medium)
                                    Text(row.detail).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
                                }
                            }
                        }
                    }
                    profile
                }
                recovery
            }.padding(.bottom,4)
        }.onAppear {model.run(queue:queue)}
        .alert("Renew the iPhone receiver now?",isPresented:$renewing) {
            Button("Cancel",role:.cancel) {}
            Button("Renew Now") {model.run("renew",queue:queue)}
        } message:{Text("Xcode will sign and reinstall the pinned build over Wi-Fi. This may take several minutes.")}
        .alert("Discard incomplete upload?",isPresented:Binding(get:{discarding != nil},set:{if !$0 {discarding=nil}}),presenting:discarding) { item in
            Button("Cancel",role:.cancel) {}
            Button("Discard",role:.destructive) {model.run("discard",id:item.id,queue:queue)}
        } message:{ item in
            Text("Remove only the unfinished TakePort copy of " + (queue.jobs.first(where:{$0.id == item.id})?.url.lastPathComponent ?? String(item.id.prefix(8))) + " from iPhone and its queue row. The Mac original and Photos library stay unchanged.")
        }
    }
}
