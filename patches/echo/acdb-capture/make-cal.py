#!/usr/bin/python3 -I
"""Turn a run-capture.sh dump into the firmware files the patched q6voice/q6core read.

usage: make-cal.py CAPTURE_DIR OUT_DIR
  OUT_DIR/custom-topologies.bin            ACDB CORE_CUSTOM_TOPOLOGIES (cal type 39)
  OUT_DIR/<set>/{devcfg,static,static-col,vol,vol-col}.bin and topology.txt
for every captured (rx, tx) pair, <set> = rx<RX>-tx<TX>.
"""
import os, re, struct, sys

CVP_RX_TOPO, CVP_TX_TOPO, VP_STATIC, VP_DYN, DEVCFG, VP_STATIC_COL, VP_DYN_COL = 0, 1, 2, 3, 5, 6, 7
COL_OFF = 0x2c  # header(16) type header(8) cal_data(8) cal_info: table_id, tx, rx


def main(cap, out):
    files = sorted(os.listdir(cap))
    os.makedirs(out, exist_ok=True)
    for f in files:
        if re.match(r'\d+-init-type39\.bin$', f):
            open(os.path.join(out, 'custom-topologies.bin'), 'wb').write(open(os.path.join(cap, f), 'rb').read())
    sets = {}
    for f in files:
        m = re.match(r'\d+-(rx\d+-tx\d+)-f-1-(?:ioc203-)?type(\d+)\.(hdr|bin)$', f)
        if m:
            sets.setdefault(m[1], {})[(int(m[2]), m[3])] = open(os.path.join(cap, f), 'rb').read()
    for name, d in sets.items():
        od = os.path.join(out, name)
        os.makedirs(od, exist_ok=True)
        def col(t):
            h = d[(t, 'hdr')]
            n = struct.unpack_from('<i', h, 0x18)[0]
            return h[COL_OFF:COL_OFF + n]
        def topo(t):
            return struct.unpack_from('<I', d[(t, 'hdr')], 0x20)[0]
        parts = {'devcfg': d[(DEVCFG, 'bin')], 'static': d[(VP_STATIC, 'bin')], 'static-col': col(VP_STATIC_COL),
                 'vol': d[(VP_DYN, 'bin')], 'vol-col': col(VP_DYN_COL)}
        for k, v in parts.items():
            open(os.path.join(od, k + '.bin'), 'wb').write(v)
        txt = 'rx_topology=%#x\ntx_topology=%#x\n' % (topo(CVP_RX_TOPO), topo(CVP_TX_TOPO))
        open(os.path.join(od, 'topology.txt'), 'w').write(txt)
        print(name, ' '.join('%s=%d' % (k, len(v)) for k, v in parts.items()), txt.replace('\n', ' '))


if __name__ == '__main__':
    main(*sys.argv[1:3])
