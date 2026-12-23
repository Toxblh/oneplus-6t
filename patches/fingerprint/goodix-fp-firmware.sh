#!/bin/sh
# Extract the Goodix gfp9508 trusted app and its anti-spoof model from the
# phone's own read-only partitions into /var/lib/goodix-fp, and link them where
# the kernel (request_firmware) and libfprint's goodixqsee driver look.
# After Henry Hiles' goodix-fp-firmware (nixos clients/quadphone/fingerprint).
# Proprietary Qualcomm/Goodix files: never commit what this produces.
# Idempotent; partitions are mounted read-only (vendor ext4 with noload).
set -eu
dir=/var/lib/goodix-fp
fw=/lib/firmware
mnt=$(mktemp -d)
trap 'umount -q "$mnt" 2>/dev/null || true; rmdir "$mnt"' EXIT
mkdir -p "$dir"
chmod 0700 "$dir"

# gfp9508.mdt and its .bNN segments, in the modem partition's image/
for slot in a b; do
	[ -e "$dir/firmware/gfp9508.mdt" ] && break
	mount -o ro,shortname=lower "/dev/disk/by-partlabel/modem_$slot" "$mnt" || continue
	if [ -e "$mnt/image/gfp9508.mdt" ]; then
		rm -rf "$dir/firmware.new"
		mkdir -p "$dir/firmware.new"
		cp "$mnt"/image/gfp9508.* "$dir/firmware.new"
		mv "$dir/firmware.new" "$dir/firmware"
	fi
	umount "$mnt"
done

# g_default_fake_params, from libgf_ud_hal.so's .data
for slot in a b; do
	[ -e "$dir/fake_params.bin" ] && break
	mount -o ro,noload "/dev/disk/by-partlabel/vendor_$slot" "$mnt" || continue
	hal=$mnt/lib64/libgf_ud_hal.so
	if [ -e "$hal" ]; then
		set -- $(readelf -sW --dyn-syms "$hal" |
			awk '$8 == "g_default_fake_params" { print $2, $3, $7; exit }')
		value=$1 size=$2 ndx=$3
		set -- $(readelf -SW "$hal" | sed 's/\[ */[/' |
			awk -v section="[$ndx]" '$1 == section { print $4, $5 }')
		addr=$1 offset=$2
		dd if="$hal" of="$dir/fake_params.new" status=none iflag=skip_bytes,count_bytes \
			skip=$((0x$offset + 0x$value - 0x$addr)) count=$((size))
		mv "$dir/fake_params.new" "$dir/fake_params.bin"
	fi
	umount "$mnt"
done

[ -e "$dir/firmware/gfp9508.mdt" ] && [ -e "$dir/fake_params.bin" ]
# libfprint checks the model is exactly this long (FAKE_PARAMS_LEN)
[ "$(stat -c %s "$dir/fake_params.bin")" -eq $((0x27a47c)) ] ||
	{ echo "fake_params.bin has the wrong size" >&2; exit 1; }

# Symlinks only: the files stay off the package-managed /lib/firmware
for f in "$dir"/firmware/gfp9508.*; do
	ln -sfn "$f" "$fw/${f##*/}"
done
ln -sfn "$dir/fake_params.bin" "$fw/gfp9508-fake-params.bin"
