#!/bin/bash
# bash run.sh : nested headless phoc + GTK app + stevia, all isolated from the live session
export D=~/ux-gestures/nested; rm -rf $D; mkdir -p -m700 $D/run $D/home; cd $D
export XDG_RUNTIME_DIR=$D/run HOME_REAL=$HOME HOME=$D/home WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1
export GSETTINGS_BACKEND=memory GSETTINGS_SCHEMA_DIR=$HOME_REAL/ux-gestures/b/_build/data GSK_RENDERER=cairo LIBGL_ALWAYS_SOFTWARE=1
export G_MESSAGES_DEBUG=phoc-edge-gesture XDG_SESSION_ID= 
unset WAYLAND_DISPLAY DISPLAY DBUS_SESSION_BUS_ADDRESS
printf '[core]\nxwayland=false\n[output:HEADLESS-1]\nmode=1080x2340\nscale=2.5\n' > phoc.ini
mkfifo touch app
H=$HOME_REAL/ux-gestures/harness
exec timeout ${LIFE:-80} dbus-run-session -- $HOME_REAL/ux-gestures/b/_build/tests/touch-phoc phoc.ini wl-test touch "bash $H/$1" > log 2>&1
