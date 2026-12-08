// racs_ido_wk.swift — a pöttyrács KÉPKOCKA-IDEJE a VALÓDI WKWebView-ban (ugyanaz a motor, mint az appban).
// A racs_ido_proba.py fordítja és futtatja. Ideiglenes szerverre néz (nem az app, nem a valódi adat). Az ablak átlátszó (alpha 0),
// de a képernyőn van (különben a WebKit takartnak veszi, és a rAF nem fut); nem fogad egeret.
//
// Használat: racs_ido_wk <url> <szélesség> <magasság> <mérő.js> <mód,mód,…> <időlépés-ms> <kártyák 1|0> <ismétlés>
// Kimenet soronként: "meres <json>" (a mérő JS eredménye), "ablak <kért> <tényleges>", "hiba …".
import Cocoa
import WebKit

let args = CommandLine.arguments
guard args.count >= 9, URL(string: args[1]) != nil, Double(args[2]) != nil, Double(args[3]) != nil else {
    print("használat: racs_ido_wk <url> <szél> <mag> <mérő.js> <módok> <ms> <kártyák> <ismétlés>"); exit(2)
}
let url = URL(string: args[1])!
let ablSz = Double(args[2])!
let ablMa = Double(args[3])!
let merojs = (try? String(contentsOfFile: args[4], encoding: .utf8)) ?? ""
let modok = args[5].split(separator: ",").map(String.init)
let ms = Int(args[6]) ?? 2500
let kartya = args[7] != "0"
let ismetles = Int(args[8]) ?? 1
let allasok: [(String, Double)] = [("zoom", 1), ("pasztaz", 0.5), ("pasztaz", 1), ("pasztaz", 3)]

final class Futo: NSObject, WKNavigationDelegate {
    var wv: WKWebView!
    var ablak: NSWindow!

    func indit() {
        let k = WKWebViewConfiguration()
        k.websiteDataStore = WKWebsiteDataStore.nonPersistent()
        wv = WKWebView(frame: NSRect(x: 0, y: 0, width: ablSz, height: ablMa), configuration: k)
        wv.navigationDelegate = self
        if wv.responds(to: NSSelectorFromString("_setDrawsBackground:")) { wv.setValue(false, forKey: "drawsBackground") }
        ablak = NSWindow(contentRect: NSRect(x: 0, y: 0, width: ablSz, height: ablMa), styleMask: [.borderless], backing: .buffered, defer: false)
        ablak.contentView = wv
        ablak.alphaValue = 0
        ablak.ignoresMouseEvents = true
        ablak.orderFrontRegardless()
        wv.load(URLRequest(url: url))
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) { Task { await fut() } }

    func js(_ s: String, _ a: [String: Any] = [:]) async -> Any? {
        await withCheckedContinuation { c in
            wv.callAsyncJavaScript(s, arguments: a, in: nil, in: .page) { r in
                switch r {
                case .success(let v): c.resume(returning: v)
                case .failure(let e): print("hiba js \(e)"); c.resume(returning: nil)
                }
            }
        }
    }

    func varj(_ ms: Int) async { try? await Task.sleep(nanoseconds: UInt64(ms) * 1_000_000) }

    func fut() async {
        await varj(1500)
        _ = await js(merojs + "; return 1")
        let tenyleges = await js("const t = document.querySelector('#tabla'); return [t.clientWidth, t.clientHeight]") as? [Any]
        print("ablak \(Int(ablSz))x\(Int(ablMa)) \(tenyleges ?? [])")
        for _ in 0..<ismetles {              // a módok váltakozva (A/B/A/B): a gép terhelés-sodródása mindkettőt egyformán éri
            for (mozgas, z) in allasok {
                for mod in modok {
                    let r = await js("return JSON.stringify(await window.__racsMeres({ mod, mozgas, z, ms, kartya }))",
                                     ["mod": mod, "mozgas": mozgas, "z": z, "ms": ms, "kartya": kartya])
                    if let s = r as? String { print("meres \(s)") }
                    await varj(300)
                }
            }
        }
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let futo = Futo()
DispatchQueue.main.async { futo.indit() }
DispatchQueue.main.asyncAfter(deadline: .now() + 300) { print("hiba időkorlát"); exit(3) }
app.run()
