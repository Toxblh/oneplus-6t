#!/bin/sh
set -eu
valac --library gnss --pkg tuner-1 -X -fPIC -X -shared -X -w -o libgnss.so plugin.vala
