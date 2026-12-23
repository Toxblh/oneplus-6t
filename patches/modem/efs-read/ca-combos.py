"""LTE carrier aggregation combinations of the modem: NV 28874, from the raw EFS file or OnePlus' oem_stanvbk. Read only.
ca-combos.py FILE           the combinations
ca-combos.py FILE 1 7 29    those with all of these bands
File: u16, u16 unpacked size, zlib. Inside: u16 format, u16 count, then u16 tag and 6 x (u16 band, u8 class[, u8 antennas])."""
import collections, struct, sys, zlib

SIZE = {137: 3, 138: 3, 201: 4, 202: 4, 333: 9, 334: 9}   # tag: bytes per band; odd tags are downlink


def combos(raw):
    b = zlib.decompress(raw[4:])
    fmt, n = struct.unpack_from("<HH", b)
    o, dl, out = 4, None, []
    for _ in range(n):
        tag, = struct.unpack_from("<H", b, o)
        o += 2
        if tag not in SIZE:
            raise ValueError(f"tag {tag} at {o - 2} of {len(b)}, format {fmt}")
        cc = []
        for i in range(6):
            band, cl = struct.unpack_from("<HB", b, o + i * SIZE[tag])
            if band:
                cc.append((band, "ABCDEFGHI"[cl - 1] if cl else "?"))
        o += 6 * SIZE[tag]
        if tag % 2:
            dl = cc
        else:
            out.append((dl, cc))
    return out


def carriers(cc):
    return sum({"A": 1, "B": 2, "C": 2, "D": 3, "E": 4}.get(c, 1) for _, c in cc)


def packed(b):
    """Every 28874 record of oem_stanvbk: {(RF version, bytes)}"""
    out, o = set(), 72
    while o < len(b) - 12:
        n, t, _, v, _ = struct.unpack_from("<IBBBB", b, o)
        if t == 1 and 10 <= n <= 9000 and struct.unpack_from("<H", b, o + 8)[0] == 28874:
            z = b.find(b"\x78", o + 10, o + 24)
            if z > 0:
                out.add((v, b[z - 4:o + n]))
        o += n if 10 <= n <= 9000 and t in (1, 2) and b[o + 5] < 64 else 1
    return out


if __name__ == "__main__":
    b, want = open(sys.argv[1], "rb").read(), set(map(int, sys.argv[2:]))
    for v, raw in sorted(packed(b)) if len(b) > 100000 else [(None, b)]:
        try:
            cs = combos(raw)
        except (ValueError, zlib.error, struct.error) as e:
            print("RF", v, "bytes", len(raw), "?", e)
            continue
        dls = sorted({tuple(d) for d, _ in cs}, key=lambda d: (carriers(d), d))
        print("RF version", v, "bytes", len(raw), "entries", len(cs), "downlink sets", len(dls),
              "by carriers", dict(sorted(collections.Counter(map(carriers, dls)).items())))
        for d in dls:
            if want <= {x for x, _ in d} and want:
                print("  " + "-".join(f"{x}{c}" for x, c in d))
