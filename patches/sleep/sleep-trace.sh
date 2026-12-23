#!/bin/sh
# trs.sh <seconds>: one suspend with tracing of whoever aborts it
T=/sys/kernel/tracing; I=$T/instances/slp; mkdir -p $I
echo 'p:slp/syswake pm_system_wakeup' >> $T/kprobe_events
echo 'p:slp/irqwake pm_system_irq_wakeup irq=%x0:u32' >> $T/kprobe_events
echo 'p:slp/s2enter s2idle_enter' >> $T/kprobe_events 2>/dev/null
echo 4096 > $I/buffer_size_kb; echo mono > $I/trace_clock
echo stacktrace > $I/events/slp/syswake/trigger
for e in slp power/suspend_resume power/wakeup_source_activate irq/irq_handler_entry qcom_glink; do echo 1 > $I/events/$e/enable; done
python3 "$(dirname "$0")/sleep-test.py" $1
echo 0 > $I/tracing_on; cat $I/trace > /tmp/slp.trace
for e in slp power irq qcom_glink; do echo 0 > $I/events/$e/enable; done
echo '!stacktrace' > $I/events/slp/syswake/trigger
rmdir $I; echo > $T/kprobe_events
