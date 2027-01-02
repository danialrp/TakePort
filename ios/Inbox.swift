import Foundation
import CryptoKit

struct Inbox {
    struct Manifest: Codable {
        let id, name, ext, sha256: String
        let size: Int64
        var delivery: String? = nil
        var block: Int64? = nil
        var video: Bool { ["mp4","mov","m4v"].contains(ext) }
    }
    struct Receipt: Codable {
        let id, status: String
        let background: Bool
    }
    enum Problem: Error { case invalid }
    let root: URL

    func open() throws {
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        #if os(iOS)
        var dir = root
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try dir.setResourceValues(values)
        #endif
        guard try root.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink == false else {
            throw Problem.invalid
        }
    }

    func heartbeat() throws {
        let data = try JSONSerialization.data(withJSONObject: ["version": 1, "direct": true, "time": Date().timeIntervalSince1970])
        try data.write(to: root.appendingPathComponent("receiver.json"), options: .atomic)
    }

    func close() {
        try? FileManager.default.removeItem(at: root.appendingPathComponent("receiver.json"))
    }

    private func regularSize(_ url: URL) throws -> Int64 {
        let attr = try FileManager.default.attributesOfItem(atPath: url.path)
        guard attr[.type] as? FileAttributeType == .typeRegular,
              let n = attr[.size] as? NSNumber, n.int64Value > 0 else { throw Problem.invalid }
        return n.int64Value
    }

    private func manifest(_ meta: URL, id: String) throws -> Manifest {
        guard try regularSize(meta) <= 4096 else { throw Problem.invalid }
        let m = try JSONDecoder().decode(Manifest.self, from: Data(contentsOf: meta))
        guard m.id == id, m.video || ["jpg","jpeg","png","heic","heif","gif"].contains(m.ext),
              !m.name.hasPrefix("."), !m.name.contains(where: { "/\\:".contains($0) || $0.isNewline }),
              (m.name as NSString).pathExtension.lowercased() == m.ext else { throw Problem.invalid }
        return m
    }

    private func verify(_ dir: URL, id: String) throws -> (Manifest, URL) {
        let m = try manifest(dir.appendingPathComponent("manifest.json"), id: id)
        let media = dir.appendingPathComponent("media." + m.ext)
        guard try regularSize(media) == m.size else { throw Problem.invalid }
        let f = try FileHandle(forReadingFrom: media)
        defer { try? f.close() }
        var hash = SHA256()
        while let data = try f.read(upToCount: 2 * 1024 * 1024), !data.isEmpty {
            hash.update(data: data)
        }
        guard hash.finalize().map({ String(format:"%02x",$0) }).joined() == m.sha256 else {
            throw Problem.invalid
        }
        return (m, media)
    }

    // Segment names bind the transfer, source digest, offset and write attempt.
    // An interrupted copy never has to be overwritten in place.
    private func chunks(_ id: String) throws -> [URL] {
        let pattern = "^" + id + #"[.][0-9a-f]{64}[.][0-9]{8}[.][0-9a-f]{12}[.]tpchunk$"#
        let re = try NSRegularExpression(pattern: pattern)
        return try FileManager.default.contentsOfDirectory(atPath: root.path).compactMap { name in
            let range = NSRange(name.startIndex..., in: name)
            guard re.firstMatch(in: name, range: range)?.range == range else { return nil }
            return root.appendingPathComponent(name)
        }
    }

    private func selected(_ m: Manifest, block: Int64) throws -> [URL] {
        guard (1...64*1024*1024).contains(block), m.size > 0,
              (m.size - 1) / block < 100000 else { throw Problem.invalid }
        let prefix = m.id + "." + m.sha256 + "."
        var parts = [Int64: URL]()
        for file in try chunks(m.id).sorted(by: { $0.path < $1.path }) {
            let name = file.lastPathComponent
            guard name.hasPrefix(prefix), let index = Int64(name.dropFirst(prefix.count).prefix(8)),
                  index <= (m.size - 1) / block,
                  let bytes = try? regularSize(file), bytes == min(block, m.size - index * block)
            else { continue }
            parts[index] = file
        }
        guard parts.count == Int((m.size - 1) / block + 1) else { throw Problem.invalid }
        return parts.keys.sorted().compactMap { parts[$0] }
    }

    private func assemble(_ m: Manifest, from parts: [URL], to destination: URL) throws {
        let files = FileManager.default
        guard !files.fileExists(atPath: destination.path),
              files.createFile(atPath: destination.path, contents: nil) else { throw Problem.invalid }
        let out = try FileHandle(forWritingTo: destination)
        defer { try? out.close() }
        var hash = SHA256()
        var written: Int64 = 0
        for part in parts {
            let input = try FileHandle(forReadingFrom: part)
            defer { try? input.close() }
            while let data = try input.read(upToCount: 2 * 1024 * 1024), !data.isEmpty {
                written += Int64(data.count)
                guard written <= m.size else { throw Problem.invalid }
                hash.update(data: data)
                try out.write(contentsOf: data)
            }
        }
        try out.synchronize()
        guard written == m.size, hash.finalize().map({String(format:"%02x",$0)}).joined() == m.sha256
        else { throw Problem.invalid }
    }

    private func isFile(_ url: URL) -> Bool {
        (try? FileManager.default.attributesOfItem(atPath: url.path)[.type] as? FileAttributeType) == .typeRegular
    }

    // Only a user-confirmed, unpublished upload can be discarded. Never remove
    // a receipt, Photos asset, working claim, unknown item or a directory tree.
    private func discard(_ id: String) throws -> String {
        let files = FileManager.default
        let request = root.appendingPathComponent(id + ".discard")
        guard try regularSize(request) <= 1024,
              let value = try JSONSerialization.jsonObject(with: Data(contentsOf: request)) as? [String:String],
              value["id"] == id, value["action"] == "discard-staging" else { throw Problem.invalid }
        let names = Set(try files.contentsOfDirectory(atPath: root.path))
        guard ![".working",".ready",".commit",".json"].contains(where: {names.contains(id + $0)}) else {
            throw Problem.invalid
        }
        var targets = try chunks(id)
        if names.contains(id + ".payload") { targets.append(root.appendingPathComponent(id + ".payload")) }
        let dir = root.appendingPathComponent(id + ".part")
        let hasDir = names.contains(id + ".part")
        if hasDir {
            guard try files.attributesOfItem(atPath: dir.path)[.type] as? FileAttributeType == .typeDirectory
            else { throw Problem.invalid }
            for name in try files.contentsOfDirectory(atPath: dir.path) {
                guard name == "manifest.json" || ["jpg","jpeg","png","heic","heif","gif","mov","mp4","m4v"]
                    .contains(where: {name == "media." + $0}) else { throw Problem.invalid }
                targets.append(dir.appendingPathComponent(name))
            }
        }
        guard targets.allSatisfy(isFile) else { throw Problem.invalid }
        for url in targets { try files.removeItem(at: url) }
        if hasDir && (try? files.contentsOfDirectory(atPath: dir.path)) == [] { try files.removeItem(at: dir) }
        try files.removeItem(at: request)
        return "Incomplete transfer discarded."
    }

    // A claimed job is never replayed, even if the process exits during PhotoKit commit.
    func consume(backgroundOnly: Bool = false, save: (Manifest, URL) async throws -> Void) async throws -> String? {
        let files = FileManager.default
        let entries = try files.contentsOfDirectory(atPath: root.path)
        for name in entries where name.hasSuffix(".discard") {
            if let id = UUID(uuidString: String(name.prefix(36)))?.uuidString, name == id + ".discard",
               let message = try? discard(id) { return message }
        }
        let ids = entries.compactMap { entry -> String? in
            let suffix = entry.hasSuffix(".ready") ? ".ready" : ".commit"
            guard let id = UUID(uuidString: String(entry.dropLast(suffix.count))),
                  entry == id.uuidString + suffix else { return nil }
            return id.uuidString
        }
        for id in ids.sorted() {
            let ready = root.appendingPathComponent(id + ".ready")
            let work = root.appendingPathComponent(id + ".working")
            let reply = root.appendingPathComponent(id + ".json")
            guard !files.fileExists(atPath: reply.path), !files.fileExists(atPath: work.path) else { continue }
            var segmented: (Manifest, [URL])?
            if files.fileExists(atPath: ready.path) {
                guard !backgroundOnly else { continue }
                guard try files.attributesOfItem(atPath: ready.path)[.type] as? FileAttributeType == .typeDirectory
                else { continue }
                try files.moveItem(at: ready, to: work)
            } else {
                // CoreDevice copies single files. Only a complete, validated manifest
                // published after the payload makes an upload eligible for a claim.
                let commit = root.appendingPathComponent(id + ".commit")
                let payload = root.appendingPathComponent(id + ".payload")
                guard let m = try? manifest(commit, id: id),
                      !backgroundOnly || m.delivery == "background-v1" else { continue }
                if let block = m.block {
                    guard let parts = try? selected(m, block: block) else { continue }
                    segmented = (m, parts)
                } else {
                    guard let size = try? regularSize(payload), size == m.size else { continue }
                }
                try files.createDirectory(at: work, withIntermediateDirectories: false)
                try files.moveItem(at: commit, to: work.appendingPathComponent("manifest.json"))
                if segmented == nil {
                    try files.moveItem(at: payload, to: work.appendingPathComponent("media." + m.ext))
                }
            }
            var status = "failed"
            var message = "Could not save. Check the file, Photos permission and free space."
            var source: URL?
            do {
                let m: Manifest, media: URL
                if let (meta, parts) = segmented {
                    m = meta
                    media = work.appendingPathComponent("media." + m.ext)
                    try assemble(m, from: parts, to: media)
                } else {
                    (m, media) = try verify(work, id: id)
                }
                source = media
                try await save(m, media)
                status = "saved"
                message = "Saved to Photos · " + m.name
            } catch { /* Fail closed. No automatic retry after a Photos transaction. */ }
            if !backgroundOnly && !Task.isCancelled { try? heartbeat() }
            try JSONEncoder().encode(Receipt(id: id, status: status, background: backgroundOnly)).write(to: reply, options: .atomic)
            // Remove only validated staging files, never recursively remove foreign contents.
            if let (m, _) = segmented {
                let staged = work.appendingPathComponent("media." + m.ext)
                if isFile(staged) { source = staged }
                for part in (try? chunks(id)) ?? [] where isFile(part) { try? files.removeItem(at: part) }
            }
            if source != nil || segmented != nil {
                if let source { try? files.removeItem(at: source) }
                try? files.removeItem(at: work.appendingPathComponent("manifest.json"))
                if (try? files.contentsOfDirectory(atPath: work.path)) == [] { try? files.removeItem(at: work) }
            }
            return message
        }
        return nil
    }
}
