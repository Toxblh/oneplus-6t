// SPDX-License-Identifier: GPL-2.0
/*
 * Marks in console-ramoops around every step that takes power from the camera or gives it back:
 *   cam> gdsc_disable titan_top_gdsc        entered
 *   cam< gdsc_disable 0                     left, with what it returned
 * After a hang and a warm reset the last "cam>" without its "cam<" is the step that did not end. Kernel warnings
 * go to console-ramoops with kernel.printk = 5. Lines only when the camera is opened or closed, none in between.
 */
#include <linux/kprobes.h>
#include <linux/module.h>
#include <linux/pm_domain.h>
#include <linux/ptrace.h>

static int enter(struct kretprobe_instance *ri, struct pt_regs *regs);
static int leave(struct kretprobe_instance *ri, struct pt_regs *regs);

#define STEP(s) { .kp.symbol_name = s, .entry_handler = enter, .handler = leave }
static struct kretprobe step[] = {
	STEP("gdsc_disable"), STEP("gdsc_enable"),	/* these two print the name of the domain */
	STEP("qcom_camss:vfe_get"), STEP("qcom_camss:vfe_put"), STEP("qcom_camss:vfe_reset"),
	STEP("qcom_camss:csid_set_power"), STEP("qcom_camss:csiphy_set_power"),
	STEP("qcom_camss:camss_runtime_suspend"), STEP("qcom_camss:camss_runtime_resume"),
	STEP("i2c_qcom_cci:cci_suspend_runtime"), STEP("i2c_qcom_cci:cci_resume_runtime"),
	STEP("imx519:imx519_power_off"),
	STEP("icp_ipe:icp_power_on"), STEP("icp_ipe:icp_shutdown"), STEP("icp_ipe:icp_power_off"),
};
static bool on[ARRAY_SIZE(step)];

static const char *name(struct kretprobe *rp)
{
	const char *s = strchr(rp->kp.symbol_name, ':');

	return s ? s + 1 : rp->kp.symbol_name;
}

static int enter(struct kretprobe_instance *ri, struct pt_regs *regs)
{
	struct kretprobe *rp = get_kretprobe(ri);
	const char *what = "";

	if (!rp)
		return 1;
	if (rp < step + 2) {
		what = ((struct generic_pm_domain *)regs_get_kernel_argument(regs, 0))->name;
		/* the GPU and the screen do this all the time */
		if (!strstarts(what, "titan") && !strstarts(what, "ife") &&
		    !strstarts(what, "ipe") && !strstarts(what, "bps"))
			return 1;
	}
	pr_warn("cam> %s %s\n", name(rp), what);
	return 0;
}

static int leave(struct kretprobe_instance *ri, struct pt_regs *regs)
{
	struct kretprobe *rp = get_kretprobe(ri);

	if (rp)
		pr_warn("cam< %s %d\n", name(rp), (int)regs_return_value(regs));
	return 0;
}

static int __init steps_init(void)
{
	unsigned int i, n = 0;

	for (i = 0; i < ARRAY_SIZE(step); i++) {
		int ret = register_kretprobe(&step[i]);

		on[i] = !ret;
		n += on[i];
		if (ret)
			pr_warn("op6t_steps: %s: %d\n", step[i].kp.symbol_name, ret);
	}
	pr_info("op6t_steps: %u of %zu steps are marked\n", n, ARRAY_SIZE(step));
	return n ? 0 : -ENOENT;
}

static void __exit steps_exit(void)
{
	for (unsigned int i = 0; i < ARRAY_SIZE(step); i++)
		if (on[i])
			unregister_kretprobe(&step[i]);
}

module_init(steps_init);
module_exit(steps_exit);
MODULE_DESCRIPTION("Marks of the power steps of the camera in ramoops");
MODULE_LICENSE("GPL");
