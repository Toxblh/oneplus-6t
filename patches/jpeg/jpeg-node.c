// SPDX-License-Identifier: GPL-2.0
/*
 * Adds the JPEG encoder node of jpeg.dtsi to the running system, so that the driver can be tried with
 * the device tree the phone booted with. Not needed once the node is in the device tree itself.
 */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/slab.h>
#include <dt-bindings/clock/qcom,camcc-sdm845.h>
#include <dt-bindings/clock/qcom,gcc-sdm845.h>
#include <dt-bindings/interconnect/qcom,sdm845.h>
#include <dt-bindings/interrupt-controller/arm-gic.h>
#include <dt-bindings/power/qcom,rpmhpd.h>

static struct of_changeset cs;

static u32 provider(const char *compatible)
{
	struct device_node *np = of_find_compatible_node(NULL, NULL, compatible);
	u32 ph = np ? np->phandle : 0;

	of_node_put(np);
	if (!ph)
		pr_err("jpeg-node: no phandle for %s\n", compatible);
	return ph;
}

/* the node of the rpmhpd table that stands for this voltage level */
static u32 level_phandle(u32 level)
{
	struct device_node *pd __free(device_node) = of_find_compatible_node(NULL, NULL, "qcom,sdm845-rpmhpd");
	struct device_node *table __free(device_node) = of_get_child_by_name(pd, "opp-table");
	struct device_node *opp;
	u32 v, ph = 0;

	for_each_child_of_node(table, opp)
		if (!of_property_read_u32(opp, "opp-level", &v) && v == level)
			ph = opp->phandle;
	if (!ph)
		pr_err("jpeg-node: no phandle for level %u\n", level);
	return ph;
}

static u32 free_phandle(void)
{
	struct device_node *np;
	u32 ph;

	for (ph = 0x10000; (np = of_find_node_by_phandle(ph)); ph++)
		of_node_put(np);
	return ph;
}

/*
 * A node takes its phandle at the moment it is attached, from the properties it has by then, and those of
 * a changeset come later. So this one is put on by hand.
 */
static int set_phandle(struct device_node *np, u32 ph)
{
	const __be32 val = cpu_to_be32(ph);
	struct property *p = kzalloc(sizeof(*p), GFP_KERNEL);

	if (!p)
		return -ENOMEM;
	p->name = kstrdup("phandle", GFP_KERNEL);
	p->value = kmemdup(&val, sizeof(val), GFP_KERNEL);
	p->length = sizeof(val);
	if (!p->name || !p->value) {
		kfree(p->name);
		kfree(p->value);
		kfree(p);
		return -ENOMEM;
	}
	of_property_set_flag(p, OF_DYNAMIC);
	np->properties = p;		/* freed with the node */
	return 0;
}

/* Rates and voltages: camcc-sdm845.c of the msm kernel, with its changes for the second revision of the chip */
static int add_opps(struct device_node *table)
{
	static const struct { const char *name; u32 hz, level, kbps; } opps[] = {
		{ "opp-100000000", 100000000, RPMH_REGULATOR_LEVEL_SVS, 262560 },
		{ "opp-200000000", 200000000, RPMH_REGULATOR_LEVEL_SVS, 524760 },
		{ "opp-404000000", 404000000, RPMH_REGULATOR_LEVEL_SVS, 978600 },
		{ "opp-480000000", 480000000, RPMH_REGULATOR_LEVEL_SVS_L1, 1095600 },
		{ "opp-600000000", 600000000, RPMH_REGULATOR_LEVEL_NOM, 1095600 },
	};
	int i, ret = 0;

	for (i = 0; i < ARRAY_SIZE(opps) && !ret; i++) {
		const u32 hz[] = { 0, opps[i].hz }, kbps[] = { opps[i].kbps, 80000, opps[i].kbps };
		const u32 level = level_phandle(opps[i].level);
		struct device_node *np;

		if (!level)
			return -ENODEV;
		np = of_changeset_create_node(&cs, table, opps[i].name);
		if (!np)
			return -ENOMEM;
		ret = of_changeset_add_prop_u32_array(&cs, np, "opp-hz", hz, ARRAY_SIZE(hz));
		ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "opp-peak-kBps", kbps, ARRAY_SIZE(kbps));
		ret = ret ?: of_changeset_add_prop_u32(&cs, np, "required-opps", level);
	}
	return ret;
}

static int __init jpeg_node_init(void)
{
	static const char * const clock_names[] = {
		"gcc_ahb", "bus", "slow_ahb_src", "config", "cpas", "camnoc_axi", "core"
	};
	static const char * const pd_names[] = { "titan_top", "cx" };
	static const char * const icc_names[] = { "mem", "cfg", "camnoc" };
	static const u32 reg[] = { 0, 0x0ac4e000, 0, 0x1000 };
	static const u32 irq[] = { GIC_SPI, 474, IRQ_TYPE_EDGE_RISING };
	u32 gcc = provider("qcom,gcc-sdm845"), cam = provider("qcom,sdm845-camcc");
	u32 smmu = provider("qcom,sdm845-smmu-500"), rpmhpd = provider("qcom,sdm845-rpmhpd");
	u32 mmss = provider("qcom,sdm845-mmss-noc"), mem = provider("qcom,sdm845-mem-noc");
	u32 gladiator = provider("qcom,sdm845-gladiator-noc"), cnoc = provider("qcom,sdm845-config-noc");
	const u32 clocks[] = {
		gcc, GCC_CAMERA_AHB_CLK, gcc, GCC_CAMERA_AXI_CLK, cam, CAM_CC_SLOW_AHB_CLK_SRC,
		cam, CAM_CC_SOC_AHB_CLK, cam, CAM_CC_CPAS_AHB_CLK, cam, CAM_CC_CAMNOC_AXI_CLK,
		cam, CAM_CC_JPEG_CLK
	};
	/* the highest rate of its table: this never slows the camera down */
	const u32 assigned[] = { cam, CAM_CC_SLOW_AHB_CLK_SRC };
	const u32 pds[] = { cam, TITAN_TOP_GDSC, rpmhpd, SDM845_CX };
	/* 0x1060 and 0x1068: the encoder and the scaler */
	const u32 iommus[] = { smmu, 0x1060, 0x8 };
	const u32 icc[] = {
		mmss, MASTER_CAMNOC_SF, 0, mem, SLAVE_EBI1, 0,
		gladiator, MASTER_APPSS_PROC, 0, cnoc, SLAVE_CAMERA_CFG, 0,
		mmss, MASTER_CAMNOC_SF_UNCOMP, 0, mmss, SLAVE_CAMNOC_UNCOMP, 0
	};
	const u32 table_ph = free_phandle();
	struct device_node *soc, *np, *table;
	int ret;

	if (!gcc || !cam || !smmu || !rpmhpd || !mmss || !mem || !gladiator || !cnoc)
		return -ENODEV;
	np = of_find_compatible_node(NULL, NULL, "qcom,sdm845-jpeg-enc");
	if (np) {
		of_node_put(np);
		return -EEXIST;
	}
	soc = of_find_node_by_path("/soc@0");
	if (!soc)
		return -ENODEV;

	of_changeset_init(&cs);
	np = of_changeset_create_node(&cs, soc, "jpeg-encoder@ac4e000");
	of_node_put(soc);
	ret = np ? 0 : -ENOMEM;
	ret = ret ?: of_changeset_add_prop_string(&cs, np, "compatible", "qcom,sdm845-jpeg-enc");
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "reg", reg, ARRAY_SIZE(reg));
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "interrupts", irq, ARRAY_SIZE(irq));
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "clocks", clocks, ARRAY_SIZE(clocks));
	ret = ret ?: of_changeset_add_prop_string_array(&cs, np, "clock-names", clock_names, ARRAY_SIZE(clock_names));
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "assigned-clocks", assigned, ARRAY_SIZE(assigned));
	ret = ret ?: of_changeset_add_prop_u32(&cs, np, "assigned-clock-rates", 80000000);
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "power-domains", pds, ARRAY_SIZE(pds));
	ret = ret ?: of_changeset_add_prop_string_array(&cs, np, "power-domain-names", pd_names, ARRAY_SIZE(pd_names));
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "interconnects", icc, ARRAY_SIZE(icc));
	ret = ret ?: of_changeset_add_prop_string_array(&cs, np, "interconnect-names", icc_names, ARRAY_SIZE(icc_names));
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "iommus", iommus, ARRAY_SIZE(iommus));
	ret = ret ?: of_changeset_add_prop_u32(&cs, np, "operating-points-v2", table_ph);
	if (!ret) {
		table = of_changeset_create_node(&cs, np, "opp-table");
		ret = table ? 0 : -ENOMEM;
		ret = ret ?: of_changeset_add_prop_string(&cs, table, "compatible", "operating-points-v2");
		ret = ret ?: set_phandle(table, table_ph);
		ret = ret ?: add_opps(table);
	}
	ret = ret ?: of_changeset_apply(&cs);
	if (ret)
		of_changeset_destroy(&cs);
	return ret;
}

static void __exit jpeg_node_exit(void)
{
	of_changeset_revert(&cs);
	of_changeset_destroy(&cs);
}

module_init(jpeg_node_init);
module_exit(jpeg_node_exit);
MODULE_DESCRIPTION("Adds the SDM845 JPEG encoder node to the live device tree");
MODULE_LICENSE("GPL");
