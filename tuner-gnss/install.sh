#!/bin/sh
set -eu
sh build.sh
sudo install -d /usr/local/libexec/op6t-gnss
sudo install -m644 gnss.py diagnose.py assist_time.py op6t_gnss.py /usr/local/libexec/op6t-gnss/
sudo install -Dm755 op6t-gnss /usr/local/bin/op6t-gnss
sudo install -Dm644 gnss.py /usr/local/libexec/tuner-gnss.py
sudo install -m755 libgnss.so /usr/lib64/tuner/plugins/
sudo install -m644 gnss.plugin /usr/lib64/tuner/plugins/
