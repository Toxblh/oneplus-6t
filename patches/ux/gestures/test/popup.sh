H=$HOME_REAL/ux-gestures/harness
exec 8<>touch 9<>app
python3 $H/mock.py & python3 $H/app.py test.Nav wide <&9 & sleep 4
echo popover >&9; sleep 1.5; grim -s 0.4 pop.png
echo "swipe 8 ${Y:-850} 120 ${Y:-850} 120" >&8; sleep 1.5
echo DONE
