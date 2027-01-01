import Foundation
import CryptoKit

struct Inbox {
    struct Manifest: Codable {
        let id, name, ext, sha256: String
        let size: Int64
        var delivery: String? = nil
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

    // A claimed job is never replayed, even if the process exits during PhotoKit commit.
    func consume(backgroundOnly: Bool = false, save: (Manifest, URL) async throws -> Void) async throws -> String? {
        let files = FileManager.default
        let ids = try files.contentsOfDirectory(atPath: root.path).compactMap { entry -> String? in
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
                      !backgroundOnly || m.delivery == "background-v1",
                      let size = try? regularSize(payload), size == m.size else { continue }
                try files.createDirectory(at: work, withIntermediateDirectories: false)
                try files.moveItem(at: commit, to: work.appendingPathComponent("manifest.json"))
                try files.moveItem(at: payload, to: work.appendingPathComponent("media." + m.ext))
            }
            var status = "failed"
            var message = "Could not save. Check the file, Photos permission and free space."
            var source: URL?
            do {
                let (m, media) = try verify(work, id: id)
                source = media
                try await save(m, media)
                status = "saved"
                message = "Saved to Photos · " + m.name
            } catch { /* Fail closed. No automatic retry after a Photos transaction. */ }
            if !backgroundOnly && !Task.isCancelled { try? heartbeat() }
            try JSONEncoder().encode(Receipt(id: id, status: status, background: backgroundOnly)).write(to: reply, options: .atomic)
            // Remove only validated staging files, never recursively remove foreign contents.
            if let source {
                try? files.removeItem(at: source)
                try? files.removeItem(at: work.appendingPathComponent("manifest.json"))
                if (try? files.contentsOfDirectory(atPath: work.path)) == [] { try? files.removeItem(at: work) }
            }
            return message
        }
        return nil
    }
}
