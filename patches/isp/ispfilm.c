/* ISP -> encoder without the GPU and without a copy: the ISP writes into the encoder's own buffers.
 * ispfilm VIDEO SECONDS FPS OUT.h264   (cap.sh with SETUP=1 OH=1088 sets the rest) */
#include "video.c"
int main(int c, char **a)
{
	if (c < 5) return 1; gst_init(NULL, NULL); const int fps = atoi(a[3]); Encoder *e = enc_new(1920, 1080, fps, fps > 30 ? 30000000 : 20000000); if (!e) return 1; FILE *o = fopen(a[4], "wb");
	int v = open(a[1], O_RDWR | O_NONBLOCK); struct v4l2_format f = { .type = CAPTURE }; f.fmt.pix_mp.width = 1920; f.fmt.pix_mp.height = e->chroma / e->stride; f.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_NV12; f.fmt.pix_mp.num_planes = 1; if (ioctl(v, VIDIOC_S_FMT, &f)) { perror("fmt"); return 1; }
	printf("buffers: %u of the encoder, %u of the ISP, stride %d %d, chroma at row %d\n", e->size, f.fmt.pix_mp.plane_fmt[0].sizeimage, e->stride, f.fmt.pix_mp.plane_fmt[0].bytesperline, e->chroma / e->stride); if (e->stride != (int) f.fmt.pix_mp.plane_fmt[0].bytesperline || e->size < f.fmt.pix_mp.plane_fmt[0].sizeimage) return 1;
	struct v4l2_requestbuffers r = { .count = NF, .type = CAPTURE, .memory = V4L2_MEMORY_DMABUF }; if (ioctl(v, VIDIOC_REQBUFS, &r)) { perror("reqbufs"); return 1; }
#define GIVE(I) do { const int i_ = (I); struct v4l2_plane p = { .length = e->size, .m.fd = e->dma[i_] }; struct v4l2_buffer b = { .index = i_, .type = CAPTURE, .memory = V4L2_MEMORY_DMABUF, .length = 1, .m.planes = &p }; if (ioctl(v, VIDIOC_QBUF, &b)) { perror("qbuf"); return 1; } } while (0)
	for (int i = 0; i < NF; i++) GIVE(i); int t = CAPTURE; if (ioctl(v, VIDIOC_STREAMON, &t)) { perror("streamon"); return 1; }
	const gint64 end = g_get_monotonic_time() + atof(a[2]) * 1e6; int in = 0, out = 0; guint64 bytes = 0; guint seq = 0, first = 0, inside = 0;
	while (g_get_monotonic_time() < end || inside) {
		struct pollfd p[2] = { { v, POLLIN }, { e->fd, inside ? POLLIN | POLLOUT : 0 } }; if (poll(p, 2, 500) <= 0) { puts("stuck"); break; }
		for (;;) { struct v4l2_plane pl = { 0 }; struct v4l2_buffer b = { .type = CAPTURE, .memory = V4L2_MEMORY_DMABUF, .length = 1, .m.planes = &pl }; if (ioctl(v, VIDIOC_DQBUF, &b)) break; if (!in) first = b.sequence; seq = b.sequence; if (g_get_monotonic_time() >= end) continue;
			struct v4l2_plane q = { .bytesused = e->size, .length = e->size }; struct v4l2_buffer n = { .index = b.index, .type = OUT, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &q, .timestamp = b.timestamp, .flags = V4L2_BUF_FLAG_TIMESTAMP_COPY }; if (ioctl(e->fd, VIDIOC_QBUF, &n)) { perror("encoder"); return 1; } in++; inside++; }
		for (;;) { struct v4l2_plane q = { 0 }; struct v4l2_buffer b = { .type = OUT, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &q }; if (ioctl(e->fd, VIDIOC_DQBUF, &b)) break; GIVE(b.index); }
		for (;;) { struct v4l2_plane q = { 0 }; struct v4l2_buffer b = { .type = CAPTURE, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &q }; if (ioctl(e->fd, VIDIOC_DQBUF, &b)) break; fwrite(e->coded[b.index] + q.data_offset, 1, q.bytesused - q.data_offset, o); bytes += q.bytesused; out++; inside--; enc_queue_coded(e, b.index); }
	}
	ioctl(v, VIDIOC_STREAMOFF, &t); printf("%d frames in, %d out, %u lost, %.1f Mbit/s\n", in, out, seq - first + 1 - in, bytes * 8e-6 / atof(a[2])); close(v); enc_free(e); fclose(o); return 0;
}
