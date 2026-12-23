// SPDX-License-Identifier: GPL-2.0
/*
 * Undo the clock references that ufs_qcom_resume() and cci_resume() leak on every resume, without
 * rebuilding the kernel. Do not load on a kernel that has patches 0070 and 0071.
 * References leaked before the module was loaded: write their number to parameters/ufs or cci
 * (load.sh measures it).
 */
#include <linux/clk.h>
#include <linux/kprobes.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/pm_runtime.h>
#include <linux/workqueue.h>

struct leak {
	const char *name;
	bool (*leaks)(struct device *dev);
	struct device *dev;
	struct clk_bulk_data *clks;
	int num;
	atomic_t refs;
	struct delayed_work work;
	struct kprobe kp;
};

static void drain(struct work_struct *w)
{
	struct leak *l = container_of(to_delayed_work(w), struct leak, work);

	while (atomic_add_unless(&l->refs, -1, 0))
		clk_bulk_disable_unprepare(l->num, l->clks);
}

static int pre(struct kprobe *p, struct pt_regs *regs)
{
	struct leak *l = container_of(p, struct leak, kp);

	if (l->leaks && !l->leaks(l->dev))
		return 0;
	atomic_inc(&l->refs);
	/* the reference is taken after this handler returns */
	mod_delayed_work(system_unbound_wq, &l->work, HZ / 10);
	return 0;
}

static struct leak leak[] = {
	{ .name = "1d84000.ufshc", .kp.symbol_name = "ufs_qcom_resume" },
	{ .name = "ac4a000.cci", .kp.symbol_name = "cci_resume", .leaks = pm_runtime_suspended },
};

static int drain_set(const char *val, const struct kernel_param *kp)
{
	struct leak *l = kp->arg;
	unsigned int n;
	int ret = kstrtouint(val, 0, &n);

	if (ret)
		return ret;
	if (!l->num)	/* only after loading */
		return -ENODEV;
	atomic_add(n, &l->refs);
	mod_delayed_work(system_unbound_wq, &l->work, 0);
	return 0;
}
static const struct kernel_param_ops drain_ops = { .set = drain_set };
module_param_cb(ufs, &drain_ops, &leak[0], 0200);
module_param_cb(cci, &drain_ops, &leak[1], 0200);

static void undo(int n)
{
	while (n--) {
		unregister_kprobe(&leak[n].kp);
		flush_delayed_work(&leak[n].work);
		clk_bulk_put_all(leak[n].num, leak[n].clks);
		put_device(leak[n].dev);
	}
}

static int __init clkfix_init(void)
{
	int i, ret;

	for (i = 0; i < ARRAY_SIZE(leak); i++) {
		struct leak *l = &leak[i];

		INIT_DELAYED_WORK(&l->work, drain);
		l->dev = bus_find_device_by_name(&platform_bus_type, NULL, l->name);
		if (!l->dev) {
			ret = -ENODEV;
			goto err;
		}
		l->num = clk_bulk_get_all(l->dev, &l->clks);
		if (l->num <= 0) {
			put_device(l->dev);
			ret = l->num ?: -ENOENT;
			goto err;
		}
		l->kp.pre_handler = pre;
		ret = register_kprobe(&l->kp);
		if (ret) {
			clk_bulk_put_all(l->num, l->clks);
			put_device(l->dev);
			goto err;
		}
	}
	return 0;
err:
	undo(i);
	return ret;
}
module_init(clkfix_init);

static void __exit clkfix_exit(void)
{
	undo(ARRAY_SIZE(leak));
}
module_exit(clkfix_exit);

MODULE_DESCRIPTION("Undo clock references leaked on resume by ufs-qcom and i2c-qcom-cci");
MODULE_LICENSE("GPL");
