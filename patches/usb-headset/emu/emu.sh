#!/bin/sh
# A USB headset without a USB headset: the kernel's own dummy host controller
# plus a UAC1 + HID gadget. Isochronous data does not flow through dummy_hcd,
# so this checks enumeration, sound routing and buttons, not sound itself.
# usage: emu.sh start|key <hex byte>|stop   (root)
cd "$(dirname "$(readlink -f "$0")")" || exit 1
G=/sys/kernel/config/usb_gadget/emuhs
case $1 in
start)
	modprobe -a libcomposite snd-pcm usb_f_hid
	insmod ./usb_f_uac1.ko; insmod ./dummy_hcd.ko
	mkdir -p $G/strings/0x409 $G/configs/c.1 $G/functions/uac1.0 $G/functions/hid.0
	echo 0x1d6b > $G/idVendor; echo 0x0101 > $G/idProduct
	echo Test > $G/strings/0x409/manufacturer
	echo "Emulated USB Headset" > $G/strings/0x409/product
	F=$G/functions/hid.0
	echo 0 > $F/protocol; echo 0 > $F/subclass; echo 1 > $F/report_length
	# consumer control: volume up, volume down, play/pause
	printf '\005\014\011\001\241\001\025\000\045\001\011\351\011\352\011\315\165\001\225\003\201\002\225\005\201\003\300' > $F/report_desc
	ln -s $G/functions/uac1.0 $F $G/configs/c.1/
	echo dummy_udc.0 > $G/UDC || { "$0" stop; exit 1; };;
key)
	d=$(ls -t /dev/hidg* | head -n1)
	printf "\\$(printf %o $2)" > $d; sleep 0.1; printf '\000' > $d;;
stop)
	echo > $G/UDC 2>/dev/null; sleep 1
	rm $G/configs/c.1/uac1.0 $G/configs/c.1/hid.0
	rmdir $G/configs/c.1 $G/functions/* $G/strings/0x409 $G
	rmmod dummy_hcd usb_f_uac1;;
esac
