/* VFE170 (SDM845 IFE), Bayer part: linearization/black level, demux, BPC, PDPC,
 * ABF noise filter, BLS, white balance, demosaic.
 * Pure computation: physical parameters in, {offset,value} pairs and DMI tables out.
 * Evidence and open assumptions: bayer.md. NOT tried on hardware.
 * Floating point: meant for user space, a kernel driver should take the results.
 * Data path is 14 bit, samples are MSB aligned (10-bit DN = 16 internal DN). */
#ifndef CAMISP_BAYER_H
#define CAMISP_BAYER_H
#include <string.h>
#include "color.h"     /* camisp_reg, camisp_dmi, camisp_q, camisp_clamp, CAMISP_LENS_EN */

/* Module enable bits in CAMISP_LENS_EN (0x040). Bit clear = module bypassed. */
#define CAMISP_LENS_PEDESTAL  (1u << 0)
#define CAMISP_LENS_LINEAR    (1u << 1)
#define CAMISP_LENS_DEMUX     (1u << 2)
#define CAMISP_LENS_HDR_4     (1u << 4)   /* the two HDR20 enables: keep clear */
#define CAMISP_LENS_HDR_5     (1u << 5)
#define CAMISP_LENS_BPC       (1u << 6)
#define CAMISP_LENS_ABF       (1u << 7)
#define CAMISP_LENS_DEMOSAIC  (1u << 10)
#define CAMISP_LENS_BLS       (1u << 11)
#define CAMISP_LENS_PDPC      (1u << 13)
/* Smallest set for a live picture; WB has no enable bit in CamX. */
#define CAMISP_LENS_MINIMAL (CAMISP_LENS_LINEAR | CAMISP_LENS_DEMUX | CAMISP_LENS_DEMOSAIC)

/* RAM selects, buffer 0 / buffer 1 */
#define CAMISP_RAM_LIN(b)          (9 + !!(b))      /* 36 x 64 bit */
#define CAMISP_RAM_ABF(b)          (0x0c + !!(b))   /* 64 x 32 bit */
#define CAMISP_RAM_PDPC            0x0b             /* 64 x 32 bit, single buffer */
#define CAMISP_RAM_PEDESTAL_RGR(b) ((b) ? 5 : 1)    /* 130 x 32 bit */
#define CAMISP_RAM_PEDESTAL_BGB(b) ((b) ? 6 : 2)

/* Same numbering as CORE_CFG and CAM_ISP_PATTERN_BAYER_* */
enum camisp_pattern { CAMISP_RGGB, CAMISP_GRBG, CAMISP_BGGR, CAMISP_GBRG };

#define CAMISP_LIN_REGS 33
#define CAMISP_DEMUX_REGS 7
#define CAMISP_BPC_REGS 8
#define CAMISP_ABF_REGS 23
#define CAMISP_BLS_REGS 3
#define CAMISP_WB_REGS 4
#define CAMISP_DEMOSAIC_REGS 3
#define CAMISP_PDPC_REGS 11

struct camisp_bayer {
	double black[4];   /* sensor black, DN of the sensor, order R, Gr, Gb, B; fractions allowed */
	int bits;          /* sensor bit depth, 10 */
	int offset;        /* black kept up to BLS, 14-bit DN; 0 = subtract everything at once */
	double dgain;      /* common digital gain, 1.0 and up */
	double wb[3];      /* R, G, B gains */
	enum camisp_pattern pattern;
	/* Noise in sensor DN above black: var = noise_a * gain * x + noise_b.
	 * noise_b is the read noise variance at this very gain. */
	double gain, noise_a, noise_b;
	double softness;   /* ABF: multiplies sigma, 1.0 to start with */
	double preserve;   /* ABF: 0 = full filtering, 1 = keep the noise (ASSUMPTION on the direction) */
};

static inline void camisp_range(struct camisp_reg *r, uint32_t off, int n)
{
	int i;

	for (i = 0; i < n; i++)
		r[i] = (struct camisp_reg){ off + 4 * (uint32_t)i, 0 };
}

static inline uint32_t camisp_hilo(int32_t hi, int32_t lo)
{
	return (uint32_t)hi << 16 | (uint32_t)lo;
}

/* Stretch that puts black at p->offset and sensor white at 16383. */
static inline double camisp_stretch(const struct camisp_bayer *p, int ch)
{
	double u = (double)(1 << (14 - p->bits));

	return (16383.0 - p->offset) / (((1 << p->bits) - 1) * u - p->black[ch] * u);
}

/* Black level through Linearization33: 8 knees and 9 segments per channel,
 *   y = base[i] + (x - knee[i-1]) * slope[i] / 2048,   knee[-1] = 0.
 * Knee 0 sits at black, the rest are evenly spaced, so slope rounding never accumulates. */
static inline int camisp_linearization(const struct camisp_bayer *p, int buf,
				       struct camisp_reg r[CAMISP_LIN_REGS], struct camisp_dmi *d)
{
	static const uint8_t col[4] = { 1, 13, 5, 9 };  /* first knee register of R, Gr, Gb, B */
	int ch, i;

	if (p->bits < 8 || p->bits > 14 || p->offset < 0 || p->offset > 4095)
		return -1;
	camisp_range(r, 0x4dc, CAMISP_LIN_REGS);
	r[0].val = !!buf;
	d->bank = CAMISP_RAM_LIN(buf);
	d->wide = 1;
	d->n = 72;
	for (ch = 0; ch < 4; ch++) {
		double u = (double)(1 << (14 - p->bits)), s = camisp_stretch(p, ch);
		double white = ((1 << p->bits) - 1) * u, x0 = p->black[ch] * u - p->offset / s;
		int32_t knee[8], base[9], slope[9];

		/* black must lie above the offset, and must leave the slope below 8.0 */
		if (!(p->black[ch] >= 0 && x0 >= 0 && x0 < white / 2))
			return -1;
		base[0] = base[1] = 0;
		slope[0] = 0;
		for (i = 0; i < 8; i++) {
			knee[i] = camisp_q(x0 + (white - x0) * i / 8, 1, 0, 16383);
			if (i)
				base[i + 1] = camisp_q((knee[i] - x0) * s, 1, 0, 16383);
		}
		for (i = 1; i < 8; i++)
			slope[i] = camisp_q((double)(base[i + 1] - base[i]) / (knee[i] - knee[i - 1]),
					    2048, 0, 16383);
		/* rounded down: the result must not leave 14 bits */
		slope[8] = (int32_t)((16383 - base[8]) * 2048.0 / (white - knee[7]));
		for (i = 0; i < 4; i++) {
			uint32_t v = camisp_hilo(knee[2 * i], knee[2 * i + 1]); /* even knee is high */

			r[col[ch] + i].val = v;          /* buffer 0 */
			/* buffer 1 keeps the same R, Gb, B, Gr column order */
			r[col[ch] + i + 16].val = v;
		}
		for (i = 0; i < 9; i++) {
			uint64_t e = (uint64_t)slope[i] << 14 | (uint32_t)base[i];

			d->words[8 * i + 2 * ch] = (uint32_t)e;
			d->words[8 * i + 2 * ch + 1] = (uint32_t)(e >> 32);
		}
	}
	return 0;
}

static inline int camisp_demux(const struct camisp_bayer *p, struct camisp_reg r[CAMISP_DEMUX_REGS])
{
	static const uint8_t c574[4] = { 0xc9, 0x9c, 0xca, 0xac };
	static const uint8_t c578[4] = { 0xac, 0xca, 0x9c, 0xc9 };
	uint32_t g;

	if ((unsigned)p->pattern > 3 || !(p->dgain > 0 && p->dgain < 32))
		return -1;
	/* All four gains equal on purpose: see bayer.md about the R/B ambiguity here. */
	g = (uint32_t)camisp_q(p->dgain, 1024, 0, 0x7fff);
	camisp_range(r, 0x560, CAMISP_DEMUX_REGS);
	r[0].val = 1 | (uint32_t)p->offset << 4 | (uint32_t)p->offset << 20;
	r[1].val = r[2].val = r[3].val = r[4].val = g << 16 | g;
	r[5].val = c574[p->pattern];
	r[6].val = c578[p->pattern];
	return 0;
}

/* Remove the rest of the black: y = (x - offset) * 16384 / (16384 - offset).
 * With offset 0 leave the module disabled. */
static inline void camisp_bls(const struct camisp_bayer *p, struct camisp_reg r[CAMISP_BLS_REGS])
{
	camisp_range(r, 0x6b0, CAMISP_BLS_REGS);
	r[0].val = (uint32_t)(2048 * 16384 / (16384 - p->offset)) << 15 | (uint32_t)p->offset;
	/* thresholds, ASSUMPTION: the level below which a sample counts as black */
	r[1].val = r[2].val = camisp_hilo(p->offset, p->offset);
}

static inline int camisp_wb(const struct camisp_bayer *p, struct camisp_reg r[CAMISP_WB_REGS])
{
	int i;

	for (i = 0; i < 3; i++)
		if (!(p->wb[i] > 0 && p->wb[i] < 32))
			return -1;
	camisp_range(r, 0x6fc, CAMISP_WB_REGS);
	r[0].val = camisp_hilo(camisp_q(p->wb[2], 128, 0, 4095), camisp_q(p->wb[1], 128, 0, 4095));
	r[1].val = (uint32_t)camisp_q(p->wb[0], 128, 0, 4095);
	return 0;
}

/* Defective pixels. sigmas: how far a pixel must stand out of its neighbours, in units of
 * the noise at a tenth of the range. Field names are ASSUMPTIONS, positions are not. */
static inline double camisp_sigma14(const struct camisp_bayer *p, double x14);
static inline void camisp_ratio(const struct camisp_bayer *p, uint32_t v[4])
{
	double rg = p->wb[1] / p->wb[0], bg = p->wb[1] / p->wb[2]; /* neutral raw R/G, B/G */

	/* CamX feeds the ratio of the WB gains, not of the raw colours: R/G, B/G, G/R, G/B */
	v[0] = (uint32_t)camisp_q(1 / rg, 4096, 0x80, 0x1ffff);
	v[1] = (uint32_t)camisp_q(1 / bg, 4096, 0x80, 0x1ffff);
	v[2] = (uint32_t)camisp_q(rg, 4096, 0x80, 0x1ffff);
	v[3] = (uint32_t)camisp_q(bg, 4096, 0x80, 0x1ffff);
}

static inline void camisp_bpc(const struct camisp_bayer *p, double sigmas,
			      struct camisp_reg r[CAMISP_BPC_REGS])
{
	int32_t t = camisp_q(sigmas * camisp_sigma14(p, 1638), 1, 0, 16383);
	uint32_t v[4];

	camisp_ratio(p, v);
	camisp_range(r, 0x5c4, CAMISP_BPC_REGS);
	r[0].val = (uint32_t)camisp_clamp(p->offset * 4, 0, 4095) << 3;  /* flags 2:0 = 0 */
	r[1].val = v[0];
	r[2].val = v[1];
	r[3].val = v[2];
	r[4].val = v[3];
	r[5].val = camisp_hilo(t, t);                           /* BCC, BPC offsets */
	r[6].val = (uint32_t)camisp_clamp(t, 0, 0x1fff) << 16   /* correction threshold */
		 | 48u << 8 | 80;                               /* fmin 0.75, fmax 1.25 in Q6 */
	/* r[7] (0x5e0) is written by CamX but never filled: 0 */
}

/* Phase-detection pixels: xy[n][2] inside one bw x bh tile that repeats from (x0,y0).
 * Tile sides must divide 64. The hardware map is 64 rows of 32 bits, one bit per 2 columns. */
static inline int camisp_pdpc(const struct camisp_bayer *p, const uint16_t (*xy)[2], int n,
			      int bw, int bh, int x0, int y0, int w, int h, double sigmas,
			      struct camisp_reg r[CAMISP_PDPC_REGS], struct camisp_dmi *d)
{
	int32_t t = camisp_q(sigmas * camisp_sigma14(p, 1638), 1, 0, 0x7fff);
	uint32_t v[4];
	int i, x, y;

	if (bw <= 0 || bh <= 0 || 64 % bw || 64 % bh || x0 < 0 || y0 < 0 || x0 > 16383 || y0 > 16383 ||
	    w <= 0 || h <= 0 || w > 16383 || h > 16383)
		return -1;
	memset(d, 0, sizeof(*d));
	d->bank = CAMISP_RAM_PDPC;
	d->n = 64;
	for (i = 0; i < n; i++) {
		int px = xy[i][0] - x0, py = xy[i][1] - y0;

		if (px < 0 || py < 0 || px >= bw || py >= bh)
			return -1;
		for (y = py; y < 64; y += bh)
			for (x = px; x < 64; x += bw)
				d->words[y] |= 1u << (31 - x / 2);
	}
	camisp_ratio(p, v);
	camisp_range(r, 0xcb4, CAMISP_PDPC_REGS);
	r[0].val = (uint32_t)p->offset << 8 | (n > 0);  /* bit 1 (single-pixel BPC) off */
	r[1].val = camisp_hilo(0x400, 0x100);           /* exposure ratio 1.0 and 1/1.0 */
	r[2].val = 48u << 8 | 80;                       /* fmin, fmax Q6 */
	r[3].val = r[4].val = camisp_hilo(t, t);
	r[5].val = v[0];
	r[6].val = v[1];
	r[7].val = v[2];
	r[8].val = v[3];
	r[9].val = camisp_hilo(y0, x0);
	r[10].val = camisp_hilo(h, w);
	return 0;
}

/* Noise sigma at the ABF input for a 14-bit level (offset included). */
static inline double camisp_sigma14(const struct camisp_bayer *p, double x14)
{
	double k = (1 << (14 - p->bits)) * camisp_stretch(p, 1) * p->dgain;
	double x = fmax(x14 - p->offset, 0) / k;

	return k * sqrt(fmax(p->noise_a * p->gain * x + p->noise_b, 0));
}

/* ABF34. Table entry i covers levels i*256..(i+1)*256:
 *   bits 8:0 = 8192 / (sigma * softness), bits 17:9 = drop towards the next entry. */
static inline int camisp_abf(const struct camisp_bayer *p, int w, int h, int buf,
			     struct camisp_reg r[CAMISP_ABF_REGS], struct camisp_dmi *d)
{
	int32_t q[65], r2, x = -(w / 2), y = -(h / 2);
	uint32_t keep;
	int i, sh;

	if (w <= 0 || h <= 0 || w > 6240 || h > 16384 || !(p->softness > 0))
		return -1;
	for (i = 0; i <= 64; i++)
		q[i] = camisp_q(8192 / fmax(camisp_sigma14(p, i * 256.0) * p->softness, 1), 1, 1, 511);
	d->bank = CAMISP_RAM_ABF(buf);
	d->wide = 0;
	d->n = 64;
	for (i = 0; i < 64; i++)
		d->words[i] = (uint32_t)q[i] | (uint32_t)(q[i] - q[i + 1]) << 9;

	camisp_range(r, 0x5f4 - 4, CAMISP_ABF_REGS);
	r[0].off = 0x5e8;
	/* bilateral on, min/max off, spatial kernel 4,2,1 for both planes (ASSUMPTION) */
	r[0].val = 1 | (uint32_t)!!buf << 1 | (4u << 12 | 2u << 16 | 1u << 18)
		 | (4u << 20 | 2u << 24 | 1u << 26);
	/* 0x5f4..0x600: curve offsets 0 */
	r2 = camisp_clamp(x * x + y * y, 0, 0x4948900);
	for (sh = 0; sh < 15 && r2 >> sh > 8191; sh++)
		;
	r[5].val = camisp_hilo(y & 0x3fff, x & 0x3fff);
	r[6].val = (uint32_t)r2;
	/* Lens-shading correction of the noise model switched off: gain 255/256 at any radius
	 * (ASSUMPTION that the factor multiplies 1/sigma). */
	r[7].val = camisp_hilo(1365, 0);
	r[8].val = camisp_hilo(4095, 2730);
	for (i = 9; i < 17; i++)
		r[i].val = 255;
	r[17].val = (uint32_t)sh;
	r[19].val = (uint32_t)p->offset << 8;
	/* noise preservation: the same at both luma anchors, slope 0 */
	r[20].val = camisp_hilo(1022, 0);
	keep = 10u << 24 | (uint32_t)camisp_q(p->preserve, 256, 0, 256);
	r[21].val = r[22].val = keep;
	return 0;
}

/* Demosaic36. Coefficient positions are proven, their best values are not: tune on the phone.
 * ak -0.5..0.499, tk 0..400, wk and bk 0..255. dir_g/dir_rb: directional interpolation. */
struct camisp_demosaic { double ak; int tk, wk, bk; int dir_g, dir_rb, clamp_g, clamp_rb; };
#define CAMISP_DEMOSAIC_START ((struct camisp_demosaic){ 0, 0, 128, 128, 1, 1, 1, 1 })

static inline void camisp_demosaic(struct camisp_demosaic m, struct camisp_reg r[CAMISP_DEMOSAIC_REGS])
{
	r[0] = (struct camisp_reg){ 0x6f8, (uint32_t)((!!m.dir_g) | (!!m.dir_rb) << 1 |
						      (!!m.clamp_g) << 8 | (!!m.clamp_rb) << 9) };
	r[1] = (struct camisp_reg){ 0x71c, (uint32_t)camisp_clamp(m.bk, 0, 255) << 24 |
					   (uint32_t)camisp_clamp(m.wk, 0, 255) << 8 };
	r[2] = (struct camisp_reg){ 0x720, (uint32_t)camisp_clamp(m.tk, 0, 400) << 20 |
					   ((uint32_t)camisp_q(m.ak, 1024, -512, 511) & 0x3ff) };
}

#endif
