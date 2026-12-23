/* Settings of the hardware ISP (IFE of the SDM845) from the engine's own calibration: black, shading, balance, colour matrix, tone.
 * ispgen REGS DMI [name=value...]; w h ow oh rg bg gain k bank mods=bpc+abf+lsc+cc+gamma+tone */
#include "camera-private.h"
#include "calib.h"
#include "bayer.h"
#include "geometry.h"
static float arg(int n, char **a, const char *k, float d) { size_t l = strlen(k); for (int i = 3; i < n; i++) if (!strncmp(a[i], k, l) && a[i][l] == '=') return atof(a[i] + l + 1); return d; }
static guint32 regs[1024][2]; static int nr; static GByteArray *dmi;
static void put(guint32 o, guint32 v) { regs[nr][0] = o; regs[nr++][1] = v; }
static void puts_(const struct camisp_reg *r, int n) { for (int i = 0; i < n; i++) put(r[i].off, r[i].val); }
static void table(const struct camisp_dmi *t) { guint32 h[2] = { t->bank | (t->wide ? 1u << 31 : 0), t->n }; g_byte_array_append(dmi, (guint8 *) h, 8); g_byte_array_append(dmi, (guint8 *) t->words, 4 * t->n); }
#define TRY(x) do { if ((x) < 0) { fprintf(stderr, "does not fit: %s\n", #x); return 1; } } while (0)
#define HEAD 2.f   /* lights kept over display white, times */
static float shown(float l) /* linear light to 0..1 as the viewfinder's table has it */
{
	float L = log2f(l + 1e-4f), p = CLAMP((L + 12) * 10, 0, 159.99f); int n = p; p -= n; float x = exp2f(CAL_TONE[n] + p * (CAL_TONE[n + 1] - CAL_TONE[n]) + .3f * (L + 1)); if (x > .8f) x = .8f + .2f * (1 - expf((.8f - x) * 5)); return powf(CLAMP(x, 0, 1), 1 / 2.2f);
}
int main(int n, char **a)
{
	if (n < 3) return 1; const PppEngine *e = &ppp_imx519_film; const char *mods = ""; for (int i = 3; i < n; i++) if (g_str_has_prefix(a[i], "mods=")) mods = a[i] + 5;
#define ON(s) (strstr(mods, s) != NULL)
	dmi = g_byte_array_new(); const int w = arg(n, a, "w", 2328), h = arg(n, a, "h", 1746), bank = arg(n, a, "bank", 0); const float gain = arg(n, a, "gain", 8), k = arg(n, a, "k", 1.5f); float m[9], wb[3], o[4]; e->color(arg(n, a, "rg", .55f), arg(n, a, "bg", .507f), m, wb); e->black_sites(gain, o);
	const float room = k > HEAD ? 1 : k / HEAD, dg = MAX(k / HEAD, 1), top = dg > 1 ? HEAD : k; /* the tables see light 0..top as 0..1 */ (void) room;
	struct camisp_bayer b = { .bits = 10, .offset = arg(n, a, "offset", 0), .dgain = dg, .wb = { wb[0], wb[1], wb[2] }, .pattern = CAMISP_RGGB, .gain = gain, .noise_a = 4 * e->noise, .noise_b = 16 * (.03 + .0024 * gain * gain), .softness = arg(n, a, "soft", 1), .preserve = 0 };
	for (int i = 0; i < 4; i++) b.black[i] = e->black10 + o[i]; static struct camisp_reg r[64]; struct camisp_dmi t[3]; guint32 lens = CAMISP_LENS_MINIMAL, color = 0;
	TRY(camisp_linearization(&b, bank, r, t)); puts_(r, CAMISP_LIN_REGS); table(t); TRY(camisp_demux(&b, r)); puts_(r, CAMISP_DEMUX_REGS); TRY(camisp_wb(&b, r)); puts_(r, CAMISP_WB_REGS); camisp_demosaic(CAMISP_DEMOSAIC_START, r); puts_(r, CAMISP_DEMOSAIC_REGS);
	if (b.offset) { camisp_bls(&b, r); puts_(r, CAMISP_BLS_REGS); lens |= CAMISP_LENS_BLS; }
	if (ON("bpc")) { camisp_bpc(&b, 8, r); puts_(r, CAMISP_BPC_REGS); lens |= CAMISP_LENS_BPC; }
	if (ON("abf")) { TRY(camisp_abf(&b, w, h, bank, r, t)); puts_(r, CAMISP_ABF_REGS); table(t); lens |= CAMISP_LENS_ABF; }
	if (ON("lsc")) { const float *g[4] = { e->lens_table(0), e->lens_table(1), e->lens_table(1), e->lens_table(2) }; TRY(camisp_lsc(g, 17, 17, w, h, bank, r, t)); puts_(r, CAMISP_LSC_REGS); table(t); table(t + 1); lens |= CAMISP_LENS_LSC; }
	if (ON("cc")) { TRY(camisp_cc((const float (*)[3]) m, NULL, r)); puts_(r, CAMISP_CC_REGS); color |= CAMISP_COLOR_CC; }
	if (ON("tone")) { /* luminance by GTM, which leaves the colours alone, then a plain curve; the first bends for what the second's straight pieces do near black */
		const float g = arg(n, a, "bend", 1.8); static float c[65]; for (int i = 0; i <= 64; i++) c[i] = powf(i / 64.f, 1 / g); const float *cc[3] = { c, c, c }; TRY(camisp_gamma(cc, 65, bank, r, t)); puts_(r, 1); for (int i = 0; i < 3; i++) table(t + i);
		static float o[16385]; for (int i = 0; i <= 16384; i++) { const float d = shown(i / 16384.f * top); int j = 0; while (j < 63 && c[j + 1] < d) j++; o[i] = (j + CLAMP((d - c[j]) / (c[j + 1] - c[j]), 0, 1)) / 64; }
		TRY(camisp_gtm(o, 16385, bank, r, t)); puts_(r, 1); table(t); color |= CAMISP_COLOR_GAMMA | CAMISP_COLOR_GTM; }
	if (ON("gamma")) { static float c[1025]; for (int i = 0; i <= 1024; i++) c[i] = shown(i / 1024.f * top); const float *cc[3] = { c, c, c }; TRY(camisp_gamma(cc, 1025, bank, r, t)); puts_(r, 1); for (int i = 0; i < 3; i++) table(t + i); color |= CAMISP_COLOR_GAMMA; }
	TRY(camisp_cst_bt709_limited(r)); puts_(r, CAMISP_CST_REGS);
	struct ife_geometry g = { .in_w = w, .in_h = h, .rect_w = w, .rect_h = h, .out_w = arg(n, a, "ow", 1920), .out_h = arg(n, a, "oh", 1080), .bits = 8 }; static struct ife_reg q[IFE_GEOMETRY_MAX_REGS]; int c = ife_geometry_fill(&g, q); TRY(c);
	for (int i = 0; i < c; i++) if (q[i].offset < 0x478 || q[i].offset > 0x4ac) /* CAMIF is the driver's */ put(q[i].offset, q[i].value | (q[i].offset == 0x4c ? CAMISP_ZOOM_CST : 0));
	put(0x44, 0); put(0x48, color); put(0x40, lens);
	if (ON("show")) { for (int i = 0; i < 9; i++) fprintf(stderr, "%.4f ", m[i]); fputc(10, stderr); } fprintf(stderr, "wb %.3f %.3f %.3f, digital %.2f, white at %.2f, %d registers, %u bytes of tables\n", wb[0], wb[1], wb[2], dg, top, nr, dmi->len);
	return !g_file_set_contents(a[1], (char *) regs, nr * 8, NULL) || !g_file_set_contents(a[2], (char *) dmi->data, dmi->len, NULL);
}
