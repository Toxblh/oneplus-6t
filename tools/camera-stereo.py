"""Sparse disparity on an already rectified, horizontal stereo pair.

Run without arguments for a synthetic blur/noise experiment. For real data
pass an NPZ with two aligned 2-D luminance crops 'left', 'right' in 0..255.
The target must cover the central 48x36 pixels. See docs/camera-video.md.
"""
import argparse

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


def match(a, b, x, y, maximum, direction):
    """ZNCC profile, with one guard sample at either end for peak fitting."""
    r = 5
    offsets = direction * np.arange(-1, maximum + 2)
    lo, hi = x + offsets.min() - r, x + offsets.max() + r + 1
    if lo < 0 or hi > b.shape[1]:
        return None
    ref = a[y-r:y+r+1, x-r:x+r+1]
    ref = ref - ref.mean()
    if ref.std() < 4:
        return None
    windows = sliding_window_view(b[y-r:y+r+1, lo:hi], 2*r+1, axis=1)
    patches = windows[:, offsets - offsets.min(), :].transpose(1, 0, 2)
    patches = patches - patches.mean(axis=(1, 2), keepdims=True)
    std = patches.std(axis=(1, 2))
    score = (patches * ref).mean(axis=(1, 2)) / (ref.std() * np.maximum(std, 1e-6))
    k = int(score.argmax())
    if k == 0 or k == len(score)-1 or score[k] < .70 or std[k] < 4:
        return None
    other = score[np.abs(np.arange(len(score)) - k) > 2]
    if score[k] - other.max() < .10:
        return None
    l, m, h = score[k-1:k+2]
    curvature = 2*m - l - h
    if curvature < .02:
        return None
    return k - 1 + .5 * (h - l) / curvature


def disparity(left, right, maximum=20):
    left, right = (np.asarray(image, dtype=np.float64) for image in (left, right))
    if left.ndim != 2 or left.shape != right.shape or maximum < 4:
        raise ValueError("expected equally sized 2-D arrays and maximum >= 4")
    h, w = left.shape
    if h < 36 or w < 2 * (maximum + 26):
        raise ValueError("include more context around the target")
    good = []
    for y in h//2 + np.array([-12, 0, 12]):
        for x in w//2 + np.array([-18, -6, 6, 18]):
            d = match(left, right, x, y, maximum, -1)
            if d is None:
                continue
            back = match(right, left, x-round(d), y, maximum, 1)
            if back is not None and abs(d - back) <= .75:
                good.append(d)
    if len(good) < 7:
        return None
    good = np.asarray(good)
    same = good[np.abs(good - np.median(good)) <= .5]
    if len(same) < 7:
        return None
    return float(np.median(same))


def smooth(image):
    """Approximate sigma=1 px with two separable five-tap passes."""
    kernel = np.array([1, 4, 6, 4, 1]) / 16
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (2, 2)
        windows = sliding_window_view(np.pad(image, pad, mode="reflect"), 5, axis=axis)
        image = windows @ kernel
    return image


def experiment():
    # One textured plane, periodic extension far outside the sampled patches.
    rng = np.random.default_rng(519)
    h, w = 64, 128
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :]
    radius = 2 * np.pi**2 * (fx**2 + fy**2)
    true_d = 3.75
    trials = 30
    flat = np.full((h, w), 100.)
    stripes = 100 + 60 * np.cos(2*np.pi*np.arange(w)/6) + flat*0
    assert disparity(flat, flat) is None
    assert disparity(stripes, np.roll(stripes, -4, axis=1)) is None
    print("sigma_L sigma_R bias_px smooth_L accepted  median_abs_error_px")
    for sl, sr, bias in [(0, 0, 0), (1, 1, 0), (0, 2, 0), (3, 3, 0), (1, 1, 1)]:
        results = {False: []}
        if sl == 0 and sr == 2:
            results[True] = []
        for _ in range(trials):
            scene = np.fft.fft2(rng.normal(size=(h, w))) * np.exp(-radius * .8**2)

            def image(sigma, shift, gain):
                filt = np.exp(-radius * sigma**2 + 2j*np.pi*fx*shift)
                signal = np.fft.ifft2(scene * filt).real
                return np.clip(gain*(110 + 90*signal) + rng.normal(0, 2, (h, w)), 0, 255)

            a, b = image(sl, 0, 1), image(sr, true_d + bias, .8)
            for filtered, errors in results.items():
                d = disparity(smooth(a) if filtered else a, b)
                if d is not None:
                    errors.append(abs(d - true_d))
        for filtered, errors in results.items():
            error = f"{np.median(errors):.3f}" if errors else "n/a"
            print(f"{sl:7} {sr:7} {bias:7} {str(filtered):>8} {len(errors):3}/{trials}    {error}")
            if sl == sr == 0:
                assert len(errors) == trials and max(errors) < .15


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair", nargs="?", help="rectified NPZ")
    parser.add_argument("--maximum", type=int, default=20, help="maximum disparity in px for NPZ")
    parser.add_argument("--smooth-left", action="store_true", help="filter the left crop of the NPZ")
    args = parser.parse_args()
    if args.pair:
        with np.load(args.pair, allow_pickle=False) as pair:
            left = pair["left"]
            d = disparity(smooth(left) if args.smooth_left else left, pair["right"], args.maximum)
            print("reject" if d is None else f"{d:.3f} px")
    else:
        experiment()
