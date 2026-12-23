/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Статистика IFE (VFE170, Snapdragon 845): настройка регистров и разбор буферов.
 * Описание, доказательства и список предположений: stats.md.
 *
 * Функции настройки дописывают пары {offset,value} в out[] и возвращают их число
 * или -1 при недопустимых параметрах. Смещения от базы IFE (0xacaf000).
 * Все размеры в пикселях мозаики Bayer. Настройка вступает в силу после
 * reg_update (0x4ac, бит 0).
 */
#ifndef IFE_STATS_H
#define IFE_STATS_H

#include <stddef.h>
#include <stdint.h>

struct ife_reg { uint32_t off, val; };

#define IFE_R(o, v) (out[n].off = (o), out[n].val = (v), n++)

/* ---- включение модулей: 0x44 ------------------------------------------- */
#define IFE_STATS_MODULE_EN	0x44
#define IFE_EN_HDRBE		(1u << 0)
#define IFE_EN_HDRBHIST		(1u << 1)
#define IFE_EN_BF		(1u << 2)
#define IFE_EN_AWB_BG		(1u << 3)
#define IFE_EN_BHIST		(1u << 4)
#define IFE_EN_RS		(1u << 5)
#define IFE_EN_CS		(1u << 6)
#define IFE_EN_IHIST		(1u << 7)
#define IFE_EN_TL_BG		(1u << 8)

/* ---- общий регистр статистики: 0xaac ------------------------------------ */
#define IFE_STATS_CFG		0xaac

/* ColorChannel -> код регистра. Имена GR/GB/G выведены косвенно, см. stats.md */
enum ife_bhist_chan {
	IFE_BHIST_Y = 0, IFE_BHIST_R = 1, IFE_BHIST_GR = 2,
	IFE_BHIST_GB = 3, IFE_BHIST_B = 4,
};

struct ife_stats_cfg {
	uint8_t hdrbe_field;	/* 0 = обычный кадр (не HDR) */
	uint8_t bhist_chan;	/* enum ife_bhist_chan */
	uint8_t bhist_uniform;	/* 1 = равномерные столбцы */
	uint8_t hdrbhist_field;	/* 0..2 */
	uint8_t hdrbhist_green;	/* 0/1: какой зелёный */
	uint8_t rs_en;
	uint8_t rs_shift, cs_shift;	/* из ife_rs_config/ife_cs_config */
	uint8_t ihist_ycc;	/* 0..2 */
	uint8_t ihist_site;	/* 0..3 */
	uint8_t ihist_shift;	/* 0..8 */
};

static inline uint32_t ife_stats_cfg_val(const struct ife_stats_cfg *c)
{
	return (c->hdrbe_field & 3u) |
	       1u << 3 |			/* вендор: 1 по умолчанию */
	       (c->bhist_uniform & 1u) << 4 |
	       1u << 6 |			/* вендор ставит всегда */
	       (c->rs_en & 1u) << 8 |
	       (c->rs_shift & 0xfu) << 9 |
	       (c->cs_shift & 0xfu) << 14 |
	       (c->hdrbhist_field & 3u) << 18 |
	       (c->hdrbhist_green & 1u) << 20 |
	       (c->bhist_chan & 7u) << 21 |
	       (c->ihist_ycc & 3u) << 24 |
	       (c->ihist_site & 3u) << 26 |
	       (c->ihist_shift & 0xfu) << 28;
}

/* ---- шина записи (WM) --------------------------------------------------- */
enum ife_stats_wm {
	IFE_WM_HDRBE = 11, IFE_WM_HDRBHIST = 12, IFE_WM_TL_BG = 13,
	IFE_WM_BF = 14, IFE_WM_AWB_BG = 15, IFE_WM_BHIST = 16,
	IFE_WM_RS = 17, IFE_WM_CS = 18, IFE_WM_IHIST = 19,
};

/* Место под один IFE, как его выделяет вендор (выход двух IFE пополам). */
#define IFE_SZ_HDRBE	0x24000
#define IFE_SZ_HDRBHIST	0xc00
#define IFE_SZ_TL_BG	0x24000
#define IFE_SZ_BF	0x1688
#define IFE_SZ_AWB_BG	0xa8c00
#define IFE_SZ_BHIST	0x4000	/* полезны первые 0x1000 */
#define IFE_SZ_RS	0x8000
#define IFE_SZ_CS	0x30c0
#define IFE_SZ_IHIST	0x800

/* addr: адрес для устройства (IOVA), кратный 16; size: полный размер буфера. */
static inline int ife_stats_wm_config(struct ife_reg *out, int wm,
				      uint32_t addr, uint32_t size)
{
	uint32_t b = 0x2200 + 0x100 * (uint32_t)wm;
	uint32_t stride = (size + 15) & ~15u;
	int n = 0;

	if (wm < IFE_WM_HDRBE || wm > IFE_WM_IHIST || !size || (addr & 15))
		return -1;
	IFE_R(b + 0x5c, 0xf);		/* burst limit */
	IFE_R(b + 0x1c, 0);		/* width: размер задаёт сам модуль */
	IFE_R(b + 0x20, 0);		/* height */
	/* RS и IHIST: PLAIN16_16 (5), остальные: PLAIN64 (0xa) */
	IFE_R(b + 0x24, wm == IFE_WM_RS || wm == IFE_WM_IHIST ? 5 : 0xa);
	IFE_R(b + 0x28, stride);
	IFE_R(b + 0x48, 0);		/* irq subsample period / pattern */
	IFE_R(b + 0x4c, 1);
	IFE_R(b + 0x50, 0);		/* framedrop period / pattern */
	IFE_R(b + 0x54, 1);
	IFE_R(b + 0x14, addr);
	IFE_R(b + 0x58, stride);	/* frame_inc */
	IFE_R(b + 0x08, 3);		/* включить, режим «по кадру» */
	return n;
}

/* ---- сетка BG/BE: AWB BG, HDR BE, Tintless BG ---------------------------- */
enum ife_bg_kind { IFE_BG_HDRBE, IFE_BG_TINTLESS, IFE_BG_AWB };
enum { IFE_CH_R, IFE_CH_B, IFE_CH_GR, IFE_CH_GB };	/* порядок в ячейке */

struct ife_bg_cfg {
	uint32_t x, y, w, h;	/* область */
	uint32_t hnum, vnum;	/* число ячеек */
	uint16_t max[4];	/* IFE_CH_*: пиксели ярче не считаются, 14 бит */
	uint8_t sat_en;		/* ячейка 48 байт вместо 24 */
	/* результат */
	uint32_t cell_w, cell_h;
};

static inline int ife_bg_config(struct ife_reg *out, enum ife_bg_kind k,
				struct ife_bg_cfg *c)
{
	static const uint16_t base[3][3] = {
		{ 0xab8, 0xc0c, 0xc98 }, { 0xbac, 0xc10, 0xcac },
		{ 0xbc8, 0xc14, 0xcb0 },
	};
	/* пределы, под которые вендор выделяет буфер */
	uint32_t hmax = k == IFE_BG_AWB ? 160 : 64;
	uint32_t vmax = k == IFE_BG_AWB ? 90 : 48;
	const uint16_t *b;
	int i, n = 0;

	if ((unsigned)k > IFE_BG_AWB || !c->hnum || !c->vnum ||
	    c->hnum > hmax || c->vnum > vmax || c->x > 0x1fff || c->y > 0x3fff)
		return -1;
	for (i = 0; i < 4; i++)
		if (c->max[i] > 0x3fff)
			return -1;
	c->cell_w = c->w / c->hnum & ~1u;
	c->cell_h = c->h / c->vnum & ~1u;
	if (c->cell_w < 6 || c->cell_w > 390 || c->cell_h < 2 || c->cell_h > 512)
		return -1;
	b = base[k];
	IFE_R(b[0] + 0x00, (c->x & ~1u) | (c->y & ~1u) << 16);
	IFE_R(b[0] + 0x04, (c->hnum - 1) | (c->vnum - 1) << 16);
	IFE_R(b[0] + 0x08, (c->cell_w - 1) | (c->cell_h - 1) << 16);
	IFE_R(b[0] + 0x0c, c->max[IFE_CH_R] | (uint32_t)c->max[IFE_CH_GR] << 16);
	IFE_R(b[0] + 0x10, c->max[IFE_CH_B] | (uint32_t)c->max[IFE_CH_GB] << 16);
	IFE_R(b[0] + 0x14, 0);		/* нижние пороги R, GR */
	IFE_R(b[0] + 0x18, 0);		/* нижние пороги B, GB */
	IFE_R(b[1], 0);			/* режим Y выключен */
	IFE_R(b[2], 0xffff00u | (c->sat_en & 1u));	/* все точки ячейки */
	return n;
}

struct ife_bg_cell {		/* 24 байта, little endian */
	uint32_t sum[4];	/* IFE_CH_* */
	uint16_t cnt[4];	/* сколько пикселей прошло пороги */
};

struct ife_bg_cell_sat {	/* 48 байт */
	struct ife_bg_cell ok;
	struct ife_bg_cell sat;	/* ПРЕДПОЛОЖЕНИЕ: те же поля для отсечённых */
};

_Static_assert(sizeof(struct ife_bg_cell) == 24, "bg cell");
_Static_assert(sizeof(struct ife_bg_cell_sat) == 48, "bg sat cell");

/* Ячейки идут подряд: строка за строкой, без шапки и выравнивания строк. */
static inline const struct ife_bg_cell *
ife_bg_cell_at(const void *buf, const struct ife_bg_cfg *c, uint32_t col,
	       uint32_t row)
{
	size_t sz = c->sat_en ? sizeof(struct ife_bg_cell_sat)
			      : sizeof(struct ife_bg_cell);

	return (const struct ife_bg_cell *)((const uint8_t *)buf +
					    (row * c->hnum + col) * sz);
}

/*
 * Суммы по всей сетке. min_cnt: ячейка с меньшим числом годных пикселей в
 * любом канале пропускается (пересвет). Возвращает число принятых ячеек.
 * Среднее канала: sum[i] / cnt[i], шкала 14 бит.
 */
static inline uint32_t ife_bg_total(const void *buf, const struct ife_bg_cfg *c,
				    uint16_t min_cnt, uint64_t sum[4],
				    uint64_t cnt[4])
{
	uint32_t used = 0, row, col;
	int i;

	for (i = 0; i < 4; i++)
		sum[i] = cnt[i] = 0;
	for (row = 0; row < c->vnum; row++) {
		for (col = 0; col < c->hnum; col++) {
			const struct ife_bg_cell *p =
				ife_bg_cell_at(buf, c, col, row);

			if (p->cnt[0] < min_cnt || p->cnt[1] < min_cnt ||
			    p->cnt[2] < min_cnt || p->cnt[3] < min_cnt)
				continue;
			for (i = 0; i < 4; i++) {
				sum[i] += p->sum[i];
				cnt[i] += p->cnt[i];
			}
			used++;
		}
	}
	return used;
}

/* ---- гистограммы --------------------------------------------------------- */
static inline int ife_hist_region(struct ife_reg *out, uint32_t base,
				  uint32_t x, uint32_t y, uint32_t w, uint32_t h,
				  uint32_t align, uint32_t min_w, uint32_t min_h)
{
	uint32_t hn = w / 2, vn = h / 2;
	int n = 0;

	if (hn < min_w || vn < min_h || hn > 0x1000 || vn > 0x2000 ||
	    x > 0x1fff || y > 0x3fff)
		return -1;
	IFE_R(base, (x & ~(align - 1)) | (y & ~(align - 1)) << 16);
	IFE_R(base + 4, (hn - 1) | (vn - 1) << 16);
	return n;
}

/* BHist: один канал, 1024 столбца u32 (25 бит). */
static inline int ife_bhist_config(struct ife_reg *out, uint32_t x, uint32_t y,
				   uint32_t w, uint32_t h)
{
	return ife_hist_region(out, 0xbe4, x, y, w, h, 2, 2, 1);
}

/* HDRBHist: 256 троек u32 (25 бит): R, G, B. */
static inline int ife_hdrbhist_config(struct ife_reg *out, uint32_t x, uint32_t y,
				      uint32_t w, uint32_t h)
{
	return ife_hist_region(out, 0xad4, x, y, w, h, 4, 4, 2);
}

/* IHist: 4 гистограммы по 256 u16, значения >> *shift. */
static inline int ife_ihist_config(struct ife_reg *out, uint32_t x, uint32_t y,
				   uint32_t w, uint32_t h, uint8_t *shift)
{
	/* вендор считает, что в одном столбце не больше 1/4 точек */
	uint64_t m = (uint64_t)(w / 2) * (h / 2) * 2 / 8;
	int bits = 0;

	for (; m; m >>= 1)
		bits++;
	*shift = bits <= 16 ? 0 : bits - 16 > 8 ? 8 : bits - 16;
	return ife_hist_region(out, 0xc04, x, y, w, h, 1, 2, 1);
}

#define IFE_BHIST_BINS		1024
#define IFE_HDRBHIST_BINS	256
#define IFE_HIST_MASK		0x1ffffffu

static inline uint32_t ife_bhist_bin(const void *buf, uint32_t bin)
{
	return ((const uint32_t *)buf)[bin] & IFE_HIST_MASK;
}

/* ch: 0 = R, 1 = G, 2 = B */
static inline uint32_t ife_hdrbhist_bin(const void *buf, uint32_t bin, int ch)
{
	return ((const uint32_t *)buf)[bin * 3 + (uint32_t)ch] & IFE_HIST_MASK;
}

/* ---- профили строк (RS) и столбцов (CS) ----------------------------------- */
struct ife_prof {
	uint32_t x, y;
	uint32_t hnum, vnum;	/* ячеек в строке буфера, строк в буфере */
	uint32_t cw, ch;	/* размер ячейки в пикселях */
	uint8_t shift;		/* значение = сумма >> shift, в 0xaac */
};

static inline uint8_t ife_prof_shift(uint32_t pixels)
{
	int bits = 0;

	for (; pixels; pixels >>= 1)
		bits++;
	return bits > 4 ? (uint8_t)(bits - 4) : 0;	/* 12 бит вход, 16 выход */
}

/*
 * RS: суммы по строкам. columns 1..16 вертикальных полос, строк не больше 1024.
 * При высоте 3000 получается 1000 отсчётов по 3 строки.
 */
static inline int ife_rs_config(struct ife_reg *out, uint32_t w, uint32_t h,
				uint32_t columns, struct ife_prof *p)
{
	int n = 0;

	if (!columns || columns > 16 || w < columns || w / columns > 0x2000 ||
	    !h || h > 16 * 1024)
		return -1;
	p->x = p->y = 0;
	p->hnum = columns;
	p->cw = w / columns;
	p->ch = (h + 1023) / 1024;
	p->vnum = h / p->ch;
	p->shift = ife_prof_shift(p->cw * p->ch);
	IFE_R(0xbec, p->x | p->y << 16);
	IFE_R(0xbf0, (p->hnum - 1) | (p->vnum - 1) << 16);
	IFE_R(0xbf4, (p->cw - 1) | (p->ch - 1) << 16);
	return n;
}

/* CS: суммы по столбцам. rows 1..4 горизонтальных полос, столбцов до 1560. */
static inline int ife_cs_config(struct ife_reg *out, uint32_t w, uint32_t h,
				uint32_t rows, struct ife_prof *p)
{
	uint32_t last;
	int n = 0;

	if (!rows || rows > 4 || h < rows || h / rows > 0x4000)
		return -1;
	p->x = p->y = 0;
	p->cw = (w + 1559) / 1560;
	if (p->cw < 2)
		p->cw = 2;
	if (p->cw > 4 || w / p->cw < 5)
		return -1;
	/* вендор не допускает остаток 0..3 от деления (hnum - 1) на 8 */
	last = w / p->cw - 1;
	if (last > 4 && last % 8 < 4)
		last -= last % 8 + 1;
	p->hnum = last + 1;
	p->vnum = rows;
	p->ch = h / rows;
	p->shift = ife_prof_shift(p->cw * p->ch);
	IFE_R(0xbf8, p->x | p->y << 16);
	IFE_R(0xbfc, (p->hnum - 1) | (p->vnum - 1) << 16);
	IFE_R(0xc00, (p->cw - 1) | (p->ch - 1) << 16);
	return n;
}

/* Буфер RS и CS одинаков: u16 [vnum][hnum] подряд. */
static inline uint32_t ife_prof_at(const void *buf, const struct ife_prof *p,
				   uint32_t col, uint32_t row)
{
	return ((const uint16_t *)buf)[row * p->hnum + col];
}

/* ---- BF: резкость для автофокуса ------------------------------------------ */
#define IFE_BF_MAX_ROI		180
#define IFE_BF_TABLE_LEN	(IFE_BF_MAX_ROI + 2)
#define IFE_BF_GAMMA_LEN	32

#define IFE_DMI_CFG		0xc24	/* +8 старшее слово, +12 младшее */
#define IFE_DMI_BF_ROI(bank)	(0x40 + ((bank) & 1))	/* 64 бита */
#define IFE_DMI_BF_GAMMA(bank)	(0x42 + ((bank) & 1))	/* 32 бита */

struct ife_bf_iir { float b10, b11, b12, a11, a12, b20, b21, b22, a21, a22; };

struct ife_bf_cfg {
	uint32_t img_w, img_h;
	uint8_t use_y;		/* 0: зелёный канал, 1: яркость по y[] */
	uint8_t green_sel;	/* 0/1: GR или GB */
	uint8_t gamma_en;
	uint8_t roi_bank, gamma_bank;	/* чередовать 0/1 от кадра к кадру */
	uint8_t h_fir_en, h_iir_en, v_iir_en;
	float y[3];		/* R, G, B; каждый < 1, сумма <= 1 */
	int8_t h_fir[13];	/* -32..31 */
	struct ife_bf_iir h_iir, v_iir;
	int8_t h_shift, v_shift;	/* -8..7 */
	uint32_t h_core_thr, v_core_thr;	/* 17 бит */
	uint8_t h_core[17], v_core[17];		/* 5 бит, 16 = единица? */
	uint16_t h_b8c, v_b90;	/* 10 бит, смысл неизвестен, вендор: 16 */
};

/* Значения по умолчанию из вендорского HardcodeSettings*. */
static inline void ife_bf_defaults(struct ife_bf_cfg *c, uint32_t w, uint32_t h)
{
	static const int8_t fir[13] = { -1, -2, -1, 1, 5, 8, 10, 8, 5, 1, -1, -2, -1 };
	static const struct ife_bf_iir hi = {
		0.0923460f, 0, -0.0923460f, 1.7121580f, -0.8153080f,
		0.1129761f, 0, -0.1129761f, 1.8696899f, -0.8987430f,
	};
	static const struct ife_bf_iir vi = {
		0.8948970f, -1.7896729f, 0.8948970f, 1.7786250f, -0.8007810f,
		0.1129761f, 0, -0.1129761f, 1.8696899f, -0.8987430f,
	};
	struct ife_bf_cfg z = { 0 };
	int i;

	*c = z;
	c->img_w = w;
	c->img_h = h;
	c->h_fir_en = c->h_iir_en = c->v_iir_en = 1;
	for (i = 0; i < 13; i++)
		c->h_fir[i] = fir[i];
	c->h_iir = hi;
	c->v_iir = vi;
	c->h_shift = -3;
	c->h_core_thr = c->v_core_thr = 0x10000;
	for (i = 1; i < 17; i++)
		c->h_core[i] = c->v_core[i] = 16;
	c->h_b8c = c->v_b90 = 16;
}

static inline uint32_t ife_sfix(float v, int frac, int bits)
{
	float s = v * (float)(1 << frac);
	int32_t lim = (int32_t)1 << (bits - 1);
	int32_t i = (int32_t)(s < 0 ? s - 0.5f : s + 0.5f);

	if (i > lim - 1)
		i = lim - 1;
	if (i < -lim)
		i = -lim;
	return (uint32_t)i & ((1u << bits) - 1);
}

static inline void ife_bf_iir_pack(const struct ife_bf_iir *f, uint32_t r[5])
{
#define IFE_Q14(v) ife_sfix((v), 14, 16)
	r[0] = IFE_Q14(f->b10) | IFE_Q14(f->b11) << 16;
	r[1] = IFE_Q14(f->b12) | IFE_Q14(f->b22) << 16;	/* именно b22 */
	r[2] = IFE_Q14(f->a11) | IFE_Q14(f->a12) << 16;
	r[3] = IFE_Q14(f->b20) | IFE_Q14(f->b21) << 16;
	r[4] = IFE_Q14(f->a21) | IFE_Q14(f->a22) << 16;
#undef IFE_Q14
}

static inline int ife_bf_core_pack(struct ife_reg *out, uint32_t base,
				   uint32_t thr, const uint8_t g[17])
{
	uint32_t r[4] = { 0 };
	int i, n = 0;

	for (i = 0; i < 17; i++)
		r[i / 5] |= (g[i] & 0x1fu) << (i % 5 * 6);
	IFE_R(base, thr & 0x1ffff);
	for (i = 0; i < 4; i++)
		IFE_R(base + 4 + 4 * (uint32_t)i, r[i]);
	return n;
}

/* Всегда 32 пары. Масштабирование перед фильтром (бит 4) не включается. */
static inline int ife_bf_config(struct ife_reg *out, const struct ife_bf_cfg *c)
{
	uint32_t fir[4] = { 0 }, iir[5], i;
	int n = 0;

	if (c->img_w <= 0x80 || c->img_h <= 0x40 || c->img_w > 0x203f ||
	    c->img_h > 0x401f)
		return -1;
	for (i = 0; i < 13; i++)
		fir[i / 4] |= ((uint32_t)c->h_fir[i] & 0x3f) << (i % 4 * 8);

	IFE_R(0xae4, (c->green_sel & 1u) | (c->gamma_en & 1u) << 1 |
		     (c->gamma_bank & 1u) << 2 | (c->use_y & 1u) << 3 |
		     (c->h_fir_en & 1u) << 8 | (c->h_iir_en & 1u) << 9 |
		     (c->v_iir_en & 1u) << 13 | (c->roi_bank & 1u) << 16);
	IFE_R(0xae8, ife_sfix(c->y[0], 11, 12) | ife_sfix(c->y[1], 11, 12) << 16);
	IFE_R(0xaec, ife_sfix(c->y[2], 11, 12));
	for (i = 0; i < 4; i++)
		IFE_R(0xaf0 + 4 * i, fir[i]);
	ife_bf_iir_pack(&c->h_iir, iir);
	for (i = 0; i < 5; i++)
		IFE_R(0xb00 + 4 * i, iir[i]);
	ife_bf_iir_pack(&c->v_iir, iir);
	for (i = 0; i < 3; i++)
		IFE_R(0xb40 + 4 * i, iir[i]);
	IFE_R(0xc9c, iir[3]);
	IFE_R(0xca0, iir[4]);
	IFE_R(0xca4, 0x40 | 0x20 << 16);	/* рабочее окно фильтров */
	IFE_R(0xca8, (c->img_w - 0x40) | (c->img_h - 0x20) << 16);
	IFE_R(0xb4c, ((uint32_t)c->h_shift & 0xf) | ((uint32_t)c->v_shift & 0xf) << 16);
	n += ife_bf_core_pack(out + n, 0xb50, c->h_core_thr, c->h_core);
	n += ife_bf_core_pack(out + n, 0xb78, c->v_core_thr, c->v_core);
	IFE_R(0xb8c, c->h_b8c & 0x3ffu);
	IFE_R(0xb90, c->v_b90 & 0x3ffu);
	return n;
}

struct ife_bf_roi {
	uint16_t x, y, w, h;	/* чётные, в пикселях */
	uint8_t index;		/* 0..179, вернётся в буфере */
	uint8_t sel;		/* бит 63 записи, вендор по умолчанию 0 */
};

static inline uint64_t ife_bf_roi_entry(const struct ife_bf_roi *r)
{
	return (uint64_t)(r->sel & 1u) << 63 | (uint64_t)r->index << 54 |
	       (uint64_t)(r->x & 0x1fffu) << 41 | (uint64_t)(r->y & 0x3fffu) << 27 |
	       (uint64_t)((r->w - 1u) & 0xfffu) << 14 | ((r->h - 1u) & 0x1fffu);
}

/*
 * Таблица областей для DMI: нулевая запись, области, нулевая запись.
 * roi[] сортируется на месте по концу области (порядок строчной развёртки).
 * Возвращает число 64-битных записей или -1.
 *
 * Порядок слов: через регистры младшее слово пишется в 0xc30, старшее в 0xc2c;
 * для команды CDM DMI_64 слова в памяти надо поменять местами (старшее первым),
 * вендор обходит так ошибку железа.
 *
 * ponytail: ограничения «не более 21 области в строке» и «концы в одной строке
 * дальше 5 пикселей» не проверяются; обычной сетке без перекрытий они не мешают.
 */
static inline int ife_bf_roi_table(uint64_t tbl[IFE_BF_TABLE_LEN],
				   struct ife_bf_roi *roi, int count,
				   uint32_t img_w, uint32_t img_h)
{
	int i, j;

	if (count < 1 || count > IFE_BF_MAX_ROI)
		return -1;
	for (i = 0; i < count; i++) {
		const struct ife_bf_roi *r = &roi[i];

		if (((r->x | r->y | r->w | r->h) & 1) || r->x < 76 || r->y < 36 ||
		    r->w < 6 || r->w > 4096 || r->h < 8 || r->h > 8192 ||
		    r->x + r->w + 12u > img_w || r->y + r->h + 4u > img_h ||
		    r->index >= IFE_BF_MAX_ROI)
			return -1;
	}
	for (i = 1; i < count; i++) {
		struct ife_bf_roi t = roi[i];
		uint32_t key = ((uint32_t)t.y + t.h) << 16 | (uint32_t)(t.x + t.w);

		for (j = i; j > 0 && (((uint32_t)roi[j - 1].y + roi[j - 1].h) << 16 |
				      (uint32_t)(roi[j - 1].x + roi[j - 1].w)) > key; j--)
			roi[j] = roi[j - 1];
		roi[j] = t;
	}
	tbl[0] = 0;
	for (i = 0; i < count; i++)
		tbl[i + 1] = ife_bf_roi_entry(&roi[i]);
	tbl[count + 1] = 0;
	return count + 2;
}

/* Гамма BF: 32 точки по 14 бит -> слова DMI (точка | наклон << 14). */
static inline void ife_bf_gamma_table(uint32_t lut[IFE_BF_GAMMA_LEN],
				      const uint16_t pt[IFE_BF_GAMMA_LEN])
{
	int i;

	for (i = 0; i < IFE_BF_GAMMA_LEN; i++) {
		int32_t next = i < IFE_BF_GAMMA_LEN - 1 ? pt[i + 1] : 0x4000;
		int32_t d = next - pt[i];

		if (d > 0x1fff)
			d = 0x1fff;
		if (d < -0x2000)
			d = -0x2000;
		lut[i] = pt[i] | ((uint32_t)d & 0x3fff) << 14;
	}
}

struct ife_bf_axis {
	uint64_t acc37;		/* накопитель 37 бит */
	uint64_t acc40;		/* накопитель 40 бит */
	uint32_t num;		/* 23 бита */
};

struct ife_bf_result {
	struct ife_bf_axis h, v;
	uint8_t index, sel;
};

/* Шапка 8 байт, затем 32 байта на область в порядке таблицы областей. */
static inline void ife_bf_parse(const void *buf, int i, struct ife_bf_result *r)
{
	const uint32_t *w = (const uint32_t *)buf + 2 + 8 * i;

	r->h.acc37 = (uint64_t)(w[1] & 0x1f) << 32 | w[0];
	r->h.num = w[1] >> 7 & 0x7fffff;
	r->sel = w[1] >> 31;
	r->h.acc40 = (uint64_t)(w[3] & 0xff) << 32 | w[2];
	r->index = w[3] >> 22 & 0xff;
	r->v.acc37 = (uint64_t)(w[5] & 0x1f) << 32 | w[4];
	r->v.num = w[5] >> 7 & 0x7fffff;
	r->v.acc40 = (uint64_t)(w[7] & 0xff) << 32 | w[6];
}

#undef IFE_R
#endif
