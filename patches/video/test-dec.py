#!/usr/bin/python3
"""test-dec.py файл...: сверка md5 аппаратного и программного декодера GStreamer, скорость и ЦП.
Сумму считаем по копии (drop-allocation): память декодера не кэшируется, md5 прямо из неё идёт минутами."""
import os, re, subprocess, sys, time
C = {'h264': ('h264parse', 'v4l2h264dec', 'avdec_h264'), 'hevc': ('h265parse', 'v4l2h265dec', 'avdec_h265'),
     'vp8': ('identity', 'v4l2vp8dec', 'vp8dec'), 'vp9': ('vp9parse', 'v4l2vp9dec', 'vp9dec'),
     'mpeg2': ('mpegvideoparse', 'v4l2mpeg2dec', 'avdec_mpeg2video')}
D = {'mp4': 'qtdemux', 'webm': 'matroskademux', 'ts': 'tsdemux'}
def run(f, dec, sink):
    b = os.path.basename(f)
    c = re.match('h264|hevc|vp8|vp9|mpeg2', b)[0]
    t, c0 = time.time(), os.times()
    try:
        r = subprocess.run(f'exec gst-launch-1.0 -m filesrc location={f} ! {D[b.split(".")[-1]]} ! {C[c][0]} ! queue ! {C[c][dec]} ! {sink}',
                       shell=True, capture_output=True, text=True, errors='replace', timeout=20)
        out = r.stdout + r.stderr
    except subprocess.TimeoutExpired: out = 'ERROR: таймаут 20 с'
    t, c1 = time.time() - t, os.times()
    cpu = (c1[2] + c1[3] - c0[2] - c0[3]) / t * 100
    m = re.findall(r'checksum=\(string\)(\w+)', out); e = re.findall('ERROR.*', out)
    return t, cpu, m[-1] if m else None, e[0][:150] if e else ''
for f in sys.argv[1:]:
    n = 300 if 'p60' in f else 150
    s = [run(f, d, 'identity drop-allocation=true ! videocodectestsink')[2:] for d in (1, 2)]
    v = 'СОВПАЛО' if s[0][0] and s[0][0] == s[1][0] else f'РАЗНОЕ {s}'
    for d in (1, 2):
        t, cpu, _, e = run(f, d, 'fakevideosink sync=false')
        print(f'{os.path.basename(f):22} {("апп","прог")[d-1]:5} {n/t:6.1f} к/с  ЦП {cpu:4.0f} %  {v if d == 1 else ""} {e}', flush=True)
