/* HVX (128-byte) 3x3 blur for the cDSP, run through Qualcomm's halide_hexagon_remote module.
 * Calling convention: void **args = inputs, outputs, scalars; a buffer is {u64 dev; u8 *host}. */
#include <hexagon_types.h>
#include <hvx_hexagon_protos.h>
#include <hexagon_protos.h>

struct buf { unsigned long long dev; unsigned char *host; };
extern int qurt_hvx_lock(int mode);	/* 1 = 128-byte vectors */
extern int qurt_hvx_unlock(void);
extern unsigned long long HAP_perf_get_time_us(void);

#define avg Q6_Vub_vavg_VubVub_rnd
#define V(p) ((const HVX_Vector *)(p))

/* args: in, out, stats(out, u32[4]), width, height, reps; width is a multiple of 128 */
__attribute__((visibility("default"))) int op6t_blur(void **args)
{
	const unsigned char *in = ((struct buf *)args[0])->host;
	unsigned char *out = ((struct buf *)args[1])->host;
	unsigned int *stats = (unsigned int *)((struct buf *)args[2])->host;
	int w = *(long long *)args[3], h = *(long long *)args[4], reps = *(long long *)args[5];
	int lock = qurt_hvx_lock(1);
	unsigned long long t0;

	stats[1] = lock;
	if (lock)
		return lock;
	t0 = HAP_perf_get_time_us();
	for (int r = 0; r < reps; r++)
		for (int y = 0; y < h; y++) {
			const HVX_Vector *b = V(in + y * w);
			const HVX_Vector *a = y ? b - w / 128 : b, *c = y < h - 1 ? b + w / 128 : b;
			HVX_Vector *o = (HVX_Vector *)(out + y * w);
			HVX_Vector prev = Q6_V_vzero(), cur = avg(avg(a[0], c[0]), b[0]), next;

			if (y + 3 < h)	/* one row, two rows ahead of the lowest input row */
				Q6_l2fetch_AP((void *)(in + (y + 3) * w),
					      ((long long)w << 32) | ((long long)w << 16) | 1);
			for (int x = 0; x < w / 128; x++) {
				next = x + 1 < w / 128 ? avg(avg(a[x + 1], c[x + 1]), b[x + 1]) : Q6_V_vzero();
				o[x] = avg(avg(Q6_V_vlalign_VVR(cur, prev, 1), Q6_V_valign_VVR(next, cur, 1)), cur);
				prev = cur;
				cur = next;
			}
		}
	stats[0] = HAP_perf_get_time_us() - t0;
	stats[2] = 0x4856583;
	qurt_hvx_unlock();
	return 0;
}
