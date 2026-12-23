#!/bin/bash
# test-enc.sh образец.mp4 (H.264): аппаратное кодирование, SSIM к исходнику, скорость перекодирования
f=$1; T=$(mktemp -d); trap 'rm -rf $T' EXIT
fr=$(ffprobe -v error -select_streams v -count_packets -show_entries stream=nb_read_packets -of csv=p=0 "$f" | tr -dc 0-9)
for c in h264 h265 vp8; do case $c in vp8) p=identity m=matroskamux;; *) p=${c}parse m=mp4mux;; esac
 a=$(date +%s%N)
 timeout 50 gst-launch-1.0 -q filesrc location="$f" ! qtdemux ! h264parse ! v4l2h264dec ! queue ! v4l2${c}enc extra-controls="c,video_bitrate=16000000,video_gop_size=30" ! $p ! $m ! filesink location=$T/$c 2>&1 | grep -a ERROR | head -2
 ms=$(( ($(date +%s%N)-a)/1000000 ))
 q=$(timeout 60 ffmpeg -hide_banner -nostdin -i $T/$c -i "$f" -lavfi "[0:v]setpts=N[a];[1:v]setpts=N[b];[a][b]ssim" -f null - 2>&1 | grep -oE 'All:[0-9.]+')
 echo "$(basename "$f") $c $((fr*1000/ms)) к/с SSIM $q $(ffprobe -v error -select_streams v -count_packets -show_entries stream=codec_name,profile,width,height,nb_read_packets -of csv=p=0 $T/$c) из $fr кадров, $(stat -c %s $T/$c) байт"
done
