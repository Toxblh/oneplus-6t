// SPDX-License-Identifier: GPL-2.0
/*
 * One-shot, read-only: which USB-C audio switch does this OnePlus 6T have?
 * Turns i2c7 (se7) on through a live device tree changeset, reads the device
 * ID of 0x42 the way the OnePlus kernel does, turns the bus off again.
 * Never stays loaded: insmod always ends in -ENODEV, the answer is in dmesg.
 */
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/regmap.h>
#include <linux/soc/qcom/smem.h>

#define BUS	"/soc@0/geniqup@8c0000/i2c@89c000"
#define PMI_GPIO	"/soc@0/spmi@c440000/pmic@2/gpio@c000"
#define FSA	0x42

static int rd(struct i2c_adapter *a, u8 reg, u8 *val)
{
	struct i2c_msg m[] = {
		{ .addr = FSA, .len = 1, .buf = &reg },
		{ .addr = FSA, .flags = I2C_M_RD, .len = 1, .buf = val },
	};
	int ret = i2c_transfer(a, m, 2);

	return ret == 2 ? 0 : ret < 0 ? ret : -EIO;
}

/* PMI8998 GPIO 6 and 10: subtype (which supplies exist) and current setup */
static void show_pmic_gpios(void)
{
	struct device_node *np = of_find_node_by_path(PMI_GPIO);
	struct platform_device *pdev = np ? of_find_device_by_node(np) : NULL;
	struct regmap *map = pdev ? dev_get_regmap(pdev->dev.parent, NULL) : NULL;
	static const u8 pin[] = { 6, 10 }, reg[] = { 0x05, 0x08, 0x40, 0x41, 0x42, 0x44, 0x45, 0x46 };
	unsigned int v;
	int i, j;

	for (i = 0; map && i < ARRAY_SIZE(pin); i++)
		for (j = 0; j < ARRAY_SIZE(reg); j++)
			if (!regmap_read(map, 0xc000 + (pin[i] - 1) * 0x100 + reg[j], &v))
				pr_info("usbc-audio: pmi gpio%u reg %02x = %02x\n", pin[i], reg[j], v);
	if (pdev)
		put_device(&pdev->dev);
	of_node_put(np);
}

static int __init usbc_audio_probe_init(void)
{
	/* OnePlus SMEM_PROJECT_INFO: char name[8]; u32 hw_version; the rest is private */
	struct { char name[8]; __le32 hw; } __packed *pi;
	struct of_changeset cs;
	struct device_node *np;
	struct i2c_adapter *a;
	size_t len = 0;
	u8 v, r;
	int ret;

	pi = qcom_smem_get(QCOM_SMEM_HOST_ANY, 136, &len);
	if (!IS_ERR(pi) && len >= sizeof(*pi))
		pr_info("usbc-audio: project %.8s hw_version %u\n", pi->name, le32_to_cpu(pi->hw));
	else
		pr_info("usbc-audio: no project info (%ld)\n", IS_ERR(pi) ? PTR_ERR(pi) : (long)len);

	show_pmic_gpios();

	np = of_find_node_by_path(BUS);
	if (!np || of_device_is_available(np)) {
		of_node_put(np);
		pr_err("usbc-audio: bus node missing or already in use\n");
		return -ENODEV;
	}

	of_changeset_init(&cs);
	ret = of_changeset_update_prop_string(&cs, np, "status", "okay");
	if (!ret)
		ret = of_changeset_apply(&cs);
	if (ret) {
		pr_err("usbc-audio: changeset: %d\n", ret);
		goto out;
	}

	a = of_get_i2c_adapter_by_node(np);
	if (a) {
		ret = rd(a, 0, &v);
		if (ret) {
			pr_info("usbc-audio: nothing at 0x42 (%d): GPIO switch board\n", ret);
		} else {
			pr_info("usbc-audio: 0x42 id %#04x%s\n", v, v == 0x09 ? " = FSA4480" : "");
			for (r = 1; v == 0x09 && r <= 0x1d; r++) {
				u8 x;

				if (!rd(a, r, &x))
					pr_info("usbc-audio: reg %02x = %02x\n", r, x);
			}
		}
		i2c_put_adapter(a);
	} else {
		pr_err("usbc-audio: i2c7 did not come up\n");
	}

	ret = of_changeset_revert(&cs);
	if (ret)
		pr_err("usbc-audio: revert: %d\n", ret);
out:
	of_changeset_destroy(&cs);
	of_node_put(np);
	return -ENODEV;
}
module_init(usbc_audio_probe_init);

MODULE_DESCRIPTION("OnePlus 6T USB-C audio switch identification");
MODULE_LICENSE("GPL");
