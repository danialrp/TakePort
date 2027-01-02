import Foundation

let base = URL(fileURLWithPath:CommandLine.arguments[1],isDirectory:true)
func bytes(_ value:Int64) -> String {String(value)}

@main struct TestHealth {
    @MainActor static func main() async throws {
        let fm = FileManager.default
        let source = base.appendingPathComponent("health.py")
        try fm.createDirectory(at:base.appendingPathComponent(".venv/bin"),withIntermediateDirectories:true)
        try fm.createSymbolicLink(at:base.appendingPathComponent(".venv/bin/python"),withDestinationURL:URL(fileURLWithPath:CommandLine.arguments[2]))
        try """
        import os,json,pathlib
        assert os.getcwd() == str(pathlib.Path(__file__).resolve().parent)
        print(json.dumps(dict(rows=[dict(title='Test',ok=True,detail='Ready')],jobs=[],expires=100,renewal='Current')))
        """.write(to:source,atomically:true,encoding:.utf8)
        let diagnostics = Diagnostics()
        let queue = PhotoQueue(project:base)
        diagnostics.run(queue:queue)
        for _ in 0..<600 where !diagnostics.busy.isEmpty {try await Task.sleep(for:.milliseconds(10))}
        precondition(diagnostics.report?.rows?.first?.ok == true && diagnostics.report?.expires == 100)
        precondition(diagnostics.message.isEmpty)
        print("PASS native diagnostics from a different working directory")
    }
}
