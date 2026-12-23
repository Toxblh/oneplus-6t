// SPDX-License-Identifier: GPL-2.0
/*
 * Runs NV12 frames through /dev/videoN of icp-ipe.
 *   cc -O2 -I.. ipe-run.c -o ipe-run
 *   ipe-run DEVICE RECIPE WxH[:WxH] IN.nv12 OUT.nv12 [FRAMES [FPS]]
 * IN may hold several frames, they repeat; "-" makes a moving test picture, "noise6" a still scene
 * with fresh Gaussian noise of sigma 6 in every frame, "move6" the moving one with noise. OUT gets the last frame. FPS paces the run.
 * "shake" or "shake6" (with noise) moves the scene by whole pixels and gives the driver the matrix that
 * brings it back: the output is compared with the still scene. The second size is that of the output.
 * DMABUF=1 in the environment takes the buffers from /dev/dma_heap/system and imports them.
 * Prints the time and how far the last output is from its input (PSNR of luma and chroma, and the
 * largest difference): a recipe without processing should give a high number. With noise the input
 * and the output are both compared with the clean scene.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <linux/dma-buf.h>
#include <linux/dma-heap.h>
#include <unistd.h>
#include "../icp-ipe.h"

static int fd;
static void die(const char *what) { fprintf(stderr, "%s: %s\n", what, strerror(errno)); exit(1); }
static void io(unsigned long rq, void *arg, const char *what) { if (ioctl(fd, rq, arg) < 0) die(what); }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }

static void sync_cpu(int *dma, int start)
{
	for (int i = 0; i < 2; i++)
		if (dma[i] >= 0)
			ioctl(dma[i], DMA_BUF_IOCTL_SYNC, &(struct dma_buf_sync){ DMA_BUF_SYNC_RW | (start ? DMA_BUF_SYNC_START : DMA_BUF_SYNC_END) });
}

static void picture(unsigned char *p, int w, int h, int t)
{
	for (int y = 0; y < h; y++)
		for (int x = 0; x < w; x++)
			p[y * w + x] = 16 + ((x + 4 * t) / 8 * 5 + y / 8 * 3 + ((x ^ y) & 7) * 4) % 220;
	for (int y = 0; y < h / 2; y++)
		for (int x = 0; x < w; x += 2) {
			p[w * h + y * w + x] = 64 + (x * 128) / w;
			p[w * h + y * w + x + 1] = 64 + (y * 256) / h;
		}
}

/* ponytail: 64 Ki of ready noise read from random places, enough to look fresh to a temporal filter */
static void add_noise(unsigned char *p, const unsigned char *clean, size_t n, size_t row, double sigma)
{
	static signed char g[1 << 16];
	static int ready;

	for (size_t i = 0; !ready && i < sizeof(g); i++) {
		double v = sigma * sqrt(-2 * log(drand48() + 1e-12)) * cos(2 * M_PI * drand48());

		g[i] = v > 127 ? 127 : v < -127 ? -127 : lrint(v);
	}
	ready = 1;
	for (size_t y = 0; y < n; y += row) {
		size_t at = lrand48() & 0xffff;

		for (size_t x = 0; x < row; x++) {
			int v = clean[y + x] + g[(at + x) & 0xffff];

			p[y + x] = v < 0 ? 0 : v > 255 ? 255 : v;
		}
	}
}

/* the inner part of the picture, a warp has no data for the border */
static void compare_inner(const unsigned char *a, const unsigned char *b, int w, int h)
{
	double e = 0;

	for (int y = 32; y < h - 32; y++)
		for (int x = 32; x < w - 32; x++)
			e += pow(a[y * w + x] - b[y * w + x], 2);
	printf("luma without the border: PSNR %.1f dB\n", e ? 10 * log10(255. * 255 * (w - 64) * (h - 64) / e) : 99.);
}

static void compare(const char *name, const unsigned char *a, const unsigned char *b, size_t n)
{
	double e = 0;
	int worst = 0;

	for (size_t i = 0; i < n; i++) {
		int d = abs(a[i] - b[i]);

		e += d * d;
		worst = d > worst ? d : worst;
	}
	printf("%s: PSNR %.1f dB, worst difference %d\n", name, e ? 10 * log10(255. * 255 * n / e) : 99., worst);
}

int main(int c, char **v)
{
	static const int type[2] = { V4L2_BUF_TYPE_VIDEO_OUTPUT, V4L2_BUF_TYPE_VIDEO_CAPTURE };
	static char recipe[IPE_RECIPE_MAX];
	int dma[2] = { -1, -1 }, mem = getenv("DMABUF") ? V4L2_MEMORY_DMABUF : V4L2_MEMORY_MMAP;
	unsigned char *map[2], *in = NULL, *clean = NULL;
	int w, h, ow, oh, shake, move, dx = 0, dy = 0, frames = c > 6 ? atoi(v[6]) : 1, have = 0, i, f;
	size_t size, n, stride[2];
	double total = 0, worst = 0, fps = c > 7 ? atof(v[7]) : 0, sigma = 0, start;
	FILE *o;

	n = c < 6 ? 0 : sscanf(v[3], "%dx%d:%dx%d", &w, &h, &ow, &oh);
	if ((n != 2 && n != 4) || frames < 1)
		return fprintf(stderr, "ipe-run DEVICE RECIPE WxH IN|- OUT [FRAMES [FPS]]\n"), 2;
	if (n == 2) {
		ow = w;
		oh = h;
	}
	shake = !strncmp(v[4], "shake", 5);
	size = (size_t)w * h * 3 / 2;
	in = malloc(size);
	o = fopen(v[2], "rb");
	n = o ? fread(recipe, 1, sizeof(recipe), o) : 0;
	if (!n)
		die(v[2]);
	fclose(o);
	fd = open(v[1], O_RDWR);
	if (fd < 0)
		die(v[1]);
	io(VIDIOC_IPE_RECIPE, &(struct ipe_recipe_load){ (unsigned long)recipe, n, 0 }, "recipe");
	for (i = 0; i < 2; i++) {
		struct v4l2_format s = { .type = type[i], .fmt.pix = { .width = i ? ow : w, .height = i ? oh : h, .pixelformat = V4L2_PIX_FMT_NV12 } };
		struct v4l2_buffer b = { .type = type[i], .memory = V4L2_MEMORY_MMAP };

		io(VIDIOC_S_FMT, &s, "format");
		if ((int)s.fmt.pix.width != (i ? ow : w) || (int)s.fmt.pix.height != (i ? oh : h))
			return fprintf(stderr, "size not supported\n"), 1;
		stride[i] = s.fmt.pix.bytesperline;
		io(VIDIOC_REQBUFS, &(struct v4l2_requestbuffers){ .count = 1, .type = type[i], .memory = mem }, "buffers");
		if (mem == V4L2_MEMORY_DMABUF) {
			struct dma_heap_allocation_data a = { .len = s.fmt.pix.sizeimage, .fd_flags = O_RDWR | O_CLOEXEC };
			int heap = open("/dev/dma_heap/system", O_RDONLY);

			if (heap < 0 || ioctl(heap, DMA_HEAP_IOCTL_ALLOC, &a))
				die("dma heap");
			close(heap);
			dma[i] = a.fd;
			map[i] = mmap(NULL, a.len, PROT_READ | PROT_WRITE, MAP_SHARED, a.fd, 0);
			if (map[i] == MAP_FAILED)
				die("mmap");
			continue;
		}
		io(VIDIOC_QUERYBUF, &b, "buffer");
		map[i] = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset);
		if (map[i] == MAP_FAILED)
			die("mmap");
	}
	o = NULL;
	sscanf(v[4], "shake%lf", &sigma);
	move = sscanf(v[4], "move%lf", &sigma) == 1;
	if (move || sscanf(v[4], "noise%lf", &sigma) == 1) {
		clean = malloc(size);
		picture(clean, w, h, 0);
	} else if (!shake && strcmp(v[4], "-") && !(o = fopen(v[4], "rb"))) {
		die(v[4]);
	}
	for (i = 0; i < 2; i++)
		io(VIDIOC_STREAMON, (void *)&type[i], "start");

	start = now();
	for (f = 0; f < frames; f++) {
		double t = start + f * 1000 / fps - now();

		if (fps > 0 && t > 0)
			usleep(t * 1000);
		if (fps > 0 && f) {
			;	/* the same picture again: the processor must not weigh on a power measurement */
		} else if (shake) {
			struct ipe_ica ica = { .index = 0 };
			/* the size of the picture, not of the buffer, which may have spare lines for the encoder */
			__u32 *out = (__u32 *)(recipe + ((__u32 *)recipe)[3] + 8 * 0x54 + 4);
			int pw = out[0], ph = out[1];
			double z = fmin((double)w / pw, (double)h / ph);

			if (!clean) {
				clean = malloc(size);
				picture(clean, w, h, 0);
			}
			dx = f ? lrand48() % 25 - 12 : 0;
			dy = f ? (lrand48() % 13 - 6) * 2 : 0;
			dx &= ~1;
			for (int y = 0; y < h; y++)
				for (int x = 0; x < w; x++)
					in[y * w + x] = clean[(y - dy + h) % h * w + (x - dx + w) % w];
			for (int y = 0; y < h / 2; y++)
				for (int x = 0; x < w; x++)
					in[(h + y) * w + x] = clean[(h + (y - dy / 2 + h / 2) % (h / 2)) * w + (x - dx + w) % w];
			for (int k = 0; k < IPE_ICA_BANDS; k++)
				ipe_ica_band(ica.table + 8 * k, (double[9]){ z, 0, (w - 1 - z * (pw - 1)) / 2 + dx,
					0, z, (h - 1 - z * (ph - 1)) / 2 + dy, 0, 0, 1 }, w, h, pw, ph);
			io(VIDIOC_IPE_ICA, &ica, "matrix");
			if (sigma)
				add_noise(in, in, size, w, sigma);
		} else if (clean) {
			if (move)
				picture(clean, w, h, f);
			add_noise(in, clean, size, w, sigma);
		} else if (!o) {
			picture(in, w, h, f);
		} else if (fread(in, 1, size, o) != size) {
			rewind(o);
			if (!have || fread(in, 1, size, o) != size)
				return fprintf(stderr, "%s: no whole frame\n", v[4]), 1;
		}
		have = 1;
		if (!fps || !f) {
			sync_cpu(dma, 1);
			for (i = 0; i < h * 3 / 2; i++)
				memcpy(map[0] + i * stride[0], in + (size_t)i * w, w);
			memset(map[1], 0x55, stride[1] * oh * 3 / 2);	/* a frame that was not written shows */
			sync_cpu(dma, 0);
		}
		t = now();
		for (i = 0; i < 2; i++)
			io(VIDIOC_QBUF, &(struct v4l2_buffer){ .type = type[i], .memory = mem, .m.fd = dma[i],
				.bytesused = i ? 0 : stride[0] * h * 3 / 2 }, "queue");
		if (poll(&(struct pollfd){ .fd = fd, .events = POLLIN }, 1, 3000) != 1)
			return fprintf(stderr, "no answer\n"), 1;
		for (i = 1; i >= 0; i--) {
			struct v4l2_buffer b = { .type = type[i], .memory = mem };

			io(VIDIOC_DQBUF, &b, "dequeue");
			if (b.flags & V4L2_BUF_FLAG_ERROR)
				return fprintf(stderr, "frame %d failed, see dmesg\n", f), 1;
		}
		t = now() - t;
		total += t;
		worst = t > worst ? t : worst;
	}
	for (i = 0; i < 2; i++)
		io(VIDIOC_STREAMOFF, (void *)&type[i], "stop");

	{
		unsigned char *out = malloc((size_t)ow * oh * 3 / 2);

		sync_cpu(dma, 1);
		for (i = 0; i < oh * 3 / 2; i++)
			memcpy(out + (size_t)i * ow, map[1] + i * stride[1], ow);
		printf("%d frames, %.2f ms each, worst %.2f ms\n", frames, total / frames, worst);
		if (shake) {
			printf("last shift %d %d\n", dx, dy);
			if (ow == w && oh == h)
				compare_inner(clean, out, w, h);
			in = clean;
		} else if (clean) {
			compare("luma before", clean, in, (size_t)w * h);
			compare("chroma before", clean + (size_t)w * h, in + (size_t)w * h, size / 3);
			in = clean;
		}
		if (ow == w && oh == h) {
			compare("luma", in, out, (size_t)w * h);
			compare("chroma", in + (size_t)w * h, out + (size_t)w * h, size / 3);
		}
		size = (size_t)ow * oh * 3 / 2;
		o = fopen(v[5], "wb");
		if (!o || fwrite(out, 1, size, o) != size || fclose(o))
			die(v[5]);
	}
	return 0;
}
