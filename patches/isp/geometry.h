/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Geometry of the VFE170 (SDM845) PIX path: CAMIF -> MNDS -> crop -> round/clamp,
 * Full output (Y + interleaved CbCr 4:2:0), optionally DS4 behind it.
 * Offsets are relative to the IFE base. See geometry.md for bit tables.
 */
#ifndef IFE_GEOMETRY_H
#define IFE_GEOMETRY_H

#include <stdint.h>

struct ife_reg { uint32_t offset, value; };

struct ife_geometry {
	uint32_t in_w, in_h;			/* Bayer frame at CAMIF */
	uint32_t rect_x, rect_y, rect_w, rect_h;/* wanted part of that frame */
	uint32_t out_w, out_h;			/* Full output, even */
	uint32_t bits;				/* 8 (NV12) or 10 (P010/TP10) */
	int ds4;				/* also program DS4 */
	uint32_t ds4_coef[3];			/* 9 bit each, from tuning data */

	/* filled by ife_geometry_fill() */
	uint32_t mnds_w, mnds_h, crop_x, crop_y;
};

#define IFE_GEOMETRY_MAX_REGS	64

/* two fields, "hi" in [29:16], "lo" in [13:0] */
static inline uint32_t ife_pair(uint32_t hi, uint32_t lo)
{
	return (hi & 0x3fff) << 16 | (lo & 0x3fff);
}

/* extra phase bits on top of 14: 3 below x4, 2 below x8, 1 below x16, else 0 */
static inline uint32_t ife_mnds_interp(uint32_t in, uint32_t out)
{
	uint32_t ratio = in / out;

	return ratio < 4 ? 3 : ratio < 8 ? 2 : ratio < 16 ? 1 : 0;
}

static inline void ife_put(struct ife_reg *r, int *n, uint32_t off, uint32_t val)
{
	r[*n].offset = off;
	r[(*n)++].value = val;
}

/* one plane of the scaler: 11 registers, 5 per axis after the enable */
static inline void ife_put_mnds(struct ife_reg *r, int *n, uint32_t base,
				uint32_t in_w, uint32_t in_h,
				uint32_t out_w, uint32_t out_h)
{
	const uint32_t in[2] = { in_w, in_h }, out[2] = { out_w, out_h };
	int i;

	ife_put(r, n, base, 3);				/* H and V enable */
	for (i = 0; i < 2; i++) {
		uint32_t b = base + 4 + i * 0x14;
		uint32_t interp = ife_mnds_interp(in[i], out[i]);
		uint32_t step = (in[i] << (14 + interp)) / out[i];

		ife_put(r, n, b + 0x00, ife_pair(out[i] - 1, in[i] - 1));
		ife_put(r, n, b + 0x04, interp << 28 | (step & 0x3fffff));
		ife_put(r, n, b + 0x08, 0);		/* counter init */
		ife_put(r, n, b + 0x0c, 0);		/* phase init */
		ife_put(r, n, b + 0x10, ife_pair(0, in[i] - 1));
	}
}

/*
 * one plane of the crop + clamp + round block. Lines come first, then pixels.
 * Chroma pixels are counted in interleaved samples, so width is not halved.
 */
static inline void ife_put_crop(struct ife_reg *r, int *n, uint32_t base,
				uint32_t x, uint32_t y, uint32_t w, uint32_t h,
				uint32_t bits, int chroma)
{
	ife_put(r, n, base + 0x4, ife_pair(y, y + h - 1));
	ife_put(r, n, base + 0x8, ife_pair(x, x + w - 1));
	ife_put(r, n, base + 0xc, ((1u << bits) - 1) << 20);
	ife_put(r, n, base + 0x10, (10 - bits) << 3 | 6 | (chroma ? 1 : 0));
}

static inline uint32_t ife_crop_start(uint32_t rpos, uint32_t rlen, uint32_t in,
				      uint32_t scaled, uint32_t out)
{
	/* centre of the rectangle, in scaled pixels */
	uint32_t c = (uint32_t)((uint64_t)(2 * rpos + rlen) * scaled / (2 * in));
	uint32_t s = c > out / 2 ? c - out / 2 : 0;

	if (s > scaled - out)
		s = scaled - out;
	return s & ~1u;
}

/*
 * Fill r[] (IFE_GEOMETRY_MAX_REGS entries) and return the number used, or -1.
 * The whole frame is scaled uniformly and cropped after the scaler, as the
 * vendor does with a single IFE; statistics and LSC keep the full field.
 * If the aspect ratios differ the output is centred inside the rectangle.
 */
static inline int ife_geometry_fill(struct ife_geometry *g, struct ife_reg *r)
{
	uint32_t W = g->in_w, H = g->in_h, w = g->out_w, h = g->out_h;
	uint32_t zoom = 1 << 3 | 1 << 4;		/* Full Y/C scaler */
	int n = 0;

	/* 13 bit pixel crop fields; the Full port itself is limited to 4096 */
	if (!W || !H || W > 8192 || H > 8192 || (W | H | w | h) & 1 ||
	    !w || !h || w > 4096 || h > 4096 ||
	    !g->rect_w || !g->rect_h ||
	    g->rect_x > W || g->rect_w > W - g->rect_x ||
	    g->rect_y > H || g->rect_h > H - g->rect_y ||
	    (g->bits != 8 && g->bits != 10))
		return -1;

	/* the tighter axis of the rectangle sets the common scale */
	if ((uint64_t)g->rect_w * h <= (uint64_t)g->rect_h * w) {
		g->mnds_w = W * w / g->rect_w & ~1u;
		g->mnds_h = (uint32_t)((uint64_t)H * w / g->rect_w) & ~1u;
	} else {
		g->mnds_w = (uint32_t)((uint64_t)W * h / g->rect_h) & ~1u;
		g->mnds_h = H * h / g->rect_h & ~1u;
	}

	/*
	 * No upscaling. The vendor never runs ratios 1.01..1.04 (it falls back
	 * to 1:1 and crops), nor 64 and above.
	 */
	if (g->mnds_w > W || g->mnds_h > H || g->mnds_w < w || g->mnds_h < h ||
	    W * 2 / g->mnds_w > 63 || H * 2 / g->mnds_h > 63)
		return -1;
	if ((W * 100 / g->mnds_w >= 101 && W * 100 / g->mnds_w <= 104) ||
	    (H * 100 / g->mnds_h >= 101 && H * 100 / g->mnds_h <= 104))
		return -1;

	g->crop_x = ife_crop_start(g->rect_x, g->rect_w, W, g->mnds_w, w);
	g->crop_y = ife_crop_start(g->rect_y, g->rect_h, H, g->mnds_h, h);

	/* CAMIF: whole frame, no skipping, epoch lines as in the vendor kernel */
	ife_put(r, &n, 0x478, 1 << 2);			/* clear status */
	ife_put(r, &n, 0x47c, 1 << 6 | 1 << 7 | 1 << 22);
	ife_put(r, &n, 0x488, 0);
	ife_put(r, &n, 0x48c, 0);
	ife_put(r, &n, 0x490, 0x0f0f);
	ife_put(r, &n, 0x49c, 1);
	ife_put(r, &n, 0x4a0, 0x00140014);
	ife_put(r, &n, 0xce4, ife_pair(0, W - 1));
	ife_put(r, &n, 0xce8, ife_pair(0, H - 1));

	/* 4:4:4 -> 4:2:0 happens here: chroma is scaled twice as hard */
	ife_put_mnds(r, &n, 0xa3c, W, H, g->mnds_w, g->mnds_h);
	ife_put_mnds(r, &n, 0xa68, W, H, g->mnds_w / 2, g->mnds_h / 2);

	ife_put_crop(r, &n, 0xe0c, g->crop_x, g->crop_y, w, h, g->bits, 0);
	ife_put_crop(r, &n, 0xe2c, g->crop_x, g->crop_y / 2, w, h / 2,
		     g->bits, 1);

	if (g->ds4) {
		uint32_t dw = w / 4, dh = h / 4;

		/*
		 * ponytail: only sizes that divide evenly; the vendor pads
		 * others up to 8 and then crops.
		 */
		if (w & 7 || h & 7)
			return -1;

		/* DS4 taps the scaler before the Full crop, so crop again */
		ife_put(r, &n, 0xd84, ife_pair(g->crop_y, g->crop_y + h - 1));
		ife_put(r, &n, 0xd88, ife_pair(g->crop_x, g->crop_x + w - 1));
		ife_put(r, &n, 0xda4, ife_pair(g->crop_y / 2,
					       g->crop_y / 2 + h / 2 - 1));
		ife_put(r, &n, 0xda8, ife_pair(g->crop_x, g->crop_x + w - 1));
		ife_put(r, &n, 0xd60, h << 16 | 3 << 8);
		ife_put(r, &n, 0xd64, (g->ds4_coef[0] & 0x1ff) |
				      (g->ds4_coef[1] & 0x1ff) << 10 |
				      (g->ds4_coef[2] & 0x1ff) << 20);
		ife_put(r, &n, 0xd68, h / 2 << 16 | 3 << 8);
		ife_put_crop(r, &n, 0xd8c, 0, 0, dw, dh, 10, 0);
		ife_put_crop(r, &n, 0xdac, 0, 0, dw, dh / 2, 10, 1);
		ife_put(r, &n, 0xd6c, 3 << 8);		/* PD10 packing */
		ife_put(r, &n, 0xd8c, 7 << 9);
		ife_put(r, &n, 0xdac, 7 << 9);
		zoom |= 1 << 8 | 1 << 10 | 1 << 12 | 1 << 14;
	}

	/* enables last; everything is latched by reg_update (0x4ac bit 0) */
	ife_put(r, &n, 0xe0c, 7 << 9);
	ife_put(r, &n, 0xe2c, 7 << 9);
	ife_put(r, &n, 0x4c, zoom);
	return n;
}

#endif
