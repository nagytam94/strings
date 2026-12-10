// Strings — natív macOS-burkoló (AppKit + WebKit, egy fájl, Xcode-projekt nélkül).
// Elindítja (vagy felismeri) a helyi szervert, és egy saját ablakban megmutatja a felületét.
//
// Beállítás: a bundle Contents/Resources/beallitas.json fájljából
//   (a repo és a python utakban: @bundle = a Resources mappa, @arch = arm64 / x86_64)
//   {"repo": "<abszolút út>", "port": 8896, "port_felhasznalonkent": false, "python": ["…"], "szerver": ["-m", "redstring.szerver"]}
//   port_felhasznalonkent: igaz → a port 8896 + uid % 1000 (több fiókos Macen mindenkinek külön; a belső build hamis: 8896)
// Környezeti felülírás (a próbához): REDSTRING_PORT, REDSTRING_REPO, REDSTRING_MAPPA (a gyerek örökli),
// REDSTRING_SZERVER (a "szerver" argumentumlista helyett EGY szkript abszolút útja),
// REDSTRING_NAPLOMAPPA (a szerver naplójának mappája; alap: ~/Library/Logs/RedString — a próbák ideiglenesbe irányítják).
// Indítási kapcsoló: --rejtve  (nem tesz ki ablakot, nem aktiválódik — a gépi próbához).
// Híd: felület → app: `webkit.messageHandlers.redstring.postMessage({tett: "fajlValaszt", …})` (válasszal);
//   app → felület: `window.redstring.ejtes({utak, x, y})` a Finderből ejtett fájlokra. Csak --rejtve alatt, a próbához:
//   REDSTRING_PROBA_FAJLOK (kettősponttal elválasztott utak: a fájlválasztó „válasza”) ·
//   REDSTRING_PROBA_EJTES ("x,y:/ut1:/ut2" — az oldal betöltése után egy hamis húzás-információval hívja a valódi
//   ejtés-kezelőt; "szoveg" — nem fájl-húzás: a döntés a stderr-re megy) ·
//   REDSTRING_PROBA_MINDKIJELOL ("1" — az oldal elkészülte után a VALÓDI ⌘A menü-akciót futtatja; "szerkeszt" —
//   előbb egy kártya-szövegmezőt szerkesztésbe tesz; "masik" — egy képernyőn kívüli, átlátszó segédablak szövegmezővel a
//   kulcsablak; "dontes" — a döntő feltétel három esete közvetlenül; az ágat és a kijelölés számait a stderr-re írja) ·
//   REDSTRING_PROBA_FRISSITES (<verzió>, pl. "0.4.4.1" — rejtett módban IS: az oldal betöltése után egyszer, ~3 mp késleltetéssel
//   ugyanazt a belső `frissites(verzio:)` függvényt hívja, mintha a felület a híd `frissites` tettjét küldte volna — ugyanazok az
//   ellenőrzések (regex, szigorúan újabb verzió, „folyamatban” jelző, a mappa és a zip megléte), a függő frissítés + kilépés út;
//   a választ a stderr-re írja. Biztonság: a környezeti változót csak az indító (a helyi felhasználó) állíthatja, a weboldal nem
//   éri el, ezért új támadási felületet nem nyit; a függvény ugyanúgy csak a saját, szerver-ellenőrzött frissites/<v>/ mappából dolgozik).

import Cocoa
import WebKit
import Darwin
import CryptoKit

// MARK: - Beállítás

struct Beallitas {
    var repo: String
    var port: Int
    var portFelhasznalonkent: Bool = false
    var python: [String]
    var szerver: [String]
}

/// A futó gép architektúrája (`uname -m`-mel egyező; Rosettán futó x86_64 folyamatban "x86_64").
func gepArch() -> String {
    var u = utsname()
    uname(&u)
    return withUnsafePointer(to: &u.machine) {
        $0.withMemoryRebound(to: CChar.self, capacity: Int(_SYS_NAMELEN)) { String(cString: $0) }
    }
}

/// A beállításbeli út előtagjainak feloldása: @bundle = a bundle Resources mappája, @arch = a gép architektúrája.
func feloldUt(_ s: String) -> String {
    var r = s
    if r.contains("@bundle") { r = r.replacingOccurrences(of: "@bundle", with: Bundle.main.resourcePath ?? "") }
    if r.contains("@arch") { r = r.replacingOccurrences(of: "@arch", with: gepArch()) }
    return r
}

/// Az xcode-select -p rc=0-e (a /usr/bin/python3 csonk csak akkor valódi Python, ha van Command Line Tools).
func cltVan() -> Bool {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/usr/bin/xcode-select")
    p.arguments = ["-p"]
    p.standardOutput = FileHandle.nullDevice
    p.standardError = FileHandle.nullDevice
    do { try p.run() } catch { return false }
    p.waitUntilExit()
    return p.terminationStatus == 0
}

/// A Python legalább 3.9-es-e (a szerver ezt igényli)? Időkorlátos: egy lógó/hibás futtatható nem akasztja meg az indítást.
func pythonVerzioJo(_ ut: String, idokorlat: TimeInterval = 5) -> Bool {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: ut)
    p.arguments = ["-c", "import sys; sys.exit(sys.version_info < (3, 9))"]
    p.standardOutput = FileHandle.nullDevice
    p.standardError = FileHandle.nullDevice
    p.standardInput = FileHandle.nullDevice
    var env = ProcessInfo.processInfo.environment
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    p.environment = env
    let kesz = DispatchSemaphore(value: 0)
    p.terminationHandler = { _ in kesz.signal() }
    do { try p.run() } catch { return false }
    if kesz.wait(timeout: .now() + idokorlat) == .timedOut {
        p.terminate()
        return false
    }
    return p.terminationStatus == 0
}

/// Az első használható Python a listából: létezik, futtatható, ≥ 3.9 (a túl régit kihagyja). A /usr/bin/python3 csak
/// xcode-select -p rc=0 esetén jó.
func valasztPython(_ lista: [String]) -> String? {
    for ut in lista where FileManager.default.isExecutableFile(atPath: ut) {
        if ut == "/usr/bin/python3" && !cltVan() { continue }
        if !pythonVerzioJo(ut) { continue }
        return ut
    }
    return nil
}

func betoltBeallitas() -> Beallitas {
    var b = Beallitas(repo: "", port: 8896,
                      python: ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"],
                      szerver: ["-m", "redstring.szerver"])
    if let mappa = Bundle.main.resourcePath,
       let adat = FileManager.default.contents(atPath: mappa + "/beallitas.json"),
       let obj = (try? JSONSerialization.jsonObject(with: adat)) as? [String: Any] {
        if let r = obj["repo"] as? String { b.repo = r }
        if let p = obj["port"] as? Int { b.port = p }
        if let f = obj["port_felhasznalonkent"] as? Bool { b.portFelhasznalonkent = f }
        if let py = obj["python"] as? [String] { b.python = py }
        if let sz = obj["szerver"] as? [String] { b.szerver = sz }
    }
    let env = ProcessInfo.processInfo.environment
    if b.portFelhasznalonkent { b.port += Int(getuid()) % 1000 }    // több fiókos Mac: felhasználónként külön port
    if let s = env["REDSTRING_PORT"], let p = Int(s), (1...65535).contains(p) { b.port = p }
    if let r = env["REDSTRING_REPO"], !r.isEmpty { b.repo = r }
    if let sz = env["REDSTRING_SZERVER"], !sz.isEmpty { b.szerver = [sz] }
    b.repo = feloldUt(b.repo)
    b.python = b.python.map(feloldUt)
    return b
}

func homeMappa() -> String {
    if let h = ProcessInfo.processInfo.environment["HOME"], !h.isEmpty { return h }
    return NSHomeDirectory()
}

// MARK: - Hitelesítés (a publikus build: port_felhasznalonkent)
//
// Az app induláskor egy véletlen kulcsot tart a ~/Library/Application Support/Strings/kulcs fájlban (0600, a mappa 0700).
// A saját szervere ezt a fájlt olvassa (--kulcs-fajl): minden kérés (az /api/egeszseg kivételével) csak a kulcsból származó
// sütivel megy át, amit az app a betöltés ELŐTT tesz a WKWebView-ba (HttpOnly, SameSite=Strict). Egy már futó szervert
// az app csak akkor vesz át, ha egy friss nonce-ra HMAC(kulcs, nonce)-szal felel — a másik fiók kiszámítható porton
// álló szervere a kulcsot nem ismeri, ezért nem tud megszemélyesíteni.

let sutiNev = "strings_kulcs"

func kulcsUt() -> String { homeMappa() + "/Library/Application Support/Strings/kulcs" }

/// A kulcsfájl szövege, ha saját tulajdonú közönséges fájl, legalább 32 karakter (a hozzáférést 0600-ra állítja).
func kulcsOlvas(_ ut: String) -> String? {
    let fd = open(ut, O_RDONLY | O_NOFOLLOW)
    if fd < 0 { return nil }
    defer { close(fd) }
    var st = stat()
    guard fstat(fd, &st) == 0, (st.st_mode & S_IFMT) == S_IFREG, st.st_uid == getuid() else { return nil }
    if st.st_mode & 0o077 != 0 { fchmod(fd, 0o600) }
    var puffer = [UInt8](repeating: 0, count: 4096)
    let n = read(fd, &puffer, puffer.count)
    guard n > 0 else { return nil }
    let szoveg = String(decoding: puffer[0..<n], as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
    return szoveg.count >= 32 ? szoveg : nil
}

func veletlenHex(_ bajt: Int) -> String? {
    var b = [UInt8](repeating: 0, count: bajt)
    guard SecRandomCopyBytes(kSecRandomDefault, bajt, &b) == errSecSuccess else { return nil }
    return b.map { String(format: "%02x", $0) }.joined()
}

/// A kulcs; ha még nincs, létrehozza (32 véletlen bájt hexában). nil: nem sikerült (a hívó hibát mutat).
/// Atomikus és verseny-biztos: a kulcs egy teljes tartalmú ideiglenes fájlban készül (O_CREAT|O_EXCL, 0600), majd
/// `link(2)`-kel kerül a végleges névre — a link létező célra EEXIST-tel hibázik, így két egyidejű első indítás közül az egyik
/// létrehoz, a másik BEOLVASSA a nyertes kulcsát. Létező fájlt sosem törlünk és nem írunk felül (a sérült / idegen jogú régi
/// fájl hangos hiba, nem csendes csere: a tulajdonos döntse el).
func kulcsBiztosit() -> String? {
    let ut = kulcsUt()
    let mappa = (ut as NSString).deletingLastPathComponent
    try? FileManager.default.createDirectory(atPath: mappa, withIntermediateDirectories: true,
                                             attributes: [.posixPermissions: 0o700])
    chmod(mappa, 0o700)
    if let k = kulcsOlvas(ut) { return k }
    guard let uj = veletlenHex(32) else { return nil }
    let tmp = ut + ".\(getpid()).tmp"
    unlink(tmp)   // CSAK a saját (pid-es) ideiglenes nevünk maradéka
    let fd = open(tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0o600)
    if fd < 0 { return nil }
    defer { unlink(tmp) }
    let bajtok = Array(uj.utf8)
    let irt = write(fd, bajtok, bajtok.count)
    close(fd)
    guard irt == bajtok.count else { return nil }
    if link(tmp, ut) == 0 { return uj }
    return errno == EEXIST ? kulcsOlvas(ut) : nil
}

func hmacHex(_ kulcs: String, _ uzenet: String) -> String {
    let mac = HMAC<SHA256>.authenticationCode(for: Data(uzenet.utf8), using: SymmetricKey(data: Data(kulcs.utf8)))
    return mac.map { String(format: "%02x", $0) }.joined()
}

/// A süti értéke (a szerver `suti_ertek`-jével egyező): a kulcsból származtatott, nem maga a kulcs.
func sutiErtek(_ kulcs: String) -> String { hmacHex(kulcs, "strings-suti-v1") }

// MARK: - Egészség-lekérés (nyers socket: külön tudja a „nincs ott semmi” és a „más válaszol” esetet)

enum PortAllapot {
    case sajat      // a Strings szervere válaszol
    case foglalt    // a kapcsolat felépül, de a válasz nem a miénk
    case masFelhasznalo   // Strings-szerver, de MÁSIK felhasználóé (más uid): nem a mienk, nem töltjük be
    case szabad     // senki sem figyel a porton
}

struct HttpValasz {
    var csatlakozott: Bool
    var statusz: Int?
    var torzs: Data?
}

private func fejlecVege(_ b: [UInt8]) -> Int? {
    if b.count < 4 { return nil }
    for i in 0...(b.count - 4) where b[i] == 13 && b[i + 1] == 10 && b[i + 2] == 13 && b[i + 3] == 10 {
        return i
    }
    return nil
}

/// (státusz, törzs, teljes-e): a státusz a fejlécből, a „teljes” a Content-Length szerint.
private func ertelmez(_ b: [UInt8]) -> (Int, Data, Bool)? {
    guard let v = fejlecVege(b) else { return nil }
    let fejlec = String(decoding: b[0..<v], as: UTF8.self)
    let sorok = fejlec.components(separatedBy: "\r\n")
    guard let elso = sorok.first else { return nil }
    let reszek = elso.split(separator: " ")
    guard reszek.count >= 2, let statusz = Int(reszek[1]) else { return nil }
    var hossz: Int?
    for s in sorok.dropFirst() {
        let kisbetus = s.lowercased()
        if kisbetus.hasPrefix("content-length:") {
            hossz = Int(s.dropFirst("content-length:".count).trimmingCharacters(in: .whitespaces))
        }
    }
    let torzs = Data(b[(v + 4)...])
    let teljes = hossz.map { torzs.count >= $0 } ?? false
    return (statusz, torzs, teljes)
}

func httpGet(port: Int, ut: String, idokorlatMs: Int) -> HttpValasz {
    let vege = Date().addingTimeInterval(Double(idokorlatMs) / 1000)
    func hatralevoMs() -> Int32 { Int32(max(0, vege.timeIntervalSinceNow * 1000)) }

    let fd = socket(AF_INET, SOCK_STREAM, 0)
    if fd < 0 { return HttpValasz(csatlakozott: false, statusz: nil, torzs: nil) }
    defer { close(fd) }
    var nincsSigpipe: Int32 = 1
    setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &nincsSigpipe, socklen_t(MemoryLayout<Int32>.size))
    _ = fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK)

    var cim = sockaddr_in()
    cim.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
    cim.sin_family = sa_family_t(AF_INET)
    cim.sin_port = UInt16(port).bigEndian
    cim.sin_addr.s_addr = inet_addr("127.0.0.1")
    let r = withUnsafePointer(to: &cim) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
            connect(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
        }
    }
    if r != 0 {
        if errno != EINPROGRESS { return HttpValasz(csatlakozott: false, statusz: nil, torzs: nil) }
        var pfd = pollfd(fd: fd, events: Int16(POLLOUT), revents: 0)
        let p = poll(&pfd, 1, hatralevoMs())
        if p == 0 { return HttpValasz(csatlakozott: true, statusz: nil, torzs: nil) }   // nem válaszol: foglalt
        if p < 0 { return HttpValasz(csatlakozott: false, statusz: nil, torzs: nil) }
        var hiba: Int32 = 0
        var hl = socklen_t(MemoryLayout<Int32>.size)
        getsockopt(fd, SOL_SOCKET, SO_ERROR, &hiba, &hl)
        if hiba != 0 { return HttpValasz(csatlakozott: false, statusz: nil, torzs: nil) }
    }

    let kereses = "GET \(ut) HTTP/1.1\r\nHost: 127.0.0.1:\(port)\r\nAccept: application/json\r\nConnection: close\r\n\r\n"
    let bajtok = Array(kereses.utf8)
    if send(fd, bajtok, bajtok.count, 0) < 0 { return HttpValasz(csatlakozott: true, statusz: nil, torzs: nil) }

    var puffer: [UInt8] = []
    var tmp = [UInt8](repeating: 0, count: 16384)
    while puffer.count < 1_000_000 {
        var pfd = pollfd(fd: fd, events: Int16(POLLIN), revents: 0)
        if poll(&pfd, 1, hatralevoMs()) <= 0 { break }
        let n = recv(fd, &tmp, tmp.count, 0)
        if n <= 0 { break }
        puffer.append(contentsOf: tmp[0..<n])
        if let (_, _, teljes) = ertelmez(puffer), teljes { break }
    }
    if let (statusz, torzs, _) = ertelmez(puffer) {
        return HttpValasz(csatlakozott: true, statusz: statusz, torzs: torzs)
    }
    return HttpValasz(csatlakozott: true, statusz: nil, torzs: nil)
}

/// `szigoruUid`: a szerver uid-ja KÖTELEZŐ (a publikus build; a régi, uid-t nem küldő szerver ott nem „sajat”).
/// Egyébként (belső build) a hiányzó uid elfogadott, a MÁS uid viszont sosem.
func portAllapot(_ port: Int, szigoruUid: Bool = false, kulcs: String? = nil) -> PortAllapot {
    let nonce = kulcs != nil ? (veletlenHex(16) ?? "") : ""
    let ut = kulcs != nil ? "/api/egeszseg?nonce=\(nonce)" : "/api/egeszseg"
    let v = httpGet(port: port, ut: ut, idokorlatMs: 1000)
    if !v.csatlakozott { return .szabad }
    if v.statusz == 200, let t = v.torzs,
       let j = (try? JSONSerialization.jsonObject(with: t)) as? [String: Any],
       (j["app"] as? String) == "red-string" {
        if let k = kulcs {
            // hitelesített mód: csak az a szerver a miénk, amelyik a friss nonce-ra a kulccsal számolt bizonyítékot adja
            if !nonce.isEmpty, (j["bizonyitek"] as? String) == hmacHex(k, nonce) { return .sajat }
            if let uid = (j["uid"] as? NSNumber)?.intValue, uid != Int(getuid()) { return .masFelhasznalo }
            return .foglalt
        }
        if let uid = (j["uid"] as? NSNumber)?.intValue {
            return uid == Int(getuid()) ? .sajat : .masFelhasznalo
        }
        return szigoruUid ? .foglalt : .sajat
    }
    return .foglalt
}

// MARK: - Segédek

func htmlEsc(_ s: String) -> String {
    s.replacingOccurrences(of: "&", with: "&amp;")
        .replacingOccurrences(of: "<", with: "&lt;")
        .replacingOccurrences(of: ">", with: "&gt;")
        .replacingOccurrences(of: "\"", with: "&quot;")
}

func szinHex(_ hex: UInt32) -> NSColor {
    NSColor(srgbRed: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
            blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
}

let hatterAlap: UInt32 = 0xE0DBD2
let hatterKulcs = "RedStringHatter"

/// Az ablak háttere a legutóbb látott kinézet vászon-színe (a felület küldi: tett "hatter"), hogy sötét kinézetnél az
/// első kirajzolás előtt ne villanjon fel világos háttér. Rejtett módban (próba) nem olvas és nem ír tartós beállítást.
func hatterSzinBetolt(rejtve: Bool) -> NSColor {
    if !rejtve, let s = UserDefaults.standard.string(forKey: hatterKulcs), let v = hatterHexbol(s) { return szinHex(v) }
    return szinHex(hatterAlap)
}

/// "#RRGGBB" → szám (más alak nem fogadható el).
func hatterHexbol(_ s: String) -> UInt32? {
    guard s.count == 7, s.hasPrefix("#"), let v = UInt32(s.dropFirst(), radix: 16) else { return nil }
    return v
}

/// Munka a főszálra, a futásciklus MINDEN módjában (a terminateLater alatt is) — bármelyik szálról hívható.
func naMain(_ blokk: @escaping () -> Void) {
    let modok = [CFRunLoopMode.commonModes.rawValue, RunLoop.Mode.default.rawValue,
                 RunLoop.Mode.modalPanel.rawValue, RunLoop.Mode.eventTracking.rawValue] as CFArray
    CFRunLoopPerformBlock(CFRunLoopGetMain(), modok, blokk)
    CFRunLoopWakeUp(CFRunLoopGetMain())
}

// MARK: - A webnézet (fájl-ejtés) és a próba hamis húzás-információja

/// Egy fájl-URL abszolút útja a felületnek: NFC-ben (a macOS gyakran szétbontott NFD-t ad: „é” = e + ◌́), így a
/// JavaScript-oldali összehasonlítás és a szerver ugyanazt a szöveget látja, mint a billentyűzetről beírt út.
func utSzoveg(_ u: URL) -> String {
    ((u as NSURL).filePathURL?.path ?? u.path).precomposedStringWithCanonicalMapping
}

/// A Finderből ejtett fájlokat / mappákat az app veszi át (→ `window.redstring.ejtes`); minden más húzás (link, szöveg,
/// az oldalon belüli húzás) a WebKité marad, ahogy eddig.
final class RSWebView: WKWebView {
    var ejtesEngedett: () -> Bool = { false }
    var ejtesKezelo: ([String], CGPoint) -> Void = { _, _ in }
    private var fajlHuzas = false     // a húzás fájl-húzásként indult (a belépéstől a kilépésig)
    private var fajlEjtes = false     // az ejtést mi vettük át (a lezárást sem adjuk a WebKitnek)

    /// A vágólapon lévő FÁJL-URL-ek abszolút útjai; `nil`, ha nincs fájl-URL (link, szöveg, kép-adat → nem a miénk).
    static func fajlUtak(_ pb: NSPasteboard) -> [String]? {
        guard let urlek = pb.readObjects(forClasses: [NSURL.self],
                                         options: [.urlReadingFileURLsOnly: true]) as? [URL] else { return nil }
        let utak = urlek.compactMap { u -> String? in
            let ut = utSzoveg(u)
            return ut.hasPrefix("/") ? ut : nil
        }
        return utak.isEmpty ? nil : utak
    }

    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
        if Self.fajlUtak(sender.draggingPasteboard) != nil {
            fajlHuzas = true
            return ejtesEngedett() ? .copy : []
        }
        fajlHuzas = false
        return super.draggingEntered(sender)
    }

    override func draggingUpdated(_ sender: NSDraggingInfo) -> NSDragOperation {
        if fajlHuzas { return ejtesEngedett() ? .copy : [] }
        return super.draggingUpdated(sender)
    }

    override func draggingExited(_ sender: NSDraggingInfo?) {
        if fajlHuzas { fajlHuzas = false; return }
        super.draggingExited(sender)
    }

    override func prepareForDragOperation(_ sender: NSDraggingInfo) -> Bool {
        if fajlHuzas { return ejtesEngedett() }
        return super.prepareForDragOperation(sender)
    }

    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool {
        guard let utak = Self.fajlUtak(sender.draggingPasteboard) else {
            fajlHuzas = false
            return super.performDragOperation(sender)
        }
        fajlHuzas = false
        fajlEjtes = true
        guard ejtesEngedett() else { return false }
        // a húzás helye ablak-koordinátában (bal alsó origó) → a webnézet bal felső sarkától számolt CSS-képpont
        let p = convert(sender.draggingLocation, from: nil)
        ejtesKezelo(utak, CGPoint(x: p.x, y: isFlipped ? p.y : bounds.height - p.y))
        return true
    }

    override func concludeDragOperation(_ sender: NSDraggingInfo?) {
        if fajlEjtes { fajlEjtes = false; return }
        super.concludeDragOperation(sender)
    }
}

/// Csak a próbához (--rejtve + REDSTRING_PROBA_EJTES): hamis húzás-információ egy saját vágólappal.
final class HamisHuzas: NSObject, NSDraggingInfo {
    let ablak: NSWindow
    let vagolap: NSPasteboard
    let hely: NSPoint
    init(ablak: NSWindow, vagolap: NSPasteboard, hely: NSPoint) { self.ablak = ablak; self.vagolap = vagolap; self.hely = hely }
    var draggingDestinationWindow: NSWindow? { ablak }
    var draggingSourceOperationMask: NSDragOperation { .copy }
    var draggingLocation: NSPoint { hely }
    var draggedImageLocation: NSPoint { hely }
    var draggedImage: NSImage? { nil }
    var draggingPasteboard: NSPasteboard { vagolap }
    var draggingSource: Any? { nil }
    var draggingSequenceNumber: Int { 1 }
    var draggingFormation: NSDraggingFormation = .default
    var animatesToDestination: Bool = false
    var numberOfValidItemsForDrop: Int = 1
    var springLoadingHighlight: NSSpringLoadingHighlight { .none }
    func resetSpringLoading() {}
    func slideDraggedImage(to screenPoint: NSPoint) {}
    func enumerateDraggingItems(options enumOpts: NSDraggingItemEnumerationOptions, for view: NSView?,
                                classes classArray: [AnyClass], searchOptions: [NSPasteboard.ReadingOptionKey: Any],
                                using block: @escaping (NSDraggingItem, Int, UnsafeMutablePointer<ObjCBool>) -> Void) {}
}

// MARK: - Az app

/// Csak a próbához: szegély nélküli ablak, ami kulcsablak lehet (a segédablak a ⌘A "másik ablak" ágának mérésére).
final class KulcsosAblak: NSWindow {
    override var canBecomeKey: Bool { true }
}

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply {
    let cfg = betoltBeallitas()
    let rejtve = CommandLine.arguments.contains("--rejtve")
    var ablak: NSWindow!
    var webView: RSWebView!
    var fajlPanelNyitva = false
    var probaEjtesLefutott = false
    var probaMindKijelolLefutott = false
    var probaKulcs: NSWindow?   // csak a próbához: a kulcsablak helyett (rejtett módban az app inaktív, nincs valódi kulcsablak)
    var mindKijelolUtan: ((String) -> Void)?   // csak a próbához: a menü-akció eredménye (az ág)
    var gyerek: Process?          // csak a SAJÁT gyerekfolyamat (külső szervert sosem állítunk le)
    var gyerekKilepett: DispatchSemaphore?   // a gyerek kilépésekor jelez (a Process.terminationHandler-ből)
    var leallitasFolyamatban = false
    var kulcs: String?             // a hitelesítő kulcs (csak a publikus buildben: port_felhasznalonkent)
    var mentesNelkulKilep = false  // a tulajdonos a „Kilépés mentés nélkül” gombot választotta
    var frissitesFolyamatban = false          // a „frissites” tett elfogadva, a kilépés még nem dőlt el (vagy már megy)
    var fuggoFrissites: (() -> Void)?         // a függő frissítés: a bootstrap indítása; CSAK a tényleges kilépéskor fut (leallitEsKilep)
    var probaFrissitesLefutott = false

    // MARK: Indulás

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.mainMenu = fomenu()

        let konfig = WKWebViewConfiguration()
        // --rejtve: a próba ne hagyjon tartós webes adatot a felhasználó mappájában
        if rejtve { konfig.websiteDataStore = WKWebsiteDataStore.nonPersistent() }
        konfig.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "redstring")
        webView = RSWebView(frame: .zero, configuration: konfig)
        webView.ejtesEngedett = { [unowned self] in self.sajatEredet(self.webView.url) }
        webView.ejtesKezelo = { [unowned self] utak, pont in self.ejtesAtad(utak, pont) }
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsMagnification = false
        if #available(macOS 13.3, *) { webView.isInspectable = true }   // a Web Inspector kapcsolója 13.3-tól van; az app 13.0-tól fut
        webView.underPageBackgroundColor = hatterSzinBetolt(rejtve: rejtve)
        if webView.responds(to: NSSelectorFromString("_setDrawsBackground:")) {
            webView.setValue(false, forKey: "drawsBackground")
        }

        ablak = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1360, height: 860),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable],
                         backing: .buffered, defer: false)
        ablak.title = "Strings"
        ablak.contentMinSize = NSSize(width: 800, height: 560)
        ablak.backgroundColor = hatterSzinBetolt(rejtve: rejtve)
        ablak.isReleasedWhenClosed = false
        ablak.contentView = webView
        ablak.center()

        if !rejtve {
            // (--rejtve alatt kimarad: a keret-megjegyzés azonnal a valódi beállításokba írna — a próba ne érintse)
            ablak.setFrameAutosaveName("RedStringFoablak")
            ablak.makeKeyAndOrderFront(nil)
            if #available(macOS 14.0, *) { NSApp.activate() } else { NSApp.activate(ignoringOtherApps: true) }
        }
        if cfg.portFelhasznalonkent {
            guard let k = kulcsBiztosit() else {
                hibaOldal("A helyi hitelesítő kulcs nem hozható létre (\(kulcsUt())). Ellenőrizd, hogy a saját könyvtárad írható-e; ha a fájl sérült, töröld, és indítsd újra az appot.", naplo: nil)
                return
            }
            kulcs = k
        }
        indit()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    /// 1. már fut a szerver · 2. foglalt a port · 3. saját gyerekfolyamat · 4. betöltés
    func indit() {
        let port = cfg.port
        DispatchQueue.global(qos: .userInitiated).async {
            let allapot = portAllapot(port, szigoruUid: self.cfg.portFelhasznalonkent, kulcs: self.kulcs)
            DispatchQueue.main.async {
                switch allapot {
                case .sajat:
                    self.betoltOldal()
                case .masFelhasznalo:
                    self.hibaOldal("A \(port)-os porton egy MÁSIK felhasználó Strings-szervere fut (más uid) — az nem a tied, ezért nem töltöm be. Kérd meg, hogy lépjen ki a Stringsből, vagy indítsd a sajátodat másik porton (REDSTRING_PORT).", naplo: nil)
                case .foglalt:
                    self.hibaOldal(self.kulcs != nil
                        ? "A \(port)-os port foglalt egy másik programtól (vagy a Strings egy régi példányától, ami nem tudta igazolni magát) — ezért nem töltöm be. Lépj ki a Stringsből / zárd be, ami a portot használja, majd indítsd újra."
                        : "A \(port)-os port foglalt, és nem a Strings szervere válaszol rajta.", naplo: nil)
                case .szabad:
                    self.gyerekIndit()
                }
            }
        }
    }

    func naploMappa() -> String {
        if let m = ProcessInfo.processInfo.environment["REDSTRING_NAPLOMAPPA"], !m.isEmpty { return m }
        return homeMappa() + "/Library/Logs/RedString"
    }

    func naploUt() -> String { naploMappa() + "/szerver.log" }

    func naploMegnyit() -> FileHandle? {
        let mappa = naploMappa()
        try? FileManager.default.createDirectory(atPath: mappa, withIntermediateDirectories: true)
        let fd = open(naploUt(), O_WRONLY | O_CREAT | O_APPEND, 0o644)
        if fd < 0 { return nil }
        return FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    }

    func naploUtolso(_ sorok: Int) -> String? {
        guard let fh = FileHandle(forReadingAtPath: naploUt()) else { return nil }
        defer { try? fh.close() }
        let meret = (try? fh.seekToEnd()) ?? 0
        try? fh.seek(toOffset: meret > 32768 ? meret - 32768 : 0)
        let adat = (try? fh.readToEnd()) ?? Data()
        let szoveg = String(decoding: adat, as: UTF8.self)
        let lista = szoveg.split(separator: "\n", omittingEmptySubsequences: true).suffix(sorok)
        return lista.isEmpty ? nil : lista.joined(separator: "\n")
    }

    func gyerekIndit() {
        let port = cfg.port
        guard !cfg.repo.isEmpty, FileManager.default.fileExists(atPath: cfg.repo) else {
            hibaOldal("A szerver repója nincs beállítva, vagy nem létezik: „\(cfg.repo)”.", naplo: nil)
            return
        }
        guard let python = valasztPython(cfg.python) else {
            hibaOldal("Python kell: telepítsd a Command Line Tools-t (xcode-select --install), vagy töltsd le a kész appot. (Nincs használható Python a helyeken: \(cfg.python.joined(separator: ", ")).)", naplo: nil)
            return
        }
        if gyerek?.isRunning != true {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: python)
            p.arguments = cfg.szerver + ["--port", String(port), "--szulo-pid", String(getpid())]
                + (kulcs != nil ? ["--kulcs-fajl", kulcsUt()] : [])
            p.currentDirectoryURL = URL(fileURLWithPath: cfg.repo)
            var env = ProcessInfo.processInfo.environment
            env["PYTHONPATH"] = cfg.repo
            env["PYTHONDONTWRITEBYTECODE"] = "1"    // MINDEN Pythonnál: ne írjon __pycache__-t az (aláírt) bundle-be
            if let res = Bundle.main.resourcePath, python.hasPrefix(res + "/") {
                // beépített Python: a bundle írásvédett lehet, a felhasználói site-ot sem húzzuk be
                env["PYTHONNOUSERSITE"] = "1"
            }
            p.environment = env
            p.standardInput = FileHandle.nullDevice
            let kilepett = DispatchSemaphore(value: 0)
            p.terminationHandler = { _ in kilepett.signal() }
            if let naplo = naploMegnyit() {
                p.standardOutput = naplo
                p.standardError = naplo
            }
            do {
                try p.run()
            } catch {
                hibaOldal("A szerver indítása nem sikerült: \(error.localizedDescription)", naplo: naploUtolso(20))
                return
            }
            gyerek = p
            gyerekKilepett = kilepett
        }
        guard let figyelt = gyerek else { return }
        DispatchQueue.global(qos: .userInitiated).async {
            let hatar = Date().addingTimeInterval(8)
            var felJott = false
            while Date() < hatar {
                if portAllapot(port, szigoruUid: self.cfg.portFelhasznalonkent, kulcs: self.kulcs) == .sajat { felJott = true; break }
                if !figyelt.isRunning { break }
                Thread.sleep(forTimeInterval: 0.1)
            }
            DispatchQueue.main.async {
                if felJott {
                    self.betoltOldal()
                } else {
                    self.hibaOldal("A szerver nem indult el (leállt, vagy 8 másodpercen belül nem válaszolt).",
                                   naplo: self.naploUtolso(20))
                }
            }
        }
    }

    func betoltOldal() {
        guard let url = URL(string: "http://127.0.0.1:\(cfg.port)/") else { return }
        guard let k = kulcs else { webView.load(URLRequest(url: url)); return }
        // hitelesített mód: a süti a betöltés ELŐTT kerül a webnézetbe (HttpOnly: a lap szkriptje nem látja; SameSite=Strict)
        let props: [HTTPCookiePropertyKey: Any] = [
            .name: sutiNev, .value: sutiErtek(k), .domain: "127.0.0.1", .path: "/",
            .sameSitePolicy: HTTPCookieStringPolicy.sameSiteStrict,
            HTTPCookiePropertyKey("HttpOnly"): "TRUE",
        ]
        guard let suti = HTTPCookie(properties: props) else {
            hibaOldal("A hitelesítő süti nem hozható létre.", naplo: nil)
            return
        }
        webView.configuration.websiteDataStore.httpCookieStore.setCookie(suti) { [weak self] in
            self?.webView.load(URLRequest(url: url))
        }
    }

    func hibaOldal(_ uzenet: String, naplo: String?) {
        if CommandLine.arguments.contains("--rejtve") {   // a próbához: a hibaoldal szövege az app kimenetén is látszik
            FileHandle.standardError.write(Data("próba-hibaoldal: \(uzenet)\n".utf8))
        }
        var html = "<!doctype html><meta charset=\"utf-8\"><title>Strings</title>"
        html += "<style>body{font:15px -apple-system,sans-serif;background:#E0DBD2;color:#2B2823;margin:48px;line-height:1.5}"
        html += "h1{font-size:20px;color:#B9112D}pre{background:rgba(43,40,35,.08);padding:12px;border-radius:8px;"
        html += "white-space:pre-wrap;font-size:12px}</style>"
        html += "<h1>A Strings nem indult el</h1><p>\(htmlEsc(uzenet))</p>"
        if let n = naplo {
            html += "<p>A szerver naplójának utolsó sorai:</p><pre>\(htmlEsc(n))</pre>"
        }
        webView.loadHTMLString(html, baseURL: nil)
    }

    // MARK: Navigáció

    func sajatEredet(_ url: URL?) -> Bool {
        guard let u = url else { return false }
        return u.scheme?.lowercased() == "http" && u.host == "127.0.0.1" && u.port == cfg.port
    }

    func kulsoMegnyitas(_ url: URL?) {
        guard let u = url, let s = u.scheme?.lowercased(), s == "http" || s == "https" else { return }
        NSWorkspace.shared.open(u)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let url = navigationAction.request.url
        // új ablak kérése (target=_blank): alapértelmezett böngésző
        guard let cel = navigationAction.targetFrame else {
            kulsoMegnyitas(url)
            decisionHandler(.cancel)
            return
        }
        // alkeret (beágyazott előnézet): szabad
        if !cel.isMainFrame {
            decisionHandler(.allow)
            return
        }
        // fő keret: a saját eredet, és a hibaoldal (loadHTMLString → about:blank)
        if sajatEredet(url) || url?.scheme?.lowercased() == "about" {
            decisionHandler(.allow)
            return
        }
        kulsoMegnyitas(url)
        decisionHandler(.cancel)
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        kulsoMegnyitas(navigationAction.request.url)
        return nil
    }

    // MARK: Híd

    /// A küldő keret a saját szerverünk főkerete? (más eredet / alkeret / hibaoldal üzenetét elutasítjuk)
    func sajatFokeret(_ uzenet: WKScriptMessage) -> Bool {
        let f = uzenet.frameInfo
        let o = f.securityOrigin
        return uzenet.webView === webView && f.isMainFrame
            && o.protocol.lowercased() == "http" && o.host == "127.0.0.1" && o.port == cfg.port
    }

    func userContentController(_ ucc: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard sajatFokeret(message) else { replyHandler(nil, "nem engedélyezett küldő"); return }
        guard let uz = message.body as? [String: Any], let tett = uz["tett"] as? String else {
            replyHandler(nil, "hibás üzenet: {tett: …} objektum kell"); return
        }
        switch tett {
        case "fajlValaszt":
            fajlValaszt(tobb: (uz["tobb"] as? Bool) ?? false, mappa: (uz["mappa"] as? Bool) ?? false, valasz: replyHandler)
        case "mappaValaszt":
            mappaValaszt(valasz: replyHandler)
        case "ujrainditas":
            ujraindit(valasz: replyHandler)
        case "frissites":
            frissites(verzio: uz["verzio"] as? String, valasz: replyHandler)
        case "hatter":
            guard let hex = uz["szin"] as? String, let v = hatterHexbol(hex) else { replyHandler(nil, "hibás szín"); return }
            ablak.backgroundColor = szinHex(v)
            webView.underPageBackgroundColor = szinHex(v)
            if !rejtve { UserDefaults.standard.set(hex, forKey: hatterKulcs) }
            replyHandler(true, nil)
        default:
            replyHandler(nil, "ismeretlen tett: \(tett)")
        }
    }

    /// A fájlválasztó. Rejtett módban nincs panel: a „választ” a REDSTRING_PROBA_FAJLOK adja.
    func fajlValaszt(tobb: Bool, mappa: Bool, valasz: @escaping (Any?, String?) -> Void) {
        if rejtve {
            var utak = (ProcessInfo.processInfo.environment["REDSTRING_PROBA_FAJLOK"] ?? "")
                .split(separator: ":").map(String.init).filter { $0.hasPrefix("/") }
            if !tobb { utak = Array(utak.prefix(1)) }
            valasz(utak, nil)
            return
        }
        if fajlPanelNyitva { valasz(nil, "a fájlválasztó már nyitva van"); return }
        fajlPanelNyitva = true
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = mappa
        panel.allowsMultipleSelection = tobb
        panel.canCreateDirectories = false
        panel.message = mappa ? "Válassz fájlt vagy mappát" : "Válassz fájlt"
        panel.beginSheetModal(for: ablak) { [self] valasz_ in
            fajlPanelNyitva = false
            valasz(valasz_ == .OK ? panel.urls.map { utSzoveg($0) } : [String](), nil)
        }
    }

    /// „Újraindítás most” (a mappa-csere után): egy különálló `sh` megvárja, amíg ez a folyamat (és a szervere) kilép, majd
    /// `open -n`-nel újra megnyitja a SAJÁT bundle-t; közben az app a megszokott úton kilép (a mentés-kérdés ott is él).
    /// Rejtett módban (próba) nem csinál semmit, csak igent mond.
    func ujraindit(valasz: @escaping (Any?, String?) -> Void) {
        if rejtve { valasz(true, nil); return }
        let szkript = "i=0; while kill -0 \"$1\" 2>/dev/null && [ $i -lt 300 ]; do sleep 0.2; i=$((i+1)); done; " +
                      "[ $i -lt 300 ] || exit 0; sleep 1; /usr/bin/open -n \"$2\""
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = ["-c", szkript, "sh", String(getpid()), Bundle.main.bundlePath]
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        do { try p.run() } catch { valasz(nil, "az újraindítás nem indítható"); return }
        valasz(true, nil)
        NSApp.terminate(nil)
    }

    /// „Frissítés és újraindítás”: a szerver (`POST /api/frissites/letolt`) már letöltötte és sha256-tal ellenőrizte a csomagot a
    /// `~/Library/Application Support/Strings/frissites/<verzió>/` mappába. A felülettől CSAK a verzió-szöveg jön (regexszel
    /// ellenőrizve; szigorúan újabb kell legyen a futónál; egyszerre egy frissítés), az utat ez a függvény építi maga; ellenőrzi, hogy
    /// ott van a SHA256SUMS és a zip. Aztán NEM indít azonnal: feljegyzi a függő frissítést (`fuggoFrissites`), és `NSApp.terminate`-et
    /// hív. A bootstrap (`bootstrap.sh --helyi <mappa> --var-kilepesre <saját pid> --cel <a bundle szülőmappája>`, kimenet:
    /// `frissites/naplo.txt`, hozzáfűzve, időbélyeges fejléccel) akkor indul, amikor a kilépés már eldőlt: `leallitEsKilep`,
    /// közvetlenül a `reply(toApplicationShouldTerminate: true)` előtt. Ha a kilépés elmarad (`mentesNemSikerult` →
    /// `reply(…: false)`), a függő frissítés törlődik (`fuggoFrissitesMegszakit`), és a felület `window.redstring.frissitesMegszakadt()`-et kap.
    /// A csere (idegen-bundle-, aláírás-, futó-példány-gát, visszaállítás) a bootstrapé: hibánál a régi marad.
    /// Rejtett módban (próba) csak a verzió-szöveget ellenőrzi, igent mond, és nem indít semmit (kivéve REDSTRING_PROBA_FRISSITES).
    func frissites(verzio: String?, valasz: @escaping (Any?, String?) -> Void) {
        guard let v = verzio, v.range(of: "^[0-9]+(\\.[0-9]+){1,3}$", options: .regularExpression) != nil else {
            valasz(nil, "hibás verzió"); return
        }
        if rejtve && ProcessInfo.processInfo.environment["REDSTRING_PROBA_FRISSITES"] == nil { valasz(true, nil); return }
        if frissitesFolyamatban { valasz(nil, "a frissítés már folyamatban van"); return }
        if leallitasFolyamatban { valasz(nil, "a kilépés már folyamatban van"); return }
        // a kért verzió szigorúan újabb legyen a futónál (numerikusan, tagonként)
        guard let mostani = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String,
              let ms = Self.verzioSzamok(mostani), let us = Self.verzioSzamok(v), Self.ujabb(us, ms) else {
            valasz(nil, "a kért verzió nem újabb a futónál"); return
        }
        let fm = FileManager.default
        let alap = homeMappa() + "/Library/Application Support/Strings/frissites"
        let mappa = alap + "/" + v
        let zip = mappa + "/Strings-\(v)-macos.zip"
        let sums = mappa + "/SHA256SUMS"
        func kozonseges(_ ut: String) -> Bool {      // közönséges fájl (nem szimlink, nem mappa)
            guard let a = try? fm.attributesOfItem(atPath: ut) else { return false }
            return (a[.type] as? FileAttributeType) == .typeRegular
        }
        guard kozonseges(zip), kozonseges(sums) else { valasz(nil, "a letöltött csomag nincs meg — töltsd le újra"); return }
        let bundle = Bundle.main.bundlePath
        guard (bundle as NSString).lastPathComponent == "Strings.app" else { valasz(nil, "a frissítés csak a Strings.app nevű telepítésre megy"); return }
        let cel = (bundle as NSString).deletingLastPathComponent
        let bootstrap = bundle + "/Contents/Resources/bootstrap.sh"
        guard kozonseges(bootstrap) else { valasz(nil, "a frissítő nincs a csomagban"); return }
        guard fm.isWritableFile(atPath: cel) else { valasz(nil, "a telepítési hely nem írható"); return }
        // A bootstrap INDÍTÁSA a tényleges kilépésre vár: itt csak feljegyezzük a függő frissítést (a naplót és a folyamatot a
        // `fuggoFrissitesIndit` nyitja / indítja, a leallitEsKilep-ből, közvetlenül a kilépés megerősítése előtt). Ha a kilépés
        // elmarad (Mégsem), a `fuggoFrissitesMegszakit` törli.
        let regi = mostani
        fuggoFrissites = {
            // a napló: hozzáfűzve (O_APPEND), a fájl a gyerek kimenete is; túl nagyra nőtt napló újrakezdődik
            let naplo = alap + "/naplo.txt"
            if let a = try? fm.attributesOfItem(atPath: naplo), let m = a[.size] as? NSNumber, m.intValue > 1_000_000 { try? fm.removeItem(atPath: naplo) }
            let fd = open(naplo, O_WRONLY | O_APPEND | O_CREAT, 0o600)
            guard fd >= 0 else {
                FileHandle.standardError.write(Data("frissítés: a napló nem nyitható meg, a frissítő nem indult\n".utf8)); return
            }
            let naploKezelo = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
            let ido = ISO8601DateFormatter().string(from: Date())
            naploKezelo.write(Data("=== \(ido) frissítés: \(regi) -> \(v) ===\n".utf8))
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/bin/bash")
            p.arguments = [bootstrap, "--helyi", mappa, "--var-kilepesre", String(getpid()), "--cel", cel]
            p.standardInput = FileHandle.nullDevice
            p.standardOutput = naploKezelo
            p.standardError = naploKezelo
            do { try p.run() } catch { naploKezelo.write(Data("[HIBA] a frissítő nem indítható\n".utf8)) }
        }
        frissitesFolyamatban = true
        valasz(true, nil)
        NSApp.terminate(nil)
    }

    /// Verzió-szöveg → négy szám (legfeljebb négy tag, a hiányzó 0); nem értelmezhető → nil.
    static func verzioSzamok(_ s: String) -> [Int]? {
        guard s.range(of: "^[0-9]+(\\.[0-9]+){0,3}$", options: .regularExpression) != nil else { return nil }
        let reszek = s.split(separator: ".")
        let tagok = reszek.compactMap { Int($0) }
        guard tagok.count == reszek.count else { return nil }
        return tagok + [Int](repeating: 0, count: 4 - tagok.count)
    }

    /// Szigorúan újabb-e `a` a `b`-nél (tagonként, numerikusan: 0.4.10 > 0.4.9).
    static func ujabb(_ a: [Int], _ b: [Int]) -> Bool {
        for (x, y) in zip(a, b) where x != y { return x > y }
        return false
    }

    /// A kilépés eldőlt (ez a hívás a `reply(toApplicationShouldTerminate: true)` előtt van): ha van függő frissítés, most indul
    /// a bootstrap — ő a `--var-kilepesre` miatt megvárja a pid kilépését (legfeljebb 60 mp, a mostantól számítva).
    func fuggoFrissitesIndit() {
        guard let indit = fuggoFrissites else { return }
        fuggoFrissites = nil
        indit()
    }

    /// A kilépés megszakadt (a mentés nem sikerült → `reply(…: false)`): a függő frissítés törlődik, a felület értesül.
    func fuggoFrissitesMegszakit() {
        guard fuggoFrissites != nil || frissitesFolyamatban else { return }
        fuggoFrissites = nil
        frissitesFolyamatban = false
        webView.evaluateJavaScript("window.redstring?.frissitesMegszakadt?.()") { _, _ in }
    }

    /// Csak a próbához (REDSTRING_PROBA_FRISSITES=<verzió>, rejtett módban is): az oldal betöltése után egyszer, ~3 mp késleltetéssel
    /// ugyanazt a `frissites(verzio:)` függvényt hívja, mintha a felület a híd tettjét küldte volna; a választ a stderr-re írja.
    func probaFrissitesIndit() {
        guard !probaFrissitesLefutott, sajatEredet(webView.url),
              let v = ProcessInfo.processInfo.environment["REDSTRING_PROBA_FRISSITES"] else { return }
        probaFrissitesLefutott = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 3.0) { [self] in
            FileHandle.standardError.write(Data("próba-frissítés: hívás \(v)\n".utf8))
            frissites(verzio: v) { ertek, hiba in
                FileHandle.standardError.write(Data("próba-frissítés: válasz=\(ertek.map { "\($0)" } ?? "nil") hiba=\(hiba ?? "nincs")\n".utf8))
            }
        }
    }

    /// A Beállítások „Mappa cseréje”: csak MAPPA választható (új mappa létrehozása is), egyetlen út a válasz. A szerver a
    /// választást még egyszer ellenőrzi (a saját könyvtáron belüli, saját tulajdonú mappa kell). Rejtett módban nincs panel:
    /// a „választ” a REDSTRING_PROBA_FAJLOK első útja.
    func mappaValaszt(valasz: @escaping (Any?, String?) -> Void) {
        if rejtve {
            let utak = (ProcessInfo.processInfo.environment["REDSTRING_PROBA_FAJLOK"] ?? "")
                .split(separator: ":").map(String.init).filter { $0.hasPrefix("/") }
            valasz(Array(utak.prefix(1)), nil)
            return
        }
        if fajlPanelNyitva { valasz(nil, "a fájlválasztó már nyitva van"); return }
        fajlPanelNyitva = true
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = true
        panel.prompt = "Választ"
        panel.message = "Válaszd ki az új adatmappát — a táblák átmásolódnak oda, a mostani mappa érintetlen marad"
        panel.beginSheetModal(for: ablak) { [self] valasz_ in
            fajlPanelNyitva = false
            valasz(valasz_ == .OK ? panel.urls.map { utSzoveg($0) } : [String](), nil)
        }
    }

    static let ejtesJS = """
        if (!(window.redstring && typeof window.redstring.ejtes === 'function')) { return false; }
        window.redstring.ejtes({utak: utak, x: x, y: y});
        return true;
        """

    /// Az ejtett utak átadása az oldalnak (x, y: CSS-képpont a webnézet bal felső sarkától). Nincs `ejtes` → semmi.
    func ejtesAtad(_ utak: [String], _ pont: CGPoint) {
        guard sajatEredet(webView.url) else { return }
        webView.callAsyncJavaScript(Self.ejtesJS, arguments: ["utak": utak, "x": Double(pont.x), "y": Double(pont.y)],
                                    in: nil, in: .page) { _ in }
    }

    /// Csak a próbához: az oldal betöltése után hamis húzással hívja a VALÓDI ejtés-kezelőt (performDragOperation).
    func probaEjtes() {
        guard rejtve, !probaEjtesLefutott, sajatEredet(webView.url),
              let spec = ProcessInfo.processInfo.environment["REDSTRING_PROBA_EJTES"] else { return }
        probaEjtesLefutott = true
        let vagolap = NSPasteboard(name: NSPasteboard.Name("redstring.proba.\(getpid())"))
        vagolap.clearContents()
        let log = { (s: String) in FileHandle.standardError.write(Data((s + "\n").utf8)) }
        if spec == "szoveg" {
            vagolap.setString("https://example.com/", forType: .URL)
            vagolap.setString("https://example.com/", forType: .string)
            log("próba-ejtés: nem fájl-húzás → fajlUtak = \(RSWebView.fajlUtak(vagolap).map { "\($0)" } ?? "nil (a webé marad)")")
            return
        }
        let reszek = spec.split(separator: ":", omittingEmptySubsequences: true).map(String.init)
        guard let xy = reszek.first?.split(separator: ",").compactMap({ Double($0) }), xy.count == 2 else {
            log("próba-ejtés: hibás REDSTRING_PROBA_EJTES"); return
        }
        vagolap.writeObjects(reszek.dropFirst().map { URL(fileURLWithPath: $0) as NSURL })
        // ablak-koordináta, bal alsó origó (a tartalom magasságából, a webnézet tükrözésétől függetlenül)
        let magas = ablak.contentView?.frame.height ?? 0
        let info = HamisHuzas(ablak: ablak, vagolap: vagolap, hely: NSPoint(x: xy[0], y: magas - xy[1]))
        let eredmeny = webView.performDragOperation(info)
        log("próba-ejtés: performDragOperation → \(eredmeny)")
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        probaEjtesHaKesz(hatra: 100)
        probaMindKijelolHaKesz(hatra: 100)
        probaFrissitesIndit()
    }

    /// Csak a próbához (--rejtve + REDSTRING_PROBA_MINDKIJELOL): megvárja a felületet (a valódi felületen ≥ 3 kártya
    /// kirajzolva; a hamis oldalon elég a `window.redstring`), majd a VALÓDI menü-akciót futtatja, és kiírja az eredményt.
    func probaMindKijelolHaKesz(hatra: Int) {
        guard rejtve, !probaMindKijelolLefutott, sajatEredet(webView.url),
              ProcessInfo.processInfo.environment["REDSTRING_PROBA_MINDKIJELOL"] != nil else { return }
        let kesz = "!!window.redstring && (typeof window.redstring.allapot !== 'function' || document.querySelectorAll('.k').length >= 3)"
        webView.evaluateJavaScript(kesz) { [weak self] ertek, _ in
            guard let self = self else { return }
            if (ertek as? Bool) == true || hatra <= 0 { self.probaMindKijelol(); return }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { self.probaMindKijelolHaKesz(hatra: hatra - 1) }
        }
    }

    func probaMindKijelol() {
        guard !probaMindKijelolLefutott else { return }
        probaMindKijelolLefutott = true
        let mod = ProcessInfo.processInfo.environment["REDSTRING_PROBA_MINDKIJELOL"] ?? "1"
        let log = { (s: String) in FileHandle.standardError.write(Data((s + "\n").utf8)) }
        // "szerkeszt": az első kártya-szövegmező szerkesztésbe kerül (ahogy a szerkesztő teszi: contenteditable + fókusz)
        let elokeszit = mod == "szerkeszt"
            ? "(() => { const e = document.querySelector('.k .szov'); if (!e) return false; e.setAttribute('contenteditable', 'true'); e.focus(); return document.activeElement === e; })()"
            : "true"
        if mod == "dontes" {   // a döntő feltétel három esete, közvetlenül
            let f = AppDelegate.mindKijelolCelFelulet
            log("próba-mindkijelöl: döntés nincs-kulcs=\(f(false, false, false)) fő-kulcs=\(f(true, true, false)) másik-kulcs=\(f(true, false, false)) fő-lappal=\(f(true, true, true))")
            log("próba-mindkijelöl: ág=döntés {}")
            return
        }
        // "masik": egy KÉPERNYŐN KÍVÜLI, átlátszó segédablak szövegmezővel a kulcsablak (nem látszik, nem fogad egeret)
        var seged: NSWindow? = nil
        var mezo: NSTextField? = nil
        if mod == "masik" {
            let w = KulcsosAblak(contentRect: NSRect(x: -20000, y: -20000, width: 200, height: 40), styleMask: [.borderless], backing: .buffered, defer: false)
            w.alphaValue = 0; w.ignoresMouseEvents = true; w.isReleasedWhenClosed = false
            let m = NSTextField(string: "segéd-mező-szöveg")
            m.frame = NSRect(x: 0, y: 0, width: 200, height: 30)
            w.contentView?.addSubview(m)
            w.makeKeyAndOrderFront(nil)
            w.makeFirstResponder(m)
            seged = w; mezo = m
            log("próba-mindkijelöl: segédablak valódi-kulcs=\(NSApp.keyWindow === w) (rejtett módban az app inaktív) → a próba a kulcsablakot kijelöli")
            probaKulcs = w
        }
        defer { if let w = seged { DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { w.orderOut(nil) } } }
        webView.evaluateJavaScript(elokeszit) { [weak self] ertek, _ in
            guard let self = self else { return }
            log("próba-mindkijelöl: előkészítés (\(mod)) = \((ertek as? Bool) == true)")
            // a VALÓDI menüpontot keressük meg (⌘A a Szerkesztés menüben), és annak akciójával futtatjuk: a bekötést is méri
            let tetel = NSApp.mainMenu?.items.compactMap { $0.submenu }.flatMap { $0.items }
                .first { $0.keyEquivalent == "a" && $0.keyEquivalentModifierMask == [.command] }
            log("próba-mindkijelöl: menüpont=\(tetel?.title ?? "nincs") akció=\(tetel?.action.map { NSStringFromSelector($0) } ?? "nil")")
            self.mindKijelolUtan = { irany in
                // a visszaesés `selectAll:`-ja a webprocesszben fut: egy kis várakozás után mérünk
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) {
                    let meres = "JSON.stringify({k: document.querySelectorAll('.k').length, kk: document.querySelectorAll('.k.kij').length, t: document.querySelectorAll('.t').length, tk: document.querySelectorAll('.t.kij').length, sz: String(window.getSelection()).length})"
                    self.webView.evaluateJavaScript(meres) { m, _ in
                        let mezoSz = mezo.flatMap { ($0.currentEditor() as? NSTextView)?.selectedRange.length }
                        log("próba-mindkijelöl: ág=\(irany) \((m as? String) ?? "{}")" + (mezoSz.map { " mező=\($0)" } ?? ""))
                        _ = seged
                    }
                }
            }
            if let t = tetel, let akcio = t.action {
                NSApp.sendAction(akcio, to: t.target, from: t)
            } else {
                self.mindKijelolFuttat(nil, kesz: self.mindKijelolUtan ?? { _ in })
            }
        }
    }

    /// Csak a próbához: a próba-ejtés megvárja, hogy az oldal felülete elkészüljön (`window.redstring.ejtes` létezik) —
    /// a valódi felület modulokból áll, és a `didFinish` pillanatában még nem biztos, hogy lefutott (legfeljebb 10 mp).
    func probaEjtesHaKesz(hatra: Int) {
        guard rejtve, !probaEjtesLefutott, ProcessInfo.processInfo.environment["REDSTRING_PROBA_EJTES"] != nil else { return }
        webView.evaluateJavaScript("!!(window.redstring && typeof window.redstring.ejtes === 'function')") { [weak self] ertek, _ in
            guard let self = self else { return }
            if (ertek as? Bool) == true || hatra <= 0 { self.probaEjtes(); return }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { self.probaEjtesHaKesz(hatra: hatra - 1) }
        }
    }

    // MARK: JS-párbeszédek

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let a = NSAlert()
        a.messageText = "Strings"
        a.informativeText = message
        a.addButton(withTitle: "OK")
        a.runModal()
        completionHandler()
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert()
        a.messageText = "Strings"
        a.informativeText = message
        a.addButton(withTitle: "OK")
        a.addButton(withTitle: "Mégse")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }

    // MARK: Menü-akciók

    @objc func visszavon(_ kuldo: Any?) {
        webView.evaluateJavaScript("void (window.redstring && window.redstring.visszavon && window.redstring.visszavon())",
                                   completionHandler: nil)
    }

    /// ⌘, : a Beállítások-panel megnyitása a felületen (a fogaskerék-gomb ugyanezt nyitja).
    @objc func beallitasok(_ kuldo: Any?) {
        webView.evaluateJavaScript("void (window.redstring && window.redstring.beallitasokNyit && window.redstring.beallitasokNyit())",
                                   completionHandler: nil)
    }

    @objc func ujra(_ kuldo: Any?) {
        webView.evaluateJavaScript("void (window.redstring && window.redstring.ujra && window.redstring.ujra())",
                                   completionHandler: nil)
    }

    /// ⌘A: előbb a felületet kérdezi (`window.redstring.mindKijelol()` → true: minden kártya és tű kijelölve).
    /// Ha nem true (szövegmező szerkesztése, nincs ilyen függvény, hibaoldal, JS-hiba): a szokásos `selectAll:`.
    @objc func mindKijelol(_ kuldo: Any?) {
        mindKijelolFuttat(kuldo) { [weak self] irany in self?.mindKijelolUtan?(irany) }
    }

    /// A ⌘A döntő feltétele (tiszta függvény, a próba közvetlenül hívja): a tábla ablaka akkor az aktív célpont, ha
    /// nincs kulcsablak (rejtett próba-mód), vagy a kulcsablak a fő ablak ÉS nincs rá csatolt lap (NSOpenPanel-lap).
    /// Minden más (másik ablak, figyelmeztető ablak, a fő ablak lapja a kulcsablak) → a kulcsablak maga kapja a `selectAll:`-t.
    static func mindKijelolCelFelulet(vanKulcs: Bool, kulcsAFo: Bool, foLapja: Bool) -> Bool {
        if !vanKulcs { return true }
        return kulcsAFo && !foLapja
    }

    /// A kész-visszahívás ága: "felület" · "visszaesés" · "másik ablak".
    func mindKijelolFuttat(_ kuldo: Any?, kesz: @escaping (String) -> Void) {
        let kulcs = probaKulcs ?? NSApp.keyWindow   // (a rejtett módban az app inaktív: a próba itt adja meg a „kulcsablakot”)
        let felulet = AppDelegate.mindKijelolCelFelulet(vanKulcs: kulcs != nil, kulcsAFo: kulcs != nil && kulcs === ablak,
                                                         foLapja: ablak?.attachedSheet != nil)
        if !felulet {
            // másik ablak / lap a kulcsablak: a felületet meg sem kérdezzük, a szokásos válaszlánc dolgozik
            if !(kulcs?.firstResponder?.tryToPerform(#selector(NSText.selectAll(_:)), with: kuldo) ?? false) {
                NSApp.sendAction(#selector(NSText.selectAll(_:)), to: nil, from: kuldo)
            }
            kesz("másik ablak")
            return
        }
        let visszaeses = { [weak self] in
            guard let self = self else { return }
            // célzott küldés a kulcsablaknak; ha nincs (pl. rejtett próba-mód), közvetlenül a webnézetnek
            if !NSApp.sendAction(#selector(NSText.selectAll(_:)), to: nil, from: kuldo) { self.webView.selectAll(kuldo) }
            kesz("visszaesés")
        }
        guard sajatEredet(webView.url) else { visszaeses(); return }   // csak a fő keret, a saját eredeten
        webView.evaluateJavaScript("(window.redstring && typeof window.redstring.mindKijelol === 'function') ? window.redstring.mindKijelol() === true : false") { ertek, hiba in
            if hiba == nil, (ertek as? Bool) == true { kesz("felület") } else { visszaeses() }
        }
    }

    @objc func ujratolt(_ kuldo: Any?) {
        if sajatEredet(webView.url) { webView.reload() } else { indit() }
    }

    func fomenu() -> NSMenu {
        func elem(_ cim: String, _ akcio: Selector?, _ billentyu: String = "",
                  _ mod: NSEvent.ModifierFlags = [.command], cel: AnyObject? = nil) -> NSMenuItem {
            let e = NSMenuItem(title: cim, action: akcio, keyEquivalent: billentyu)
            if !billentyu.isEmpty { e.keyEquivalentModifierMask = mod }
            e.target = cel
            return e
        }
        func menu(_ cim: String, _ elemek: [NSMenuItem]) -> NSMenuItem {
            let fo = NSMenuItem(title: cim, action: nil, keyEquivalent: "")
            let alMenu = NSMenu(title: cim)
            for e in elemek { alMenu.addItem(e) }
            fo.submenu = alMenu
            return fo
        }

        let fo = NSMenu()
        fo.addItem(menu("Strings", [
            elem("A Strings névjegye", #selector(NSApplication.orderFrontStandardAboutPanel(_:)), cel: NSApp),
            .separator(),
            elem("Beállítások…", #selector(AppDelegate.beallitasok(_:)), ",", cel: self),
            .separator(),
            elem("Elrejtés", #selector(NSApplication.hide(_:)), "h", cel: NSApp),
            elem("Többi elrejtése", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option], cel: NSApp),
            .separator(),
            elem("Kilépés", #selector(NSApplication.terminate(_:)), "q", cel: NSApp),
        ]))
        fo.addItem(menu("Szerkesztés", [
            elem("Visszavonás", #selector(AppDelegate.visszavon(_:)), "z", cel: self),
            elem("Újra", #selector(AppDelegate.ujra(_:)), "z", [.command, .shift], cel: self),
            .separator(),
            elem("Kivágás", #selector(NSText.cut(_:)), "x"),
            elem("Másolás", #selector(NSText.copy(_:)), "c"),
            elem("Beillesztés", #selector(NSText.paste(_:)), "v"),
            elem("Mindet kijelöl", #selector(AppDelegate.mindKijelol(_:)), "a", cel: self),
        ]))
        fo.addItem(menu("Nézet", [
            elem("Újratöltés", #selector(AppDelegate.ujratolt(_:)), "r", cel: self),
            elem("Teljes képernyő", #selector(NSWindow.toggleFullScreen(_:)), "f", [.control, .command]),
        ]))
        let ablakMenu = menu("Ablak", [
            elem("Kis méret", #selector(NSWindow.performMiniaturize(_:)), "m"),
            elem("Bezárás", #selector(NSWindow.performClose(_:)), "w"),
        ])
        fo.addItem(ablakMenu)
        NSApp.windowsMenu = ablakMenu.submenu
        return fo
    }

    // MARK: Kilépés

    /// Az oldal mentésére ennyit várunk kilépéskor (az oldal ütközésnél magától újrapróbál, ez eltarthat).
    static let mentesIdokorlatMp = 5.0

    /// Az oldal mentés-kérése: `true` = a tábla a lemezen van. Ha nincs `window.redstring` (pl. hibaoldal), nincs mit menteni.
    static let mentesJS = """
        if (!(window.redstring && window.redstring.azonnalMent)) { return true; }
        return await window.redstring.azonnalMent();
        """

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if leallitasFolyamatban { return .terminateLater }
        leallitasFolyamatban = true

        // A „terminateLater” alatt a főszál futásciklusa más módban fut: a főszálas GCD-időzítők
        // (asyncAfter) ilyenkor nem sülnek el. Ezért az időzítést háttérszál végzi, a főszálra
        // a naMain() adja vissza a munkát (a futásciklus minden módjában lefut).
        if mentesNelkulKilep || !sajatEredet(webView.url) {
            // „Kilépés mentés nélkül” (a tulajdonos kimondta), vagy nincs oldal, ami mentene (hibaoldal)
            leallitEsKilep()
            return .terminateLater
        }

        // előbb az oldal mentsen: a kilépés csak akkor megy tovább, ha ezt `true`-val nyugtázta
        var dontott = false
        let dont: (Bool) -> Void = { [self] sikerult in      // csak a főszálon fut; az első döntés számít
            if dontott { return }
            dontott = true
            if sikerult { leallitEsKilep() } else { mentesNemSikerult() }
        }
        webView.callAsyncJavaScript(Self.mentesJS, arguments: [:], in: nil, in: .page) { eredmeny in
            var sikerult = false
            // csak egy valódi JS-logikai `true` számít (JS-hiba, false, szám, üres → nem sikerült)
            if case .success(let v) = eredmeny, let n = v as? NSNumber,
               CFGetTypeID(n) == CFBooleanGetTypeID(), n.boolValue {
                sikerult = true
            }
            naMain { dont(sikerult) }
        }
        DispatchQueue.global(qos: .userInitiated).asyncAfter(deadline: .now() + Self.mentesIdokorlatMp) {
            naMain { dont(false) }    // időtúllépés
        }
        return .terminateLater
    }

    /// A kilépés folytatása: a SAJÁT gyerek leállítása, aztán a kilépés megerősítése.
    func leallitEsKilep() {
        gyerekLeallit {
            naMain {
                self.fuggoFrissitesIndit()      // a kilépés eldőlt: ITT indul a bootstrap (a 60 mp a tényleges kilépéstől számít)
                NSApp.reply(toApplicationShouldTerminate: true)
            }
        }
    }

    /// A mentés nem `true`-val ért véget (false, JS-hiba vagy időtúllépés): nem lépünk ki némán.
    func mentesNemSikerult() {
        if rejtve {
            // nincs ablak, nincs kinek kérdezni: egyértelmű napló-sor, aztán kilépés
            FileHandle.standardError.write(Data("kilépés: a mentés nem sikerült\n".utf8))
            leallitEsKilep()
            return
        }
        // A modális ablak a „terminateLater” futásciklus-módjában nem megbízható: előbb visszavonjuk a kilépést
        // (az app fut tovább, a következő kilépés újra mentést kér), a kérdés már a rendes ciklusban fut le.
        leallitasFolyamatban = false
        fuggoFrissitesMegszakit()      // a kilépés elmarad: a függő frissítés törlődik, a felület értesül
        NSApp.reply(toApplicationShouldTerminate: false)
        DispatchQueue.main.async { [self] in
            let a = NSAlert()
            a.alertStyle = .warning
            a.messageText = "Az utolsó módosítást nem sikerült elmenteni."
            a.addButton(withTitle: "Mégsem")                    // az első gomb az alapértelmezett
            a.addButton(withTitle: "Kilépés mentés nélkül")
            if #available(macOS 14.0, *) { NSApp.activate() } else { NSApp.activate(ignoringOtherApps: true) }
            if a.runModal() == .alertSecondButtonReturn {
                mentesNelkulKilep = true                       // az újabb terminate már nem kér mentést
                NSApp.terminate(nil)
            }
        }
    }

    /// A SAJÁT gyerekfolyamat leállítása: SIGTERM, legfeljebb 2 mp, utána SIGKILL.
    /// A várakozás háttérszálon megy; a `kesz` bármelyik szálról hívható.
    func gyerekLeallit(_ kesz: @escaping () -> Void) {
        guard let p = gyerek, let kilepett = gyerekKilepett, p.isRunning else { kesz(); return }
        let pid = p.processIdentifier
        DispatchQueue.global(qos: .userInitiated).async {
            if kilepett.wait(timeout: .now()) == .success { kesz(); return }   // már kilépett (és learatták)
            kill(pid, SIGTERM)
            if kilepett.wait(timeout: .now() + 2.0) == .timedOut {
                kill(pid, SIGKILL)
                _ = kilepett.wait(timeout: .now() + 0.5)
            }
            kesz()
        }
    }
}

// MARK: - Belépési pont

let alkalmazas = NSApplication.shared
let delegalt = AppDelegate()
alkalmazas.delegate = delegalt
alkalmazas.setActivationPolicy(delegalt.rejtve ? .accessory : .regular)

// SIGTERM → rendes kilépés (mentés + a saját gyerek leállítása)
signal(SIGTERM, SIG_IGN)
let sigtermForras = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
sigtermForras.setEventHandler { NSApp.terminate(nil) }
sigtermForras.resume()

alkalmazas.run()
