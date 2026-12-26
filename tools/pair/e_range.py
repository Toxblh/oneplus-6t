#!/usr/bin/env python3
"""E: how well stereo (tools/camera-stereo.py) can lead the lens, against the phase of the IMX519 alone.

All in dioptres. Blur circle = f^2/N * error = 10.6 um per dioptre, so the tolerance is known without a chart. The lens steps per dioptre
are NOT known: 55..111 follows from "a phase unit is 1/64 pixel" and 0.47 steps a unit. Both lenses stand at the same distance.
"""
import importlib.util, os, sys
import numpy as np
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('stereo', os.path.expanduser('~/git/oneplus-6t/tools/camera-stereo.py')); stereo = importlib.util.module_from_spec(spec); spec.loader.exec_module(stereo)
F, N, BLUR = 4.25e-3, 1.7, 4.25**2/1.7       # m; um of blur per dioptre
FR = 440.                                   # working grid of the plan, px
PX = 4250/FR                                # its pixel, um
H_FILM, H_PHOTO = 4640*1.22/1920/BLUR, 2*1.22/BLUR      # one pixel of 1080p; two pixels of the full picture
# Phone, 26.12.2026, d4.jsonl and c3.jsonl: lens moved by 10 with the scene at rest, gain 16, 30 ms: (lens, phase*0.47, its scatter)
SWEEP = {'d4': [(170, 20.98, 1.26), (180, 26.37, 1.45), (190, 37.36, .51), (200, 46.53, 1.92), (210, 52.91, 1.98), (220, 61.68, 2.58), (230, 67.23, .86)],
         'c3': [(170, 21.47, .34), (180, 28.38, 1.41), (200, 49.97, 2.75), (210, 55.52, 2.86), (220, 64.88, 3.17), (230, 69.7, 1.17), (250, 82.17, 1.67), (260, 89.2, 3.46), (280, 100.03, 2.6), (290, 108., 3.17)]}

def pair(rng, D, L, B, dn, gain=16, contrast=.25, h=64, w=160, mism=0.):
    """rectified crops at FR of a plane at D dioptres, lenses at L; dn: mean 8-bit DN of the 519. mism: extra dioptres of defocus in the second."""
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :]; k = np.hypot(fx, fy)
    S = np.fft.fft2(rng.normal(size=(h, w)))/np.maximum(k, .02)*np.exp(-2*(np.pi*k*.5)**2); S[0, 0] = 0; S *= contrast/np.fft.ifft2(S).real.std()
    r = np.sqrt((np.arange(48) + .5)/48); t = np.arange(48)*2.39996; px, py = r*np.cos(t), r*np.sin(t)
    def view(defocus, d, var, sites, kdn):
        R = abs(defocus)*BLUR/PX/2; otf = sum(np.exp(-2j*np.pi*R*(fx*a + fy*b)) for a, b in zip(px, py))/48
        im = np.maximum(1 + np.fft.ifft2(S*otf*np.exp(2j*np.pi*fx*d)).real, 0)*dn*kdn
        return rng.normal(im, np.sqrt(var(im)/sites))/kdn/dn*100
    a = view(D - L, 0, lambda m: .027*gain*m + .03 + .0024*gain**2, (PX/1.22)**2, 1)
    b = view(D - L + mism, FR*B*D, lambda m: .0206*gain/2*m + .02 + .001*(gain/2)**2, (PX/2)**2, 4/1.488*.0206/2/.027)
    return a, b

def measure(D, L, B, dn, n=24, seed=0, **k):
    rng = np.random.default_rng(seed); out = []
    for _ in range(n):
        a, b = pair(rng, D, L, B, dn, **k); d = stereo.disparity(a, b, 24)
        if d is not None: out.append(d/(FR*B) - D)
    return len(out)/n, (np.sqrt(np.mean(np.square(out))) if out else np.nan)

def fit(rows):
    x, y, s = np.array(rows).T; c = np.polyfit(x, y, 1); return c[0], np.std(y - np.polyval(c, x)), np.median(s)

def phase_steps(x, slope, rng, sd):       # what follow_phase would order when the lens is x steps off
    return np.sign(x)*np.minimum(np.abs(x), 180)*slope + rng.normal(0, sd, np.shape(x))

def pull(first, K, h, slope, rng, n=20000, bias_px=0., ois_deg=0., accept=.95, B=.010):
    """lens anywhere in 0..4 D, target anywhere in 0.2..3.3 D: share in tolerance after 1, 2, 3 commands"""
    D, L = rng.uniform(.2, 3.3, n), rng.uniform(0, 4, n); res = []
    for i in range(3):
        if i == 0 and first == 'stereo':
            got = rng.random(n) < accept; d = .05*rng.normal(size=n) + (bias_px*rng.normal(size=n) + FR*np.radians(ois_deg)*rng.normal(size=n))/(FR*B) + 5/K*rng.normal(size=n)   # 5 steps: table of the motor
            L = np.where(got, D + d, L + phase_steps((D - L)*K, slope, rng, 3)/K)
        elif first == 'stereo only': break
        else: L = L + phase_steps((D - L)*K, slope, rng, 3)/K
        res.append(100*np.mean(np.abs(D - L) < h))
    return res

def selftest():
    ok, e = measure(1., 1., .010, 40.); assert ok > .9 and e < .05, (ok, e)
    assert measure(1., 1., .010, 40., contrast=.002)[0] == 0        # a bare wall: silence, not a number
    r = np.random.default_rng(0); x = pull('phase', 80, H_FILM, 1., r); assert x[2] > 99
    assert abs(FR*.01*2 - 8.8) < 1e-9                              # the table of the plan, 0.5 m

if __name__ == '__main__':
    selftest(); print('self-check ok'); rng = np.random.default_rng(1)
    for u in (1.22, 2.44): print(f'steps per dioptre if the phase counts 1/64 of a {u} um pixel: {F*F*1e6/(u/64/(.424/N)/.47):.0f}')
    print(f'tolerance: 1080p +-{H_FILM:.2f} D, full photo +-{H_PHOTO:.2f} D = {H_FILM*55:.0f}..{H_FILM*111:.0f} and {H_PHOTO*55:.0f}..{H_PHOTO*111:.0f} steps')
    for k, v in SWEEP.items(): print('sweep %s: the phase shows %.2f of the way, curve %.1f steps, scatter %.1f steps at gain 16' % (k, *fit(v)))
    print('  -> scatter 1.5..3 steps = %.3f..%.3f D' % (1.5/111, 3/55))
    print('\nstereo, 48x36 px at f 440, base 10 mm, contrast 25 %. accepted %% / error D (random part)')
    print(' target    lens right, 40 DN    2 DN        0.3 DN      0.1 DN     | lens off by 1 D  2 D         3 D         4 D        | second lens off by 1 D')
    for z in (.25, .3, .5, 1, 2, 3, 5):
        D = 1/z; c = [measure(D, D, .01, q) for q in (40, 2, .3, .1)] + [measure(D, D + o, .01, 2) for o in (1, 2, 3, 4)] + [measure(D, D, .01, 2, mism=1.)]
        print(f' {z:4g} m   ' + ' '.join(f'{100*a:5.0f} {e:.3f}' for a, e in c))
    print('in metres at .057 D: ' + ', '.join(f'{z:g} m +-{100*z*z*.057:.1f} cm' for z in (.3, .5, 1, 2, 3, 5)) + '; tolerance of 1080p: ' + ', '.join(f'{z:g} m +-{100*z*z*H_FILM:.0f}' for z in (.3, .5, 1, 2)))
    print('\nbias in dioptres (tolerance %.2f): ' % H_FILM + ', '.join(f'{B:g} mm: rectification 0.15 px {.15/(FR*B*1e-3):.3f}, OIS 0.1 deg {np.radians(.1)/(B*1e-3):.2f}, 0.5 deg {np.radians(.5)/(B*1e-3):.2f}' for B in (8, 10, 15)))
    print(f'the lens of the 519 may stand off by no more than {np.degrees(H_FILM/2*.01):.3f} deg along the base = {H_FILM/2*.01*4250/1.22:.1f} px of the full picture, for the stereo to stay inside half of the tolerance')
    print('\nshare in tolerance (1080p) after command 1 / 2 / 3; lens 0..4 D, target 0.3..5 m')
    for K in (55, 80, 111):
        for name, kw in (('phase alone', dict(first='phase')), ('stereo first, OIS known', dict(first='stereo', bias_px=.15)), ('stereo first, OIS +-0.1 deg', dict(first='stereo', bias_px=.15, ois_deg=.1)), ('stereo first, OIS +-0.3 deg', dict(first='stereo', bias_px=.15, ois_deg=.3))):
            print(f'  {K:3} steps/D  {name:28}' + ' / '.join(f'{q:4.0f}' for q in pull(K=K, h=H_FILM, slope=.72, rng=rng, **kw)))
        print(f'  {K:3} steps/D  phase alone, slope put right ' + ' / '.join(f'{q:4.0f}' for q in pull('phase', K, H_FILM, 1., rng)))
