#!/bin/bash
# va.sh файл...: декодирование через VA-API против программного (md5 всех кадров), затем кодирование
D=/dev/dri/renderD128; ff="ffmpeg -hide_banner -loglevel error -nostdin -y"
sum() { md5sum | cut -c1-8; }
t() { local a=$(date +%s%N); "$@"; echo $(( ($(date +%s%N)-a)/1000000 )); }
for f; do b=$(basename $f); fmt=nv12; case $b in hevc10*|vp9p2*) fmt=p010le;; esac
 h=$(timeout 40 $ff -hwaccel vaapi -hwaccel_device $D -hwaccel_output_format vaapi -i $f -an -vf hwdownload,format=$fmt -f rawvideo - 2>/tmp/.private/toxblh/va.err | sum)
 s=$(timeout 40 $ff -i $f -an -pix_fmt $fmt -f rawvideo - 2>/dev/null | sum)
 ms=$(t timeout 40 $ff -hwaccel vaapi -hwaccel_device $D -hwaccel_output_format vaapi -i $f -an -f null - 2>/dev/null)
 n=150; [[ $b = *p60* ]] && n=300
 [ $h = $s ] && r=СОВПАЛО || r=РАЗНОЕ
 echo "$b VA=$h SW=$s $r $((n*1000/ms)) к/с $(sort -u /tmp/.private/toxblh/va.err | head -3 | cut -c1-200 | tr '\n' '|')"
done
