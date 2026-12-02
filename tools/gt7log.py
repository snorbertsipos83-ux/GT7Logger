"""GT7Logger napló (.gt7log) beolvasása és a GT7 csomagok visszafejtése.

Fájlformátum:
  fejléc: b"GT7LOG1\\n"
  rekordok egymás után:
    kind      uint8   1 = visszafejtett csomag, 2 = vissza nem fejthető nyers csomag,
                      3 = jelölés (UTF-8 szöveg), 4 = információ (UTF-8 szöveg)
    t         float64 másodperc a felvétel kezdete óta (little-endian)
    heartbeat uint8   az éppen küldött heartbeat karakter (A, B, C, ~)
    variant   uint8   melyik kulccsal sikerült visszafejteni (A, B, ~) vagy '?'
    length    uint16  az adat hossza (little-endian)
    payload   length bájt
"""
import struct
import sys

KEY = b"Simulator Interface Packet GT7 ver 0.0"[:32]
VARIANTS = [("A", 0xDEADBEAF), ("B", 0xDEADBEEF), ("~", 0x55FABB4F)]
MAGIC = 0x47375330


def _rotl(v, c):
    return ((v << c) & 0xFFFFFFFF) | (v >> (32 - c))


def _core(s):
    x = list(s)
    for _ in range(10):
        for a, b, c, d in ((0, 4, 8, 12), (5, 9, 13, 1), (10, 14, 2, 6), (15, 3, 7, 11),
                           (0, 1, 2, 3), (5, 6, 7, 4), (10, 11, 8, 9), (15, 12, 13, 14)):
            x[b] ^= _rotl((x[a] + x[d]) & 0xFFFFFFFF, 7)
            x[c] ^= _rotl((x[b] + x[a]) & 0xFFFFFFFF, 9)
            x[d] ^= _rotl((x[c] + x[b]) & 0xFFFFFFFF, 13)
            x[a] ^= _rotl((x[d] + x[c]) & 0xFFFFFFFF, 18)
    return [(x[i] + s[i]) & 0xFFFFFFFF for i in range(16)]


def salsa20_xor(data, key, nonce):
    k = struct.unpack("<8I", key)
    n = struct.unpack("<2I", nonce)
    out = bytearray(data)
    for block, off in enumerate(range(0, len(data), 64)):
        s = [0x61707865, *k[:4], 0x3320646E, n[0], n[1],
             block & 0xFFFFFFFF, block >> 32, 0x79622D32, *k[4:], 0x6B206574]
        ks = struct.pack("<16I", *_core(s))
        for j in range(min(64, len(data) - off)):
            out[off + j] ^= ks[j]
    return bytes(out)


def decrypt(packet):
    """Visszaadja: (visszafejtett bájtok, változat) vagy (None, None)."""
    if len(packet) < 0x44:
        return None, None
    iv1 = struct.unpack_from("<I", packet, 0x40)[0]
    for name, const in VARIANTS:
        nonce = struct.pack("<II", iv1 ^ const, iv1)
        d = salsa20_xor(packet, KEY, nonce)
        if struct.unpack_from("<I", d, 0)[0] == MAGIC:
            return d, name
    return None, None


def read_log(path):
    """Rekordok listája: dict(kind, t, heartbeat, variant, data)."""
    with open(path, "rb") as f:
        buf = f.read()
    if not buf.startswith(b"GT7LOG1\n"):
        raise ValueError("Nem GT7Logger fájl")
    pos, out = 8, []
    hdr = struct.Struct("<BdBBH")
    while pos + hdr.size <= len(buf):
        kind, t, hb, var, ln = hdr.unpack_from(buf, pos)
        pos += hdr.size
        data = buf[pos:pos + ln]
        pos += ln
        if len(data) < ln:
            break  # félbeszakadt utolsó rekord
        out.append(dict(kind=kind, t=t, heartbeat=chr(hb), variant=chr(var), data=data))
    return out


if __name__ == "__main__":
    recs = read_log(sys.argv[1])
    from collections import Counter
    print("rekordok:", len(recs))
    print("csomagok (heartbeat, változat, méret):",
          Counter((r["heartbeat"], r["variant"], len(r["data"])) for r in recs if r["kind"] in (1, 2)))
    for r in recs:
        if r["kind"] in (3, 4):
            print(f'{r["t"]:9.2f}s  {r["data"].decode("utf-8", "replace")}')
