#!/usr/bin/env python3
"""P5, shadows: IMX519 alone against IMX519 + IMX376K for the same time after the button.

Grid: 1/4 of the main width (cell 4.88 um on the sensor). Both views are rendered from one 3-D scene (slanted
wall, two objects, bright window), the disparity is FOUND in the noisy pictures, then the plan's vetoes and weights apply.
Fused is only the low band of luminance, as docs/camera-photo.md says. Neutral grey, no mosaic: site counts only.
"""
import argparse
import numpy as np
np.seterr(over='ignore')

A5, B5, C5 = .027, .03, .0024       # process-imx519.c, 8-bit DN: shot per gain, read, read per gain^2
A3, B3, C3 = .0206, .02, .001       # process-imx376.c
PIX5, PIX3, CELL = 1.22**2, 2.0**2, 4.88**2     # um^2; 376K always sums 2x2 of 1.0 um
N5, N3 = CELL/PIX5, CELL/PIX3       # samples in a cell: 16 and 5.95
FQ = 4250/4.88                      # focal length in cells, both cameras 4.25 mm f/1.7
H, W = 256, 416

def group(mu5, gain, n, t, main, qe=1.):
    """(mean, variance) in main DN per short exposure, for n frames t times as long. mu5: DN of the 519 for a short one."""
    if main: a, b, c, g, sites, k = A5, B5, C5, gain, N5, 1.
    else:    a, b, c, g, sites = A3, B3, C3, gain/2, N3; k = qe*PIX3/PIX5*(A3*g)/(A5*gain)   # DN of 376K per DN of 519
    dn = np.maximum(mu5, 0)*k*t
    return (a*g*dn + b + c*g*g)/(sites*n*(k*t)**2)

def ideal(S, gain, main, aux, qe=1.):
    info = sum(1/group(S, gain, n, t, True) for n, t in main)
    return 10*np.log10(1 + sum(1/group(S, gain, n, t, False, qe) for n, t in aux)/info)

class Scene:
    def __init__(s, rng, S):
        s.S = S; s.f = rng.normal(0, 1, (3, 40, 2)); s.p = rng.uniform(0, 6.283, (3, 40))
        r = np.exp(rng.uniform(np.log(.01), np.log(.22), (3, 40))); s.f *= (r/np.hypot(s.f[..., 0], s.f[..., 1]))[..., None]; s.a = r**-.5
        s.tint = rng.normal(0, 1, 4)        # a surface's colour turns into its own response error
    def tex(s, i, x, y):
        v = np.zeros_like(x)
        for (fx, fy), p, a in zip(s.f[i], s.p[i], s.a[i]): v += a*np.cos(2*np.pi*(fx*x + fy*y) + p)
        return 1 + s.contrast*v/np.sqrt((s.a[i]**2).sum()/2)
    contrast = .12
    def view(s, base, gain_err=0., tint=0., black=0., warp=(0., 0.), move=0., blur=0.):
        """base: baseline in cells per dioptre. warp: (rows off, scale error); move: the near one's rows; blur: hand shake along the diagonal."""
        out = 0; steps = np.linspace(-.5, .5, 5 if blur else 1)*blur*.707
        for q in steps:
            y, x = np.indices((H, W)).astype(float); y = (y - H/2)*(1 + warp[1]) + H/2 + warp[0] + q; x = (x - W/2)*(1 + warp[1]) + W/2 + q
            xb = x + base*(.25 + .25*x/W)                                   # wall: 4 m at the left to 2 m at the right
            L = s.S*s.tex(0, xb, y); e = s.tint[0]*np.ones_like(x)
            g = (np.abs(xb - 70) < 35) & (np.abs(y - 200) < 30); L = np.where(g, s.S*(1 + .3*np.cos(2*np.pi*xb/6)), L)     # fine grating in the shadow
            w = 1/(1 + np.exp(-(np.minimum(45 - np.abs(xb - 330), 40 - np.abs(y - 60)))/.4)); L = L*(1 - w) + 40*s.S*w
            for i, (D, cx, cy, rx, ry, lum) in enumerate([(.67, 300, 190, 45, 50, 1.6), (1.25, 165, 120, 38, 75, 3.)]):
                xf = x + base*D; yf = y - (move if i else 0)
                m = 1/(1 + np.exp(-(1 - np.hypot((xf - cx)/rx, (yf - cy)/ry))*rx/.4))
                L = L*(1 - m) + lum*s.S*s.tex(i + 1, xf, yf)*m; e = np.where(m > .5, s.tint[i + 1], e)
            out = out + L*(1 + gain_err + tint*e)
        return out/len(steps) + black
    def edges(s, r=5):
        """cells near any depth edge or the window"""
        y, x = np.indices((H, W)).astype(float); xb = x
        near = (np.abs(np.minimum(45 - np.abs(xb - 330), 40 - np.abs(y - 60))) < r)
        for cx, cy, rx, ry in [(300, 190, 45, 50), (165, 120, 38, 75)]: near |= np.abs(1 - np.hypot((x - cx)/rx, (y - cy)/ry))*rx < r
        return near

def box(a, r):
    p = np.pad(a, ((r + 1, r), (r + 1, r)), mode='edge').cumsum(0).cumsum(1); n = 2*r + 1
    return (p[n:, n:] - p[:-n, n:] - p[n:, :-n] + p[:-n, :-n])/n**2

def sample(im, x, y):
    x = np.clip(x, 0, W - 1.001); y = np.clip(y, 0, H - 1.001); i, j = x.astype(int), y.astype(int); u, v = x - i, y - j
    w = [(1-u)*(1-v), u*(1-v), (1-u)*v, u*v]
    return w[0]*im[j, i] + w[1]*im[j, i+1] + w[2]*im[j+1, i] + w[3]*im[j+1, i+1], sum(q*q for q in w)

def flow(a, b, dmax, r=7):
    """dense ZNCC, a(x) ~ b(x - d). Returns d, dy, ok (texture, unique, back again)."""
    def stat(i): m = box(i, r); return i, m, np.maximum(box(i*i, r) - m*m, 1e-9)
    (a, ma, va), (b, mb, vb) = stat(a), stat(b); ds, dys = np.arange(-2, dmax + 1), (-1, 0, 1); vol = np.empty((3, len(ds), H, W), np.float32)
    for j, dy in enumerate(dys):
        for i, d in enumerate(ds):
            s = lambda q: np.roll(q, (dy, d), (0, 1)); vol[j, i] = (box(a*s(b), r) - ma*s(mb))/np.sqrt(va*s(vb))
    best = vol.max(0); k = np.clip(best.argmax(0), 1, len(ds) - 2)
    take = lambda q: np.take_along_axis(best, q[None], 0)[0]; m, l, h = take(k), take(k - 1), take(k + 1)
    d = ds[k] + np.clip(.5*(h - l)/np.maximum(2*m - l - h, 1e-6), -.5, .5)
    far = np.abs(np.arange(len(ds))[:, None, None] - k) > 2; second = np.where(far, best, -1).max(0)
    # the other way: volume of b's cells is the same one, sheared
    back = np.stack([np.roll(best[i], -dd, 1) for i, dd in enumerate(ds)]).argmax(0); yy, xx = np.indices((H, W))
    again = ds[back[yy, np.clip(np.rint(xx - d).astype(int), 0, W - 1)]]
    vy = vol[:, k, yy, xx]; jy = vy.argmax(0); c = 2*vy[1] - vy[0] - vy[2]; dy = np.where((jy == 1) & (c > 1e-3), .5*(vy[2] - vy[0])/np.maximum(c, 1e-3), jy - 1.)
    return d, dy, (m > .6) & (m - second > .1) & (np.abs(again - d) <= 1) & (xx - d > 1)

def fill(d, ok):
    """places without texture take the distance around them, if everything around agrees"""
    n = box(ok.astype(float), 14); m = box(np.where(ok, d, 0), 14)/np.maximum(n, 1e-6); sd = np.sqrt(np.maximum(box(np.where(ok, d*d, 0), 14)/np.maximum(n, 1e-6) - m*m, 0))
    return np.where(ok, d, m), ok | ((n > .1) & (sd < .7))

def merge(A, va, B, vb, d, dy, ok, sflow, sresp, sblack, S, weight=None, level=False):
    y, x = np.indices((H, W)).astype(float); Bw, n = sample(B, x - d, y - dy)
    if level:   # take only what is finer than 21 cells: the slow error of colour, black and shading goes away with the slow signal
        see = (ok & (box(A, 2) < 6*S) & (np.abs(box(A - Bw, 1)) < .15*S + .1*box(A, 1))).astype(float); part = box(see, 10); Bw = Bw - box(see*(Bw - A), 10)/np.maximum(part, 1e-6); ok = ok & (part > .2)
    if weight is None:
        sm = box(Bw, 1); gy, gx = np.gradient(sm); vreg = (gx**2 + gy**2)*sflow**2 + (sm*sresp)**2 + sblack**2
        bad = ~ok | (np.abs(A - Bw) > 3*np.sqrt(va + vb + vreg)) | (box(A, 2) > 6*S); bad = box(bad.astype(float), 1) > 1e-6
        weight = np.where(bad, 0, va/(va + vb + vreg))
    return A + weight*(Bw - A), weight, n

def trial(seed, S, gain, aux, more, err, base_mm=10., qe=1., shake=0., move=0., filled=True, main=((8, 1), (2, 4)), eb=1., level=False):
    rng = np.random.default_rng(seed); sc = Scene(rng, S); base = FQ*base_mm*1e-3
    def shoot(clean, groups, is_main):
        w = [1/group(S, gain, n, t, is_main, qe) for n, t in groups]; w = np.array(w)/sum(w); im = 0; var = 0
        for q, (n, t), c in zip(w, groups, clean): v = group(c, gain, n, t, is_main, qe); im = im + q*rng.normal(c, np.sqrt(v)); var = var + q*q*v
        return im, var
    truth = sc.view(0)
    A, va = shoot([truth]*len(main), main, True)
    more_im, _ = shoot([truth]*2, (main[0], (main[1][0] + more, main[1][1])), True)
    e = err*rng.normal(0, 1, 5)             # response 2 %, black .03 DN of a frame, rows .3 cell, scale .1 %, each sigma
    # a black error weighs less in a longer frame
    kb = qe*PIX3/PIX5*A3/(2*A5)
    clean = [sc.view(base, .02*e[0], .02*err, eb*.03*e[1]/(kb*t), (.3*e[2], .001*e[3]), move, shake*t/4) for n, t in aux]
    B, vb = shoot(clean, aux, False); wn = [1/group(S, gain, n, t, False, qe) for n, t in aux]; Bc = sum(q*c for q, c in zip(wn, clean))/sum(wn)
    # both pictures smoothed a little for the search only
    d, dy, ok = flow(box(np.sqrt(np.maximum(A, 0) + S/4), 1), box(np.sqrt(np.maximum(B, 0) + S/4), 1), int(base*1.4) + 3)
    if filled: strict = ok; d2, ok = fill(d, ok); dy = np.where(strict, dy, fill(dy, strict)[0]); d = d2
    out, w, n = merge(A, va, B, vb, d, dy, ok, .4, .005 if level else .03, .005 if level else .03/kb/2, S, level=level)
    clean_out, _, _ = merge(truth, 0, Bc, 0, d, dy, ok, 0, 0, 0, S, w, level)
    bias = clean_out - truth; edge = sc.edges(); lum = box(truth, 2); y, x = np.indices((H, W))
    inside = (x > base*1.3) & (x < W - 4) & (y > 3) & (y < H - 4)
    target = (lum < 2.*S) & ~edge & inside; band = edge & inside & (lum < 6*S)
    T = 16; tile = lambda q: q.reshape(H//T, T, W//T, T).mean((1, 3))
    acc = tile((w > 0).astype(float)) > .5; new = tile(bias**2 + ((1 - w)**2*va + w*w*vb)/9); old = tile(va*np.ones_like(w))/9; use = tile((inside & (lum < 6*S)).astype(float)) > .5
    # errors are compared after 3x3: interpolation alone makes the second picture smoother, and that is not light
    db = lambda m, im: 10*np.log10(np.mean(box(A - truth, 1)[m]**2)/np.mean(box(im - truth, 1)[m]**2))
    gr = (np.abs(x - 70) < 25) & (np.abs(y - 200) < 22); amp = lambda im: abs(np.mean((im[gr] - im[gr].mean())*np.exp(-2j*np.pi*x[gr]/6)))
    return dict(snr=10*np.log10(np.mean(truth[target]**2)/np.mean((A - truth)[target]**2)), dark=db(target, out), edge=db(band, out), more=db(target, more_im),
                worst=np.sqrt(np.mean(bias[band]**2)/np.mean((va*np.ones_like(w))[band])), acc=100*(acc & use).sum()/use.sum(),
                false=100*(acc & use & (new > old)).sum()/max((acc & use).sum(), 1), mtf=100*amp(clean_out)/amp(truth))

ROWS = [-1, -1]
def row(name, n, **k):
    ROWS[0] += 1
    if ROWS[1] >= 0 and ROWS[0] % 3 != ROWS[1]: return
    r = [trial(seed, **k) for seed in range(n)]; m = {q: float(np.mean([z[q] for z in r])) for q in r[0]}; sd = np.std([z['dark'] for z in r])
    i = ideal(k['S'], k['gain'], k.get('main', ((8, 1), (2, 4))), k['aux'], k.get('qe', 1.))
    print(f"{name:34}{m['snr']:6.1f}{i:7.2f}{m['dark']:7.2f}±{sd:.2f}{m['edge']:7.2f}{m['acc']:7.0f}{m['false']:7.0f}{m['mtf']:7.0f}{m['more']:8.2f}"); return m

def selftest():
    assert abs(ideal(50, 1, ((1, 1),), ((1, 1),)) - 3.01) < .25         # equal glass, equal time, plenty of light: twice the light
    t = Scene(np.random.default_rng(1), 2.); a, b = t.view(0), t.view(FQ*.01); d, dy, ok = flow(a, b, 14); y, x = np.indices((H, W))
    # a(x)=scene(x), b(x)=scene(x+base*D): the thing at x in a is at x-base*D in b
    m = ok & (np.hypot((x - 165)/38, (y - 120)/75) < .6); assert m.mean() > .02 and abs(np.median(d[m]) - FQ*.01*1.25) < .1, np.median(d[m])
    z = trial(3, 2., 8, ((2, 4),), 2, 0., base_mm=1e-6, filled=True); i = ideal(2., 8, ((8, 1), (2, 4)), ((2, 4),)); assert z['dark'] < i + .3 and z['dark'] > .5*i, (z['dark'], i)
    im = np.random.default_rng(0).normal(5, 1, (H, W)); o, w, _ = merge(im, 1., im + 100, 1., np.zeros((H, W)), np.zeros((H, W)), np.ones((H, W), bool), .4, .03, .01, 5.); assert np.array_equal(o, im)   # all vetoed: bit for bit

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('-n', type=int, default=5); p.add_argument('--part', type=int, default=-1, help='0..2: every third row, to run three at once'); a = p.parse_args(); ROWS[1] = a.part; selftest(); print('self-check ok')
    long2, both = ((2, 4),), ((8, 1), (2, 4))
    print('ideal, dB over 8+2 of the 519:   S(DN)  QE  aux on longs  aux all the time  8+4  8+6')
    for S in (.1, .5, 2, 8):
        for qe in (1, .7):
            m = lambda k: 10*np.log10(sum(1/group(S, 8, n, t, True) for n, t in ((8, 1), (2 + k, 4)))/sum(1/group(S, 8, n, t, True) for n, t in ((8, 1), (2, 4))))
            print(f"{'':31}{S:6}{qe:6}{ideal(S, 8, both, long2, qe):10.2f}{ideal(S, 8, both, both, qe):14.2f}{m(2):12.2f}{m(4):6.2f}")
    print(f"{'case':34}{'SNR':>6}{'ideal':>7}{'shadow dB':>12}{'edge':>7}{'acc%':>7}{'false%':>7}{'MTF%':>7}{'8+4 dB':>8}")
    k = dict(S=2., gain=8, aux=long2, more=2, err=1.)
    row('no errors, no parallax', a.n, **{**k, 'err': 0, 'base_mm': 1e-6}); row('parallax only', a.n, **{**k, 'err': 0})
    row('all errors, tripod', a.n, **k); row('  only textured places (strict)', a.n, **{**k, 'filled': False}); row('  aux all the time', a.n, **{**k, 'aux': both})
    row('  errors x2', a.n, **{**k, 'err': 2}); row('  hand shake 1.2 cells', a.n, **{**k, 'shake': 1.2}); row('  hand shake 3 cells', a.n, **{**k, 'shake': 3.}); row('  near one moved 4 cells', a.n, **{**k, 'move': 4.})
    row('  baseline 15 mm', a.n, **{**k, 'base_mm': 15.}); row('  QE 0.7', a.n, **{**k, 'qe': .7})
    row('  black error x3', a.n, **{**k, 'eb': 3.}); row('  own level (fine part only)', a.n, **{**k, 'level': True})
    for S in (.1, .3, 1., 8.):
        for name, aux in (('longs', long2), ('all the time', both)):
            for level in (False, True): row(f"  shadow {S} DN, {name}{', level' if level else ''}", a.n, **{**k, 'S': S, 'aux': aux, 'level': level})
