/* Distance as seen by both rear cameras, live: the hardware motion search (LRME, patches/lrme) compares the two pictures, a coloured square for each
 * vector. Red is near, blue is far. depth-live; SELFTEST=n: no window, n maps and their times. */
#include "../src/camera-private.h"
#include "../src/depth.h"
#include "lrme.h"
#include <gtk/gtk.h>
#include <math.h>
#include <sys/ioctl.h>
enum { MW = 320, MH = 240, BW = (MW + 11) / 12, BH = MH / 8, QW = 648, QH = 484, PUSH = 7 /* the search sees 11 px each way: from 17 cm to beyond the farthest */, OW = 480, OH = 640 };
#define STAND .18 /* of the way from far to near: place 175, half a metre */
#define PER 2.76f	/* px a dioptre: 2.69 by the calibration, 2.76 measured */
#define TEN(v) (((v) & 255) << 2 | (v) >> 14)
static PppCamera *cam[2]; static DepthPair pair; static int dev; static volatile gboolean quit_; static gboolean all_, bare, seek; /* seek: each camera looks for its focus. Otherwise the lenses stand: a picture 320 px wide loses .6 px to a dioptre of blur, a moving lens shifts more */ static GtkWidget *view_, *text_, *top_; static GMutex out_lock; static guint8 *ready; static char said[200];
static float now_ms(void) { return g_get_monotonic_time() % 1000000000 / 1e3; }
/* where each point of the small main picture lies in the quarter-size second one, were it far away: depth.c, view() and to_second() */
static float grid[MH][MW][2];
static void lay(int lens0, int lens2)
{
	const DepthPair *p = &pair; const float f0 = p->f[0] * (1 + .000245f * (lens0 - 160)), f2 = p->f[1] * (1 + .000245f * (lens2 - 170)), cx = p->c[0][0] + p->rest[0], cy = p->c[0][1] + p->rest[1], *R = p->r;
	for (int y = 0; y < MH; y++) for (int x = 0; x < MW; x++) {
		const float X = (x + .5f) * DEPTH_W / MW - .5f, Y = (y + .5f) * DEPTH_H / MH - .5f, a = (4 * X + 9.5f - cx) / f0, b = (4 * Y + 5.5f - cy) / f0; float m = a, n = b, r, s;
		for (int i = 0; i < 4; i++) { r = m * m + n * n; s = 1 + r * (p->k[0][0] + r * (p->k[0][1] + r * p->k[0][2])); m = a / s; n = b / s; }
		const float z = R[6] * m + R[7] * n + R[8], c = (R[0] * m + R[1] * n + R[2]) / z, d = (R[3] * m + R[4] * n + R[5]) / z; r = c * c + d * d; s = 1 + r * (p->k[1][0] + r * (p->k[1][1] + r * p->k[1][2]));
		grid[y][x][0] = ((c * s * f2 + p->c[1][0] - .5f) / 2 - .5f) / 2; grid[y][x][1] = ((d * s * f2 + p->c[1][1] - 2.5f) / 2 - .5f) / 2; }
}
/* greens of a few rows for each row that is wanted; the memory of the camera is slow, so by whole rows */
static void shrink(const PppCamera *c, const Buf *b, float *o, int w, int h, int rows)
{
	static guint16 line[5000]; static guint32 sum[MAX(QW, MW)]; const int ew = c->m->eng->w, eh = c->m->eng->h; const float sx = ew / (float) w, sy = eh / (float) h;
	for (int y = 0; y < h; y++) {
		memset(sum, 0, sizeof *sum * w); int n = 0;
		for (int k = 0; k < rows; k++) { const int r = MIN((int) ((y + (k + .5f) / rows) * sy), eh - 2) & ~1; memcpy(line, (const guint16 *) (b->map + (size_t) (c->m->oy + r) * c->stride) + c->m->ox, ew * 2);
			for (int x = 0; x < w; x++) { const int from = (int) (x * sx) | 1, m = MAX((int) sx / 2, 1); guint32 t = 0; for (int i = 0; i < m; i++) t += TEN(line[from + 2 * i]); sum[x] += t; } }
		n = rows * MAX((int) sx / 2, 1); for (int x = 0; x < w; x++) o[y * w + x] = MAX(sum[x] / (float) n - 64, 0); }
}
/* what is left when the light and the contrast around are taken out; sums over 25x25 */
static void flat(const float *s, guint8 *o)
{
	enum { N = 12 }; static float l[MH][MW]; static double a[MH + 1][MW + 1], q[MH + 1][MW + 1];
	for (int y = 0; y < MH; y++) { double u = 0, v = 0; for (int x = 0; x < MW; x++) { const float t = l[y][x] = logf(s[y * MW + x] + 5); u += t; v += t * t; a[y + 1][x + 1] = a[y][x + 1] + u; q[y + 1][x + 1] = q[y][x + 1] + v; } }
	for (int y = 0; y < MH; y++) for (int x = 0; x < MW; x++) { const int y0 = MAX(y - N, 0), y1 = MIN(y + N + 1, MH), x0 = MAX(x - N, 0), x1 = MIN(x + N + 1, MW); const float n = (y1 - y0) * (x1 - x0);
#define SUM(a) (a[y1][x1] - a[y0][x1] - a[y1][x0] + a[y0][x0])
		const float m = SUM(a) / n, d = sqrtf(MAX(SUM(q) / n - m * m, 0) + .0004f); o[y * MW + x] = CLAMP(128.5f + 45 * (l[y][x] - m) / d, 0, 255); }
}
static void colour(float t, float *o)
{
	static const float C[7][3] = { { 40, 20, 90 }, { 30, 90, 200 }, { 30, 180, 190 }, { 120, 205, 90 }, { 250, 205, 60 }, { 245, 110, 40 }, { 200, 20, 40 } }; t = CLAMP(t, 0, 1) * 6; const int i = MIN((int) t, 5); t -= i; for (int k = 0; k < 3; k++) o[k] = C[i][k] * (1 - t) + C[i + 1][k] * t;
}
static gboolean show(gpointer d)
{
	g_mutex_lock(&out_lock); guint8 *p = ready; ready = NULL; g_autofree char *t = g_strdup(said); g_mutex_unlock(&out_lock); if (!p) return G_SOURCE_REMOVE;
	g_autoptr(GBytes) b = g_bytes_new_take(p, OW * OH * 3); g_autoptr(GdkTexture) x = gdk_memory_texture_new(OW, OH, GDK_MEMORY_R8G8B8, b, OW * 3); if (view_) { gtk_picture_set_paintable(GTK_PICTURE(view_), GDK_PAINTABLE(x)); gtk_label_set_text(GTK_LABEL(text_), t); } return G_SOURCE_REMOVE;
}
static void fail(const char *t) { g_message("%s", t); g_mutex_lock(&out_lock); g_strlcpy(said, t, sizeof said); g_free(ready); ready = g_malloc0(OW * OH * 3); g_mutex_unlock(&out_lock); g_idle_add(show, NULL); }
static int by(const void *a, const void *b) { return *(const float *) a > *(const float *) b ? 1 : -1; }
static gpointer work(gpointer data)
{
	const int test = g_getenv("SELFTEST") ? atoi(g_getenv("SELFTEST")) : 0; GError *e = NULL; static float s0[MW * MH], s2[QW * QH], r[MW * MH]; static guint8 t8[MW * MH], r8[MW * MH], res[LRME_RES_MAX]; static struct lrme_run run; float up = 0, far_ = 0, took = 0, ms[5] = { 0 }; int l0 = -99, l2 = -99, maps = 0; guint was = 0; gboolean known = FALSE;
	if (dev < 0) { fail("Блок LRME не загружен: после перезагрузки телефона его надо включить заново"); return NULL; }
	for (int i = 0; i < 2 && !quit_; i++) if (!(cam[i] = ppp_camera_new(2 * i, FALSE, &e))) { g_autofree char *t = g_strdup_printf("Камера %s не открылась: %s", i ? "вторая" : "основная", e->message); fail(t); goto end; }
	gboolean led = seek = g_getenv("SEEK") != NULL;
	while (!quit_) {
		if (led == seek) { led = !seek; for (int i = 0; i < 2; i++) ppp_camera_set_manual(cam[i], 0, 0, 0, 0, led ? STAND : -1); maps = 0; }
		if (cam[0]->seq == was || cam[0]->nheld < 1 || cam[1]->nheld < 1) { g_usleep(2000); continue; }
		const float t0 = now_ms(); double at[2]; int lens[2]; was = cam[0]->seq;
		for (int i = 0; i < 2; i++) { PppCamera *c = cam[i]; g_mutex_lock(&c->lock); const Buf *b = &c->b[c->held[c->nheld - 1]]; if (i) shrink(c, b, s2, QW, QH, 1); else shrink(c, b, s0, MW, MH, 3); at[i] = c->last / 1e3; lens[i] = b->focus; g_mutex_unlock(&c->lock); }
		const float t1 = now_ms(); if (abs(lens[0] - l0) > 6 || abs(lens[1] - l2) > 6) lay(l0 = lens[0], l2 = lens[1]);
		for (int y = 0; y < MH; y++) for (int x = 0; x < MW; x++) { const float *g = grid[y][CLAMP(x + PUSH, 0, MW - 1)], u = CLAMP(g[0], 0, QW - 1.01f), v = CLAMP(g[1] + up, 0, QH - 1.01f); const int i = u, j = v; const float a = u - i, b = v - j, *q = s2 + j * QW + i; r[y * MW + x] = (1 - b) * ((1 - a) * q[0] + a * q[1]) + b * ((1 - a) * q[QW] + a * q[QW + 1]); }
		flat(s0, t8); flat(r, r8); const float t2 = now_ms();
		run.tar = (gsize) t8; run.ref = (gsize) r8; run.res = (gsize) res; run.width = MW; run.height = MH; run.res_size = BW * BH * 6; run.record_size = 6; run.result = 0; if (ioctl(dev, LRME_IOC_RUN, &run) || run.result) { fail("Блок LRME не ответил"); break; }
		const float t3 = now_ms(); const gint16 *v = (const gint16 *) res; float d[BW * BH], good[BW * BH], ys[BW * BH]; gboolean ok[BW * BH]; int n = 0;
		for (int i = 0; i < BW * BH; i++, v += 3) { const int bx = i % BW, by_ = i / BW; d[i] = (v[0] / 16.f + PUSH) / PER; ok[i] = v[2] > 1 && abs(v[1]) < 48 && bx && by_ && bx < BW - 1 && by_ < BH - 1; if (ok[i]) { ys[n] = v[1] / 16.f; good[n++] = d[i]; } }
		if (n > 20) { qsort(good, n, 4, by); qsort(ys, n, 4, by); up = CLAMP(up + .4f * ys[n / 2] * QH / MH, -20, 20); const float f = good[n / 20]; far_ = known ? far_ + .1f * (f - far_) : f; known = TRUE; } /* the stabiliser moves the main picture: up and down is taken back, sideways is not to be told from distance, so the farthest thing in view is the blue end */
		guint8 *o = g_malloc(OW * OH * 3); static float bright = 100; float light[64]; for (int i = 0; i < 64; i++) light[i] = s0[(i / 8 * 28 + 20) * MW + i % 8 * 38 + 20]; qsort(light, 64, 4, by); bright += .2f * (light[58] - bright); float tint[BW * BH][3]; for (int i = 0; i < BW * BH; i++) colour((d[i] - far_) / 4.2f, tint[i]);
		for (int y = 0; y < OH; y++) for (int x = 0; x < OW; x++) { /* the sensor lies on its side */ const int sx = y / 2, sy = MH - 1 - x / 2, i = sy / 8 * BW + sx / 12; const float g = bare ? 40 : 255 * sqrtf(MIN(s0[sy * MW + sx] / MAX(bright * 1.2f, 1), 1)); guint8 *p = o + (y * OW + x) * 3; if (all_ || ok[i]) for (int k = 0; k < 3; k++) p[k] = bare ? tint[i][k] : tint[i][k] * (.3f + .7f * g / 255); else p[0] = p[1] = p[2] = g * .6f; }
		const float t4 = now_ms(), now[5] = { t1 - t0, t2 - t1, t3 - t2, t4 - t3, t4 - t0 }; for (int k = 0; k < 5; k++) ms[k] += (maps ? .1f : 1) * (now[k] - ms[k]); static float last; if (maps) took += (maps > 1 ? .1f : 1) * (t0 - last - took); last = t0; maps++;
		g_mutex_lock(&out_lock); g_free(ready); ready = o; g_snprintf(said, sizeof said, "%.0f карт в секунду · карта за %.0f мс\nкадры %.0f · выпрямить %.0f · LRME %.0f (сам блок %.1f)\nуверен в %d %% · между кадрами %.0f мс", took > 0 ? 1000 / took : 0, ms[4], ms[0], ms[1], ms[2], run.us / 1e3, 100 * n / (BW * BH), fabs(at[1] - at[0])); if (maps % (test ? 15 : 40) == 0) g_print("%s ", seek ? "seek" : "stand"), g_print("%d: %s | far %.2f up %.1f lens %d %d mean %.0f\n", maps, said, far_, up, l0, l2, bright); g_mutex_unlock(&out_lock);
		if (test) { if (maps >= test) { FILE *f = fopen("/home/toxblh/depth-live.rgb", "wb"); if (f) { fwrite(o, 1, OW * OH * 3, f); fclose(f); } break; } } else g_idle_add(show, NULL);
	}
end:	for (int i = 0; i < 2; i++) if (cam[i]) ppp_camera_free(cam[i]); return NULL;
}
static void on_all(GtkToggleButton *b, gpointer d) { all_ = gtk_toggle_button_get_active(b); }
static void on_bare(GtkToggleButton *b, gpointer d) { bare = gtk_toggle_button_get_active(b); }
static void on_seek(GtkToggleButton *b, gpointer d) { seek = gtk_toggle_button_get_active(b); }
static void on_hidden(GObject *o, GParamSpec *p, gpointer app) { gboolean s = FALSE; g_object_get(o, "suspended", &s, NULL); if (s) g_application_quit(app); }
static GThread *worker;
static void start(GtkApplication *app, gpointer d)
{
	if (top_) { gtk_window_present(GTK_WINDOW(top_)); return; }
	top_ = gtk_application_window_new(app); gtk_window_set_title(GTK_WINDOW(top_), "Глубина"); gtk_window_set_default_size(GTK_WINDOW(top_), 360, 700); GtkWidget *b = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6), *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
	view_ = gtk_picture_new(); gtk_widget_set_vexpand(view_, TRUE); gtk_widget_set_hexpand(view_, TRUE); text_ = gtk_label_new("Включаю обе камеры…"); gtk_label_set_justify(GTK_LABEL(text_), GTK_JUSTIFY_CENTER); gtk_label_set_wrap(GTK_LABEL(text_), TRUE);
	GtkWidget *x = gtk_toggle_button_new_with_label("Все"), *y = gtk_toggle_button_new_with_label("Без фото"); g_signal_connect(x, "toggled", G_CALLBACK(on_all), NULL); g_signal_connect(y, "toggled", G_CALLBACK(on_bare), NULL); gtk_box_set_homogeneous(GTK_BOX(row), TRUE); gtk_box_append(GTK_BOX(row), x); gtk_box_append(GTK_BOX(row), y); GtkWidget *z = gtk_toggle_button_new_with_label("Автофокус"); g_signal_connect(z, "toggled", G_CALLBACK(on_seek), NULL); gtk_box_append(GTK_BOX(row), z);
	gtk_widget_set_margin_start(row, 12); gtk_widget_set_margin_end(row, 12); gtk_widget_set_margin_bottom(row, 12); gtk_box_append(GTK_BOX(b), view_); gtk_box_append(GTK_BOX(b), text_); gtk_box_append(GTK_BOX(b), row); gtk_window_set_child(GTK_WINDOW(top_), b);
	GSimpleAction *q = g_simple_action_new("quit", NULL); g_signal_connect_swapped(q, "activate", G_CALLBACK(g_application_quit), app); g_action_map_add_action(G_ACTION_MAP(app), G_ACTION(q));
	gtk_window_present(GTK_WINDOW(top_)); g_signal_connect(top_, "notify::suspended", G_CALLBACK(on_hidden), app); worker = g_thread_new("depth", work, NULL);
}
int main(int argc, char **argv)
{
	g_autofree char *f = g_build_filename(g_get_user_data_dir(), "camera-ppp", "pair", NULL); if (depth_load(&pair, f)) { g_printerr("no calibration: %s\n", f); return 1; } dev = open("/dev/lrme", O_RDWR | O_CLOEXEC);
	if (g_getenv("SELFTEST")) { work(NULL); return 0; }
	g_autoptr(GtkApplication) app = gtk_application_new("ru.toxblh.DepthLive", G_APPLICATION_DEFAULT_FLAGS); g_signal_connect(app, "activate", G_CALLBACK(start), NULL); const int r = g_application_run(G_APPLICATION(app), argc, argv); view_ = NULL; quit_ = TRUE; if (worker) g_thread_join(worker); return r;
}
