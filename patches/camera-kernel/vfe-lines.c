/* lines OP...: start and stop the nodes of one VFE in any order.
 * +N start /dev/videoN, -N stop it, wMS take the frames for MS, sMS sleep and take nothing.
 * After a stop the buffers stay allocated for 100 ms, a late write of the hardware does no harm then. */
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>
#include <linux/videodev2.h>
#define T V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
enum { N = 4, NB = 4 };
static int fd[N] = { -1, -1, -1, -1 }, frames[N], bad;
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }
static int buf(int n, unsigned long req, int i)
{
	struct v4l2_plane p[3] = { 0 }; struct v4l2_buffer b = { .index = i, .type = T, .memory = V4L2_MEMORY_MMAP, .length = 3, .m.planes = p };
	return ioctl(fd[n], req, &b) ? -1 : (int) b.index;
}
static void fail(const char *s, int n) { printf("FAIL %s video%d: %s\n", s, n, strerror(errno)); bad = 1; }
static void start(int n)
{
	char d[32]; snprintf(d, sizeof d, "/dev/video%d", n);
	if ((fd[n] = open(d, O_RDWR | O_NONBLOCK)) < 0) { fail("open", n); return; }
	struct v4l2_requestbuffers r = { .count = NB, .type = T, .memory = V4L2_MEMORY_MMAP }; int t = T;
	if (ioctl(fd[n], VIDIOC_REQBUFS, &r)) fail("reqbufs", n);
	for (int i = 0; i < NB; i++) if (buf(n, VIDIOC_QBUF, i) < 0) fail("qbuf", n);
	if (ioctl(fd[n], VIDIOC_STREAMON, &t)) fail("streamon", n);
	frames[n] = 0;
}
static void stop(int n)
{
	int t = T; if (fd[n] < 0) return;
	if (ioctl(fd[n], VIDIOC_STREAMOFF, &t)) fail("streamoff", n);
	usleep(100000); close(fd[n]); fd[n] = -1;
}
static void take(int ms)
{
	int had[N]; memcpy(had, frames, sizeof had); double end = now() + ms;
	while (now() < end) {
		struct pollfd p[N]; for (int n = 0; n < N; n++) p[n] = (struct pollfd) { fd[n], POLLIN, 0 };
		poll(p, N, 20);
		for (int n = 0, i; n < N; n++) if (fd[n] >= 0 && p[n].revents & POLLIN) while ((i = buf(n, VIDIOC_DQBUF, 0)) >= 0) { frames[n]++; buf(n, VIDIOC_QBUF, i); }
	}
	for (int n = 0; n < N; n++) if (fd[n] >= 0) { printf(" video%d:%d", n, frames[n] - had[n]); if (ms >= 200 && frames[n] == had[n]) { printf("(NO FRAMES)"); bad = 1; } }
}
int main(int c, char **v)
{
	for (int i = 1; i < c; i++) {
		int a = atoi(v[i] + 1); printf(" %s", v[i]);
		if (*v[i] == '+' && a < N) start(a); else if (*v[i] == '-' && a < N) stop(a); else if (*v[i] == 'w') take(a); else if (*v[i] == 's') usleep(a * 1000);
		fflush(stdout);
	}
	for (int n = N - 1; n >= 0; n--) stop(n);
	puts(bad ? "  BAD" : "  ok"); return bad;
}
