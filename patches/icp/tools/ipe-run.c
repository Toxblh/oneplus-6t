// SPDX-License-Identifier: GPL-2.0
/*
 * Runs NV12 frames through /dev/videoN of icp-ipe.
 *   cc -O2 -I.. ipe-run.c -o ipe-run
 *   ipe-run DEVICE RECIPE WxH IN.nv12 OUT.nv12 [FRAMES]
 * IN may hold several frames, they repeat; "-" makes a moving test picture. OUT gets the last frame.
 * Prints the time and how far the last output is from its input (PSNR of luma and chroma, and the
 * largest difference): a recipe without processing should give a high number.
 */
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
#include <unistd.h>
#include "../icp-ipe.h"

static int fd;
static void die(const char *what) { fprintf(stderr, "%s: %s\n", what, strerror(errno)); exit(1); }
static void io(unsigned long rq, void *arg, const char *what) { if (ioctl(fd, rq, arg) < 0) die(what); }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }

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
	unsigned char *map[2], *in = NULL;
	int w, h, frames = c > 6 ? atoi(v[6]) : 1, have = 0, i, f;
	size_t size, n, stride[2];
	double total = 0, worst = 0;
	FILE *o;

	if (c < 6 || sscanf(v[3], "%dx%d", &w, &h) != 2 || frames < 1)
		return fprintf(stderr, "ipe-run DEVICE RECIPE WxH IN|- OUT [FRAMES]\n"), 2;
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
		struct v4l2_format s = { .type = type[i], .fmt.pix = { .width = w, .height = h, .pixelformat = V4L2_PIX_FMT_NV12 } };
		struct v4l2_buffer b = { .type = type[i], .memory = V4L2_MEMORY_MMAP };

		io(VIDIOC_S_FMT, &s, "format");
		if ((int)s.fmt.pix.width != w || (int)s.fmt.pix.height != h)
			return fprintf(stderr, "size not supported\n"), 1;
		stride[i] = s.fmt.pix.bytesperline;
		io(VIDIOC_REQBUFS, &(struct v4l2_requestbuffers){ .count = 1, .type = type[i], .memory = V4L2_MEMORY_MMAP }, "buffers");
		io(VIDIOC_QUERYBUF, &b, "buffer");
		map[i] = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset);
		if (map[i] == MAP_FAILED)
			die("mmap");
	}
	o = strcmp(v[4], "-") ? fopen(v[4], "rb") : NULL;
	if (!o && strcmp(v[4], "-"))
		die(v[4]);
	for (i = 0; i < 2; i++)
		io(VIDIOC_STREAMON, (void *)&type[i], "start");

	for (f = 0; f < frames; f++) {
		double t;

		if (!o) {
			picture(in, w, h, f);
		} else if (fread(in, 1, size, o) != size) {
			rewind(o);
			if (!have || fread(in, 1, size, o) != size)
				return fprintf(stderr, "%s: no whole frame\n", v[4]), 1;
		}
		have = 1;
		for (i = 0; i < h * 3 / 2; i++)
			memcpy(map[0] + i * stride[0], in + (size_t)i * w, w);
		memset(map[1], 0x55, stride[1] * h * 3 / 2);	/* a frame that was not written shows */
		t = now();
		for (i = 0; i < 2; i++)
			io(VIDIOC_QBUF, &(struct v4l2_buffer){ .type = type[i], .memory = V4L2_MEMORY_MMAP,
				.bytesused = i ? 0 : stride[0] * h * 3 / 2 }, "queue");
		if (poll(&(struct pollfd){ .fd = fd, .events = POLLIN }, 1, 3000) != 1)
			return fprintf(stderr, "no answer\n"), 1;
		for (i = 1; i >= 0; i--) {
			struct v4l2_buffer b = { .type = type[i], .memory = V4L2_MEMORY_MMAP };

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
		unsigned char *out = malloc(size);

		for (i = 0; i < h * 3 / 2; i++)
			memcpy(out + (size_t)i * w, map[1] + i * stride[1], w);
		printf("%d frames, %.2f ms each, worst %.2f ms\n", frames, total / frames, worst);
		compare("luma", in, out, (size_t)w * h);
		compare("chroma", in + (size_t)w * h, out + (size_t)w * h, size / 3);
		o = fopen(v[5], "wb");
		if (!o || fwrite(out, 1, size, o) != size || fclose(o))
			die(v[5]);
	}
	return 0;
}
