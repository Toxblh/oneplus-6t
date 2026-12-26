#!/usr/bin/env python3
"""P5, motion: does a short exposure of the IMX376K beside a long one of the IMX519 beat the IMX519 alone?

Detail at spatial frequency f (cycles per IMX519 pixel) of a thing moving v px/s. Power SNR of one frame at f:
    electrons per area * (contrast * MTF(f) * |sinc(f v t)|)^2 / 2 / (1 + read share),
frames add up. MTF: pixel aperture (1.22 against 2.0 um) and the error of registration sigma. The contrast cancels in ratios.
"""
import numpy as np
A5, B5, C5 = .027, .03, .0024; A3, B3, C3 = .0206, .02, .001        # noise of process-imx519.c, process-imx376.c
R = 2.0/1.22                                                        # pixel pitch ratio
G0, T0 = 6., .020                                                   # exposure now: 20 ms at gain 6 (journals of the phone)

def power(f, v, t, aux, mu, sigma, qe=1.):
    """per IMX519 pixel area, contrast 1. mu: DN of the 519 at T0, G0. The gain makes up for a shorter time, up to 16."""
    e = mu/(A5*G0)*t/T0; g = np.clip(G0*T0/t, 1, 16)
    if aux: e, p = e*qe, R; read = (B3 + C3*(g/2)**2)/(A3*g/2)**2/R**2      # electrons^2 on the area of one 519 pixel
    else: p = 1.; read = (B5 + C5*g*g)/(A5*g)**2
    m = np.sinc(f*p)*np.sinc(f*v*t)*np.exp(-2*(np.pi*f*sigma)**2)*(f < .5/p)
    return .5*(e*m)**2/(e + read)

SM, SA = .15, .35        # registration error, px: frames of one camera; from the other camera (plan: <0.25 to 0.6)
def total(f, v, main, aux, mu, sa=SA, qe=1.):
    return sum(n*power(f, v, t, False, mu, SM) for n, t in main) + sum(n*power(f, v, t, True, mu, sa, qe) for n, t in aux)
def db(a, b): return 10*np.log10(np.maximum(a, 1e-12)/np.maximum(b, 1e-12))

def selftest():
    # Monte Carlo: a moving cosine, photons, matched filter
    rng = np.random.default_rng(1); f, v, t, mu, c = .2, 100., .02, 20., .3; x = np.arange(4000); q = np.linspace(-.5, .5, 41)
    e = mu/(A5*G0); fine = [e*(1 + c*np.sinc(f)*np.cos(2*np.pi*f*(x - v*t*k))) for k in q]; s = np.mean(fine, 0); rd = (B5 + C5*G0**2)/(A5*G0)**2
    k = np.exp(-2j*np.pi*f*x); z = np.array([(k*rng.normal(s, np.sqrt(s + rd))).sum().real for _ in range(1400)])
    mc = z.mean()**2/z.var(); an = c*c*power(f, v, t, False, mu, 0)*len(x); assert abs(db(mc, an)) < .5, (mc, an)
    assert abs(np.linspace(.001, .02, 2000)[np.argmax([power(.2, 400, t, False, 1e4, 0) for t in np.linspace(.001, .02, 2000)])] - .371/(.2*400)) < 2e-4    # t* = 0.371/(f v)

def register(v, mu, t=.005, tries=2):
    """Can the sharp short frame be found in the blurred long one at all? 1/4 grid, horizontal motion along the base. Share of cells found, 1-sigma error in 519 pixels."""
    import p5_shadows as s
    found, err = [], []
    for seed in range(tries):
        rng = np.random.default_rng(seed); sc = s.Scene(rng, mu); y, x = np.indices((s.H, s.W)).astype(float); D = 7.3
        a = np.mean([sc.tex(0, x + q*v*T0/4, y) for q in np.linspace(-.5, .5, 9)], 0)*mu; b = np.mean([sc.tex(0, x + D + q*v*t/4, y) for q in np.linspace(-.5, .5, 5)], 0)*mu
        g = min(G0*T0/t, 16); k = (2/1.22)**2*(A3*g/2)/(A5*G0)*t/T0
        a = rng.normal(a, np.sqrt((A5*G0*a + B5 + C5*G0**2)/s.N5/8)); b = rng.normal(b, np.sqrt((A3*g/2*b*k + B3 + C3*g*g/4)/s.N3/8)/k)      # both already merged from 8
        d, dy, ok = s.flow(s.box(a, 1), s.box(b, 1), 14); m = ok & (x > 20) & (x < s.W - 20); found.append(m[:, 20:-20].mean()); err += list((d - D)[m][::37]) if m.any() else []
    return 100*np.mean(found), 4*1.48*np.median(np.abs(err)) if err else np.nan

if __name__ == '__main__':
    selftest(); print('self-check ok')
    now = [(8, .020)]
    plans = {'519: 8x5 ms': ([(8, .005)], []), '519: 4x5 + 4x20': ([(4, .005), (4, .02)], []), '519: 8x2.5 ms': ([(8, .0025)], []), '519 8x20 + 376 8x5': (now, [(8, .005)]), '519 8x20 + 376 8x2.5': (now, [(8, .0025)]),
             '519 8x33 + 376 8x5': ([(8, .033)], [(8, .005)]), '519 8x5 + 376 8x5': ([(8, .005)], [(8, .005)]), '519 8x5 + 376 8x20': ([(8, .005)], [(8, .02)])}
    for mu in (20., 2.):
        print(f'\nsubject {mu:g} DN at 20 ms, gain {G0:g}. dB over 8x20 ms of the 519 (0.1 | 0.2 cycles/px); wall: the same for a still background at 0.1')
        print(f"{'plan':24}" + ''.join(f'{v:>7} px/s   ' for v in (0, 150, 350, 700, 1400)) + '  wall')
        for name, (m, a) in plans.items():
            print(f'{name:24}' + ''.join('%6.1f |%5.1f ' % tuple(db(total(f, v, m, a, mu), total(f, v, now, [], mu)) for f in (.1, .2)) for v in (0, 150, 350, 700, 1400)) + '%6.1f' % db(total(.1, 0, m, a, mu), total(.1, 0, now, [], mu)))
    # Fair fight: the 519 alone may split its eight frames in any way and choose any short time. The pair gets the same background or better.
    print('\nbest the 519 alone can do (n short of t ms, the rest 20 ms) against the best pair with the SAME still background or better; gain of the pair, dB on the subject, mean of f 0.05..0.3')
    F = np.linspace(.05, .3, 11); ts = np.array([1.25, 2.5, 3.75, 5, 7.5, 10, 15, 20])*1e-3; score = lambda v, m, a, mu, **k: np.mean(np.log2(1 + .09*400*np.array([total(f, v, m, a, mu, **k) for f in F])))
    for mu in (20., 2.):
        for lose in (.5, 3.):
            out = []
            for v in (150, 350, 700, 1400):
                wall = lambda m, a, **k: db(total(.1, 0, m, a, mu, **k), total(.1, 0, now, [], mu))
                one = [(score(v, m, [], mu), m) for n in range(9) for t in ts for m in [[(n, t), (8 - n, .02)]] if wall(m, []) >= -lose]; b = max(one, key=lambda q: q[0])
                cell = f'{v}: 519 {b[1][0][0]}x{b[1][0][1]*1e3:g}'
                for sa, qe in ((.25, 1.), (.3 if mu > 10 else 1., .7)):          # the second: what register() finds
                    two = [(score(v, m, [(8, u)], mu, sa=sa, qe=qe), u) for n in range(9) for t in ts for m in [[(n, t), (8 - n, .02)]] for u in ts if wall(m, [(8, u)], sa=sa, qe=qe) >= -lose]; c = max(two, key=lambda q: q[0])
                    cell += f' {3.01*(c[0] - b[0]):+.2f}'
                out.append(cell)
            print(f'  {mu:g} DN, background may lose {lose} dB (sigma .25 QE 1 | sigma {.3 if mu > 10 else 1:g} QE .7):  ' + ';  '.join(out))
    print('\nfinding the short frame of the 376K (5 ms) in the blurred one of the 519 (20 ms), 1/4 grid, windows 15x15: share of cells %, error px of the 519')
    for mu in (20., 2.): print(f'  {mu:g} DN: ' + '; '.join('%d px/s %.0f %% %.2f px' % (v, *register(v, mu)) for v in (0, 150, 350, 700, 1400)))
    print('middle of exposure: with equal starts of readout 5 ms and 20 ms differ by 7.5 ms = %.1f px at 350 px/s; shifted readout leaves 0.12 ms = %.2f px' % (.0075*350, .00012*350))
