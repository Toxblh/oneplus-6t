// SPDX-License-Identifier: GPL-2.0
/*
 * FD 4.1 of the SDM845: the hardware face detector of the camera block. An experiment: one Y8 picture
 * in, the faces out, by an ioctl on /dev/camfd. The block has power only inside a call.
 *
 * Registers: cam_fd (cam_fd_hw_v41.h, cam_fd_hw_core.c) and the older camera_v2/fd (msm_fd_regs.h) of
 * the open msm kernel. The older driver also has the registers that Android sets from its closed library.
 */
#include <linux/clk.h>
#include <linux/completion.h>
#include <linux/dma-mapping.h>
#include <linux/interconnect.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/iommu.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_domain.h>
#include <linux/pm_runtime.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <dt-bindings/power/qcom,rpmhpd.h>
#include "camfd.h"

static bool probe_read = true;
module_param(probe_read, bool, 0444);
MODULE_PARM_DESC(probe_read, "read the versions once at load; 0: touch nothing");
static uint mhz = 400;
module_param(mhz, uint, 0644);
MODULE_PARM_DESC(mhz, "clock of the block: 400, 538 or 600");
static uint timeout_ms = 200;
module_param(timeout_ms, uint, 0644);

/* core */
#define CONTROL			0x000
#define  CONTROL_RESET		BIT(0)
#define  CONTROL_RUN		BIT(1)
#define RESULT_COUNT		0x004
#define CONDITION		0x008	/* direction << 2 | smallest face */
#define START_X			0x00c
#define START_Y			0x010
#define SIZE_X			0x014
#define SIZE_Y			0x018
#define THRESHOLD		0x01c
#define RESULT_ADDR		0x020
#define IMAGE_ADDR		0x024
#define WORK_ADDR		0x028
#define IMAGE_SIZE		0x02c
#define LINE_BYTES		0x030
#define RO_MODE			0x034
#define CORE_VERSION		0x038
#define RESULTS			0x400
#define RAW_RESULTS		0x800
/* wrapper, the second register range */
#define WRAPPER_VERSION		0x00
#define CGC_DISABLE		0x04
#define HW_STOP			0x08
#define SW_RESET		0x10
#define VBIF_REQ_PRIORITY	0x20
#define VBIF_PRIORITY_LEVEL	0x24
#define IRQ_MASK		0x50
#define IRQ_STATUS		0x54
#define IRQ_CLEAR		0x58
#define  IRQ_FRAME		BIT(0)
#define  IRQ_HALT		BIT(1)
#define  IRQ_RESET		BIT(2)
#define  IRQ_ALL		0x7

static const struct { u16 w, h; } sizes[] = {
	[CAMFD_320x240] = { 320, 240 }, [CAMFD_640x480] = { 640, 480 },
	[CAMFD_427x240] = { 427, 240 }, [CAMFD_854x480] = { 854, 480 },
};

static const char * const fd_clocks[] = {
	"gcc_ahb", "gcc_axi", "slow_ahb_src", "soc_ahb", "cpas_ahb", "camnoc_axi", "fd_core", "fd_core_uar"
};
#define CLK_SLOW_AHB	2
#define CLK_FD		6

enum { BUF_IMAGE, BUF_WORK, BUF_RES, BUFS };
static const size_t buf_size[BUFS] = { CAMFD_MAX_STRIDE * CAMFD_MAX_H, CAMFD_WORK, PAGE_SIZE };
#define WORK_FILL	0xa5

struct camfd {
	struct device *dev;
	struct miscdevice misc;
	void __iomem *core, *wrap;
	struct clk_bulk_data clk[ARRAY_SIZE(fd_clocks)];
	struct dev_pm_domain_list *domains;
	struct icc_path *mem, *noc, *cfg;
	int irq;
	struct mutex lock;		/* one call at a time */
	bool dead;			/* a reset failed: the block may still write, so stay away from it */
	void *va[BUFS];
	dma_addr_t dma[BUFS];

	/* shared with the interrupt; the call changes them with the interrupt off */
	struct completion done;
	u32 want;			/* the bit that completes the step */
	ktime_t start;
	u32 us, irqs, seen;
};

/* ------------------------------ power ------------------------------ */

static void fd_unvote(struct camfd *f)
{
	icc_set_bw(f->mem, 0, 0);
	icc_set_bw(f->noc, 0, 0);
	icc_set_bw(f->cfg, 0, 0);
	dev_pm_genpd_set_performance_state(f->domains->pd_devs[1], 0);
	pm_runtime_put_sync(f->dev);
}

static void fd_power_off(struct camfd *f)
{
	clk_bulk_disable_unprepare(ARRAY_SIZE(fd_clocks), f->clk);
	fd_unvote(f);
}

/* Nothing may read the block unless this returned 0 */
static int fd_power_on(struct camfd *f)
{
	const uint want = READ_ONCE(mhz);
	const u32 level = want == 400 ? RPMH_REGULATOR_LEVEL_SVS :
			  want == 538 ? RPMH_REGULATOR_LEVEL_SVS_L1 : RPMH_REGULATOR_LEVEL_TURBO;
	struct clk *clk = f->clk[CLK_FD].clk;
	u32 version;
	int ret;

	if (want != 400 && want != 538 && want != 600)
		return -EINVAL;
	ret = pm_runtime_resume_and_get(f->dev);	/* titan_top, cx */
	if (ret)
		return ret;
	ret = dev_pm_genpd_set_performance_state(f->domains->pd_devs[1], level);
	ret = ret ?: icc_set_bw(f->cfg, 0, MBps_to_icc(80));
	ret = ret ?: icc_set_bw(f->mem, MBps_to_icc(500), MBps_to_icc(1000));
	ret = ret ?: icc_set_bw(f->noc, MBps_to_icc(500), MBps_to_icc(1000));
	/* shared with the camera: never slow it down */
	if (!ret && clk_get_rate(f->clk[CLK_SLOW_AHB].clk) < 80000000)
		ret = clk_set_rate(f->clk[CLK_SLOW_AHB].clk, 80000000);
	ret = ret ?: clk_set_rate(clk, want * 1000000UL);
	/* each branch is polled until it runs: an error here means a clock that stands */
	ret = ret ?: clk_bulk_prepare_enable(ARRAY_SIZE(fd_clocks), f->clk);
	if (ret) {
		dev_err(f->dev, "power: %d, registers not touched\n", ret);
		fd_unvote(f);
		return ret;
	}
	if (pm_runtime_suspended(f->domains->pd_devs[0]) || clk_get_rate(clk) < 380000000) {
		dev_err(f->dev, "power domain off or clock at %lu Hz, registers not touched\n", clk_get_rate(clk));
		fd_power_off(f);
		return -EIO;
	}
	/* the first read of all; no write goes to a block that is not the expected one */
	version = readl(f->core + CORE_VERSION);
	if ((version & 0xf00) != 0x400) {
		dev_err(f->dev, "core version %#x is not 4.x, left alone\n", version);
		fd_power_off(f);
		return -ENODEV;
	}
	return 0;
}

/* ------------------------------ interrupt, reset ------------------------------ */

static irqreturn_t fd_irq(int irq, void *data)
{
	struct camfd *f = data;
	unsigned int i;
	u32 status;

	/* the line is taken by its edge: leave nothing raised behind */
	for (i = 0; i < 4; i++) {
		status = readl(f->wrap + IRQ_STATUS) & IRQ_ALL;
		if (!status)
			break;
		writel(IRQ_ALL, f->wrap + IRQ_CLEAR);
		f->seen |= status;
		if (status & f->want) {
			f->us = ktime_us_delta(ktime_get(), f->start);
			f->want = 0;
			complete(&f->done);
		}
	}
	if (i && ++f->irqs > 1000)
		writel(0, f->wrap + IRQ_MASK);	/* a storm: the waiting call times out */
	return i ? IRQ_HANDLED : IRQ_NONE;
}

/* One step that ends with an interrupt. The block may have only one kind enabled at a time (erratum). */
static int fd_step(struct camfd *f, u32 bit, void __iomem *reg, u32 val, unsigned int ms)
{
	disable_irq(f->irq);
	reinit_completion(&f->done);
	f->us = f->irqs = f->seen = 0;
	f->want = bit;
	writel(IRQ_ALL, f->wrap + IRQ_CLEAR);
	writel(bit, f->wrap + IRQ_MASK);
	enable_irq(f->irq);
	f->start = ktime_get();
	writel(val, reg);
	return wait_for_completion_timeout(&f->done, msecs_to_jiffies(ms)) ? 0 : -ETIMEDOUT;
}

/* with the interrupt on; the order is that of the msm driver: a reset always follows the halt */
static int fd_reset(struct camfd *f)
{
	int ret;

	writel(1, f->wrap + CGC_DISABLE);
	ret = fd_step(f, IRQ_HALT, f->wrap + HW_STOP, 1, 100);
	if (ret)	/* the msm driver goes on as well */
		dev_warn(f->dev, "no answer to halt: status %#x\n", readl(f->wrap + IRQ_STATUS));
	writel(CONTROL_RESET, f->core + CONTROL);
	ret = fd_step(f, IRQ_RESET, f->wrap + SW_RESET, 1, 100);
	if (ret)
		dev_err(f->dev, "no answer to reset: status %#x mask %#x control %#x\n",
			readl(f->wrap + IRQ_STATUS), readl(f->wrap + IRQ_MASK), readl(f->core + CONTROL));
	writel(0, f->wrap + CGC_DISABLE);
	return ret;
}

/* The block is halted before its power goes: it may still be writing */
static void fd_end(struct camfd *f)
{
	if (fd_reset(f)) {
		dev_err(f->dev, "the block did not stop: no more work until the module is loaded again\n");
		f->dead = true;
	}
	disable_irq(f->irq);
	writel(0, f->wrap + IRQ_MASK);
	fd_power_off(f);
}

static int fd_begin(struct camfd *f)
{
	int ret;

	if (f->dead)
		return -ENODEV;
	ret = fd_power_on(f);
	if (ret)
		return ret;
	enable_irq(f->irq);
	ret = fd_reset(f);
	if (ret) {
		disable_irq(f->irq);
		writel(0, f->wrap + IRQ_MASK);
		fd_power_off(f);
		return ret;
	}
	writel(4, f->wrap + VBIF_REQ_PRIORITY);
	writel(4, f->wrap + VBIF_PRIORITY_LEVEL);
	return 0;
}

/* ------------------------------ work ------------------------------ */

static int fd_info(struct camfd *f, struct camfd_info *i)
{
	int ret = fd_power_on(f);

	if (ret)
		return ret;
	*i = (struct camfd_info){
		.core_version = readl(f->core + CORE_VERSION),
		.wrapper_version = readl(f->wrap + WRAPPER_VERSION),
		.control = readl(f->core + CONTROL),
		.irq_status = readl(f->wrap + IRQ_STATUS),
		.clock_hz = clk_get_rate(f->clk[CLK_FD].clk),
	};
	fd_power_off(f);
	dev_info(f->dev, "versions: core %#x, wrapper %#x; clock %u\n", i->core_version, i->wrapper_version,
		 i->clock_hz);
	return 0;
}

static int fd_check(const struct camfd_run *r)
{
	if (r->size >= ARRAY_SIZE(sizes) || r->stride > CAMFD_MAX_STRIDE || r->stride % 16 ||
	    r->stride < sizes[r->size].w)
		return -EINVAL;
	return r->min_face > 3 || r->direction > 8 || r->threshold > 9 ? -EINVAL : 0;
}

static int fd_run(struct camfd *f, struct camfd_run *r)
{
	const u8 *work = f->va[BUF_WORK];
	unsigned int i, n;
	int ret = fd_check(r);

	if (ret)
		return ret;
	if (copy_from_user(f->va[BUF_IMAGE], u64_to_user_ptr(r->image), r->stride * sizes[r->size].h))
		return -EFAULT;
	if (r->want_raw)
		memset(f->va[BUF_WORK], WORK_FILL, CAMFD_WORK);
	r->us = r->irqs = r->irq_status = r->count = r->work_used = 0;
	memset(r->face, 0, sizeof(r->face));
	memset(r->raw, 0, sizeof(r->raw));

	ret = fd_begin(f);
	if (ret)
		return ret;
	writel(CONTROL_RESET, f->core + CONTROL);
	writel(0, f->core + CONTROL);
	writel(f->dma[BUF_IMAGE], f->core + IMAGE_ADDR);
	writel(f->dma[BUF_RES], f->core + RESULT_ADDR);	/* wrong there by an erratum, but it must be set */
	writel(1, f->core + RO_MODE);
	writel(f->dma[BUF_WORK], f->core + WORK_ADDR);
	writel(r->direction << 2 | r->min_face, f->core + CONDITION);
	writel(0, f->core + START_X);
	writel(0, f->core + START_Y);
	writel(r->threshold, f->core + THRESHOLD);
	writel(r->size, f->core + IMAGE_SIZE);
	writel(r->stride, f->core + LINE_BYTES);
	writel(sizes[r->size].w, f->core + SIZE_X);
	writel(sizes[r->size].h, f->core + SIZE_Y);

	r->result = fd_step(f, IRQ_FRAME, f->core + CONTROL, CONTROL_RUN, clamp(READ_ONCE(timeout_ms), 10, 2000));
	if (r->result)
		dev_err(f->dev, "timeout: %u interrupts, control %#x, status %#x\n", f->irqs,
			readl(f->core + CONTROL), readl(f->wrap + IRQ_STATUS));
	disable_irq(f->irq);
	r->us = f->us;
	r->irqs = f->irqs;
	r->irq_status = f->seen;
	enable_irq(f->irq);
	for (i = 0; i < ARRAY_SIZE(r->core); i++)
		r->core[i] = readl(f->core + 4 * i);
	if (!r->result) {
		r->count = readl(f->core + RESULT_COUNT);
		n = min(r->count & 0x3f, CAMFD_FACES);
		for (i = 0; i < 4 * n; i++)
			r->face[i / 4][i % 4] = readl(f->core + RESULTS + 4 * i);
		for (i = 0; r->want_raw && i < CAMFD_RAW; i++)
			r->raw[i] = readl(f->core + RAW_RESULTS + 4 * i);
	}
	fd_end(f);

	if (r->want_raw) {
		for (n = CAMFD_WORK; n && work[n - 1] == WORK_FILL; n--)
			;
		r->work_used = n;
	}
	return 0;
}

static long fd_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct camfd *f = container_of(file->private_data, struct camfd, misc);
	void __user *user = (void __user *)arg;
	int ret;

	guard(mutex)(&f->lock);
	switch (cmd) {
	case CAMFD_IOC_INFO: {
		struct camfd_info info;

		if (f->dead)
			return -ENODEV;
		ret = fd_info(f, &info);
		return ret ?: copy_to_user(user, &info, sizeof(info)) ? -EFAULT : 0;
	}
	case CAMFD_IOC_RESET:
		ret = fd_begin(f);
		if (ret)
			return ret;
		dev_info(f->dev, "reset answered after %u us, %u interrupts\n", f->us, f->irqs);
		fd_end(f);
		return f->dead ? -EIO : 0;
	case CAMFD_IOC_RUN: {
		struct camfd_run *r __free(kfree) = memdup_user(user, sizeof(*r));

		if (IS_ERR(r))
			return PTR_ERR(no_free_ptr(r));
		ret = fd_run(f, r);
		return ret ?: copy_to_user(user, r, sizeof(*r)) ? -EFAULT : 0;
	}
	}
	return -ENOTTY;
}

static const struct file_operations fd_fops = {
	.owner = THIS_MODULE,
	.unlocked_ioctl = fd_ioctl,
};

/* ------------------------------ device ------------------------------ */

static void fd_domains_detach(void *data)
{
	dev_pm_domain_detach_list(data);
}

static int fd_probe(struct platform_device *pdev)
{
	static const char * const names[] = { "top", "cx" };
	const struct dev_pm_domain_attach_data pds = { .pd_names = names, .num_pd_names = ARRAY_SIZE(names) };
	struct device *dev = &pdev->dev;
	struct camfd *f = devm_kzalloc(dev, sizeof(*f), GFP_KERNEL);
	struct iommu_domain *iommu;
	struct camfd_info info;
	int ret, i;

	if (!f)
		return -ENOMEM;
	f->dev = dev;
	platform_set_drvdata(pdev, f);
	init_completion(&f->done);
	ret = devm_mutex_init(dev, &f->lock);
	if (ret)
		return ret;
	f->core = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(f->core))
		return PTR_ERR(f->core);
	f->wrap = devm_platform_ioremap_resource(pdev, 1);
	if (IS_ERR(f->wrap))
		return PTR_ERR(f->wrap);
	for (i = 0; i < ARRAY_SIZE(fd_clocks); i++)
		f->clk[i].id = fd_clocks[i];
	ret = devm_clk_bulk_get(dev, ARRAY_SIZE(fd_clocks), f->clk);
	if (ret)
		return dev_err_probe(dev, ret, "clocks\n");
	ret = dev_pm_domain_attach_list(dev, &pds, &f->domains);
	if (ret != ARRAY_SIZE(names))
		return dev_err_probe(dev, ret < 0 ? ret : -ENODEV, "power domains\n");
	ret = devm_add_action_or_reset(dev, fd_domains_detach, f->domains);
	if (ret)
		return ret;
	f->mem = devm_of_icc_get(dev, "mem");
	f->noc = devm_of_icc_get(dev, "camnoc");
	f->cfg = devm_of_icc_get(dev, "cfg");
	if (IS_ERR(f->mem) || IS_ERR(f->noc) || IS_ERR(f->cfg))
		return dev_err_probe(dev, IS_ERR(f->mem) ? PTR_ERR(f->mem) : IS_ERR(f->noc) ? PTR_ERR(f->noc) :
				     PTR_ERR(f->cfg), "interconnect\n");

	/* without its own address map a wrong size here could write over any memory */
	iommu = iommu_get_domain_for_dev(dev);
	if (!iommu || !iommu_is_dma_domain(iommu))
		return dev_err_probe(dev, -ENODEV, "no IOMMU\n");
	ret = dma_set_mask_and_coherent(dev, DMA_BIT_MASK(31));
	if (ret)
		return ret;
	for (i = 0; i < BUFS; i++) {
		f->va[i] = dmam_alloc_coherent(dev, buf_size[i], &f->dma[i], GFP_KERNEL);
		if (!f->va[i])
			return -ENOMEM;
	}

	f->irq = platform_get_irq(pdev, 0);
	if (f->irq < 0)
		return f->irq;
	/* off until the block is powered: the handler reads its registers */
	ret = devm_request_irq(dev, f->irq, fd_irq, IRQF_NO_AUTOEN, "camfd", f);
	if (ret)
		return ret;
	ret = devm_pm_runtime_enable(dev);
	if (ret)
		return ret;

	if (probe_read) {
		ret = fd_info(f, &info);
		if (ret)
			return ret;
	}
	f->misc = (struct miscdevice){
		.minor = MISC_DYNAMIC_MINOR, .name = "camfd", .fops = &fd_fops, .mode = 0600, .parent = dev
	};
	return misc_register(&f->misc);
}

static void fd_remove(struct platform_device *pdev)
{
	struct camfd *f = platform_get_drvdata(pdev);

	misc_deregister(&f->misc);
}

static const struct of_device_id fd_match[] = {
	{ .compatible = "qcom,sdm845-camfd" },
	{ }
};
MODULE_DEVICE_TABLE(of, fd_match);

static struct platform_driver fd_driver = {
	.probe = fd_probe,
	.remove = fd_remove,
	.driver = {
		.name = "camfd",
		.of_match_table = fd_match,
		.suppress_bind_attrs = true,	/* unbinding with an open file would free it */
	},
};
module_platform_driver(fd_driver);

MODULE_DESCRIPTION("SDM845 FD 4.1 face detector, experimental");
MODULE_LICENSE("GPL");
