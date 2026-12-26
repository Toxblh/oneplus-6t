H=$HOME_REAL/ux-gestures/harness
exec 8<>touch 9<>app
t(){ echo "--- $*"; echo "$*" >&8; sleep 1.2; }
a(){ echo "--- app: $*"; echo "$*" >&9; sleep 1.2; }
python3 $H/mock.py &
sleep 1; python3 $H/app.py <&9 &
sleep 4
back="swipe 3 400 120 405 120"
t tap 8 300                    # button at the edge still works
t swipe 3 400 30 402 60        # too short: click canceled or not, no key
a dialog; t $back
a popover; t $back
a popover; t swipe 428 600 300 600 120
/usr/bin/phosh-osk-stevia >/dev/null 2>&1 & sleep 4
a entry; sleep 1; grim -s 0.5 osk.png; t $back; grim -s 0.5 osk2.png
echo "swipe 3 400 200 405 1500" >&8; sleep 0.3; grim -s 0.6 early.png; sleep .6; grim -s 0.6 armed.png; sleep 2
t $back
t $back
echo DONE
