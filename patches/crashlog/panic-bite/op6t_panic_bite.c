// SPDX-License-Identifier: GPL-2.0
/*
 * On a panic let the hardware watchdog reset the phone in 2 s. Its reset is warm and ramoops survives it;
 * the reboot of the panic itself (PS_HOLD) comes out cold on the OnePlus 6T and wipes the log.
 *
 * The same for the power key held for 12 s: the PMIC does that reset by itself, whatever the kernel does, but
 * XBL sets it to type 8, which wipes the memory. Power + volume keeps its hard type: the way out if a warm
 * reset does not bring the phone back. key_warm=0 leaves the key alone, rmmod puts the old type back.
 */
#include <linux/delay.h>
#include <linux/of.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of_platform.h>
#include <linux/panic_notifier.h>
#include <linux/platform_device.h>
#include <linux/regmap.h>

#define WDT_BASE 0x17980000 /* sdm845.dtsi, watchdog@17980000 */
#define WDT_RST  0x04
#define WDT_EN   0x08
#define WDT_BARK 0x10
#define WDT_BITE 0x14
#define HZ_SLEEP 32764

#define KEY_CTL		0x842 /* PM8998 PON, KPDPWR_N_RESET_S2_CTL: the type */
#define KEY_CTL2	0x843 /* bit 7: enabled */
#define KEY_TYPE	0xf
#define KEY_EN		0x80
#define TYPE_WARM	1

static bool key_warm = true;
module_param(key_warm, bool, 0444);
MODULE_PARM_DESC(key_warm, "The reset by the power key held for 12 s keeps the memory (default: yes)");

static void __iomem *wdt;
static struct device *pmic;
static unsigned int key_was;

/* The type may only change while the reset is disabled, and that takes ten cycles of the 32 kHz clock */
static int key_type(unsigned int type)
{
	struct regmap *map = dev_get_regmap(pmic, NULL);
	int ret, err;

	ret = regmap_update_bits(map, KEY_CTL2, KEY_EN, 0);
	if (ret)
		return ret;
	usleep_range(500, 1000);
	ret = regmap_update_bits(map, KEY_CTL, KEY_TYPE, type);
	err = regmap_update_bits(map, KEY_CTL2, KEY_EN, KEY_EN); /* also after an error: never leave it off */
	return ret ?: err;
}

static void key_setup(void)
{
	struct device_node *np = of_find_compatible_node(NULL, NULL, "qcom,pm8998-pon");
	struct platform_device *pon = np ? of_find_device_by_node(np) : NULL;
	struct regmap *map = pon ? dev_get_regmap(pon->dev.parent, NULL) : NULL;
	unsigned int ctl = 0, ctl2 = 0;
	int ret = -ENODEV;

	of_node_put(np);
	if (map)
		ret = regmap_read(map, KEY_CTL, &ctl) ?: regmap_read(map, KEY_CTL2, &ctl2);
	if (!ret && !(ctl2 & KEY_EN))
		ret = -EPERM; /* somebody has switched the reset off, it is not for us to switch it on */
	if (!ret) {
		pmic = get_device(pon->dev.parent);
		key_was = ctl & KEY_TYPE;
		ret = key_type(TYPE_WARM);
		ret = ret ?: regmap_read(map, KEY_CTL, &ctl);
		ret = ret ?: regmap_read(map, KEY_CTL2, &ctl2);
	}
	if (pon)
		put_device(&pon->dev);
	if (ret)
		pr_warn("op6t_panic_bite: reset by the power key not changed: %d\n", ret);
	else
		pr_info("op6t_panic_bite: reset by the power key: type %u, was %u, %s\n", ctl & KEY_TYPE, key_was,
			ctl2 & KEY_EN ? "enabled" : "DISABLED");
}

static int bite(struct notifier_block *nb, unsigned long ev, void *msg)
{
	writel(0, wdt + WDT_EN);
	writel(1, wdt + WDT_RST);
	writel(HZ_SLEEP * 2, wdt + WDT_BARK);
	writel(HZ_SLEEP * 2, wdt + WDT_BITE);
	writel(1, wdt + WDT_EN);
	return NOTIFY_DONE;
}

static struct notifier_block nb = { .notifier_call = bite, .priority = INT_MIN };

static int __init bite_init(void)
{
	if (!of_machine_is_compatible("oneplus,fajita"))
		return -ENODEV;
	wdt = ioremap(WDT_BASE, 0x1000);
	if (!wdt)
		return -ENOMEM;
	if (key_warm) /* without it the module is still of use */
		key_setup();
	return atomic_notifier_chain_register(&panic_notifier_list, &nb);
}

static void __exit bite_exit(void)
{
	atomic_notifier_chain_unregister(&panic_notifier_list, &nb);
	iounmap(wdt);
	if (pmic) {
		key_type(key_was);
		put_device(pmic);
	}
}

module_init(bite_init);
module_exit(bite_exit);
MODULE_DESCRIPTION("Warm resets after a panic and by the power key, ramoops outlives them");
MODULE_LICENSE("GPL");
