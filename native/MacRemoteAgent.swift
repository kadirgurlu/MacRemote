// MacRemote's local, user-launched screen/input bridge. No network sockets.
import Foundation
import CoreGraphics
import CoreMedia
import CoreVideo
import CoreImage
import ScreenCaptureKit
import ImageIO
import UniformTypeIdentifiers
import ApplicationServices
import Darwin

func report(_ message: String) {
    FileHandle.standardError.write(Data((message + "\n").utf8))
}

struct InputEvent: Decodable {
    let type: String
    let x: Double?
    let y: Double?
    let button: String?
    let down: Bool?
    let dx: Int?
    let dy: Int?
    let code: String?
    let text: String?
}

final class InputController {
    private let lock = NSLock()
    private let display: CGDirectDisplayID
    private let source = CGEventSource(stateID: .combinedSessionState)
    private var keys = Set<CGKeyCode>()
    private var buttons = Set<String>()
    private var point: CGPoint
    private var lastInput = Date()
    private var lastLeftDown = Date.distantPast
    private var lastLeftPoint = CGPoint.zero
    private var leftClickCount: Int64 = 1
    private var watchdog: DispatchSourceTimer?

    // Physical ANSI key positions. Text input is separately injected as Unicode.
    private static let keyMap: [String: CGKeyCode] = [
        "KeyA":0,"KeyS":1,"KeyD":2,"KeyF":3,"KeyH":4,"KeyG":5,"KeyZ":6,"KeyX":7,
        "KeyC":8,"KeyV":9,"KeyB":11,"KeyQ":12,"KeyW":13,"KeyE":14,"KeyR":15,
        "KeyY":16,"KeyT":17,"Digit1":18,"Digit2":19,"Digit3":20,"Digit4":21,
        "Digit6":22,"Digit5":23,"Equal":24,"Digit9":25,"Digit7":26,"Minus":27,
        "Digit8":28,"Digit0":29,"BracketRight":30,"KeyO":31,"KeyU":32,
        "BracketLeft":33,"KeyI":34,"KeyP":35,"Enter":36,"KeyL":37,"KeyJ":38,
        "Quote":39,"KeyK":40,"Semicolon":41,"Backslash":42,"Comma":43,
        "Slash":44,"KeyN":45,"KeyM":46,"Period":47,"Tab":48,"Space":49,
        "Backquote":50,"Backspace":51,"Escape":53,"MetaRight":54,"MetaLeft":55,
        "ShiftLeft":56,"AltLeft":58,"ControlLeft":59,"ShiftRight":60,
        "AltRight":61,"ControlRight":62,"F5":96,"F6":97,"F7":98,"F3":99,
        "F8":100,"F9":101,"F11":103,"F10":109,"F12":111,"Home":115,
        "PageUp":116,"Delete":117,"F4":118,"End":119,"F2":120,"PageDown":121,
        "F1":122,"ArrowLeft":123,"ArrowRight":124,"ArrowDown":125,"ArrowUp":126
    ]

    init(display: CGDirectDisplayID) {
        self.display = display
        let bounds = CGDisplayBounds(display)
        point = CGPoint(x: bounds.midX, y: bounds.midY)
        let timer = DispatchSource.makeTimerSource(queue: DispatchQueue(label: "macremote.watchdog"))
        timer.schedule(deadline: .now() + 1, repeating: 1)
        timer.setEventHandler { [weak self] in self?.checkTimeout() }
        watchdog = timer
        timer.resume()
    }
    deinit { watchdog?.cancel() }

    private func checkTimeout() {
        lock.lock(); defer { lock.unlock() }
        if !AXIsProcessTrusted() || !CGPreflightScreenCaptureAccess() {
            releaseLocked()
            report("macOS izinleri artık etkin değil. MacRemote Agent durduruluyor.")
            exit(1)
        }
        // If the tablet disconnects mid-drag/shortcut, fail safe within ~4 s.
        if Date().timeIntervalSince(lastInput) > 3 && (!keys.isEmpty || !buttons.isEmpty) {
            releaseLocked()
        }
    }
    private func flags() -> CGEventFlags {
        var result = CGEventFlags()
        if !keys.isDisjoint(with: [55,54]) { result.insert(.maskCommand) }
        if !keys.isDisjoint(with: [56,60]) { result.insert(.maskShift) }
        if !keys.isDisjoint(with: [58,61]) { result.insert(.maskAlternate) }
        if !keys.isDisjoint(with: [59,62]) { result.insert(.maskControl) }
        return result
    }
    private func location(_ event: InputEvent) -> CGPoint? {
        guard let x = event.x, let y = event.y, x.isFinite, y.isFinite,
              (0...1).contains(x), (0...1).contains(y) else { return nil }
        let bounds = CGDisplayBounds(display)
        guard bounds.width > 1, bounds.height > 1 else { return nil }
        return CGPoint(x: bounds.minX + CGFloat(x) * (bounds.width - 1),
                       y: bounds.minY + CGFloat(y) * (bounds.height - 1))
    }
    private func mouse(_ type: CGEventType, button: CGMouseButton) {
        let event = CGEvent(mouseEventSource: source, mouseType: type, mouseCursorPosition: point, mouseButton: button)
        event?.flags = flags()
        if type == .leftMouseDown {
            let distance = hypot(Double(point.x - lastLeftPoint.x), Double(point.y - lastLeftPoint.y))
            leftClickCount = Date().timeIntervalSince(lastLeftDown) < 0.45 && distance < 8 ? min(3, leftClickCount + 1) : 1
            lastLeftDown = Date()
            lastLeftPoint = point
        }
        if type == .leftMouseDown || type == .leftMouseUp {
            event?.setIntegerValueField(.mouseEventClickState, value: leftClickCount)
        }
        event?.post(tap: .cghidEventTap)
    }
    private func keyboard(_ code: CGKeyCode, down: Bool) {
        if down { keys.insert(code) } else { keys.remove(code) }
        let event = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: down)
        event?.flags = flags()
        event?.post(tap: .cghidEventTap)
    }
    private func releaseLocked() {
        if buttons.contains("left") { mouse(.leftMouseUp, button: .left) }
        if buttons.contains("right") { mouse(.rightMouseUp, button: .right) }
        buttons.removeAll()
        for code in Array(keys) { keyboard(code, down: false) }
        keys.removeAll()
    }
    func releaseAll() {
        lock.lock(); defer { lock.unlock() }
        releaseLocked()
    }
    func handle(_ event: InputEvent) {
        lock.lock(); defer { lock.unlock() }
        if event.type == "release" { releaseLocked(); return }
        // Never try to bypass a revoked Accessibility permission.
        guard AXIsProcessTrusted() else { releaseLocked(); return }
        lastInput = Date()
        switch event.type {
        case "move":
            guard let pos = location(event) else { return }; point = pos
            if buttons.contains("left") { mouse(.leftMouseDragged, button: .left) }
            else if buttons.contains("right") { mouse(.rightMouseDragged, button: .right) }
            else { mouse(.mouseMoved, button: .left) }
        case "button":
            guard let pos = location(event), let b = event.button, b == "left" || b == "right" else { return }
            point = pos
            let down = event.down ?? false
            if down {
                if buttons.contains(b) { return }
                buttons.insert(b)
            } else {
                guard buttons.contains(b) else { return }
                buttons.remove(b)
            }
            if b == "left" { mouse(down ? .leftMouseDown : .leftMouseUp, button: .left) }
            else { mouse(down ? .rightMouseDown : .rightMouseUp, button: .right) }
        case "scroll":
            let dx = Int32(max(-100, min(100, event.dx ?? 0)))
            let dy = Int32(max(-100, min(100, event.dy ?? 0)))
            let scroll = CGEvent(scrollWheelEvent2Source: source, units: .line,
                                 wheelCount: 2, wheel1: dy, wheel2: dx, wheel3: 0)
            scroll?.flags = flags(); scroll?.post(tap: .cghidEventTap)
        case "key":
            guard let name = event.code, let code = Self.keyMap[name] else { return }
            let down = event.down ?? false
            if !down && !keys.contains(code) { return }
            keyboard(code, down: down)
        case "text":
            guard let text = event.text, !text.isEmpty, text.utf8.count <= 1024,
                  !text.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }) else { return }
            // Do not accidentally type Unicode text with a stale Command key.
            releaseLocked()
            let units = Array(text.utf16)
            guard units.count <= 512 else { return }
            for down in [true, false] {
                let e = CGEvent(keyboardEventSource: source, virtualKey: 0, keyDown: down)
                e?.flags = []
                units.withUnsafeBufferPointer { buffer in
                    if let base = buffer.baseAddress {
                        e?.keyboardSetUnicodeString(stringLength: buffer.count, unicodeString: base)
                    }
                }
                e?.post(tap: .cghidEventTap)
            }
        default: return
        }
    }
}

final class CaptureOutput: NSObject, SCStreamOutput, SCStreamDelegate {
    private let context = CIContext()
    private let quality: Double
    private let controller: InputController
    init(quality: Double, controller: InputController) {
        self.quality = quality; self.controller = controller
    }
    func stream(_ stream: SCStream, didStopWithError error: Error) {
        controller.releaseAll()
        report("Ekran yakalama durdu: \(error.localizedDescription). Sunucuyu yeniden başlatın.")
        exit(1)
    }
    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer,
                of type: SCStreamOutputType) {
        guard type == .screen, sampleBuffer.isValid,
              let pixel = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
        // Ignore non-complete frames where ScreenCaptureKit provides a status.
        if let attachments = CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]],
           let status = attachments.first?[.status] as? Int,
           status != SCFrameStatus.complete.rawValue { return }
        let image = CIImage(cvPixelBuffer: pixel)
        guard let cg = context.createCGImage(image, from: image.extent) else { return }
        let data = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(data as CFMutableData, UTType.jpeg.identifier as CFString, 1, nil) else { return }
        CGImageDestinationAddImage(destination, cg, [kCGImageDestinationLossyCompressionQuality: quality] as CFDictionary)
        guard CGImageDestinationFinalize(destination), data.length > 4, data.length <= 8 * 1024 * 1024 else { return }
        var size = UInt32(data.length).bigEndian
        let header = Data(bytes: &size, count: 4)
        do {
            try FileHandle.standardOutput.write(contentsOf: header)
            try FileHandle.standardOutput.write(contentsOf: Data(referencing: data))
        } catch {
            controller.releaseAll()
            exit(1)
        }
    }
}

@main
struct MacRemoteAgent {
    static func main() async {
        guard #available(macOS 13.0, *) else { report("macOS 13 veya üzeri gerekli."); exit(1) }
        // Ensure a closed parent pipe is handled by the error/EOF cleanup.
        signal(SIGPIPE, SIG_IGN)
        let args = CommandLine.arguments
        guard args.count == 4, let width = Int(args[1]), let fps = Int(args[2]), let quality = Double(args[3]),
              (640...1920).contains(width), (1...15).contains(fps), (0.3...0.9).contains(quality) else {
            report("Bu yardımcı yalnızca MacRemote sunucusu tarafından başlatılmalıdır."); exit(2)
        }
        guard CGPreflightScreenCaptureAccess() else {
            _ = CGRequestScreenCaptureAccess()
            report("Ekran Kaydı izni gerekli. Sistem Ayarları > Gizlilik ve Güvenlik > Ekran Kaydı; izin verdikten sonra MacRemote'u yeniden başlatın.")
            exit(1)
        }
        guard AXIsProcessTrusted() else {
            let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
            _ = AXIsProcessTrustedWithOptions(opts)
            report("Erişilebilirlik izni gerekli. Sistem Ayarları > Gizlilik ve Güvenlik > Erişilebilirlik; izin verdikten sonra yeniden başlatın.")
            exit(1)
        }
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            guard let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) else {
                report("Ana ekran bulunamadı. MacBook'un açık ve oturumun etkin olduğundan emin olun."); exit(1)
            }
            let controller = InputController(display: display.displayID)
            let bounds = CGDisplayBounds(display.displayID)
            let config = SCStreamConfiguration()
            config.width = width
            config.height = max(2, Int((Double(width) * Double(bounds.height) / Double(bounds.width)).rounded()) / 2 * 2)
            config.pixelFormat = kCVPixelFormatType_32BGRA
            config.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(fps))
            config.queueDepth = 3
            config.showsCursor = true
            config.capturesAudio = false
            let filter = SCContentFilter(display: display, excludingApplications: [], exceptingWindows: [])
            let output = CaptureOutput(quality: quality, controller: controller)
            let stream = SCStream(filter: filter, configuration: config, delegate: output)
            try stream.addStreamOutput(output, type: .screen, sampleHandlerQueue: DispatchQueue(label: "macremote.capture"))
            try await stream.startCapture()
            report("Ekran yakalama aktif. MacRemote'u durdurmak için sunucu terminalinde Ctrl+C.")
            await Task.detached {
                let decoder = JSONDecoder()
                while let line = readLine() {
                    guard line.utf8.count <= 8192, let event = try? decoder.decode(InputEvent.self, from: Data(line.utf8)) else { continue }
                    controller.handle(event)
                }
                controller.releaseAll()
            }.value
            try await stream.stopCapture()
        } catch {
            report("MacRemoteAgent: \(error.localizedDescription)")
            exit(1)
        }
    }
}
