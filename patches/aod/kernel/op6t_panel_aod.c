// SPDX-License-Identifier: GPL-2.0-only
/*
 * Low power always-on mode of the Samsung S6E3FC2X01 panel in the OnePlus 6T.
 *
 * The panel already runs in DSI command mode: the driver passes VIDEO_BURST
 * without MODE_VIDEO, which msm takes for command mode. In that mode the panel
 * refreshes itself from its own memory, and in the low power mode it does so at
 * a fixed low brightness. The sequences and both levels are those the vendor
 * kernel uses: qcom,mdss-dsi-panel-aod-{on-command-1,on-command-3,off-new-command}.
 *
 * /sys/devices/op6t-aod/aod: 0 = normal, 10 or 50 = the low power mode, in nits.
 * A separate module, as the panel driver is built into the kernel: loading and
 * removing it needs no reboot. It follows the panel, so a power cycle resets it.
 */
#include <linux/backlight.h>
#include <linux/delay.h>
#include <linux/device.h>
#include <linux/module.h>
#include <linux/of.h>
#include <video/mipi_display.h>
#include <drm/drm_mipi_dsi.h>
#include <drm/drm_panel.h>

static struct device *root;
static struct drm_panel_follower follower;
static unsigned int aod;	/* nits, 0 = normal; under the panel's follower_lock */

#define key1_on(ctx)	mipi_dsi_dcs_write_seq_multi(ctx, 0x9f, 0xa5, 0xa5)
#define key1_off(ctx)	mipi_dsi_dcs_write_seq_multi(ctx, 0x9f, 0x5a, 0x5a)
#define key2_on(ctx)	mipi_dsi_dcs_write_seq_multi(ctx, 0xf0, 0x5a, 0x5a)
#define key2_off(ctx)	mipi_dsi_dcs_write_seq_multi(ctx, 0xf0, 0xa5, 0xa5)

static int aod_set(unsigned int nits)
{
	struct mipi_dsi_multi_context ctx = {
		.dsi = to_mipi_dsi_device(follower.panel->dev),
	};

	if (nits) {
		u8 ctrl = nits == 10 ? 0x23 : 0x22;

		mipi_dsi_dcs_write_var_seq_multi(&ctx, MIPI_DCS_WRITE_CONTROL_DISPLAY, ctrl);
	} else {
		key1_on(&ctx);
		mipi_dsi_dcs_set_display_off_multi(&ctx);
		mipi_dsi_usleep_range(&ctx, 10000, 11000);
		key1_off(&ctx);
		key2_on(&ctx);
		mipi_dsi_dcs_write_seq_multi(&ctx, 0xb0, 0x01);
		mipi_dsi_dcs_write_seq_multi(&ctx, 0xcd, 0x01);
		mipi_dsi_msleep(&ctx, 100);
		mipi_dsi_dcs_write_seq_multi(&ctx, MIPI_DCS_WRITE_CONTROL_DISPLAY, 0x28);
		key2_off(&ctx);
		key1_on(&ctx);
		mipi_dsi_dcs_write_seq_multi(&ctx, MIPI_DCS_ENTER_NORMAL_MODE);
		mipi_dsi_dcs_set_display_on_multi(&ctx);
		key1_off(&ctx);
	}
	if (!ctx.accum_err)
		aod = nits;

	return ctx.accum_err;
}

static ssize_t aod_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%u\n", READ_ONCE(aod));
}

static ssize_t aod_store(struct device *dev, struct device_attribute *attr,
			 const char *buf, size_t count)
{
	struct drm_panel *panel = follower.panel;
	unsigned int nits;
	int ret;

	ret = kstrtouint(buf, 0, &nits);
	if (ret)
		return ret;
	if (nits != 0 && nits != 10 && nits != 50)
		return -EINVAL;

	/* held by drm_panel over every power transition */
	mutex_lock(&panel->follower_lock);
	if (!panel->enabled) {
		ret = nits ? -EAGAIN : 0;
	} else if (nits != aod) {
		ret = aod_set(nits);
		if (!ret && !nits)
			ret = backlight_update_status(panel->backlight);
	}
	mutex_unlock(&panel->follower_lock);

	return ret ?: count;
}
static DEVICE_ATTR_RW(aod);

/* As in the vendor kernel: out of the low power mode before the panel goes off */
static int panel_disabling(struct drm_panel_follower *f)
{
	return aod ? aod_set(0) : 0;
}

static const struct drm_panel_follower_funcs follower_funcs = {
	.panel_disabling = panel_disabling,
};

static int __init op6t_panel_aod_init(void)
{
	struct device_node *np;
	int ret;

	if (!of_machine_is_compatible("oneplus,fajita"))
		return -ENODEV;

	/* any node that points to the panel does: the fingerprint sensor's */
	np = of_find_compatible_node(NULL, NULL, "goodix,gf3626");
	if (!np)
		return -ENODEV;

	root = root_device_register("op6t-aod");
	if (IS_ERR(root)) {
		of_node_put(np);
		return PTR_ERR(root);
	}
	device_set_node(root, of_fwnode_handle(np));

	follower.funcs = &follower_funcs;
	ret = drm_panel_add_follower(root, &follower);
	device_set_node(root, NULL);
	of_node_put(np);
	if (ret)
		goto unregister;

	if (!of_device_is_compatible(follower.panel->dev->of_node, "samsung,s6e3fc2x01")) {
		ret = -ENODEV;
		goto unfollow;
	}
	ret = device_create_file(root, &dev_attr_aod);
	if (ret)
		goto unfollow;

	return 0;

unfollow:
	drm_panel_remove_follower(&follower);
unregister:
	root_device_unregister(root);
	return ret;
}

static void __exit op6t_panel_aod_exit(void)
{
	device_remove_file(root, &dev_attr_aod);
	drm_panel_remove_follower(&follower);	/* leaves the low power mode */
	root_device_unregister(root);
}

module_init(op6t_panel_aod_init);
module_exit(op6t_panel_aod_exit);

MODULE_DESCRIPTION("Always-on low power mode of the OnePlus 6T panel");
MODULE_LICENSE("GPL");
