import Foundation

@main struct EditHarness {
    @MainActor static func wait(_ desk:EditDesk) async throws {
        for _ in 0..<1500 {
            if !desk.busy { return }
            try await Task.sleep(for:.milliseconds(20))
        }
        fatalError("Export timeout")
    }

    @MainActor static func main() async throws {
        let project=URL(fileURLWithPath:CommandLine.arguments[1])
        let id=String(repeating:"a",count:64)
        let location=project.appendingPathComponent("state/clip-reviews.json")
        let model=ReviewStore(location:location)
        precondition(model[id].favorite && model[id].markers == [500,1250])
        model.apply(.name(1250,"  Intro & beat  "),to:[id])
        model.apply(.setIn(1000),to:[id])
        model.apply(.setOut(800),to:[id])
        precondition(model[id].outMS==nil)
        model.apply(.setOut(2000),to:[id])
        model.apply(.setIn(2100),to:[id])
        let original=ReviewStore(location:location)
        precondition(original[id].rangeText=="0:01.000 – 0:02.000")
        precondition(original[id].label(1250)=="Intro & beat")
        let desk=EditDesk(project:project)
        precondition(!desk.automatic && !desk.busy)
        desk.start(ids:[id],mode:"project",title:"Native",proxies:true)
        try await wait(desk)
        precondition(!desk.failed && desk.fraction==1 && desk.output?.lastPathComponent=="Native",desk.message)
        model.apply(.resetTrim,to:[id])
        model.apply(.remove(1250),to:[id])
        precondition(model[id].labels==nil && !model[id].trimmed && model[id].markers==[500])
        desk.enable(true)
        desk.next([(id,0)])
        precondition(!desk.busy && desk.automatic)
        let imported=Date().timeIntervalSince1970+1
        desk.next([(id,imported)])
        try await wait(desk)
        precondition(!desk.failed && desk.output?.lastPathComponent=="Auto Proxy",desk.message)
        let again=EditDesk(project:project)
        again.next([(id,imported)])
        precondition(again.automatic && !again.busy)
        again.enable(false)
        precondition(!EditDesk(project:project).automatic)
        again.start(ids:[String(repeating:"b",count:64)],mode:"project",title:"Absent",proxies:false)
        try await wait(again)
        precondition(again.failed && again.output==nil)
        print("PASS native edits, label persistence, range checks, automatic proxies and missing media")
    }
}
