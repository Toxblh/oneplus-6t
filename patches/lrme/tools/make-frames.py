#!/usr/bin/env python3
"""make-frames.py DIR WIDTH HEIGHT: ref.y8 and X_Y.y8, the reference moved X right and Y down, names as in lrme.py.
Two scales of texture: a search that goes downhill gets lost in pure noise of single pixels."""
import sys
from pathlib import Path
import numpy as np

SHIFTS = [(0, 0)] + [s for a in (1, 2, 4, 8, 11, 16) for s in ((a, 0), (-a, 0), (0, a), (0, -a))] \
    + [(-3, 2), (2, -3), (3, 1), (-1, -2), (7, 5)]


def blur(a, n):
    k = np.ones(n) / n
    for axis in (0, 1):
        a = np.apply_along_axis(lambda v: np.convolve(np.pad(v, n // 2, 'wrap'), k, 'valid')[:v.size], axis, a)
    return a


def make(folder, w, h, margin=16):
    rng = np.random.default_rng(845)
    size = (h + 2 * margin, w + 2 * margin)
    # the picture is cut out of a larger one, so the edges carry real texture and not a flat band
    big = sum(b / b.std() for b in (blur(rng.normal(size=size), 3), blur(blur(rng.normal(size=size), 9), 9)))
    big = np.clip(128 + 35 * big / big.std(), 16, 235).round().astype(np.uint8)
    cut = lambda x, y: big[margin - y:margin - y + h, margin - x:margin - x + w]
    folder.mkdir(parents=True, exist_ok=True)
    cut(0, 0).tofile(folder / 'ref.y8')
    for x, y in SHIFTS:
        cut(x, y).tofile(folder / f'{x}_{y}.y8')
    assert (cut(4, 2)[2:, 4:] == cut(0, 0)[:-2, :-4]).all()


make(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]))
