#!/bin/bash
# colour grain and the range of the filter in time by the noise of the gain. films.sh -> step8/{film,film-mid} (4K60, one pass), step8/film2 (4K30, two). FW=directory
cd "$(dirname "$0")"; P=${PY:-python3}; F=${FW:?directory with camera.qcom.so and imx519.tuned.bin of your own phone}; rm -rf step8; mkdir -p step8/{t,film,film-mid,film2}
g() { o=$1 k=$2; shift 2; echo "nice $P ipe_recipe.py --lib $F/camera.qcom.so --tuning $F/imx519.tuned.bin --size 4096x2304 --out-size 3840x2160 --ica 1 --gain $k --anr --asf $* -o step8/$o.bin"; }
luma() { case $1 in 1|2) ;; 4) echo --luma 2 --luma-limits 2;; 8) echo --luma 4;; 16) echo --luma 4 --luma-limits 2;; *) echo --luma 4 --luma-limits 4;; esac; }
# up to the first the noise of this gain stands still (95 pictures of 100 by the model of the sensor), from the second on it moves
range() { set -- $1 10 50 16 60 16 64 28 90 30 110 44 140; case $1 in 1) echo $2 $3;; 2) echo $4 $5;; 4) echo $6 $7;; 8) echo $8 $9;; 16) echo ${10} ${11};; 32) echo ${12} ${13};; esac; }
# at gain 16 the noise left by the ANR is 3.5 times stronger in the middle tones than in the light ones: thresholds by light, .45 of the difference 95 of 100 still points stay under
span() { [ $1 = 16 ] && echo --tf-light 45=22.5 60=33.75 80=42.3 110=42.75 140=34.2 170=21.15 200=12.15 more=52 colour=30 || echo --tf-range $(range $1); }
colour() { case $1 in 1) echo 1.5;; 2|4|32) echo 2;; *) echo 3;; esac; }
sh() { n=$1; shift; i=1; for v; do echo $n$i=$v; i=$((i+1)); done; }      # shares of classes 1..7, of 256; 8 stays .88
Y0=$(sh A1Y 0 0 0 0 0 0 0); C0=$(sh A1C 0 0 0 0 0 0 0); YM=$(sh A1Y 0 0 0 0 45 79 135); CP=$(sh A1C 34 68 112 158 191 225 225)
{ for k in 1 2 4 8 16 32; do for d in "" 10; do T="${d:+--ten} --tf $(luma $k)"; R="$(span $k)"; X="--chroma-limits $(colour $k)"; CK=$CP; [ $k -le 4 ] && CK=$(sh A1C 34 68 112 158 180 200 200)      # there class 8 has 200
	g film/ipe4k$d-$k $k $T $X $R --tf-set $Y0 $CK; g film-mid/ipe4k$d-$k $k $T $X $R --tf-set $YM $CK; g film2/ipe4k2$d-$k $k $T $R --tf-set $Y0 $C0 --passes 2; done; done
} > step8.list; xargs -P 3 -I{} bash -c '{}' < step8.list > step8.log 2>&1; grep -v bytes step8.log | head; wc -l < step8.list; find step8 -name '*.bin' | wc -l
