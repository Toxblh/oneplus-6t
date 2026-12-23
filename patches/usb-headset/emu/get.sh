#!/bin/sh
# Copies the kernel sources the emulator needs and gives dummy_hcd isochronous
# endpoints (transfers on them still fail, which is enough to enumerate).
K=${1:?kernel source tree}
cp $K/drivers/usb/gadget/udc/dummy_hcd.c .
cd "$K/drivers/usb/gadget/function" && cp f_uac1.c u_audio.c u_audio.h u_uac1.h uac_common.h "$OLDPWD" && cd "$OLDPWD"
sed -i '/^\/\*$/{N;/ep3in-iso/s/^\/\*\n//}; /ep4out-iso/{n;n;s/^\*\/$//}' dummy_hcd.c
grep -B1 -A6 '"ep3in-iso' dummy_hcd.c
