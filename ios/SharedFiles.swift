import Foundation

enum SharedFiles {
    static let marker = ".takeport-v2"
    static let folder = URL.documentsDirectory.appendingPathComponent("Shared",isDirectory:true)
    enum Problem: Error { case invalid, full }

    static func child(_ url:URL, directory:Bool) -> Bool {
        guard url.isFileURL, let attrs = try? FileManager.default.attributesOfItem(atPath:url.path) else {return false}
        return attrs[.type] as? FileAttributeType == (directory ? .typeDirectory : .typeRegular)
    }
    static func valid(_ name:String) -> Bool {
        !name.isEmpty && !name.hasPrefix(".") && name.utf8.count <= 255 &&
        name.rangeOfCharacter(from:.controlCharacters.union(CharacterSet(charactersIn:"/:\\"))) == nil
    }
    static func prepare(_ root:URL = folder) throws {
        let fm = FileManager.default
        try fm.createDirectory(at:root,withIntermediateDirectories:true)
        guard child(root,directory:true) else {throw Problem.invalid}
        let flag = root.appendingPathComponent(marker)
        if !fm.fileExists(atPath:flag.path) {
            try Data("TakePort 2".utf8).write(to:flag,options:.withoutOverwriting)
        }
        guard linked(root) else { throw Problem.invalid }
    }
    static func linked(_ root:URL) -> Bool {
        let flag = root.appendingPathComponent(marker)
        return root.lastPathComponent == "Shared" && child(root,directory:true)
            && child(flag,directory:false) && (try? flag.resourceValues(forKeys:[.fileSizeKey]).fileSize) == 10
            && (try? Data(contentsOf:flag)) == Data("TakePort 2".utf8)
    }
    static func list(_ root:URL = folder) throws -> [URL] {
        guard linked(root) else { throw Problem.invalid }
        return try FileManager.default.contentsOfDirectory(at:root,includingPropertiesForKeys:[.contentModificationDateKey],options:[.skipsHiddenFiles])
            .filter {valid($0.lastPathComponent) && child($0,directory:false)}
            .sorted { $0.lastPathComponent.localizedStandardCompare($1.lastPathComponent) == .orderedAscending }
    }
    static func copy(_ source:URL, name:String, to root:URL) throws -> URL {
        guard linked(root), valid(name), child(source,directory:false) else {throw Problem.invalid}
        let fm = FileManager.default
        let part = root.appendingPathComponent(".takeport-"+UUID().uuidString)
        defer { try? fm.removeItem(at:part) }
        let keys:Set<URLResourceKey> = [.fileSizeKey,.contentModificationDateKey]
        let before = try source.resourceValues(forKeys:keys)
        try fm.copyItem(at:source,to:part)
        let after = try URL(fileURLWithPath:source.path).resourceValues(forKeys:keys)
        guard before.fileSize == after.fileSize, before.contentModificationDate == after.contentModificationDate,
              try part.resourceValues(forKeys:keys).fileSize == before.fileSize else {throw Problem.invalid}
        let ext = (name as NSString).pathExtension
        let stem = (name as NSString).deletingPathExtension
        for n in 0..<10000 {
            let item = n == 0 ? name : "\(stem) (\(n))" + (ext.isEmpty ? "" : "."+ext)
            guard valid(item) else {throw Problem.invalid}
            let output = root.appendingPathComponent(item)
            do { try fm.moveItem(at:part,to:output); return output }
            catch CocoaError.fileWriteFileExists { continue }
        }
        throw Problem.full
    }
}

import CryptoKit

extension SharedFiles {
    private struct Publication: Codable {
        let id:String
        var name:String
        let size:Int64
        let sha256:String
    }

    private static let publishing = NSLock()

    private static func matches(_ url:URL, _ request:Publication) throws -> Bool {
        guard child(url,directory:false),
              let size=try url.resourceValues(forKeys:[.fileSizeKey]).fileSize, size == request.size else {return false}
        let input = try FileHandle(forReadingFrom:url)
        defer {try? input.close()}
        var hash = SHA256()
        while let chunk = try input.read(upToCount:2*1024*1024), !chunk.isEmpty {
            hash.update(data:chunk)
        }
        return hash.finalize().map {String(format:"%02x",$0)}.joined() == request.sha256
    }

    // Only the containing app publishes Mac uploads. Files may independently
    // create a conflicting name between the directory scan and the final move.
    private static func publish(_ url:URL, in root:URL) throws {
        let basename=url.deletingPathExtension().lastPathComponent
        let id=String(basename.dropFirst(4))
        guard UUID(uuidString:id)?.uuidString == id, basename == ".tp-"+id,
              child(url,directory:false),
              (try url.resourceValues(forKeys:[.fileSizeKey]).fileSize ?? Int.max) <= 4096 else {return}
        var request=try JSONDecoder().decode(Publication.self,from:Data(contentsOf:url))
        guard request.id == id, valid(request.name), request.size >= 0, request.sha256.count == 64 else {return}
        let stage=root.appendingPathComponent(basename+".partial")
        let receipt=root.appendingPathComponent(basename+".receipt")
        let fm=FileManager.default
        let present=child(stage,directory:false)
        if present, try !matches(stage,request) {throw Problem.invalid}
        let ext=(request.name as NSString).pathExtension
        let stem=(request.name as NSString).deletingPathExtension
        for n in 0..<10000 {
            let suffix=n == 0 ? "" : " (\(n))" + (ext.isEmpty ? "" : "."+ext)
            var name=n == 0 ? request.name : stem
            while !name.isEmpty && name.utf8.count+suffix.utf8.count>255 {name.removeLast()}
            name+=suffix
            guard valid(name) else {throw Problem.invalid}
            let output=root.appendingPathComponent(name)
            if try matches(output,request) {
                if present {try fm.removeItem(at:stage)}
            } else if present {
                guard renamex_np(stage.path,output.path,UInt32(RENAME_EXCL)) == 0 else {
                    if errno == EEXIST {continue}
                    throw Problem.invalid
                }
            } else {
                // A previous launch may have moved the file before writing its receipt.
                if !fm.fileExists(atPath:output.path) {return}
                continue
            }
            request.name=name
            try JSONEncoder().encode(request).write(to:receipt,options:.atomic)
            try fm.removeItem(at:url)
            return
        }
        throw Problem.full
    }

    @discardableResult static func publishPending(_ root:URL = folder) -> Bool {
        guard publishing.try() else {return false}
        defer {publishing.unlock()}
        guard linked(root), let files=try? FileManager.default.contentsOfDirectory(at:root,includingPropertiesForKeys:nil) else {return false}
        var changed=false
        for file in files where file.lastPathComponent.hasPrefix(".tp-") && file.pathExtension=="publish" {
            do {try publish(file,in:root); changed = true} catch {continue}
        }
        return changed
    }
}
