#!/usr/bin/python3
"""Prints the gamma table the kernel holds for the first CRTC (GAMMA_LUT), and its DRM properties. Needs group video."""
import ctypes as C, glob, struct

d = C.CDLL("libdrm.so.2")


class Res(C.Structure):
    _fields_ = [("nfb", C.c_int), ("fbs", C.c_void_p), ("ncrtc", C.c_int), ("crtcs", C.POINTER(C.c_uint32))]


class Props(C.Structure):
    _fields_ = [("n", C.c_uint32), ("ids", C.POINTER(C.c_uint32)), ("vals", C.POINTER(C.c_uint64))]


class Prop(C.Structure):
    _fields_ = [("id", C.c_uint32), ("flags", C.c_uint32), ("name", C.c_char * 32)]


class Blob(C.Structure):
    _fields_ = [("id", C.c_uint32), ("len", C.c_uint32), ("data", C.c_void_p)]


d.drmModeGetResources.restype = C.POINTER(Res)
d.drmModeObjectGetProperties.restype = C.POINTER(Props)
d.drmModeGetProperty.restype = C.POINTER(Prop)
d.drmModeGetPropertyBlob.restype = C.POINTER(Blob)
f = open(glob.glob("/dev/dri/card*")[0], "rb+", buffering=0)
fd = f.fileno()
crtc = d.drmModeGetResources(fd).contents.crtcs[0]
p = d.drmModeObjectGetProperties(fd, crtc, 0xcccccccc).contents
for i in range(p.n):
    name = d.drmModeGetProperty(fd, p.ids[i]).contents.name.decode()
    if name not in ("GAMMA_LUT", "CTM", "GAMMA_LUT_SIZE", "ACTIVE"):
        continue
    if name in ("GAMMA_LUT", "CTM") and p.vals[i]:
        b = d.drmModeGetPropertyBlob(fd, C.c_uint32(p.vals[i])).contents
        raw = C.string_at(b.data, b.len)
        if name == "GAMMA_LUT":
            lut = list(struct.iter_unpack("<4H", raw))
            r, g, bl, _ = lut[-1]
            print(f"{name}: {len(lut)} entries, last {r} {g} {bl}, G/R {g / r:.3f} B/R {bl / r:.3f}")
            continue
    print(f"{name}: {p.vals[i]}")
