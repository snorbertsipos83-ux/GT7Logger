import AVFoundation
import Combine
import Foundation
import UIKit

/// Élő értékek a kijelzőhöz (a háttérszál írja, a kijelző 10x / mp olvassa).
struct LiveStats {
    var packets = 0
    var undecrypted = 0
    var sizes: [String: Int] = [:]        // "~ 344 bájt" -> darab
    var speedKmh: Float = 0
    var rpm: Float = 0
    var gear = 0
    var throttle = 0
    var brake = 0
    var lap = 0
    var unknownD4: [Float] = []           // 0xD4–0xF0
    var unknownTilde: [String] = []       // a ~ csomag ismeretlen mezői
    var lastPacketTime: CFAbsoluteTime = 0
}

/// Szálbiztos tároló az élő értékeknek.
final class StatsBox: @unchecked Sendable {
    let lock = NSLock()
    var value = LiveStats()
}

@MainActor
final class Logger: NSObject, ObservableObject {
    @Published var ps5IP: String = UserDefaults.standard.string(forKey: "ps5IP") ?? "192.168.1.50" {
        didSet { UserDefaults.standard.set(ps5IP, forKey: "ps5IP") }
    }
    @Published var heartbeat: Character = "~" {
        didSet { receiver.heartbeat = UInt8(ascii: heartbeat.unicodeScalars.first ?? "~") }
    }
    @Published var isRecording = false
    @Published var status = "Leállítva"
    @Published var stats = LiveStats()
    @Published var packetsPerSecond = 0
    @Published var markerCount = 0
    @Published var sessions: [URL] = []

    @Published var experiment: Experiment?
    @Published var stepIndex = 0
    @Published var stepRemaining: Int?

    private let receiver = GT7Receiver()
    nonisolated private let recorder = Recorder()
    nonisolated private let box = StatsBox()
    private var uiTimer: Timer?
    private var lastCount = 0
    private var lastRateTime = CFAbsoluteTimeGetCurrent()
    private var stepTask: Task<Void, Never>?
    private var heartbeatBeforeExperiment: Character = "~"
    private let speech = AVSpeechSynthesizer()

    override init() {
        super.init()
        receiver.onPacket = { [weak self] bytes, hb in self?.handle(bytes, heartbeat: hb) }
        receiver.onError = { [weak self] msg in
            Task { @MainActor in self?.status = msg }
        }
        try? AVAudioSession.sharedInstance().setCategory(.playback, options: [.mixWithOthers, .duckOthers])
        refreshSessions()
    }

    // MARK: - Felvétel

    func start() {
        guard !isRecording else { return }
        box.lock.lock(); box.value = LiveStats(); box.lock.unlock()
        guard let url = recorder.begin() else { status = "Nem sikerült fájlt létrehozni"; return }
        receiver.heartbeat = UInt8(ascii: heartbeat.unicodeScalars.first ?? "~")
        guard receiver.start(ps5IP: ps5IP) else { recorder.end(); return }
        recorder.text(.info, "PS5=\(ps5IP) heartbeat=\(heartbeat) app=GT7Logger 1.0 iOS=\(UIDevice.current.systemVersion)",
                      heartbeat: receiver.heartbeat)
        isRecording = true
        markerCount = 0
        status = "Várakozás az adatra… (\(url.lastPathComponent))"
        UIApplication.shared.isIdleTimerDisabled = true
        uiTimer = Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.refreshUI() }
        }
    }

    func stop() {
        guard isRecording else { return }
        cancelExperiment()
        receiver.stop()
        recorder.end()
        uiTimer?.invalidate()
        uiTimer = nil
        isRecording = false
        status = "Leállítva – a felvétel mentve"
        UIApplication.shared.isIdleTimerDisabled = false
        refreshSessions()
    }

    func mark(_ text: String? = nil) {
        guard isRecording else { return }
        markerCount += 1
        let label = text ?? "Jelölés \(markerCount)"
        recorder.text(.marker, label, heartbeat: receiver.heartbeat)
        if text == nil { speak(label) }
    }

    func refreshSessions() {
        let files = (try? FileManager.default.contentsOfDirectory(at: Recorder.folder, includingPropertiesForKeys: nil)) ?? []
        sessions = files.filter { $0.pathExtension == "gt7log" }.sorted { $0.lastPathComponent > $1.lastPathComponent }
    }

    func delete(_ url: URL) {
        try? FileManager.default.removeItem(at: url)
        refreshSessions()
    }

    // MARK: - Csomagok (háttérszálon)

    nonisolated private func handle(_ packet: [UInt8], heartbeat hb: UInt8) {
        if let r = GT7Crypto.decrypt(packet) {
            recorder.write(.packet, heartbeat: hb, variant: r.variant, payload: r.data)
            box.lock.lock()
            Logger.update(&box.value, data: r.data, variant: r.variant)
            box.lock.unlock()
        } else {
            recorder.write(.raw, heartbeat: hb, variant: UInt8(ascii: "?"), payload: packet)
            box.lock.lock()
            box.value.undecrypted += 1
            box.value.sizes["? \(packet.count) bájt", default: 0] += 1
            box.value.lastPacketTime = CFAbsoluteTimeGetCurrent()
            box.lock.unlock()
        }
    }

    nonisolated private static func update(_ s: inout LiveStats, data d: [UInt8], variant: UInt8) {
        func f32(_ o: Int) -> Float {
            guard o + 4 <= d.count else { return .nan }
            return Float(bitPattern: Salsa20.le32(d, o))
        }
        s.packets += 1
        s.lastPacketTime = CFAbsoluteTimeGetCurrent()
        s.sizes["\(Character(UnicodeScalar(variant))) \(d.count) bájt", default: 0] += 1
        s.speedKmh = f32(0x4C) * 3.6
        s.rpm = f32(0x3C)
        if d.count > 0x92 {
            s.gear = Int(d[0x90] & 0x0F)
            s.throttle = Int(d[0x91])
            s.brake = Int(d[0x92])
            s.lap = Int(UInt16(d[0x74]) | UInt16(d[0x75]) << 8)
        }
        s.unknownD4 = stride(from: 0xD4, through: 0xF0, by: 4).map { f32($0) }
        if d.count >= 0x158 {
            s.unknownTilde = [
                "0x13E: \(d[0x13E])",
                "0x13F: \(d[0x13F])",
                String(format: "0x154: %.4f", f32(0x154)),
            ]
        } else {
            s.unknownTilde = []
        }
    }

    private func refreshUI() {
        box.lock.lock(); let s = box.value; box.lock.unlock()
        stats = s
        let now = CFAbsoluteTimeGetCurrent()
        if now - lastRateTime >= 1 {
            let total = s.packets + s.undecrypted
            packetsPerSecond = Int(Double(total - lastCount) / (now - lastRateTime))
            lastCount = total
            lastRateTime = now
        }
        if isRecording {
            if s.lastPacketTime == 0 {
                status = "Várakozás az adatra… (fut a GT7? jó a PS5 IP-címe?)"
            } else if now - s.lastPacketTime > 2 {
                status = "Nem jön adat (szünet / menü?)"
            } else {
                status = "Felvétel fut"
            }
        }
    }

    // MARK: - Kísérletek

    func startExperiment(_ e: Experiment) {
        guard isRecording else { status = "Előbb indítsd el a felvételt"; return }
        cancelExperiment()
        heartbeatBeforeExperiment = heartbeat
        experiment = e
        stepIndex = 0
        recorder.text(.marker, "KÍSÉRLET KEZDETE | \(e.id) | \(e.title)", heartbeat: receiver.heartbeat)
        runStep()
    }

    func nextStep() {
        guard let e = experiment else { return }
        stepTask?.cancel()
        stepIndex += 1
        if stepIndex >= e.steps.count {
            recorder.text(.marker, "KÍSÉRLET VÉGE | \(e.id)", heartbeat: receiver.heartbeat)
            speak("A kísérlet véget ért. Köszönöm.")
            finishExperiment()
        } else {
            runStep()
        }
    }

    func cancelExperiment() {
        guard let e = experiment else { return }
        stepTask?.cancel()
        recorder.text(.marker, "KÍSÉRLET MEGSZAKÍTVA | \(e.id)", heartbeat: receiver.heartbeat)
        finishExperiment()
    }

    private func finishExperiment() {
        experiment = nil
        stepRemaining = nil
        heartbeat = heartbeatBeforeExperiment
    }

    private func runStep() {
        guard let e = experiment else { return }
        let step = e.steps[stepIndex]
        if let hb = step.heartbeat { heartbeat = hb }
        recorder.text(.marker, "LÉPÉS | \(e.id) | \(stepIndex + 1) | \(step.text)", heartbeat: receiver.heartbeat)
        speak(step.text)
        stepRemaining = step.seconds
        guard let seconds = step.seconds else { return }
        stepTask = Task { [weak self] in
            for remaining in stride(from: seconds, to: 0, by: -1) {
                self?.stepRemaining = remaining
                try? await Task.sleep(nanoseconds: 1_000_000_000)
                if Task.isCancelled { return }
            }
            self?.nextStep()
        }
    }

    private func speak(_ text: String) {
        let u = AVSpeechUtterance(string: text)
        u.voice = AVSpeechSynthesisVoice(language: "hu-HU")
        u.rate = AVSpeechUtteranceDefaultSpeechRate
        speech.stopSpeaking(at: .immediate)
        speech.speak(u)
    }
}
