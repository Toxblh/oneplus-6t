/* SPDX-License-Identifier: GPL-2.0 */
/*
 * SDM845 IPE frame "recipe": what userspace hands to the driver, how the driver checks it and
 * how it becomes a FRAME_PROCESS request for the ICP firmware.
 *
 * No kernel calls here: the same code is built on a PC and its output is fed to the real firmware
 * in an emulator (tools/test-frame.c, docs/isp/icp-driver.md).
 */
#ifndef ICP_IPE_H
#define ICP_IPE_H

#include <linux/types.h>
#include <linux/videodev2.h>

/* ------------------------------ userspace interface ------------------------------ */

#define IPE_RECIPE_MAGIC	0x52455049	/* "IPER" */
#define IPE_RECIPE_VERSION	1
#define IPE_RECIPE_MAX		0x40000

enum ipe_prog_set {
	IPE_SET_PRELTM, IPE_SET_POSTLTM,
	IPE_SET_ANR_FULL, IPE_SET_ANR_DS4, IPE_SET_ANR_DS16, IPE_SET_ANR_DS64,
	IPE_SET_TF_FULL, IPE_SET_TF_DS4, IPE_SET_TF_DS16, IPE_SET_TF_DS64,
	IPE_SET_ICA1, IPE_SET_ICA2,
	IPE_SETS
};

/* All offsets are from the start of the recipe, in bytes, multiple of 4. */
struct ipe_recipe {
	__u32 magic, version, size;
	__u32 cfgio;		/* IpeConfigIo, 0x4b8 bytes: image formats and sizes */
	__u32 iq;		/* IpeIQSettings, 0xa04 bytes */
	__u32 strip, strip_size;	/* output of the striping library */
	__u32 cdm_size;		/* command buffer the library asked for */
	__u32 progs, nprogs;	/* struct ipe_prog[] sorted by set, commands after it in the same order */
};

/* CDM commands. The address word of a DMI command holds the offset of its table. */
struct ipe_prog {
	__u32 set, type, off, len;
};

/*
 * Load a recipe (offset 0) or replace a part of the loaded one (offset > 0, e.g. the ICA matrix).
 * Takes effect with the next job. Every load is checked as a whole.
 */
struct ipe_recipe_load {
	__u64 ptr;
	__u32 size;
	__u32 offset;
};
#define VIDIOC_IPE_RECIPE	_IOW('V', BASE_VIDIOC_PRIVATE, struct ipe_recipe_load)

/*
 * The warp of one frame. Call it before queueing the OUTPUT (camera) buffer @index: the table is used
 * once, for the job of this buffer (STREAMOFF does not drop it); frames without one use the table of
 * the recipe.
 * The recipe must have been made with a warp; the number of bands is fixed there.
 */
#define IPE_ICA_BANDS		9
struct ipe_ica {
	__u32 index;
	__u32 table[8 * IPE_ICA_BANDS];	/* ipe_ica_band() */
};
#define VIDIOC_IPE_ICA		_IOW('V', BASE_VIDIOC_PRIVATE + 1, struct ipe_ica)

/*
 * The same camera picture 4, 16 or 64 times smaller (@level 1, 2, 3), for a recipe that cleans in small
 * pictures too. It goes with the OUTPUT buffer @index and stays with it until replaced; @fd -1 takes it
 * away. The layout is that of port @level in the recipe, both planes in a row from @offset.
 * Refused with EBUSY while buffer @index is queued. What is in the picture must not change until then either.
 */
struct ipe_small {
	__u32 index, level;
	__s32 fd;
	__u32 offset;
};
#define VIDIOC_IPE_SMALL	_IOW('V', BASE_VIDIOC_PRIVATE + 2, struct ipe_small)

#ifndef __KERNEL__
#include <math.h>

/* float of the ICA: 16 bit mantissa, 6 bit exponent, value = mantissa * 2^(exponent - 15) */
static inline __u32 ipe_ica_float(double x)
{
	int e;
	long m = lrint(ldexp(frexp(x, &e), 15));

	if (m == 32768 || m == -32768) {
		m /= 2;
		e++;
	}
	if (!m || e < -32)
		return 0;
	if (e > 31) {
		m = x > 0 ? 32767 : -32767;
		e = 31;
	}
	return (m & 0xffff) | (__u32)(e & 0x3f) << 16;
}

/*
 * One band of the table. @m: homography, row by row, from pixels of the result (@ow x @oh) to
 * pixels of the camera frame (@iw x @ih), pixel centres at whole numbers. Crop, shift, turn and zoom
 * are all in it: a 16:9 crop of a 4:3 frame is {s,0,0, 0,s,(h-s*oh)/2, 0,0,1} with s = iw/ow.
 * The hardware blends the matrices of neighbouring bands, so there are no seams: band i of n is exact
 * in the middle of its strip, line (i + .5) * oh / n.
 * The warp comes first, then a scaler reduces to @ow x @oh.
 * @ow, @oh: the size in the recipe (1080), not that of a buffer with spare lines (1088).
 */
static inline void ipe_ica_band(__u32 t[8], const double m[9], int iw, int ih, int ow, int oh)
{
	/* the origin is the middle of the top left part of the input with the proportions of the output */
	double w = (double)iw * oh > (double)ih * ow ? (double)ih * ow / oh : iw;
	double h = (double)iw * oh > (double)ih * ow ? ih : (double)iw * oh / ow;
	double sx = ow / w, sy = oh / h, ox = sx / 2 - .5, oy = sy / 2 - .5;
	double cx = w / 2, cy = h / 2;
	double ux = 8192. / iw, uy = 6144. / ih, k[9];
	int i;

	for (i = 0; i < 9; i += 3) {
		k[i] = m[i] * sx;
		k[i + 1] = m[i + 1] * sy;
		k[i + 2] = m[i] * ox + m[i + 1] * oy + m[i + 2] + k[i] * cx + k[i + 1] * cy;
	}
	for (i = 0; i < 3; i++) {
		k[i] -= cx * k[i + 6];
		k[i + 3] -= cy * k[i + 6];
	}
	for (i = 0; i < 8; i++)
		k[i] /= k[8];
	t[0] = ipe_ica_float(k[0]);
	t[1] = ipe_ica_float(k[1] * ux / uy);
	t[2] = ipe_ica_float(k[2] * ux);
	t[3] = ipe_ica_float(k[3] * uy / ux);
	t[4] = ipe_ica_float(k[4]);
	t[5] = ipe_ica_float(k[5] * uy);
	t[6] = ipe_ica_float(k[6] / ux);
	t[7] = ipe_ica_float(k[7] / uy);
}
#endif

/* ------------------------------ firmware structures ------------------------------ */

#define IPE_CFGIO_SIZE		0x4b8
#define IPE_IQ_SIZE		0xa04
#define IPE_FRAME_SIZE		0xee8
#define IPE_CDM_MAX		0x80000
#define IPE_STRIP_MAX		0x8000
#define IPE_MAX_PROGS		32

#define IPE_PORTS		14
#define IPE_PORT_IN		0	/* full size input */
#define IPE_PORT_SMALL		1	/* the same 4, 16, 64 times smaller */
#define IPE_SMALLS		3
#define IPE_PORT_REF_IN		4	/* previous frame: full, ds4, ds16, ds64 */
#define IPE_PORT_OUT		8	/* "display" output */
#define IPE_PORT_REF_OUT	10
#define IPE_REFS		4

#define IPE_FMT_LINEAR_TP10	18	/* three samples of ten bits in four bytes */
#define IPE_FMT_LINEAR_P010	19
#define IPE_FMT_LINEAR_NV12	20

/* one image of IpeConfigIo, 0x54 bytes */
struct ipe_image {
	__u32 format, width, height, unused[10];
	struct { __u32 stride, height; } plane[2];
	__u32 meta[4];
};

struct ipe_cdm_prog {
	__u32 addr;
	__u32 len;		/* (bytes - 1) << 12 */
	__u32 type;
	__u32 pad[3];
};

/* where the parts of a frame request live, addresses as the firmware sees them */
struct ipe_layout {
	__u32 cores;			/* 1 or 2 */
	__u32 frame, recipe, array, scratch, scratch_size, cdm, cdm_size;
};

/* The array area holds, for every set, {0, count, ipe_cdm_prog[count]} */
#define IPE_ARRAY_MAX	(IPE_SETS * 8 + IPE_MAX_PROGS * sizeof(struct ipe_cdm_prog))

static inline __u32 *ipe_at(void *base, __u32 off)
{
	return (__u32 *)((char *)base + off);
}

static inline struct ipe_image *ipe_port(void *recipe, unsigned int port)
{
	struct ipe_recipe *r = recipe;

	return (struct ipe_image *)ipe_at(recipe, r->cfgio) + port;
}

static inline int ipe_range_ok(__u32 off, __u32 len, __u32 size)
{
	return !(off & 3) && !(len & 3) && len && off <= size && len <= size - off;
}

/* Registers of the IPE modules. Below are its CDM and top blocks, those belong to the firmware. */
static inline int ipe_reg_ok(__u32 reg, __u32 n)
{
	return !(reg & 3) && reg >= 0x1200 && reg < 0x9000 && n <= (0x9000 - reg) / 4;
}

/*
 * Walk CDM commands. Only plain register and table writes to IPE modules may pass: anything else
 * (jumps, base changes, interrupts) would break out of the frame the firmware builds.
 * With @base set the table offsets are turned into addresses, which must be done exactly once.
 */
static inline int ipe_walk_cdm(void *recipe, __u32 size, __u32 off, __u32 len, __u32 base)
{
	__u32 *w = ipe_at(recipe, off), n = len / 4, i = 0, k, c;

	while (i < n) {
		c = w[i] & 0xffff;
		switch (w[i] >> 24) {
		case 1:		/* DMI: bytes - 1, address, register | bank << 24 */
			if (n - i < 3 || !ipe_range_ok(w[i + 1], c + 1, size) ||
			    !ipe_reg_ok(w[i + 2] & 0xffffff, 1))
				return -1;
			w[i + 1] += base;
			i += 3;
			break;
		case 3:		/* registers in a row */
			if (!c || n - i < 2 || n - i - 2 < c || !ipe_reg_ok(w[i + 1], c))
				return -1;
			i += 2 + c;
			break;
		case 4:		/* {register, value} pairs */
			if (!c || (n - i - 1) / 2 < c)
				return -1;
			for (k = 0; k < c; k++)
				if (!ipe_reg_ok(w[i + 1 + 2 * k], 1))
					return -1;
			i += 1 + 2 * c;
			break;
		default:
			return -1;
		}
	}
	return 0;
}

/* Offset of the matrix table of the warp in a checked recipe, 0 if it has none */
static inline __u32 ipe_ica_table(void *recipe)
{
	struct ipe_recipe *r = recipe;
	struct ipe_prog *p = (struct ipe_prog *)ipe_at(recipe, r->progs);
	__u32 i, *w;

	for (i = 0; i < r->nprogs; i++) {
		w = ipe_at(recipe, p[i].off);
		if (p[i].set == IPE_SET_ICA1 && w[0] == (1 << 24 | (32 * IPE_ICA_BANDS - 1)))
			return w[1];
	}
	return 0;
}

static inline __u32 ipe_image_size(const struct ipe_image *im)
{
	return im->plane[0].stride * im->plane[0].height + im->plane[1].stride * im->plane[1].height;
}

/* Returns 0 or a negative number that tells which check failed. */
static inline int ipe_recipe_check(void *recipe, __u32 size)
{
	struct ipe_recipe *r = recipe;
	struct ipe_prog *p;
	__u32 i, row, end;

	if (size < sizeof(*r) || size > IPE_RECIPE_MAX || r->magic != IPE_RECIPE_MAGIC ||
	    r->version != IPE_RECIPE_VERSION || r->size != size)
		return -1;
	if (!ipe_range_ok(r->cfgio, IPE_CFGIO_SIZE, size) || !ipe_range_ok(r->iq, IPE_IQ_SIZE, size) ||
	    !ipe_range_ok(r->strip, r->strip_size, size) || r->strip_size > IPE_STRIP_MAX)
		return -2;
	if (!r->cdm_size || r->cdm_size > IPE_CDM_MAX || r->nprogs > IPE_MAX_PROGS ||
	    (r->nprogs && !ipe_range_ok(r->progs, r->nprogs * sizeof(*p), size)))
		return -3;

	for (i = 0; i < IPE_PORTS; i++) {
		struct ipe_image *im = ipe_port(recipe, i);
		int small = i >= IPE_PORT_SMALL && i < IPE_PORT_SMALL + IPE_SMALLS;
		int ref = (i >= IPE_PORT_REF_IN && i < IPE_PORT_REF_IN + IPE_REFS) ||
			  i >= IPE_PORT_REF_OUT;

		if (!im->format) {
			if (i == IPE_PORT_IN || i == IPE_PORT_OUT)
				return -4;
			continue;
		}
		if ((im->format != IPE_FMT_LINEAR_P010 && im->format != IPE_FMT_LINEAR_NV12 &&
		     (!ref || im->format != IPE_FMT_LINEAR_TP10)) ||
		    (!ref && !small && i != IPE_PORT_IN && i != IPE_PORT_OUT))
			return -5;
		row = im->format == IPE_FMT_LINEAR_P010 ? im->width * 2 :
		      im->format == IPE_FMT_LINEAR_TP10 ? (im->width + 2) / 3 * 4 : im->width;
		if (!im->width || !im->height || im->width > 5120 || im->height > 5120 ||
		    (im->width | im->height) & 1 ||
		    im->plane[0].stride > 16384 || im->plane[1].stride > 16384 ||
		    im->plane[0].height > 8192 || im->plane[1].height > 8192 ||
		    im->plane[0].stride < row || im->plane[1].stride < row ||
		    im->plane[0].height < im->height || im->plane[1].height < im->height / 2)
			return -6;
	}
	/* a reference is written by one frame and read by the next: both sides must agree */
	for (i = 0; i < IPE_REFS; i++) {
		struct ipe_image *a = ipe_port(recipe, IPE_PORT_REF_IN + i);
		struct ipe_image *b = ipe_port(recipe, IPE_PORT_REF_OUT + i);

		if (a->format != b->format || a->width != b->width || a->height != b->height ||
		    ipe_image_size(a) != ipe_image_size(b) || a->plane[0].stride != b->plane[0].stride)
			return -7;
	}

	/*
	 * Commands follow the list and do not overlap: ipe_frame_build() writes into them and must
	 * not change what it still has to read.
	 */
	if (r->nprogs && r->progs < sizeof(*r))
		return -8;
	p = (struct ipe_prog *)ipe_at(recipe, r->progs);
	end = r->progs + r->nprogs * sizeof(*p);
	for (i = 0; i < r->nprogs; i++) {
		if (p[i].set >= IPE_SETS || (i && p[i].set < p[i - 1].set) || p[i].type > 20 ||
		    p[i].off < end || !ipe_range_ok(p[i].off, p[i].len, size) ||
		    p[i].len > 0x10000 || ipe_walk_cdm(recipe, size, p[i].off, p[i].len, 0))
			return -8;
		end = p[i].off + p[i].len;
	}
	return 0;
}

/*
 * Fill the request. @recipe is a private, checked copy that the firmware will read at l->recipe;
 * it is modified (table addresses), so copy it anew for every frame.
 * @addr: address of every used port.
 */
static inline void ipe_frame_build(void *frame, void *array, void *recipe,
				   const struct ipe_layout *l, const __u32 addr[IPE_PORTS], __u32 id)
{
	/* offsets of the array pointers in the request, by enum ipe_prog_set */
	static const __u16 slot[IPE_SETS] = {
		0x2c, 0x30, 0x34, 0x38, 0x3c, 0x40, 0x44, 0x48, 0x4c, 0x50, 0x5c + 0xe0, 0x5c + 0xe4
	};
	struct ipe_recipe *r = recipe;
	struct ipe_prog *p = (struct ipe_prog *)ipe_at(recipe, r->progs);
	__u32 *f = frame, i, set, pos = 0;

	for (i = 0; i < IPE_FRAME_SIZE / 4; i++)
		f[i] = 0;
	f[0x00 / 4] = l->recipe + r->strip;
	f[0x04 / 4] = l->recipe + r->iq;
	f[0x08 / 4] = l->scratch;
	f[0x0c / 4] = l->scratch_size;
	f[0x18 / 4] = l->cdm;
	f[0x1c / 4] = l->cdm_size;
	f[0x20 / 4] = l->cores;		/* the firmware shares the stripes of a frame among them */
	f[0x28 / 4] = l->array;
	f[0x54 / 4] = id;
	f[0x58 / 4] = 1;		/* one set of images */

	for (i = 0; i < IPE_PORTS; i++) {
		struct ipe_image *im = ipe_port(recipe, i);

		if (!im->format)
			continue;
		f[0x5c / 4 + 4 * i] = addr[i];
		f[0x5c / 4 + 4 * i + 1] = addr[i] + im->plane[0].stride * im->plane[0].height;
	}

	for (set = 0, i = 0; set < IPE_SETS; set++) {
		__u32 *head = ipe_at(array, pos);
		struct ipe_cdm_prog *c = (struct ipe_cdm_prog *)(head + 2);

		f[slot[set] / 4] = pos;
		head[0] = 0;
		for (head[1] = 0; i < r->nprogs && p[i].set == set; i++, head[1]++) {
			ipe_walk_cdm(recipe, r->size, p[i].off, p[i].len, l->recipe);
			c[head[1]] = (struct ipe_cdm_prog){
				.addr = l->recipe + p[i].off,
				.len = (p[i].len - 1) << 12,
				.type = p[i].type,
			};
		}
		pos += 8 + head[1] * sizeof(*c);
	}
}

#endif
