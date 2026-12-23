# real suspend path, RTC safety alarm; logs what woke the phone
T=/sys/kernel/tracing; sleep 3
echo 'p:slp/irqwake pm_system_irq_wakeup irq=%x0:u32' >> $T/kprobe_events
I=$T/instances/slp; mkdir -p $I; echo mono > $I/trace_clock
for e in slp power/suspend_resume power/wakeup_source_activate; do echo 1 > $I/events/$e/enable; done
A=/sys/class/rtc/rtc0/wakealarm; echo 0 > $A; echo +${1:-150} > $A
date +"suspend %T"; b=$(cat /sys/power/suspend_stats/success)
systemctl suspend; for i in $(seq 1 60); do [ "$(cat /sys/power/suspend_stats/success)" != "$b" ] && break; sleep 0.5; done
date +"awake %T"; echo "success $b -> $(cat /sys/power/suspend_stats/success), alarm left: $(cat $A)"
for i in 1 2 3 4 5 6 7 8; do date +"%T $(mmcli -m any --voice-list-calls | tr -s ' ' | tail -1)"; sleep 1; done
echo 0 > $I/tracing_on; grep -E "irqwake|wakeup_source|machine_suspend" $I/trace | cut -c1-130 | tail -8
for e in slp power; do echo 0 > $I/events/$e/enable; done; rmdir $I; echo > $T/kprobe_events
