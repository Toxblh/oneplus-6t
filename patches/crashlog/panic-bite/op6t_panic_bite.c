// SPDX-License-Identifier: GPL-2.0
/*
 * On a panic let the hardware watchdog reset the phone in 2 s. Its reset is warm and ramoops survives it;
 * the reboot of the panic itself (PS_HOLD) comes out cold on the OnePlus 6T and wipes the log.
 */
#include <linux/of.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/panic_notifier.h>

#define WDT_BASE 0x17980000 /* sdm845.dtsi, watchdog@17980000 */
#define WDT_RST  0x04
#define WDT_EN   0x08
#define WDT_BARK 0x10
#define WDT_BITE 0x14
#define HZ_SLEEP 32764

static void __iomem *wdt;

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
	return atomic_notifier_chain_register(&panic_notifier_list, &nb);
}

static void __exit bite_exit(void)
{
	atomic_notifier_chain_unregister(&panic_notifier_list, &nb);
	iounmap(wdt);
}

module_init(bite_init);
module_exit(bite_exit);
MODULE_DESCRIPTION("Watchdog reset right after a panic, keeps ramoops");
MODULE_LICENSE("GPL");
