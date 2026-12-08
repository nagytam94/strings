// elesseg_wk.swift — a VALÓDI WKWebView-ban (ugyanaz a motor, mint az appban) lerendereli a kártya szövegét több nagyításnál.
// Az elesseg_proba.py fordítja és futtatja; a képeket ő méri. Nem az app, nem a valódi adat: ideiglenes szerverre néz.
//
// Miért nem Playwright-WebKit: az a fej nélküli képernyőkép a réteg-fa festését adja, nem a kompozitor raszterét, ezért a
// „kompozit réteg 1× raszterből skálázza a szöveget” hibát nem mutatja. Itt a WKWebView.cacheDisplay a megjelenített réteg-fát
// rajzolja ki — ez a hibát mutatja. Az ablak teljesen átlátszó (alpha 0), de a képernyőn van (különben a WebKit „takartnak” veszi,
// és a rAF-animáció meg sem indul); nem fogad egeret, nem aktiválja az alkalmazást.
//
// Használat: elesseg_wk <url> <kimeneti-előtag>   →   <előtag>_nyugalom_z<z>.png, <előtag>_vege.png, és sorok: "kep <fájl>"
import Cocoa
import WebKit

let args = CommandLine.arguments
guard args.count >= 3, URL(string: args[1]) != nil else { print("használat: elesseg_wk <url> <előtag>"); exit(2) }
let url = URL(string: args[1])!
let elo = args[2]
let nagyitasok: [Double] = [1.5, 2, 3]

final class Futo: NSObject, WKNavigationDelegate {
    var wv: WKWebView!
    var ablak: NSWindow!

    func indit() {
        let k = WKWebViewConfiguration()
        k.websiteDataStore = WKWebsiteDataStore.nonPersistent()
        wv = WKWebView(frame: NSRect(x: 0, y: 0, width: 1360, height: 860), configuration: k)
        wv.navigationDelegate = self
        // mint az app: átlátszó háttér (RedString.swift)
        if wv.responds(to: NSSelectorFromString("_setDrawsBackground:")) { wv.setValue(false, forKey: "drawsBackground") }
        ablak = NSWindow(contentRect: NSRect(x: 40, y: 40, width: 1360, height: 860), styleMask: [.borderless], backing: .buffered, defer: false)
        ablak.contentView = wv
        ablak.alphaValue = 0
        ablak.ignoresMouseEvents = true
        ablak.orderFrontRegardless()
        wv.load(URLRequest(url: url))
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) { Task { await fut() } }

    func js(_ s: String) async -> Any? {
        await withCheckedContinuation { c in
            wv.callAsyncJavaScript(s, arguments: [:], in: nil, in: .page) { r in
                switch r {
                case .success(let v): c.resume(returning: v)
                case .failure(let e): print("js-hiba \(e)"); c.resume(returning: nil)
                }
            }
        }
    }

    func varj(_ ms: Int) async { try? await Task.sleep(nanoseconds: UInt64(ms) * 1_000_000) }

    func kartyaRect() async -> [Double] {
        let r = await js("const r = document.querySelector('.k').getBoundingClientRect(); return [r.left + 2, r.top + 2, r.width - 4, r.height - 4];")
        return (r as? [Any])?.compactMap { ($0 as? NSNumber)?.doubleValue } ?? [0, 0, 100, 100]
    }

    func kep(_ nev: String) async {
        let r = await kartyaRect()
        let b = wv.bounds
        guard let rep = wv.bitmapImageRepForCachingDisplay(in: b) else { print("hiba nincs-rep"); return }
        wv.cacheDisplay(in: b, to: rep)
        let k = Double(rep.pixelsWide) / Double(b.width)
        guard let cg = rep.cgImage?.cropping(to: CGRect(x: r[0] * k, y: r[1] * k, width: r[2] * k, height: r[3] * k)) else { print("hiba vagas"); return }
        try? NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: nev))
        print("kep \(nev) dpr=\(k)")
    }

    func fut() async {
        await varj(1500)
        _ = await js("window.__A = (await import('/js/allapot.js')).A; window.__R = await import('/js/rajz.js'); return 1")
        for z in nagyitasok {   // nyugalom: közvetlen állítás, egész képpontos eltolás
            _ = await js("window.__A.nezet = { z: \(z), tx: 60, ty: 40 }; window.__R.nezetAlkalmaz(); return 1")
            await varj(600)
            await kep("\(elo)_nyugalom_z\(z).png")
        }
        // a valódi (rAF-os) nagyítási animáció: z = 1 → 3, a vége után a kártya szövege
        _ = await js("window.__A.nezet = { z: 1, tx: 60, ty: 40 }; window.__R.nezetAlkalmaz(); return 1")
        await varj(600)
        _ = await js("window.__R.nezetMozgat({ z: 3, tx: 60, ty: 40 }); return 1")
        await varj(1500)
        let megy = await js("return window.__R.nezetMozog()")
        print("mozog-a-vegen \((megy as? NSNumber)?.intValue ?? -1)")
        await kep("\(elo)_vege.png")
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let futo = Futo()
DispatchQueue.main.async { futo.indit() }
DispatchQueue.main.asyncAfter(deadline: .now() + 60) { print("hiba időkorlát"); exit(3) }
app.run()
