#!/usr/bin/env python3
"""Program of the camera stabiliser (ROHM BU24218) out of the sensor module file of OxygenOS (vendor/lib64/camera):
ois-firmware.py com.qti.sensormodule.liteon_imx519_lc898217xc_actuator.bin bu24218-imx519.bin
The result goes to /lib/firmware/oneplus/. It belongs to ROHM and OnePlus: extract your own, do not publish it."""
import sys

AT, LENGTH, SUM = 0xEBB05, 0x854 + 0x1C0, 0x27358  # one byte in every u32; the sum of the program alone, as the chip counts it

d = open(sys.argv[1], "rb").read()[AT:AT + 4 * LENGTH:4]
if len(d) != LENGTH or sum(d[:0x854]) != SUM:
    sys.exit("not the file this offset was found in (976605 bytes)")
open(sys.argv[2], "wb").write(d)
