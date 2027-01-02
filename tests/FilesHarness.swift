import AppKit

let base=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
func bytes(_ n:Int64)->String {String(n)}
func stamp(_ t:Double)->String {String(t)}

@main struct FilesHarness {
    @MainActor static func wait(_ queue:FileQueue) async throws {
        for _ in 0..<500 {
            if queue.active==nil {return}
            try await Task.sleep(for:.milliseconds(20))
        }
        fatalError("Queue did not settle")
    }
    @MainActor static func main() async throws {
        let fm=FileManager.default
        try fm.createDirectory(at:base.appendingPathComponent(".venv/bin"),withIntermediateDirectories:true)
        defer {try? fm.removeItem(at:base)}
        try fm.createSymbolicLink(at:base.appendingPathComponent(".venv/bin/python"),
                                  withDestinationURL:URL(fileURLWithPath:CommandLine.arguments[1]))
        let config=base.appendingPathComponent("device.json")
        let helper="""
        import json,sys,pathlib
        job=json.loads(sys.stdin.readline())
        assert len(job['destination'])==64
        if job['action']=='list':
            print(json.dumps(dict(phase='list',items=[dict(name='from.zip',size=2,modified=1)])))
        else:
            assert job['action'] in ('send','get')
            print(json.dumps(dict(phase='progress',done=1)))
            print(json.dumps(dict(phase='complete',location=job['name'],done=job['size'])))
        """
        try Data(helper.utf8).write(to:base.appendingPathComponent("shared_files.py"))
        let docs=["A.pdf","B.mp3"].map{base.appendingPathComponent($0)}
        for url in docs { try Data("test".utf8).write(to:url) }
        let unconfigured=FileQueue(project:base)
        unconfigured.add(docs)
        unconfigured.receive([SharedItem(name:"from.zip",size:2,modified:1)])
        guard unconfigured.jobs.isEmpty, !unconfigured.error.isEmpty,
              !fm.fileExists(atPath:base.appendingPathComponent("state/files-queue.json").path) else {
            print("FAIL Files saved jobs without a configured phone")
            exit(1)
        }
        try Data(#"{"serial":"fixture"}"#.utf8).write(to:config)
        let alias=base.appendingPathComponent("link")
        try fm.createSymbolicLink(at:alias,withDestinationURL:docs[0])
        let service=FinderService()
        let board=NSPasteboard.withUniqueName()
        defer {board.releaseGlobally()}
        var error:NSString?
        service.sendViaTakePort(board,userData:nil,error:&error)
        precondition(error != nil)
        error=nil
        precondition(board.writeObjects(docs as [NSURL]))
        service.sendViaTakePort(board,userData:nil,error:&error)
        let q=FileQueue(project:base)
        service.receive={q.add($0)}
        precondition(error==nil && q.jobs.map(\.name)==["A.pdf","B.mp3"])
        precondition(service.responds(to:NSSelectorFromString("sendViaTakePort:userData:error:")))
        board.clearContents()
        let legacy=NSPasteboard.PasteboardType("NSFilenamesPboardType")
        board.declareTypes([legacy],owner:nil)
        precondition(board.setPropertyList(docs.map(\.path),forType:legacy))
        var fallback:[URL]=[]
        service.receive={fallback=$0}
        service.sendViaTakePort(board,userData:nil,error:&error)
        precondition(error==nil && fallback.map(\.path)==docs.map(\.path))
        q.add(docs+[alias,base])
        precondition(q.pending.count==2 && q.active==nil)
        let queue=FileQueue(project:base)
        queue.refresh()
        try await wait(queue)
        precondition(queue.items.count==1 && queue.pending.count==2)
        queue.receive(queue.items+queue.items)
        precondition(queue.jobs.count==3)
        let hold=base.appendingPathComponent("state/transfer-hold")
        try Data().write(to:hold)
        queue.start()
        precondition(queue.active==nil)
        try fm.removeItem(at:hold)
        queue.start()
        try await wait(queue)
        precondition(queue.pending.isEmpty && queue.jobs.allSatisfy{$0.done==$0.size})
        let restored=FileQueue(project:base)
        precondition(restored.jobs.count==3 && restored.pending.isEmpty)
        let incomplete=helper.replacingOccurrences(of:"done=job['size']",with:"done=0")
        try Data(incomplete.utf8).write(to:base.appendingPathComponent("shared_files.py"))
        restored.add([docs[0]])
        restored.start()
        try await wait(restored)
        precondition(restored.jobs.last?.phase=="blocked")
        restored.remove(restored.jobs.last!.id)
        try Data(#"{"serial":"different"}"#.utf8).write(to:config)
        let changed=FileQueue(project:base)
        precondition(!changed.error.isEmpty && changed.jobs.isEmpty)
        let stored=base.appendingPathComponent("state/files-queue.json")
        let prior=try Data(contentsOf:stored)
        restored.add(docs)
        restored.receive(queue.items)
        restored.remove(restored.jobs[0].id)
        restored.clear()
        let after=try Data(contentsOf:stored)
        precondition(restored.jobs.count==3 && !restored.error.isEmpty && prior==after)
        print("PASS Files queue, Finder handoff, manual batch, refresh, persistence, device boundaries")
    }
}
