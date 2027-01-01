// Exercise the production inbox without requesting Photos permission.
import Foundation

@main struct TestInbox {
    static func main() async throws {
        let args = CommandLine.arguments
        let inbox = Inbox(root: URL(fileURLWithPath: args[1], isDirectory: true))
        try inbox.open()
        let background = args.last == "--background"
        if !background { try inbox.heartbeat() }
        var calls = 0
        let result = try await inbox.consume(backgroundOnly: background) { meta, file in
            calls += 1
            if args[2] == "deny" { throw Inbox.Problem.invalid }
            let expected = URL(fileURLWithPath: args[3])
            precondition(meta.name == expected.lastPathComponent)
            precondition(FileManager.default.contentsEqual(atPath: file.path, andPath: expected.path))
            precondition(meta.video == (args[2] == "video"))
        }
        let replay = try await inbox.consume(backgroundOnly: background) { _,_ in fatalError("duplicate save") }
        precondition(replay == nil)
        print(calls, result ?? "empty")
    }
}
