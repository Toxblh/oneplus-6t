#!/usr/bin/env python3
"""make-pictures.py DIR: drawn faces for camfd-test, nobody's photo. X_Y_SIZE.y8 holds an upright face whose
centre is X, Y and whose width is about SIZE; none-*.y8 hold no face. PNG copies are for the eye."""
import sys
from pathlib import Path
import numpy as np
from PIL import Image

SIZES = {'qvga': (320, 240), 'vga': (640, 480), 'wqvga': (427, 240)}


def head(n=512):
    """Grey head and its mask on an n x n square; the face is 1 wide, from -0.5 to 0.5, the square 2 wide."""
    y, x = np.mgrid[-1:1:n * 1j, -1:1:n * 1j]
    blob = lambda cx, cy, rx, ry, p=2: np.exp(-(np.abs((x - cx) / rx) ** p + np.abs((y - cy) / ry) ** p))
    both = lambda cx, cy, rx, ry, p=2: blob(cx, cy, rx, ry, p) + blob(-cx, cy, rx, ry, p)
    edge = lambda d, w=0.015: 1 / (1 + np.exp(np.clip(d / w, -50, 50)))
    # skull narrower at the chin
    half = 0.5 - 0.16 * np.clip(y - 0.05, 0, 1) ** 1.3 / 0.5
    face = edge(np.hypot(x / half, (y - 0.03) / 0.66) - 1, 0.03)
    neck = edge(np.abs(x) - 0.27) * edge(0.35 - y) * edge(y - 0.95, .03)
    body = edge(np.hypot(x / 0.95, (y - 1.2) / 0.42) - 1, 0.03)
    hair = edge(np.hypot(x / 0.57, (y + 0.12) / 0.66) - 1, 0.03) * edge(y - 0.25, 0.1)
    skin = 178 - 45 * np.abs(x / 0.5) ** 2.5 - 14 * (y - 0.0) + 14 * x
    skin += 22 * blob(0, -0.33, 0.28, 0.14) + 16 * both(0.25, 0.16, 0.12, 0.1) + 14 * blob(0, 0.52, 0.12, 0.07)
    skin += 26 * blob(0, 0.0, 0.035, 0.2) + 18 * blob(0, 0.17, 0.06, 0.05)          # bridge and tip of the nose
    skin -= 48 * both(0.21, -0.1, 0.13, 0.075) + 20 * both(0.07, -0.02, 0.035, 0.12)  # sockets, sides of the nose
    skin -= 80 * both(0.05, 0.232, 0.026, 0.014) + 26 * blob(0, 0.25, 0.1, 0.022)      # nostrils, shadow below
    skin -= 24 * blob(0, 0.45, 0.13, 0.03) + 14 * both(0.17, 0.27, 0.03, 0.1)
    skin -= 85 * both(0.215, -0.205 , 0.125, 0.026, 3)                                 # brows
    white = both(0.21, -0.08, 0.088, 0.036, 3)
    skin = skin * (1 - np.clip(white, 0, 1)) + 190 * np.clip(white, 0, 1)
    skin -= 150 * np.clip(both(0.21, -0.08, 0.04, 0.042, 4), 0, 1) + 70 * both(0.21, -0.118, 0.1, 0.014, 3)
    skin += 90 * both(0.222, -0.093, 0.01, 0.01)
    skin -= 48 * blob(0, 0.355, 0.15, 0.028, 3) + 40 * blob(0, 0.395, 0.12, 0.026, 3) + 65 * blob(0, 0.373, 0.16, 0.009, 4)
    out = np.full_like(x, 0.0)
    out = out * (1 - body) + 75 * body
    out = out * (1 - neck) + (125 - 30 * blob(0, 0.55, 0.4, 0.2)) * neck
    out = out * (1 - hair) + (42 + 10 * np.sin(40 * x)) * hair
    front = face * edge(-0.44 - y + 0.12 * x ** 2 + 0.03 * np.sin(9 * x), 0.03)        # the hair line
    out = out * (1 - front) + skin * front
    return np.clip(out, 0, 255), np.clip(np.maximum.reduce([face, neck, body, hair]), 0, 1)


def scene(rng, w, h):
    """A room out of focus: soft light and a few flat things, nothing like a face."""
    y, x = np.mgrid[0:h, 0:w]
    s = 120 + 40 * x / w - 25 * y / h
    for _ in range(7):
        cx, cy, a, b = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(.05, .2) * w, rng.uniform(.1, .5) * h
        s += rng.uniform(-35, 35) / ((1 + np.exp((abs(x - cx) - a) / 4)) * (1 + np.exp((abs(y - cy) - b) / 4)))
    return s


def put(s, size, cx, cy, turn=0):
    grey, mask = (Image.fromarray(a.astype(np.float32)).rotate(turn, Image.BICUBIC).resize((2 * size,) * 2, Image.BOX)
                  for a in HEAD)
    grey, mask = np.asarray(grey), np.asarray(mask)
    x0, y0 = cx - size, cy - size
    a, b, c, d = max(0, -x0), max(0, -y0), min(2 * size, s.shape[1] - x0), min(2 * size, s.shape[0] - y0)
    m = mask[b:d, a:c]
    v = s[y0 + b:y0 + d, x0 + a:x0 + c]
    v[:] = v * (1 - m) + grey[b:d, a:c] * m


def save(folder, name, s, rng, noise=2):
    p = np.clip(s + rng.normal(0, noise, s.shape), 0, 255).round().astype(np.uint8)
    p.tofile(folder / f'{name}.y8')
    Image.fromarray(p).save(folder / f'{name}.png')


HEAD = head()
if __name__ == '__main__':
    for kind, (w, h) in SIZES.items():
        folder, rng, k = Path(sys.argv[1]) / kind, np.random.default_rng(41), h // 240
        folder.mkdir(parents=True, exist_ok=True)
        room = scene(rng, w, h)
        faces = [[(w // 2 // k, 120, 100)], [(w // 2 // k, 120, 60)], [(w // 2 // k, 120, 40)], [(80, 90, 70)],
                 [(w // k - 80, 150, 70)], [(80, 80, 60), (w // k - 90, 140, 80)]]
        for f in faces:
            s = room.copy()
            for x, y, size in f:
                put(s, size * k, x * k, y * k)
            save(folder, '_'.join(str(v * k) for t in f for v in t), s, rng)
        save(folder, 'none-room', room, rng)
        save(folder, 'none-noise', np.full((h, w), 128.), rng, 40)
        s = room.copy()                       # the same head upside down: only dir=3 and 8 may find it
        put(s, 100 * k, w // 2, h // 2, 180)
        save(folder, 'turned180', s, rng)
