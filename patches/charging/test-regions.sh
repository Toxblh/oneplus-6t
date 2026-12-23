#!/bin/sh
# Проверка на ноутбуке: выбор температурной зоны из qcom_smbx.c (после патча 0003).
# test-regions.sh путь/к/qcom_smbx.c
set -e
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
{
	printf '#include <assert.h>\n#include <limits.h>\n#include <stdio.h>\n'
	sed -n '/^#define SMB_TEMP_HYST/p;/^struct smb_temp_region {/,/^};/p;/^#define SMB_REGION/p;/^static const struct smb_temp_region/,/^};/p;/^static int smb_pick_region/,/^}/p' "$1"
	cat <<'C'
int main(void)
{
	static const struct { int t, cur, r; } k[] = {
		{250,5,5}, {449,5,5}, {450,5,6}, {440,6,6}, {429,6,5}, {530,6,7}, {515,7,7}, {505,7,6},
		{-31,5,0}, {-20,0,0}, {-9,0,1}, {49,5,2}, {60,2,2}, {70,2,3}, {159,5,4}, {170,4,4},
		{181,4,5}, {INT_MAX-1,5,7}, {300,7,5}, {300,0,5},
	};
	for (unsigned i = 0; i < sizeof(k) / sizeof(*k); i++) {
		int r = smb_pick_region(k[i].t, k[i].cur);
		if (r != k[i].r) { printf("FAIL t=%d cur=%d: %d, want %d\n", k[i].t, k[i].cur, r, k[i].r); return 1; }
	}
	/* hysteresis never allows more current than the real temperature does */
	for (int c = 0; c < 8; c++)
		for (int t = -400; t < 900; t++) {
			int n = 0;
			while (t >= smb_temp_regions[n].below) n++;
			assert(smb_temp_regions[smb_pick_region(t, c)].fcc_ua <= smb_temp_regions[n].fcc_ua);
		}
	puts("ok");
}
C
} > "$T/t.c"
${CC:-gcc} -Wall -o "$T/t" "$T/t.c" && "$T/t"
