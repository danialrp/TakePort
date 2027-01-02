import AppKit
import Foundation

@main struct ReviewHarness {
    @MainActor static func main() async throws {
        let root = URL(fileURLWithPath:CommandLine.arguments[1],isDirectory:true)
        if CommandLine.arguments.dropFirst(2).first == "--batch" {
            let ids = Array(CommandLine.arguments.dropFirst(3))
            let batch = ReviewImports.eligible(ids,catalog:Set(ids),saved:[],queued:[],rejected:[],online:true)
            let result = ReviewImports.enqueue(batch,in:root)
            precondition(result.added == 2 && result.failed == 0)
            return
        }
        let url = root.appendingPathComponent("clip-reviews.json")
        let ids = (0..<32).map { String(format:"%064x",$0) }
        let a = ids[0], b = ids[1], c = ids[2]
        let store = ReviewStore(location:url)
        precondition(store.grid && store.values.isEmpty)
        store.setGrid(false)
        store.apply(.favorite,to:[a,b])
        store.apply(.reject,to:[a])
        store.apply(.rate(5),to:[a,b])
        store.apply(.rate(6),to:[b])
        store.apply(.mark(5.555),to:[b])
        store.apply(.mark(3.21),to:[b])
        store.apply(.mark(3.22),to:[b])
        store.apply(.mark(-1),to:[b])
        store.apply(.mark(.nan),to:[b])
        store.apply(.mark(4),to:[a,b])
        store.apply(.favorite,to:["../invalid",c])
        let reloaded = ReviewStore(location:url)
        precondition(!reloaded.grid && reloaded.values == store.values)
        precondition(reloaded[b].markers == [3210,5555] && reloaded[b].stars == 5)
        precondition(reloaded[a].rejected && !reloaded[a].favorite && reloaded[c] == ClipReview())
        precondition(ReviewFilter.favorites.matches(store[b]) && !ReviewFilter.keepers.matches(store[a]))
        precondition(ReviewFilter.rejected.matches(store[a]) && ReviewFilter.marked.matches(store[b]))
        precondition(ReviewFilter.rated.matches(store[a]) && ReviewFilter.all.matches(store[c]))
        precondition(reviewTime(3661.234,precise:true) == "1:01:01.234")
        precondition(reviewTime(59.9998,precise:true) == "1:00.000")
        store.apply(.remove(3210),to:[b])
        precondition(store[b].markers == [5555])
        store.apply(.favorite,to:[a,b])
        precondition(store[a].favorite && !store[a].rejected && store[b].favorite)
        store.apply(.favorite,to:[a,b])
        precondition(!store[b].favorite && !store[a].favorite)
        let attributes = try FileManager.default.attributesOfItem(atPath:url.path)
        precondition((attributes[.posixPermissions] as? NSNumber)?.intValue == 0o600)
        for invalid in ["{","{\"version\":2,\"reviews\":{},\"grid\":false}"] {
            try Data(invalid.utf8).write(to:url)
            let corrupt = ReviewStore(location:url)
            corrupt.apply(.rate(5),to:[c])
            let after = try Data(contentsOf:url)
            precondition(!corrupt.message.isEmpty && after == Data(invalid.utf8))
        }
        print("PASS reviews")
        var sel = ClipSelection()
        for start in ids.indices {
            for end in ids.indices {
                sel.select(ids[start],order:ids)
                sel.select(ids[end],order:ids,extend:true)
                precondition(sel.ids == Set(ids[min(start,end)...max(start,end)]) && sel.current == ids[end])
            }
        }
        sel.select(a,order:ids)
        sel.select(c,order:ids,toggle:true)
        sel.select(ids[4],order:ids,toggle:true,extend:true)
        precondition(sel.ids == [a,c,ids[3],ids[4]])
        sel.move(-1,order:ids,extend:true)
        precondition(sel.ids == [c,ids[3]])
        sel.all(ids)
        sel.reconcile([c,b])
        precondition(sel.ids == [b,c] && sel.current == c)
        sel.reconcile([])
        precondition(sel.ids.isEmpty && sel.current == nil)
        for i in 0..<2000 {
            let order = ids.enumerated().filter { ($0.offset + i) % 7 != 0 }.map(\.element)
            sel.reconcile(order)
            sel.select(ids[i % ids.count],order:order,toggle:i%3 == 0,extend:i%2 == 0)
            sel.move(i%9-4,order:order,extend:i%5 == 0)
            precondition(sel.ids.isSubset(of:order) && sel.current.map(sel.ids.contains) == true)
        }
        print("PASS selection")
        let keys:[UInt16:ReviewKey] = [49:.space,123:.previous,124:.next,126:.up,125:.down,
            3:.favorite,7:.reject,18:.rate(1),19:.rate(2),20:.rate(3),21:.rate(4),23:.rate(5),
            29:.rate(0),46:.marker,34:.send,53:.clear]
        for (code,expected) in keys {
            precondition(ReviewKey.decode(code,flags:[]) == expected)
            for mod:NSEvent.ModifierFlags in [.command,.option,.control] {
                precondition(ReviewKey.decode(code,flags:mod) == nil)
            }
        }
        precondition(ReviewKey.decode(0,flags:.command) == .all && ReviewKey.decode(51,flags:[]) == nil)
        print("PASS shortcuts")
        for mask in 0..<32 {
            let online = mask & 1 == 0
            let rows = ReviewImports.eligible([a,b,a,c,"../bad"],catalog:mask & 2 == 0 ? [a,b]:[b],
                saved:mask & 4 == 0 ? []:[a],queued:mask & 8 == 0 ? []:[a],
                rejected:mask & 16 == 0 ? []:[a],online:online)
            precondition(rows == (mask == 0 ? [a,b] : online ? [b] : []))
        }
        let request = root.appendingPathComponent("request-"+a)
        try Data("keep".utf8).write(to:request)
        try FileManager.default.createSymbolicLink(at:root.appendingPathComponent("request-"+b),withDestinationURL:url)
        let result = ReviewImports.enqueue([a,b,c,c,"../bad"],in:root)
        let original = try Data(contentsOf:request)
        precondition(result.added == 1 && result.failed == 1 && original == Data("keep".utf8))
        precondition(ReviewImports.enqueue([a,b,c],in:root).added == 0)
        precondition(ReviewImports.enqueue([a],in:url).failed == 1)
        print("PASS batch")
        for (transfer,color) in ["smpte2084":"HDR · PQ","arib-std-b67":"HDR · HLG","log316":"Log","bt709":"","unknown":""] {
            let stream:[String:Any] = ["width":1920,"height":1080,"codec_name":"hevc","color_transfer":transfer,
                "avg_frame_rate":"0/0","r_frame_rate":"30000/1001","side_data_list":[["rotation":-90]],"tags":["title":"Log"]]
            let data = try JSONSerialization.data(withJSONObject:["streams":[stream],"format":["bit_rate":"5000000"]])
            let facts = ClipFacts.parse(data)!
            precondition(facts.size == "1080×1920" && facts.fps == "29.97 fps" && facts.color == color)
            precondition(facts.bitrate == "5.0 Mb/s" && facts.codec == "HEVC")
        }
        let log = Data(#"{"streams":[{"width":960,"height":540,"tags":{"transfer_function":"Apple Log"}}]}"#.utf8)
        precondition(ClipFacts.parse(log)?.color == "Log" && ClipFacts.parse(Data()) == nil)
        print("PASS metadata")
        let movie = root.appendingPathComponent("clip.mp4")
        let size = Int64(try Data(contentsOf:movie).count)
        let source = MediaSource(movie,expected:size)!
        precondition(MediaSource(movie,expected:size+1) == nil)
        let link = root.appendingPathComponent("link.mp4")
        try FileManager.default.createSymbolicLink(at:link,withDestinationURL:movie)
        precondition(MediaSource(link,expected:size) == nil && MediaSource(root,expected:size) == nil)
        let media = ReviewMedia.shared
        let poster = await media.poster(source)
        precondition(poster.facts?.duration == 3 && poster.facts?.fps == "24 fps" && poster.facts?.size == "320×180")
        precondition(NSImage(data:poster.jpeg!) != nil)
        var frames = Set<Data>()
        for i in 0..<10 {
            let jpeg = await media.frame(source,duration:3,index:i)!
            precondition(NSImage(data:jpeg) != nil)
            frames.insert(jpeg)
        }
        precondition(frames.count == 10)
        let invalid = await media.frame(source,duration:3,index:10)
        precondition(invalid == nil)
        let cached = await media.poster(source)
        precondition(cached.jpeg == poster.jpeg)
        try Data(repeating:0,count:Int(size)).write(to:movie,options:.atomic)
        let replaced = MediaSource(movie,expected:size)!
        precondition(replaced != source)
        let stale = await media.poster(source)
        let staleHover = await media.frame(source,duration:3,index:0)
        precondition(stale.jpeg == nil && staleHover == nil)
        let missing = await media.poster(replaced)
        precondition(missing.jpeg == nil && missing.facts == nil)
        print("PASS frames")
    }
}
