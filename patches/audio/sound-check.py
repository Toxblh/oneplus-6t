#!/usr/bin/env python3
"""Проверка звука человеком, на телефоне. Записывает звук вокруг, поэтому сама не запускается.
  sound-check.py stereo    постучать у верхнего, потом у нижнего микрофона
  sound-check.py aec       шум из динамика: сколько его остаётся в микрофоне для звонков
  sound-check.py speaker   шум из динамика: какие частоты он отдаёт (вместе с микрофоном)
  sound-check.py --selftest
Записи остаются в памяти и на диск не пишутся. Громкость ставит человек, начать с 30 %."""
import subprocess, sys, time
import numpy as np
R = 48000

def db(x): return 20 * np.log10(np.sqrt(np.mean(np.square(x, dtype=float))) / 32768 + 1e-9)

def record(source, seconds, channels, play=None):
    n = seconds * R * channels * 2
    rec = subprocess.Popen(["parecord", "--raw", "-d", source, "--format=s16le", f"--rate={R}", f"--channels={channels}"], stdout=subprocess.PIPE)
    pl = None
    try:
        if play is not None:
            pl = subprocess.Popen(["pacat", "--raw", "--format=s16le", f"--rate={R}", "--channels=1"], stdin=subprocess.PIPE)
            pl.stdin.write(play.tobytes()); pl.stdin.close()
        return np.frombuffer(rec.stdout.read(n), "<i2").reshape(-1, channels)
    finally:
        rec.terminate(); rec.wait()
        if pl: pl.terminate(); pl.wait()

def noise(seconds):
    x = np.random.default_rng(1).standard_normal(seconds * R)
    return (np.clip(x / 4, -1, 1) * 8000).astype("<i2")      # пики не выше -12 дБ

def bands(x):
    p = np.abs(np.fft.rfft(x[:len(x) // R * R].reshape(-1, R) * np.hanning(R), axis=1)) ** 2
    p = p.mean(axis=0)                                       # шаг 1 Гц
    return {f: 10 * np.log10(p[int(f / 1.122):int(f * 1.122) + 1].mean() + 1e-9)
            for f in (63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)}

def main(what):
    if what == "stereo":
        for where in ("ВЕРХНЕГО", "НИЖНЕГО"):
            input(f"Enter, затем 4 с скрести пальцем у {where} микрофона: ")
            a = record("alsa_input.platform-sound.HiFi__Mic2__source", 4, 2)[R // 2:]
            print(f"  левый {db(a[:, 0]):.1f} дБ, правый {db(a[:, 1]):.1f} дБ, пик {np.abs(a.astype(int)).max()} из 32767")
        print("Верх должен быть громче слева, низ справа. Пик 32767: перегрузка.")
    elif what == "aec":
        input("Телефон на стол, тишина, громкость 30-50 %, Enter: ")
        lev = [db(record(s, 8, 1, noise(9))[4 * R:]) for s in ("alsa_input.platform-sound.HiFi__Mic1__source", "op6t.voip")]
        quiet = db(record("op6t.voip", 4, 1)[R:])
        print(f"микрофон {lev[0]:.1f} дБ, без эха {lev[1]:.1f} дБ, тишина {quiet:.1f} дБ; подавлено {lev[0] - lev[1]:.1f} дБ")
    elif what == "speaker":
        input("Телефон на мягком, тишина, громкость 30-50 %, Enter: ")
        s = "alsa_input.platform-sound.HiFi__Mic1__source"
        on, off = bands(record(s, 8, 1, noise(9))[2 * R:, 0]), bands(record(s, 5, 1)[R:, 0])
        for f in on: print(f"{f:6} Гц  {on[f] - on[1000]:+6.1f} дБ к 1 кГц", "" if on[f] - off[f] > 6 else " (не слышно за шумом комнаты)")
    else: sys.exit(__doc__)

if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        assert abs(db(np.full(R, 3276.8)) + 20) < .01
        t = np.arange(4 * R) / R; b = bands(1000 * np.sin(2 * np.pi * 250 * t))
        assert max(b, key=b.get) == 250 and b[250] - b[1000] > 40
        assert np.abs(noise(2)).max() <= 8000
        print("ok")
    else: main(sys.argv[1] if len(sys.argv) > 1 else "")
