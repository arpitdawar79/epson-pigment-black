/* SPDX-License-Identifier: AGPL-3.0-or-later */
import AppKit
let target=CommandLine.arguments[1]
for n in [16,32,128,256,512] {
    for factor in [1,2] {
        let length=n*factor
        let rep=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:length,pixelsHigh:length,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
        NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:rep)
        let t=NSAffineTransform()
        t.scale(by:CGFloat(length)/1024)
        t.concat()
        let bg=NSBezierPath(roundedRect:NSRect(x:98,y:98,width:828,height:828),xRadius:190,yRadius:190)
        NSGradient(starting:NSColor(red:1,green:0.44,blue:0.17,alpha:1),ending:NSColor(red:0.90,green:0.19,blue:0.06,alpha:1))!.draw(in:bg,angle:-90)
        for i in [2,1,0] {
            let y=CGFloat(645-i*137)
            let path=NSBezierPath()
            path.move(to:NSPoint(x:512,y:y+153))
            for p in [NSPoint(x:801,y:y),NSPoint(x:512,y:y-153),NSPoint(x:223,y:y)] {path.line(to:p)}
            path.close()
            path.lineWidth=35
            path.lineJoinStyle = .round
            NSColor(red:0.956,green:0.285,blue:0.112,alpha:1).setStroke()
            path.stroke()
            NSColor.white.setFill()
            path.fill()
        }
        NSGraphicsContext.current=nil
        let name="icon_\(n)x\(n)"+(factor==2 ? "@2x" : "")+".png"
        try rep.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:target+"/"+name))
    }
}
