#!/usr/bin/env python3
"""ipe_still.py FROM TO: 4K recipes that use the past picture only where the picture stands still for certain.
The other classes left a trail behind faint things and wiped out small letters that move. A point stands still up to a difference
of 12 of 1023 and moves from 60; the factory's fallback, 20 and 307, let the past of anything faint through."""
import struct, sys, pathlib
WAS, NOW = (struct.pack('<9I', *[x] * 9) for x in (0x4cc00500, 0x0f000300))
src, dst = map(pathlib.Path, sys.argv[1:]); dst.mkdir(exist_ok=True)
for f in sorted(src.glob('ipe4k*.bin')):
    d = bytearray(f.read_bytes()); o = struct.unpack_from('<I', d, 16)[0] + 0x310; b = struct.unpack_from('<18I', d, o)
    assert all(x <= 1024 for x in b), f; struct.pack_into('<18I', d, o, *[x if i % 9 == 8 else 0 for i, x in enumerate(b)])
    n = d.count(WAS); assert n or NOW in d, f; (dst / f.name).write_bytes(d.replace(WAS, NOW)); print(f.name, 'light', b[8], 'colour', b[17], 'ranges', n)
