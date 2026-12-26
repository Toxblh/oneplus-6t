#!/usr/bin/env python3
"""Exercise the IMX519 develop() on synthetic RAW10. No device, external photos or OpenCV.

Run from the repository root. --app points to camera-ppp with the OP6T patches.
Dimensions are reduced in a temporary translation unit. Do not extrapolate timings.
"""
import argparse
import ctypes as ct
from pathlib import Path
import subprocess
import tempfile

import numpy as np

W, H, CROP = 1152, 896, 32
BRIDGE = r"""
int probe(uint16_t *f, int n, int longs, int fine, uint8_t *rgb, double *out, uint8_t *map) {
    uint8_t *frames[32];
    if (n > 32) return -1;
    for (int i = 0; i < n; i++) frames[i] = (uint8_t *)(f + (size_t)i*W*H);
    PppShot shot = {.gain = 4, .wb_r = .55, .wb_b = .507, .bits = 10,
                    .superres = fine ? 2 : 0, .nlong = longs, .ratio = 4, .long_gain = 4};
#ifdef SPOT /* since 0037 the engine may be told where the subject is */
    memcpy(shot.spot, (float[4]) {.4f, .37f, .6f, .63f}, sizeof shot.spot);
#endif
    PppReport r;
    if (develop(frames, n, &shot, rgb, &r)) return -1;
    out[0] = r.used; out[1] = r.reference; out[2] = r.gain ? r.gain_max : 0;
    out[3] = r.gain_w; out[4] = r.gain_h;
    out[5] = r.ms_align; out[6] = r.ms_merge; out[7] = r.ms_finish;
    if (map && r.gain) memcpy(map, r.gain, (size_t) r.gain_w * r.gain_h);
    free(r.gain);
    return 0;
}
"""


def build(app, tmp, pin_first=False, spot=False):
    src = app.resolve() / "src"
    engine = (src / "process-imx519.c").read_text()
    for key, dim in (("W", W), ("H", H), ("PPP_CROP", CROP)):
        lines = [s for s in engine.splitlines() if s.startswith(f"#define {key} ")]
        if len(lines) != 1:
            raise ValueError(f"unexpected {key} in process-imx519.c")
        engine = engine.replace(lines[0], f"#define {key} {dim}")
    unit = Path(tmp) / "probe.c"
    if pin_first:
        # Only the local copy is changed. Quoted #include in probe.c picks it up.
        code = (src / "process.c").read_text()
        marker = "float rg = shot->wb_r"
        if code.count(marker) != 1:
            raise ValueError("cannot locate the reference selection in process.c")
        (Path(tmp) / "process.c").write_text(code.replace(marker, "j->ref = 0; " + marker))
    unit.write_text(engine + "\n" + BRIDGE)
    so = unit.with_suffix(".so")
    subprocess.run(["cc", "-std=gnu11", "-O3", "-fPIC", "-shared", "-I", str(src), *(["-DSPOT"] if spot else []),
                    str(unit), "-o", str(so), "-pthread", "-lm"], check=True)
    fn = ct.CDLL(str(so)).probe
    array = np.ctypeslib.ndpointer
    fn.argtypes = [array(np.uint16, 3, flags="C_CONTIGUOUS"), ct.c_int, ct.c_int, ct.c_int,
                   array(np.uint8, 3, flags="C_CONTIGUOUS"), array(np.float64, 1, flags="C_CONTIGUOUS"), ct.c_void_p]
    fn.restype = ct.c_int
    return fn


def sample_raw(rng, dn):
    # Approximation of noise_params() in 8-bit DN above black, gain 4.
    noisy = dn + rng.normal(size=dn.shape) * np.sqrt(.027*4*dn + .03 + .0024*16)
    return np.rint(np.clip(64 + 4*noisy, 0, 1023)).astype(np.uint16)


def draw(seed):
    y, x = np.indices((H, W))
    rng = np.random.default_rng(seed)
    # The flat dark patch and tiny bright window both lie within the 2x crop.
    grey = 20 + rng.uniform(-10, 10, size=(H//8, W//8)).repeat(8, 0).repeat(8, 1)
    grey[300:590, 330:580] = 3
    grey[300:380, 660:720] = 186
    grey[423:577, 630:790] = 12 + 5 * np.sin(2*np.pi*x[423:577, 630:790]/6)
    mosaic = np.array([[.55, 1.0], [1.0, .507]])[y % 2, x % 2]
    frames = []
    for k in range(14):
        scale = 1 if k < 12 else 4
        frames.append(sample_raw(rng, grey * mosaic * scale))
    return np.stack(frames)


def focus_trial(fn, seed):
    """A stress test of reference selection, bypassing the capture/AF state machine."""
    y, x = np.indices((H, W))
    rng = np.random.default_rng(seed)
    mosaic = np.array([[.55, 1.0], [1.0, .507]])[y % 2, x % 2]
    subject = (abs(x-W//2) < 120) & (abs(y-H//2) < 120)
    # Simulate defocus by attenuating a single spatial frequency on one plane.
    texture = np.where(subject, np.sin(2*np.pi*x/16), np.cos(2*np.pi*y/16))
    frames = []
    for k in range(8):
        amplitude = np.where(subject == (k < 4), 10, 2)
        frames.append(sample_raw(rng, (40 + amplitude*texture)*mosaic))
    print("focus test: sharp subject in original frames 0..3, sharp background in 4..7")
    for order in (list(range(4)), list(range(8)), list(reversed(range(8)))):
        rgb = np.empty((H-2*CROP, W-2*CROP, 3), np.uint8)
        out = np.zeros(8, np.float64)
        data = np.stack([frames[i] for i in order])
        if fn(data, len(data), 0, False, rgb, out, None):
            raise RuntimeError("develop failed")
        cy, cx = H//2-CROP, W//2-CROP
        roi = rgb[cy-80:cy+80, cx-80:cx+80] @ np.array([.2126, .7152, .0722])
        contrast = 2*abs(np.fft.rfft(roi.mean(axis=0))[10])/160
        print(f"input {order[0]}..{order[-1]}  ref {order[int(out[1])]}  "
              f"used {int(out[0])}  subject amplitude {contrast:.2f}")


def hdr_trial(fn, seed, zoom):
    """A lit window with a sign in it, in a dim room: what is left of the sign in the photo and in its HDR rendition."""
    y, x = np.indices((H, W))
    rng = np.random.default_rng(seed)
    mosaic = np.array([[.55, 1.0], [1.0, .507]])[y % 2, x % 2]
    light = 8 + rng.uniform(-3, 3, size=(H//8, W//8)).repeat(8, 0).repeat(8, 1)
    window = (abs(y-H//2) < 110) & (abs(x-W//2) < 200)
    bars = 1 + .25*np.sign(np.sin(2*np.pi*x/48))
    light = np.where(window, 130*bars, light)
    lamp = (abs(y-H//2) < 24) & (abs(x-W//2-240) < 24)
    light = np.where(lamp, 235., light)
    frames = [sample_raw(rng, light*mosaic) for _ in range(12 if zoom == 2 else 8)]
    frames += [] if zoom == 2 else [sample_raw(rng, light*mosaic*4) for _ in range(2)]
    rgb = np.empty((H-2*CROP, W-2*CROP, 3), np.uint8)
    out = np.zeros(8, np.float64)
    gmap = np.zeros((rgb.shape[0]//8, rgb.shape[1]//8), np.uint8)
    if fn(np.stack(frames), len(frames), 0 if zoom == 2 else 2, zoom == 2, rgb, out, gmap.ctypes.data):
        raise RuntimeError("develop failed")
    lin = (rgb/255.)
    lin = np.where(lin <= .04045, lin/12.92, ((lin+.055)/1.055)**2.4) @ np.array([.2126, .7152, .0722])
    # bilinear, as a viewer reads the map
    gy, gx = [(np.arange(n)+.5)/8-.5 for n in lin.shape]
    gy, gx = np.clip(gy, 0, gmap.shape[0]-1.001), np.clip(gx, 0, gmap.shape[1]-1.001)
    iy, ix = gy.astype(int), gx.astype(int)
    fy, fx = (gy-iy)[:, None], (gx-ix)[None]
    g = gmap.astype(float)
    g = (1-fy)*((1-fx)*g[iy][:, ix]+fx*g[iy][:, ix+1]) + fy*((1-fx)*g[iy+1][:, ix]+fx*g[iy+1][:, ix+1])
    hdr = (lin+1/64)*2**(g/255*out[2]) - 1/64
    cy, cx = lin.shape[0]//2, lin.shape[1]//2
    k, half = zoom, 24*zoom//2

    def swing(a):       # bright against dark bars, away from their edges, stops; the sign has 0.74
        row = a[cy-40:cy+40].mean(axis=0)
        t = np.arange(-3, 3)*48*k
        hi = np.mean([row[cx+i+half-6:cx+i+half+6].mean() for i in t])
        lo = np.mean([row[cx+i+3*half-6:cx+i+3*half+6].mean() for i in t])
        return abs(np.log2(hi/lo)), max(hi, lo)
    s, h = swing(lin), swing(hdr)
    edge = cy-110*k      # the room just outside the window: light that the coarse map spills there
    room = hdr[edge-6*k:edge-2*k, cx-60:cx+60].mean()/lin[edge-6*k:edge-2*k, cx-60:cx+60].mean()
    print(f"{zoom}x  map {out[2]:.2f} stops  sign: SDR {s[0]:.2f} stops at {s[1]:.2f}, HDR {h[0]:.2f} at {h[1]:.2f}  "
          f"spill on the room {np.log2(room):.2f} stops")


def run(fn, frames, short, longs, zoom, timing):
    data = frames[list(range(short)) + list(range(12, 12 + longs))]
    rgb = np.empty((H-2*CROP, W-2*CROP, 3), np.uint8)
    out = np.zeros(8, np.float64)
    if fn(data, len(data), longs, zoom == 2, rgb, out, None):
        raise RuntimeError("develop failed")
    used, ref, stops, gw, gh = out[:5]
    if not (1 <= used <= len(data) and 0 <= ref < short):
        raise AssertionError(f"invalid report: {out}")
    if stops and (gw, gh) != (rgb.shape[1]//8, rgb.shape[0]//8):
        raise AssertionError("gain map and output crop disagree")
    if zoom == 1:
        lum = rgb @ np.array([.2126, .7152, .0722])

        def roi(y, x, h, w):
            return lum[y-CROP:y-CROP+h, x-CROP:x-CROP+w]

        # RMS of adjacent differences / sqrt(2), and fundamental of a 6px grating.
        flat = roi(360, 390, 160, 120)
        noise = np.sqrt(np.mean(np.diff(flat, axis=1)**2)/2)
        bars = roi(449, 650, 96, 120).mean(axis=0)
        amplitude = 2*abs(np.fft.rfft(bars)[20])/len(bars)
        quality = f"{noise:6.3f} {amplitude:6.2f}"
    else:
        quality = "     -      -"
    print(f"{short:2d}+{longs} {zoom}x {used:4.0f} {ref:3.0f} {quality} "
          f"{gw:.0f}x{gh:.0f} {stops:.2f}" +
          (f"   {out[5]:.1f} {out[6]:.1f} {out[7]:.1f}" if timing else ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, default=Path(__file__).resolve().parents[1]/"camera-ppp")
    parser.add_argument("--seed", type=int, default=519)
    parser.add_argument("--time", action="store_true", help="include host stage timings, ms")
    parser.add_argument("--focus", action="store_true", help="test target vs background reference choice")
    parser.add_argument("--pin-first", action="store_true", help="force first input as reference in focus test")
    parser.add_argument("--hdr", action="store_true", help="a sign in a lit window")
    parser.add_argument("--spot", action="store_true", help="tell the engine where the subject is (0037 and later)")
    args = parser.parse_args()
    if args.pin_first and not args.focus:
        parser.error("--pin-first requires --focus")
    with tempfile.TemporaryDirectory() as tmp:
        fn = build(args.app, tmp, args.pin_first, args.spot)
        if args.focus:
            if args.pin_first:
                print("Override: first input as reference in temporary build")
            focus_trial(fn, args.seed)
            return
        if args.hdr:
            for zoom in 1, 2:
                hdr_trial(fn, args.seed, zoom)
            return
        frames = draw(args.seed)
        print(" S+L  Z used ref  noise   bars map   stops" + ("  align merge finish" if args.time else ""))
        for s, l, z in [(1, 0, 1), (4, 0, 1), (8, 0, 1), (4, 1, 1), (8, 2, 1), (12, 0, 2)]:
            run(fn, frames, s, l, z, args.time)


if __name__ == "__main__":
    main()
