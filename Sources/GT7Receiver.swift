import Foundation
import Darwin

/// UDP-kapcsolat a PS5-tel: a 33740-es porton fogad, a PS5 33739-es portjára küldi a heartbeatet.
/// Saját háttérszálon fut, hogy a 60 csomag / mp ne terhelje a kijelzőt.
final class GT7Receiver: @unchecked Sendable {
    static let receivePort: UInt16 = 33740
    static let sendPort: UInt16 = 33739

    /// Minden beérkezett csomagnál meghívódik (háttérszálon): nyers bájtok + az aktuális heartbeat.
    var onPacket: (([UInt8], UInt8) -> Void)?
    /// Hibaüzenet a kezelőfelületnek.
    var onError: ((String) -> Void)?

    private let lock = NSLock()
    private var _heartbeat: UInt8 = UInt8(ascii: "~")
    private var _running = false
    private var fd: Int32 = -1
    private var ps5Address = sockaddr_in()

    var heartbeat: UInt8 {
        get { lock.lock(); defer { lock.unlock() }; return _heartbeat }
        set { lock.lock(); _heartbeat = newValue; lock.unlock() }
    }

    private var running: Bool {
        get { lock.lock(); defer { lock.unlock() }; return _running }
        set { lock.lock(); _running = newValue; lock.unlock() }
    }

    func start(ps5IP: String) -> Bool {
        stop()

        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = GT7Receiver.sendPort.bigEndian
        guard inet_pton(AF_INET, ps5IP.trimmingCharacters(in: .whitespaces), &addr.sin_addr) == 1 else {
            onError?("Hibás PS5 IP-cím")
            return false
        }
        ps5Address = addr

        let s = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP)
        guard s >= 0 else { onError?("Nem sikerült hálózati kapcsolatot nyitni"); return false }

        var yes: Int32 = 1
        setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))
        var timeout = timeval(tv_sec: 0, tv_usec: 200_000)   // 0,2 mp, hogy a heartbeat időben menjen
        setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &timeout, socklen_t(MemoryLayout<timeval>.size))
        var bufSize: Int32 = 1 << 20
        setsockopt(s, SOL_SOCKET, SO_RCVBUF, &bufSize, socklen_t(MemoryLayout<Int32>.size))

        var local = sockaddr_in()
        local.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        local.sin_family = sa_family_t(AF_INET)
        local.sin_port = GT7Receiver.receivePort.bigEndian
        local.sin_addr = in_addr(s_addr: INADDR_ANY)
        let bound = withUnsafePointer(to: &local) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(s, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        guard bound == 0 else {
            Darwin.close(s)
            onError?("A 33740-es port foglalt")
            return false
        }

        fd = s
        running = true
        let thread = Thread { [weak self] in self?.loop() }
        thread.name = "GT7Receiver"
        thread.qualityOfService = .userInteractive
        thread.start()
        return true
    }

    func stop() {
        running = false
        if fd >= 0 {
            Darwin.close(fd)
            fd = -1
        }
    }

    private func sendHeartbeat(_ char: UInt8) {
        var addr = ps5Address
        var byte = char
        _ = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                sendto(fd, &byte, 1, 0, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
    }

    private func loop() {
        var buffer = [UInt8](repeating: 0, count: 4096)
        var lastHeartbeat = 0.0
        let socketFD = fd
        while running {
            let now = CFAbsoluteTimeGetCurrent()
            let hb = heartbeat
            if now - lastHeartbeat > 1.0 {
                sendHeartbeat(hb)
                lastHeartbeat = now
            }
            let n = buffer.withUnsafeMutableBytes { recv(socketFD, $0.baseAddress, $0.count, 0) }
            if n > 0 {
                onPacket?(Array(buffer[0..<n]), hb)
            }
        }
    }
}
