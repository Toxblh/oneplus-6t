#!/bin/sh
# На телефоне, камера закрыта: сколько света и шума у каждой задней на одной сцене в одно время. 20 мс, усиление 8, 12 кадров; снимки не остаются.
export PATH=$PATH:/sbin:/usr/sbin; M="media-ctl -d /dev/media0"; F=SRGGB10_1X10; D=$(mktemp -d)
set_up() { s=$1 k=$2 w=$3 h=$4
 $M -l "\"msm_csiphy$k\":1->\"msm_csid$k\":0[1]"; $M -l "\"msm_csid$k\":1->\"msm_vfe${k}_rdi0\":0[1]"; $M -l "\"msm_csid$k\":2->\"msm_vfe${k}_rdi1\":0[0]" # после перезагрузки связей второй камеры нет, а от фаз остаётся лишняя
 $M -V "\"$s\":0 [fmt:$F/${w}x$h field:none]"
 for e in "msm_csiphy$k:0" "msm_csiphy$k:1" "msm_csid$k:0" "msm_csid$k:1" "msm_vfe${k}_rdi0:0" "msm_vfe${k}_rdi0:1"; do $M -V "\"${e%:*}\":${e#*:} [fmt:$F/${w}x$h field:none]"; done
 v4l2-ctl -d $($M -e "msm_vfe${k}_video0") --set-fmt-video=width=$w,height=$h,pixelformat=pRAA >/dev/null
 n=$($M -e "$s"); get() { v4l2-ctl -d $n -C $1 | sed 's/.*: *//'; }
 v4l2-ctl -d $n -c vertical_blanking=$(v4l2-ctl -d $n -l | sed -n 's/.*vertical_blanking.*min=\([0-9]*\).*/\1/p') 
 e=$(( $(get pixel_rate) / 50 / (w + $(get horizontal_blanking)) )); v4l2-ctl -d $n -c exposure=$e; echo "$s exposure $e lines, asked 20 ms, got $(get exposure)"; v4l2-ctl -d $n -l | grep -E 'analogue|digital_gain'; }
set_up "imx519 16-001a" 0 4656 3496; set_up "imx376 17-0010" 1 2592 1940
G0=${G0:-896} G1=${G1:-448} # 1024/(1024-g) = 8 у IMX519; 512/(512-g) = 8 у IMX376
v4l2-ctl -d $($M -e "imx519 16-001a") -c analogue_gain=$G0; v4l2-ctl -d $($M -e "imx376 17-0010") -c analogue_gain=$G1
timeout 20 v4l2-ctl -d $($M -e msm_vfe0_video0) --stream-mmap=6 --stream-skip=20 --stream-count=12 --stream-to=$D/a >/dev/null 2>$D/ea & timeout 20 v4l2-ctl -d $($M -e msm_vfe1_video0) --stream-mmap=6 --stream-skip=20 --stream-count=12 --stream-to=$D/b >/dev/null 2>$D/eb; wait; tail -c 300 $D/ea $D/eb | grep -iE "fail|error"
python3 - $D/a $D/b <<'P'
import sys, numpy as np
r=[]
for f,w,h,name in (sys.argv[1],4656,3496,'IMX519'),(sys.argv[2],2592,1940,'IMX376K'):
    d=np.fromfile(f,'u1'); n=12; st=d.size//n//h; d=d.reshape(n,h,st)[:, :, :w*5//4].reshape(n,h,w//4,5)
    g=(d[:,0::2,:,1].astype('f4')*4+(d[:,0::2,:,4]>>2&3))-64    # зелёные красных строк, сверх чёрного
    H,W=g.shape[1:]; b=(H//24,W//32); G=g[:, :b[0]*24, :b[1]*32].reshape(n,24,b[0],32,b[1]); mean=G.mean((2,4))    # 24x32 поля
    # шум одного отсчёта по разнице соседних кадров; сцена стоит, общий ход света убран
    v=(((G[1:]-G[:-1])-(mean[1:]-mean[:-1])[:,:,None,:,None])**2).mean((0,2,4))/2
    m=mean.mean(0); per=b[0]*b[1]    # столько зелёных отсчётов приходится на одно и то же поле зрения
    r.append((m,v,per)); print(name,'field: mean',np.round(np.percentile(m,[10,50,90]),1),'noise of a sample',np.round(np.sqrt(np.percentile(v,[10,50,90])),2),'samples in a field',per)
(ma,va,pa),(mb,vb,pb)=r; k=(ma>2)&(ma<700)&(mb>2)&(mb<700)
sa,sb=ma**2/va*pa, mb**2/vb*pb
q=np.log2(ma+1); 
for lo,hi in (2,10),(10,40),(40,700):
    z=k&(ma>=lo)&(ma<hi)
    if z.sum()>10: x=np.median(sb[z]/sa[z]); print('level %d-%d of IMX519, %d fields: signal IMX376K/IMX519 %.2f, SNR of the same piece of the scene %+.1f dB, both together against IMX519 %+.2f dB'%(lo,hi,z.sum(),np.median(mb[z]/ma[z]),10*np.log10(x),10*np.log10(1+x)))
P
rm -r "$D"
