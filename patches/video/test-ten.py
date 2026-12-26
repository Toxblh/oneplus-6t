#!/usr/bin/env python3
"""Ten bits through the encoder: a slow ramp in P010, HEVC Main 10 out, decoded in software.
  test-ten.py make FILE [W H]     a frame with all 877 levels of video range, 64..940
  test-ten.py check FILE.hevc [W H]  levels that came back and the error; eight bits could give 220 at most"""
import subprocess, sys
import numpy as np
W, H = (int(a) for a in sys.argv[3:5]) if len(sys.argv) > 4 else (1920, 1080)
ramp = np.linspace(64, 940, W * 4)          # four bands, each a quarter of the range
truth = np.empty((H, W))
for b in range(4):
    truth[b * H // 4:(b + 1) * H // 4] = ramp[b * W:(b + 1) * W]
if sys.argv[1] == "make":
    y = np.round(truth).astype("<u2") << 6
    open(sys.argv[2], "wb").write(y.tobytes() + np.full(W * H // 2, 512 << 6, "<u2").tobytes())
else:
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", sys.argv[2], "-frames:v", "1", "-vf", f"select=gte(n\\,20),crop={W}:{H}:0:0", "-f", "rawvideo", "-pix_fmt", "yuv420p10le", "-"], capture_output=True, check=True)
    y = np.frombuffer(p.stdout, "<u2")[:W * H].reshape(H, W).astype(float)
    m = np.concatenate([y[b * H // 4 + 20:(b + 1) * H // 4 - 20].mean(0) for b in range(4)])
    print("levels", len(np.unique(y)), "error, mean of a column: median %.2f worst %.2f of 1023" % (np.median(abs(m - ramp)), abs(m - ramp).max()))
    sys.exit(len(np.unique(y)) < 600)
