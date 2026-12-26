#!/usr/bin/env python3
"""F, switching IMX519 <-> IMX376K in a 1080p film: what one matrix leaves on two depths, and what detail there is at 2x.

Shift: f_out * B * |D_target - D_background| with the picture aligned at the target. Detail: grey 1/f texture, exact folding of the spectrum
by the pixel lattice, noise by the engine's coefficients, plain green demosaic; coherence with the scene at each frequency.
"""
import numpy as np
P = 244.                                    # um, a whole number of pixels of every sensor
FOUT = {1: 4250/1.22*1920/4640, 2: 4250/1.22*1920/2320}      # focal length in pixels of the 1080p picture
def shift(zoom, B_mm, zt, zb): return FOUT[zoom]*B_mm*1e-3*(1/zt - 1/zb)

def optics(k, sigma):
    q = np.minimum(k*.00055*1.7, 1); return 2/np.pi*(np.arccos(q) - q*np.sqrt(1 - q*q))*np.exp(-2*(np.pi*k*1e-3*sigma)**2)       # k in lp/mm, f/1.7, 550 nm

def coherence(pitch, aperture, e_um2, read_e, sigma, seed, pair=0., green=True):
    """|coherence|^2 by rings of 1/P, for one Bayer picture. pair: distance of the two summed sites (same-colour 2x2 binning), um"""
    rng = np.random.default_rng(seed); n = round(P/pitch); m = 150; i = np.arange(-m, m + 1); ky, kx = np.meshgrid(i, i, indexing='ij'); k = np.hypot(kx, ky)
    half = rng.normal(size=k.shape) + 1j*rng.normal(size=k.shape); s = (half + np.conj(half[::-1, ::-1]))/np.maximum(k, 3); s[m, m] = 0
    s *= .25/np.sqrt((abs(s)**2).sum()); mm = 1e3/P                       # rms contrast 25 %
    t = s*optics(k*mm, sigma)*np.sinc(kx*aperture/P)*np.sinc(ky*aperture/P)
    if pair: t = t*np.cos(np.pi*kx*pair/P)*np.cos(np.pi*ky*pair/P)
    fold = np.zeros((n, n), complex); np.add.at(fold, (ky % n, kx % n), t); im = np.fft.ifft2(fold).real*n*n
    e = e_um2*(aperture**2)*(4 if pair else 1); im = im + rng.normal(size=im.shape)*np.sqrt((1 + np.clip(im, -1, 3))/e + read_e**2/e**2)
    if green:                                                            # green at half the sites, the rest from its four neighbours
        y, x = np.indices((n, n)); g = (x + y) % 2 == 0; im = np.where(g, im, sum(np.roll(im, d, a) for d in (1, -1) for a in (0, 1))/4)
    r = np.fft.fft2(im)/n**2; own = r[ky % n, kx % n]; ring = k.astype(int); ok = (np.maximum(abs(kx), abs(ky)) < n/2)
    bins = lambda v: np.bincount(ring.ravel(), weights=np.where(ok, v, 0).ravel(), minlength=m)[:m]
    c = np.hypot(bins((np.conj(s)*own).real), bins((np.conj(s)*own).imag))**2/np.maximum(bins(abs(s)**2)*bins(abs(own)**2), 1e-30); c[n//2:] = 0
    return np.arange(m)*mm, c

def detail(name, seeds=6, **k):
    c = np.mean([coherence(seed=q, **k)[1] for q in range(seeds)], 0); f = np.arange(len(c))*1e3/P; lim = 960/2.8304        # Nyquist of 1920 across half the 519's width
    good = [q for q in range(4, len(c)) if c[q] < .5]; use = (f > 20) & (f <= lim); info = np.sum(-np.log2(1 - np.minimum(c[use], .9999))*f[use])
    print(f"  {name:32}{f[good[0]]:8.0f} lp/mm{min(f[good[0]]/lim, 1)*100:7.0f} % of 1080p{c[np.searchsorted(f, 120)]:8.2f}{c[np.searchsorted(f, 200)]:7.2f}{c[np.searchsorted(f, 300)]:7.2f}{info/1e3:9.1f}"); return f[good[0]], info

def selftest():
    assert abs(shift(1, 10, .5, 1e9) - FOUT[1]*.02) < 1e-6 and shift(2, 10, 1, 1) == 0
    f, c = coherence(1.22, 1.22, 1e9, 0, 0, 1, green=False); assert c[20:60].min() > .97      # below folding and without noise: the scene itself
    f, c = coherence(2.0, 2.0, 1e9, 0, 0, 1, green=False); assert c[70:].max() == 0           # nothing beyond the lattice: 250 lp/mm

if __name__ == '__main__':
    selftest(); print('self-check ok')
    Z = (.3, .5, .7, 1, 1.5, 2, 3, 5)
    print('background shift, pixels of the 1080p picture, aligned at the target (base 10 mm; x0.8 / x1.5 for 8 / 15 mm)\n target m' + ''.join(f'{z:8g}' for z in Z))
    for zoom in (1, 2):
        for zb in (2, 5, 1e9): print(f' {zoom}x, wall ' + ('far ' if zb > 99 else f'{zb:g} m ') + ''.join(f'{shift(zoom, 10, z, zb):8.1f}' if z < zb else '       -' for z in Z))
    for zoom in (1, 2): print(f'  {zoom}x: under 1 px only within {1/(FOUT[zoom]*.01):.3f} dioptre of the target: a far background needs a target beyond {FOUT[zoom]*.01:.0f} m; at 2 m the depth may be +-{100*4/(FOUT[zoom]*.01):.0f} cm')
    print('matrix fixed for 1 m: shift of the TARGET itself, px at 2x' + ''.join(f'  {z:g} m {shift(2, 10, z, 1):+.1f}' for z in Z))
    print('error of the target after a correct matrix: distance known to 0.057 D (plan: 0.25 px at f 440) leaves %.1f px at 1x, %.1f at 2x; to 0.02 D: %.1f, %.1f' % tuple(FOUT[z]*.01*d for d in (.057, .02) for z in (1, 2)))
    print('a smooth crop of one camera: 0 px of jump on every depth')
    for sigma in (.4, .8):
        for label, e in (('light: 1000 e/um2', 1000.), ('room: 60 e/um2', 60.), ('dark: 6 e/um2', 6.)):
            print(f'\ndetail at 2x, aberrations sigma {sigma} um, {label:20}  coherence^2=0.5 at          120    200    300 lp/mm   bits')
            detail('519 crop of 4640 (2320 wide)', pitch=1.22, aperture=1.22, e_um2=e, read_e=2., sigma=sigma)
            detail('376K 2592 (1415 wide)', pitch=2., aperture=2., e_um2=e, read_e=1.7, sigma=sigma)
            detail('519 now: 2328 binned (1160)', pitch=2.44, aperture=1.22, pair=2.44, e_um2=e, read_e=3., sigma=sigma)
