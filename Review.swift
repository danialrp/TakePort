import Foundation
import AppKit
import Combine

struct ClipReview: Codable, Equatable {
    var favorite = false
    var rejected = false
    var stars = 0
    var markers: [Int] = [] // Milliseconds in the original clip.

    // Optional keys preserve version 1 review files and existing marker IDs.
    var inMS: Int?
    var outMS: Int?
    var labels: [String:String]?
    var trimmed: Bool { inMS != nil || outMS != nil }
    var rangeText: String {
        guard trimmed else {return "Full clip"}
        let start = reviewTime(Double(inMS ?? 0)/1000,precise:true)
        return start+" – "+(outMS.map{reviewTime(Double($0)/1000,precise:true)} ?? "End")
    }
    func label(_ point:Int) -> String {labels?[String(point)] ?? ""}
    var valid: Bool {
        (0..<86400000).contains(inMS ?? 0) && (outMS ?? 86400000) > (inMS ?? 0) &&
        (outMS ?? 86400000) <= 86400000 &&
        (labels ?? [:]).allSatisfy { key,value in
            Int(key).map { markers.contains($0) } == true && value.utf8.count<=400
        } &&
        !(favorite && rejected) && (0...5).contains(stars) &&
        markers.allSatisfy { $0 >= 0 } && markers == Array(Set(markers)).sorted()
    }

    mutating func mark(seconds: Double) {
        guard seconds.isFinite, seconds >= 0, seconds < 1e10 else { return }
        let point = Int((seconds * 1000).rounded())
        guard !markers.contains(where: { abs($0 - point) < 100 }) else { return }
        markers.append(point)
        markers.sort()
    }
}

enum ReviewFilter: String, CaseIterable {
    case all = "All clips", favorites = "Favorites", keepers = "Hide rejected"
    case rejected = "Rejected", rated = "Rated", marked = "With markers"

    func matches(_ value: ClipReview) -> Bool {
        switch self {
        case .all: return true
        case .favorites: return value.favorite
        case .keepers: return !value.rejected
        case .rejected: return value.rejected
        case .rated: return value.stars > 0
        case .marked: return !value.markers.isEmpty
        }
    }
}

enum ReviewAction: Equatable {
    case favorite, reject, rate(Int), mark(Double), remove(Int)
    case name(Int,String), setIn(Int), setOut(Int), resetTrim
}

@MainActor final class ReviewStore: ObservableObject {
    private struct Snapshot: Codable {
        let version: Int
        let reviews: [String: ClipReview]
        let grid: Bool
    }
    private let location: URL
    @Published private(set) var grid = true
    @Published private(set) var message = ""
    @Published private(set) var values = [String: ClipReview]()
    private var readable = true

    nonisolated static func validKey(_ key: String) -> Bool {
        key.utf8.count == 64 && key.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) }
    }

    init(location: URL) {
        self.location = location
        guard FileManager.default.fileExists(atPath: location.path) else { return }
        do {
            let state = try JSONDecoder().decode(Snapshot.self, from: Data(contentsOf: location))
            guard state.version == 1, state.reviews.allSatisfy({ Self.validKey($0.key) && $0.value.valid })
            else { throw CocoaError(.fileReadCorruptFile) }
            values = state.reviews
            grid = state.grid
        } catch {
            readable = false
            message = "Review data is unreadable. The original file is preserved."
        }
    }

    subscript(_ id: String) -> ClipReview { values[id] ?? ClipReview() }

    private func save(_ updated: [String: ClipReview], grid: Bool) {
        guard readable else { return }
        do {
            let data = try JSONEncoder().encode(Snapshot(version: 1, reviews: updated, grid: grid))
            try FileManager.default.createDirectory(at: location.deletingLastPathComponent(),
                withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            try data.write(to: location, options: .atomic)
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: location.path)
            values = updated
            self.grid = grid
            message = ""
        } catch {
            message = "Could not save your review. Check available disk space and permissions."
        }
    }

    func setGrid(_ value: Bool) { save(values, grid: value) }

    func apply(_ action: ReviewAction, to ids: [String]) {
        guard !ids.isEmpty, ids.allSatisfy(Self.validKey) else { return }
        var updated = values
        let favorite = !ids.allSatisfy { self[$0].favorite }
        let reject = !ids.allSatisfy { self[$0].rejected }
        for id in Set(ids) {
            var value = self[id]
            switch action {
            case .favorite:
                value.favorite = favorite
                if favorite { value.rejected = false }
            case .reject:
                value.rejected = reject
                if reject { value.favorite = false }
            case .rate(let stars):
                guard (0...5).contains(stars) else { return }
                value.stars = stars
            case .mark(let seconds):
                guard ids.count == 1 else { return }
                value.mark(seconds: seconds)
            case .remove(let point):
                guard ids.count == 1 else { return }
                value.markers.removeAll { $0 == point }
                value.labels?[String(point)]=nil
                if value.labels?.isEmpty == true {value.labels=nil}
            case .name(let point,let raw):
                guard ids.count == 1, value.markers.contains(point) else {return}
                let name=raw.trimmingCharacters(in:.whitespacesAndNewlines)
                var labels=value.labels ?? [:]
                labels[String(point)]=name.isEmpty ? nil : name
                value.labels=labels.isEmpty ? nil : labels
            case .setIn(let ms):
                guard ids.count==1 else {return}
                value.inMS=ms==0 ? nil : ms
            case .setOut(let ms):
                guard ids.count==1 else {return}
                value.outMS=ms
            case .resetTrim:
                value.inMS=nil; value.outMS=nil
            }
            guard value.valid else {return}
            updated[id] = value == ClipReview() ? nil : value
        }
        if updated != values { save(updated, grid: grid) }
    }
}

struct ClipSelection {
    private(set) var ids: Set<String> = []
    private(set) var current: String?
    private var anchor: String?

    mutating func reconcile(_ order: [String]) {
        ids.formIntersection(order)
        if let current, !ids.contains(current) { self.current = order.first(where:ids.contains) }
        if let anchor, !order.contains(anchor) { self.anchor = current }
    }

    mutating func select(_ id: String, order: [String], toggle: Bool = false, extend: Bool = false) {
        guard let index = order.firstIndex(of:id) else { return }
        if extend, let anchor, let start = order.firstIndex(of:anchor) {
            let range = Set(order[min(start,index)...max(start,index)])
            ids = toggle ? ids.union(range) : range
        } else {
            anchor = id
            if toggle {
                if !ids.insert(id).inserted { ids.remove(id) }
            } else { ids = [id] }
        }
        current = ids.contains(id) ? id : order.first(where:ids.contains)
    }

    mutating func move(_ step: Int, order: [String], extend: Bool = false) {
        guard !order.isEmpty else { return }
        let offset = current.flatMap { order.firstIndex(of:$0) }.map { $0 + step } ?? (step < 0 ? order.count - 1 : 0)
        select(order[max(0,min(offset,order.count-1))],order:order,extend:extend)
    }

    mutating func all(_ order: [String]) {
        ids = Set(order)
        current = order.first
        anchor = current
    }
}

// Use the scanner's existing one-file requests. Never toggle an existing selection.
struct ReviewImports {
    static func eligible(_ ids: [String], catalog: Set<String>, saved: Set<String>,
                         queued: Set<String>, rejected: Set<String>, online: Bool) -> [String] {
        guard online else { return [] }
        var seen = Set<String>()
        return ids.filter { id in
            ReviewStore.validKey(id) && catalog.contains(id) && !saved.contains(id) &&
            !queued.contains(id) && !rejected.contains(id) && seen.insert(id).inserted
        }
    }

    static func enqueue(_ ids: [String], in state: URL) -> (added: Int, failed: Int) {
        var added = 0, failed = 0
        for id in Set(ids) {
            guard ReviewStore.validKey(id) else { failed += 1; continue }
            let target = state.appendingPathComponent("request-" + id)
            let fd = open(target.path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0o600)
            if fd >= 0 { close(fd); added += 1 }
            else if errno != EEXIST { failed += 1 }
        }
        return (added, failed)
    }
}

func reviewTime(_ seconds: Double, precise: Bool = false) -> String {
    guard seconds.isFinite, seconds >= 0, seconds < 1e14 else { return "—" }
    let t = precise ? Int((seconds * 1000).rounded()) / 1000 : Int(seconds)
    let clock = t >= 3600 ? String(format:"%d:%02d:%02d",t/3600,t/60%60,t%60)
                          : String(format:"%d:%02d",t/60,t%60)
    return precise ? clock + String(format:".%03d",Int((seconds * 1000).rounded()) % 1000) : clock
}

enum ReviewKey: Equatable {
    case space, previous, next, up, down, favorite, reject, rate(Int), marker, send, all, clear
    static func decode(_ code:UInt16, flags:NSEvent.ModifierFlags) -> ReviewKey? {
        guard flags.intersection([.control,.option]).isEmpty else { return nil }
        if flags.contains(.command) { return code == 0 && !flags.contains(.shift) ? .all : nil }
        switch code {
        case 49: return .space
        case 123: return .previous
        case 124: return .next
        case 125: return .down
        case 126: return .up
        case 3: return .favorite
        case 7: return .reject
        case 18,19,20,21,23: return .rate([18:1,19:2,20:3,21:4,23:5][code]!)
        case 83...87: return .rate(Int(code)-82)
        case 29,82: return .rate(0)
        case 46: return .marker
        case 34: return .send
        case 53: return .clear
        default: return nil
        }
    }
}
