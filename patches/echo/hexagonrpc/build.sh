#!/bin/sh
# Build the patched hexagonrpcd on the phone and install it as /usr/local/bin/hexagonrpcd
# (the packaged one in /usr/bin keeps serving the sensors DSP).
# usage: build.sh FASTRPC_H   (include/uapi/misc/fastrpc.h of a kernel tree)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
W=$(mktemp -d)
git clone -q https://github.com/linux-msm/hexagonrpc.git "$W"
cp "$1" "$W/fastrpc.h"
cd "$W"
git checkout -q 3702396f3ef64a9e56af3aabc4d926f7007dd7ea
git apply "$HERE"/0001-*.patch
mkdir -p include/misc && mv fastrpc.h include/misc/
# static: do not replace the libhexagonrpc of the package
sed -i 's/shared_library(/static_library(/;/soversion/d' libhexagonrpc/meson.build
meson setup b -Dhexagonrpcd_verbose=true
ninja -C b
meson test -C b
sudo install -m755 b/hexagonrpcd/hexagonrpcd /usr/local/bin/hexagonrpcd
rm -rf "$W"
