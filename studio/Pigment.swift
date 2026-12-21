/* SPDX-License-Identifier: AGPL-3.0-or-later */
import AppKit
import WebKit

final class StudioWindow: WKWebView {
    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if event.modifierFlags.intersection(.deviceIndependentFlagsMask) == .command,
           let key = event.charactersIgnoringModifiers, ["o","p"].contains(key) {
            let action = key == "o" ? "open" : "review"
            evaluateJavaScript("if (!document.querySelector('dialog').open) document.getElementById('\(action)').click()")
            return true
        }
        return super.performKeyEquivalent(with: event)
    }
}

final class App: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate {
    var window: NSWindow!
    var web: StudioWindow!
    var endpoint: URL?
    let server = Process()
    let input = Pipe()
    let output = Pipe()
    var stopping = false
    func applicationDidFinishLaunching(_ notification: Notification) {
        let bar = NSMenu()
        NSApp.mainMenu = bar
        func menu(_ name: String) -> NSMenu {
            let item = NSMenuItem()
            bar.addItem(item)
            item.submenu = NSMenu(title:name)
            return item.submenu!
        }
        let appMenu = menu("Pigment")
        appMenu.addItem(withTitle:"About Pigment",action:#selector(NSApplication.orderFrontStandardAboutPanel(_:)),keyEquivalent:"")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle:"Hide Pigment",action:#selector(NSApplication.hide(_:)),keyEquivalent:"h")
        appMenu.addItem(withTitle:"Quit Pigment",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let file = menu("File")
        file.addItem(withTitle:"Open PDF…",action:#selector(openPDF),keyEquivalent:"o").target = self
        file.addItem(withTitle:"Review Print…",action:#selector(reviewPrint),keyEquivalent:"p").target = self
        file.addItem(withTitle:"Close Window",action:#selector(NSWindow.performClose(_:)),keyEquivalent:"w")
        let edit = menu("Edit")
        for (key,title,selector) in [("z","Undo","undo:"),("Z","Redo","redo:"),("x","Cut","cut:"),("c","Copy","copy:"),("v","Paste","paste:"),("a","Select All","selectAll:")] {
            edit.addItem(withTitle:title,action:Selector(selector),keyEquivalent:key)
        }
        let win = menu("Window")
        win.addItem(withTitle:"Minimize",action:#selector(NSWindow.performMiniaturize(_:)),keyEquivalent:"m")
        win.addItem(withTitle:"Zoom",action:#selector(NSWindow.performZoom(_:)),keyEquivalent:"")
        NSApp.windowsMenu = win
        let area = NSScreen.main?.visibleFrame ?? NSRect(x:0,y:0,width:1360,height:890)
        window = NSWindow(contentRect:NSRect(x:0,y:0,width:min(1480,area.width-38),height:min(1000,area.height-54)),styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
        window.title = "Pigment"
        window.minSize = NSSize(width:910,height:650)
        window.center()
        window.setFrameAutosaveName("PigmentStudio")
        window.isReleasedWhenClosed=false
        web = StudioWindow(frame:.zero)
        web.uiDelegate=self
        web.navigationDelegate=self
        window.contentView=web
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        guard let root = Bundle.main.object(forInfoDictionaryKey:"StudioRoot") as? String else { fail(); return }
        server.executableURL=URL(fileURLWithPath:root+"/venv/bin/python")
        server.currentDirectoryURL=URL(fileURLWithPath:root)
        server.arguments=[root+"/studio_server.py","--app"]
        server.standardInput=input
        server.standardOutput=output
        server.terminationHandler={ _ in DispatchQueue.main.async { if !self.stopping { self.fail() } } }
        do { try server.run() } catch { fail();return }
        DispatchQueue.global().async {
            let data=self.output.fileHandleForReading.availableData
            guard let line=String(data:data,encoding:.utf8)?.trimmingCharacters(in:.whitespacesAndNewlines),
                  let url=URL(string:line), url.host=="127.0.0.1" else { return }
            DispatchQueue.main.async {
                self.endpoint=url
                self.web.load(URLRequest(url:url))
            }
        }
    }
    @objc func openPDF() { web.evaluateJavaScript("if (!document.querySelector('dialog').open) document.getElementById('open').click()") }
    @objc func reviewPrint() { web.evaluateJavaScript("if (!document.querySelector('dialog').open) document.getElementById('review').click()") }
    func fail(){
        if stopping { return }
        stopping=true
        let alert=NSAlert()
        alert.messageText="Couldn’t start Pigment"
        alert.informativeText="Check access to the Pigment source folder and its virtual environment. If the folder moved, run build_studio.sh from its new location."
        alert.runModal()
        NSApp.terminate(nil)
    }
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy)->Void){
        decisionHandler(action.request.url == endpoint ? .allow : .cancel)
    }
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let panel=NSOpenPanel()
        panel.allowedContentTypes=[.pdf]
        panel.beginSheetModal(for:window) { response in completionHandler(response == .OK ? panel.urls : nil) }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool{true}
    func applicationWillTerminate(_ notification:Notification){
        stopping=true
        input.fileHandleForWriting.closeFile()
    }
}
let app=NSApplication.shared
let controller=App()
app.setActivationPolicy(.regular)
app.delegate=controller
app.run()
