// SPDX-License-Identifier: GPL-2.0
/*
 * LRME of the SDM845: the hardware motion estimator of the camera block. An experiment: one pair of
 * Y8 pictures in, the raw result out, by an ioctl on /dev/lrme. The block has power only inside a call.
 *
 * Registers: cam_lrme of the open msm kernel (cam_lrme_hw_reg.h, cam_lrme_hw_core.c).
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
#include "lrme.h"

static bool probe_read = true;
module_param(probe_read, bool, 0444);
MODULE_PARM_DESC(probe_read, "read the versions once at load; 0: touch nothing");
static uint mhz = 200;
module_param(mhz, uint, 0644);
MODULE_PARM_DESC(mhz, "clock of the block: 200, 269, 320 or 400");
static uint timeout_ms = 200;
module_param(timeout_ms, uint, 0644);

/* motion search */
#define CLC_VERSION		0x000
#define CLC_STATUS		0x004
#define CLC_MODULE_CFG		0x060
#define CLC_RANGESTEP		0x068
#define CLC_OFFSET		0x06c
#define CLC_MAX_SAD		0x070
#define CLC_MIN_TAR_MAD		0x074
#define CLC_SAD_DIFF		0x078
#define CLC_SAD_DIFF_DENOM	0x07c
#define CLC_DIST_MAP(n)		(0x080 + 4 * (n))
#define CLC_DS_CROP_H		0x0a0
#define CLC_DS_CROP_V		0x0a4
#define CLC_FORMAT		0x0a8
#define CLC_TAR_UNPACK		0x0ac
#define CLC_REF_UNPACK		0x0b0
#define CLC_SW_OVERRIDE		0x0b4
#define CLC_TAR_HEIGHT		0x0b8
#define CLC_REF_HEIGHT		0x0bc
/* reads: n 0 target, 1 reference */
#define RD_VERSION		0x200
#define RD_IRQ_MASK		0x210
#define RD_IRQ_CLEAR		0x214
#define RD_IRQ_CMD		0x218
#define RD_IRQ_STATUS		0x21c
#define RD_CMD			0x220
#define RD_CFG(n)		(0x250 + 0xa0 * (n))
#define RD_ADDR(n)		(0x258 + 0xa0 * (n))
#define RD_SIZE(n)		(0x25c + 0xa0 * (n))
#define RD_STRIDE(n)		(0x260 + 0xa0 * (n))
#define RD_UNPACK(n)		(0x264 + 0xa0 * (n))
/* writes: n 0 the picture at half size, 1 the vectors */
#define WR_VERSION		0x500
#define WR_COMPOSITE		0x510
#define WR_IRQ_MASK(n)		(0x544 + 4 * (n))
#define WR_IRQ_CLEAR(n)		(0x550 + 4 * (n))
#define WR_IRQ_STATUS(n)	(0x55c + 4 * (n))
#define WR_IRQ_CMD		0x568
#define WR_CFG(n)		(0x708 + 0x100 * (n))
#define WR_ADDR(n)		(0x714 + 0x100 * (n))
#define WR_WIDTH(n)		(0x71c + 0x100 * (n))
#define WR_HEIGHT(n)		(0x720 + 0x100 * (n))
#define WR_PACKER(n)		(0x724 + 0x100 * (n))
#define WR_STRIDE(n)		(0x728 + 0x100 * (n))
#define  WR_REG_UPDATE		BIT(1)
#define TOP_VERSION		0x900
#define TOP_TITAN_VERSION	0x904
#define TOP_RESET		0x908
#define TOP_IRQ_STATUS		0x90c
#define  TOP_RESET_DONE		BIT(0)
#define  TOP_ERROR		BIT(3)
#define  TOP_IDLE		BIT(4)
#define TOP_IRQ_MASK		0x910
#define TOP_IRQ_CLEAR		0x914
#define TOP_IRQ_CMD		0x91c
#define TOP_VIOLATION		0x924

static const char * const lrme_clocks[] = {
	"gcc_ahb", "gcc_axi", "slow_ahb_src", "soc_ahb", "cpas_ahb", "camnoc_axi", "lrme"
};
#define CLK_SLOW_AHB	2
#define CLK_LRME	6

enum { BUF_TAR, BUF_REF, BUF_RES, BUF_DS2, BUFS };
static const size_t buf_size[BUFS] = { LRME_MAX_W * LRME_MAX_H, LRME_MAX_W * LRME_MAX_H, LRME_RES_MAX, LRME_DS2_MAX };

struct lrme {
	struct device *dev;
	struct miscdevice misc;
	void __iomem *base;
	struct clk_bulk_data clk[ARRAY_SIZE(lrme_clocks)];
	struct dev_pm_domain_list *domains;
	struct icc_path *mem, *noc, *cfg;
	int irq;
	struct mutex lock;		/* one call at a time */
	bool dead;			/* a reset failed: the block may still write, so stay away from it */
	void *va[BUFS];
	dma_addr_t dma[BUFS];

	/* written by the interrupt; the call reads them with the interrupt off */
	struct completion reset_done, run_done;
	ktime_t start;
	bool updated, error;
	u32 us;
	unsigned int irqs, irq_count;
	struct lrme_irq event[16];
};

static u32 rd(struct lrme *l, u32 off)
{
	return readl(l->base + off);
}

static void wr(struct lrme *l, u32 off, u32 val)
{
	writel(val, l->base + off);
}

/* ------------------------------ power ------------------------------ */

static void lrme_power_off(struct lrme *l)
{
	clk_bulk_disable_unprepare(ARRAY_SIZE(lrme_clocks), l->clk);
	icc_set_bw(l->mem, 0, 0);
	icc_set_bw(l->noc, 0, 0);
	icc_set_bw(l->cfg, 0, 0);
	dev_pm_genpd_set_performance_state(l->domains->pd_devs[1], 0);
	pm_runtime_put_sync(l->dev);
}

/* Nothing may read the block unless this returned 0 */
static int lrme_power_on(struct lrme *l)
{
	const uint want = READ_ONCE(mhz);
	const u32 level = want <= 269 ? RPMH_REGULATOR_LEVEL_SVS :
			  want <= 320 ? RPMH_REGULATOR_LEVEL_SVS_L1 : RPMH_REGULATOR_LEVEL_TURBO;
	struct clk *clk = l->clk[CLK_LRME].clk;
	int ret;

	if (want != 200 && want != 269 && want != 320 && want != 400)
		return -EINVAL;
	ret = pm_runtime_resume_and_get(l->dev);	/* titan_top, cx */
	if (ret)
		return ret;
	ret = dev_pm_genpd_set_performance_state(l->domains->pd_devs[1], level);
	ret = ret ?: icc_set_bw(l->cfg, 0, MBps_to_icc(80));
	ret = ret ?: icc_set_bw(l->mem, MBps_to_icc(500), MBps_to_icc(1000));
	ret = ret ?: icc_set_bw(l->noc, MBps_to_icc(500), MBps_to_icc(1000));
	/* shared with the camera: never slow it down */
	if (!ret && clk_get_rate(l->clk[CLK_SLOW_AHB].clk) < 80000000)
		ret = clk_set_rate(l->clk[CLK_SLOW_AHB].clk, 80000000);
	ret = ret ?: clk_set_rate(clk, want * 1000000UL);
	/* each branch is polled until it runs: an error here means a clock that stands */
	ret = ret ?: clk_bulk_prepare_enable(ARRAY_SIZE(lrme_clocks), l->clk);
	if (ret) {
		dev_err(l->dev, "power: %d, registers not touched\n", ret);
		icc_set_bw(l->mem, 0, 0);
		icc_set_bw(l->noc, 0, 0);
		icc_set_bw(l->cfg, 0, 0);
		dev_pm_genpd_set_performance_state(l->domains->pd_devs[1], 0);
		pm_runtime_put_sync(l->dev);
		return ret;
	}
	if (pm_runtime_suspended(l->domains->pd_devs[0]) || clk_get_rate(clk) < 100000000) {
		dev_err(l->dev, "power domain off or clock at %lu Hz, registers not touched\n", clk_get_rate(clk));
		lrme_power_off(l);
		return -EIO;
	}
	return 0;
}

/* ------------------------------ interrupt, reset ------------------------------ */

static void lrme_irq_masks(struct lrme *l, bool on)
{
	wr(l, TOP_IRQ_MASK, on ? 0xffff : 0);
	wr(l, WR_IRQ_MASK(0), on ? 0xfffff : 0);
	wr(l, WR_IRQ_MASK(1), on ? 0xfffff : 0);
	wr(l, RD_IRQ_MASK, on ? 0xfffff : 0);
}

static bool lrme_irq_once(struct lrme *l)
{
	struct lrme_irq e = { .us = ktime_us_delta(ktime_get(), l->start) };

	e.top = rd(l, TOP_IRQ_STATUS);
	wr(l, TOP_IRQ_CLEAR, e.top);
	e.rd = rd(l, RD_IRQ_STATUS);
	wr(l, RD_IRQ_CLEAR, e.rd);
	e.wr0 = rd(l, WR_IRQ_STATUS(0));
	wr(l, WR_IRQ_CLEAR(0), e.wr0);
	e.wr1 = rd(l, WR_IRQ_STATUS(1));
	wr(l, WR_IRQ_CLEAR(1), e.wr1);
	wr(l, TOP_IRQ_CMD, 1);
	wr(l, WR_IRQ_CMD, 1);
	wr(l, RD_IRQ_CMD, 1);
	if (!(e.top | e.rd | e.wr0 | e.wr1))
		return false;

	if (l->irq_count < ARRAY_SIZE(l->event))
		l->event[l->irq_count++] = e;
	if (e.top & TOP_RESET_DONE)
		complete(&l->reset_done);
	if (e.wr0 & WR_REG_UPDATE)
		l->updated = true;
	if (e.top & TOP_ERROR)
		l->error = true;
	/* idle before the block took the registers belongs to the time before the start */
	if ((e.top & TOP_ERROR) || ((e.top & TOP_IDLE) && l->updated)) {
		l->us = e.us;
		complete(&l->run_done);
	}
	return true;
}

static irqreturn_t lrme_irq(int irq, void *data)
{
	struct lrme *l = data;
	unsigned int i;

	/* the line is taken by its edge: leave nothing raised behind */
	for (i = 0; i < 4 && lrme_irq_once(l); i++)
		;
	if (i && ++l->irqs > 1000)
		lrme_irq_masks(l, false);	/* a storm: the waiting call times out */
	return i ? IRQ_HANDLED : IRQ_NONE;
}

static void lrme_events_clear(struct lrme *l)
{
	reinit_completion(&l->reset_done);
	reinit_completion(&l->run_done);
	l->updated = l->error = false;
	l->us = l->irqs = l->irq_count = 0;
	l->start = ktime_get();
}

/* with the interrupt on */
static int lrme_reset(struct lrme *l)
{
	disable_irq(l->irq);
	lrme_events_clear(l);
	enable_irq(l->irq);
	lrme_irq_masks(l, true);
	wr(l, TOP_RESET, 1);
	if (wait_for_completion_timeout(&l->reset_done, msecs_to_jiffies(100))) {
		lrme_irq_masks(l, true);	/* in case the reset cleared them */
		return 0;
	}
	dev_err(l->dev, "no answer to reset: top status %#x mask %#x, %u interrupts\n",
		rd(l, TOP_IRQ_STATUS), rd(l, TOP_IRQ_MASK), l->irqs);
	return -ETIMEDOUT;
}

/* Power, interrupt and reset around a job. The job leaves the block idle, or a reset stops it. */
static int lrme_begin(struct lrme *l)
{
	int ret;

	if (l->dead)
		return -ENODEV;
	ret = lrme_power_on(l);
	if (ret)
		return ret;
	enable_irq(l->irq);
	ret = lrme_reset(l);
	if (ret) {
		disable_irq(l->irq);
		lrme_irq_masks(l, false);
		lrme_power_off(l);
	}
	return ret;
}

static void lrme_end(struct lrme *l, bool failed)
{
	if (failed && lrme_reset(l)) {
		dev_err(l->dev, "the block did not stop: no more work until the module is loaded again\n");
		l->dead = true;
	}
	disable_irq(l->irq);
	lrme_irq_masks(l, false);
	lrme_power_off(l);
}

/* ------------------------------ work ------------------------------ */

static int lrme_info(struct lrme *l, struct lrme_info *i)
{
	int ret = lrme_power_on(l);

	if (ret)
		return ret;
	*i = (struct lrme_info){
		.clc_version = rd(l, CLC_VERSION), .clc_status = rd(l, CLC_STATUS),
		.rd_version = rd(l, RD_VERSION), .rd_status = rd(l, RD_IRQ_STATUS),
		.wr_version = rd(l, WR_VERSION), .wr_status = rd(l, WR_IRQ_STATUS(0)),
		.top_version = rd(l, TOP_VERSION), .titan_version = rd(l, TOP_TITAN_VERSION),
		.top_status = rd(l, TOP_IRQ_STATUS), .violation = rd(l, TOP_VIOLATION),
		.clock_hz = clk_get_rate(l->clk[CLK_LRME].clk),
	};
	lrme_power_off(l);
	dev_info(l->dev, "versions: search %#x, read %#x, write %#x, top %#x, titan %#x; clock %u\n",
		 i->clc_version, i->rd_version, i->wr_version, i->top_version, i->titan_version, i->clock_hz);
	return 0;
}

static bool lrme_reg_allowed(u32 off)
{
	if (off & 3)
		return false;
	/* never an address, an interrupt or a start register */
	return (off >= CLC_MODULE_CFG && off <= CLC_REF_HEIGHT) ||
	       (off >= WR_WIDTH(0) && off <= WR_STRIDE(0)) || (off >= WR_WIDTH(1) && off <= WR_STRIDE(1));
}

static void lrme_setup(struct lrme *l, const struct lrme_run *r)
{
	const u32 w = r->width, h = r->height;
	const u32 res = DIV_ROUND_UP(w, LRME_BLOCK_W) * DIV_ROUND_UP(h, LRME_BLOCK_H) * r->record_size;
	unsigned int i;

	wr(l, CLC_MODULE_CFG, BIT(0) | BIT(10) | BIT(13));	/* on, finer than a pixel, unknown */
	wr(l, CLC_RANGESTEP, LRME_BLOCK_H << 12 | LRME_BLOCK_W << 8 | 8 << 4 | 12);
	wr(l, CLC_OFFSET, 0);
	wr(l, CLC_MAX_SAD, 1200);		/* of 96 pixels */
	wr(l, CLC_MIN_TAR_MAD, 96);
	wr(l, CLC_SAD_DIFF, 5);
	wr(l, CLC_SAD_DIFF_DENOM, 384);
	wr(l, CLC_DIST_MAP(0), 0);
	for (i = 1; i < 8; i++)
		wr(l, CLC_DIST_MAP(i), 128);
	wr(l, CLC_DS_CROP_H, 0);
	wr(l, CLC_DS_CROP_V, 0);
	wr(l, CLC_FORMAT, (r->record_size == 14) << 8 | 2 << 4 | 2);	/* 2: 8 bits */
	wr(l, CLC_TAR_UNPACK, w << 4);
	wr(l, CLC_REF_UNPACK, w << 4);
	wr(l, CLC_SW_OVERRIDE, 0);
	wr(l, CLC_TAR_HEIGHT, h);
	wr(l, CLC_REF_HEIGHT, h);

	for (i = 0; i < 2; i++) {
		wr(l, RD_SIZE(i), h << 16 | w);
		wr(l, RD_ADDR(i), l->dma[i ? BUF_REF : BUF_TAR]);
		wr(l, RD_STRIDE(i), w);
		wr(l, RD_UNPACK(i), 1);
		wr(l, RD_CFG(i), 1);
	}

	/* the vectors come as one line of bytes, without gaps between the rows of blocks */
	wr(l, WR_ADDR(1), l->dma[BUF_RES]);
	wr(l, WR_WIDTH(1), res);
	wr(l, WR_HEIGHT(1), 1);
	wr(l, WR_PACKER(1), 5);
	wr(l, WR_STRIDE(1), res);
	wr(l, WR_CFG(1), 1);
	if (r->ds2) {
		wr(l, WR_ADDR(0), l->dma[BUF_DS2]);
		wr(l, WR_WIDTH(0), w / 2);
		wr(l, WR_HEIGHT(0), h / 2);
		wr(l, WR_PACKER(0), 1);
		wr(l, WR_STRIDE(0), w / 2);
	}
	wr(l, WR_CFG(0), !!r->ds2);
	wr(l, WR_COMPOSITE, r->ds2 ? 3 : 2);

	for (i = 0; i < r->reg_count; i++)
		wr(l, r->reg[i].off, r->reg[i].val);
}

/* the ranges the msm kernel dumps itself: known to be readable */
static void lrme_dump(struct lrme *l, u32 *dump)
{
	static const u16 range[][2] = {
		{ 0x000, 0x00c }, { 0x060, 0x0c0 }, { 0x200, 0x29c }, { 0x2f0, 0x330 }, { 0x500, 0x5b4 },
		{ 0x700, 0x778 }, { 0x800, 0x878 }, { 0x900, 0x928 }
	};
	unsigned int i, off;

	for (i = 0; i < ARRAY_SIZE(range); i++)
		for (off = range[i][0]; off < range[i][1]; off += 4)
			dump[off / 4] = rd(l, off);
}

static int lrme_check(const struct lrme_run *r)
{
	unsigned int i;

	/* the reference width has 9 bits in its register, so 540 of the vendor library does not fit */
	if (r->width < 36 || r->width > 511 || r->height < 24 || r->height > LRME_MAX_H)
		return -EINVAL;
	if (r->record_size != 6 && r->record_size != 14)
		return -EINVAL;
	if (!r->res_size || r->res_size > LRME_RES_MAX || r->ds2_size > LRME_DS2_MAX)
		return -EINVAL;
	if (r->reg_count > ARRAY_SIZE(r->reg))
		return -EINVAL;
	for (i = 0; i < r->reg_count; i++)
		if (!lrme_reg_allowed(r->reg[i].off))
			return -EINVAL;
	return 0;
}

static int lrme_run(struct lrme *l, struct lrme_run *r)
{
	const size_t size = r->width * r->height;
	int ret = lrme_check(r);

	if (ret)
		return ret;
	if (copy_from_user(l->va[BUF_TAR], u64_to_user_ptr(r->tar), size) ||
	    copy_from_user(l->va[BUF_REF], u64_to_user_ptr(r->ref), size) ||
	    copy_from_user(l->va[BUF_RES], u64_to_user_ptr(r->res), r->res_size) ||
	    (r->ds2 && copy_from_user(l->va[BUF_DS2], u64_to_user_ptr(r->ds2), r->ds2_size)))
		return -EFAULT;
	r->irq_count = r->us = 0;
	memset(r->dump, 0, sizeof(r->dump));

	ret = lrme_begin(l);
	if (ret)
		return ret;
	lrme_setup(l, r);
	disable_irq(l->irq);
	lrme_events_clear(l);
	enable_irq(l->irq);

	l->start = ktime_get();
	wr(l, RD_CMD, 1);
	if (!wait_for_completion_timeout(&l->run_done, msecs_to_jiffies(clamp(READ_ONCE(timeout_ms), 10, 2000))))
		r->result = -ETIMEDOUT;
	else
		r->result = l->error ? -EIO : 0;
	if (r->result)
		dev_err(l->dev, "%s: %u interrupts, registers taken: %d, now top %#x read %#x write %#x violation %#x\n",
			r->result == -EIO ? "error" : "timeout", l->irqs, l->updated, rd(l, TOP_IRQ_STATUS),
			rd(l, RD_IRQ_STATUS), rd(l, WR_IRQ_STATUS(0)), rd(l, TOP_VIOLATION));
	lrme_dump(l, r->dump);
	disable_irq(l->irq);
	r->us = l->us;
	r->irq_count = l->irq_count;
	memcpy(r->irq, l->event, sizeof(r->irq));
	enable_irq(l->irq);
	lrme_end(l, r->result);
	dev_dbg(l->dev, "%ux%u: %d, %u us, %u interrupts\n", r->width, r->height, r->result, r->us, r->irq_count);

	if (copy_to_user(u64_to_user_ptr(r->res), l->va[BUF_RES], r->res_size) ||
	    (r->ds2 && copy_to_user(u64_to_user_ptr(r->ds2), l->va[BUF_DS2], r->ds2_size)))
		return -EFAULT;
	return 0;
}

static long lrme_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct lrme *l = container_of(file->private_data, struct lrme, misc);
	void __user *user = (void __user *)arg;
	int ret;

	guard(mutex)(&l->lock);
	switch (cmd) {
	case LRME_IOC_INFO: {
		struct lrme_info info;

		if (l->dead)
			return -ENODEV;
		ret = lrme_info(l, &info);
		return ret ?: copy_to_user(user, &info, sizeof(info)) ? -EFAULT : 0;
	}
	case LRME_IOC_RESET:
		ret = lrme_begin(l);
		if (ret)
			return ret;
		dev_info(l->dev, "reset answered after %u us, %u interrupts\n",
			 l->irq_count ? l->event[0].us : 0, l->irqs);
		lrme_end(l, false);
		return 0;
	case LRME_IOC_RUN: {
		struct lrme_run *r __free(kfree) = memdup_user(user, sizeof(*r));

		if (IS_ERR(r))
			return PTR_ERR(no_free_ptr(r));
		ret = lrme_run(l, r);
		return ret ?: copy_to_user(user, r, sizeof(*r)) ? -EFAULT : 0;
	}
	}
	return -ENOTTY;
}

static const struct file_operations lrme_fops = {
	.owner = THIS_MODULE,
	.unlocked_ioctl = lrme_ioctl,
};

/* ------------------------------ device ------------------------------ */

static void lrme_domains_detach(void *data)
{
	dev_pm_domain_detach_list(data);
}

static int lrme_probe(struct platform_device *pdev)
{
	static const char * const names[] = { "top", "cx" };
	const struct dev_pm_domain_attach_data pds = { .pd_names = names, .num_pd_names = ARRAY_SIZE(names) };
	struct device *dev = &pdev->dev;
	struct lrme *l = devm_kzalloc(dev, sizeof(*l), GFP_KERNEL);
	struct iommu_domain *iommu;
	struct lrme_info info;
	int ret, i;

	if (!l)
		return -ENOMEM;
	l->dev = dev;
	platform_set_drvdata(pdev, l);
	init_completion(&l->reset_done);
	init_completion(&l->run_done);
	ret = devm_mutex_init(dev, &l->lock);
	if (ret)
		return ret;
	l->base = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(l->base))
		return PTR_ERR(l->base);
	for (i = 0; i < ARRAY_SIZE(lrme_clocks); i++)
		l->clk[i].id = lrme_clocks[i];
	ret = devm_clk_bulk_get(dev, ARRAY_SIZE(lrme_clocks), l->clk);
	if (ret)
		return dev_err_probe(dev, ret, "clocks\n");
	ret = dev_pm_domain_attach_list(dev, &pds, &l->domains);
	if (ret != ARRAY_SIZE(names))
		return dev_err_probe(dev, ret < 0 ? ret : -ENODEV, "power domains\n");
	ret = devm_add_action_or_reset(dev, lrme_domains_detach, l->domains);
	if (ret)
		return ret;
	l->mem = devm_of_icc_get(dev, "mem");
	l->noc = devm_of_icc_get(dev, "camnoc");
	l->cfg = devm_of_icc_get(dev, "cfg");
	if (IS_ERR(l->mem) || IS_ERR(l->noc) || IS_ERR(l->cfg))
		return dev_err_probe(dev, IS_ERR(l->mem) ? PTR_ERR(l->mem) : IS_ERR(l->noc) ? PTR_ERR(l->noc) :
				     PTR_ERR(l->cfg), "interconnect\n");

	/* without its own address map a wrong size here could write over any memory */
	iommu = iommu_get_domain_for_dev(dev);
	if (!iommu || !iommu_is_dma_domain(iommu))
		return dev_err_probe(dev, -ENODEV, "no IOMMU\n");
	ret = dma_set_mask_and_coherent(dev, DMA_BIT_MASK(31));
	if (ret)
		return ret;
	for (i = 0; i < BUFS; i++) {
		l->va[i] = dmam_alloc_coherent(dev, buf_size[i], &l->dma[i], GFP_KERNEL);
		if (!l->va[i])
			return -ENOMEM;
	}

	l->irq = platform_get_irq(pdev, 0);
	if (l->irq < 0)
		return l->irq;
	/* off until the block is powered: the handler reads its registers */
	ret = devm_request_irq(dev, l->irq, lrme_irq, IRQF_NO_AUTOEN, "lrme", l);
	if (ret)
		return ret;
	ret = devm_pm_runtime_enable(dev);
	if (ret)
		return ret;

	if (probe_read) {
		ret = lrme_info(l, &info);
		if (ret)
			return ret;
	}
	l->misc = (struct miscdevice){
		.minor = MISC_DYNAMIC_MINOR, .name = "lrme", .fops = &lrme_fops, .mode = 0600, .parent = dev
	};
	return misc_register(&l->misc);
}

static void lrme_remove(struct platform_device *pdev)
{
	struct lrme *l = platform_get_drvdata(pdev);

	misc_deregister(&l->misc);
}

static const struct of_device_id lrme_match[] = {
	{ .compatible = "qcom,sdm845-lrme" },
	{ }
};
MODULE_DEVICE_TABLE(of, lrme_match);

static struct platform_driver lrme_driver = {
	.probe = lrme_probe,
	.remove = lrme_remove,
	.driver = {
		.name = "lrme",
		.of_match_table = lrme_match,
		.suppress_bind_attrs = true,	/* unbinding with an open file would free it */
	},
};
module_platform_driver(lrme_driver);

MODULE_DESCRIPTION("SDM845 LRME motion estimator, experimental");
MODULE_LICENSE("GPL");
