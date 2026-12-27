// SPDX-License-Identifier: GPL-2.0
/*
 * Host check of icp-ipe.h, the part of the driver that reads untrusted recipes.
 *   cc -Wall -Wextra -fsanitize=address,undefined -I.. test-frame.c -o t
 *   ./t                 self-test: a small recipe passes, damaged ones do not, nothing is overrun
 *   ./t RECIPE          the same with a real recipe
 *   ./t RECIPE OUT      also write recipe+array+frame as the firmware would see them, for the emulator
 */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../icp-ipe.h"

static const struct ipe_layout L = {
	.cores = 2, .frame = 0x7a00000, .array = 0x7a10000, .recipe = 0x7a40000,
	.scratch = 0x7b00000, .scratch_size = 0x10000, .cdm = 0x7c00000, .cdm_size = IPE_CDM_MAX
};

static int check(const void *from, unsigned int size)
{
	void *b = malloc(size);		/* exact size, so that the sanitizer sees any overrun */
	__u32 addr[IPE_PORTS] = { 0 }, frame[IPE_FRAME_SIZE / 4], array[IPE_ARRAY_MAX / 4];
	int ret;

	memcpy(b, from, size);
	ret = ipe_recipe_check(b, size);
	assert(ret || !memcmp(b, from, size));	/* checking changes nothing */
	if (!ret)
		ipe_frame_build(frame, array, b, &L, addr, 1);
	free(b);
	return ret;
}

int main(int argc, char **argv)
{
	static char b[IPE_RECIPE_MAX], c[IPE_RECIPE_MAX];
	struct ipe_recipe *r = (void *)b;
	unsigned int n, i, bad = 0;
	FILE *f;

	if (argc > 1) {
		f = fopen(argv[1], "rb");
		n = f ? fread(b, 1, sizeof(b), f) : 0;
	} else {
		__u32 *w = (__u32 *)(b + 0xf00);
		struct ipe_prog *p = (void *)(b + 0xec8);

		n = 0x1000;
		*r = (struct ipe_recipe){ IPE_RECIPE_MAGIC, 1, n, 40, 40 + IPE_CFGIO_SIZE, 0xefc, 4, 64, 0xec8, 2 };
		for (i = 0; i <= 8; i += 8)
			*ipe_port(b, i) = (struct ipe_image){ IPE_FMT_LINEAR_NV12, 64, 64, { 0 }, { { 64, 64 }, { 64, 32 } }, { 0 } };
		p[0] = (struct ipe_prog){ IPE_SET_TF_FULL, 19, 0xf00, 16 };
		p[1] = (struct ipe_prog){ IPE_SET_ICA1, 9, 0xf10, 12 };
		w[0] = 3 << 24 | 2; w[1] = 0x2e68;
		w[4] = 1 << 24 | 15; w[5] = 0xf20; w[6] = 0x1208 | 1 << 24;
	}
	i = check(b, n);
	if (i)
		return printf("rejected: %d\n", (int)i), 1;

	/* a bus or CDM register, a jump, a table outside, truncation */
	if (argc == 1) {
		__u32 *w = (__u32 *)(b + 0xf00), was;

#define TRY(where, value) (was = (where), (where) = (value), i = check(b, n), (where) = was, assert(i))
		TRY(w[1], 0x58); TRY(w[1], 0x9000 - 4); TRY(w[0], 5 << 24 | 2); TRY(w[0], 3 << 24 | 3);
		TRY(w[5], n - 8); TRY(w[5], 0xfffffff0); TRY(r->size, n - 4); TRY(r->strip_size, 0xfffffffc);
		TRY(r->nprogs, 33); TRY(((struct ipe_prog *)(b + 0xec8))[1].off, 0xf00);
		TRY(ipe_port(b, 8)->plane[0].stride, 32); TRY(ipe_port(b, 4)->format, 19);
	}
	/* noise: whatever passes must also build without touching anything outside */
	srand(1);
	for (i = 0; i < 300000; i++) {
		int k = 1 + rand() % 3;

		memcpy(c, b, n);
		while (k--) {
			unsigned int at = rand() % 3 ? rand() % n : rand() % 40u;

			if (rand() % 2 && r->nprogs)
				at = r->progs + rand() % (n - r->progs);
			c[at] = rand();
		}
		bad += !!check(c, n);
	}
	printf("ok, %u of 300000 damaged recipes rejected\n", bad);

	if (argc > 2) {
		static char out[0x50000];
		__u32 addr[IPE_PORTS], a = 0x10c00000;

		for (i = 0; i < IPE_PORTS; i++) {
			struct ipe_image *im = ipe_port(b, i);

			addr[i] = a;
			if (im->format)
				a += (ipe_image_size(im) + 0xfffff) & ~0xfffff;
		}
		ipe_frame_build(out, out + 0x10000, b, &L, addr, 7);
		f = fopen(argv[2], "wb");
		fwrite(b, 1, sizeof(b), f);
		fwrite(out, 1, 0x20000, f);
		fclose(f);
	}
	return 0;
}
