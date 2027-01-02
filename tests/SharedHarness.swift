import Foundation

@main struct SharedHarness {
    static func main() throws {
        let root = URL(fileURLWithPath:CommandLine.arguments[1],isDirectory:true)
        try SharedFiles.prepare(root)
        if CommandLine.arguments.count == 3 {
            let item=URL(fileURLWithPath:CommandLine.arguments[2])
            _ = try SharedFiles.copy(item,name:item.lastPathComponent,to:root)
        } else {
            SharedFiles.publishPending(root)
        }
        let names=try SharedFiles.list(root).map(\.lastPathComponent)
        FileHandle.standardOutput.write(try JSONEncoder().encode(names))
    }
}
