import Foundation

struct ClipFacts {
    let duration: Double
    let size, fps, codec, bitrate, color: String

    var summary: String { [size, fps, codec, color].filter { !$0.isEmpty }.joined(separator:" · ") }
    var details: String { [summary, bitrate].filter { !$0.isEmpty }.joined(separator:" · ") }

    static func parse(_ data: Data) -> ClipFacts? {
        guard let json = try? JSONSerialization.jsonObject(with:data) as? [String:Any],
              let stream = (json["streams"] as? [[String:Any]])?.first,
              let width = stream["width"] as? Int, let height = stream["height"] as? Int,
              width > 0, height > 0 else { return nil }
        let format = json["format"] as? [String:Any] ?? [:]
        func number(_ value: Any?) -> Double? {
            guard let value, let result = Double(String(describing:value)),
                  result.isFinite, result > 0 else { return nil }
            return result
        }
        let duration = number(stream["duration"]) ?? number(format["duration"]) ?? 0
        let bits = number(stream["bit_rate"]) ?? number(format["bit_rate"])
        let bitrate = bits.map { String(format:"%.1f Mb/s",$0 / 1e6) } ?? ""
        var fps = ""
        for key in ["avg_frame_rate","r_frame_rate"] {
            guard let raw = stream[key] as? String else { continue }
            let parts = raw.split(separator:"/",omittingEmptySubsequences:false)
            guard parts.count <= 2 else { continue }
            guard let first = parts.first, let top = number(first) else { continue }
            let bottom = parts.count == 1 ? 1 : number(parts.last) ?? 0
            guard bottom > 0 else { continue }
            let rate = top / bottom
            if !rate.isFinite || rate > 10000 { continue }
            fps = String(format:rate.rounded() == rate ? "%.0f fps" : "%.2f fps",rate)
            break
        }
        let rotation = (stream["side_data_list"] as? [[String:Any]])?.compactMap { $0["rotation"] as? Int }.first ?? 0
        let size = rotation % 180 == 0 ? "\(width)×\(height)" : "\(height)×\(width)"
        let name = (stream["codec_name"] as? String ?? "").lowercased()
        let codec = ["h264":"H.264","hevc":"HEVC","prores":"ProRes","av1":"AV1","vp9":"VP9","mpeg4":"MPEG-4"][name] ?? name.uppercased()
        let transfer = stream["color_transfer"] as? String ?? ""
        let tags = [stream,format].compactMap { $0["tags"] as? [String:String] }
        let explicitLog = tags.contains { group in
            group.contains { key, value in
                let field = key.lowercased()
                return (field.contains("transfer") || field.contains("gamma") || field.contains("logprofile"))
                    && ["apple log","apple log 2","applelog","applelog2","log","s-log3","v-log","c-log"].contains(value.lowercased())
            }
        }
        let color: String
        switch transfer {
        case "smpte2084": color = "HDR · PQ"
        case "arib-std-b67": color = "HDR · HLG"
        case "log100","log316": color = "Log"
        default: color = explicitLog ? "Log" : ""
        }
        return ClipFacts(duration:duration,size:size,fps:fps,codec:codec,bitrate:bitrate,color:color)
    }
}

struct MediaSource: Equatable {
    let url: URL
    let identity: String
    let expected: Int64
    var unchanged: Bool { MediaSource(url,expected:expected)?.identity == identity }
    init?(_ url: URL?, expected: Int64) {
        guard let url, url.isFileURL, expected > 0,
              let info = try? FileManager.default.attributesOfItem(atPath:url.path),
              info[.type] as? FileAttributeType == .typeRegular,
              (info[.size] as? NSNumber)?.int64Value == expected,
              let inode = info[.systemFileNumber] as? NSNumber,
              let modified = info[.modificationDate] as? Date else { return nil }
        self.url = url
        self.expected = expected
        identity = "\(url.path)|\(inode)|\(expected)|\(modified.timeIntervalSince1970)"
    }
}

struct ReviewPoster {
    let facts: ClipFacts?
    let jpeg: Data?
}

// Serialize media work off the UI thread. Only requested hover frames are decoded.
// Both caches are memory-only and keyed to the exact local file revision.
final class ReviewMedia: @unchecked Sendable {
    static let shared = ReviewMedia()
    private final class PosterBox: NSObject {
        let poster: ReviewPoster
        init(_ value: ReviewPoster) { poster = value }
    }
    private let queue: OperationQueue = {
        let q = OperationQueue()
        q.name = "TakePort.review.frames"
        q.maxConcurrentOperationCount = 1
        q.qualityOfService = .utility
        return q
    }()

    // Drop obsolete work as the user scrolls. A visible hover takes precedence
    // over pending posters. Every scheduled operation resumes its continuation.
    private func decode<T: Sendable>(fallback:T, hover:Bool = false,
                                      work:@escaping @Sendable () -> T) async -> T {
        let cancelled = Progress(totalUnitCount:1)
        return await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                let operation = BlockOperation {
                    continuation.resume(returning:cancelled.isCancelled ? fallback : work())
                }
                operation.queuePriority = hover ? .veryHigh : .normal
                queue.addOperation(operation)
            }
        } onCancel: { cancelled.cancel() }
    }
    private let posters = NSCache<NSString,PosterBox>()
    private let frames = NSCache<NSString,NSData>()
    private init() {
        posters.countLimit = 200
        posters.totalCostLimit = 12 * 1024 * 1024
        frames.countLimit = 120
        frames.totalCostLimit = 8 * 1024 * 1024
    }

    private func run(_ tool:String, _ args:[String]) -> Data? {
        let task = Process(), pipe = Pipe()
        guard let bin = ["/opt/homebrew/bin/","/usr/local/bin/","/opt/local/bin/"]
                .map({$0+tool}).first(where:FileManager.default.isExecutableFile(atPath:)) else { return nil }
        task.executableURL = URL(fileURLWithPath:bin)
        task.arguments = ["-v","error","-protocol_whitelist","file"] + args
        task.standardInput = FileHandle.nullDevice
        task.standardOutput = pipe
        task.standardError = FileHandle.nullDevice
        do { try task.run() } catch { return nil }
        let timeout = DispatchWorkItem { [weak task] in
            if let task, task.isRunning { task.terminate() }
        }
        DispatchQueue.global().asyncAfter(deadline:.now()+12,execute:timeout)
        defer { timeout.cancel() }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        return task.terminationStatus == 0 && !data.isEmpty ? data : nil
    }

    private func extract(_ source:MediaSource, _ seconds:Double) -> Data? {
        run("ffmpeg",["-nostdin","-threads","2","-ss",String(seconds),"-i",source.url.path,
             "-map","0:v:0","-frames:v","1","-vf","scale=480:270:force_original_aspect_ratio=decrease",
             "-c:v","mjpeg","-q:v","4","-threads","1","-f","image2pipe","pipe:1"])
    }

    func poster(_ source:MediaSource) async -> ReviewPoster {
        let key = source.identity
        let empty = ReviewPoster(facts:nil,jpeg:nil)
        return await decode(fallback:empty) { [self] in
            guard source.unchanged else { return empty }
            if let hit = posters.object(forKey:key as NSString) { return hit.poster }
            let fields = "stream=width,height,duration,codec_name,bit_rate,avg_frame_rate,r_frame_rate,color_transfer:stream_side_data=rotation:stream_tags=gamma,transfer_function,com.apple.quicktime.logprofile,com.apple.quicktime.transfer-function:format=duration,bit_rate:format_tags=gamma,transfer_function,com.apple.quicktime.logprofile,com.apple.quicktime.transfer-function"
            let raw = run("ffprobe",["-select_streams","v:0","-show_entries",fields,"-of","json",source.url.path])
            let facts = raw.flatMap(ClipFacts.parse)
            let time = min((facts?.duration ?? 0) * 0.18, 3)
            let poster = ReviewPoster(facts:facts, jpeg:extract(source,time) ?? (time > 0 ? extract(source,0) : nil))
            guard source.unchanged else { return empty }
            posters.setObject(PosterBox(poster),forKey:key as NSString,cost:poster.jpeg?.count ?? 1)
            return poster
        }
    }

    func frame(_ source:MediaSource, duration:Double, index:Int) async -> Data? {
        guard (0..<10).contains(index), duration.isFinite, duration > 0 else { return nil }
        let key = (source.identity + "#\(index)")
        return await decode(fallback:nil,hover:true) { [self] in
            guard source.unchanged else { return nil }
            if let data = frames.object(forKey:key as NSString) { return data as Data }
            let frame = extract(source,duration * (Double(index)+0.5) / 10)
            guard source.unchanged else { return nil }
            if let frame { frames.setObject(frame as NSData,forKey:key as NSString,cost:frame.count) }
            return frame
        }
    }
}
