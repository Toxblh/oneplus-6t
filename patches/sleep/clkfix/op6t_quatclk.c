// SPDX-License-Identifier: GPL-2.0
/* One shot: switch off the speaker bit clock that sdm845_snd_shutdown() leaves on. Never stays loaded. */
#include <linux/module.h>
#include <sound/soc.h>
#define Q6AFE_LPASS_CLK_ID_QUAD_MI2S_IBIT 0x106 /* sound/soc/qcom/qdsp6/q6afe.h */

static int __init quatclk_init(void)
{
	struct snd_soc_dai_link_component c = { .dai_name = "QUAT_MI2S_RX" };
	struct snd_soc_dai *dai = snd_soc_find_dai_with_mutex(&c);

	if (!dai)
		return -ENODEV;
	if (snd_soc_dai_active(dai))
		return -EBUSY;
	pr_info("quatclk: %s off: %d\n", dai->name,
		snd_soc_dai_set_sysclk(dai, Q6AFE_LPASS_CLK_ID_QUAD_MI2S_IBIT, 0, SNDRV_PCM_STREAM_PLAYBACK));
	return -EAGAIN;
}
module_init(quatclk_init);
MODULE_DESCRIPTION("Switch off the leaked quaternary MI2S bit clock");
MODULE_LICENSE("GPL");
