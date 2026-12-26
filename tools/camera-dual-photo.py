#!/usr/bin/env python3
"""Synthetic test of low-frequency luminance fusion *after* alignment.

No calibration data or real images. Compare one or two sensors on the same
coarse grid. --response is the TRUE aux/main sensitivity at equal settings.
--bias is the fractional error in the calibration USED to convert back.
"""
import argparse

import numpy as np

# (shot, read constant, read quadratic, effective samples per coarse cell).
# Last column is an assumption, roughly the ratio of active pixel counts.
MAIN = (.027, .03, .0024, 3)
AUX = (.0206, .02, .001, 1)
GAIN = 4


def capture(rng, scene, sensor, count, exposure, bias=0.0):
    a, b, c, area = sensor
    mu = scene * exposure
    var = (a*GAIN*mu + b + c*GAIN**2) / area
    total = np.zeros_like(scene)
    peak = np.zeros_like(scene)
    for _ in range(count):
        dn = rng.normal(mu, np.sqrt(var))
        # One quantization per cell. DN units as in process.c, black removed.
        dn = (np.rint(np.clip(dn*4 + 64, 0, 1023)) - 64) / 4
        total += dn
        peak = np.maximum(peak, dn)
    scale = exposure * (1 + bias)
    return total / count / scale, peak >= (930-64)/4, (sensor, count, scale)


def variance(meta, estimate):
    (a, b, c, area), count, scale = meta
    return (a*GAIN*np.maximum(estimate, 0)*scale + b + c*GAIN**2) / (area*count*scale**2)


def fuse(main, other):
    x, clipped, mx = main
    y, full, my = other
    vx, vy = variance(mx, x), variance(my, x)
    # Include neighbours of disagreement and clipping in the veto.
    reject = clipped | full | (np.abs(x-y) > 3*np.sqrt(vx+vy))
    h, w = x.shape
    p = np.pad(reject, 1, constant_values=True)
    reject = np.logical_or.reduce([p[j:j+h, i:i+w] for j in range(3) for i in range(3)])
    w_other = np.where(reject, 0, vx/(vx+vy))
    return x + w_other*(y-x), w_other


def trial(args):
    rng = np.random.default_rng(args.seed)
    h, w = 240, 384
    y, x = np.indices((h, w))
    truth = 4 + np.sin(x/8) + np.sin(y/13)
    truth[50:180, 264:360] = 155  # bright window
    truth[62:172, 130:172] = 30  # foreground
    moved = truth.copy()
    moved[62:172, 130:200] = 4
    moved[62:172, 152:194] = 30
    # Residual horizontal error in units of this grid, after a hypothetical warp.
    aux_scene = moved*(1-args.shift) + np.roll(moved, 1, axis=1)*args.shift
    main = capture(rng, truth, MAIN, 8, 1)
    extra = capture(rng, moved, MAIN, 2, 4)
    dark = (x < 100) & (x > 8) & (y > 8) & (y < h-8)
    motion = np.abs(truth-moved) > 15
    window = truth > 100
    regions = [dark, motion, window]

    def report(name, value, weight):
        rmse = [np.sqrt(np.mean((value[m]-truth[m])**2)) for m in regions]
        print(f"{name:15} " + " ".join(f"{v:8.3f}" for v in rmse)
              + f" {100*np.mean(weight[dark] > 0):7.2f}%")

    print("case                dark   motion   window  dark used")
    report("8 main", main[0], np.zeros_like(truth))
    report("8+2 main x4", *fuse(main, extra))
    for scale in [1, 4]:
        aux = capture(rng, aux_scene, AUX, 2, scale*args.response, args.bias)
        report(f"naive aux x{scale}", (main[0]+aux[0])/2, np.ones_like(truth))
        merged, weight = fuse(main, aux)
        report(f"gated aux x{scale}", merged, weight)
        assert np.isfinite(merged).all() and np.all((weight >= 0) & (weight <= 1))
        assert np.array_equal(merged[weight == 0], main[0][weight == 0])
        assert not np.any(weight[aux[1]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=376)
    parser.add_argument("--response", type=float, default=1.0)
    parser.add_argument("--bias", type=float, default=0.0)
    parser.add_argument("--shift", type=float, default=.3)
    args = parser.parse_args()
    if not (.05 <= args.response <= 8 and -.9 <= args.bias <= 1 and 0 <= args.shift <= 1):
        parser.error("expected response 0.05..8, bias -0.9..1 and shift 0..1")
    trial(args)
