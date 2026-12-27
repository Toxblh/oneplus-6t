// SPDX-License-Identifier: GPL-2.0
/*
 * Adds the device tree node of icp.dtsi to the running system, so that the driver can be tried with
 * the device tree the phone booted with. Not needed once the node is in the device tree itself.
 */
#include <linux/module.h>
#include <linux/of.h>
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
		pr_err("icp-node: no phandle for %s\n", compatible);
	return ph;
}

static int __init icp_node_init(void)
{
	static const char * const reg_names[] = { "a5", "cpas", "ipe0", "ipe1" };
	static const char * const clock_names[] = {
		"gcc_ahb", "gcc_axi", "slow_ahb_src", "soc_ahb", "cpas_ahb", "camnoc_axi", "fast_ahb_src", "icp",
		"bps_ahb", "bps_areg", "bps_axi", "bps", "ipe0_ahb", "ipe0_areg", "ipe0_axi", "ipe0",
		"ipe1_ahb", "ipe1_areg", "ipe1_axi", "ipe1"
	};
	static const char * const pd_names[] = { "top", "bps", "ipe0", "ipe1", "cx" };
	static const char * const icc_names[] = { "mem", "cfg", "camnoc" };
	static const u32 reg[] = {
		0, 0x0ac10000, 0, 0x8000, 0, 0x0ac40000, 0, 0x1000,
		0, 0x0ac87000, 0, 0x3000, 0, 0x0ac91000, 0, 0x3000
	};
	static const u32 irq[] = { GIC_SPI, 463, IRQ_TYPE_EDGE_RISING };
	u32 gcc = provider("qcom,gcc-sdm845"), cam = provider("qcom,sdm845-camcc");
	u32 smmu = provider("qcom,sdm845-smmu-500"), rpmhpd = provider("qcom,sdm845-rpmhpd");
	u32 mmss = provider("qcom,sdm845-mmss-noc"), mem = provider("qcom,sdm845-mem-noc");
	u32 gladiator = provider("qcom,sdm845-gladiator-noc"), cnoc = provider("qcom,sdm845-config-noc");
	const u32 clocks[] = {
		gcc, GCC_CAMERA_AHB_CLK, gcc, GCC_CAMERA_AXI_CLK, cam, CAM_CC_SLOW_AHB_CLK_SRC,
		cam, CAM_CC_SOC_AHB_CLK, cam, CAM_CC_CPAS_AHB_CLK, cam, CAM_CC_CAMNOC_AXI_CLK,
		cam, CAM_CC_FAST_AHB_CLK_SRC, cam, CAM_CC_ICP_CLK,
		cam, CAM_CC_BPS_AHB_CLK, cam, CAM_CC_BPS_AREG_CLK, cam, CAM_CC_BPS_AXI_CLK, cam, CAM_CC_BPS_CLK,
		cam, CAM_CC_IPE_0_AHB_CLK, cam, CAM_CC_IPE_0_AREG_CLK, cam, CAM_CC_IPE_0_AXI_CLK,
		cam, CAM_CC_IPE_0_CLK,
		cam, CAM_CC_IPE_1_AHB_CLK, cam, CAM_CC_IPE_1_AREG_CLK, cam, CAM_CC_IPE_1_AXI_CLK,
		cam, CAM_CC_IPE_1_CLK
	};
	const u32 pds[] = {
		cam, TITAN_TOP_GDSC, cam, BPS_GDSC, cam, IPE_0_GDSC, cam, IPE_1_GDSC, rpmhpd, SDM845_CX
	};
	const u32 iommus[] = {
		smmu, 0x1078, 0x2, smmu, 0x1020, 0x8, smmu, 0x1040, 0x8, smmu, 0x1030, 0x0, smmu, 0x1050, 0x0
	};
	const u32 icc[] = {
		mmss, MASTER_CAMNOC_SF, 0, mem, SLAVE_EBI1, 0,
		gladiator, MASTER_APPSS_PROC, 0, cnoc, SLAVE_CAMERA_CFG, 0,
		mmss, MASTER_CAMNOC_SF_UNCOMP, 0, mmss, SLAVE_CAMNOC_UNCOMP, 0
	};
	struct device_node *soc, *np;
	int ret;

	if (!gcc || !cam || !smmu || !rpmhpd || !mmss || !mem || !gladiator || !cnoc)
		return -ENODEV;
	np = of_find_compatible_node(NULL, NULL, "qcom,sdm845-icp-ipe");
	if (np) {
		of_node_put(np);
		return -EEXIST;
	}
	soc = of_find_node_by_path("/soc@0");
	if (!soc)
		return -ENODEV;

	of_changeset_init(&cs);
	np = of_changeset_create_node(&cs, soc, "icp@ac10000");
	of_node_put(soc);
	ret = np ? 0 : -ENOMEM;
	ret = ret ?: of_changeset_add_prop_string(&cs, np, "compatible", "qcom,sdm845-icp-ipe");
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "reg", reg, ARRAY_SIZE(reg));
	ret = ret ?: of_changeset_add_prop_string_array(&cs, np, "reg-names", reg_names, ARRAY_SIZE(reg_names));
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "interrupts", irq, ARRAY_SIZE(irq));
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "clocks", clocks, ARRAY_SIZE(clocks));
	ret = ret ?: of_changeset_add_prop_string_array(&cs, np, "clock-names", clock_names, ARRAY_SIZE(clock_names));
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "power-domains", pds, ARRAY_SIZE(pds));
	ret = ret ?: of_changeset_add_prop_string_array(&cs, np, "power-domain-names", pd_names, ARRAY_SIZE(pd_names));
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "interconnects", icc, ARRAY_SIZE(icc));
	ret = ret ?: of_changeset_add_prop_string_array(&cs, np, "interconnect-names", icc_names, ARRAY_SIZE(icc_names));
	ret = ret ?: of_changeset_add_prop_u32_array(&cs, np, "iommus", iommus, ARRAY_SIZE(iommus));
	ret = ret ?: of_changeset_apply(&cs);
	if (ret)
		of_changeset_destroy(&cs);
	return ret;
}

static void __exit icp_node_exit(void)
{
	of_changeset_revert(&cs);
	of_changeset_destroy(&cs);
}

module_init(icp_node_init);
module_exit(icp_node_exit);
MODULE_DESCRIPTION("Adds the SDM845 ICP/IPE node to the live device tree");
MODULE_LICENSE("GPL");
