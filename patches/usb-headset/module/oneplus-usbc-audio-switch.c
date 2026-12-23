// SPDX-License-Identifier: GPL-2.0
/*
 * USB-C analogue audio switch of the OnePlus 6T boards without an FSA4480:
 * three GPIOs connect the D+/D-/SBU contacts to the WCD934x headset pins.
 *
 * Order and levels follow cc_audio_adapter_detect_callback() in the OnePlus
 * kernel (techpack/audio/asoc/sdm845.c). Any mode but audio accessory means
 * USB, so a detach, a safe state or an error always ends with D+/D- back on
 * the USB PHY.
 */

#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/platform_device.h>
#include <linux/property.h>
#include <linux/usb/typec_altmode.h>
#include <linux/usb/typec_mux.h>

struct usbc_audio_switch {
	struct gpio_desc *ldo;		/* supply of the switch */
	struct gpio_desc *audio;	/* D+/D- to the codec instead of USB */
	struct gpio_desc *hs_det;	/* tells the codec that a plug is in */
	struct typec_mux_dev *mux;
	struct mutex lock;		/* serialises switching */
	bool on;
};

static void usbc_audio_switch_to(struct usbc_audio_switch *sw, bool on)
{
	mutex_lock(&sw->lock);
	if (on && !sw->on) {
		gpiod_set_value_cansleep(sw->ldo, 1);
		msleep(20);
		gpiod_set_value_cansleep(sw->audio, 1);
		gpiod_set_value_cansleep(sw->hs_det, 1);
	} else if (!on && sw->on) {
		gpiod_set_value_cansleep(sw->hs_det, 0);
		gpiod_set_value_cansleep(sw->audio, 0);
		gpiod_set_value_cansleep(sw->ldo, 0);
	}
	sw->on = on;
	mutex_unlock(&sw->lock);
}

static int usbc_audio_switch_set(struct typec_mux_dev *mux, struct typec_mux_state *state)
{
	/* TYPEC_MODE_AUDIO shares its number with alternate mode states */
	usbc_audio_switch_to(typec_mux_get_drvdata(mux),
			     !state->alt && state->mode == TYPEC_MODE_AUDIO);
	return 0;
}

static int usbc_audio_switch_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct typec_mux_desc desc = { };
	struct usbc_audio_switch *sw;

	sw = devm_kzalloc(dev, sizeof(*sw), GFP_KERNEL);
	if (!sw)
		return -ENOMEM;

	mutex_init(&sw->lock);

	/* All requested as "off": USB stays connected */
	sw->hs_det = devm_gpiod_get(dev, "hs-det", GPIOD_OUT_LOW);
	if (IS_ERR(sw->hs_det))
		return dev_err_probe(dev, PTR_ERR(sw->hs_det), "hs-det gpio\n");
	sw->audio = devm_gpiod_get(dev, "audio", GPIOD_OUT_LOW);
	if (IS_ERR(sw->audio))
		return dev_err_probe(dev, PTR_ERR(sw->audio), "audio gpio\n");
	sw->ldo = devm_gpiod_get(dev, "ldo", GPIOD_OUT_LOW);
	if (IS_ERR(sw->ldo))
		return dev_err_probe(dev, PTR_ERR(sw->ldo), "ldo gpio\n");

	desc.fwnode = dev_fwnode(dev);
	desc.drvdata = sw;
	desc.set = usbc_audio_switch_set;
	sw->mux = typec_mux_register(dev, &desc);
	if (IS_ERR(sw->mux))
		return dev_err_probe(dev, PTR_ERR(sw->mux), "typec mux\n");

	platform_set_drvdata(pdev, sw);
	return 0;
}

static void usbc_audio_switch_remove(struct platform_device *pdev)
{
	struct usbc_audio_switch *sw = platform_get_drvdata(pdev);

	typec_mux_unregister(sw->mux);
	usbc_audio_switch_to(sw, false);
}

/* never leave the port on audio through a reboot or power off */
static void usbc_audio_switch_shutdown(struct platform_device *pdev)
{
	usbc_audio_switch_to(platform_get_drvdata(pdev), false);
}

static const struct of_device_id usbc_audio_switch_of_match[] = {
	{ .compatible = "oneplus,fajita-usbc-audio-switch" },
	{ }
};
MODULE_DEVICE_TABLE(of, usbc_audio_switch_of_match);

static struct platform_driver usbc_audio_switch_driver = {
	.probe = usbc_audio_switch_probe,
	.remove = usbc_audio_switch_remove,
	.shutdown = usbc_audio_switch_shutdown,
	.driver = {
		.name = "oneplus-usbc-audio-switch",
		.of_match_table = usbc_audio_switch_of_match,
	},
};
module_platform_driver(usbc_audio_switch_driver);

MODULE_DESCRIPTION("OnePlus 6T USB-C analogue audio switch");
MODULE_LICENSE("GPL");
