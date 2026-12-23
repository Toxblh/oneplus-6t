#!/bin/bash
# probe.sh command...: runs it and shows which buffers the venus driver hands to the firmware (type, size, address)
T=/sys/kernel/tracing; I=$T/instances/venus
sudo sh -c "echo 'p:venusp/intbuf hfi_session_set_buffers type=+0(%x1):x32 size=+4(%x1):u32 addr=+12(%x1):x32' >> $T/kprobe_events
echo 'p:venusp/queue hfi_session_process_buf type=+0(%x1):x32 addr=+4(%x1):x32 flags=+24(%x1):x32 alloc=+32(%x1):u32 filled=+36(%x1):u32 idx=+48(%x1):u32' >> $T/kprobe_events
echo 'p:venusp/prop hfi_session_set_property prop=%x1:x32 a=+0(%x2):x32 b=+4(%x2):x32 c=+8(%x2):x32' >> $T/kprobe_events
mkdir -p $I; echo 1 > $I/events/venusp/enable; echo 1 > $I/tracing_on"
"$@"
sudo cat $I/trace | grep -v '^#' | sed -E 's/^ *//; s/ +\[[0-9]+\] [^ ]+ +/ /; s/\([^)]*\) //' > ${LOG:-/tmp/venus.trace}
sudo sh -c "echo 0 > $I/events/venusp/enable; rmdir $I; for e in intbuf queue prop; do echo -:venusp/\$e >> $T/kprobe_events; done"
