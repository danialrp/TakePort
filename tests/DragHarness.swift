import SwiftUI
import AppKit

let base = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
func bytes(_ size:Int64) -> String { String(size) }

struct FixtureSource: NSViewRepresentable {
    final class Source: NSView, NSDraggingSource {
        override func mouseDown(with event:NSEvent) {}
        override func mouseDragged(with event: NSEvent) {
            let items = ["One.png","Two.mp4"].map { name in
                let item = NSDraggingItem(pasteboardWriter: base.appendingPathComponent(name) as NSURL)
                item.setDraggingFrame(NSRect(x: 5,y: 5,width: 32,height: 32),contents: NSImage(systemSymbolName:"photo",accessibilityDescription:nil))
                return item
            }
            beginDraggingSession(with:items,event:event,source:self)
        }
        func draggingSession(_ session: NSDraggingSession, sourceOperationMaskFor context: NSDraggingContext) -> NSDragOperation { .copy }
    }
    func makeNSView(context: Context) -> Source { Source() }
    func updateNSView(_ nsView: Source, context: Context) {}
}

@main struct DragHarness: App {
    @StateObject var queue = PhotoQueue(project:base)
    @State var accepted = false
    var body: some Scene {
        Window("TakePort Drag Test",id:"demo") {
            VStack {
                Text("Drag both test files from here").frame(width:340,height:65).background(.blue.opacity(0.15)).overlay(FixtureSource())
                VStack {
                    Text(accepted ? "Drop accepted" : "Drop here")
                    ForEach(queue.jobs) { job in Text(job.url.lastPathComponent) }
                    Text("\(queue.jobs.count) queued · \(queue.skipped) skipped")
                }.frame(width:340,height:160).background(.green.opacity(0.12))
                    .modifier(PhotoDrop(outgoing:queue) {accepted=true})
            }.padding(16).frame(width:400,height:320)
        }
    }
}
