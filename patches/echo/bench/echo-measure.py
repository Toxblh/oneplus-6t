#!/usr/bin/env python3
"""Measure call echo from the far end.

The laptop is the far end of a call (Otsvet, Pixel over Bluetooth HFP). It sends a test signal into the call
and records what comes back; the phone under test (the OnePlus) answers and stays silent, so everything that
returns is echo of the signal through its earpiece and microphone.

  echo-measure.py gen OUT.wav            write the test signal (16 kHz mono)
  echo-measure.py bursts SENT.wav GOT.wav [LABEL]
                                         median echo of every burst on its own, for a room that is not silent:
                                         talk near the phone spoils some bursts, not all of them
  echo-measure.py analyse SENT.wav GOT.wav [LABEL]
                                         echo delay and level (dB below the sent signal)
"""
import sys
import numpy as np
from scipy.io import wavfile
from scipy.signal import correlate, butter, sosfilt

RATE = 16000


def gen(path):
    rng = np.random.default_rng(7)
    # speech-band noise bursts: 1 s on, 1.5 s off, five times; then 2 s of silence for the tail
    sos = butter(4, [300, 3400], btype="band", fs=RATE, output="sos")
    parts = [np.zeros(RATE // 2)]
    for _ in range(5):
        parts += [sosfilt(sos, rng.standard_normal(RATE)), np.zeros(int(RATE * 1.5))]
    parts.append(np.zeros(RATE * 2))
    x = np.concatenate(parts)
    x = 0.5 * x / np.max(np.abs(x))
    wavfile.write(path, RATE, (x * 32767).astype(np.int16))


def load(path):
    r, x = wavfile.read(path)
    x = x.astype(np.float64)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if r != RATE:
        n = int(len(x) * RATE / r)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return x / 32768.0


def db(v):
    return 10 * np.log10(max(v, 1e-20))


def frames(x, n=RATE // 50):
    """power per 20 ms frame"""
    m = len(x) // n
    return np.mean(x[: m * n].reshape(m, n) ** 2, axis=1)


def analyse(sent_path, got_path, label=""):
    # A voice codec keeps the energy of the echo, not its waveform, so match 20 ms power envelopes.
    s, g = load(sent_path), load(got_path)
    sos = butter(4, [300, 3400], btype="band", fs=RATE, output="sos")
    ps, pg = frames(sosfilt(sos, s)), frames(sosfilt(sos, g))
    on = ps > ps.max() * 0.1
    c = correlate(pg, on.astype(float), mode="full")[len(on) - 1:]
    lag = int(np.argmax(c))
    seg = pg[lag:lag + len(on)]
    on = on[:len(seg)]
    # skip 100 ms at each edge of a burst, where codecs and gates ramp
    core = on & np.roll(on, 5) & np.roll(on, -5)
    echo = db(np.mean(seg[core])) - db(np.mean(ps[:len(seg)][core]))
    gaps = ~(on | np.roll(on, 10) | np.roll(on, -10))
    floor = db(np.mean(seg[gaps])) - db(np.mean(ps[:len(seg)][core]))
    print(f"{label:16} delay {lag * 20:5d} ms   echo {echo:6.1f} dB   between bursts {floor:6.1f} dB")


def bursts(sent_path, got_path, label="", lags=range(60, 91, 5)):
    # The network delay of a call was 1.3-1.7 s: at each such delay take the median level per burst.
    sos = butter(4, [300, 3400], btype="band", fs=RATE, output="sos")
    ps, pg = (frames(sosfilt(sos, load(p))) for p in (sent_path, got_path))
    on = ps > ps.max() * 0.1
    edges = np.flatnonzero(np.diff(np.r_[0, on.astype(int)]) == 1)
    starts = [e for i, e in enumerate(edges) if i == 0 or e - edges[i - 1] > 50]
    ref = db(np.mean(ps[on]))
    print(label)
    for lag in lags:
        lev = [max(-99.0, db(np.median(pg[b + lag + 5:b + lag + 45])) - ref) for b in starts]
        print(f"  delay {lag * 20:4d} ms  " + " ".join(f"{v:6.1f}" for v in lev) + f"   median {np.median(lev):6.1f} dB")


if __name__ == "__main__":
    if sys.argv[1] == "gen":
        gen(sys.argv[2])
    elif sys.argv[1] == "bursts":
        bursts(*sys.argv[2:5])
    else:
        analyse(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else "")
