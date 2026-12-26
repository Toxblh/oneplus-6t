#!/usr/bin/env python3
"""The HLG film against the plain one of the same still scene: camera-hlg-check.py HLG.mp4 SDR.mp4
HLG is taken back to display light, 203 nits = the white of the plain film. In the mid tones both must agree; lights may be brighter."""
import subprocess, sys
import numpy as np
W, H = 480, 270
def rgb(f, ten):    # the samples as they are in the file: a scaler of ffmpeg may convert HLG by itself
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", "2", "-i", f, "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=True)
    w, h = 3840, 2160; v = np.frombuffer(p.stdout, "<u2" if ten else "u1").astype("f4") / (4 if ten else 1)
    small = lambda x, k: x.reshape(H, k, W, k).mean((1, 3))
    y = (small(v[:w*h].reshape(h, w), 8) - 16) / 219; u, z = [(small(v[w*h + i*w*h//4:][:w*h//4].reshape(h//2, w//2), 4) - 128) / 224 for i in range(2)]
    kr, kb = (.2627, .0593) if ten else (.2126, .0722); r, b = y + 2*(1-kr)*z, y + 2*(1-kb)*u
    return np.stack([r, (y - kr*r - kb*b) / (1-kr-kb), b], -1).clip(0, 1)
e = rgb(sys.argv[1], True); s = rgb(sys.argv[2], False)
a, b, c = .17883277, .28466892, .55991073
E = np.where(e <= .5, e * e / 3, (np.exp((e - c) / a) + b) / 12)
y = E @ [.2627, .678, .0593]
d = E * np.maximum(y, 1e-6)[..., None] ** .2 / .203
M = np.linalg.inv(np.array([[.6274, .3293, .0433], [.0691, .9195, .0114], [.0164, .0880, .8956]]))
h = d @ M.T; l = s ** 2.2
L = np.array([.2126, .7152, .0722]); yh, ys = h @ L, l @ L
print(f"signal: HLG highest {e.max():.2f}, SDR highest {s.max():.2f}, SDR white areas {(s.max(-1) > .98).mean() * 100:.2f} %")
for lo, hi in (.02, .08), (.08, .25), (.25, .6), (.6, 1.01):
    m = (ys > lo) & (ys < hi)
    if m.sum() < 200: continue
    k = np.median(yh[m] / ys[m]); q = [np.median((h[m] / yh[m][:, None])[:, i] / (l[m] / ys[m][:, None])[:, i].clip(.05)) for i in range(3)]
    print(f"light {lo:.2f}-{hi:.2f}: {m.mean() * 100:4.1f} % of the picture, HLG/SDR {k:.2f}, colour R {q[0]:.2f} G {q[1]:.2f} B {q[2]:.2f}")
