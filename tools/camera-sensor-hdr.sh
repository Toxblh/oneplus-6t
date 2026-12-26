#!/bin/sh
# На телефоне, камера закрыта: есть ли в RAW IMX519 две выдержки при imx519.hdr_ratio (patches/camera-kernel/0006). Снимки не остаются.
export PATH=$PATH:/sbin:/usr/sbin; M="media-ctl -d /dev/media0"; F=SRGGB10_1X10; D=$(mktemp -d); P=/sys/module/imx519/parameters/hdr_ratio
W=4656 H=3496; s="imx519 16-001a"; $M -l '"msm_csid0":2->"msm_vfe0_rdi1":0[0]'
$M -V "\"$s\":0 [fmt:$F/${W}x$H field:none]"
for e in msm_csiphy0:0 msm_csiphy0:1 msm_csid0:0 msm_csid0:1 msm_vfe0_rdi0:0 msm_vfe0_rdi0:1; do $M -V "\"${e%:*}\":${e#*:} [fmt:$F/${W}x$H field:none]"; done
V=$($M -e msm_vfe0_video0); v4l2-ctl -d $V --set-fmt-video=width=$W,height=$H,pixelformat=pRAA >/dev/null; v4l2-ctl -d $($M -e "$s") -c exposure=${E:-3400},analogue_gain=${G:-960}
for r in 1 2 4 8 1; do echo $r | sudo tee $P >/dev/null; timeout 15 v4l2-ctl -d $V --stream-mmap=4 --stream-skip=8 --stream-count=4 --stream-to=$D/f 2>/dev/null >&2
 python3 - $D/f $r <<'Q'
import sys, numpy as np
d=np.fromfile(sys.argv[1],'u1'); W,H=4656,3496; st=d.size//4//H; d=d.reshape(4,H,st)[:,:,:W*5//4].reshape(4,H,W//4,5).astype('f4')
p=(np.stack([d[...,k]*4+(d[...,4].astype('u1')>>2*k&3) for k in range(4)],-1).reshape(4,H,W)-64)[:, 8:-8, 8:-8]
gl,gs=p[:,1::2,0::2],p[:,0::2,1::2]    # G синих строк, G красных строк
R=p[:,0::2,0::2]; q=np.indices(R.shape[1:]).sum(0)%2; rl,rs=R[:,q==1],R[:,q==0]    # красные через один
k=lambda a: a[:,:a.shape[1]//16*16,:a.shape[2]//16*16].reshape(4,a.shape[1]//16,16,-1,16).mean((0,2,4))
L,S=k(gl),k(gs); w=(L>60)&(L<800); print('ratio',sys.argv[2],'mean %.1f'%p.mean(),'G long/short in fields: %s'%np.round(np.percentile(L[w]/S[w].clip(.5),[10,50,90]),2),'R long/short %.2f'%(rl.mean()/rs.mean()),'fields',w.sum(),'clipped long %.2f %%, short %.2f %%'%(100*(gl>950).mean(),100*(gs>950).mean()))
# полосы: одна ли выдержка у всех строк
z=gs.mean((0,2)); print('   short rows, spread against neighbours %.2f %%'%(100*np.std(np.diff(z))/1.41/z.mean()))
Q
done; echo 1 | sudo tee $P >/dev/null; rm -r "$D"; echo "ratio back to $(cat $P)"
