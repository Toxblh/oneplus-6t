#!/bin/bash
# test-who.sh секунд команда...: запускает проигрыватель и показывает, кто открыл узлы venus и сколько ест ЦП
s=$1; shift; "$@" >/dev/null 2>&1 & p=$!; sleep "$s"
sudo ls -l /proc/[0-9]*/fd 2>/dev/null | awk '/^\/proc/{d=$0} /\/dev\/video1[23]/{split(d,a,"/"); print a[3], $NF}' | sort -u |
 while read q n; do echo "$n: $(cat /proc/$q/comm) ($q)"; done
ps -eo pcpu,comm --sort=-pcpu | sed -n 2,5p; kill $p; wait 2>/dev/null
