import AVFoundation
import Foundation
let a=CommandLine.arguments
let p=AVPlayer(url:URL(string:a[1])!)
let offset=Double(a[3])!
let interval=Double(a[4])!
let start=Date()
let playerItem=p.currentItem!
let output=AVPlayerItemVideoOutput(pixelBufferAttributes:nil)
playerItem.add(output)
var displayed=0,maxGap=0.0,lastFrame=0.0
p.isMuted=true
playerItem.preferredForwardBufferDuration=Double(a[2])!
var lastT=0.0, lastWall=0.0, startup=0.0, buffering=0.0, seekTime=0.0, seekStart=0.0
var started=false, seeking=false, sought=false, startedAt=0.0
var previous=0.0
p.play()
let timer=Timer.scheduledTimer(withTimeInterval:1.0/60.0,repeats:true){_ in
    let now=Date().timeIntervalSince(start)
    let ct=p.currentTime()
    let t=ct.seconds
    guard output.hasNewPixelBuffer(forItemTime:ct), output.copyPixelBuffer(forItemTime:ct,itemTimeForDisplay:nil) != nil else {
        if playerItem.status == .failed || now>80 { print("TIMEOUT",now,t,displayed);exit(2) }
        return
    }
    displayed += 1
    if lastFrame>0 && !seeking {
        let gap=now-lastFrame
        maxGap=max(gap,maxGap)
        if gap>0.15 {buffering += gap}
    }
    lastFrame=now
    if playerItem.status == .failed || now>80 {
        print("FAILED",playerItem.error?.localizedDescription ?? "timeout",t,now);exit(2)
    }
    if t.isFinite && t>0.025 && !started {started=true; startup=now;startedAt=t; print("first",startup);fflush(stdout)}
    if started && !seeking && !sought && t>=interval && offset>0 {
        seeking=true;seekStart=now
        p.seek(to:CMTime(seconds:offset,preferredTimescale:600),toleranceBefore:.zero,toleranceAfter:.zero)
    }
    if seeking && t>offset+0.04 {
        seeking=false;sought=true;seekTime=now-seekStart;print("seek",seekTime);fflush(stdout)
    }

    if t.isFinite {lastT=t}
    lastWall=now
    if t>0 && ((offset>0 && sought && t>=offset+interval) || (offset<=0 && t>=interval)){
        let events=playerItem.accessLog()?.events ?? []
        print("RESULT frames=\(displayed) max_gap_s=\(maxGap) first_s=\(startup) seek_s=\(seekTime) no_progress_s=\(buffering) wall_s=\(now) stalls=\(events.reduce(0){$0+max(0,$1.numberOfStalls)}) end=\(t)")
        exit(0)
    }
}
RunLoop.main.run()
