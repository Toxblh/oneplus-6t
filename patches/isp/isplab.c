/* A bench for the hardware ISP: keeps the NV12 stream running and obeys lines on stdin.
 * solid R GR B GB | ctrl ID VALUE | regs FILE | dmi FILE | wait N | mean [x y w h] | save FILE | status
 * isplab VIDEO SENSOR W H   (the media graph is set up by cap.sh or by hand) */
#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <linux/v4l2-controls.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#define T V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
#define D "/sys/kernel/debug/camss/vfe0/"
static int v, s, W, H, cur = -1; static unsigned char *map[8], *copy; static size_t len;
static void q(int i) { struct v4l2_plane p = { 0 }; struct v4l2_buffer b = { .index = i, .type = T, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &p }; if (ioctl(v, VIDIOC_QBUF, &b)) perror("qbuf"); }
static void next(int n) { while (n--) { struct pollfd f = { v, POLLIN }; if (poll(&f, 1, 1000) <= 0) { puts("no frame"); fflush(stdout); exit(2); } struct v4l2_plane p = { 0 }; struct v4l2_buffer b = { .type = T, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &p }; if (ioctl(v, VIDIOC_DQBUF, &b)) { perror("dqbuf"); exit(2); } if (!n) memcpy(copy, map[b.index], len); q(b.index); } }
static void set(unsigned id, int x) { struct v4l2_ext_control c = { .id = id, .value = x }; struct v4l2_ext_controls e = { .which = V4L2_CTRL_WHICH_CUR_VAL, .count = 1, .controls = &c }; if (ioctl(s, VIDIOC_S_EXT_CTRLS, &e)) printf("ctrl %x: %s\n", id, strerror(errno)); }
static void load(const char *to, const char *from) { static char b[65536]; int f = open(from, O_RDONLY), n = f < 0 ? -1 : read(f, b, sizeof b), g = open(to, O_WRONLY); if (n <= 0 || g < 0 || write(g, b, n) != n) printf("%s: %s\n", from, strerror(errno)); close(f); close(g); }
int main(int c, char **a)
{
	if (c < 5) return 1; v = open(a[1], O_RDWR); s = open(a[2], O_RDWR); W = atoi(a[3]); H = atoi(a[4]); len = W * H * 3 / 2; copy = malloc(len);
	struct v4l2_format f = { .type = T }; f.fmt.pix_mp.width = W; f.fmt.pix_mp.height = H; f.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_NV12; f.fmt.pix_mp.num_planes = 1; if (ioctl(v, VIDIOC_S_FMT, &f)) { perror("fmt"); return 1; }
	struct v4l2_requestbuffers r = { .count = 8, .type = T, .memory = V4L2_MEMORY_MMAP }; if (ioctl(v, VIDIOC_REQBUFS, &r)) { perror("reqbufs"); return 1; }
	for (unsigned i = 0; i < r.count; i++) { struct v4l2_plane p = { 0 }; struct v4l2_buffer b = { .index = i, .type = T, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &p }; ioctl(v, VIDIOC_QUERYBUF, &b); map[i] = mmap(0, p.length, PROT_READ, MAP_SHARED, v, p.m.mem_offset); q(i); }
	int t = T; if (ioctl(v, VIDIOC_STREAMON, &t)) { perror("streamon"); return 1; } setvbuf(stdout, 0, _IOLBF, 0); char l[512], w[16], p[256];
	while (fgets(l, sizeof l, stdin)) {
		int x[4] = { 0 }; *w = 0; sscanf(l, "%15s", w);
		if (!strcmp(w, "solid")) { sscanf(l, "%*s %d %d %d %d", x, x + 1, x + 2, x + 3); set(V4L2_CID_TEST_PATTERN_RED, x[0]); set(V4L2_CID_TEST_PATTERN_GREENR, x[1]); set(V4L2_CID_TEST_PATTERN_BLUE, x[2]); set(V4L2_CID_TEST_PATTERN_GREENB, x[3]); }
		else if (!strcmp(w, "ctrl")) { unsigned id; sscanf(l, "%*s %i %d", (int *) &id, x); set(id, x[0]); }
		else if (!strcmp(w, "regs") && sscanf(l, "%*s %255s", p) == 1) load(D "isp_regs", p); else if (!strcmp(w, "dmi") && sscanf(l, "%*s %255s", p) == 1) load(D "isp_dmi", p);
		else if (!strcmp(w, "wait")) next(atoi(l + 5));
		else if (!strcmp(w, "mean")) { int k = sscanf(l, "%*s %d %d %d %d", x, x + 1, x + 2, x + 3); if (k < 4) { x[0] = W / 2 - 100; x[1] = H / 2 - 100; x[2] = x[3] = 200; } double y = 0, u = 0, z = 0, yy = 0; int n = 0, m = 0;
			for (int j = x[1]; j < x[1] + x[3]; j++) for (int i = x[0]; i < x[0] + x[2]; i++, n++) { double g = copy[j * W + i]; y += g; yy += g * g; } for (int j = x[1] / 2; j < (x[1] + x[3]) / 2; j++) for (int i = x[0] / 2; i < (x[0] + x[2]) / 2; i++, m++) { u += copy[W * H + j * W + 2 * i]; z += copy[W * H + j * W + 2 * i + 1]; }
			y /= n; printf("%.2f %.2f %.2f %.3f\n", y, u / m, z / m, yy / n - y * y); }
		else if (!strcmp(w, "save") && sscanf(l, "%*s %255s", p) == 1) { FILE *o = fopen(p, "wb"); fwrite(copy, 1, len, o); fclose(o); }
		else if (!strcmp(w, "echo")) fputs(l + 5, stdout);
	}
	ioctl(v, VIDIOC_STREAMOFF, &t); return 0;
}
