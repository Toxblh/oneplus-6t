/* SPDX-License-Identifier: GPL-2.0 WITH Linux-syscall-note */
/* Interface of the experimental LRME driver: /dev/lrme */
#ifndef LRME_H
#define LRME_H
#include <linux/ioctl.h>
#include <linux/types.h>

#define LRME_BLOCK_W	12	/* one vector for each 12x8 of the target picture */
#define LRME_BLOCK_H	8
#define LRME_MAX_W	540
#define LRME_MAX_H	360
#define LRME_RES_MAX	(1 << 20)
#define LRME_DS2_MAX	(1 << 18)

struct lrme_info {
	__u32 clc_version, clc_status, rd_version, rd_status, wr_version, wr_status;
	__u32 top_version, titan_version, top_status, violation;
	__u32 clock_hz;
};

struct lrme_reg {
	__u32 off, val;
};

struct lrme_irq {
	__u32 us;			/* since the start command */
	__u32 top, rd, wr0, wr1;	/* status registers before they were cleared */
};

struct lrme_run {
	/* in: user addresses, dense Y8, width x height */
	__u64 tar, ref;
	__u64 res;			/* read first and written back: what the block left alone keeps its value */
	__u64 ds2;			/* 0: port off */
	__u32 width, height;
	__u32 res_size, ds2_size;	/* bytes behind res and ds2 */
	__u32 record_size;		/* 6 or 14 */
	__u32 reg_count;		/* extra register values, written last: 0x60..0xbc, write ports, their packers */
	struct lrme_reg reg[24];
	/* out */
	__s32 result;			/* 0, -ETIMEDOUT, -EIO */
	__u32 us;			/* start to idle */
	__u32 irq_count;
	struct lrme_irq irq[16];
	__u32 dump[0xa00 / 4];		/* registers after the run, by offset; those not read are 0 */
};

#define LRME_IOC_INFO	_IOR('L', 0, struct lrme_info)	/* power, read versions, power off */
#define LRME_IOC_RESET	_IO('L', 1)			/* power, reset, wait for its interrupt, power off */
#define LRME_IOC_RUN	_IOWR('L', 2, struct lrme_run)	/* power, reset, one pair of pictures, power off */
#endif
