// LD_PRELOAD shim for the vendor (bionic) libacdbloader: fakes /dev/msm_audio_cal and
// /dev/ion and dumps every calibration the loader would send to the DSP.
// Built with the device gcc, no glibc headers: only ABI-neutral calls into bionic.
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>

#define RTLD_NOW 2
#define RTLD_NEXT ((void *)-1L)
#define O_WRONLY 01
#define O_RDWR 02
#define O_CREAT 0100
#define O_TRUNC 01000
#define __NR_memfd_create 279

void *dlsym(void *, const char *);
void *dlopen(const char *, int);
const char *dlerror(void);
char *getenv(const char *);
long syscall(long, ...);
int snprintf(char *, size_t, const char *, ...);
int strcmp(const char *, const char *);
size_t strlen(const char *);
long pread64(int, void *, size_t, int64_t);
long write(int, const void *, size_t);
int ftruncate64(int, int64_t);
int vsnprintf(char *, size_t, const char *, va_list);
void _exit(int);
void *malloc(size_t);
void free(void *);

static int (*real_open)(const char *, int, ...);
static int (*real_ioctl)(int, int, ...);
static int cal_fd = -1, ion_fd = -1, seq;
static const char *outdir = "/out";
static char phase[64] = "init";

/* ION handles -> memfd, and the size that was asked for */
#define NH 512
static int h_fd[NH]; static long h_len[NH]; static int nh = 1;

static void logf(const char *fmt, ...);
static int open_out(const char *name)
{
	char p[256];
	snprintf(p, sizeof(p), "%s/%s", outdir, name);
	return real_open(p, O_WRONLY | O_CREAT | O_TRUNC, 0644);
}
static void dump(const char *name, const void *b, long n)
{
	int fd = open_out(name);
	if (fd >= 0) { write(fd, b, n); syscall(57 /* close */, fd); }
}
static void logf(const char *fmt, ...)
{
	static int lfd = -1;
	char buf[512];
	va_list ap;
	int n;
	if (lfd < 0) lfd = open_out("log.txt");
	va_start(ap, fmt);
	n = vsnprintf(buf, sizeof(buf), fmt, ap);
	va_end(ap);
	write(lfd, buf, n);
}

static void init_real(void)
{
	if (!real_open) {
		real_open = dlsym(RTLD_NEXT, "open");
		real_ioctl = dlsym(RTLD_NEXT, "ioctl");
	}
}

static int fake_open(const char *path, int flags, int mode)
{
	init_real();
	if (path && !strcmp(path, "/dev/msm_audio_cal")) {
		if (cal_fd < 0) cal_fd = real_open("/dev/null", O_RDWR);
		logf("open %s -> %d\n", path, cal_fd);
		return cal_fd;
	}
	if (path && !strcmp(path, "/dev/ion")) {
		if (ion_fd < 0) ion_fd = real_open("/dev/null", O_RDWR);
		logf("open %s -> %d\n", path, ion_fd);
		return ion_fd;
	}
	return real_open(path, flags, mode);
}
int open(const char *path, int flags, ...)
{
	va_list ap; int mode;
	va_start(ap, flags); mode = va_arg(ap, int); va_end(ap);
	return fake_open(path, flags, mode);
}
int __open_2(const char *path, int flags) { return fake_open(path, flags, 0); }

static long fd_size(int fd)
{
	for (int i = 1; i < nh; i++) if (h_fd[i] == fd) return h_len[i];
	return -1;
}

int ioctl(int fd, int req, ...)
{
	va_list ap; void *arg;
	va_start(ap, req); arg = va_arg(ap, void *); va_end(ap);
	init_real();
	unsigned nr = req & 0xff, type = (req >> 8) & 0xff, sz = (req >> 16) & 0x3fff;
	if (fd == ion_fd && ion_fd >= 0) {
		if (nr == 0) { /* ION_IOC_ALLOC: size_t len; size_t align; u32 heap; u32 flags; int handle */
			long len = *(long *)arg;
			int m = syscall(__NR_memfd_create, "ion", 0);
			ftruncate64(m, len);
			h_fd[nh] = m; h_len[nh] = len;
			((int32_t *)arg)[6] = nh;
			logf("ION_ALLOC len %ld sz %u -> handle %d memfd %d\n", len, sz, nh, m);
			nh++;
			return 0;
		}
		if (nr == 4 || nr == 2) { /* ION_IOC_SHARE / MAP: int handle; int fd */
			int h = ((int32_t *)arg)[0];
			((int32_t *)arg)[1] = h_fd[h];
			logf("ION_SHARE handle %d -> fd %d\n", h, h_fd[h]);
			return 0;
		}
		logf("ION ioctl nr %u type %c sz %u (ignored)\n", nr, type, sz);
		return 0;
	}
	if (fd == cal_fd && cal_fd >= 0) {
		int32_t *h = arg;
		int32_t dsize = h[0];
		char n[160];
		/* 200 ALLOCATE, 201 DEALLOCATE, 202 PREPARE, 203 SET, 204 GET, 205 POST */
		snprintf(n, sizeof(n), "%03d-%s-ioc%u-type%d.hdr", seq, phase, nr, h[2]);
		logf("%03d %s CAL ioctl %u data_size %d ver %d cal_type %d type_size %d\n",
		     seq, phase, nr, dsize, h[1], h[2], h[3]);
		if (dsize > 0 && dsize < 65536) dump(n, arg, dsize);
		if (nr == 203 || nr == 200) {
			/* audio_cal_type_basic: header(16) type_header(8) cal_data{cal_size, mem_handle} */
			int32_t cal_size = h[6], mem = h[7];
			long fsz = fd_size(mem);
			logf("    cal_size %d mem_handle %d (memfd size %ld)\n", cal_size, mem, fsz);
			if (nr == 203 && fsz > 0 && cal_size > 0) {
				char *b = malloc(cal_size);
				long r = pread64(mem, b, cal_size, 0);
				snprintf(n, sizeof(n), "%03d-%s-type%d.bin", seq, phase, h[2]);
				dump(n, b, r > 0 ? r : 0);
				free(b);
			}
		}
		seq++;
		return 0;
	}
	return real_ioctl(fd, req, arg);
}

/* struct listnode { next, prev } */
struct listnode { struct listnode *next, *prev; };

__attribute__((constructor)) static void run(void)
{
	if (!getenv("ACDB_CAPTURE")) return;
	init_real();
	if (getenv("ACDB_OUT")) outdir = getenv("ACDB_OUT");
	void *l = dlopen("libacdbloader.so", RTLD_NOW);
	if (!l) { logf("dlopen: %s\n", dlerror()); _exit(2); }
	int (*init_v3)(const char *, char *, struct listnode *) = dlsym(l, "acdb_loader_init_v3");
	void (*voice)(int, int) = dlsym(l, "acdb_loader_send_voice_cal");
	int (*voice2)(int, int, int) = dlsym(l, "acdb_loader_send_voice_cal_v2");
	static struct listnode keys = { &keys, &keys };
	static char cvd[] = "2.3";
	const char *card = getenv("ACDB_CARD") ? getenv("ACDB_CARD") : "sdm845-tavil-snd-card";
	logf("init_v3(%s, %s) ...\n", card, cvd);
	int r = init_v3(card, cvd, &keys);
	logf("init_v3 -> %d\n", r);
	/* ACDB_PAIRS="rx:tx[:feature] ..." */
	char *p = getenv("ACDB_PAIRS");
	while (p && *p) {
		int rx = 0, tx = 0, fs = -1, *cur = &rx;
		while (*p == ' ') p++;
		if (!*p) break;
		for (; *p && *p != ' '; p++) {
			if (*p == ':') { cur = cur == &rx ? &tx : &fs; if (cur == &fs) fs = 0; }
			else *cur = *cur * 10 + (*p - '0');
		}
		snprintf(phase, sizeof(phase), "rx%d-tx%d-f%d", rx, tx, fs);
		logf("== send_voice_cal rx %d tx %d feature %d\n", rx, tx, fs);
		if (fs >= 0 && voice2) voice2(rx, tx, fs); else voice(rx, tx);
	}
	logf("done\n");
	_exit(0);
}
