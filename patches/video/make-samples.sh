#!/bin/bash
# создаёт образцы программными кодерами ffmpeg в текущем каталоге
g(){ o=$1 s=$2 r=$3; shift 3; [ -s $o ] || nice ffmpeg -hide_banner -loglevel error -y -f lavfi -i "mandelbrot=s=$s:r=$r:end_scale=0.05,drawbox=x=mod(t*200\,iw):y=0:w=60:h=ih:c=red:t=fill" -f lavfi -i "sine=r=48000" -t 5 -map 0:v -map 1:a -pix_fmt ${P:-yuv420p} -threads 6 "$@" $o || echo FAIL $o; }
A="-c:a aac"; O="-c:a libopus"
for m in 1920x1080:30:1080p30 1920x1080:60:1080p60 3840x2160:30:2160p30; do IFS=: read s r n <<<$m
b=8M; [ $n = 2160p30 ] && b=25M
g h264-$n.mp4 $s $r -c:v libx264 -preset veryfast -b:v $b -profile:v high $A
g hevc-$n.mp4 $s $r -c:v libx265 -preset veryfast -x265-params log-level=error -tag:v hvc1 -b:v $b $A
g vp9-$n.webm $s $r -c:v libvpx-vp9 -deadline realtime -cpu-used 7 -row-mt 1 -tile-columns 2 -b:v $b $O
g vp8-$n.webm $s $r -c:v libvpx -deadline realtime -cpu-used 8 -b:v $b $O
done
g mpeg2-1080p30.ts 1920x1080 30 -c:v mpeg2video -b:v 15M -bf 2 -c:a mp2
g h264-854x480.mp4 854x480 30 -c:v libx264 -b:v 2M $A
g h264-1080x1920.mp4 1080x1920 30 -c:v libx264 -preset veryfast -b:v 8M $A
P=yuv420p10le g hevc10-1080p30.mp4 1920x1080 30 -c:v libx265 -preset veryfast -x265-params log-level=error -tag:v hvc1 -b:v 8M $A
P=yuv420p10le g vp9p2-1080p30.webm 1920x1080 30 -c:v libvpx-vp9 -profile:v 2 -deadline realtime -cpu-used 7 -row-mt 1 -b:v 8M $O
