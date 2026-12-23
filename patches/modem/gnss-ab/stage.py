#!/usr/bin/python3 -I
"""Reassemble Qualcomm PIL images from read-only FAT mounts, validate against A."""
import hashlib
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

BASE = Path('/lib/firmware/droid-juicer/qcom/sdm845/OnePlus/enchilada')
ROOT = Path('/var/lib/op6t-gnss-ab')
PARTS = Path('/dev/disk/by-partlabel')


def assemble(image):
    mdt = (image/'modem.mdt').read_bytes()
    if mdt[:6] != b'\x7fELF\x01\x01':
        raise ValueError('expected ELF32 LE')
    offset, = struct.unpack_from('<I',mdt,28)
    size,count = struct.unpack_from('<HH',mdt,42)
    if size != 32 or not 1 <= count <= 100:
        raise ValueError('unexpected segment table')
    parts = []
    for i in range(count):
        _,off,_,_,length = struct.unpack_from('<5I',mdt,offset+i*size)
        if not length:
            continue
        part = image/f'modem.b{i:02d}'
        if part.stat().st_size != length or off+length > 128*1024*1024:
            raise ValueError(f'bad segment {part.name}')
        parts.append((off,length,part))
    data = bytearray()
    for off,length,part in sorted(parts):
        if off < len(data):
            raise ValueError('overlapping segments')
        data.extend(bytes(off-len(data)))
        data.extend(part.read_bytes())
    return data


def read_slot(slot):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(['mount','-t','vfat','-o','ro,nodev,nosuid,noexec',
                        PARTS/f'modem_{slot}',tmp],check=True)
        try:
            image = Path(tmp)/'image'
            return {'modem.mbn':assemble(image),'mba.mbn':(image/'mba.mbn').read_bytes()}
        finally:
            subprocess.run(['umount',tmp],check=True)


def stage():
    os.umask(0o077)
    ROOT.mkdir(mode=0o700,exist_ok=True)
    digests = []
    for slot in ('a','b'):
        images = read_slot(slot)
        revision = re.search(rb'QC_IMAGE_VERSION_STRING=MPSS[\w.\-]+',images['modem.mbn'])
        if not revision:
            raise ValueError('no MPSS build ID')
        print(slot,revision.group().decode())
        for name,data in images.items():
            digest = hashlib.sha256(data).hexdigest()
            print(slot,name,len(data),digest)
            if slot == 'a':
                if data != (BASE/name).read_bytes():
                    raise ValueError(f'A differs from installed {name}')
            else:
                if (ROOT/'b').is_mount():
                    raise RuntimeError('test active')
                (ROOT/'b').mkdir(exist_ok=True)
                (ROOT/'b'/name).write_bytes(data)
                digests.append(f'{digest}  {name}\n')
        del data,images
    (ROOT/'b'/'SHA256SUMS').write_text(''.join(digests))


if __name__ == '__main__':
    stage()
