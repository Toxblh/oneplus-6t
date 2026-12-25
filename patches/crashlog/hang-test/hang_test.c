// SPDX-License-Identifier: GPL-2.0
/* Подвесить телефон нарочно, чтобы проверить сторожа. insmod hang_test.ko cpus=0 | 1
 * 0: все ядра с закрытыми прерываниями, помочь может только аппаратный сторож
 * 1: одно ядро с закрытыми прерываниями, его должен заметить соседний (hardlockup)
 */
#include <linux/module.h>
#include <linux/smp.h>

static int cpus;
module_param(cpus, int, 0);

static void hang(void *unused)
{
	local_irq_disable();
	for (;;)
		cpu_relax();
}

static int __init hang_init(void)
{
	pr_emerg("hang_test: cpus=%d\n", cpus);
	if (!cpus)
		smp_call_function(hang, NULL, 0);
	hang(NULL);
	return 0;
}
module_init(hang_init);
MODULE_DESCRIPTION("Hang the phone to test the watchdog");
MODULE_LICENSE("GPL");
