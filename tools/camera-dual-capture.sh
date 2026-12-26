#!/bin/sh
# На телефоне, камера закрыта: обе задние сразу, 4656x3496 и 2592x1940 по 30 к/с, каждая на своём CSID и VFE.
#   N=1000 camera-dual-capture.sh         потери и промежутки
#   N=600 SYNC=16 camera-dual-capture.sh  то же и 16 с подстройки второй камеры (camtest.py sync, рядом или в CAMTEST)
CT=${CAMTEST:-$(dirname "$(readlink -f "$0")")/../patches/camera-kernel/camtest.py}
export PATH=$PATH:/sbin:/usr/sbin; M="media-ctl -d /dev/media0"; N=${N:-900}
W0=4656; H0=3496; W1=2592; H1=1940; F=SRGGB10_1X10
A="imx519 16-001a"; B="imx376 17-0010"; 
set -- "$A" 0 $W0 $H0 "$B" 1 $W1 $H1
while [ $# -gt 0 ]; do s=$1 k=$2 w=$3 h=$4; shift 4
 $M -l "\"msm_csiphy$k\":1->\"msm_csid$k\":0[1]"; $M -l "\"msm_csid$k\":1->\"msm_vfe${k}_rdi0\":0[1]"; $M -l "\"msm_csid$k\":2->\"msm_vfe${k}_rdi1\":0[0]" # после перезагрузки связей второй камеры нет, а от фаз остаётся лишняя
 $M -V "\"$s\":0 [fmt:$F/${w}x$h field:none]"
 for e in "msm_csiphy$k:0" "msm_csiphy$k:1" "msm_csid$k:0" "msm_csid$k:1" "msm_vfe${k}_rdi0:0" "msm_vfe${k}_rdi0:1"; do $M -V "\"${e%:*}\":${e#*:} [fmt:$F/${w}x$h field:none]" || echo "fmt $e"; done
 v4l2-ctl -d $($M -e "msm_vfe${k}_video0") --set-fmt-video=width=$w,height=$h,pixelformat=pRAA >/dev/null
done
V0=$($M -e msm_vfe0_video0); V1=$($M -e msm_vfe1_video0)
v4l2-ctl -d $($M -e "$A") -c exposure=1000 ; v4l2-ctl -d $($M -e "$B") -c exposure=1000
b=$(sudo dmesg | wc -l)
v4l2-ctl -d $V0 --stream-mmap=6 --stream-count=$N --verbose >/tmp/d0 2>&1 & p0=$!
v4l2-ctl -d $V1 --stream-mmap=6 --stream-count=$N --verbose >/tmp/d1 2>&1 & p1=$!
[ -n "$SYNC" ] && { sleep 2; sudo timeout $SYNC python3 -u $CT sync $($M -e msm_csid0) $($M -e msm_csid1) $($M -e "$B") 2>&1 | tail -6; }
wait $p0 $p1
sudo dmesg | tail -n +$((b+1)) | tail -5
python3 - <<'P'
import re,bisect
def rd(f):
    o=[]
    for l in open(f,errors='replace'):
        m=re.search(r'seq:\s*(\d+).*?ts:\s*([\d.]+)',l)
        if m:o.append((int(m[1]),float(m[2]),'error' in l.lower()))
    return o
d=[rd('/tmp/d0'),rd('/tmp/d1')]
for i,x in enumerate(d):
    if len(x)<2: print(i,'no frames',open('/tmp/d%d'%i,errors='replace').read()[-300:]); continue
    g=[b[1]-a[1] for a,b in zip(x,x[1:])]
    print('cam',i,'frames',len(x),'lost by sequence',x[-1][0]-x[0][0]+1-len(x),'errors',sum(e for *_,e in x),'period %.3f ms, worst %.3f'%(sorted(g)[len(g)//2]*1e3,max(g)*1e3))
if min(map(len,d))>2:
    t=[b[1] for b in d[1]]; o=[]
    for _,a,_ in d[0]:
        k=bisect.bisect(t,a); c=[t[j]-a for j in (k-1,k) if 0<=j<len(t)]; o.append(min(c,key=abs)*1e3)
    o=o[len(o)//2:]; print('offset of frame ends, 2nd half: min %.3f max %.3f ms'%(min(o),max(o)))
P
