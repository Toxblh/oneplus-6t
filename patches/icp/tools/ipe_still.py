#!/usr/bin/env python3
"""ipe_still.py FROM TO: 4K recipes that use the past picture only where the picture stands still for certain.
The other classes left a trail behind faint things and wiped out small letters that move."""
import struct,sys,pathlib
src,dst=map(pathlib.Path,sys.argv[1:]); dst.mkdir(exist_ok=True)
for f in sorted(src.glob('ipe4k*.bin')):
    d=bytearray(f.read_bytes()); o=struct.unpack_from('<I',d,16)[0]+0x310; b=list(struct.unpack_from('<18I',d,o)); print(f.name,b,end=' ')
    assert all(x<=1024 for x in b); n=[x if i%9==8 else 0 for i,x in enumerate(b)]; struct.pack_into('<18I',d,o,*n); (dst/f.name).write_bytes(d); print('->',n[8],n[17])
