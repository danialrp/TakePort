import AppKit
import UniformTypeIdentifiers

let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
func bytes(_ n:Int64) -> String { String(n) }

@main struct TestQueue {
    @MainActor static func main() async throws {
        let files = FileManager.default
        try files.createDirectory(at: base.appendingPathComponent(".venv/bin"), withIntermediateDirectories: true)
        defer { try? files.removeItem(at: base) }
        try files.createSymbolicLink(at: base.appendingPathComponent(".venv/bin/python"),
                                     withDestinationURL: URL(fileURLWithPath: CommandLine.arguments[1]))
        let helper = """
        import json,sys,pathlib,time
        job = json.loads(sys.stdin.readline())
        assert job["background"] is True
        root = pathlib.Path(__file__).parent
        with (root/'seen').open('a') as f:
            f.write(pathlib.Path(job['path']).name+'\\n')
        print(json.dumps(dict(phase='sending',done=1,message='')),flush=True)
        time.sleep(0.08)
        print(json.dumps(dict(phase='saved',done=job['size'],message='')),flush=True)
        """
        try helper.write(to:base.appendingPathComponent("send_photos.py"), atomically:true, encoding:.utf8)
        let queue = PhotoQueue(project: base)
        let names = ["One space.png", "Two.mp4", "One space.png", "skip.txt", "THREE.JPG"]
        let providers = try names.map { name -> NSItemProvider in
            let url = base.appendingPathComponent(name)
            try Data([1,2,3]).write(to: url)
            return NSItemProvider(object: url as NSURL)
        }
        precondition(!queue.accept([NSItemProvider(object:"unrelated" as NSString)]))
        precondition(queue.accept(providers))
        for _ in 0..<200 where queue.jobs.isEmpty { try await Task.sleep(for: .milliseconds(10)) }
        precondition(queue.jobs.map { $0.url.lastPathComponent } == [names[0],names[1],names[4]])
        precondition(queue.skipped == 2)
        precondition(!files.fileExists(atPath:base.appendingPathComponent("seen").path))
        queue.send()
        queue.send()
        for _ in 0..<200 where queue.jobs[0].phase != "sending" { try await Task.sleep(for: .milliseconds(5)) }
        precondition(queue.jobs[0].phase == "sending")
        queue.stopping = true
        for _ in 0..<200 where queue.active != nil { try await Task.sleep(for: .milliseconds(10)) }
        precondition(queue.pending.count == 2)
        queue.send()
        for _ in 0..<500 where queue.active != nil { try await Task.sleep(for: .milliseconds(10)) }
        precondition(queue.jobs.allSatisfy { $0.phase == "saved" })
        let sequence = try String(contentsOf: base.appendingPathComponent("seen"), encoding: .utf8)
        precondition(sequence == "One space.png\nTwo.mp4\nTHREE.JPG\n")
        let restored = PhotoQueue(project:base)
        precondition(restored.jobs.map(\.id) == queue.jobs.map(\.id))
        precondition(restored.jobs.allSatisfy {$0.phase == "saved"})
        let stateFile = base.appendingPathComponent("state/send-queue.json")
        let permissions = try files.attributesOfItem(atPath:stateFile.path)[.posixPermissions] as? NSNumber
        precondition(permissions?.intValue == 0o600)
        var record = try JSONSerialization.jsonObject(with:Data(contentsOf:stateFile)) as! [String:Any]
        var rows = record["jobs"] as! [[String:Any]]
        rows[0]["phase"] = "sending"
        rows[1]["phase"] = "sending"
        rows[2]["phase"] = "saving"
        record["jobs"] = rows
        let journal = base.appendingPathComponent("state/outgoing")
        try files.createDirectory(at:journal,withIntermediateDirectories:true)
        try Data().write(to:journal.appendingPathComponent(queue.jobs[1].id+".published"))
        try JSONSerialization.data(withJSONObject:record).write(to:stateFile)
        let reopened = PhotoQueue(project:base)
        precondition(reopened.jobs.map(\.phase) == ["blocked","unknown","unknown"])
        reopened.send()
        precondition(reopened.active == nil)
        reopened.clear()
        precondition(reopened.jobs.count == 3)
        var meter = TransferMeter()
        meter.sample(50_000_000, now:1)
        meter.sample(52_000_000, now:2)
        precondition(meter.rate == 2_000_000)
        precondition(meter.summary(total:58_000_000,now:2).contains("0:03"))
        meter.sample(1, now:3)
        precondition(meter.rate == 0)
        try Data("bad JSON".utf8).write(to:stateFile)
        let damaged = PhotoQueue(project:base)
        precondition(!damaged.storageError.isEmpty)
        let untouched = try Data(contentsOf:stateFile)
        precondition(untouched == Data("bad JSON".utf8))
        print("PASS persistent queue, crash recovery, publication fence, corrupt state, throughput and ETA")
        print("PASS file URL providers, multi-drop order, filters, manual start, stop and resume, single delivery")
    }
}
