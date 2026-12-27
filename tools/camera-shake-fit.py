#!/usr/bin/env python3
"""Что видит картинка после OIS и что гироскоп: camera-shake-fit.py КАТАЛОГ (запись camera-shake.py). --test: проверка на выдуманной записи."""
import json, sys
import numpy as np
RATE = 30.


def load(d, name):
    g = np.loadtxt(f'{d}/gyro', delimiter=',')
    clock = np.min(g[:, 1] - g[:, 0])          # самая быстрая доставка: часы SLPI к CLOCK_MONOTONIC
    tr = [json.loads(l) for l in open(f'{d}/{name}.jsonl') if l.endswith('}\n')]
    t = np.array([r['t'] for r in tr]) / 1e3; m = np.array([[r['dx'], r['dy'], r['turn']] for r in tr]); us = np.array([r['us'] for r in tr])
    s = np.loadtxt(f'{d}/{name}.steps')
    return g[:, 0] + clock, g[:, 2:5], t, m, us, s


def turned(tg, w, t0, t1):
    """угол за промежуток, рад"""
    c = np.vstack([np.zeros(3), np.cumsum(.5 * (w[1:] + w[:-1]) * np.diff(tg)[:, None], 0)])
    f = lambda t: np.column_stack([np.interp(t, tg, c[:, k]) for k in range(3)])
    return f(t1) - f(t0)


def fit(tg, w, t, m, lag, ok, A=None):
    a = turned(tg, w, t[:-1] + lag, t[1:] + lag); y = m[1:]; o = ok[1:] & (np.diff(t) < .05)
    X = np.column_stack([a, np.diff(t)])       # последний столбец: сдвиг нуля гироскопа
    if A is None:
        keep = o.copy()
        for _ in range(5):
            A = np.linalg.lstsq(X[keep], y[keep], rcond=None)[0]; r = y - X @ A
            keep = o & (np.abs(r) < 4 * 1.48 * np.median(np.abs(r[o]), 0) + 1e-6).all(1)
    r = y - X @ A
    return A, r, o, X


def best(tg, w, t, m, ok):
    L = np.arange(-.08, .0801, .002); q = [np.median(np.abs(fit(tg, w, t, m, l, ok)[1][ok[1:]][:, :2])) for l in L]; k = int(np.argmin(q))
    if 0 < k < len(L) - 1: d = q[k - 1] - 2 * q[k] + q[k + 1]; return L[k] + .002 * .5 * (q[k - 1] - q[k + 1]) / max(d, 1e-9), q
    return L[k], q


def main(d):
    out = {}
    for name in ('off', 'on'):
        tg, w, t, m, us, s = load(d, name); a, b = s[0, 0], s[-1, 0] + 10; ok = (t > a) & (t < b)
        lag, q = best(tg, w, t, m, ok); A, r, o, X = fit(tg, w, t, m, lag, ok); out[name] = (tg, w, t, m, us, s, ok, lag, A)
        print(f'== OIS {name}: кадров {ok.sum()}, лучший сдвиг часов {1e3 * lag:+.1f} мс, ошибка {min(q):.2f} px (худший сдвиг {max(q):.1f})')
        print('   px на радиан (строки: ось гироскопа; столбцы: dx, dy, поворот)\n', np.round(A[:3], 2))
        e = np.append(s[:, 0], b)
        for i in range(len(s)):
            z = (t[1:] > e[i] + .6) & (t[1:] < e[i + 1]) & o
            if z.sum() < 20: continue
            f = lambda v: np.sqrt(np.mean(v[z, :2] ** 2)); print(f'   шаг {i + 1}: картинка {f(m[1:]):6.2f} px/кадр, после вычета гироскопа {f(r):6.2f}; выдержка {np.median(us[1:][z]) / 1e3:.0f} мс')
    # сколько движения гасит OIS: та же модель, что без него, применённая к записи с ним, по частотам
    tg, w, t, m, us, s, ok, _, _ = out['on']; lag, A = out['off'][7:]; X = fit(tg, w, t, m, lag, ok, A)[3]; p = X @ A; o = ok[1:]; n = 64
    P, M = p[o][:, :2], m[1:][o][:, :2]; h = np.hanning(n)[:, None]; f = np.fft.rfftfreq(n, 1 / RATE); S = np.zeros((2, len(f))); C = np.zeros(len(f), complex)
    for i in range(0, len(P) - n, n // 4):
        a, b = np.fft.rfft((P[i:i + n] - P[i:i + n].mean(0)) * h, axis=0), np.fft.rfft((M[i:i + n] - M[i:i + n].mean(0)) * h, axis=0); S[0] += (abs(a) ** 2).sum(1); S[1] += (abs(b) ** 2).sum(1); C += (b * a.conj()).sum(1)
    H = C / np.maximum(S[0], 1e-9); co = abs(C) ** 2 / np.maximum(S[0] * S[1], 1e-9); print('Гц     осталось после OIS   фаза    согласие')
    for k in range(1, len(f), 2): print(f'{f[k]:5.1f}   {abs(H[k]):.2f}               {np.degrees(np.angle(H[k])):+5.0f}    {co[k]:.2f}')


def test():
    r = np.random.default_rng(1); tg = np.arange(0, 60, 1 / 416); w = np.cumsum(r.normal(size=(len(tg), 3)), 0); w = np.array([np.convolve(w[:, k] - np.convolve(w[:, k], np.ones(300) / 300, 'same'), np.ones(40) / 40, 'same') for k in range(3)]).T * .05
    t = np.arange(1, 59, 1 / RATE); T = np.array([[0, 3400., 0], [-3400, 0, 0], [0, 0, 1.]]); m = np.zeros((len(t), 3)); m[1:] = turned(tg, w, t[:-1] - .013, t[1:] - .013) @ T + r.normal(size=(len(t) - 1, 3)) * [.3, .3, 1e-4]
    lag, _ = best(tg, w, t, m, t > 0); A = fit(tg, w, t, m, lag, t > 0)[0]; assert abs(lag + .013) < .001 and abs(A[0, 1] - 3400) < 40 and abs(A[1, 0] + 3400) < 40, (lag, A); print('ok')


if __name__ == '__main__': test() if sys.argv[1] == '--test' else main(sys.argv[1])
