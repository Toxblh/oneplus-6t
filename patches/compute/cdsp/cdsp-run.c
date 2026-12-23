/* Test of the cDSP (HVX) from Linux, started by hexagonrpcd -p (see run.sh):
 *  - a quantized convolution through Qualcomm's signed hexagon_nn module, result checked on the CPU;
 *  - with HVX_SO=FILE: our own code (hvx-blur.c), which the DSP loads only when it is signed. */
#include <arm_neon.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <misc/fastrpc.h>
#include <libhexagonrpc/handle.h>
#include <libhexagonrpc/session.h>

#define SC(m, in, out) ((m) << 24 | (in) << 16 | (out) << 8)
#define ARG(p, l) { .ptr = (uint64_t)(uintptr_t)(p), .length = (l), .fd = -1 }

static int fd;
static uint32_t hdl;

static int invoke(uint32_t sc, struct fastrpc_invoke_args *a)
{
	struct fastrpc_invoke i = { .handle = hdl, .sc = sc, .args = (uint64_t)(uintptr_t)a };
	return ioctl(fd, FASTRPC_IOCTL_INVOKE, &i) ? (errno ? errno : -1) : 0;
}

static void dsp_log(void)
{
	char buf[1024] = "";
	uint32_t n = sizeof(buf), got = 0;
	struct fastrpc_invoke_args a[] = { ARG(&n, 4), ARG(&got, 4), ARG(buf, sizeof(buf)) };

	if (!invoke(SC(6, 1, 2), a) && got)
		printf("DSP: %.*s\n", (int)(got < n ? got : n), buf);
}

static double now(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}

static uint8_t *dmabuf(size_t size, int *bfd)
{
	struct fastrpc_alloc_dma_buf b = { .size = size };
	void *p;

	if (ioctl(fd, FASTRPC_IOCTL_ALLOC_DMA_BUFF, &b))
		return perror("dma buffer"), NULL;
	p = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, b.fd, 0);
	*bfd = b.fd;
	return p == MAP_FAILED ? NULL : p;
}

static void neon(const uint8_t *in, uint8_t *out, int w, int h)
{
	for (int y = 0; y < h; y++) {
		const uint8_t *b = in + y * w, *a = y ? b - w : b, *c = y < h - 1 ? b + w : b;
		uint8x16_t prev = vdupq_n_u8(0), next;
		uint8x16_t cur = vrhaddq_u8(vrhaddq_u8(vld1q_u8(a), vld1q_u8(c)), vld1q_u8(b));

		for (int x = 0; x < w; x += 16) {
			next = x + 16 < w ? vrhaddq_u8(vrhaddq_u8(vld1q_u8(a + x + 16), vld1q_u8(c + x + 16)),
						       vld1q_u8(b + x + 16)) : vdupq_n_u8(0);
			vst1q_u8(out + y * w + x, vrhaddq_u8(vrhaddq_u8(vextq_u8(prev, cur, 15),
									vextq_u8(cur, next, 1)), cur));
			prev = cur;
			cur = next;
		}
	}
}

static int bench(uint32_t mod, uint32_t sym, int w, int h, int reps)
{
	size_t n = (size_t)w * h;
	int ifd, ofd, ret;
	uint8_t *in = dmabuf(n, &ifd), *out = dmabuf(n, &ofd), *src = malloc(n), *ref = malloc(n);
	uint32_t stats[32] = { 0 }, prim[5] = { mod, sym, 1, 2, 3 }, inlen = n, outlen[2] = { n, sizeof(stats) };
	uint64_t scalars[3] = { w, h, reps };
	double t0, rpc, cpu;

	if (!in || !out || !src || !ref)
		return 1;
	for (size_t i = 0; i < n; i++)
		src[i] = i * 2654435761u >> 24;
	memcpy(in, src, n);
	memset(out, 0, n);
	struct fastrpc_invoke_args a[] = {
		ARG(prim, sizeof(prim)), ARG(&inlen, 4), ARG(in, n), ARG(outlen, 8), ARG(scalars, sizeof(scalars)),
		ARG(out, n), ARG(stats, sizeof(stats)) };
	a[2].fd = ifd;
	a[5].fd = ofd;
	t0 = now();
	ret = invoke(SC(4, 5, 2), a);
	rpc = now() - t0;
	if (ret) {
		printf("run failed: %d (%s), hvx_lock %d\n", ret, strerror(ret), (int)stats[1]);
		dsp_log();
		return 1;
	}
	neon(src, ref, w, h);
	t0 = now();
	for (int r = 0; r < reps; r++)
		neon(src, ref, w, h);
	cpu = now() - t0;
	ret = memcmp(out, ref, n);
	printf("%dx%d x%d: cDSP %.2f ms (with RPC %.2f), NEON one core %.2f ms, result %s\n", w, h, reps,
	       stats[0] / 1e3, rpc, cpu, ret ? "DIFFERS" : "identical");
	return !!ret;
}

/* --- hexagon_nn: method numbers and structures from the public nnlib interface/hexagon_nn.api --- */
struct nn_in { uint32_t src, idx; };
struct nn_out { uint32_t rank, max[8], elsize; int32_t zero; float step; };
enum { NN_CONFIG, NN_INIT = 4, NN_GETLOG = 7, NN_NODE, NN_CONST, NN_PREPARE = 12, NN_EXECUTE, NN_TEARDOWN,
       NN_POWER = 18, NN_CYCLES = 22, NN_VERSION, NN_OP_ID };
enum { PAD_NA, PAD_SAME, PAD_VALID };

static uint32_t graph;

static int nn_word(int method, uint32_t v)
{
	struct fastrpc_invoke_args a = ARG(&v, 4);
	return invoke(SC(method, 1, 0), &a);
}

static uint32_t nn_op(const char *name)
{
	uint32_t len = strlen(name) + 1, id = 0;
	struct fastrpc_invoke_args a[] = { ARG(&len, 4), ARG(name, len), ARG(&id, 4) };

	if (invoke(SC(NN_OP_ID, 2, 1), a))
		printf("no operation %s\n", name);
	return id;
}

static int nn_const(uint32_t id, const uint32_t dim[4], const void *data, uint32_t len)
{
	uint32_t p[] = { graph, id, dim[0], dim[1], dim[2], dim[3], len };
	struct fastrpc_invoke_args a[] = { ARG(p, sizeof(p)), ARG(data, len) };
	return invoke(SC(NN_CONST, len ? 2 : 1, 0), a);
}

static int nn_node(uint32_t id, const char *op, int pad, const struct nn_in *in, uint32_t nin,
		   const struct nn_out *out, uint32_t nout)
{
	uint32_t p[] = { graph, id, nn_op(op), pad, nin, nout };
	struct fastrpc_invoke_args a[] = { ARG(p, sizeof(p)), ARG(in, nin * sizeof(*in)), ARG(out, nout * sizeof(*out)) };
	return invoke(SC(NN_NODE, 3, 0), a);
}

static uint64_t nn_cycles(void)
{
	uint32_t c[2] = { 0 };
	struct fastrpc_invoke_args a[] = { ARG(&graph, 4), ARG(c, 8) };
	return invoke(SC(NN_CYCLES, 1, 1), a) ? 0 : (uint64_t)c[1] << 32 | c[0];
}

/* 3x3 convolution, 32 -> 32 channels, 64x64 input without padding, all zero points are 0.
 * Plain: 32-bit sums, must match the CPU exactly. Fused (with bias and scaling to 8 bits): the fast HVX path, +-1. */
#define S 64
#define O (S - 2)
#define C 32
static uint8_t in[S * S * C], filt[3 * 3 * C * C];
static int32_t ref[O * O * C];

static int nn_conv(int fused, uint32_t runs)
{
	static const uint32_t one[4] = { 1, 1, 1, 1 }, fdim[4] = { 3, 3, C, C }, bdim[4] = { 1, 1, 1, C };
	static const float zero = 0, top = 255, outmax = 8e6;
	static const int32_t bias[C];
	static union { int32_t w[O * O * C]; uint8_t b[O * O * C]; } out;
	const uint32_t outlen = fused ? sizeof(out.b) : sizeof(out.w);
	const struct nn_out oin = { 4, { 1, S, S, C }, 1 }, oconv[3] = { { 4, { 1, O, O, C }, fused ? 1 : 4 },
		{ 4, { 1, 1, 1, 1 }, 4 }, { 4, { 1, 1, 1, 1 }, 4 } };
	const struct nn_in iconv[] = { { 1 }, { 10 }, { 11 }, { 12 }, { 11 }, { 12 }, { 13 },
				       { 14 }, { 11 }, { 12 }, { 11 }, { 15 } }, iout = { 2 };
	uint32_t dims[5] = { 0 }, bad = 0, p[7] = { 0, 1, S, S, C, sizeof(in), outlen };
	struct fastrpc_invoke_args g = ARG(&graph, 4), a[] = { ARG(p, sizeof(p)), ARG(in, sizeof(in)),
							      ARG(dims, sizeof(dims)), ARG(&out, outlen) };
	double t = 0, mac = O * O * C * C * 9 / 1e6;
	int ret = invoke(SC(NN_INIT, 0, 1), &g);

	p[0] = graph;
	ret = ret || nn_const(10, fdim, filt, sizeof(filt)) || nn_const(11, one, &zero, 4) || nn_const(12, one, &top, 4) ||
	      nn_const(13, one, &zero, 4) || nn_const(14, bdim, bias, sizeof(bias)) || nn_const(15, one, &outmax, 4) ||
	      nn_node(1, "INPUT", PAD_NA, NULL, 0, &oin, 1) ||
	      nn_node(2, fused ? "Supernode_8x8p32to8" : "QuantizedConv2d_8x8to32", PAD_VALID, iconv, fused ? 12 : 7, oconv, 3) ||
	      nn_node(3, "OUTPUT", PAD_NA, &iout, 1, NULL, 0) || nn_word(NN_PREPARE, graph) ||
	      invoke(SC(NN_EXECUTE, 2, 2), a);
	if (!ret) {
		t = now();
		for (uint32_t r = 0; r < runs && !ret; r++)
			ret = invoke(SC(NN_EXECUTE, 2, 2), a);
		t = (now() - t) / runs;
	}
	if (ret) {
		char log[2048] = "";
		uint32_t q[2] = { graph, sizeof(log) };
		struct fastrpc_invoke_args l[] = { ARG(q, 8), ARG(log, sizeof(log)), ARG(log, sizeof(log)) };

		invoke(SC(NN_GETLOG, 2, 1), l);
		printf("convolution failed: %d\n%.2000s\n", ret, log);
	} else {
		for (int i = 0; i < O * O * C; i++) {
			long want = ref[i] * 255.0 / outmax + 0.5;

			bad += fused ? labs((want > 255 ? 255 : want) - out.b[i]) > 1 : ref[i] != out.w[i];
		}
		printf("%s convolution %.1f M multiplications: %.2f ms with RPC = %.1f GMAC/s, %.1f M DSP cycles, %u wrong of %d\n",
		       fused ? "fused" : "plain", mac, t, mac / 1e3 / t * 1e3, nn_cycles() / 1e6, bad, O * O * C);
	}
	nn_word(NN_TEARDOWN, graph);
	return ret || bad;
}

static int nn_test(void)
{
	uint32_t ver = 0;
	struct fastrpc_invoke_args v = ARG(&ver, 4);
	char err[256] = "";
	double t;
	int ret;

	if (hexagonrpc_open(fd, "hexagon_nn", &hdl, sizeof(err), err))
		return printf("cannot open hexagon_nn: %s\n", err), 1;
	t = now();
	for (int i = 0; i < 1000; i++)
		invoke(SC(NN_VERSION, 0, 1), &v);
	printf("hexagon_nn version %x, empty call %.0f us\n", ver, now() - t);
	for (size_t i = 0; i < sizeof(in); i++)
		in[i] = i * 2654435761u >> 24;
	for (size_t i = 0; i < sizeof(filt); i++)
		filt[i] = i * 40503u >> 7;
	t = now();
	for (int y = 0; y < O; y++)
		for (int x = 0; x < O; x++)
			for (int k = 0; k < 9; k++)
				for (int i = 0; i < C; i++)
					for (int c = 0; c < C; c++)
						ref[(y * O + x) * C + c] += in[((y + k / 3) * S + x + k % 3) * C + i] *
									    filt[(k * C + i) * C + c];
	printf("same convolution on one CPU core, plain C: %.1f ms\n", now() - t);
	ret = invoke(SC(NN_CONFIG, 0, 0), NULL) || nn_word(NN_POWER, 0);	/* 0 = full speed */
	ret = ret || nn_conv(0, 5) || nn_conv(1, 200);
	nn_word(NN_POWER, 255);
	hexagonrpc_close(fd, hdl);
	return ret;
}

int main(void)
{
	const char *so = getenv("HVX_SO");
	char err[256] = "";
	unsigned char *code;
	uint32_t mod = 0, sym = 0, mode = 2;
	int ret;
	long len;
	FILE *f;

	setvbuf(stdout, NULL, _IOLBF, 0);
	fd = hexagonrpc_fd_from_env();
	if (fd < 0)
		return fprintf(stderr, "start me through hexagonrpcd -p\n"), 1;
	sleep(1);	/* let hexagonrpcd start serving files first */
	ret = nn_test();
	if (!so)
		goto done;
	if (hexagonrpc_open(fd, "halide_hexagon_remote", &hdl, sizeof(err), err))
		return printf("cannot open halide_hexagon_remote: %s\n", err), 1;

	f = fopen(so, "rb");
	if (!f)
		return perror(so), 1;
	fseek(f, 0, SEEK_END);
	len = ftell(f);
	rewind(f);
	code = malloc(len);
	if (fread(code, 1, len, f) != (size_t)len)
		return 1;
	fclose(f);
	{
		char soname[] = "hvx-blur.so";
		uint32_t p[2] = { sizeof(soname), len };
		struct fastrpc_invoke_args a[] = { ARG(p, 8), ARG(soname, sizeof(soname)), ARG(code, len), ARG(&mod, 4) };
		ret = invoke(SC(0, 3, 1), a);
	}
	printf("load own code: %d, module 0x%x\n", ret, mod);
	if (ret) {
		dsp_log();
		goto out;
	}
	{
		char n[] = "op6t_blur";
		uint32_t p[2] = { mod, sizeof(n) };
		struct fastrpc_invoke_args a[] = { ARG(p, 8), ARG(n, sizeof(n)), ARG(&sym, 4) };
		ret = invoke(SC(1, 2, 1), a);
	}
	printf("symbol: %d, 0x%x\n", ret, sym);
	if (ret)
		goto out;
	struct fastrpc_invoke_args p = ARG(&mode, 4);
	for (int id = 8; id <= 9; id++)	/* the id moved between Halide versions; the wrong one is harmless */
		printf("turbo clock request (method %d): %d\n", id, invoke(SC(id, 1, 0), &p));
	ret = bench(mod, sym, 1024, 128, 1) || bench(mod, sym, 1024, 128, 400) || bench(mod, sym, 4096, 3072, 10);
	mode = 0;
	for (int id = 8; id <= 9; id++)
		invoke(SC(id, 1, 0), &p);
out:
	hexagonrpc_close(fd, hdl);
done:
	kill(getppid(), SIGTERM);	/* hexagonrpcd does not leave by itself */
	return ret;
}
