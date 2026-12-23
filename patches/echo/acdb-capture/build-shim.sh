#!/bin/sh
# Build shim.so on the phone with its gcc; DT_NEEDED libc.so/libdl.so via empty stubs.
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d); echo > $T/e.c
gcc -shared -nostdlib -o $T/libc.so -Wl,-soname,libc.so $T/e.c
gcc -shared -nostdlib -o $T/libdl.so -Wl,-soname,libdl.so $T/e.c
gcc -shared -fPIC -nostdlib -fno-stack-protector -U_FORTIFY_SOURCE -O1 -ffreestanding \
	-o shim.so shim.c -L$T -Wl,--no-as-needed -lc -ldl -Wl,-z,max-page-size=4096 -Wl,--hash-style=both
rm -r $T
