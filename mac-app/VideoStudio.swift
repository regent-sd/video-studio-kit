// Video Studio for Mac: a window onto Video Review (review/review.py).
//
// The app starts the Video Review server if no copy is running (or uses the
// one that is), shows its pages in Mac windows, restarts the server if it
// stops, and stops the copy it started when it quits. Every page, note and
// file is the same as in a browser, so Claude works with it exactly as before.
//
// Built by mac-app/build.sh (no Xcode project). See mac-app/README.md.

import Cocoa
import WebKit

// MARK: - Settings

enum Settings {
    /// The kit folder. build.sh writes it into Info.plist (VSStudioPath). Without it, the app
    /// looks for the kit around itself (a build still inside <kit>/mac-app/out/).
    static let studioPath: String = {
        if let p = Bundle.main.object(forInfoDictionaryKey: "VSStudioPath") as? String, !p.isEmpty {
            return (p as NSString).expandingTildeInPath
        }
        var dir = Bundle.main.bundleURL.deletingLastPathComponent()
        for _ in 0..<6 {
            if isKit(dir.path) { return dir.path }
            dir = dir.deletingLastPathComponent()
        }
        return ""
    }()

    static func isKit(_ path: String) -> Bool {
        let fm = FileManager.default
        return fm.fileExists(atPath: path + "/review/review.py") && fm.fileExists(atPath: path + "/lib/studio_config.py")
    }

    /// Why the server can't be started from here, or nil when the kit is where the app expects it.
    static var kitProblem: String? {
        if studioPath.isEmpty {
            return "This copy of the app doesn't know where the studio folder is. Build it again from the kit folder: mac-app/build.sh."
        }
        if !isKit(studioPath) {
            return "The studio folder isn't at \(studioPath) any more (moved or renamed?). Build the app again from the kit's new place: mac-app/build.sh."
        }
        return nil
    }

    /// The Python that runs the server: the kit's own .venv when setup made one, else python3 on the PATH.
    static var python: (exe: String, args: [String]) {
        let venv = studioPath + "/.venv/bin/python"
        if FileManager.default.isExecutableFile(atPath: venv) { return (venv, []) }
        return ("/usr/bin/env", ["python3"])
    }

    /// The settings file review.py reads: $STUDIO_CONFIG if set, else <kit>/studio.json.
    static var settingsFile: String {
        if let env = ProcessInfo.processInfo.environment["STUDIO_CONFIG"], !env.isEmpty {
            let p = (env as NSString).expandingTildeInPath
            return p.hasPrefix("/") ? p : studioPath + "/" + p
        }
        return studioPath + "/studio.json"
    }

    /// The port to start on, read each time the server starts: `defaults write local.videostudio.app VSPort <n>`
    /// if set (for tests), else review_port in the settings (studio.json over studio.example.json), else 8765.
    static var firstPort: Int {
        let d = UserDefaults.standard.integer(forKey: "VSPort")
        if d > 0 { return d }
        for f in [settingsFile, studioPath + "/studio.example.json"] {
            if let p = reviewPort(in: f) { return p }
        }
        return 8765
    }

    private static func reviewPort(in file: String) -> Int? {
        guard let data = FileManager.default.contents(atPath: file),
              let j = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
        if let s = j["review_port"] as? String { return Int(s).flatMap { $0 > 0 ? $0 : nil } }
        if let n = j["review_port"] as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(), n.intValue > 0 {
            return n.intValue
        }
        return nil
    }

    static let homePath = "/studio"

    /// ~/Library/Logs/<app name>/ holds server.log (the server's output) and page.log (the pages' errors).
    static var logURL: URL {
        let name = (Bundle.main.object(forInfoDictionaryKey: "CFBundleName") as? String) ?? "Video Studio"
        let dir = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Logs", isDirectory: true)
            .appendingPathComponent(name, isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir.appendingPathComponent("server.log")
    }
    static let bg = NSColor(red: 0xf5 / 255.0, green: 0xf3 / 255.0, blue: 0xef / 255.0, alpha: 1)
}

// MARK: - Server

/// What review.py printed on starting: the port it serves on, and whether it
/// found the same version already running (then it exits and we use that one).
final class StartState {
    private let lock = NSLock()
    private var buffer = ""
    private(set) var port: Int?
    private(set) var attached = false

    /// Adds output; true the first time the server's address appears.
    func scan(_ s: String) -> Bool {
        lock.lock(); defer { lock.unlock() }
        if port != nil { return false }
        buffer += s
        guard let r = buffer.range(of: #"http://127\.0\.0\.1:\d+/"#, options: .regularExpression) else { return false }
        let digits = buffer[r].split(separator: ":").last?.filter { $0.isNumber } ?? ""
        port = Int(digits)
        attached = buffer.contains("already running")
        return port != nil
    }
}

final class DataBox {
    private let lock = NSLock()
    private var data = Data()
    func append(_ d: Data) { lock.lock(); data.append(d); lock.unlock() }
    var string: String { lock.lock(); defer { lock.unlock() }; return String(data: data, encoding: .utf8) ?? "" }
}

/// Starts, finds, watches and stops the Video Review server.
final class Server {
    static let shared = Server()

    private(set) var port: Int = Settings.firstPort
    private(set) var root: String = ""
    private(set) var ready = false
    private var process: Process?
    private var starting = false
    private var misses = 0
    private var timer: Timer?
    private var shellPATH: String?
    private let queue = DispatchQueue(label: "video-studio.server")
    private var log: FileHandle?

    /// Called on the main thread whenever the server becomes ready (or fails).
    var onReady: ((Bool, String) -> Void)?

    var ownsProcess: Bool { process?.isRunning == true }

    func url(_ path: String) -> URL {
        let p = path.hasPrefix("/") ? path : "/" + path
        return URL(string: "http://127.0.0.1:\(port)\(p)")!
    }

    func isServerURL(_ u: URL?) -> Bool {
        guard let u = u, let h = u.host else { return false }
        return (h == "127.0.0.1" || h == "localhost") && (u.port ?? 80) == port
    }

    // ---- start

    func start() {
        queue.async { self.startBlocking() }
    }

    private func startBlocking() {
        if starting { return }
        starting = true
        defer { starting = false }
        openLog()
        if let problem = Settings.kitProblem {
            writeLog("\n=== \(Date()) can't start: \(problem)\n")
            finish(false, problem, watchAfter: false)
            return
        }
        let path = resolvedPATH()
        let first = Settings.firstPort
        let py = Settings.python
        let pyName = ([py.exe] + py.args).joined(separator: " ")
        writeLog("\n=== \(Date()) starting Video Review from \(Settings.studioPath) on port \(first) with \(pyName)\n")

        let p = Process()
        p.executableURL = URL(fileURLWithPath: py.exe)
        p.arguments = py.args + ["-I", "review/review.py", "--no-browser", "--port", String(first)]
        p.currentDirectoryURL = URL(fileURLWithPath: Settings.studioPath, isDirectory: true)
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = path
        env["PYTHONUNBUFFERED"] = "1"
        p.environment = env
        p.standardInput = FileHandle.nullDevice

        let out = Pipe(), err = Pipe()
        p.standardOutput = out
        p.standardError = err
        let found = DispatchSemaphore(value: 0)
        let state = StartState()
        out.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            guard !d.isEmpty, let s = String(data: d, encoding: .utf8) else { return }
            self?.writeLog(s)
            if state.scan(s) { found.signal() }
        }
        err.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            if !d.isEmpty, let s = String(data: d, encoding: .utf8) { self?.writeLog(s) }
        }
        p.terminationHandler = { [weak self] proc in
            self?.writeLog("=== \(Date()) server process ended (\(proc.terminationStatus))\n")
            // Give the last lines of output a moment to be read before giving up on them.
            DispatchQueue.global().asyncAfter(deadline: .now() + 0.6) { found.signal() }
        }
        do {
            try p.run()
        } catch {
            finish(false, "Couldn't run Python (\(py.exe)): \(error.localizedDescription)")
            return
        }
        _ = found.wait(timeout: .now() + 30)
        guard let fp = state.port else {
            if p.isRunning { p.terminate() }
            finish(false, "Video Review didn't start. The log has the details.")
            return
        }
        port = fp
        // review.py exits at once when the same version is already running: then use that copy.
        let attached = state.attached
        process = attached ? nil : p
        writeLog(attached ? "=== using the copy already running on port \(fp)\n" : "=== started on port \(fp)\n")

        let deadline = Date().addingTimeInterval(20)
        while Date() < deadline {
            if let info = Server.ping(port: fp), info["app"] as? String == "video-review" {
                root = info["root"] as? String ?? ""
                finish(true, "")
                return
            }
            Thread.sleep(forTimeInterval: 0.25)
        }
        finish(false, "Video Review started but doesn't answer on port \(fp).")
    }

    private func finish(_ ok: Bool, _ message: String, watchAfter: Bool = true) {
        DispatchQueue.main.async {
            self.ready = ok
            self.misses = 0
            self.onReady?(ok, message)
            if watchAfter { self.watch() }
        }
    }

    // ---- watch: restart the server if it stops (for example when another copy is closed)

    private func watch() {
        if timer != nil { return }
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in
            guard let self = self, !self.starting else { return }
            let port = self.port
            self.queue.async {
                let alive = Server.ping(port: port)?["app"] as? String == "video-review"
                DispatchQueue.main.async {
                    if alive { self.misses = 0; return }
                    self.misses += 1
                    if self.misses >= 2 {
                        self.misses = 0
                        self.ready = false
                        self.start()
                    }
                }
            }
        }
    }

    // ---- restart and stop

    func restart() {
        ready = false
        queue.async {
            self.stopBlocking(alsoOthers: true)
            self.startBlocking()
        }
    }

    /// Stops the copy this app started; with alsoOthers, also a Video Review copy
    /// someone else started on our port (checked to be review.py before it's stopped).
    private func stopBlocking(alsoOthers: Bool) {
        if let p = process, p.isRunning {
            p.terminate()
            p.waitUntilExit()
        }
        process = nil
        guard alsoOthers else { return }
        for pid in Server.listeners(port: port) where Server.command(pid: pid).contains("review/review.py") {
            kill(pid, SIGTERM)
        }
        let deadline = Date().addingTimeInterval(5)
        while Date() < deadline, Server.ping(port: port) != nil { Thread.sleep(forTimeInterval: 0.2) }
    }

    func stopOwned() {
        timer?.invalidate()
        timer = nil
        if let p = process, p.isRunning {
            p.terminate()
            let deadline = Date().addingTimeInterval(3)
            while p.isRunning && Date() < deadline { Thread.sleep(forTimeInterval: 0.05) }
            if p.isRunning { kill(p.processIdentifier, SIGKILL) }
        }
    }

    // ---- helpers

    static func ping(port: Int) -> [String: Any]? {
        guard let u = URL(string: "http://127.0.0.1:\(port)/api/ping") else { return nil }
        var req = URLRequest(url: u, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 1.0)
        req.httpMethod = "GET"
        let sem = DispatchSemaphore(value: 0)
        var result: [String: Any]?
        let task = URLSession.shared.dataTask(with: req) { data, _, _ in
            if let d = data, let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] { result = j }
            sem.signal()
        }
        task.resume()
        _ = sem.wait(timeout: .now() + 1.5)
        return result
    }

    /// The PATH an interactive Terminal gets (ffmpeg-full, Homebrew, ~/.local/bin),
    /// since an app opened from the Dock starts with a bare one.
    private func resolvedPATH() -> String {
        if let p = shellPATH { return p }
        var dirs: [String] = []
        let marker = "__VS_PATH__"
        let r = Server.run("/bin/zsh", ["-ilc", "printf '\\n\(marker)%s\\n' \"$PATH\""], timeout: 8)
        if let line = r.split(separator: "\n").first(where: { $0.hasPrefix(marker) }) {
            dirs = line.dropFirst(marker.count).split(separator: ":").map(String.init)
        }
        let home = NSHomeDirectory()
        let fallback = ["/opt/homebrew/opt/ffmpeg-full/bin", "\(home)/.local/bin", "/opt/homebrew/bin",
                        "/opt/homebrew/sbin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
        for d in fallback where !dirs.contains(d) { dirs.append(d) }
        shellPATH = dirs.joined(separator: ":")
        return shellPATH!
    }

    static func run(_ exe: String, _ args: [String], timeout: TimeInterval) -> String {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: exe)
        p.arguments = args
        p.standardInput = FileHandle.nullDevice
        let out = Pipe()
        p.standardOutput = out
        p.standardError = FileHandle.nullDevice
        let box = DataBox()
        out.fileHandleForReading.readabilityHandler = { h in box.append(h.availableData) }
        do { try p.run() } catch { return "" }
        let deadline = Date().addingTimeInterval(timeout)
        while p.isRunning && Date() < deadline { Thread.sleep(forTimeInterval: 0.05) }
        if p.isRunning { p.terminate() }
        p.waitUntilExit()
        out.fileHandleForReading.readabilityHandler = nil
        box.append(out.fileHandleForReading.readDataToEndOfFile())
        return box.string
    }

    static func listeners(port: Int) -> [pid_t] {
        run("/usr/sbin/lsof", ["-nP", "-tiTCP:\(port)", "-sTCP:LISTEN"], timeout: 5)
            .split(whereSeparator: \.isNewline).compactMap { pid_t($0.trimmingCharacters(in: .whitespaces)) }
    }

    static func command(pid: pid_t) -> String {
        run("/bin/ps", ["-o", "command=", "-p", String(pid)], timeout: 3)
    }

    private func openLog() {
        let u = Settings.logURL
        if let a = try? FileManager.default.attributesOfItem(atPath: u.path),
           let size = a[.size] as? NSNumber, size.intValue > 5_000_000 {
            try? FileManager.default.removeItem(at: u)
        }
        if !FileManager.default.fileExists(atPath: u.path) {
            FileManager.default.createFile(atPath: u.path, contents: nil)
        }
        if log == nil {
            log = try? FileHandle(forWritingTo: u)
        }
        log?.seekToEndOfFile()
    }

    private let logLock = NSLock()
    private func writeLog(_ s: String) {
        logLock.lock(); defer { logLock.unlock() }
        if let d = s.data(using: .utf8) { log?.write(d) }
    }
}

// MARK: - Page log

/// Writes the pages' errors, console warnings and video play/pause events to
/// ~/Library/Logs/Video Studio/page.log, so Claude can read what a page did in
/// the app (the browser pane's console doesn't see these windows).
final class PageLog: NSObject, WKScriptMessageHandler {
    static let shared = PageLog()
    static var url: URL { Settings.logURL.deletingLastPathComponent().appendingPathComponent("page.log") }

    static let script = """
    (() => {
      if (window.__vsLog) return;
      const post = (kind, msg) => { try { window.webkit.messageHandlers.vsLog.postMessage(
        {kind, msg: String(msg).slice(0, 2000), page: location.pathname + location.hash}); } catch (e) {} };
      window.__vsLog = post;
      addEventListener('error', e => post('error', (e.message || e) + (e.filename ? ' @ ' + e.filename + ':' + e.lineno : '')));
      addEventListener('unhandledrejection', e => post('error', 'unhandled promise: ' + (e.reason && e.reason.message || e.reason)));
      for (const k of ['error', 'warn']) {
        const orig = console[k].bind(console);
        console[k] = (...a) => { post(k, a.map(x => { try { return typeof x === 'string' ? x : JSON.stringify(x); } catch (e) { return String(x); } }).join(' ')); orig(...a); };
      }
      document.addEventListener('visibilitychange', () => post('page', 'visibility ' + document.visibilityState));
      for (const ev of ['play', 'pause', 'waiting', 'stalled', 'error', 'ended']) {
        document.addEventListener(ev, e => {
          const v = e.target;
          if (!(v instanceof HTMLMediaElement)) return;
          post('media', ev + ' at ' + (v.currentTime || 0).toFixed(2) + 's' + (v.error ? ' (error ' + v.error.code + ')' : '') +
               ' visibility=' + document.visibilityState);
        }, true);
      }
    })();
    """

    private let lock = NSLock()

    func userContentController(_ ucc: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let d = message.body as? [String: Any] else { return }
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withFullDate, .withFullTime, .withFractionalSeconds]
        let line = "\(f.string(from: Date())) [\(d["kind"] ?? "?")] \(d["msg"] ?? "")  (\(d["page"] ?? ""))\n"
        lock.lock(); defer { lock.unlock() }
        let u = PageLog.url
        if let a = try? FileManager.default.attributesOfItem(atPath: u.path),
           let size = a[.size] as? NSNumber, size.intValue > 2_000_000 {
            try? FileManager.default.removeItem(at: u)
        }
        if !FileManager.default.fileExists(atPath: u.path) { FileManager.default.createFile(atPath: u.path, contents: nil) }
        if let h = try? FileHandle(forWritingTo: u) {
            h.seekToEndOfFile()
            h.write(line.data(using: .utf8)!)
            try? h.close()
        }
    }
}

// MARK: - Windows

final class StudioWindow: NSWindowController, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate,
    WKDownloadDelegate, NSToolbarDelegate {

    let webView: WKWebView
    private var titleObs: NSKeyValueObservation?
    private var pendingPath: String?
    private var showingError = false

    static var all: [StudioWindow] = []

    static func makeConfiguration() -> WKWebViewConfiguration {
        let c = WKWebViewConfiguration()
        c.userContentController.addUserScript(WKUserScript(source: PageLog.script, injectionTime: .atDocumentStart,
                                                           forMainFrameOnly: true))
        c.userContentController.add(PageLog.shared, name: "vsLog")
        c.websiteDataStore = .default()
        c.mediaTypesRequiringUserActionForPlayback = []
        c.preferences.isElementFullscreenEnabled = true
        c.preferences.javaScriptCanOpenWindowsAutomatically = true
        c.applicationNameForUserAgent = "VideoStudioMac/1.0 Safari/605.1.15"
        return c
    }

    init(path: String?, configuration: WKWebViewConfiguration? = nil, autosave: Bool = false) {
        let config = configuration ?? StudioWindow.makeConfiguration()
        webView = WKWebView(frame: .zero, configuration: config)
        let win = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1440, height: 920),
                           styleMask: [.titled, .closable, .miniaturizable, .resizable],
                           backing: .buffered, defer: false)
        win.minSize = NSSize(width: 720, height: 480)
        win.backgroundColor = Settings.bg
        win.toolbarStyle = .unified
        win.title = "Video Studio"
        win.tabbingMode = .automatic
        super.init(window: win)
        win.delegate = self

        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = true
        webView.allowsMagnification = true
        webView.isInspectable = true
        webView.underPageBackgroundColor = Settings.bg
        win.contentView = webView

        let tb = NSToolbar(identifier: "VideoStudioToolbar")
        tb.delegate = self
        tb.displayMode = .iconOnly
        win.toolbar = tb

        titleObs = webView.observe(\.title, options: [.new]) { [weak self] wv, _ in
            let t = (wv.title ?? "").trimmingCharacters(in: .whitespaces)
            self?.window?.title = t.isEmpty ? "Video Studio" : t
        }

        if autosave {
            win.setFrameAutosaveName("VideoStudioMain")
            if !win.setFrameUsingName("VideoStudioMain") { win.center() }
        } else if let key = NSApp.keyWindow {
            win.setFrame(key.frame, display: false)
            win.setFrameTopLeftPoint(win.cascadeTopLeft(from: NSPoint(x: key.frame.minX, y: key.frame.maxY)))
        } else {
            win.center()
        }

        StudioWindow.all.append(self)
        if configuration == nil {
            if Server.shared.ready {
                load(path ?? Settings.homePath)
            } else {
                pendingPath = path ?? Settings.homePath
                showMessage("Starting Video Studio…", detail: "Opening Video Review on this Mac.")
            }
        }
    }

    required init?(coder: NSCoder) { fatalError() }

    // ---- loading

    func load(_ path: String) {
        showingError = false
        webView.load(URLRequest(url: Server.shared.url(path)))
    }

    /// Called when the server is (re)started: load what was waiting, or come back from an error page.
    func serverReady(_ ok: Bool, _ message: String) {
        if !ok {
            showMessage("Video Review didn't start", detail: message +
                        " Choose Server ▸ Restart Server, or Server ▸ Show Server Log.", isError: true)
            return
        }
        if let p = pendingPath {
            pendingPath = nil
            load(p)
        } else if let u = webView.url, u.scheme == "http" {
            if !Server.shared.isServerURL(u) {
                // The server came back on another port: same page there.
                var c = URLComponents(url: u, resolvingAgainstBaseURL: false)!
                c.port = Server.shared.port
                if let nu = c.url { webView.load(URLRequest(url: nu)) }
            }
        } else {
            // A message page (starting, restarting, not answering): back to the last studio page.
            load(lastPath ?? Settings.homePath)
        }
    }

    /// Before a restart: remember the page this window shows (with its #video link), then say what's happening.
    func waitForRestart() {
        if let u = webView.url, Server.shared.isServerURL(u) {
            pendingPath = u.path + (u.query.map { "?" + $0 } ?? "") + (u.fragment.map { "#" + $0 } ?? "")
        } else {
            pendingPath = lastPath ?? Settings.homePath
        }
        showMessage("Restarting Video Review…", detail: "This takes a few seconds.")
    }

    private var lastPath: String?

    func showMessage(_ title: String, detail: String, isError: Bool = false) {
        showingError = isError
        func esc(_ s: String) -> String {
            s.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
                .replacingOccurrences(of: ">", with: "&gt;")
        }
        let html = """
        <!doctype html><html><head><meta charset="utf-8"><style>
        html,body{height:100%;margin:0;background:#f5f3ef;color:#1d1e21;
          font:15px/1.5 -apple-system,BlinkMacSystemFont,"Helvetica Neue",sans-serif}
        main{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;padding:0 40px;text-align:center}
        h1{font-size:22px;font-weight:600;margin:0;color:\(isError ? "#b3261e" : "#1d1e21")}
        p{margin:0;color:#5d6068;max-width:560px}
        .dot{width:10px;height:10px;border-radius:50%;background:#b84a16;margin-bottom:10px;animation:p 1.2s ease-in-out infinite}
        @keyframes p{50%{opacity:.25}}
        </style></head><body><main>\(isError ? "" : "<div class=dot></div>")
        <h1>\(esc(title))</h1><p>\(esc(detail))</p></main></body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    // ---- navigation policy: studio pages stay here, everything else opens in the default browser

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if action.shouldPerformDownload { decisionHandler(.download); return }
        guard let u = action.request.url, let scheme = u.scheme?.lowercased() else {
            decisionHandler(.allow); return
        }
        switch scheme {
        case "about", "blob", "data":
            decisionHandler(.allow)
        case "http", "https":
            let mainFrame = action.targetFrame?.isMainFrame ?? true
            if mainFrame, Server.shared.isServerURL(u), action.navigationType == .linkActivated,
               action.modifierFlags.contains(.command) {
                // Cmd-click a studio link: open it in a new window, as a browser opens a new tab.
                let w = StudioWindow(path: nil)
                w.webView.load(URLRequest(url: u))
                w.showWindow(nil)
                decisionHandler(.cancel)
                return
            }
            if Server.shared.isServerURL(u) || !mainFrame {
                if mainFrame, Server.shared.isServerURL(u) {
                    lastPath = u.path + (u.query.map { "?" + $0 } ?? "") + (u.fragment.map { "#" + $0 } ?? "")
                }
                decisionHandler(.allow)
            } else {
                NSWorkspace.shared.open(u)
                decisionHandler(.cancel)
            }
        default:
            NSWorkspace.shared.open(u)
            decisionHandler(.cancel)
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if !response.canShowMIMEType { decisionHandler(.download); return }
        if let h = response.response as? HTTPURLResponse,
           let cd = h.value(forHTTPHeaderField: "Content-Disposition"), cd.lowercased().hasPrefix("attachment") {
            decisionHandler(.download); return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        let e = error as NSError
        if e.code == NSURLErrorCancelled || e.domain == "WebKitErrorDomain" { return }
        showMessage("Video Review isn't answering", detail:
            "\(e.localizedDescription) The app restarts the server by itself; this page comes back when it's up.",
            isError: true)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        webView.reload()
    }

    // ---- downloads go to ~/Downloads

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        let dir = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first!
        let name = suggestedFilename.isEmpty ? "download" : suggestedFilename
        var dest = dir.appendingPathComponent(name)
        let base = (name as NSString).deletingPathExtension, ext = (name as NSString).pathExtension
        var n = 2
        while FileManager.default.fileExists(atPath: dest.path) {
            dest = dir.appendingPathComponent(ext.isEmpty ? "\(base) \(n)" : "\(base) \(n).\(ext)")
            n += 1
        }
        completionHandler(dest)
    }

    func downloadDidFinish(_ download: WKDownload) {
        DistributedNotificationCenter.default().post(
            name: Notification.Name("com.apple.DownloadFileFinished"),
            object: FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first!.path)
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        alert("The download didn't finish", error.localizedDescription)
    }

    // ---- new windows, alerts, confirms, prompts, file pickers

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        guard let u = action.request.url else { return nil }
        if u.scheme == "http" || u.scheme == "https", !Server.shared.isServerURL(u) {
            NSWorkspace.shared.open(u)
            return nil
        }
        let w = StudioWindow(path: nil, configuration: configuration)
        w.showWindow(nil)
        return w.webView
    }

    func webViewDidClose(_ webView: WKWebView) { window?.close() }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let a = NSAlert()
        a.messageText = message
        a.addButton(withTitle: "OK")
        a.beginSheetModal(for: window!) { _ in completionHandler() }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert()
        a.messageText = message
        a.addButton(withTitle: "OK")
        a.addButton(withTitle: "Cancel")
        a.beginSheetModal(for: window!) { r in completionHandler(r == .alertFirstButtonReturn) }
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String,
                 defaultText: String?, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        let a = NSAlert()
        a.messageText = prompt
        let f = NSTextField(frame: NSRect(x: 0, y: 0, width: 320, height: 24))
        f.stringValue = defaultText ?? ""
        a.accessoryView = f
        a.addButton(withTitle: "OK")
        a.addButton(withTitle: "Cancel")
        a.window.initialFirstResponder = f
        a.beginSheetModal(for: window!) { r in completionHandler(r == .alertFirstButtonReturn ? f.stringValue : nil) }
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let p = NSOpenPanel()
        p.allowsMultipleSelection = parameters.allowsMultipleSelection
        p.canChooseDirectories = parameters.allowsDirectories
        p.beginSheetModal(for: window!) { r in completionHandler(r == .OK ? p.urls : nil) }
    }

    private func alert(_ title: String, _ text: String) {
        let a = NSAlert()
        a.messageText = title
        a.informativeText = text
        if let w = window { a.beginSheetModal(for: w, completionHandler: nil) } else { a.runModal() }
    }

    // ---- window

    func windowWillClose(_ notification: Notification) {
        titleObs = nil
        webView.stopLoading()
        StudioWindow.all.removeAll { $0 === self }
    }

    // ---- toolbar: back, forward, reload, home

    private static let items: [NSToolbarItem.Identifier] = [
        .init("back"), .init("forward"), .init("reload"), .flexibleSpace, .init("home"),
    ]

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { StudioWindow.items }
    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { StudioWindow.items }

    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        let specs: [String: (String, String, Selector)] = [
            "back": ("chevron.left", "Back", #selector(goBack(_:))),
            "forward": ("chevron.right", "Forward", #selector(goForward(_:))),
            "reload": ("arrow.clockwise", "Reload", #selector(reloadPage(_:))),
            "home": ("house", "Studio", #selector(goHome(_:))),
        ]
        guard let (symbol, label, action) = specs[id.rawValue] else { return nil }
        let item = NSToolbarItem(itemIdentifier: id)
        item.label = label
        item.toolTip = label
        item.image = NSImage(systemSymbolName: symbol, accessibilityDescription: label)
        item.target = self
        item.action = action
        item.isBordered = true
        return item
    }

    @objc func goBack(_ sender: Any?) { webView.goBack() }
    @objc func goForward(_ sender: Any?) { webView.goForward() }
    @objc func reloadPage(_ sender: Any?) {
        if showingError { load(lastPath ?? Settings.homePath) } else { webView.reload() }
    }
    @objc func goHome(_ sender: Any?) { load(Settings.homePath) }
    @objc func zoomIn(_ sender: Any?) { webView.pageZoom = min(webView.pageZoom + 0.1, 3) }
    @objc func zoomOut(_ sender: Any?) { webView.pageZoom = max(webView.pageZoom - 0.1, 0.5) }
    @objc func zoomReset(_ sender: Any?) { webView.pageZoom = 1 }
    @objc func openInBrowser(_ sender: Any?) {
        NSWorkspace.shared.open(webView.url.flatMap { Server.shared.isServerURL($0) ? $0 : nil }
            ?? Server.shared.url(Settings.homePath))
    }
    @objc func goPage(_ sender: NSMenuItem) {
        if let p = sender.representedObject as? String { load(p) }
    }
}

// MARK: - App

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var pendingOpen: [String] = []
    private var termSignal: DispatchSourceSignal?

    func applicationDidFinishLaunching(_ notification: Notification) {
        // `kill` or `killall "Video Studio"` quits properly too, so the server this app started stops with it.
        signal(SIGTERM, SIG_IGN)
        let term = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        term.setEventHandler { NSApp.terminate(nil) }
        term.resume()
        termSignal = term

        NSApp.mainMenu = buildMenu()
        Server.shared.onReady = { [weak self] ok, message in
            for w in StudioWindow.all { w.serverReady(ok, message) }
            if ok, let self = self {
                let queued = self.pendingOpen
                self.pendingOpen = []
                for p in queued { self.show(p) }
            }
        }
        if StudioWindow.all.isEmpty { newWindow(autosave: true) }
        Server.shared.start()
    }

    func applicationWillTerminate(_ notification: Notification) {
        Server.shared.stopOwned()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag { newWindow(autosave: StudioWindow.all.isEmpty) }
        return true
    }

    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }

    @discardableResult
    func newWindow(path: String? = nil, autosave: Bool = false) -> StudioWindow {
        let w = StudioWindow(path: path, autosave: autosave)
        w.showWindow(nil)
        w.window?.makeKeyAndOrderFront(nil)
        return w
    }

    @objc func newWindowAction(_ sender: Any?) { newWindow() }

    // ---- videostudio:// links (mac-app/open_in_app.py makes them)
    //   videostudio://video?path=<path in the content folder, or full path>[&t=<seconds>]   opens that video in Video Review
    //   videostudio://<page>?<query>#<fragment>              opens /<page> (studio, library, grade, radar, assets…)

    func application(_ application: NSApplication, open urls: [URL]) {
        for u in urls where u.scheme == "videostudio" {
            guard let p = pagePath(for: u) else { continue }
            if Server.shared.ready { show(p) } else { pendingOpen.append(p) }
        }
    }

    private func pagePath(for u: URL) -> String? {
        let c = URLComponents(url: u, resolvingAgainstBaseURL: false)
        let host = (c?.host ?? "").lowercased()
        if host == "video" {
            guard var path = c?.queryItems?.first(where: { $0.name == "path" })?.value, !path.isEmpty else { return nil }
            let root = Server.shared.root
            if path.hasPrefix("/"), !root.isEmpty, path.hasPrefix(root + "/") {
                path = String(path.dropFirst(root.count + 1))
            }
            let safe = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
            let enc = path.addingPercentEncoding(withAllowedCharacters: safe) ?? path
            if let t = c?.queryItems?.first(where: { $0.name == "t" })?.value, let secs = Double(t) {
                return "/#/v/" + enc + String(format: "?t=%.2f", secs)
            }
            return "/#/v/" + enc
        }
        var p = (host.isEmpty ? "" : "/" + host) + (c?.percentEncodedPath ?? "")
        if p.isEmpty { p = "/" }
        if let q = c?.percentEncodedQuery { p += "?" + q }
        if let f = c?.percentEncodedFragment { p += "#" + f }
        return p
    }

    private func show(_ path: String) {
        NSApp.activate(ignoringOtherApps: true)
        if let w = StudioWindow.all.first(where: { $0.window?.isKeyWindow == true }) ?? StudioWindow.all.first {
            w.load(path)
            w.window?.makeKeyAndOrderFront(nil)
        } else {
            newWindow(path: path)
        }
    }

    // ---- server menu

    @objc func restartServer(_ sender: Any?) {
        for w in StudioWindow.all { w.waitForRestart() }
        Server.shared.restart()
    }

    @objc func showServerLog(_ sender: Any?) {
        NSWorkspace.shared.open(Settings.logURL)
    }

    @objc func showStudioFolder(_ sender: Any?) {
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: Settings.studioPath)])
    }

    // ---- menu

    private func buildMenu() -> NSMenu {
        let main = NSMenu()
        func sub(_ title: String) -> NSMenu {
            let item = NSMenuItem(title: title, action: nil, keyEquivalent: "")
            let m = NSMenu(title: title)
            item.submenu = m
            main.addItem(item)
            return m
        }
        func add(_ m: NSMenu, _ title: String, _ action: Selector?, _ key: String = "",
                 _ mods: NSEvent.ModifierFlags = .command, target: AnyObject? = nil) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
            i.keyEquivalentModifierMask = mods
            i.target = target
            m.addItem(i)
            return i
        }

        let app = sub("Video Studio")
        _ = add(app, "About Video Studio", #selector(NSApplication.orderFrontStandardAboutPanel(_:)))
        app.addItem(.separator())
        _ = add(app, "Hide Video Studio", #selector(NSApplication.hide(_:)), "h")
        _ = add(app, "Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option])
        _ = add(app, "Show All", #selector(NSApplication.unhideAllApplications(_:)))
        app.addItem(.separator())
        _ = add(app, "Quit Video Studio", #selector(NSApplication.terminate(_:)), "q")

        let file = sub("File")
        _ = add(file, "New Window", #selector(newWindowAction(_:)), "n", target: self)
        _ = add(file, "Close Window", #selector(NSWindow.performClose(_:)), "w")

        let edit = sub("Edit")
        _ = add(edit, "Undo", Selector(("undo:")), "z")
        _ = add(edit, "Redo", Selector(("redo:")), "z", [.command, .shift])
        edit.addItem(.separator())
        _ = add(edit, "Cut", #selector(NSText.cut(_:)), "x")
        _ = add(edit, "Copy", #selector(NSText.copy(_:)), "c")
        _ = add(edit, "Paste", #selector(NSText.paste(_:)), "v")
        _ = add(edit, "Select All", #selector(NSText.selectAll(_:)), "a")

        let view = sub("View")
        _ = add(view, "Reload Page", #selector(StudioWindow.reloadPage(_:)), "r")
        view.addItem(.separator())
        _ = add(view, "Actual Size", #selector(StudioWindow.zoomReset(_:)), "0")
        _ = add(view, "Zoom In", #selector(StudioWindow.zoomIn(_:)), "=")
        _ = add(view, "Zoom Out", #selector(StudioWindow.zoomOut(_:)), "-")
        view.addItem(.separator())
        _ = add(view, "Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control])

        let go = sub("Go")
        _ = add(go, "Back", #selector(StudioWindow.goBack(_:)), "[")
        _ = add(go, "Forward", #selector(StudioWindow.goForward(_:)), "]")
        go.addItem(.separator())
        let pages: [(String, String)] = [("Studio", "/studio"), ("Video Review", "/"), ("Footage Log", "/library"),
                                         ("Grade", "/grade"), ("Radar", "/radar"), ("Assets", "/assets"),
                                         ("Glossary", "/studio/glossary"), ("Parts", "/studio/parts")]
        for (n, (title, path)) in pages.enumerated() {
            let i = add(go, title, #selector(StudioWindow.goPage(_:)), n < 9 ? String(n + 1) : "")
            i.representedObject = path
        }

        let server = sub("Server")
        _ = add(server, "Restart Server", #selector(restartServer(_:)), "r", [.command, .shift], target: self)
        _ = add(server, "Open This Page in Browser", #selector(StudioWindow.openInBrowser(_:)), "o", [.command, .shift])
        server.addItem(.separator())
        _ = add(server, "Show Server Log", #selector(showServerLog(_:)), target: self)
        _ = add(server, "Show Studio Folder", #selector(showStudioFolder(_:)), target: self)

        let window = sub("Window")
        _ = add(window, "Minimize", #selector(NSWindow.performMiniaturize(_:)), "m")
        _ = add(window, "Zoom", #selector(NSWindow.performZoom(_:)))
        window.addItem(.separator())
        _ = add(window, "Bring All to Front", #selector(NSApplication.arrangeInFront(_:)))
        NSApp.windowsMenu = window

        return main
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
