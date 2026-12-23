/* VFE170 (SDM845 IFE): LSC, CC, GTM, gamma, CST and DMI tables.
 * Pure computation: float parameters in, {offset,value} pairs and DMI tables out.
 * Offsets are from the IFE base. Evidence and open assumptions: color.md.
 * Everything returns 0, or -1 if the input cannot be represented. */
#ifndef CAMISP_COLOR_H
#define CAMISP_COLOR_H
#include <stdint.h>
#include <math.h>

struct camisp_reg { uint32_t off, val; };

#define CAMISP_DMI_MAX_WORDS 221
struct camisp_dmi {
	uint8_t bank;                      /* RAM select */
	uint8_t wide;                      /* 1: 64-bit entries, words = lo,hi,lo,hi... */
	uint16_t n;                        /* number of 32-bit words */
	uint32_t words[CAMISP_DMI_MAX_WORDS];
};

/* Module enables. Shared registers: read-modify-write a shadow copy. */
#define CAMISP_LENS_EN   0x040
#define CAMISP_LENS_LSC  (1u << 8)
#define CAMISP_COLOR_EN  0x048
#define CAMISP_COLOR_CC  (1u << 1)
#define CAMISP_COLOR_GTM (1u << 2)
#define CAMISP_COLOR_GAMMA (1u << 3)
#define CAMISP_ZOOM_EN   0x04c
#define CAMISP_ZOOM_CST  (1u << 0)

#define CAMISP_CGC_OVD_FIRST 0x02c     /* 0x2c..0x3c: lens, stats, color, zoom, bus */
#define CAMISP_DMI_CFG     0xc24
#define CAMISP_DMI_ADDR    0xc28
#define CAMISP_DMI_DATA_HI 0xc2c
#define CAMISP_DMI_DATA_LO 0xc30
/* ASSUMPTION (older VFE drivers, not visible in CamX, CDM hides it). */
#define CAMISP_DMI_AUTO_INC (1u << 8)

/* Banks: buffer 0 / buffer 1 */
#define CAMISP_RAM_LSC_R_GR(b) ((b) ? 0x12 : 0x0e)
#define CAMISP_RAM_LSC_B_GB(b) ((b) ? 0x13 : 0x0f)
#define CAMISP_RAM_GTM(b)      (0x18 + !!(b))
#define CAMISP_RAM_GAMMA_G(b)  (0x1a + !!(b))
#define CAMISP_RAM_GAMMA_B(b)  (0x1c + !!(b))
#define CAMISP_RAM_GAMMA_R(b)  (0x1e + !!(b))

#define CAMISP_LSC_W 17
#define CAMISP_LSC_H 13
#define CAMISP_LSC_REGS 11
#define CAMISP_CC_REGS 13
#define CAMISP_CST_REGS 12

static inline int32_t camisp_clamp(int32_t v, int32_t lo, int32_t hi)
{
	return v < lo ? lo : v > hi ? hi : v;
}

/* Float to clamped integer, half away from zero; NaN gives lo. */
static inline int32_t camisp_q(double v, double scale, int32_t lo, int32_t hi)
{
	v = round(v * scale);
	return v >= hi ? hi : v > lo ? (int32_t)v : lo;
}

/* Uniformly sampled curve c[n] on [0,1], linear interpolation. */
static inline double camisp_curve(const float *c, int n, double x)
{
	double p = x * (n - 1);
	int i = camisp_clamp((int)p, 0, n - 2);

	return c[i] + (c[i + 1] - c[i]) * (p - i);
}

/* Quantise a row and put the rounding residue into the biggest coefficient, so
 * that the row sum (neutral axis) is exact. -1 if a value does not fit. */
static inline int camisp_row(const float r[3], int scale, int32_t lim, int32_t o[3])
{
	int k, big = 0;

	for (k = 0; k < 3; k++) {
		if (!(fabs((double)r[k]) * scale <= lim))
			return -1;
		o[k] = (int32_t)round((double)r[k] * scale);
		if (fabsf(r[k]) > fabsf(r[big]))
			big = k;
	}
	o[big] += (int32_t)round(((double)r[0] + r[1] + r[2]) * scale) - o[0] - o[1] - o[2];
	return o[big] > lim || o[big] < -lim ? -1 : 0;
}

/* ---- CC, 0x760..0x790 ----
 * out[i] = sum(m[i][j] * in[j]) + ofs[i], order R,G,B; ofs in 10-bit codes or NULL. */
static inline int camisp_cc(const float m[3][3], const float ofs[3],
			    struct camisp_reg r[CAMISP_CC_REGS])
{
	static const int gbr[3] = { 1, 2, 0 };
	int32_t c[3][3];
	int i, j, q;

	/* Finest Q format (7+q fraction bits) in which everything fits s12. */
	for (q = 3; q >= 0; q--) {
		for (i = 0; i < 3 && !camisp_row(m[i], 128 << q, 2047, c[i]); i++)
			;
		if (i == 3)
			break;
	}
	if (q < 0)
		return -1;
	for (i = 0; i < 3; i++) {
		for (j = 0; j < 3; j++) {
			uint32_t v = (uint32_t)c[gbr[i]][gbr[j]] & 0xfff;

			r[i * 3 + j] = (struct camisp_reg){ 0x760 + 4 * (i * 3 + j), v | v << 16 };
		}
		{
			uint32_t v = (uint32_t)(ofs ? camisp_q(ofs[gbr[i]], 1, -1024, 1023) : 0) & 0x7ff;

			r[9 + i] = (struct camisp_reg){ 0x784 + 4 * i, v | v << 16 };
		}
	}
	r[12] = (struct camisp_reg){ 0x790, (uint32_t)q | (uint32_t)q << 16 };
	return 0;
}

/* ---- CST, 0xf30..0xf5c ----
 * yuv[i] = clamp(sum(m[i][j] * rgb[j]) + ofs[i], lo[i], hi[i]); order Y,Cb,Cr and
 * R,G,B; offsets and limits in 10-bit codes. */
static inline int camisp_cst(const float m[3][3], const uint16_t ofs[3],
			     const uint16_t lo[3], const uint16_t hi[3],
			     struct camisp_reg r[CAMISP_CST_REGS])
{
	int32_t c[3];
	int i;

	for (i = 0; i < 3; i++) {
		uint32_t o = 0xf30 + 16 * i;

		if (camisp_row(m[i], 1024, 4095, c) || ofs[i] > 1023 || lo[i] > hi[i] || hi[i] > 1023)
			return -1;
		r[i * 4 + 0] = (struct camisp_reg){ o, ((uint32_t)c[1] & 0x1fff) | ((uint32_t)c[2] & 0x1fff) << 16 };
		r[i * 4 + 1] = (struct camisp_reg){ o + 4, (uint32_t)c[0] & 0x1fff };
		r[i * 4 + 2] = (struct camisp_reg){ o + 8, (uint32_t)ofs[i] << 16 }; /* input offset [10:0] = 0 */
		r[i * 4 + 3] = (struct camisp_reg){ o + 12, lo[i] | (uint32_t)hi[i] << 16 };
	}
	return 0;
}

static inline int camisp_cst_bt709_limited(struct camisp_reg r[CAMISP_CST_REGS])
{
	/* Full-scale input 1023; Y spans 876 codes, chroma 896. */
	const double kr = 0.2126, kb = 0.0722, kg = 1 - kr - kb;
	const double y = 876. / 1023, cb = 448. / 1023 / (1 - kb), cr = 448. / 1023 / (1 - kr);
	const float m[3][3] = {
		{ (float)(kr * y), (float)(kg * y), (float)(kb * y) },
		{ (float)(-kr * cb), (float)(-kg * cb), (float)((1 - kb) * cb) },
		{ (float)((1 - kr) * cr), (float)(-kg * cr), (float)(-kb * cr) },
	};
	static const uint16_t ofs[3] = { 64, 512, 512 }, lo[3] = { 64, 64, 64 }, hi[3] = { 940, 960, 960 };

	return camisp_cst(m, ofs, lo, hi, r);
}

/* ---- Gamma, 0x798 ----
 * curve[c]: n >= 2 uniform samples of output [0,1] over input [0,1], c = R,G,B.
 * buf: buffer (0/1) to fill and select; must not be the one in use. */
static inline int camisp_gamma(const float *const curve[3], int n, int buf,
			       struct camisp_reg *r, struct camisp_dmi t[3])
{
	int c, i;

	if (n < 2)
		return -1;
	for (c = 0; c < 3; c++) {
		t[c].bank = c == 0 ? CAMISP_RAM_GAMMA_R(buf) : c == 1 ? CAMISP_RAM_GAMMA_G(buf) :
			CAMISP_RAM_GAMMA_B(buf);
		t[c].wide = 0;
		t[c].n = 64;
		for (i = 0; i < 64; i++) {
			int32_t a = camisp_q(camisp_curve(curve[c], n, i / 64.), 1024, 0, 1023);
			int32_t b = camisp_q(camisp_curve(curve[c], n, (i + 1) / 64.), 1024, 0, i == 63 ? 1024 : 1023);
			int32_t d = camisp_clamp(b - a, -512, 511);

			t[c].words[i] = (uint32_t)a | ((uint32_t)d & 0x3ff) << 10;
		}
	}
	*r = (struct camisp_reg){ 0x798, buf ? 7 : 0 };
	return 0;
}

/* ---- GTM, 0x794 ----
 * RGB is multiplied by ratio(Y). Knots are fixed in hardware, 14-bit input scale. */
static const uint16_t camisp_gtm_knot[65] = {
	0, 2, 4, 7, 13, 21, 31, 45, 62, 83, 107, 137, 169, 201, 233, 265, 297, 329, 361, 428, 463,
	499, 538, 578, 621, 665, 712, 760, 811, 863, 919, 976, 1037, 1098, 1164, 1230, 1300, 1371,
	1447, 1524, 1605, 1687, 1774, 1861, 1954, 2047, 2146, 2245, 2456, 2679, 2915, 3429, 3999,
	4630, 5323, 6083, 6911, 7812, 8787, 9840, 10975, 12193, 13499, 14894, 16383
};

/* tone: n >= 2 uniform samples of output luma [0,1] over input luma [0,1]. */
static inline int camisp_gtm(const float *tone, int n, int buf,
			     struct camisp_reg *r, struct camisp_dmi *t)
{
	int32_t b[65];
	int i;

	if (n < 2)
		return -1;
	for (i = 0; i < 65; i++) {
		double y = (i ? camisp_gtm_knot[i] : 1) / 16383.; /* 0/0 at black: use code 1 */

		b[i] = camisp_q(camisp_curve(tone, n, y) / y, 4096, 0, (1 << 18) - 1);
	}
	t->bank = CAMISP_RAM_GTM(buf);
	t->wide = 1;
	t->n = 128;
	for (i = 0; i < 64; i++) {
		int32_t dx = camisp_gtm_knot[i + 1] - camisp_gtm_knot[i];

		t->words[2 * i] = (uint32_t)b[i];
		t->words[2 * i + 1] = (uint32_t)camisp_q((double)(b[i + 1] - b[i]) / dx, 256,
							 -(1 << 25) + 1, (1 << 25) - 1) & 0x3ffffff;
	}
	*r = (struct camisp_reg){ 0x794, !!buf };
	return 0;
}

/* ---- LSC, 0x6bc..0x6e4 ----
 * gain[c]: gw*gh floats, row major, c = R,Gr,Gb,B; first/last nodes lie on the frame edges.
 * w,h: Bayer frame size at the LSC input. One IFE only (no left/right split). */
static inline double camisp_grid(const float *g, int gw, int gh, double x, double y)
{
	int i, j;
	double a, b;

	x *= gw - 1;
	y *= gh - 1;
	i = camisp_clamp((int)floor(x), 0, gw - 2);
	j = camisp_clamp((int)floor(y), 0, gh - 2);
	x -= i;                            /* outside [0,1] beyond the frame: extrapolates */
	y -= j;
	g += j * gw + i;
	a = g[0] + (g[1] - g[0]) * x;
	b = g[gw] + (g[gw + 1] - g[gw]) * x;
	return a + (b - a) * y;
}

static inline int camisp_lsc(const float *const gain[4], int gw, int gh, int w, int h, int buf,
			     struct camisp_reg r[CAMISP_LSC_REGS], struct camisp_dmi t[2])
{
	/* All geometry is in 2x2 Bayer cells: 16x12 blocks, each split into 2^k subcells. */
	int hw = w / 2, hh = h / 2, k, sw, sh, bw, bh, ox, oy, i, x, y, c;
	uint32_t ix, iy, v[11];

	if (gw < 2 || gh < 2 || w < 2 || h < 2 || w > 32768 || h > 24576)
		return -1;
	for (k = 3; k >= 0; k--) {
		int one = (1 << k) - 1, ex, ey;

		sw = ((hw + 15) / 16 + one) >> k;
		sh = ((hh + 11) / 12 + one) >> k;
		bw = sw << k;
		bh = sh << k;
		ex = bw * 16 - hw;
		ey = bh * 12 - hh;
		ox = (ex + 1) / 2;         /* the mesh is centred, so it starts left of the frame */
		oy = (ey + 1) / 2;
		if (bw >= 18 && bh >= 9 && sw >= 9 && sh >= 9 && ex < bw && ey < bh &&
		    bw - ox >= 18 && sw - ox % sw >= 9)
			break;
	}
	/* ponytail: CamX then tries coarser meshes (12x9, 8x6); only frames under ~300 px need that. */
	if (k < 0 || bw > 2048 || bh > 1024)
		return -1;

	ix = (uint32_t)camisp_clamp((1 << 20) / sw, 0x200, 0x1c71c);
	iy = (uint32_t)camisp_clamp((1 << 20) / sh, 0x400, 0x1c71c);
	v[0] = (uint32_t)(CAMISP_LSC_W - 2) << 18 | (uint32_t)(CAMISP_LSC_H - 2) << 24 | (uint32_t)!!buf << 16;
	v[1] = (uint32_t)(bw - 1) | (uint32_t)(bh - 1) << 16;
	v[2] = (uint32_t)(sh - 1) | iy << 12 | (uint32_t)k << 30;
	v[3] = (uint32_t)(sw - 1) | ix << 12;
	/* Start position: block, subcell, cell. CamX rounds the block index, we floor it. */
	v[7] = (uint32_t)(ox / bw) | (uint32_t)(oy / bh) << 6 | (iy * (uint32_t)(oy % sh)) << 12;
	v[8] = (uint32_t)(ox % sw) | (uint32_t)(oy % sh) << 12 |
		(uint32_t)(ox % bw / sw) << 24 | (uint32_t)(oy % bh / sh) << 28;
	/* Right-half copies: identical with a single IFE. */
	v[4] = v[1];
	v[5] = v[2];
	v[6] = v[3];
	v[9] = v[7];
	v[10] = v[8];
	for (i = 0; i < 11; i++)
		r[i] = (struct camisp_reg){ 0x6bc + 4 * i, v[i] };

	t[0].bank = CAMISP_RAM_LSC_R_GR(buf);
	t[1].bank = CAMISP_RAM_LSC_B_GB(buf);
	for (c = 0; c < 2; c++) {
		t[c].wide = 0;
		t[c].n = CAMISP_LSC_W * CAMISP_LSC_H;
	}
	for (y = 0, i = 0; y < CAMISP_LSC_H; y++) {
		for (x = 0; x < CAMISP_LSC_W; x++, i++) {
			double fx = (double)(x * bw - ox) / hw, fy = (double)(y * bh - oy) / hh;
			uint32_t g[4];

			for (c = 0; c < 4; c++)
				g[c] = (uint32_t)camisp_q(camisp_grid(gain[c], gw, gh, fx, fy), 1024, 1024, 8191);
			t[0].words[i] = g[0] | g[1] << 13;
			t[1].words[i] = g[3] | g[2] << 13;
		}
	}
	return 0;
}

/* ---- DMI from the CPU ----
 * Before this: the five CGC overrides (0x2c..0x3c) = 0xffffffff, IFE clocks on.
 * wr() must be an ordered write (writel). HI goes first: LO is expected to commit the
 * entry and advance the address (ASSUMPTION, matters only for GTM). */
static inline void camisp_dmi_write(void (*wr)(void *ctx, uint32_t off, uint32_t val), void *ctx,
				    const struct camisp_dmi *t)
{
	int i;

	wr(ctx, CAMISP_DMI_CFG, CAMISP_DMI_AUTO_INC | t->bank);
	wr(ctx, CAMISP_DMI_ADDR, 0);
	for (i = 0; i < t->n; i += 1 + t->wide) {
		if (t->wide)
			wr(ctx, CAMISP_DMI_DATA_HI, t->words[i + 1]);
		wr(ctx, CAMISP_DMI_DATA_LO, t->words[i]);
	}
	wr(ctx, CAMISP_DMI_CFG, 0);
}
#endif
