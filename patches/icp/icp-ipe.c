// SPDX-License-Identifier: GPL-2.0
/*
 * SDM845 camera second stage: the ICP processor (Cortex-A5) and the IPE it drives, as a V4L2
 * memory-to-memory device (NV12 or P010 in and out).
 *
 * The firmware does the hardware work: it splits a frame into stripes and feeds the IPE. The host
 * loads the ELF, talks to it over HFI queues and hands over addresses. What to do with the frame
 * comes from userspace as a recipe, see icp-ipe.h.
 *
 * Nothing is powered and no register is touched until a stream starts or debugfs "stage" is written.
 */
#include <linux/clk.h>
#include <linux/debugfs.h>
#include <linux/delay.h>
#include <linux/dma-buf.h>
#include <linux/dma-mapping.h>
#include <linux/elf.h>
#include <linux/firmware.h>
#include <linux/interconnect.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/iommu.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/pm_domain.h>
#include <linux/pm_runtime.h>
#include <media/v4l2-device.h>
#include <media/v4l2-ioctl.h>
#include <media/v4l2-mem2mem.h>
#include <media/videobuf2-dma-contig.h>
#include <dt-bindings/power/qcom,rpmhpd.h>

#include "icp-ipe.h"

/*
 * The A5 sees memory only through the SMMU, so any will do. The reserved area is what Qualcomm uses, but
 * if TrustZone keeps it closed, the first write to it takes the phone down.
 */
static bool fw_in_ram = true;
module_param(fw_in_ram, bool, 0644);
MODULE_PARM_DESC(fw_in_ram, "Firmware in ordinary memory (default) or in the reserved area at 0x8bf00000");
static uint ipe_mhz;
module_param(ipe_mhz, uint, 0644);
MODULE_PARM_DESC(ipe_mhz, "IPE clock: 404, 480, 538 or 600 (default: 404, 600 for 4K)");
static uint mem_mbps;
module_param(mem_mbps, uint, 0644);
MODULE_PARM_DESC(mem_mbps, "Bandwidth asked of the memory and of the bus of the camera, MB/s (default: by the size of the picture)");
static bool bus_priority = true;
module_param(bus_priority, bool, 0644);
MODULE_PARM_DESC(bus_priority, "Give the IPE its priority on the bus of the camera, as the vendor does (default: yes)");
static uint ipe_cores = 2;
module_param(ipe_cores, uint, 0644);
MODULE_PARM_DESC(ipe_cores, "IPEs that share the work on a frame: 1 or 2 (default)");
static uint fw_debug = 0x18;
module_param(fw_debug, uint, 0644);
MODULE_PARM_DESC(fw_debug, "Firmware messages to log: 1 low, 2 medium, 4 high, 8 error, 0x10 fatal, 0x20 perf");
static uint timeout_ms = 1000;
module_param(timeout_ms, uint, 0644);
MODULE_PARM_DESC(timeout_ms, "How long to wait for a frame");

/* A5 CSR, from 0xac10000 */
#define CSR_NSEC_RESET		0x04
#define CSR_CONTROL		0x08
#define   CONTROL_WAKE_UP	BIT(4)
#define   CONTROL_A5_EN		BIT(9)
#define   CONTROL_WFI_GATE	BIT(12)
#define CSR_HOST_INT_EN		0x10
#define CSR_HOST_INT_CLR	0x18
#define CSR_HOST_INT_STATUS	0x1c
#define   INT_HFI		BIT(0)
#define   INT_WATCHDOG		(BIT(1) | BIT(2))
#define CSR_DOORBELL		0x30
#define CSR_FW_VERSION		0x44
#define CSR_INIT_REQUEST	0x48
#define CSR_INIT_RESPONSE	0x4c
#define CSR_SHMEM		0x50	/* address and size, as the ones below */
#define CSR_QTABLE		0x58
#define CSR_HEAP		0x5c
#define CSR_SFR			0x68
#define CSR_QDSS		0x6c
#define CSR_IO			0x74
#define CSR_A5_STATUS		0x200
#define   A5_STATUS_WFI		BIT(7)

/* CPAS top, from 0xac40000. Shared with the camera: only the power switches of our cores are written */
#define CPAS_TITAN_VERSION	0x00
#define CPAS_CAPABILITY		0x08

/* IPE */
#define IPE_CDM_RESET		0x10
#define IPE_TOP_RESET		0x1008

/* Address map of the firmware. Buffers from the DMA API land between IOVA_IO and 2 GiB. */
#define IOVA_FW			0x0
#define FW_SIZE			0x500000
#define IOVA_SHARED		0x7400000
#define SHARED_SPAN		0x9600000
#define IOVA_HEAP		0x10a00000
#define IOVA_QDSS		0x10b00000
#define IOVA_IO			0x10c00000
#define IO_SPAN			0xcf300000

/* The shared block */
#define SH_QTABLE		0x0
#define SH_CMDQ			0x1000
#define SH_MSGQ			0x2000
#define SH_SFR			0x3000
#define SH_DBGQ			0x4000
#define SH_CFGIO		0x20000
#define SH_FRAME		0x21000
#define SH_ARRAY		0x22000
#define SH_SCRATCH		0x30000
#define SCRATCH_SIZE		0x10000	/* enough for one pass */
#define SCRATCH_MAX		0x1000000	/* several passes at 4K ask for 2.3 MB, in memory of its own */
#define SH_RECIPE		0x40000	/* IPE_RECIPE_MAX */
#define SH_CDM			0x80000	/* IPE_CDM_MAX */
#define SH_SIZE			0x100000

/* HFI */
#define CMDQ_WORDS		1024
#define MSGQ_WORDS		1024
#define DBGQ_WORDS		25600
#define QHDR_SIZE		956
enum { QH_STATUS, QH_ADDR, QH_TYPE, QH_WORDS, QH_PKT_SIZE, QH_DROP, QH_RX_WM, QH_TX_WM, QH_RX_REQ,
	QH_TX_REQ, QH_RX_IRQ, QH_TX_IRQ, QH_READ, QH_WRITE };
enum { Q_CMD, Q_MSG, Q_DBG };

#define CMD_SYS_INIT		0x10001
#define CMD_PC_PREP		0x10002
#define CMD_SET_PROPERTY	0x10003
#define   PROP_DEBUG		1
#define CMD_PING		0x10005
#define CMD_CREATE_HANDLE	0x1010008
#define   HANDLE_IPE		3
#define CMD_ASYNC_DIRECT	0x101000a
#define CMD_ASYNC_INDIRECT	0x101000e
#define   OP_IPE_CONFIG_IO	5
#define   OP_IPE_FRAME		6
#define   OP_IPE_DESTROY	8
#define MSG_INIT_DONE		0x20001
#define MSG_PC_PREP_DONE	0x20002
#define MSG_PING_ACK		0x20006
#define MSG_EVENT		0x20008
#define MSG_CREATE_HANDLE_ACK	0x1020008
#define MSG_ASYNC_DIRECT_ACK	0x102000a
#define MSG_ASYNC_INDIRECT_ACK	0x102000e

#define ICP_NAME		"qcom-icp-ipe"

static const char * const icp_domains[] = { "top", "cx" };
static const char * const icp_cores[] = { "bps", "ipe0", "ipe1" };
/* power switch and state of the cores in CPAS top */
static const struct { u16 ctrl, status; } icp_core_switch[] = { { 0x5c, 0x58 }, { 0x4c, 0x48 }, { 0x54, 0x50 } };

/* Clocks in the order they are switched on: the bus, the processor, the cores (after their domains) */
static const char * const icp_clocks[] = {
	"gcc_ahb", "gcc_axi", "slow_ahb_src", "soc_ahb", "cpas_ahb", "camnoc_axi",
	"fast_ahb_src", "icp",
	"bps_ahb", "bps_areg", "bps_axi", "bps",
	"ipe0_ahb", "ipe0_areg", "ipe0_axi", "ipe0",
	"ipe1_ahb", "ipe1_areg", "ipe1_axi", "ipe1",
};
enum { CLK_SLOW_AHB = 2, CLK_FAST_AHB = 6, CLK_ICP = 7, CLK_CORES = 8, CLK_BPS = 11, CLK_IPE0 = 15, CLK_IPE1 = 19 };

struct icp_mem {
	void *va;
	dma_addr_t dma;
	size_t size;
	u32 iova;	/* the fixed address, 0 length if not mapped */
	size_t mapped;
};

struct icp_ref {
	void *va[2];
	dma_addr_t dma[2];
	size_t size;
};

struct icp_ctx;

struct icp {
	struct device *dev;
	void __iomem *csr, *cpas, *ipe[2];
	struct clk_bulk_data clk[ARRAY_SIZE(icp_clocks)];
	struct dev_pm_domain_list *domains, *cores;
	void __iomem *camnoc;	/* shared with the camera */
	unsigned int cores_on, pixels;	/* pixels: of a frame, for the clock and the bus */
	struct icc_path *path_mem, *path_noc, *path_cfg;
	int irq;
	struct iommu_domain *iommu;
	struct icp_mem fw, shared, heap, qdss;
	struct dma_iova_state low[20];	/* all below IOVA_IO, kept out of the DMA API */
	bool fw_reserved;

	struct mutex lock;		/* power, session */
	struct mutex cmd_lock;		/* command queue */
	struct completion done;
	u32 wait_type, reply[16];
	bool on;			/* firmware runs */
	bool dead;			/* it does not answer: only power off helps */
	u32 handle;

	struct v4l2_device v4l2;
	struct video_device vdev;
	struct v4l2_m2m_dev *m2m;
	struct mutex vlock;
	struct icp_ctx *active;		/* ponytail: one stream at a time, more need one shared block each */
	struct delayed_work watchdog;
	spinlock_t job_lock;
	struct icp_ctx *job;
	void *work;			/* a frame is put together here: frame, array, recipe */
	struct dentry *debugfs;
	u32 frames, errors, last_us, max_us;
	ktime_t started;
};

struct icp_fmt {
	u32 width, height, stride;
	u32 colorspace, xfer, ycbcr, quant;
	bool ten;			/* P010, not NV12 */
};

/* a small picture that goes with a buffer */
struct icp_small {
	struct dma_buf *buf;
	u32 offset;
	struct dma_buf_attachment *att;	/* only if it is not in the buffer it goes with */
	struct sg_table *sgt;
	dma_addr_t dma;
	u32 size;			/* from dma on; 0: none */
};

struct icp_ctx {
	struct v4l2_fh fh;
	struct icp *icp;
	struct icp_fmt fmt[2];		/* 0 in, 1 out */
	struct mutex recipe_lock;
	void *recipe;
	u32 recipe_size;
	struct ipe_ica *ica[VIDEO_MAX_FRAME];	/* warps of queued frames, by OUTPUT buffer, under recipe_lock */
	struct icp_ref ref[IPE_REFS];
	struct icp_ref scratch;		/* only [0]; what the firmware keeps between the passes, if SH_SCRATCH is too small */
	struct icp_small small[VIDEO_MAX_FRAME][IPE_SMALLS];	/* by OUTPUT buffer, under vlock; not changed while it is queued */
	u32 seq;
};

/* ------------------------------ memory ------------------------------ */

static void icp_mem_free(struct icp *icp, struct icp_mem *m)
{
	if (m->mapped)
		iommu_unmap(icp->iommu, m->iova, m->mapped);
	if (m->va)
		dma_free_coherent(icp->dev, m->size, m->va, m->dma);
	memset(m, 0, sizeof(*m));
}

/*
 * Coherent memory that is also visible at a fixed address, where the firmware wants it. Code needs
 * IOMMU_PRIV: the A5 fetches it privileged, which a page writable by all does not allow.
 */
static int icp_mem_alloc(struct icp *icp, struct icp_mem *m, u32 iova, size_t size, int prot)
{
	struct sg_table sgt;
	ssize_t n;
	int ret;

	m->va = dma_alloc_coherent(icp->dev, size, &m->dma, GFP_KERNEL);
	if (!m->va)
		return -ENOMEM;
	m->size = size;
	m->iova = iova;
	ret = dma_get_sgtable(icp->dev, &sgt, m->va, m->dma, size);
	if (!ret) {
		n = iommu_map_sgtable(icp->iommu, iova, &sgt, IOMMU_READ | IOMMU_WRITE | prot);
		sg_free_table(&sgt);
		if (n > 0)
			m->mapped = n;
		if (n != size)
			ret = n < 0 ? n : -ENOMEM;
	}
	if (ret)
		icp_mem_free(icp, m);
	return ret;
}

static int icp_map_reserved(struct icp *icp)
{
	struct device_node *np = of_parse_phandle(icp->dev->of_node, "memory-region", 0);
	struct resource res;
	int ret;

	if (!np)
		np = of_find_node_by_path("/reserved-memory/camera-mem@8bf00000");
	ret = np ? of_address_to_resource(np, 0, &res) : -ENODEV;
	of_node_put(np);
	if (ret || resource_size(&res) < FW_SIZE)
		return dev_err_probe(icp->dev, ret ?: -EINVAL, "no reserved memory for the firmware\n");

	icp->fw.va = devm_memremap(icp->dev, res.start, FW_SIZE, MEMREMAP_WC);
	if (IS_ERR(icp->fw.va))
		return PTR_ERR(icp->fw.va);
	icp->fw_reserved = true;
	ret = iommu_map(icp->iommu, IOVA_FW, res.start, FW_SIZE,
			IOMMU_READ | IOMMU_WRITE | IOMMU_PRIV, GFP_KERNEL);
	if (!ret)
		icp->fw.mapped = FW_SIZE;
	return ret;
}

/*
 * The DMA API knows nothing of the fixed areas. When the addresses above run out, it would give out theirs,
 * and a 2 MB block mapped over the heap replaces its page table: the heap is gone for good, no firmware
 * starts any more. So take all below IOVA_IO away from it, in blocks aligned to their size, from the top.
 */
static int icp_low_take(struct icp *icp)
{
	u32 hi = IOVA_IO, size;
	int i, ret = 0;

	for (i = 0; !ret && hi > PAGE_SIZE; i++, hi -= size) {
		size = hi & -hi;
		if (size == hi)
			size /= 2;
		ret = i < ARRAY_SIZE(icp->low) ? dma_set_mask(icp->dev, hi - 1) : -ENOSPC;
		if (!ret && (!dma_iova_try_alloc(icp->dev, &icp->low[i], 0, size) || icp->low[i].addr != hi - size))
			ret = -EBUSY;
	}
	return dma_set_mask(icp->dev, DMA_BIT_MASK(31)) ?: ret;
}

static void icp_low_give(struct icp *icp)
{
	for (int i = 0; i < ARRAY_SIZE(icp->low); i++)
		if (dma_use_iova(&icp->low[i]))
			dma_iova_free(icp->dev, &icp->low[i]);
	memset(icp->low, 0, sizeof(icp->low));
}

static void icp_unmap_all(struct icp *icp)
{
	if (icp->fw_reserved) {
		if (icp->fw.mapped)
			iommu_unmap(icp->iommu, IOVA_FW, icp->fw.mapped);
	} else {
		icp_mem_free(icp, &icp->fw);
	}
	icp_mem_free(icp, &icp->shared);
	icp_mem_free(icp, &icp->heap);
	icp_mem_free(icp, &icp->qdss);
	icp_low_give(icp);
}

static int icp_map_all(struct icp *icp)
{
	int ret = icp_low_take(icp);

	if (ret)
		dev_warn(icp->dev, "cannot keep buffers off the fixed addresses: %d\n", ret);
	ret = fw_in_ram ? icp_mem_alloc(icp, &icp->fw, IOVA_FW, FW_SIZE, IOMMU_PRIV) :
		        icp_map_reserved(icp);
	ret = ret ?: icp_mem_alloc(icp, &icp->shared, IOVA_SHARED, SH_SIZE, 0);
	ret = ret ?: icp_mem_alloc(icp, &icp->heap, IOVA_HEAP, SZ_1M, 0);
	/*
	 * Qualcomm maps the trace unit (QDSS) here. Its clocks may be off, and an access would hang the
	 * bus, so the firmware gets plain memory instead.
	 */
	ret = ret ?: icp_mem_alloc(icp, &icp->qdss, IOVA_QDSS, SZ_1M, 0);
	if (ret)
		icp_unmap_all(icp);
	return ret;
}

/* ------------------------------ power ------------------------------ */

static void icp_power_off(struct icp *icp)
{
	if (icp->cores_on == ARRAY_SIZE(icp_cores))
		clk_bulk_disable_unprepare(ARRAY_SIZE(icp_clocks) - CLK_CORES, icp->clk + CLK_CORES);
	while (icp->cores_on)
		pm_runtime_put_sync(icp->cores->pd_devs[--icp->cores_on]);
	clk_bulk_disable_unprepare(CLK_CORES, icp->clk);
	icc_set_bw(icp->path_mem, 0, 0);
	icc_set_bw(icp->path_noc, 0, 0);
	icc_set_bw(icp->path_cfg, 0, 0);
	dev_pm_genpd_set_performance_state(icp->domains->pd_devs[1], 0);
	pm_runtime_put_sync(icp->dev);
}

/*
 * The ports the IPE reads and writes by in CAMNOC, the values of the vendor's cpastop_v170_110.h.
 * After power up they are zero, below every other one. They are lost with the power.
 */
static void icp_bus_priority(struct icp *icp)
{
	static const struct { u16 off; u32 val; } qos[] = {
		{ 0xc30, 0x33333333 }, { 0xc34, 0x33333333 }, { 0xc38, 0x3 },	/* reads */
		{ 0x1030, 0x33333333 }, { 0x1034, 0x33333333 }, { 0x1038, 0x30 },	/* writes */
	};
	unsigned int i;

	for (i = 0; icp->camnoc && i < ARRAY_SIZE(qos); i++) {
		dev_dbg(icp->dev, "camnoc %#x was %#x\n", qos[i].off, readl(icp->camnoc + qos[i].off));
		writel(READ_ONCE(bus_priority) ? qos[i].val : 0, icp->camnoc + qos[i].off);
	}
}

static int icp_power_on(struct icp *icp)
{
	/* 1080p60 with one reference takes 0.75 GB/s, 4K60 twice that and is late by a third at 1.5 */
	const bool big = icp->pixels > 2304 * 1728;
	const uint mhz = READ_ONCE(ipe_mhz) ?: big ? 600 : 404;
	const uint mbps = READ_ONCE(mem_mbps) ?: big ? 4000 : 1500;
	struct { u16 clk; ulong rate; } rates[] = {
		{ CLK_FAST_AHB, 200000000 }, { CLK_ICP, 400000000 }, { CLK_BPS, 404000000 },
		{ CLK_IPE0, mhz * 1000000UL }, { CLK_IPE1, mhz * 1000000UL },
	};
	unsigned int i, level = mhz <= 404 ? RPMH_REGULATOR_LEVEL_SVS :
				mhz <= 480 ? RPMH_REGULATOR_LEVEL_SVS_L1 :
				mhz <= 538 ? RPMH_REGULATOR_LEVEL_NOM : RPMH_REGULATOR_LEVEL_TURBO;
	int ret;

	icp->cores_on = 0;
	ret = pm_runtime_resume_and_get(icp->dev);	/* titan_top, cx */
	if (ret)
		return ret;
	ret = dev_pm_genpd_set_performance_state(icp->domains->pd_devs[1], level);
	ret = ret ?: icc_set_bw(icp->path_cfg, 0, MBps_to_icc(80));
	ret = ret ?: icc_set_bw(icp->path_mem, MBps_to_icc(mbps), MBps_to_icc(2 * mbps));
	/* the bus inside the camera has a clock of its own, set by this vote alone */
	ret = ret ?: icc_set_bw(icp->path_noc, MBps_to_icc(mbps), MBps_to_icc(2 * mbps));
	/* shared with the camera: never slow it down */
	if (!ret && clk_get_rate(icp->clk[CLK_SLOW_AHB].clk) < 80000000)
		ret = clk_set_rate(icp->clk[CLK_SLOW_AHB].clk, 80000000);
	for (i = 0; !ret && i < ARRAY_SIZE(rates); i++)
		ret = clk_set_rate(icp->clk[rates[i].clk].clk, rates[i].rate);
	ret = ret ?: clk_bulk_prepare_enable(CLK_CORES, icp->clk);
	if (ret) {
		icc_set_bw(icp->path_mem, 0, 0);
		icc_set_bw(icp->path_cfg, 0, 0);
		dev_pm_genpd_set_performance_state(icp->domains->pd_devs[1], 0);
		pm_runtime_put_sync(icp->dev);
		return dev_err_probe(icp->dev, ret, "bus power\n");
	}

	/* The domains of the cores obey these switches: open them first, or their clocks will not start */
	for (i = 0; i < ARRAY_SIZE(icp_cores); i++) {
		if (readl(icp->cpas + icp_core_switch[i].ctrl) & 1)
			writel(0, icp->cpas + icp_core_switch[i].ctrl);
		ret = pm_runtime_resume_and_get(icp->cores->pd_devs[i]);
		if (ret) {
			dev_err(icp->dev, "power of %s: %d\n", icp_cores[i], ret);
			goto off;
		}
		icp->cores_on++;
	}
	ret = clk_bulk_prepare_enable(ARRAY_SIZE(icp_clocks) - CLK_CORES, icp->clk + CLK_CORES);
	if (ret) {
		dev_err(icp->dev, "core clocks: %d\n", ret);
		/* icp_power_off() takes all domains on as a sign that these clocks run */
		pm_runtime_put_sync(icp->cores->pd_devs[--icp->cores_on]);
		goto off;
	}
	icp_bus_priority(icp);
	return 0;
off:
	icp_power_off(icp);
	return ret;
}

/* ------------------------------ HFI ------------------------------ */

static u32 *icp_sh(struct icp *icp, u32 off)
{
	return icp->shared.va + off;
}

/* fields of a queue header are 64 bytes apart */
static u32 *icp_qh(struct icp *icp, unsigned int q, unsigned int field)
{
	return icp_sh(icp, SH_QTABLE + 24 + QHDR_SIZE * q + 60 + 64 * field);
}

static void icp_queues_init(struct icp *icp)
{
	static const u32 table[] = { 0xffffffff, 24 + 4 * QHDR_SIZE, 24, QHDR_SIZE, 3, 3 };
	static const struct { u32 off, words; } q[] = {
		{ SH_CMDQ, CMDQ_WORDS }, { SH_MSGQ, MSGQ_WORDS }, { SH_DBGQ, DBGQ_WORDS }
	};
	unsigned int i;

	memset(icp->shared.va, 0, SH_CFGIO);
	memcpy(icp_sh(icp, SH_QTABLE), table, sizeof(table));
	for (i = 0; i < ARRAY_SIZE(q); i++) {
		*icp_qh(icp, i, QH_STATUS) = 1;
		*icp_qh(icp, i, QH_ADDR) = IOVA_SHARED + q[i].off;
		*icp_qh(icp, i, QH_TYPE) = i;
		*icp_qh(icp, i, QH_WORDS) = q[i].words;
		*icp_qh(icp, i, QH_RX_WM) = 1;
		*icp_qh(icp, i, QH_TX_WM) = i == Q_DBG ? 1024 : 1;
		*icp_qh(icp, i, QH_RX_REQ) = i != Q_DBG;
	}
	*icp_sh(icp, SH_SFR) = 4096;	/* where a crashing firmware leaves its last words */
}

static int icp_send(struct icp *icp, const u32 *cmd)
{
	u32 *q = icp_sh(icp, SH_CMDQ), n = cmd[0] / 4, rd, wr, i;

	guard(mutex)(&icp->cmd_lock);
	rd = READ_ONCE(*icp_qh(icp, Q_CMD, QH_READ));
	wr = *icp_qh(icp, Q_CMD, QH_WRITE);
	if (rd >= CMDQ_WORDS || wr >= CMDQ_WORDS || (rd + CMDQ_WORDS - wr - 1) % CMDQ_WORDS < n)
		return -ENOSPC;
	for (i = 0; i < n; i++)
		q[(wr + i) % CMDQ_WORDS] = cmd[i];
	dma_wmb();	/* the command before the index */
	WRITE_ONCE(*icp_qh(icp, Q_CMD, QH_WRITE), (wr + n) % CMDQ_WORDS);
	writel(1, icp->csr + CSR_DOORBELL);	/* orders the index too */
	return 0;
}

/* Send a command and wait for the message of @type. Its first words are in icp->reply then. */
static int icp_call(struct icp *icp, const u32 *cmd, u32 type)
{
	int ret;

	if (icp->dead)
		return -EIO;
	reinit_completion(&icp->done);
	WRITE_ONCE(icp->wait_type, type);
	ret = icp_send(icp, cmd);
	if (!ret && !wait_for_completion_timeout(&icp->done, 2 * HZ))
		ret = -ETIMEDOUT;
	WRITE_ONCE(icp->wait_type, 0);
	if (ret) {
		icp->dead = true;
		dev_err(icp->dev, "command %#x: %d, status %#x, last words: %.200s\n", cmd[1], ret,
			readl(icp->csr + CSR_A5_STATUS), (char *)icp_sh(icp, SH_SFR + 4));
	}
	return ret;
}

static void icp_job_done(struct icp *icp, bool ok);

static void icp_message(struct icp *icp, const u32 *m, u32 n)
{
	u32 type = m[1];

	if (type == MSG_ASYNC_INDIRECT_ACK && m[2] == OP_IPE_FRAME) {
		if (m[7] || m[8])
			dev_err_ratelimited(icp->dev, "frame failed: %u, %#x\n", m[7], m[8]);
		icp_job_done(icp, !m[7] && !m[8]);
	} else if (type == READ_ONCE(icp->wait_type)) {
		memcpy(icp->reply, m, min_t(size_t, n * 4, sizeof(icp->reply)));
		complete(&icp->done);
	} else if (type == MSG_EVENT) {
		dev_err(icp->dev, "firmware event %#x %#x %#x, last words: %.200s\n", m[2], m[3], m[4],
			(char *)icp_sh(icp, SH_SFR + 4));
	} else {
		dev_warn(icp->dev, "unexpected message %#x\n", type);
	}
}

/* The queue is written by the firmware, trust nothing in it */
static void icp_drain(struct icp *icp, unsigned int q, u32 off, u32 words)
{
	u32 *ring = icp_sh(icp, off), buf[64], rd, wr, n, i;

	rd = *icp_qh(icp, q, QH_READ);
	while (rd != (wr = READ_ONCE(*icp_qh(icp, q, QH_WRITE)))) {
		dma_rmb();
		n = wr < words ? ring[rd] / 4 : 0;
		if (n < 2 || n > (wr + words - rd) % words) {
			dev_err(icp->dev, "queue %u is broken\n", q);
			rd = wr < words ? wr : 0;
			WRITE_ONCE(*icp_qh(icp, q, QH_READ), rd);
			break;
		}
		memset(buf, 0, sizeof(buf));	/* a short message reads as zeros, a text ends */
		for (i = 0; i < min_t(u32, n, ARRAY_SIZE(buf) - 1); i++)
			buf[i] = ring[(rd + i) % words];
		rd = (rd + n) % words;
		WRITE_ONCE(*icp_qh(icp, q, QH_READ), rd);
		if (q == Q_MSG)
			icp_message(icp, buf, n);
		else
			dev_info_ratelimited(icp->dev, "fw: %s\n", (char *)&buf[6]);
	}
}

static irqreturn_t icp_irq(int irq, void *data)
{
	struct icp *icp = data;
	u32 status = readl(icp->csr + CSR_HOST_INT_STATUS);

	writel(status, icp->csr + CSR_HOST_INT_CLR);
	if (status & INT_WATCHDOG)
		dev_err_ratelimited(icp->dev, "firmware watchdog\n");
	return IRQ_WAKE_THREAD;
}

static irqreturn_t icp_irq_thread(int irq, void *data)
{
	icp_drain(data, Q_MSG, SH_MSGQ, MSGQ_WORDS);
	icp_drain(data, Q_DBG, SH_DBGQ, DBGQ_WORDS);
	return IRQ_HANDLED;
}

/* ------------------------------ firmware ------------------------------ */

static int icp_load(struct icp *icp)
{
	const struct firmware *fw;
	const struct elf32_hdr *eh;
	const struct elf32_phdr *ph;
	int ret, i;

	ret = request_firmware(&fw, "CAMERA_ICP.elf", icp->dev);
	if (ret)
		return ret;
	eh = (const void *)fw->data;
	ret = -EINVAL;
	if (fw->size < sizeof(*eh) || memcmp(eh->e_ident, ELFMAG, SELFMAG) || eh->e_machine != EM_ARM ||
	    eh->e_phentsize != sizeof(*ph) || eh->e_phoff > fw->size || eh->e_phoff & 3 ||
	    eh->e_phnum > (fw->size - eh->e_phoff) / sizeof(*ph))
		goto out;
	ph = (const void *)(fw->data + eh->e_phoff);
	memset(icp->fw.va, 0, FW_SIZE);
	for (i = 0; i < eh->e_phnum; i++, ph++) {
		if (ph->p_type != PT_LOAD || !ph->p_flags)
			continue;
		if (ph->p_filesz > ph->p_memsz || ph->p_vaddr > FW_SIZE || ph->p_memsz > FW_SIZE - ph->p_vaddr ||
		    ph->p_offset > fw->size || ph->p_filesz > fw->size - ph->p_offset)
			goto out;
		memcpy(icp->fw.va + ph->p_vaddr, fw->data + ph->p_offset, ph->p_filesz);
	}
	ret = 0;
	/* memory behind the reserved area may be closed to us: then it reads back as something else */
	ph = (const void *)(fw->data + eh->e_phoff);
	mb();	/* read the memory, not the write buffer */
	for (i = 0; i < eh->e_phnum; i++, ph++)
		if (ph->p_type == PT_LOAD && ph->p_flags && ph->p_filesz &&
		    memcmp(icp->fw.va + ph->p_vaddr, fw->data + ph->p_offset, ph->p_filesz))
			ret = -EIO;
out:
	release_firmware(fw);
	if (ret)
		dev_err(icp->dev, "CAMERA_ICP.elf: %d\n", ret);
	return ret;
}

static int icp_boot(struct icp *icp)
{
	static const struct { u16 reg; u32 val; } setup[] = {
		{ CSR_QTABLE, IOVA_SHARED + SH_QTABLE }, { CSR_SFR, IOVA_SHARED + SH_SFR },
		{ CSR_SHMEM, IOVA_SHARED }, { CSR_SHMEM + 4, SHARED_SPAN },
		{ CSR_HEAP, IOVA_HEAP }, { CSR_HEAP + 4, SZ_1M },
		{ CSR_QDSS, IOVA_QDSS }, { CSR_QDSS + 4, SZ_1M },
		{ CSR_IO, IOVA_IO }, { CSR_IO + 4, IO_SPAN },
	};
	const u32 init[] = { 8, CMD_SYS_INIT };
	const u32 debug[] = { 24, CMD_SET_PROPERTY, 1, PROP_DEBUG, fw_debug, 1 /* to the queue */ };
	u32 val;
	int ret, i;

	icp->dead = false;
	writel(CONTROL_A5_EN, icp->csr + CSR_CONTROL);
	writel(0x10, icp->csr + CSR_NSEC_RESET);
	ret = icp_load(icp);
	if (ret)
		return ret;
	icp_queues_init(icp);
	writel(0, icp->csr + CSR_INIT_RESPONSE);
	for (i = 0; i < ARRAY_SIZE(setup); i++)
		writel(setup[i].val, icp->csr + setup[i].reg);
	writel(1, icp->csr + CSR_INIT_REQUEST);
	writel(CONTROL_A5_EN | CONTROL_WAKE_UP | CONTROL_WFI_GATE, icp->csr + CSR_CONTROL);

	ret = readl_poll_timeout(icp->csr + CSR_INIT_RESPONSE, val, val, 100, 500000);
	if (ret || val != 1) {
		icp->dead = true;
		dev_err(icp->dev, "no start: response %#x, version %#x, progress %#x, status %#x\n", val,
			readl(icp->csr + CSR_FW_VERSION), readl(icp->csr + CSR_QDSS + 4),
			readl(icp->csr + CSR_A5_STATUS));
		return ret ?: -EIO;
	}
	icp->on = true;
	writel(INT_HFI | BIT(1), icp->csr + CSR_HOST_INT_EN);
	enable_irq(icp->irq);
	ret = icp_call(icp, init, MSG_INIT_DONE);
	if (!ret && icp->reply[2]) {
		dev_err(icp->dev, "init: error %u\n", icp->reply[2]);
		ret = -EIO;
	}
	if (!ret && fw_debug)
		ret = icp_send(icp, debug);
	return ret;
}

static void icp_shutdown(struct icp *icp)
{
	const u32 prep[] = { 8, CMD_PC_PREP };
	u32 val;
	int i;

	if (icp->on)
		icp_call(icp, prep, MSG_PC_PREP_DONE);
	if (icp->on)
		disable_irq(icp->irq);
	cancel_delayed_work_sync(&icp->watchdog);	/* it reads registers */
	if (readl_poll_timeout(icp->csr + CSR_A5_STATUS, val, val & A5_STATUS_WFI, 1000, 100000))
		icp->dead = true;
	val = readl(icp->csr + CSR_CONTROL);
	writel(val & ~(CONTROL_A5_EN | CONTROL_WAKE_UP), icp->csr + CSR_CONTROL);
	writel(readl(icp->csr + CSR_NSEC_RESET), icp->csr + CSR_NSEC_RESET);
	writel(0, icp->csr + CSR_INIT_REQUEST);
	writel(0, icp->csr + CSR_HOST_INT_EN);
	if (icp->dead) {	/* a frame may be in flight: stop it before the buffers go away */
		for (i = 0; i < 2; i++) {
			writel(0xf, icp->ipe[i] + IPE_CDM_RESET);
			writel(0x3, icp->ipe[i] + IPE_TOP_RESET);
		}
		usleep_range(10000, 11000);
	}
	icp->on = false;
}

static int icp_start(struct icp *icp)
{
	int ret = icp_power_on(icp);

	if (ret)
		return ret;
	ret = icp_boot(icp);
	if (ret) {
		icp_shutdown(icp);
		icp_power_off(icp);
	}
	return ret;
}

static void icp_stop(struct icp *icp)
{
	icp_shutdown(icp);
	icp_power_off(icp);
}

/* ------------------------------ session ------------------------------ */

static void icp_refs_free(struct icp_ctx *ctx)
{
	int i, k;

	if (ctx->scratch.va[0])
		dma_free_coherent(ctx->icp->dev, ctx->scratch.size, ctx->scratch.va[0], ctx->scratch.dma[0]);
	memset(&ctx->scratch, 0, sizeof(ctx->scratch));
	for (i = 0; i < IPE_REFS; i++) {
		struct icp_ref *r = &ctx->ref[i];

		for (k = 0; k < 2; k++)
			if (r->va[k])
				dma_free_coherent(ctx->icp->dev, r->size, r->va[k], r->dma[k]);
		memset(r, 0, sizeof(*r));
	}
}

/*
 * New references are black. The first frame differs from them everywhere, so the temporary filter
 * should ignore them, as it does with motion.
 */
static int icp_refs_alloc(struct icp_ctx *ctx)
{
	int i, k;

	for (i = 0; i < IPE_REFS; i++) {
		struct ipe_image *im = ipe_port(ctx->recipe, IPE_PORT_REF_IN + i);
		struct icp_ref *r = &ctx->ref[i];

		if (!im->format)
			continue;
		r->size = PAGE_ALIGN(ipe_image_size(im));
		for (k = 0; k < 2; k++) {
			r->va[k] = dma_alloc_coherent(ctx->icp->dev, r->size, &r->dma[k], GFP_KERNEL);
			if (!r->va[k]) {
				icp_refs_free(ctx);
				return -ENOMEM;
			}
		}
	}
	return 0;
}

/*
 * The recipe describes the work, the V4L2 formats describe the buffers. A buffer may be larger than
 * the image: the encoder wants the chroma of a 1080 line frame after line 1088.
 */
static int icp_apply_formats(struct icp_ctx *ctx, void *recipe)
{
	int i;

	for (i = 0; i < 2; i++) {
		struct ipe_image *im = ipe_port(recipe, i ? IPE_PORT_OUT : IPE_PORT_IN);
		struct icp_fmt *f = &ctx->fmt[i];

		if (im->width > f->width || im->height > f->height ||
		    f->ten != (im->format == IPE_FMT_LINEAR_P010))
			return -EINVAL;
		im->plane[0].stride = im->plane[1].stride = f->stride;
		im->plane[0].height = f->height;
		im->plane[1].height = f->height / 2;
	}
	return 0;
}

static int icp_session(struct icp *icp, struct icp_ctx *ctx)
{
	const u32 create[] = { 28, CMD_CREATE_HANDLE, HANDLE_IPE, 0, 0, 0, 0 };
	u32 config[] = { 40, CMD_ASYNC_INDIRECT, OP_IPE_CONFIG_IO, 0, 0, 0, 0, 1, 0, IOVA_SHARED + SH_CFGIO };
	struct ipe_recipe *r = ctx->recipe;
	int ret;

	ret = icp_call(icp, create, MSG_CREATE_HANDLE_ACK);
	if (ret)
		return ret;
	if (icp->reply[2]) {
		dev_err(icp->dev, "create handle: error %u\n", icp->reply[2]);
		return -EIO;
	}
	icp->handle = icp->reply[3];
	config[8] = icp->handle;
	memcpy(icp_sh(icp, SH_CFGIO), ctx->recipe + r->cfgio, IPE_CFGIO_SIZE);
	ret = icp_call(icp, config, MSG_ASYNC_INDIRECT_ACK);
	if (ret)
		return ret;
	dev_dbg(icp->dev, "config io: %u %u, scratch %u, commands %u\n", icp->reply[7], icp->reply[8],
		icp->reply[9], icp->reply[10]);
	if (icp->reply[7] || icp->reply[8] || icp->reply[9] > SCRATCH_MAX || icp->reply[10] > IPE_CDM_MAX) {
		dev_err(icp->dev, "config io: error %u, %#x, scratch %u, commands %u\n", icp->reply[7],
			icp->reply[8], icp->reply[9], icp->reply[10]);
		return -EIO;
	}
	if (icp->reply[9] > SCRATCH_SIZE) {	/* freed with the references, when the core is off */
		ctx->scratch.size = PAGE_ALIGN(icp->reply[9]);
		ctx->scratch.va[0] = dma_alloc_coherent(icp->dev, ctx->scratch.size, &ctx->scratch.dma[0], GFP_KERNEL);
		if (!ctx->scratch.va[0])
			return -ENOMEM;
	}
	return 0;
}

static int icp_stream_on(struct icp_ctx *ctx)
{
	struct icp *icp = ctx->icp;
	int ret;

	guard(mutex)(&icp->lock);
	if (icp->active || icp->on)
		return -EBUSY;
	scoped_guard(mutex, &ctx->recipe_lock) {
		ret = ctx->recipe ? icp_apply_formats(ctx, ctx->recipe) : -EINVAL;
		if (ret) {
			dev_err(icp->dev, "no recipe for these frame sizes\n");
			return ret;
		}
		ret = icp_refs_alloc(ctx);
		if (ret)
			return ret;
		icp->pixels = ctx->fmt[0].width * ctx->fmt[0].height;
		ret = icp_start(icp);
		if (ret)
			goto refs;
		ret = icp_session(icp, ctx);
	}
	if (ret) {
		icp_stop(icp);
		goto refs;
	}
	ctx->seq = 0;
	icp->active = ctx;
	return 0;
refs:
	icp_refs_free(ctx);
	return ret;
}

static void icp_stream_off(struct icp_ctx *ctx)
{
	struct icp *icp = ctx->icp;
	u32 destroy[12] = { 48, CMD_ASYNC_DIRECT, OP_IPE_DESTROY, 0, 0, 0, 0, 1, icp->handle };

	guard(mutex)(&icp->lock);
	if (icp->active != ctx)
		return;
	if (icp->on) {
		icp_call(icp, destroy, MSG_ASYNC_DIRECT_ACK);
		icp_stop(icp);
	}
	icp->active = NULL;
	icp_refs_free(ctx);
}

/* ------------------------------ jobs ------------------------------ */

static void icp_job_done(struct icp *icp, bool ok)
{
	struct icp_ctx *ctx;

	scoped_guard(spinlock_irqsave, &icp->job_lock) {
		ctx = icp->job;
		icp->job = NULL;
	}
	if (!ctx)
		return;		/* the watchdog was first */
	cancel_delayed_work(&icp->watchdog);
	icp->last_us = ktime_us_delta(ktime_get(), icp->started);
	icp->max_us = max(icp->max_us, icp->last_us);
	icp->frames++;
	icp->errors += !ok;
	v4l2_m2m_buf_done_and_job_finish(icp->m2m, ctx->fh.m2m_ctx,
					 ok ? VB2_BUF_STATE_DONE : VB2_BUF_STATE_ERROR);
}

static void icp_watchdog(struct work_struct *work)
{
	struct icp *icp = container_of(work, struct icp, watchdog.work);

	/* the frame it was set for may be done and another one running */
	if (!READ_ONCE(icp->job) || ktime_ms_delta(ktime_get(), READ_ONCE(icp->started)) + 20 < timeout_ms)
		return;
	dev_err(icp->dev, "frame timed out, status %#x, last words: %.200s\n",
		readl(icp->csr + CSR_A5_STATUS), (char *)icp_sh(icp, SH_SFR + 4));
	icp->dead = true;	/* the rest of the stream fails, the next one starts anew */
	icp_job_done(icp, false);
}

static void icp_device_run(void *priv)
{
	struct ipe_layout l = {
		.cores = clamp(READ_ONCE(ipe_cores), 1, 2),
		.frame = IOVA_SHARED + SH_FRAME, .recipe = IOVA_SHARED + SH_RECIPE,
		.array = IOVA_SHARED + SH_ARRAY,
		.scratch = IOVA_SHARED + SH_SCRATCH, .scratch_size = SCRATCH_SIZE,
		.cdm = IOVA_SHARED + SH_CDM, .cdm_size = IPE_CDM_MAX,
	};
	struct icp_ctx *ctx = priv;
	struct icp *icp = ctx->icp;
	struct vb2_v4l2_buffer *src = v4l2_m2m_next_src_buf(ctx->fh.m2m_ctx);
	struct vb2_v4l2_buffer *dst = v4l2_m2m_next_dst_buf(ctx->fh.m2m_ctx);
	void *frame = icp->work, *array = frame + IPE_FRAME_SIZE, *recipe = array + IPE_ARRAY_MAX;
	u32 addr[IPE_PORTS] = { 0 }, size, i, id = ctx->seq & 1;
	struct ipe_ica *ica;
	bool small_ok = true;
	const u32 cmd[] = { 40, CMD_ASYNC_INDIRECT, OP_IPE_FRAME, 0, 0, ctx->seq, 0, 1, icp->handle, l.frame };

	v4l2_m2m_buf_copy_metadata(src, dst);
	src->sequence = dst->sequence = ctx->seq++;
	vb2_set_plane_payload(&dst->vb2_buf, 0, ctx->fmt[1].stride * ctx->fmt[1].height * 3 / 2);

	addr[IPE_PORT_IN] = vb2_dma_contig_plane_dma_addr(&src->vb2_buf, 0);
	addr[IPE_PORT_OUT] = vb2_dma_contig_plane_dma_addr(&dst->vb2_buf, 0);
	for (i = 0; i < IPE_REFS; i++) {
		addr[IPE_PORT_REF_IN + i] = ctx->ref[i].dma[id];
		addr[IPE_PORT_REF_OUT + i] = ctx->ref[i].dma[!id];
	}
	if (ctx->scratch.va[0]) {
		l.scratch = ctx->scratch.dma[0];
		l.scratch_size = ctx->scratch.size;
	}
	/* Not in the shared block itself: it is uncached and the firmware could change it meanwhile */
	scoped_guard(mutex, &ctx->recipe_lock) {
		size = ctx->recipe_size;
		memcpy(recipe, ctx->recipe, size);
		ica = ctx->ica[src->vb2_buf.index];
		ctx->ica[src->vb2_buf.index] = NULL;
		i = ica ? ipe_ica_table(recipe) : 0;
		if (i)
			memcpy(recipe + i, ica->table, sizeof(ica->table));
		kfree(ica);
	}
	for (i = 0; i < IPE_SMALLS; i++) {
		const struct ipe_image *im = ipe_port(recipe, IPE_PORT_SMALL + i);
		const struct icp_small *s = &ctx->small[src->vb2_buf.index][i];

		if (im->format && s->size < ipe_image_size(im))
			small_ok = false;
		addr[IPE_PORT_SMALL + i] = s->dma;
	}
	ipe_frame_build(frame, array, recipe, &l, addr, ctx->seq);
	memcpy(icp_sh(icp, SH_FRAME), frame, IPE_FRAME_SIZE);
	memcpy(icp_sh(icp, SH_ARRAY), array, IPE_ARRAY_MAX);
	memcpy(icp_sh(icp, SH_RECIPE), recipe, size);

	WRITE_ONCE(icp->started, ktime_get());
	scoped_guard(spinlock_irqsave, &icp->job_lock)
		icp->job = ctx;
	schedule_delayed_work(&icp->watchdog, msecs_to_jiffies(timeout_ms));
	if (!small_ok)
		dev_err_ratelimited(icp->dev, "no small picture for buffer %u, or it is too short\n", src->vb2_buf.index);
	if (!small_ok || icp->dead || icp_send(icp, cmd))
		icp_job_done(icp, false);
}

static const struct v4l2_m2m_ops icp_m2m_ops = {
	.device_run = icp_device_run,
};

/* ------------------------------ V4L2 ------------------------------ */

static struct icp_ctx *icp_ctx(struct file *file)
{
	return container_of(file_to_v4l2_fh(file), struct icp_ctx, fh);
}

static int icp_queue_setup(struct vb2_queue *q, unsigned int *nbufs, unsigned int *nplanes,
			   unsigned int sizes[], struct device *alloc_devs[])
{
	struct icp_ctx *ctx = vb2_get_drv_priv(q);
	struct icp_fmt *f = &ctx->fmt[!V4L2_TYPE_IS_OUTPUT(q->type)];
	u32 size = f->stride * f->height * 3 / 2;

	if (*nplanes)
		return *nplanes != 1 || sizes[0] < size ? -EINVAL : 0;
	*nplanes = 1;
	sizes[0] = size;
	return 0;
}

static void icp_small_unmap(struct icp_small *s)
{
	if (s->sgt)
		dma_buf_unmap_attachment_unlocked(s->att, s->sgt, DMA_TO_DEVICE);
	if (s->att)
		dma_buf_detach(s->buf, s->att);
	s->sgt = NULL;
	s->att = NULL;
	s->size = 0;
}

static void icp_small_free(struct icp_small *s)
{
	icp_small_unmap(s);
	if (s->buf)
		dma_buf_put(s->buf);
	memset(s, 0, sizeof(*s));
}

/*
 * Where the small picture is for the hardware, found when its buffer is queued. Most often it lies in that very
 * buffer, which is mapped already: 24 buffers of 4K P010 mapped twice do not fit below 2 GiB.
 */
static int icp_small_map(struct icp_small *s, struct vb2_buffer *vb)
{
	struct scatterlist *sg;
	dma_addr_t end;
	int i, ret;

	if (!s->buf)
		return 0;
	if (s->buf == vb->planes[0].dbuf && s->offset < vb2_plane_size(vb, 0)) {
		icp_small_unmap(s);
		s->dma = vb2_dma_contig_plane_dma_addr(vb, 0) + s->offset;
		s->size = vb2_plane_size(vb, 0) - s->offset;
		return 0;
	}
	if (s->sgt)
		return 0;
	s->size = 0;
	s->att = dma_buf_attach(s->buf, vb->vb2_queue->dev);
	if (IS_ERR(s->att)) {
		ret = PTR_ERR(s->att);
		s->att = NULL;
		return ret;
	}
	s->sgt = dma_buf_map_attachment_unlocked(s->att, DMA_TO_DEVICE);
	if (IS_ERR(s->sgt)) {
		ret = PTR_ERR(s->sgt);
		s->sgt = NULL;
		goto fail;
	}
	/* the hardware takes one address: only what lies in a row from there counts */
	s->dma = end = sg_dma_address(s->sgt->sgl);
	for_each_sgtable_dma_sg(s->sgt, sg, i) {
		if (sg_dma_address(sg) != end)
			break;
		end += sg_dma_len(sg);
	}
	ret = -EINVAL;
	if (s->offset >= end - s->dma)
		goto fail;
	s->dma += s->offset;
	s->size = end - s->dma;
	return 0;
fail:
	icp_small_unmap(s);
	return ret;
}

static int icp_buf_prepare(struct vb2_buffer *vb)
{
	struct icp_ctx *ctx = vb2_get_drv_priv(vb->vb2_queue);
	struct icp_fmt *f = &ctx->fmt[!V4L2_TYPE_IS_OUTPUT(vb->vb2_queue->type)];
	u32 size = f->stride * f->height * 3 / 2;
	dma_addr_t dma = vb2_dma_contig_plane_dma_addr(vb, 0);
	int i, ret = 0;

	to_vb2_v4l2_buffer(vb)->field = V4L2_FIELD_NONE;
	if (vb2_plane_size(vb, 0) < size)
		return -EINVAL;
	/* outside of this window the firmware's memory map says something else */
	if (dma < IOVA_IO || dma + size > (u64)IOVA_IO + IO_SPAN)
		return -EFAULT;
	for (i = 0; !ret && V4L2_TYPE_IS_OUTPUT(vb->vb2_queue->type) && i < IPE_SMALLS; i++)
		ret = icp_small_map(&ctx->small[vb->index][i], vb);
	return ret;
}

static void icp_buf_queue(struct vb2_buffer *vb)
{
	struct icp_ctx *ctx = vb2_get_drv_priv(vb->vb2_queue);

	v4l2_m2m_buf_queue(ctx->fh.m2m_ctx, to_vb2_v4l2_buffer(vb));
}

static void icp_return_buffers(struct vb2_queue *q, enum vb2_buffer_state state)
{
	struct icp_ctx *ctx = vb2_get_drv_priv(q);
	struct vb2_v4l2_buffer *b;

	while ((b = V4L2_TYPE_IS_OUTPUT(q->type) ? v4l2_m2m_src_buf_remove(ctx->fh.m2m_ctx) :
						   v4l2_m2m_dst_buf_remove(ctx->fh.m2m_ctx)))
		v4l2_m2m_buf_done(b, state);
}

/* The session starts with the second queue, when both formats are final, and ends with either */
static int icp_start_streaming(struct vb2_queue *q, unsigned int count)
{
	struct icp_ctx *ctx = vb2_get_drv_priv(q);
	struct vb2_queue *other = v4l2_m2m_get_vq(ctx->fh.m2m_ctx, V4L2_TYPE_IS_OUTPUT(q->type) ?
						  V4L2_BUF_TYPE_VIDEO_CAPTURE : V4L2_BUF_TYPE_VIDEO_OUTPUT);
	int ret;

	if (!vb2_is_streaming(other))
		return 0;
	ret = icp_stream_on(ctx);
	if (ret)
		icp_return_buffers(q, VB2_BUF_STATE_QUEUED);
	return ret;
}

static void icp_stop_streaming(struct vb2_queue *q)
{
	icp_stream_off(vb2_get_drv_priv(q));
	icp_return_buffers(q, VB2_BUF_STATE_ERROR);
}

static const struct vb2_ops icp_qops = {
	.queue_setup = icp_queue_setup,
	.buf_prepare = icp_buf_prepare,
	.buf_queue = icp_buf_queue,
	.start_streaming = icp_start_streaming,
	.stop_streaming = icp_stop_streaming,
};

static int icp_queue_init(void *priv, struct vb2_queue *src, struct vb2_queue *dst)
{
	struct icp_ctx *ctx = priv;
	int i, ret = 0;

	src->type = V4L2_BUF_TYPE_VIDEO_OUTPUT;
	dst->type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	for (i = 0; !ret && i < 2; i++) {
		struct vb2_queue *q = i ? dst : src;

		q->io_modes = VB2_MMAP | VB2_DMABUF;
		q->drv_priv = ctx;
		q->buf_struct_size = sizeof(struct v4l2_m2m_buffer);
		q->ops = &icp_qops;
		q->mem_ops = &vb2_dma_contig_memops;
		q->timestamp_flags = V4L2_BUF_FLAG_TIMESTAMP_COPY;
		q->lock = &ctx->icp->vlock;
		q->dev = ctx->icp->dev;
		ret = vb2_queue_init(q);
	}
	return ret;
}

static int icp_querycap(struct file *file, void *priv, struct v4l2_capability *cap)
{
	strscpy(cap->driver, ICP_NAME, sizeof(cap->driver));
	strscpy(cap->card, "SDM845 IPE", sizeof(cap->card));
	return 0;
}

static int icp_enum_fmt(struct file *file, void *priv, struct v4l2_fmtdesc *f)
{
	if (f->index > 1)
		return -EINVAL;
	f->pixelformat = f->index ? V4L2_PIX_FMT_P010 : V4L2_PIX_FMT_NV12;
	return 0;
}

static void icp_fill_fmt(const struct icp_fmt *s, struct v4l2_pix_format *p)
{
	p->width = s->width;
	p->height = s->height;
	p->pixelformat = s->ten ? V4L2_PIX_FMT_P010 : V4L2_PIX_FMT_NV12;
	p->field = V4L2_FIELD_NONE;
	p->bytesperline = s->stride;
	p->sizeimage = s->stride * s->height * 3 / 2;
	p->colorspace = s->colorspace;
	p->xfer_func = s->xfer;
	p->ycbcr_enc = s->ycbcr;
	p->quantization = s->quant;
}

static int icp_g_fmt(struct file *file, void *priv, struct v4l2_format *f)
{
	icp_fill_fmt(&icp_ctx(file)->fmt[!V4L2_TYPE_IS_OUTPUT(f->type)], &f->fmt.pix);
	return 0;
}

static int icp_try_fmt(struct file *file, void *priv, struct v4l2_format *f)
{
	struct v4l2_pix_format *p = &f->fmt.pix;
	struct icp_fmt s = {
		.width = clamp(p->width, 64, 4608) & ~1,
		.height = clamp(p->height, 64, 3456) & ~1,
		.colorspace = p->colorspace, .xfer = p->xfer_func,
		.ycbcr = p->ycbcr_enc, .quant = p->quantization,
		.ten = p->pixelformat == V4L2_PIX_FMT_P010,
	};

	/* a longer line is fine, buffers come from the camera or the encoder */
	s.stride = ALIGN(clamp(p->bytesperline, s.width << s.ten, 8192u << s.ten), 64);
	icp_fill_fmt(&s, p);
	return 0;
}

static int icp_s_fmt(struct file *file, void *priv, struct v4l2_format *f)
{
	struct icp_ctx *ctx = icp_ctx(file);
	struct v4l2_pix_format *p = &f->fmt.pix;

	if (vb2_is_busy(v4l2_m2m_get_vq(ctx->fh.m2m_ctx, f->type)))
		return -EBUSY;
	icp_try_fmt(file, priv, f);
	ctx->fmt[!V4L2_TYPE_IS_OUTPUT(f->type)] = (struct icp_fmt){
		p->width, p->height, p->bytesperline, p->colorspace, p->xfer_func, p->ycbcr_enc, p->quantization,
		p->pixelformat == V4L2_PIX_FMT_P010
	};
	return 0;
}

static int icp_load_recipe(struct icp_ctx *ctx, const struct ipe_recipe_load *a)
{
	void *new;
	u32 size;
	int ret;

	guard(mutex)(&ctx->recipe_lock);
	if (a->offset && !ctx->recipe)
		return -EINVAL;
	size = a->offset ? ctx->recipe_size : a->size;
	if (!a->size || size > IPE_RECIPE_MAX || a->offset > size || a->size > size - a->offset)
		return -EINVAL;
	new = kvmalloc(size, GFP_KERNEL);
	if (!new)
		return -ENOMEM;
	if (a->offset)
		memcpy(new, ctx->recipe, size);
	if (copy_from_user(new + a->offset, u64_to_user_ptr(a->ptr), a->size)) {
		kvfree(new);
		return -EFAULT;
	}
	ret = ipe_recipe_check(new, size);
	if (ret) {
		dev_err(ctx->icp->dev, "recipe refused by check %d\n", -ret);
		ret = -EINVAL;
	}
	/* While streaming the firmware and the references are set up for these formats */
	if (!ret && ctx->icp->active == ctx) {
		ret = icp_apply_formats(ctx, new);
		if (!ret && memcmp(new + ((struct ipe_recipe *)new)->cfgio,
				   ctx->recipe + ((struct ipe_recipe *)ctx->recipe)->cfgio, IPE_CFGIO_SIZE))
			ret = -EBUSY;
	}
	if (ret) {
		kvfree(new);
		return ret;
	}
	kvfree(ctx->recipe);
	ctx->recipe = new;
	ctx->recipe_size = size;
	return 0;
}

static int icp_set_ica(struct icp_ctx *ctx, const struct ipe_ica *a)
{
	struct ipe_ica *new;

	guard(mutex)(&ctx->recipe_lock);
	if (a->index >= ARRAY_SIZE(ctx->ica) || !ctx->recipe || !ipe_ica_table(ctx->recipe))
		return -EINVAL;
	new = kmemdup(a, sizeof(*a), GFP_KERNEL);
	if (!new)
		return -ENOMEM;
	kfree(ctx->ica[a->index]);
	ctx->ica[a->index] = new;
	return 0;
}

/* Called under vlock, as the queues */
static int icp_set_small(struct icp_ctx *ctx, const struct ipe_small *a)
{
	struct icp_small *s;
	struct vb2_buffer *vb;
	struct dma_buf *buf = NULL;

	if (a->index >= ARRAY_SIZE(ctx->small) || !a->level || a->level > IPE_SMALLS || a->offset & 63)
		return -EINVAL;
	vb = vb2_get_buffer(v4l2_m2m_get_src_vq(ctx->fh.m2m_ctx), a->index);
	if (vb && vb->state != VB2_BUF_STATE_DEQUEUED)
		return -EBUSY;
	if (a->fd >= 0) {
		buf = dma_buf_get(a->fd);
		if (IS_ERR(buf))
			return PTR_ERR(buf);
		if (a->offset >= buf->size) {
			dma_buf_put(buf);
			return -EINVAL;
		}
	}
	s = &ctx->small[a->index][a->level - 1];
	icp_small_free(s);
	s->buf = buf;
	s->offset = buf ? a->offset : 0;
	return 0;
}

static long icp_default(struct file *file, void *priv, bool valid_prio, unsigned int cmd, void *arg)
{
	switch (cmd) {
	case VIDIOC_IPE_RECIPE:
		return icp_load_recipe(icp_ctx(file), arg);
	case VIDIOC_IPE_ICA:
		return icp_set_ica(icp_ctx(file), arg);
	case VIDIOC_IPE_SMALL:
		return icp_set_small(icp_ctx(file), arg);
	default:
		return -ENOTTY;
	}
}

static const struct v4l2_ioctl_ops icp_ioctls = {
	.vidioc_querycap = icp_querycap,
	.vidioc_enum_fmt_vid_cap = icp_enum_fmt,
	.vidioc_enum_fmt_vid_out = icp_enum_fmt,
	.vidioc_g_fmt_vid_cap = icp_g_fmt,
	.vidioc_g_fmt_vid_out = icp_g_fmt,
	.vidioc_try_fmt_vid_cap = icp_try_fmt,
	.vidioc_try_fmt_vid_out = icp_try_fmt,
	.vidioc_s_fmt_vid_cap = icp_s_fmt,
	.vidioc_s_fmt_vid_out = icp_s_fmt,
	.vidioc_reqbufs = v4l2_m2m_ioctl_reqbufs,
	.vidioc_querybuf = v4l2_m2m_ioctl_querybuf,
	.vidioc_qbuf = v4l2_m2m_ioctl_qbuf,
	.vidioc_dqbuf = v4l2_m2m_ioctl_dqbuf,
	.vidioc_prepare_buf = v4l2_m2m_ioctl_prepare_buf,
	.vidioc_create_bufs = v4l2_m2m_ioctl_create_bufs,
	.vidioc_expbuf = v4l2_m2m_ioctl_expbuf,
	.vidioc_streamon = v4l2_m2m_ioctl_streamon,
	.vidioc_streamoff = v4l2_m2m_ioctl_streamoff,
	.vidioc_default = icp_default,
};

static int icp_open(struct file *file)
{
	struct icp *icp = video_drvdata(file);
	struct icp_ctx *ctx = kzalloc(sizeof(*ctx), GFP_KERNEL);
	int ret;

	if (!ctx)
		return -ENOMEM;
	ctx->icp = icp;
	mutex_init(&ctx->recipe_lock);
	ctx->fmt[0] = ctx->fmt[1] = (struct icp_fmt){ 1920, 1080, 1920, V4L2_COLORSPACE_REC709 };
	v4l2_fh_init(&ctx->fh, &icp->vdev);
	ctx->fh.m2m_ctx = v4l2_m2m_ctx_init(icp->m2m, ctx, icp_queue_init);
	if (IS_ERR(ctx->fh.m2m_ctx)) {
		ret = PTR_ERR(ctx->fh.m2m_ctx);
		v4l2_fh_exit(&ctx->fh);
		kfree(ctx);
		return ret;
	}
	v4l2_fh_add(&ctx->fh, file);
	return 0;
}

static int icp_release(struct file *file)
{
	struct icp_ctx *ctx = icp_ctx(file);

	mutex_lock(&ctx->icp->vlock);
	v4l2_m2m_ctx_release(ctx->fh.m2m_ctx);
	mutex_unlock(&ctx->icp->vlock);
	v4l2_fh_del(&ctx->fh, file);
	v4l2_fh_exit(&ctx->fh);
	kvfree(ctx->recipe);
	for (int i = 0; i < ARRAY_SIZE(ctx->ica); i++)
		kfree(ctx->ica[i]);
	for (int i = 0; i < ARRAY_SIZE(ctx->small) * IPE_SMALLS; i++)
		icp_small_free(&ctx->small[i / IPE_SMALLS][i % IPE_SMALLS]);
	kfree(ctx);
	return 0;
}

static const struct v4l2_file_operations icp_fops = {
	.owner = THIS_MODULE,
	.open = icp_open,
	.release = icp_release,
	.poll = v4l2_m2m_fop_poll,
	.unlocked_ioctl = video_ioctl2,
	.mmap = v4l2_m2m_fop_mmap,
};

/* ------------------------------ first steps ------------------------------ */

/*
 * echo N > stage: go N steps up and all the way down again.
 * 1 power, clocks, identification   2 start the firmware   3 ping it
 */
static ssize_t icp_stage_write(struct file *file, const char __user *buf, size_t n, loff_t *pos)
{
	struct icp *icp = file->private_data;
	const u32 ping[] = { 16, CMD_PING, 0x1cebabe, 0 };
	unsigned int stage, i;
	int ret = kstrtouint_from_user(buf, n, 0, &stage);

	if (ret || !stage || stage > 3)
		return ret ?: -EINVAL;
	guard(mutex)(&icp->lock);
	if (icp->active || icp->on)
		return -EBUSY;
	ret = icp_power_on(icp);
	if (ret)
		return ret;
	dev_info(icp->dev, "titan %#x, capability %#x, A5 version %#x, status %#x\n",
		 readl(icp->cpas + CPAS_TITAN_VERSION), readl(icp->cpas + CPAS_CAPABILITY),
		 readl(icp->csr), readl(icp->csr + CSR_A5_STATUS));
	for (i = 0; i < ARRAY_SIZE(icp_cores); i++)
		dev_info(icp->dev, "%s: switch %#x, state %#x\n", icp_cores[i],
			 readl(icp->cpas + icp_core_switch[i].ctrl), readl(icp->cpas + icp_core_switch[i].status));
	if (stage > 1) {
		ret = icp_boot(icp);
		if (!ret)
			dev_info(icp->dev, "firmware %#x runs\n", readl(icp->csr + CSR_FW_VERSION));
		if (!ret && stage > 2) {
			ret = icp_call(icp, ping, MSG_PING_ACK);
			if (!ret)
				dev_info(icp->dev, "ping: %s\n", icp->reply[2] == ping[2] ? "ok" : "wrong answer");
		}
		icp_shutdown(icp);
	}
	icp_power_off(icp);
	return ret ?: n;
}

static const struct file_operations icp_stage_fops = {
	.owner = THIS_MODULE,
	.open = simple_open,
	.write = icp_stage_write,
};

/* ------------------------------ device ------------------------------ */

static void icp_domains_detach(void *data)
{
	dev_pm_domain_detach_list(data);
}

static int icp_attach(struct icp *icp, const char * const *names, u32 n, u32 flags,
		      struct dev_pm_domain_list **list)
{
	const struct dev_pm_domain_attach_data data = {
		.pd_names = names, .num_pd_names = n, .pd_flags = flags
	};
	int ret = dev_pm_domain_attach_list(icp->dev, &data, list);

	if (ret != n)
		return dev_err_probe(icp->dev, ret < 0 ? ret : -ENODEV, "power domains\n");
	return devm_add_action_or_reset(icp->dev, icp_domains_detach, *list);
}

static int icp_probe(struct platform_device *pdev)
{
	static const char * const regs[] = { "a5", "cpas", "ipe0", "ipe1" };
	struct device *dev = &pdev->dev;
	struct icp *icp = devm_kzalloc(dev, sizeof(*icp), GFP_KERNEL);
	void __iomem **map[] = { &icp->csr, &icp->cpas, &icp->ipe[0], &icp->ipe[1] };
	int ret, i;

	if (!icp)
		return -ENOMEM;
	icp->dev = dev;
	platform_set_drvdata(pdev, icp);
	mutex_init(&icp->lock);
	mutex_init(&icp->cmd_lock);
	mutex_init(&icp->vlock);
	spin_lock_init(&icp->job_lock);
	init_completion(&icp->done);
	INIT_DELAYED_WORK(&icp->watchdog, icp_watchdog);

	icp->work = devm_kmalloc(dev, IPE_FRAME_SIZE + IPE_ARRAY_MAX + IPE_RECIPE_MAX, GFP_KERNEL);
	if (!icp->work)
		return -ENOMEM;
	for (i = 0; i < ARRAY_SIZE(regs); i++) {
		*map[i] = devm_platform_ioremap_resource_byname(pdev, regs[i]);
		if (IS_ERR(*map[i]))
			return PTR_ERR(*map[i]);
	}
	for (i = 0; i < ARRAY_SIZE(icp_clocks); i++)
		icp->clk[i].id = icp_clocks[i];
	ret = devm_clk_bulk_get(dev, ARRAY_SIZE(icp_clocks), icp->clk);
	if (ret)
		return ret;
	ret = icp_attach(icp, icp_domains, ARRAY_SIZE(icp_domains), 0, &icp->domains);
	ret = ret ?: icp_attach(icp, icp_cores, ARRAY_SIZE(icp_cores), PD_FLAG_NO_DEV_LINK, &icp->cores);
	if (ret)
		return ret;
	icp->path_mem = devm_of_icc_get(dev, "mem");
	icp->camnoc = devm_ioremap(dev, 0xac42000, 0x2000);
	icp->path_noc = devm_of_icc_get(dev, "camnoc");
	icp->path_cfg = devm_of_icc_get(dev, "cfg");
	if (IS_ERR(icp->path_noc))
		return dev_err_probe(dev, PTR_ERR(icp->path_noc), "interconnect of the camera\n");
	if (IS_ERR(icp->path_mem) || IS_ERR(icp->path_cfg))
		return dev_err_probe(dev, IS_ERR(icp->path_mem) ? PTR_ERR(icp->path_mem) :
				     PTR_ERR(icp->path_cfg), "interconnect\n");

	icp->irq = platform_get_irq(pdev, 0);
	if (icp->irq < 0)
		return icp->irq;
	/* off until the block is powered: the handler reads its registers */
	ret = devm_request_threaded_irq(dev, icp->irq, icp_irq, icp_irq_thread, IRQF_NO_AUTOEN | IRQF_ONESHOT,
					ICP_NAME, icp);
	if (ret)
		return ret;

	/*
	 * Addresses for buffers are given out from the top of the mask downwards; icp_low_take() keeps them
	 * clear of the fixed areas below IOVA_IO.
	 */
	ret = dma_set_mask_and_coherent(dev, DMA_BIT_MASK(31));
	if (ret)
		return ret;
	vb2_dma_contig_set_max_seg_size(dev, DMA_BIT_MASK(31));
	icp->iommu = iommu_get_domain_for_dev(dev);
	if (!icp->iommu || !iommu_is_dma_domain(icp->iommu))
		return dev_err_probe(dev, -ENODEV, "no IOMMU: the firmware needs its own address map\n");
	ret = icp_map_all(icp);
	if (ret)
		return ret;
	pm_runtime_enable(dev);

	ret = v4l2_device_register(dev, &icp->v4l2);
	if (ret)
		goto unmap;
	icp->m2m = v4l2_m2m_init(&icp_m2m_ops);
	if (IS_ERR(icp->m2m)) {
		ret = PTR_ERR(icp->m2m);
		goto v4l2;
	}
	icp->vdev = (struct video_device){
		.name = ICP_NAME, .fops = &icp_fops, .ioctl_ops = &icp_ioctls, .vfl_dir = VFL_DIR_M2M,
		.release = video_device_release_empty, .lock = &icp->vlock, .v4l2_dev = &icp->v4l2,
		.device_caps = V4L2_CAP_VIDEO_M2M | V4L2_CAP_STREAMING,
	};
	video_set_drvdata(&icp->vdev, icp);
	ret = video_register_device(&icp->vdev, VFL_TYPE_VIDEO, -1);
	if (ret)
		goto m2m;

	icp->debugfs = debugfs_create_dir(ICP_NAME, NULL);
	debugfs_create_file("stage", 0200, icp->debugfs, icp, &icp_stage_fops);
	debugfs_create_u32("frames", 0400, icp->debugfs, &icp->frames);
	debugfs_create_u32("errors", 0400, icp->debugfs, &icp->errors);
	debugfs_create_u32("last_us", 0400, icp->debugfs, &icp->last_us);
	debugfs_create_u32("max_us", 0600, icp->debugfs, &icp->max_us);
	dev_info(dev, "%s, nothing is powered yet\n", video_device_node_name(&icp->vdev));
	return 0;
m2m:
	v4l2_m2m_release(icp->m2m);
v4l2:
	v4l2_device_unregister(&icp->v4l2);
unmap:
	pm_runtime_disable(dev);
	icp_unmap_all(icp);
	return ret;
}

static void icp_remove(struct platform_device *pdev)
{
	struct icp *icp = platform_get_drvdata(pdev);

	debugfs_remove_recursive(icp->debugfs);
	video_unregister_device(&icp->vdev);
	cancel_delayed_work_sync(&icp->watchdog);
	v4l2_m2m_release(icp->m2m);
	v4l2_device_unregister(&icp->v4l2);
	pm_runtime_disable(&pdev->dev);
	icp_unmap_all(icp);
}

/* The domains lose power in system sleep and the firmware with them: start it again afterwards */
static int icp_suspend(struct device *dev)
{
	struct icp *icp = dev_get_drvdata(dev);

	v4l2_m2m_suspend(icp->m2m);	/* waits for the running frame */
	guard(mutex)(&icp->lock);
	if (icp->on)
		icp_stop(icp);
	return 0;
}

static int icp_resume(struct device *dev)
{
	struct icp *icp = dev_get_drvdata(dev);

	scoped_guard(mutex, &icp->lock) {
		if (icp->active && !icp_start(icp) && icp_session(icp, icp->active))
			icp->dead = true;
		if (icp->active && !icp->on)
			icp->dead = true;
	}
	v4l2_m2m_resume(icp->m2m);
	return 0;
}
static DEFINE_SIMPLE_DEV_PM_OPS(icp_pm, icp_suspend, icp_resume);

static const struct of_device_id icp_match[] = {
	{ .compatible = "qcom,sdm845-icp-ipe" },
	{ }
};
MODULE_DEVICE_TABLE(of, icp_match);

static struct platform_driver icp_driver = {
	.probe = icp_probe,
	.remove = icp_remove,
	.driver = {
		.name = ICP_NAME,
		.of_match_table = icp_match,
		.suppress_bind_attrs = true,	/* unbinding with an open file would free it */
		.pm = pm_sleep_ptr(&icp_pm),
	},
};
module_platform_driver(icp_driver);

MODULE_DESCRIPTION("SDM845 ICP firmware loader and IPE mem2mem driver");
MODULE_FIRMWARE("CAMERA_ICP.elf");
MODULE_LICENSE("GPL");
MODULE_IMPORT_NS("DMA_BUF");
