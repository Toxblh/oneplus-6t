#!/bin/sh
# install.sh [undo]
set -eu
D=/usr/lib64/tuner/plugins
if [ "${1:-}" = undo ]; then
	sudo rm -f $D/op6t_sensors.py $D/op6t_sensors.plugin
	exit
fi
cd "$(dirname "$0")"
python3 op6t_sensors.py --selftest
sudo install -m644 op6t_sensors.py op6t_sensors.plugin $D/
