// SPDX-License-Identifier: GPL-2.0
/*
 * camfd-test info | reset | demo
 * camfd-test run PICTURE.y8 ... [OPTIONS]	one look at each picture; stops at the first that fails
 * camfd-test loop COUNT PICTURE.y8 [OPTIONS]	the same picture again and again, times only
 *
 * OPTIONS: thr=0..9 (1) min=0..3 (2: 32 pixels) dir=0..8 (8: any) raw (debug words, writes PICTURE.raw)
 *          swap (bytes turned round in each 4: if the block wants the other order)
 * A picture is dense Y8; its size is known from its length. The name carries the truth for the check:
 * X_Y_SIZE[_X_Y_SIZE...].y8, or anything that does not start with a digit for a picture without a face.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>
#include "camfd.h"

struct face { int x, y, size, conf, angle, pose; };

static const int width[] = { 320, 640, 427, 854 }, height[] = { 240, 480, 240, 480 };
static unsigned char file[854 * 480 + 1], image[CAMFD_MAX_STRIDE * CAMFD_MAX_H];
static struct camfd_run run = { .min_face = 2, .direction = 8, .threshold = 1 };
static int swap;

static struct face decode(const __u32 *w)
{
	return (struct face){ w[0] & 1023, w[1] & 511, w[2] & 511, w[2] >> 9 & 15, w[3] & 511, w[3] >> 9 & 7 };
}

static int near(struct face f, int x, int y, int size)
{
	return abs(f.x - x) <= size / 3 && abs(f.y - y) <= size / 3 && f.size * 2 >= size && f.size <= size * 2;
}

/* faces of the name; *found of them are among the results */
static int truth(const char *path, int count, int *found)
{
	const char *p = strrchr(path, '/');
	int n = 0, x, y, size, used;

	*found = 0;
	for (p = p ? p + 1 : path; sscanf(p, "%d_%d_%d%n", &x, &y, &size, &used) == 3; n++) {
		for (int i = 0; i < count; i++)
			if (near(decode(run.face[i]), x, y, size)) {
				++*found;
				break;
			}
		p += used;
		if (*p != '_')
			return n + 1;
		p++;
	}
	return n;
}

static int pack(size_t len)
{
	for (unsigned int s = 0; s < 4; s++) {
		if (len != (size_t)width[s] * height[s])
			continue;
		run.size = s;
		run.stride = (width[s] + 15) & ~15;
		memset(image, 0, sizeof(image));
		for (int y = 0; y < height[s]; y++)
			for (int x = 0; x < width[s]; x++)
				image[y * run.stride + (swap ? x ^ 3 : x)] = file[y * width[s] + x];
		run.image = (unsigned long)image;
		return 0;
	}
	return 1;
}

static int load(const char *path)
{
	FILE *f = fopen(path, "rb");
	size_t n = f ? fread(file, 1, sizeof(file), f) : 0;

	if (f)
		fclose(f);
	if (pack(n)) {
		printf("%s: %zu bytes, not one of 320x240 640x480 427x240 854x480\n", path, n);
		return 1;
	}
	return 0;
}

static int look(int dev, double *ms)
{
	struct timespec a, b;

	clock_gettime(CLOCK_MONOTONIC, &a);
	if (ioctl(dev, CAMFD_IOC_RUN, &run)) {
		printf("the driver refused, errno %d; see dmesg\n", errno);
		return 1;
	}
	clock_gettime(CLOCK_MONOTONIC, &b);
	*ms = (b.tv_sec - a.tv_sec) * 1e3 + (b.tv_nsec - a.tv_nsec) / 1e6;
	return 0;
}

static int show(int dev, const char *path)
{
	int n, want, found, nonzero = 0;
	char out[512];
	double ms;

	if (load(path) || look(dev, &ms))
		return 1;
	n = run.count & 63;
	n = n > CAMFD_FACES ? CAMFD_FACES : n;
	want = truth(path, n, &found);
	printf("%s: result %d, %u us, whole call %.1f ms, count %#x: found %d of %d, %d reported%s\n", path, run.result,
	       run.us, ms, run.count, found, want, n, run.result ? " FAILED" : found == want && n == want ? " OK" : "");
	for (int i = 0; i < n; i++) {
		struct face f = decode(run.face[i]);

		printf("  x %d y %d size %d confidence %d angle %d pose %d  (%x %x %x %x)\n", f.x, f.y, f.size, f.conf,
		       f.angle, f.pose, run.face[i][0], run.face[i][1], run.face[i][2], run.face[i][3]);
	}
	if (run.want_raw || run.result) {
		printf("  interrupts %u, bits %x; registers", run.irqs, run.irq_status);
		for (unsigned int i = 0; i < sizeof(run.core) / 4; i++)
			printf(" %x=%x", 4 * i, run.core[i]);
		for (int i = 0; i < CAMFD_RAW; i++)
			nonzero += !!run.raw[i];
		printf("\n  work buffer written up to %u, raw words not zero: %d\n", run.work_used, nonzero);
	}
	if (run.want_raw && !run.result && snprintf(out, sizeof(out), "%s.raw", path) < (int)sizeof(out)) {
		FILE *f = fopen(out, "wb");

		if (!f || fwrite(run.raw, sizeof(run.raw), 1, f) != 1)
			printf("%s: cannot write\n", out);
		if (f)
			fclose(f);
	}
	return run.result != 0;
}

static int cmp(const void *a, const void *b)
{
	return (*(double *)a > *(double *)b) - (*(double *)a < *(double *)b);
}

static int loop(int dev, int n, const char *path)
{
	double *call, *core, sum = 0;
	unsigned int count = 0, changed = 0;

	if (n < 1 || n > 10000 || load(path))
		return 1;
	call = calloc(n, sizeof(*call));
	core = calloc(n, sizeof(*core));
	if (!call || !core)
		return 1;
	for (int i = 0; i < n; i++) {
		if (look(dev, &call[i]) || run.result) {
			printf("look %d of %d failed: %d\n", i + 1, n, run.result);
			return 1;
		}
		core[i] = run.us / 1e3;
		sum += call[i];
		changed += i && run.count != count;
		count = run.count;
	}
	qsort(call, n, sizeof(*call), cmp);
	qsort(core, n, sizeof(*core), cmp);
	printf("%d looks: block %.2f ms median, %.2f worst; whole call %.2f median, %.2f worst; %.0f looks a second; count changed %u times\n",
	       n, core[n / 2], core[n - 1], call[n / 2], call[n - 1], n * 1e3 / sum, changed);
	return 0;
}

static int demo(void)
{
	/* 222,123 size 65 confidence 9 angle 270 pose 5 */
	const __u32 w[4] = { 222, 123, 9 << 9 | 65, 5 << 9 | 270 };
	struct face f = decode(w);
	int found, bad = f.x != 222 || f.y != 123 || f.size != 65 || f.conf != 9 || f.angle != 270 || f.pose != 5;

	memcpy(run.face[0], w, sizeof(w));
	bad |= truth("a1/220_120_70.y8", 1, &found) != 1 || found != 1;
	bad |= truth("220_120_70_50_60_40.y8", 1, &found) != 2 || found != 1;
	bad |= truth("5_5_5/none.y8", 1, &found) != 0 || found;
	file[427] = 77;
	bad |= pack(427 * 240) || run.size != CAMFD_427x240 || run.stride != 432 || image[432] != 77 || !pack(1000);
	swap = 1;
	bad |= pack(427 * 240) || image[435] != 77;
	printf("demo: %s\n", bad ? "FAILED" : "ok");
	return bad;
}

static int usage(void)
{
	printf("camfd-test info | reset | demo | run PICTURE.y8 ... | loop COUNT PICTURE.y8; [thr=1 min=2 dir=8 raw swap]\n");
	return 2;
}

int main(int argc, char **argv)
{
	const char *cmd = argc > 1 ? argv[1] : "";
	char *name[1024];
	int dev, names = 0, ret = 0;

	setvbuf(stdout, NULL, _IOLBF, 0);
	if (!strcmp(cmd, "demo"))
		return demo();
	for (int i = 2; i < argc; i++) {
		if (sscanf(argv[i], "thr=%u", &run.threshold) == 1 || sscanf(argv[i], "min=%u", &run.min_face) == 1 ||
		    sscanf(argv[i], "dir=%u", &run.direction) == 1)
			continue;
		if (!strcmp(argv[i], "raw"))
			run.want_raw = 1;
		else if (!strcmp(argv[i], "swap"))
			swap = 1;
		else if (names < 1024)
			name[names++] = argv[i];
	}
	if (!(!strcmp(cmd, "info") || !strcmp(cmd, "reset") || (!strcmp(cmd, "run") && names) ||
	      (!strcmp(cmd, "loop") && names == 2)))
		return usage();
	dev = open("/dev/camfd", O_RDWR);
	if (dev < 0) {
		printf("/dev/camfd: errno %d\n", errno);
		return 1;
	}
	if (!strcmp(cmd, "run")) {
		for (int i = 0; i < names && !ret; i++)
			ret = show(dev, name[i]);
	} else if (!strcmp(cmd, "loop")) {
		ret = loop(dev, atoi(name[0]), name[1]);
	} else if (!strcmp(cmd, "reset")) {
		ret = !!ioctl(dev, CAMFD_IOC_RESET, 0);
		printf("reset: %s, see dmesg\n", ret ? "FAILED" : "ok");
	} else {
		struct camfd_info i;

		if (ioctl(dev, CAMFD_IOC_INFO, &i)) {
			printf("info: errno %d, see dmesg\n", errno);
			return 1;
		}
		printf("core %#x (expected 0x410), wrapper %#x (0x10020000), control %#x, interrupts %#x, clock %u Hz\n",
		       i.core_version, i.wrapper_version, i.control, i.irq_status, i.clock_hz);
	}
	return ret;
}
