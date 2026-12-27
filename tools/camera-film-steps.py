#!/usr/bin/env python3
"""Ступеньки яркости в ролике с неподвижной камеры: camera-film-steps.py РОЛИК... Нужен ffmpeg.
Снимать так: PPP_SWING=1.2 film РОЛИК 5 0 1. Среднее по кадру, а не медиана точек: медиана редких скачков не видела."""
import subprocess, sys
import numpy as np
for n in sys.argv[1:]:
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', n, '-vf', 'scale=192:108:flags=area,format=gray16le', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
    d = np.diff((np.frombuffer(raw, '<u2').reshape(-1, 108, 192) / 256).mean((1, 2)))
    print(f'{n}: кадров {len(d) + 1}, наибольший шаг {abs(d).max():.2f} из 255, больше одного кода:', [(i + 1, round(float(x), 1)) for i, x in enumerate(d) if abs(x) > 1.2])
