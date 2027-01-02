import SwiftUI
import AppKit

// Use physical keys so the shortcuts also work with a non-Latin input source.
// Never intercept a search field, another window, a dialog or a system shortcut.
struct ReviewKeys: NSViewRepresentable {
    let perform: (ReviewKey, Bool) -> Bool
    final class Host: NSView {
        var action: ((ReviewKey,Bool) -> Bool)?
        var token: Any?
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            stop()
            guard window != nil else { return }
            token = NSEvent.addLocalMonitorForEvents(matching:.keyDown) { [weak self] event in
                guard let self, let window = self.window, window.isKeyWindow,
                      window.attachedSheet == nil, event.window == window,
                      !(window.firstResponder is NSTextView),
                      let key = ReviewKey.decode(event.keyCode,flags:event.modifierFlags)
                else { return event }
                if event.isARepeat && ![.previous,.next,.up,.down].contains(key) { return nil }
                return self.action?(key,event.modifierFlags.contains(.shift)) == true ? nil : event
            }
        }
        func stop() {
            if let token { NSEvent.removeMonitor(token); self.token = nil }
        }
    }
    func makeNSView(context:Context) -> Host { Host(frame:.zero) }
    func updateNSView(_ view:Host,context:Context) { view.action = perform }
    static func dismantleNSView(_ view:Host,coordinator:()) { view.stop(); view.action = nil }
}

struct ReviewStars: View {
    let count: Int
    let apply: (Int) -> Void
    private func label(_ i:Int) -> String { i == 1 ? "Rate 1 star" : "Rate \(i) stars" }
    var body: some View {
        HStack(spacing:2) {
            ForEach(1...5,id:\.self) { i in
                Button { apply(count == i ? 0 : i) } label: {
                    Image(systemName:i <= count ? "star.fill":"star")
                        .foregroundStyle(i <= count ? Color.accentColor : Color.secondary.opacity(0.7))
                        .font(.system(size:11,weight:.medium))
                        .frame(width:14,height:19).contentShape(Rectangle())
                }.buttonStyle(.plain)
                 .accessibilityLabel(count == i ? "Clear rating" : label(i))
                 .help(count == i ? "Clear rating (0)" : label(i) + " (\(i))")
            }
        }
    }
}

struct ReviewToggles: View {
    let value: ClipReview
    let apply: (ReviewAction) -> Void
    var body: some View {
        HStack(spacing:8) {
            Button { apply(.favorite) } label: {
                Image(systemName:value.favorite ? "heart.fill":"heart")
                    .foregroundStyle(value.favorite ? Color.pink:Color.secondary)
            }.help(value.favorite ? "Remove favorite (F)" : "Favorite (F)")
             .accessibilityLabel(value.favorite ? "Remove favorite" : "Favorite")
            Button { apply(.reject) } label: {
                Image(systemName:value.rejected ? "xmark.circle.fill":"xmark.circle")
                    .foregroundStyle(value.rejected ? Color.orange:Color.secondary)
            }.help(value.rejected ? "Restore take (X)" : "Reject without deleting (X)")
             .accessibilityLabel(value.rejected ? "Restore take" : "Reject take")
        }.buttonStyle(.plain).font(.system(size:14,weight:.medium))
    }
}

struct ClipPicture: View {
    let source: MediaSource?
    let poster: ReviewPoster?
    let large: Bool
    @State private var index: Int?
    @State private var hovered: NSImage?
    @State private var image: NSImage?
    private var duration: Double { poster?.facts?.duration ?? 0 }

    var body: some View {
        GeometryReader { geo in
            ZStack {
                Color.black.opacity(0.92)
                if let display = hovered ?? image {
                    Image(nsImage:display).resizable().scaledToFit()
                } else if source != nil && poster == nil {
                    ProgressView().controlSize(.small)
                } else {
                    Image(systemName:source == nil ? "film" : "video.slash")
                        .font(large ? .title : .body).foregroundStyle(.white.opacity(0.55))
                }
            }.frame(width:geo.size.width,height:geo.size.height)
            .overlay(alignment:.bottomTrailing) {
                if duration > 0 {
                    let seconds = index.map { duration * (Double($0)+0.5)/10 } ?? duration
                    Text(reviewTime(seconds)).font(.system(size:large ? 11:10,weight:.medium).monospacedDigit())
                        .padding(.horizontal,5).padding(.vertical,2).foregroundStyle(.white)
                        .background(.black.opacity(0.75),in:RoundedRectangle(cornerRadius:4)).padding(5)
                }
            }
            .overlay(alignment:.bottomLeading) {
                if let index {
                    Color.accentColor.frame(width:geo.size.width*CGFloat(index+1)/10,height:3)
                }
            }
            .contentShape(Rectangle())
            .onContinuousHover { phase in
                switch phase {
                case .active(let point):
                    if duration > 0 && geo.size.width > 0 {
                        index = max(0,min(9,Int(point.x * 10 / geo.size.width)))
                    }
                case .ended: index = nil; hovered = nil
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius:large ? 8:5))
        .onChange(of:poster?.jpeg,initial:true) { _, data in image = data.flatMap(NSImage.init(data:)) }
        .task(id:index) {
            guard let index, let source else { return }
            do { try await Task.sleep(for:.milliseconds(50)) } catch { return }
            let frame = await ReviewMedia.shared.frame(source,duration:duration,index:index)
            if !Task.isCancelled { hovered = frame.flatMap(NSImage.init(data:)) }
        }
        .help(poster?.facts?.details ?? "Frames appear when the full preview is ready.")
    }
}

struct ClipTile: View {
    @EnvironmentObject var management: Management
    let clip: Clip
    let source: MediaSource?
    let saved: URL?
    let cache: CacheEntry?
    let review: ClipReview
    let grid, selected, focused, online, queued, deleteAllowed: Bool
    let select: (Bool) -> Void
    let play, request, delete: () -> Void
    let apply: (ReviewAction) -> Void
    @State private var poster: ReviewPoster?

    private var canPlay: Bool { source != nil || online }
    private var metrics: String {
        if let facts = poster?.facts { return facts.details }
        return source == nil ? "Waiting for a complete preview" : (poster == nil ? "Reading video…" : "Video details unavailable")
    }
    private var check: some View {
        Button { select(true) } label: {
            Image(systemName:selected ? "checkmark.circle.fill":"circle")
                .font(.system(size:17,weight:.medium)).symbolRenderingMode(.palette)
                .foregroundStyle(selected ? Color.white:Color.secondary,Color.accentColor)
                .frame(width:20,height:22).contentShape(Rectangle())
        }.buttonStyle(.plain).help("Toggle selection").accessibilityLabel((selected ? "Deselect " : "Select ") + clip.name)
    }
    private var status: some View {
        let duplicate = cache?.duplicate == true && saved == nil && !queued
        let label = saved != nil ? "On Mac" : (queued ? "Queued" : duplicate ? "Duplicate" : cache?.label(clip.size) ?? "Waiting")
        return VStack(alignment:.leading,spacing:4) {
            HStack(spacing:4) {
                if saved != nil || label == "Ready" { Image(systemName:"checkmark.circle.fill").foregroundStyle(.green) }
                if duplicate { Image(systemName:"doc.on.doc").foregroundStyle(.blue).help("Ready preview matches a previously imported Mac file.") }
                if label == "Low space" { Image(systemName:"exclamationmark.triangle.fill").foregroundStyle(.orange) }
                Text(label).lineLimit(1).minimumScaleFactor(0.83)
            }.font(.caption.monospacedDigit())
            if saved == nil && !queued, let cache, cache.phase != "Ready" {
                ProgressView(value:Double(cache.done),total:Double(max(1,clip.size))).tint(.blue).controlSize(.small)
            }
        }.frame(maxWidth:grid ? .infinity : 99,alignment:.leading)
    }
    private var actions: some View {
        HStack(spacing:7) {
            Button(action:play) {
                Label(saved == nil ? "Preview" : "Play",systemImage:"play.fill")
            }.disabled(!canPlay).help("Preview (Space)")
            if let saved {
                Button { NSWorkspace.shared.activateFileViewerSelecting([saved]) } label: {
                    Image(systemName:"folder")
                }.help("Show in Finder").accessibilityLabel("Show in Finder")
            } else if queued {
                Button("Cancel",action:request)
            } else {
                Button("Import",action:request).buttonStyle(.borderedProminent).tint(.blue).disabled(!online)
            }
            DeleteControl(clip:clip,compact:true,confirmed:delete).disabled(!deleteAllowed || queued)
        }.controlSize(.small).fixedSize()
    }
    private var title: some View {
        Text(clip.name).fontWeight(.semibold).lineLimit(1).truncationMode(.middle).help(clip.name)
    }
    private var labels: some View {
        HStack(spacing:7) {
            ReviewStars(count:review.stars) {apply(.rate($0))}
            if management.options.priority == clip.id {
                Image(systemName:"pin.fill").foregroundStyle(.blue).help("Buffer first")
            }
            if !review.markers.isEmpty {
                Label(String(review.markers.count),systemImage:"bookmark.fill").font(.caption).foregroundStyle(.blue)
            }
            if review.rejected { Text("Rejected").font(.caption).foregroundStyle(.orange) }
            Spacer(minLength:0)
            ReviewToggles(value:review,apply:apply)
        }
    }
    private var picture: some View {
        ClipPicture(source:source,poster:poster,large:grid)
            .id(source?.identity)
            .aspectRatio(16.0/9,contentMode:.fit)
    }
    private var gridTile: some View {
        VStack(alignment:.leading,spacing:7) {
            picture
            HStack(spacing:6) { check; title; Spacer(minLength:0) }
            Text(clip.app+"  ·  "+bytes(clip.size)+"  ·  "+stamp(clip.time))
                .font(.system(size:11)).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.85)
            Text(metrics).font(.system(size:11).monospacedDigit()).foregroundStyle(.secondary)
                .lineLimit(1).truncationMode(.tail).help(metrics)
            labels
            HStack(spacing:5) { status; actions }
        }.padding(10)
    }
    private var listRow: some View {
        HStack(spacing:10) {
            check
            picture.frame(width:116,height:66)
            VStack(alignment:.leading,spacing:4) {
                title
                Text(metrics).font(.caption.monospacedDigit()).foregroundStyle(.secondary).lineLimit(1).help(metrics)
                labels.frame(maxWidth:260)
            }.frame(maxWidth:.infinity,alignment:.leading)
            VStack(alignment:.trailing,spacing:4) {
                Text(clip.app).lineLimit(1)
                Text(stamp(clip.time)).monospacedDigit()
                Text(bytes(clip.size))
            }.font(.caption).foregroundStyle(.secondary).frame(width:132,alignment:.trailing)
            status.frame(width:99)
            actions
        }.padding(10)
    }
    var body: some View {
        Group {
            if grid { gridTile } else { listRow }
        }
        .background(selected ? Color.accentColor.opacity(0.11) : Color(nsColor:.textBackgroundColor),
                    in:RoundedRectangle(cornerRadius:11))
        .overlay(RoundedRectangle(cornerRadius:11).strokeBorder(selected ? Color.accentColor.opacity(focused ? 1:0.6) : Color.secondary.opacity(0.14),lineWidth:selected ? 2:1))
        .contentShape(Rectangle())
        .onTapGesture(count:2) { if canPlay {play()} }
        .onTapGesture { select(false) }
        .contextMenu {
            Button(review.favorite ? "Remove Favorite":"Favorite") {apply(.favorite)}
            Button(review.rejected ? "Restore Take":"Reject Take") {apply(.reject)}
            Button("Clear Rating") {apply(.rate(0))}.disabled(review.stars == 0)
            Divider()
            if saved == nil {
                Button(management.options.priority == clip.id ? "Remove Buffer Priority" : "Buffer First") {
                    management.priority(clip.id)
                }
            }
            Button("Preview",action:play).disabled(!canPlay)
            if saved == nil && !queued {Button("Import",action:request).disabled(!online)}
        }
        .task(id:source?.identity) {
            poster = nil
            guard let source else { return }
            let value = await ReviewMedia.shared.poster(source)
            if !Task.isCancelled { poster = value }
        }
    }
}

struct ReviewSession: Identifiable {
    let id = UUID()
    let clips: [Clip]
    let start: Int
}

struct ReviewBrowser: View {
    @EnvironmentObject private var editor:EditDesk
    @EnvironmentObject private var management:Management
    private struct Batch:Identifiable { let id=UUID(); let inputs:[EditInput] }
    @State private var preparing:Batch?
    let root:URL
    let clips: [Clip]
    let saved: [String:URL]
    let cache: CacheSnapshot?
    let online, allowDelete: Bool
    let queued: Set<String>
    @ObservedObject var reviews: ReviewStore
    let open: (ReviewSession) -> Void
    let request, delete: (Clip) -> Void
    let batch: ([String]) -> Void
    @Binding var selection: ClipSelection
    @State private var filter = ReviewFilter.all
    @State private var help = false

    private var shown: [Clip] { clips.filter {filter.matches(reviews[$0.id])} }
    private func preview(_ clip:Clip) {
        let playable = shown.filter { online || saved[$0.id] != nil || cache?.url($0) != nil }
        guard let start = playable.firstIndex(where:{$0.id == clip.id}) else { return }
        if selection.ids.count <= 1 { selection.select(clip.id,order:playable.map(\.id)) }
        open(ReviewSession(clips:playable,start:start))
    }
    private func handle(_ key:ReviewKey, _ shift:Bool, _ order:[String], _ columns:Int) -> Bool {
        guard !help, !order.isEmpty else { return false }
        let targets = order.filter(selection.ids.contains)
        switch key {
        case .all: selection.all(order)
        case .clear: selection = ClipSelection()
        case .previous,.next,.up,.down:
            let delta = key == .previous ? -1 : key == .next ? 1 : key == .up ? -columns : columns
            selection.move(delta,order:order,extend:shift)
        case .space:
            if let clip = clips.first(where: { $0.id == (selection.current ?? order[0]) }) {
                if selection.current == nil { selection.select(clip.id,order:order) }
                preview(clip)
            }
        case .favorite: reviews.apply(.favorite,to:targets)
        case .reject: reviews.apply(.reject,to:targets)
        case .rate(let stars): reviews.apply(.rate(stars),to:targets)
        case .send: if online && !targets.isEmpty { batch(targets) }
        case .marker: return false
        }
        return true
    }
    private func toolbar(_ rows:[Clip], _ order:[String]) -> some View {
        let chosen = rows.filter {selection.ids.contains($0.id)}
        let eligible = rows.filter { online && !queued.contains($0.id) && saved[$0.id] == nil && !reviews[$0.id].rejected }
        let favorites = eligible.filter {reviews[$0.id].favorite}.map(\.id)
        let selected = eligible.filter {selection.ids.contains($0.id)}.map(\.id)
        return HStack(spacing:10) {
            Picker("Layout",selection:Binding(get:{reviews.grid},set:reviews.setGrid)) {
                Image(systemName:"square.grid.2x2").tag(true).help("Grid")
                Image(systemName:"list.bullet").tag(false).help("List")
            }.labelsHidden().pickerStyle(.segmented).frame(width:74)
            Picker("Review",selection:$filter) {
                ForEach(ReviewFilter.allCases,id:\.self) { Text($0.rawValue).tag($0) }
            }.labelsHidden().frame(width:134)
            Button(chosen.isEmpty ? "Select All" : "Clear") {
                NSApp.keyWindow?.makeFirstResponder(nil)
                if chosen.isEmpty { selection.all(order) } else { selection = ClipSelection() }
            }.buttonStyle(.link).disabled(order.isEmpty)
            Text(chosen.isEmpty ? "\(rows.count) shown" : "\(chosen.count) selected · "+bytes(chosen.reduce(Int64(0)){$0 &+ $1.size}))
                .font(.caption.monospacedDigit()).foregroundStyle(.secondary).lineLimit(1)
            Spacer(minLength:0)
            Button { help.toggle() } label:{ Image(systemName:"keyboard") }
                .help("Keyboard shortcuts").accessibilityLabel("Keyboard shortcuts")
                .popover(isPresented:$help) {
                    VStack(alignment:.leading,spacing:9) {
                        Text("Review shortcuts").font(.headline)
                        Text("Click to select. Double-click to preview.\n⌘ click to toggle · Shift click for a range\n⌘ A selects all visible clips · Esc clears")
                        Divider()
                        Text("← / →   Previous / next clip\nSpace    Preview or play / pause\nF            Favorite\nX            Reject or restore (keeps the file)\n1–5        Rate   ·   0 clears\nM           Add a marker in the player\nI             Import selection or current preview")
                        Text("Batch import skips rejected, saved and queued clips. Favorites follow the current filters.").foregroundStyle(.secondary)
                    }.fixedSize(horizontal:false,vertical:true).frame(width:295).padding(18)
                }
            Button("Edit…") {
                preparing=Batch(inputs:chosen.map {
                    EditInput(id:$0.id,name:$0.name,ready:saved[$0.id] != nil || cache?.url($0) != nil)
                })
            }.disabled(chosen.isEmpty || editor.busy)
             .help("Prepare selected clips for Final Cut Pro or create proxies")
             .sheet(item:$preparing) { picked in
                EditSetup(reviews:reviews,inputs:picked.inputs,root:root,title:management.options.project)
             }
            Button { batch(favorites) } label: {Label("Import Favorites",systemImage:"heart")}
                .disabled(favorites.isEmpty).help("Import all eligible favorites in this view (\(favorites.count))")
            Button(selected.isEmpty ? "Import Selected" : "Import Selected (\(selected.count))") { batch(selected) }
                .buttonStyle(.borderedProminent).tint(.blue).disabled(selected.isEmpty)
                .help("Skip rejected, saved and queued clips (I)")
        }
    }
    private func tile(_ clip: Clip, _ order:[String]) -> some View {
        let id = clip.id
        let local = saved[id]
        return ClipTile(clip:clip,source:MediaSource(local ?? cache?.url(clip),expected:clip.size),
            saved:local,cache:cache?.entries[id],review:reviews[id],grid:reviews.grid,
            selected:selection.ids.contains(id),focused:selection.current == id,
            online:online,queued:queued.contains(id),deleteAllowed:allowDelete && selection.ids.count <= 1,
            select:{ toggle in
                NSApp.keyWindow?.makeFirstResponder(nil)
                let flags = NSEvent.modifierFlags
                selection.select(id,order:order,toggle:toggle || flags.contains(.command),extend:flags.contains(.shift))
            },play:{preview(clip)},request:{request(clip)},delete:{delete(clip)},
            apply:{ action in
                NSApp.keyWindow?.makeFirstResponder(nil)
                reviews.apply(action,to:[id])
            })
    }
    var body: some View {
        let rows = shown
        let order = rows.map(\.id)
        VStack(spacing:9) {
            toolbar(rows,order)
            if !reviews.message.isEmpty { Text(reviews.message).foregroundStyle(.red) }
            GeometryReader { geo in
                let columns = reviews.grid ? max(1,Int((geo.size.width-8)/284)) : 1
                ScrollViewReader { proxy in
                    ScrollView {
                        if rows.isEmpty {
                            Text(!online && clips.isEmpty ? "Connect your iPhone to the same Wi-Fi and click Refresh." : "No clips match these filters.")
                                .foregroundStyle(.secondary).padding(32)
                        }
                        LazyVGrid(columns:Array(repeating:GridItem(.flexible(),spacing:12),count:columns),spacing:reviews.grid ? 12:6) {
                            ForEach(rows) { clip in tile(clip,order).id(clip.id) }
                        }.padding(.trailing,14).padding(.vertical,2)
                    }.frame(maxWidth:.infinity,maxHeight:.infinity)
                    .background(ReviewKeys { handle($0,$1,order,columns) }.frame(width:0,height:0))
                    .onChange(of:selection.current) { _, id in
                        if let id, order.contains(id) { proxy.scrollTo(id) }
                    }
                    .onChange(of:order,initial:true) { _, ids in selection.reconcile(ids) }
                }
            }
        }
    }
}
