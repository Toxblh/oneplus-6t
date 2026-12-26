/* venc-test: drives the venus encoder directly (VIDIOC_*), the way camera-ppp does.
 * venc-test W H FPS MBIT FRAMES [key=value ...]   prints speed and size of what came out
 *   codec=h264|hevc|vp8  in=file.nv12 (tight rows, played over and over; default moving noise)  out=file
 *   rc=vbr|cbr|cq  q=1..100 (cq)  bf=0..4  gop=30  profile=N level=N (V4L2 menu numbers)  crop=0|1  noise=0..127
 *   raw=nv12|p010 (ten bits in the upper part of 16, HEVC Main 10, HLG; needs kernel/0009)
 *   coded=bytes  nout=6 ncap=6  pace=0|1 (feed at FPS, else as fast as it goes)
 * Above 2560x1440 it stops unless VENC_4K=yes: that faulted the IOMMU on SDM845 and only a reboot helps. */
#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#define OUT V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE
#define CAP V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
#define DIE(s) do { fprintf(stderr, "%s: %s\n", s, strerror(errno)); return 1; } while (0)
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
static int fd;
static void ctl(unsigned id, int v, const char *n) { struct v4l2_control c = { id, v }; if (ioctl(fd, VIDIOC_S_CTRL, &c)) fprintf(stderr, "control %s=%d: %s\n", n, v, strerror(errno)); }
int main(int argc, char **argv)
{
	if (argc < 6) return fprintf(stderr, "see the comment on top\n"), 2;
	int w = atoi(argv[1]), h = atoi(argv[2]), fps = atoi(argv[3]), n = atoi(argv[5]), bf = 0, gop = 30, crop = 1, q = 50, profile = -1, level = -1, coded = 0, nout = 6, ncap = 6, pace = 0, amp = 31;
	long rate = atof(argv[4]) * 1e6; const char *codec = "h264", *in = NULL, *out = NULL, *rc = "vbr", *raw = "nv12";
	for (int i = 6; i < argc; i++) { char *v = strchr(argv[i], '='); if (!v) return 2; *v++ = 0;
#define S(k, x) if (!strcmp(argv[i], k)) x = v
#define I(k, x) if (!strcmp(argv[i], k)) x = atoi(v)
		S("codec", codec); S("in", in); S("out", out); S("rc", rc); S("raw", raw); I("bf", bf); I("gop", gop); I("crop", crop); I("q", q); I("profile", profile); I("level", level); I("coded", coded); I("nout", nout); I("ncap", ncap); I("pace", pace); I("noise", amp); }
	if (w * h > 2560 * 1440 && !getenv("VENC_4K")) return fprintf(stderr, "4K is locked, see the comment on top\n"), 2;
	int ten = !strcmp(raw, "p010"), hevc = !strcmp(codec, "hevc"), vp8 = !strcmp(codec, "vp8"); char p[80]; fd = -1;
	for (int i = 0; i < 40 && fd < 0; i++) { sprintf(p, "/dev/video%d", i); int f = open(p, O_RDWR | O_NONBLOCK); struct v4l2_capability c; if (f >= 0 && !ioctl(f, VIDIOC_QUERYCAP, &c) && !strcmp((char *) c.card, "Qualcomm Venus video encoder")) fd = f; else if (f >= 0) close(f); }
	if (fd < 0) DIE("no encoder");
	struct v4l2_format f = { .type = CAP }; struct v4l2_pix_format_mplane *m = &f.fmt.pix_mp; m->width = w; m->height = h; m->num_planes = 1; m->pixelformat = hevc ? V4L2_PIX_FMT_HEVC : vp8 ? V4L2_PIX_FMT_VP8 : V4L2_PIX_FMT_H264; m->plane_fmt[0].sizeimage = coded; if (ioctl(fd, VIDIOC_S_FMT, &f)) DIE("coded format");
	memset(&f, 0, sizeof f); f.type = OUT; m->width = w; m->height = h; m->num_planes = 1; m->pixelformat = ten ? V4L2_PIX_FMT_P010 : V4L2_PIX_FMT_NV12; m->colorspace = ten ? V4L2_COLORSPACE_BT2020 : V4L2_COLORSPACE_REC709; if (ioctl(fd, VIDIOC_S_FMT, &f)) DIE("raw format"); if (ten && m->pixelformat != V4L2_PIX_FMT_P010) return fprintf(stderr, "the driver has no P010\n"), 1;
	int stride = m->plane_fmt[0].bytesperline, lines = m->height;
	if (crop) { struct v4l2_selection s = { .type = V4L2_BUF_TYPE_VIDEO_OUTPUT, .target = V4L2_SEL_TGT_CROP, .r = { 0, 0, w, h } }; if (ioctl(fd, VIDIOC_S_SELECTION, &s)) DIE("crop"); }
	struct v4l2_streamparm sp = { .type = OUT }; sp.parm.output.timeperframe = (struct v4l2_fract) { 1, fps }; if (ioctl(fd, VIDIOC_S_PARM, &sp)) DIE("rate");
	ctl(V4L2_CID_MPEG_VIDEO_BITRATE, rate, "bitrate"); ctl(V4L2_CID_MPEG_VIDEO_GOP_SIZE, gop, "gop"); if (bf) ctl(V4L2_CID_MPEG_VIDEO_B_FRAMES, bf, "bframes");
	if (strcmp(rc, "vbr")) ctl(V4L2_CID_MPEG_VIDEO_BITRATE_MODE, !strcmp(rc, "cbr") ? V4L2_MPEG_VIDEO_BITRATE_MODE_CBR : V4L2_MPEG_VIDEO_BITRATE_MODE_CQ, "rc"); if (!strcmp(rc, "cq")) ctl(V4L2_CID_MPEG_VIDEO_CONSTANT_QUALITY, q, "quality");
	if (!vp8) { if (profile >= 0) ctl(hevc ? V4L2_CID_MPEG_VIDEO_HEVC_PROFILE : V4L2_CID_MPEG_VIDEO_H264_PROFILE, profile, "profile"); if (level >= 0) ctl(hevc ? V4L2_CID_MPEG_VIDEO_HEVC_LEVEL : V4L2_CID_MPEG_VIDEO_H264_LEVEL, level, "level"); }
	uint8_t *map[2][32]; unsigned len[2][32], cnt[2];
	for (int t = 0; t < 2; t++) { struct v4l2_requestbuffers r = { .count = t ? ncap : nout, .type = t ? CAP : OUT, .memory = V4L2_MEMORY_MMAP }; if (ioctl(fd, VIDIOC_REQBUFS, &r)) DIE(t ? "coded buffers" : "raw buffers"); cnt[t] = r.count > 32 ? 32 : r.count;
		for (unsigned i = 0; i < cnt[t]; i++) { struct v4l2_plane pl = { 0 }; struct v4l2_buffer b = { .index = i, .type = r.type, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &pl }; if (ioctl(fd, VIDIOC_QUERYBUF, &b)) DIE("querybuf"); len[t][i] = pl.length; map[t][i] = mmap(NULL, pl.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, pl.m.mem_offset); if (map[t][i] == MAP_FAILED) DIE("mmap");
			if (t) { pl.length = len[t][i]; pl.bytesused = 0; if (ioctl(fd, VIDIOC_QBUF, &b)) DIE("queue coded"); } } }
	FILE *fi = in ? fopen(in, "rb") : NULL, *fo = out ? fopen(out, "wb") : NULL; if (in && !fi) DIE(in);
	if (!fi) for (unsigned i = 0; i < cnt[0]; i++) { uint32_t s = i + 1; for (unsigned k = 0; k + 4 <= len[0][i]; k += 4) { s = s * 1664525 + 1013904223; uint32_t v = s >> 4 & amp * 0x01010101u; *(uint32_t *) (map[0][i] + k) = v + 0x60606060; } }
	int t = OUT; if (ioctl(fd, VIDIOC_STREAMON, &t)) DIE("start raw"); t = CAP; if (ioctl(fd, VIDIOC_STREAMON, &t)) DIE("start coded");
	int busy[32] = { 0 }, sent = 0, got = 0, stop = 0, last = 0, bad = 0; long bytes = 0, big = 0; double t0 = now(), idle = t0, lat = 0, feed = 0; static double at[1 << 16];
	if (!n) return 0; /* only what the firmware asks for */
	while (!last) {
		if (sent < n) for (unsigned i = 0; i < cnt[0] && sent < n; i++) if (!busy[i] && (!pace || now() >= t0 + (double) sent / fps)) { double a = now();
			if (fi) for (int pl = 0, y; pl < 2; pl++) for (y = 0; y < (pl ? h / 2 : h); y++) { uint8_t *d = map[0][i] + (pl ? stride * lines : 0) + y * stride; if (fread(d, 1, w << ten, fi) != (size_t) (w << ten)) { rewind(fi); if (fread(d, 1, w << ten, fi) != (size_t) (w << ten)) DIE("read"); } }
			feed += now() - a; struct v4l2_plane pl = { .bytesused = stride * lines * 3 / 2, .length = len[0][i] }; struct v4l2_buffer b = { .index = i, .type = OUT, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &pl, .flags = V4L2_BUF_FLAG_TIMESTAMP_COPY }; int64_t us = (int64_t) sent * 1000000 / fps; b.timestamp.tv_sec = us / 1000000; b.timestamp.tv_usec = us % 1000000; if (ioctl(fd, VIDIOC_QBUF, &b)) DIE("queue raw"); at[sent & 0xffff] = now(); busy[i] = 1; sent++; }
		if (sent == n && !stop) { struct v4l2_encoder_cmd c = { .cmd = V4L2_ENC_CMD_STOP }; stop = ioctl(fd, VIDIOC_ENCODER_CMD, &c) ? 2 : 1; } /* 2: the driver of 7.1.0-op6t1 refuses, count the frames instead */
		if (stop == 2 && (got + bad >= n || now() - idle > 1)) { last = 1; break; }
		struct pollfd pf = { fd, POLLIN | POLLOUT, 0 }; poll(&pf, 1, pace ? 2 : 100);
		for (;;) { struct v4l2_plane pl = { 0 }; struct v4l2_buffer b = { .type = OUT, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &pl }; if (ioctl(fd, VIDIOC_DQBUF, &b)) break; busy[b.index] = 0; idle = now(); }
		for (;;) { struct v4l2_plane pl = { 0 }; struct v4l2_buffer b = { .type = CAP, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &pl }; if (ioctl(fd, VIDIOC_DQBUF, &b)) { if (errno == EPIPE) last = 1; break; } idle = now(); long k = (long) pl.bytesused - pl.data_offset;
			if (b.flags & V4L2_BUF_FLAG_ERROR) bad++; if (k > 0) { if (got < n) lat += now() - at[got & 0xffff]; got++; bytes += k; if (k > big) big = k; if (fo) fwrite(map[1][b.index] + pl.data_offset, 1, k, fo); } if (b.flags & V4L2_BUF_FLAG_LAST) { last = 1; break; } pl.bytesused = 0; pl.length = len[1][b.index]; if (ioctl(fd, VIDIOC_QBUF, &b)) DIE("queue coded"); }
		if (now() - idle > 2) { fprintf(stderr, "stalled: %d in, %d out\n", sent, got); break; }
	}
	double dt = now() - t0;
	printf("%s%s %dx%d@%d rc=%s bf=%d: %d in, %d out, %d errors, %.1f fps (%.1f without reading the file), %.2f Mbit/s, biggest %ld of %u, %.1f ms in the encoder, raw %u stride %d lines %d\n", stop == 2 ? "[no STOP] " : "", codec, w, h, fps, rc, bf, sent, got, bad, n / dt, n / (dt - feed), got ? bytes * 8.0 * fps / got / 1e6 : 0, big, len[1][0], got ? lat * 1e3 / got : 0, len[0][0], stride, lines);
	if (fo) fclose(fo); return !(got && last && !bad);
}
