// SPDX-License-Identifier: GPL-2.0
/*
 * Tries the hardware JPEG encoder (qcom-jpeg-enc, V4L2) and judges what it made.
 *   gen bars|detail W H out.nv12      a test picture
 *   enc in.nv12 W H Q out.jpg [N]     by the hardware, N times; 0: only power, reset and stop
 *   soft in.nv12 W H Q out.jpg        by libjpeg: the time of the processor, and a file that must pass the check
 *   check in.nv12 W H Q file.jpg      PSNR against the input, beside libjpeg with the same tables; exit 0: good
 */
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <jpeglib.h>
#include <linux/videodev2.h>

#define DIE(...) do { fprintf(stderr, __VA_ARGS__); fputc('\n', stderr); exit(2); } while (0)
#define UP16(x) (((x) + 15) & ~15)

static double ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }
static uint8_t clip(double v) { return v < 0 ? 0 : v > 255 ? 255 : v + .5; }

static uint8_t *load(const char *name, size_t want, size_t *size)
{
	FILE *f = fopen(name, "rb");
	long n;

	if (!f || fseek(f, 0, SEEK_END) || (n = ftell(f)) <= 0) DIE("%s: %s", name, strerror(errno));
	if (want && (size_t)n != want) DIE("%s: %ld bytes, not %zu", name, n, want);
	uint8_t *p = malloc(n);
	rewind(f);
	if (!p || fread(p, 1, n, f) != (size_t)n) DIE("%s: read", name);
	fclose(f);
	if (size) *size = n;
	return p;
}

static void store(const char *name, const void *p, size_t n)
{
	FILE *f = fopen(name, "wb");

	if (!f || fwrite(p, 1, n, f) != n || fclose(f)) DIE("%s: %s", name, strerror(errno));
}

/* ---------------------------------------------------------------- pictures */

static void gen(const char *kind, int w, int h, const char *out)
{
	static const uint8_t bar[8][3] = { { 235, 128, 128 }, { 210, 16, 146 }, { 170, 166, 16 }, { 145, 54, 34 },
					   { 106, 202, 222 }, { 81, 90, 240 }, { 41, 240, 110 }, { 16, 128, 128 } };
	size_t n = (size_t)w * h;
	uint8_t *p = malloc(n * 3 / 2), *c = p + n;
	uint32_t r = 1;
	const int bars = !strcmp(kind, "bars");

	if (!p || (!bars && strcmp(kind, "detail"))) DIE("bars or detail");
	for (int y = 0; y < h; y++)
		for (int x = 0; x < w; x++) {
			const double u = (double)x / w, v = (double)y / h;
			double l;

			if (bars)
				l = v < .75 ? bar[x * 8 / w][0] : 255 * u;	/* and a ramp below */
			else if (u < .5 && v < .5)				/* rings, finer outwards */
				l = 128 + 100 * cos(((x - w / 4.) * (x - w / 4.) + (y - h / 4.) * (y - h / 4.)) * 3 / w);
			else if (v < .5)					/* marks with hard edges, like print */
				l = ((x / 3 * 7 ^ y / 5 * 13) * 2654435761u >> 28) < 6 ? 30 : 220;
			else {							/* a soft picture with grain */
				r = r * 1664525 + 1013904223;
				l = 128 + 70 * sin(u * 23 + 3 * sin(v * 17)) + ((int)(r >> 24) - 128) * (u < .5 ? .05 : .25);
			}
			p[(size_t)y * w + x] = clip(l);
		}
	for (int y = 0; y < h / 2; y++)
		for (int x = 0; x < w / 2; x++, c += 2) {
			const double u = 2. * x / w, v = 2. * y / h;

			c[0] = bars ? (v < .75 ? bar[x * 16 / w][1] : 128) : clip(128 + 60 * sin(u * 31 + v * 7));
			c[1] = bars ? (v < .75 ? bar[x * 16 / w][2] : 128) : clip(128 + 60 * cos(v * 41 - u * 5));
		}
	store(out, p, n * 3 / 2);
}

/* ---------------------------------------------------------------- hardware */

static void xioctl(int fd, unsigned long rq, void *arg, const char *what)
{
	int r;

	while ((r = ioctl(fd, rq, arg)) < 0 && errno == EINTR) ;
	if (r < 0) DIE("%s: %s", what, strerror(errno));
}

static int find(void)
{
	for (int i = 0; i < 64; i++) {
		char name[32];
		struct v4l2_capability c = { 0 };

		snprintf(name, sizeof name, "/dev/video%d", i);
		int fd = open(name, O_RDWR | O_NONBLOCK | O_CLOEXEC);
		if (fd < 0) continue;
		if (!ioctl(fd, VIDIOC_QUERYCAP, &c) && !strcmp((char *)c.driver, "qcom-jpeg-enc")) { printf("%s\n", name); return fd; }
		close(fd);
	}
	DIE("no qcom-jpeg-enc among /dev/video*");
}

static void plane_in(uint8_t *d, const uint8_t *s, int w, int h, int stride, size_t size)
{
	/* the block reads whole rows of blocks: the last line is repeated below the picture */
	for (size_t y = 0; (y + 1) * stride <= size; y++) memcpy(d + y * stride, s + (y < (size_t)h ? y : (size_t)h - 1) * w, w);
}

static void enc(const char *in, int w, int h, int q, const char *out, int times)
{
	const uint8_t *src = load(in, (size_t)w * h * 3 / 2, NULL);
	const int fd = find(), OUT = V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE, CAP = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
	struct v4l2_format f = { .type = OUT }, g = { .type = CAP };
	struct v4l2_control ctl = { V4L2_CID_JPEG_COMPRESSION_QUALITY, q };
	uint8_t *m[2][2] = { { 0 } };
	size_t used = 0;
	double t, sum = 0, best = 1e9;

	f.fmt.pix_mp.width = w; f.fmt.pix_mp.height = h; f.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_NV12M; f.fmt.pix_mp.num_planes = 2;
	xioctl(fd, VIDIOC_S_FMT, &f, "S_FMT in");
	if ((int)f.fmt.pix_mp.width != w || (int)f.fmt.pix_mp.height != h || f.fmt.pix_mp.num_planes != 2)
		DIE("the driver takes %ux%u, not %dx%d: the width must divide by 16", f.fmt.pix_mp.width, f.fmt.pix_mp.height, w, h);
	g.fmt.pix_mp.width = w; g.fmt.pix_mp.height = h; g.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_JPEG; g.fmt.pix_mp.num_planes = 1;
	xioctl(fd, VIDIOC_S_FMT, &g, "S_FMT out");
	xioctl(fd, VIDIOC_S_CTRL, &ctl, "quality");

	for (int k = 0; k < 2; k++) {
		struct v4l2_plane pl[2] = { { 0 } };
		struct v4l2_requestbuffers rb = { .count = 1, .type = k ? CAP : OUT, .memory = V4L2_MEMORY_MMAP };
		struct v4l2_buffer b = { .type = rb.type, .memory = V4L2_MEMORY_MMAP, .length = 2 - k, .m.planes = pl };

		xioctl(fd, VIDIOC_REQBUFS, &rb, "REQBUFS");
		xioctl(fd, VIDIOC_QUERYBUF, &b, "QUERYBUF");
		for (int i = 0; i < 2 - k; i++) {
			m[k][i] = mmap(NULL, pl[i].length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, pl[i].m.mem_offset);
			if (m[k][i] == MAP_FAILED) DIE("mmap: %s", strerror(errno));
		}
	}
	t = ms();
	for (int i = 0; i < 2; i++)
		plane_in(m[0][i], src + (i ? (size_t)w * h : 0), w, i ? h / 2 : h, f.fmt.pix_mp.plane_fmt[i].bytesperline, f.fmt.pix_mp.plane_fmt[i].sizeimage);
	printf("copy in %.1f ms\n", ms() - t);
	xioctl(fd, VIDIOC_STREAMON, (void *)&OUT, "STREAMON in");
	xioctl(fd, VIDIOC_STREAMON, (void *)&CAP, "STREAMON out");

	if (!times) {	/* the input alone starts no job, but the driver powers the block, resets it, and stops it again */
		struct v4l2_plane pl[2] = { { .bytesused = f.fmt.pix_mp.plane_fmt[0].sizeimage }, { .bytesused = f.fmt.pix_mp.plane_fmt[1].sizeimage } };
		struct v4l2_buffer b = { .type = OUT, .memory = V4L2_MEMORY_MMAP, .field = V4L2_FIELD_NONE, .length = 2, .m.planes = pl };

		t = ms(); xioctl(fd, VIDIOC_QBUF, &b, "QBUF in (power, reset)"); printf("power and reset: %.2f ms\n", ms() - t);
		t = ms(); xioctl(fd, VIDIOC_STREAMOFF, (void *)&OUT, "STREAMOFF in"); printf("stop and power off: %.2f ms\n", ms() - t);
		close(fd); return;
	}
	for (int n = 0; n < times; n++) {
		uint32_t bad = 0;

		t = ms();
		for (int k = 0; k < 2; k++) {
			struct v4l2_plane pl[2] = { { 0 } };
			struct v4l2_buffer b = { .type = k ? CAP : OUT, .memory = V4L2_MEMORY_MMAP, .field = V4L2_FIELD_NONE, .length = 2 - k, .m.planes = pl };

			for (int i = 0; !k && i < 2; i++) pl[i].bytesused = f.fmt.pix_mp.plane_fmt[i].sizeimage;
			xioctl(fd, VIDIOC_QBUF, &b, k ? "QBUF out" : "QBUF in (power, reset)");
		}
		for (int k = 1; k >= 0; k--) {
			struct v4l2_plane pl[2] = { { 0 } };
			struct v4l2_buffer b = { .type = k ? CAP : OUT, .memory = V4L2_MEMORY_MMAP, .length = 2 - k, .m.planes = pl };
			struct pollfd p = { fd, k ? POLLIN : POLLOUT, 0 };

			if (poll(&p, 1, 4000) != 1) DIE("no answer in 4 s: see dmesg");
			xioctl(fd, VIDIOC_DQBUF, &b, "DQBUF");
			if (k) used = pl[0].bytesused;
			bad |= b.flags & V4L2_BUF_FLAG_ERROR;
		}
		t = ms() - t;
		if (bad || !used) DIE("picture %d: the encoder reports an error after %.1f ms: see dmesg", n, t);
		if (!n) printf("first, with power and reset: %.2f ms, %zu bytes\n", t, used);
		else { sum += t; if (t < best) best = t; }
	}
	if (times > 1) printf("next %d: %.2f ms on average, best %.2f, %.0f Mpixel/s\n", times - 1, sum / (times - 1), best, (double)w * h / 1e3 / best);
	store(out, m[1][0], used);
	xioctl(fd, VIDIOC_STREAMOFF, (void *)&OUT, "STREAMOFF in");
	xioctl(fd, VIDIOC_STREAMOFF, (void *)&CAP, "STREAMOFF out");
	close(fd);
}

/* ---------------------------------------------------------------- libjpeg on planes, without any change of colour */

typedef struct { uint8_t *p[3]; int s[3]; } Planes;	/* padded to whole blocks */

static Planes planes(int w, int h)
{
	Planes a = { { 0 }, { UP16(w), UP16(w) / 2, UP16(w) / 2 } };

	for (int i = 0; i < 3; i++) if (!(a.p[i] = calloc(a.s[i], UP16(h) >> !!i))) DIE("memory");
	return a;
}

static Planes split(const uint8_t *nv, int w, int h)
{
	Planes a = planes(w, h);

	for (int y = 0; y < UP16(h); y++)
		for (int x = 0; x < a.s[0]; x++) a.p[0][y * a.s[0] + x] = nv[(size_t)(y < h ? y : h - 1) * w + (x < w ? x : w - 1)];
	for (int y = 0; y < UP16(h) / 2; y++)
		for (int x = 0; x < a.s[1]; x++)
			for (int i = 0; i < 2; i++) a.p[1 + i][y * a.s[1] + x] = nv[(size_t)w * h + (size_t)(y < h / 2 ? y : h / 2 - 1) * w + (x < w / 2 ? x : w / 2 - 1) * 2 + i];
	return a;
}

static void rows16(const Planes *a, int y, JSAMPROW (*r)[16], JSAMPARRAY *arr)
{
	for (int i = 0; i < 3; i++) { arr[i] = r[i]; for (int k = 0; k < (i ? 8 : 16); k++) r[i][k] = a->p[i] + (size_t)((i ? y / 2 : y) + k) * a->s[i]; }
}

/* tables: of another file, or NULL for those of the quality */
static uint8_t *soft(const Planes *a, int w, int h, int q, JQUANT_TBL *const *tables, unsigned long *size, double *took)
{
	struct jpeg_compress_struct c; struct jpeg_error_mgr e; uint8_t *out = NULL; JSAMPROW r[3][16]; JSAMPARRAY arr[3];
	const double t = ms();

	*size = 0; c.err = jpeg_std_error(&e); jpeg_create_compress(&c); jpeg_mem_dest(&c, &out, size);
	c.image_width = w; c.image_height = h; c.input_components = 3; c.in_color_space = JCS_YCbCr;
	jpeg_set_defaults(&c); jpeg_set_quality(&c, q, TRUE); c.raw_data_in = TRUE;
	for (int i = 0; tables && i < 2; i++) if (tables[i]) memcpy(c.quant_tbl_ptrs[i]->quantval, tables[i]->quantval, sizeof tables[i]->quantval);
	jpeg_start_compress(&c, TRUE);
	while (c.next_scanline < c.image_height) { rows16(a, c.next_scanline, r, arr); jpeg_write_raw_data(&c, arr, 16); }
	jpeg_finish_compress(&c); jpeg_destroy_compress(&c);
	*took = ms() - t;
	return out;
}

/* returns the number of warnings about broken data */
static long decode(const uint8_t *j, size_t n, int w, int h, Planes *a, JQUANT_TBL *tables)
{
	struct jpeg_decompress_struct d; struct jpeg_error_mgr e; JSAMPROW r[3][16]; JSAMPARRAY arr[3]; long bad;

	d.err = jpeg_std_error(&e); jpeg_create_decompress(&d); jpeg_mem_src(&d, j, n);
	if (jpeg_read_header(&d, TRUE) != JPEG_HEADER_OK) DIE("header");
	if ((int)d.image_width != w || (int)d.image_height != h || d.num_components != 3) DIE("the file is %ux%u, %d components", d.image_width, d.image_height, d.num_components);
	if (d.comp_info[0].h_samp_factor != 2 || d.comp_info[0].v_samp_factor != 2) DIE("not 4:2:0");
	for (int i = 0; i < 2; i++) { if (!d.quant_tbl_ptrs[i]) DIE("table %d is missing", i); tables[i] = *d.quant_tbl_ptrs[i]; }
	d.raw_data_out = TRUE; d.do_fancy_upsampling = FALSE; d.dct_method = JDCT_ISLOW; jpeg_start_decompress(&d);
	*a = planes(w, h);
	while (d.output_scanline < d.output_height) { rows16(a, d.output_scanline, r, arr); jpeg_read_raw_data(&d, arr, 16); }
	jpeg_finish_decompress(&d); bad = e.num_warnings; jpeg_destroy_decompress(&d);
	return bad;
}

static double psnr(const uint8_t *a, const uint8_t *b, int stride, int w, int h)
{
	double s = 0;

	for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) { const double d = a[(size_t)y * stride + x] - b[(size_t)y * stride + x]; s += d * d; }
	return s ? 10 * log10(255. * 255 * w * h / s) : 99;
}

static int check(const char *in, int w, int h, int q, const char *file)
{
	size_t n; unsigned long rn; double took, hw[3], sw[3];
	const uint8_t *nv = load(in, (size_t)w * h * 3 / 2, NULL), *j = load(file, 0, &n);
	JQUANT_TBL t[2], t2[2]; JQUANT_TBL *const tp[2] = { &t[0], &t[1] };
	Planes a = split(nv, w, h), b, c;
	struct jpeg_compress_struct std; struct jpeg_error_mgr e;
	int diff = 0, most = 0, ok = 1;
	const long warn = decode(j, n, w, h, &b, t);

	std.err = jpeg_std_error(&e); jpeg_create_compress(&std); std.input_components = 3; std.in_color_space = JCS_YCbCr; jpeg_set_defaults(&std); jpeg_set_quality(&std, q, TRUE);
	for (int i = 0; i < 2; i++) for (int k = 0; k < 64; k++) { const int d = abs(t[i].quantval[k] - std.quant_tbl_ptrs[i]->quantval[k]); diff += d > 0; if (d > most) most = d; }
	jpeg_destroy_compress(&std);
	const uint8_t *ref = soft(&a, w, h, q, tp, &rn, &took);
	decode(ref, rn, w, h, &c, t2);
	for (int i = 0; i < 3; i++) { hw[i] = psnr(a.p[i], b.p[i], a.s[i], i ? w / 2 : w, i ? h / 2 : h); sw[i] = psnr(a.p[i], c.p[i], a.s[i], i ? w / 2 : w, i ? h / 2 : h); }

	printf("data: %ld warnings of the decoder%s\n", warn, warn ? "  BAD: broken stream" : ""); ok &= !warn;
	printf("tables: %d of 128 numbers differ from libjpeg at quality %d, by %d at most%s\n", diff, q, most, most > 1 ? "  BAD" : ""); ok &= most <= 1;
	printf("size: %zu bytes, libjpeg with the same tables %lu (%.2f)\n", n, rn, (double)n / rn);
	if (n > rn * 1.2 || n < rn * .8) { puts("  BAD: size far from libjpeg"); ok = 0; }
	printf("PSNR Y %.2f Cb %.2f Cr %.2f; libjpeg %.2f %.2f %.2f\n", hw[0], hw[1], hw[2], sw[0], sw[1], sw[2]);
	/* above 50 dB only the rounding differs */
	for (int i = 0; i < 3; i++) if (hw[i] < sw[i] - 1.5 && hw[i] < 50) {	 printf("  BAD: %s is %.1f dB below libjpeg\n", (const char *[]){ "Y", "Cb", "Cr" }[i], sw[i] - hw[i]); ok = 0; }
	if (!ok) {
		const double x = psnr(a.p[1], b.p[2], a.s[1], w / 2, h / 2);

		if (x > hw[1] + 6) printf("  Cb and Cr are swapped (%.1f dB the other way)\n", x);
		for (int m = 0; m < (UP16(w) / 16) * (UP16(h) / 16); m++) {
			const int mx = m % (UP16(w) / 16) * 16, my = m / (UP16(w) / 16) * 16; int s = 0;

			for (int y = my; y < my + 16; y++) for (int k = mx; k < mx + 16; k++) s += abs(a.p[0][(size_t)y * a.s[0] + k] - b.p[0][(size_t)y * a.s[0] + k]);
			if (s > 24 * 256) { printf("  the first wrong block: %d,%d\n", mx, my); break; }
		}
	}
	puts(ok ? "GOOD" : "BAD");
	return !ok;
}

int main(int n, char **a)
{
	setvbuf(stdout, NULL, _IOLBF, 0);
	if (n < 6) DIE("gen bars|detail W H out.nv12 | enc in.nv12 W H Q out.jpg [N] | soft in.nv12 W H Q out.jpg | check in.nv12 W H Q file.jpg");
	const int w = atoi(a[3]), h = atoi(a[4]);

	if (w < 16 || h < 16 || w > 8192 || h > 8192 || w & 1 || h & 1) DIE("size");
	if (!strcmp(a[1], "gen")) { gen(a[2], w, h, a[5]); return 0; }
	if (n < 7) DIE("too few arguments");
	const int q = atoi(a[5]);
	if (q < 1 || q > 100) DIE("quality 1..100");
	if (!strcmp(a[1], "enc")) { const int t = n > 7 ? atoi(a[7]) : 1; enc(a[2], w, h, q, a[6], t >= 0 ? t : 1); return 0; }
	if (!strcmp(a[1], "check")) return check(a[2], w, h, q, a[6]);
	if (!strcmp(a[1], "soft")) {
		unsigned long s; double t; const Planes p = split(load(a[2], (size_t)w * h * 3 / 2, NULL), w, h); const uint8_t *o = soft(&p, w, h, q, NULL, &s, &t);

		printf("libjpeg: %.1f ms, %lu bytes\n", t, s); store(a[6], o, s); return 0;
	}
	DIE("gen, enc, soft or check");
}
