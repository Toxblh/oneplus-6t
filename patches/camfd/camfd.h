/* SPDX-License-Identifier: GPL-2.0 WITH Linux-syscall-note */
/* Interface of the experimental driver of the face detector FD 4.1: /dev/camfd */
#ifndef CAMFD_H
#define CAMFD_H
#include <linux/ioctl.h>
#include <linux/types.h>

#define CAMFD_MAX_STRIDE	864
#define CAMFD_MAX_H		480
#define CAMFD_FACES		35
#define CAMFD_RAW		512
#define CAMFD_WORK		(1 << 20)	/* far more than the 282 KB known for 854x480 */

/* the only pictures the block knows; the number is the value of its size register */
enum { CAMFD_320x240, CAMFD_640x480, CAMFD_427x240, CAMFD_854x480 };

struct camfd_info {
	__u32 core_version, wrapper_version;	/* expected 0x410 and 0x10020000 */
	__u32 control, irq_status;
	__u32 clock_hz;
};

struct camfd_run {
	/* in */
	__u64 image;			/* user address, Y8, stride x height bytes */
	__u32 size;			/* CAMFD_320x240 .. */
	__u32 stride;			/* bytes, a multiple of 16 */
	__u32 min_face;			/* 0..3: 20, 25, 32, 40 pixels */
	__u32 direction;		/* 0..3: upright, 90, 270, 180 within 45 degrees; 4..7: within 135; 8: any */
	__u32 threshold;		/* 0..9 */
	__u32 want_raw;			/* read the 512 raw words too */
	/* out */
	__s32 result;			/* 0, -ETIMEDOUT */
	__u32 us;			/* start to the frame-done interrupt */
	__u32 irqs, irq_status;		/* interrupts of the run and all the bits they carried */
	__u32 count;			/* the count register as it is; the faces are its low 6 bits */
	__u32 face[CAMFD_FACES][4];	/* as they are: x, y, confidence << 9 | size, pose << 9 | angle */
	__u32 raw[CAMFD_RAW];
	__u32 work_used;		/* end of what the block wrote to its work buffer */
	__u32 core[0x3c / 4];		/* registers after the run */
};

#define CAMFD_IOC_INFO	_IOR('F', 0x40, struct camfd_info)	/* power, read versions, power off */
#define CAMFD_IOC_RESET	_IO('F', 0x41)				/* power, halt and reset, power off */
#define CAMFD_IOC_RUN	_IOWR('F', 0x42, struct camfd_run)	/* power, reset, one picture, power off */
#endif
