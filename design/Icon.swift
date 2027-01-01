import AppKit

// The system applies its own corner mask and padding. Extend the gold behind
// transparent edges so macOS does not put the artwork inside a second tile.
// The in-window mark retains the original PNG and its alpha channel.
let source = NSImage(contentsOfFile: "design/TakePort.png")!
let folder = URL(fileURLWithPath: "state/TakePort.iconset",isDirectory:true)
try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true)
for pointSize in [16,32,128,256,512] {
    for scale in [1,2] {
        let px=pointSize*scale
        let file="icon_\(pointSize)x\(pointSize)"+(scale==2 ? "@2x":"")+".png"
        let rep=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:px,pixelsHigh:px,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
        let ctx=NSGraphicsContext(bitmapImageRep:rep)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current=ctx
        ctx.imageInterpolation = .high
        let size=CGFloat(px)
        let bounds=NSRect(x:0,y:0,width:size,height:size)
        NSColor(srgbRed:1, green:0.76, blue:0.12, alpha:1).setFill()
        bounds.fill()
        source.draw(in:bounds,from:.zero,operation:.sourceOver,fraction:1)
        ctx.flushGraphics()
        NSGraphicsContext.restoreGraphicsState()
        try rep.representation(using:.png,properties:[:])!.write(to:folder.appendingPathComponent(file))
    }
}
