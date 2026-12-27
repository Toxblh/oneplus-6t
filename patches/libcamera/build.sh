#!/bin/sh -e
# Собирает исходники пакета libcamera: тег v0.8.0 и патчи рядом. Запуск на ноутбуке:
#   build.sh КЛОН_LIBCAMERA КАТАЛОГ_ДЛЯ_РЕЗУЛЬТАТА
# Дальше на телефоне в этом каталоге:
#   rpmbuild -ba --define "_sourcedir $PWD" --define "_smp_mflags -j4" \
#     --disable qcam --disable test --disable lc_compliance libcamera.spec
here=$(dirname "$(readlink -f "$0")")
out=$2
mkdir -p "$out"
git -C "$1" archive --prefix=libcamera-0.8.0/ -o "$(readlink -f "$out")/libcamera-0.8.0.tar" v0.8.0
cat "$here"/1-upstream/*.patch "$here"/2-review/*.patch "$here"/3-op6t/*.patch \
	> "$out/libcamera-0.8.0-alt1.op6t2.patch"
cp "$here/libcamera.spec" "$out/"
