import Foundation

/// Salsa20 adatfolyam-titkosító (20 kör), a GT7 telemetria visszafejtéséhez.
enum Salsa20 {
    static func xor(_ input: [UInt8], key: [UInt8], nonce: [UInt8]) -> [UInt8] {
        precondition(key.count == 32 && nonce.count == 8)
        var s = [UInt32](repeating: 0, count: 16)
        s[0] = 0x61707865; s[5] = 0x3320646e; s[10] = 0x79622d32; s[15] = 0x6b206574
        for i in 0..<4 {
            s[1 + i] = le32(key, i * 4)
            s[11 + i] = le32(key, 16 + i * 4)
        }
        s[6] = le32(nonce, 0)
        s[7] = le32(nonce, 4)

        var out = input
        var counter: UInt64 = 0
        var offset = 0
        while offset < input.count {
            s[8] = UInt32(truncatingIfNeeded: counter)
            s[9] = UInt32(truncatingIfNeeded: counter >> 32)
            let block = core(s)
            let n = min(64, input.count - offset)
            for j in 0..<n {
                let word = block[j / 4]
                out[offset + j] ^= UInt8(truncatingIfNeeded: word >> UInt32((j % 4) * 8))
            }
            offset += 64
            counter += 1
        }
        return out
    }

    static func le32(_ b: [UInt8], _ i: Int) -> UInt32 {
        UInt32(b[i]) | UInt32(b[i + 1]) << 8 | UInt32(b[i + 2]) << 16 | UInt32(b[i + 3]) << 24
    }

    private static func rotl(_ v: UInt32, _ n: UInt32) -> UInt32 {
        (v << n) | (v >> (32 - n))
    }

    private static func quarter(_ x: inout [UInt32], _ a: Int, _ b: Int, _ c: Int, _ d: Int) {
        x[b] ^= rotl(x[a] &+ x[d], 7)
        x[c] ^= rotl(x[b] &+ x[a], 9)
        x[d] ^= rotl(x[c] &+ x[b], 13)
        x[a] ^= rotl(x[d] &+ x[c], 18)
    }

    private static func core(_ s: [UInt32]) -> [UInt32] {
        var x = s
        for _ in 0..<10 {
            // oszlopok
            quarter(&x, 0, 4, 8, 12)
            quarter(&x, 5, 9, 13, 1)
            quarter(&x, 10, 14, 2, 6)
            quarter(&x, 15, 3, 7, 11)
            // sorok
            quarter(&x, 0, 1, 2, 3)
            quarter(&x, 5, 6, 7, 4)
            quarter(&x, 10, 11, 8, 9)
            quarter(&x, 15, 12, 13, 14)
        }
        for i in 0..<16 { x[i] = x[i] &+ s[i] }
        return x
    }
}

/// GT7 csomagok visszafejtése. Mindhárom ismert kulcsváltozatot kipróbálja,
/// így akkor is működik, ha a játék más típusú csomagot küld, mint amit kértünk.
enum GT7Crypto {
    static let key: [UInt8] = Array("Simulator Interface Packet GT7 ver 0.0".utf8.prefix(32))
    static let variants: [(name: UInt8, xor: UInt32)] = [
        (UInt8(ascii: "A"), 0xDEADBEAF),
        (UInt8(ascii: "B"), 0xDEADBEEF),
        (UInt8(ascii: "~"), 0x55FABB4F),
    ]

    /// Visszaadja a visszafejtett csomagot és a változat betűjét, vagy nil-t.
    static func decrypt(_ packet: [UInt8]) -> (data: [UInt8], variant: UInt8)? {
        guard packet.count >= 0x44 else { return nil }
        let iv1 = Salsa20.le32(packet, 0x40)
        for v in variants {
            let iv2 = iv1 ^ v.xor
            let nonce = bytes(iv2) + bytes(iv1)
            let d = Salsa20.xor(packet, key: key, nonce: nonce)
            // magic 0x47375330 = "0S7G" little-endian
            if d[0] == 0x30 && d[1] == 0x53 && d[2] == 0x37 && d[3] == 0x47 {
                return (d, v.name)
            }
        }
        return nil
    }

    private static func bytes(_ v: UInt32) -> [UInt8] {
        [UInt8(truncatingIfNeeded: v), UInt8(truncatingIfNeeded: v >> 8),
         UInt8(truncatingIfNeeded: v >> 16), UInt8(truncatingIfNeeded: v >> 24)]
    }
}
