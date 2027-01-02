// Run against an isolated project with simulated Network transport only.
import AppKit

let base = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
func bytes(_ n: Int64) -> String { String(n) }

@main struct PipelineHarness {
    @MainActor static func main() async throws {
        let queue = PhotoQueue(project: base)
        let names = Array(CommandLine.arguments.dropFirst(2))
        let inputs = names.map { NSItemProvider(object: base.appendingPathComponent($0) as NSURL) }
        guard queue.accept(inputs) else { throw CocoaError(.fileReadUnknown) }
        for _ in 0..<500 where queue.jobs.isEmpty { try await Task.sleep(for: .milliseconds(10)) }
        guard queue.jobs.count == names.count, queue.skipped == 0 else { throw CocoaError(.fileReadCorruptFile) }
        queue.send()
        for _ in 0..<3000 where queue.active != nil { try await Task.sleep(for: .milliseconds(20)) }
        print(queue.jobs.map { $0.phase }.joined(separator: ","))
        if ProcessInfo.processInfo.environment["TAKEPORT_TEST_SEND_AGAIN"] == "1",
           let duplicate = queue.jobs.first(where: { $0.phase == "duplicate" }) {
            queue.sendAgain(duplicate.id)
            for _ in 0..<3000 where queue.active != nil { try await Task.sleep(for: .milliseconds(20)) }
            print(queue.jobs.map { $0.phase }.joined(separator: ","))
        }
        if let uncertain = queue.jobs.first(where: { $0.phase == "unknown" }) {
            queue.send(check: uncertain.id)
            for _ in 0..<500 where queue.active != nil { try await Task.sleep(for: .milliseconds(20)) }
            print(queue.jobs.map { $0.phase }.joined(separator: ","))
            queue.send()
            for _ in 0..<1000 where queue.active != nil { try await Task.sleep(for: .milliseconds(20)) }
            print(queue.jobs.map { $0.phase }.joined(separator: ","))
        }
    }
}
