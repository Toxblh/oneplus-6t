// SPDX-License-Identifier: GPL-2.0
/*
 * lrme-test info | reset | run DIR WIDTH HEIGHT [long] [ds2] [OFFSET=VALUE ...] | demo
 *
 * run: DIR/ref.y8 is the reference, each other DIR/NAME.y8 the target; writes DIR/NAME.res (and .ds2).
 * OFFSET=VALUE, hex, sets a register over the default of the driver. Stops at the first failure.
 */
#ifndef NOLIBC
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#endif
#include "lrme.h"

static unsigned char tar[LRME_MAX_W * LRME_MAX_H], ref[LRME_MAX_W * LRME_MAX_H];
static unsigned char res[LRME_RES_MAX], ds2[LRME_DS2_MAX];
static struct lrme_run run;

static unsigned char pattern(unsigned int i)
{
	return i * 167 + (i >> 8) * 59 + 13;
}

static void fill(unsigned char *p, unsigned int n)
{
	for (unsigned int i = 0; i < n; i++)
		p[i] = pattern(i);
}

/* end of the last byte that differs from the pattern; *changed counts them */
static unsigned int written(const unsigned char *p, unsigned int n, unsigned int *changed)
{
	unsigned int end = 0;

	*changed = 0;
	for (unsigned int i = 0; i < n; i++)
		if (p[i] != pattern(i)) {
			end = i + 1;
			++*changed;
		}
	return end;
}

static int s16(const unsigned char *p)
{
	return (short)(p[0] | p[1] << 8);
}

/* median of a 16-bit field over the records whose confidence is not zero */
static int median(const unsigned char *p, unsigned int n, unsigned int size, unsigned int field, unsigned int *valid)
{
	static unsigned int count[65536];
	unsigned int i, sum = 0;

	memset(count, 0, sizeof(count));
	*valid = 0;
	for (i = 0; i < n; i++, p += size)
		if (s16(p + 4) >> 1 > 0) {
			count[s16(p + field) + 32768]++;
			++*valid;
		}
	for (i = 0; i < 65536; i++) {
		sum += count[i];
		if (*valid && 2 * sum >= *valid)
			return (int)i - 32768;
	}
	return 0;
}

static unsigned int records(unsigned int w, unsigned int h)
{
	return (w + LRME_BLOCK_W - 1) / LRME_BLOCK_W * ((h + LRME_BLOCK_H - 1) / LRME_BLOCK_H);
}

static int demo(void)
{
	unsigned int n = records(240, 136), changed, valid;

	fill(res, sizeof(res));
	if (n != 340 || written(res, sizeof(res), &changed) || changed)
		return 1;
	for (unsigned int i = 0; i < n; i++) {
		int bad = i % 3 == 0, x = bad ? 999 : -48, y = bad ? 999 : 32, c = bad ? 1 : 200;
		unsigned char r[6] = { x, x >> 8, y, y >> 8, c, c >> 8 };

		memcpy(res + 6 * i, r, 6);
	}
	return written(res, sizeof(res), &changed) != 6 * n || median(res, n, 6, 0, &valid) != -48 ||
	       median(res, n, 6, 2, &valid) != 32 || valid != n - (n + 2) / 3;
}

static int load(const char *path, unsigned char *p, unsigned int n)
{
	int fd = open(path, O_RDONLY), got = fd < 0 ? -1 : (int)read(fd, p, n);

	if (fd >= 0)
		close(fd);
	if (got != (int)n)
		printf("%s: cannot read %u bytes\n", path, n);
	return got != (int)n;
}

static int save(const char *path, const unsigned char *p, unsigned int n)
{
	int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644), put = fd < 0 ? -1 : (int)write(fd, p, n);

	if (fd >= 0)
		close(fd);
	if (put != (int)n)
		printf("%s: cannot write\n", path);
	return put != (int)n;
}

static void show_dump(void)
{
	for (unsigned int i = 0; i < sizeof(run.dump) / 4; i++)
		if (run.dump[i])
			printf("  %x=%x", i * 4, run.dump[i]);
	printf("\n");
}

static int one(int dev, const char *dir, const char *name, int first)
{
	unsigned int n = records(run.width, run.height), want = n * run.record_size, end, changed, valid, i;
	char path[512];
	int x, y;

	snprintf(path, sizeof(path), "%s/%s.y8", dir, name);
	if (load(path, tar, run.width * run.height))
		return 1;
	fill(res, sizeof(res));
	fill(ds2, sizeof(ds2));
	run.result = 0;
	if (ioctl(dev, LRME_IOC_RUN, &run)) {
		printf("%s: the driver refused, errno %d; see dmesg\n", name, errno);
		return 1;
	}
	end = written(res, sizeof(res), &changed);
	x = median(res, n, run.record_size, 0, &valid);
	y = median(res, n, run.record_size, 2, &valid);
	printf("%s: result %d, %u us; written up to %u (%u bytes differ), expected %u; %u of %u valid, median %d %d (1/16 pixel?)\n",
	       name, run.result, run.us, end, changed, want, valid, n, x, y);
	if (first || run.result) {
		for (i = 0; i < run.irq_count; i++)
			printf("  irq %u us: top %x read %x write %x %x\n", run.irq[i].us, run.irq[i].top,
			       run.irq[i].rd, run.irq[i].wr0, run.irq[i].wr1);
		show_dump();
	}
	snprintf(path, sizeof(path), "%s/%s.res", dir, name);
	/* equal lengths for lrme.py scan; the first file keeps all that was written if it is more */
	if (save(path, res, first && end > want ? end : want))
		return 1;
	if (run.ds2) {
		end = written(ds2, sizeof(ds2), &changed);
		printf("  ds2: written up to %u (%u bytes differ), expected %u\n", end, changed,
		       run.width / 2 * (run.height / 2));
		snprintf(path, sizeof(path), "%s/%s.ds2", dir, name);
		if (end && save(path, ds2, end))
			return 1;
	}
	return run.result != 0;
}

static int run_all(int dev, int argc, char **argv)
{
	const char *dir = argv[2];
	struct dirent *e;
	char path[512];
	int first = 1;
	DIR *d;

	run.width = atoi(argv[3]);
	run.height = atoi(argv[4]);
	run.record_size = 6;
	run.tar = (unsigned long)tar;
	run.ref = (unsigned long)ref;
	run.res = (unsigned long)res;
	run.res_size = sizeof(res);
	run.ds2_size = sizeof(ds2);
	for (int i = 5; i < argc; i++) {
		char *eq = strchr(argv[i], '=');

		if (!strcmp(argv[i], "long")) {
			run.record_size = 14;
		} else if (!strcmp(argv[i], "ds2")) {
			run.ds2 = (unsigned long)ds2;
		} else if (eq && run.reg_count < sizeof(run.reg) / sizeof(run.reg[0])) {
			run.reg[run.reg_count].off = strtoul(argv[i], NULL, 16);
			run.reg[run.reg_count++].val = strtoul(eq + 1, NULL, 16);
		} else {
			printf("what is %s?\n", argv[i]);
			return 1;
		}
	}
	if (run.width < 36 || run.width > 511 || run.height < 24 || run.height > LRME_MAX_H) {
		printf("size: 36x24 to 511x%u\n", LRME_MAX_H);
		return 1;
	}
	snprintf(path, sizeof(path), "%s/ref.y8", dir);
	if (load(path, ref, run.width * run.height))
		return 1;
	/* no shift first: the plainest case */
	if (one(dev, dir, "0_0", 1))
		return 1;
	first = 0;
	d = opendir(dir);
	if (!d)
		return 1;
#ifdef NOLIBC
	static struct dirent entry;

	while (!readdir_r(d, &entry, &e) && e) {
#else
	while ((e = readdir(d))) {
#endif
		char name[256];
		size_t len = strlen(e->d_name);

		if (len < 4 || len > 250 || strcmp(e->d_name + len - 3, ".y8"))
			continue;
		memcpy(name, e->d_name, len - 3);
		name[len - 3] = 0;
		if (!strcmp(name, "ref") || !strcmp(name, "0_0"))
			continue;
		if (one(dev, dir, name, first))
			return 1;
	}
	closedir(d);
	return 0;
}

int main(int argc, char **argv)
{
	const char *cmd = argc > 1 ? argv[1] : "";
	struct lrme_info i;
	int dev;

	if (!strcmp(cmd, "demo")) {
		int bad = demo();

		printf("demo: %s\n", bad ? "FAILED" : "ok");
		return bad;
	}
	if (strcmp(cmd, "info") && strcmp(cmd, "reset") && (strcmp(cmd, "run") || argc < 5)) {
		printf("lrme-test info | reset | run DIR WIDTH HEIGHT [long] [ds2] [OFFSET=VALUE ...] | demo\n");
		return 2;
	}
	dev = open("/dev/lrme", O_RDWR);
	if (dev < 0) {
		printf("/dev/lrme: errno %d\n", errno);
		return 1;
	}
	if (!strcmp(cmd, "run"))
		return run_all(dev, argc, argv);
	if (!strcmp(cmd, "reset")) {
		int ret = ioctl(dev, LRME_IOC_RESET, 0);

		printf("reset: %s\n", ret ? "FAILED, see dmesg" : "ok, see dmesg");
		return !!ret;
	}
	if (ioctl(dev, LRME_IOC_INFO, &i)) {
		printf("info: errno %d, see dmesg\n", errno);
		return 1;
	}
	printf("search: version %x status %x\nread: version %x status %x\nwrite: version %x status %x\n",
	       i.clc_version, i.clc_status, i.rd_version, i.rd_status, i.wr_version, i.wr_status);
	printf("top: version %x titan %x status %x violation %x\nclock: %u Hz\n",
	       i.top_version, i.titan_version, i.top_status, i.violation, i.clock_hz);
	return 0;
}
