import Foundation

/// A felvétel fájlba írása (.gt7log). A formátum leírása: tools/gt7log.py
final class Recorder: @unchecked Sendable {
    enum Kind: UInt8 {
        case packet = 1      // visszafejtett csomag
        case raw = 2         // vissza nem fejthető nyers csomag
        case marker = 3      // jelölés
        case info = 4        // információ (beállítások stb.)
    }

    private let queue = DispatchQueue(label: "Recorder")
    private var handle: FileHandle?
    private var buffer = Data()
    private var start = CFAbsoluteTimeGetCurrent()
    private(set) var url: URL?

    static var folder: URL {
        FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    }

    func begin() -> URL? {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd_HH-mm-ss"
        let fileURL = Recorder.folder.appendingPathComponent("GT7_\(f.string(from: Date())).gt7log")
        guard FileManager.default.createFile(atPath: fileURL.path, contents: Data("GT7LOG1\n".utf8)),
              let h = try? FileHandle(forWritingTo: fileURL) else { return nil }
        h.seekToEndOfFile()
        queue.sync {
            handle = h
            buffer = Data()
            start = CFAbsoluteTimeGetCurrent()
            url = fileURL
        }
        return fileURL
    }

    func write(_ kind: Kind, heartbeat: UInt8, variant: UInt8, payload: [UInt8]) {
        let now = CFAbsoluteTimeGetCurrent()
        queue.async { [self] in
            guard handle != nil else { return }
            var rec = Data(capacity: 13 + payload.count)
            rec.append(kind.rawValue)
            var t = (now - start).bitPattern.littleEndian
            withUnsafeBytes(of: &t) { rec.append(contentsOf: $0) }
            rec.append(heartbeat)
            rec.append(variant)
            var len = UInt16(clamping: payload.count).littleEndian
            withUnsafeBytes(of: &len) { rec.append(contentsOf: $0) }
            rec.append(contentsOf: payload.prefix(Int(UInt16.max)))
            buffer.append(rec)
            if buffer.count > 64 * 1024 { flush() }
        }
    }

    func text(_ kind: Kind, _ s: String, heartbeat: UInt8) {
        write(kind, heartbeat: heartbeat, variant: UInt8(ascii: "-"), payload: Array(s.utf8))
    }

    func end() {
        queue.sync {
            flush()
            try? handle?.close()
            handle = nil
        }
    }

    private func flush() {
        guard let handle, !buffer.isEmpty else { return }
        handle.write(buffer)
        buffer.removeAll(keepingCapacity: true)
    }
}
