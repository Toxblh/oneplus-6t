H=$HOME_REAL/ux-gestures/harness
exec 8<>touch 9<>app
t(){ echo "--- $*"; echo "$*" >&8; sleep 2; }
a(){ echo "--- app: $*"; echo "$*" >&9; sleep 1.2; }
python3 $H/mock.py &
back="swipe 3 400 120 405 120"
python3 $H/app.py <&9 & sleep 3
/usr/bin/phosh-osk-stevia >/dev/null 2>&1 & sleep 4
gdbus call --session -d sm.puri.OSK0 -o /sm/puri/OSK0 -m sm.puri.OSK0.SetVisible true; sleep 1.5
grim -s 0.5 osk.png; echo "OSK $(gdbus introspect --session -d sm.puri.OSK0 -o /sm/puri/OSK0 -p | grep Visible)"
t swipe 3 800 200 800 120      # on the OSK itself: nothing
t $back
echo "OSK $(gdbus introspect --session -d sm.puri.OSK0 -o /sm/puri/OSK0 -p | grep Visible)"
t $back
mkdir w; for p in a:b b:c c:a; do echo "<title>${p%:*}</title><body style='margin:0;overflow-y:scroll'><a href=/${p#*:}.html style='display:block;font-size:200px;height:1500px'>${p%:*}</a><script>addEventListener('pageshow',()=>fetch('/SHOW-${p%:*}'));for(const e of ['touchcancel','touchend','keydown'])addEventListener(e,x=>fetch('/EV-'+e+(x.key||'')))</script>" > w/${p%:*}.html; done
python3 -m http.server -d w 18999 2>&1 | grep --line-buffered -o "/SHOW-.\|/EV-[A-Za-z]*" &
sleep 1
chromium --user-data-dir=$D/cr --no-first-run --ozone-platform=wayland --disable-gpu --app=http://127.0.0.1:18999/a.html >/dev/null 2>&1 &
sleep 14; grim -s 0.5 cr.png
t tap 200 400
t tap 200 400
t swipe 3 400 30 402 60
t $back
t swipe 428 400 300 405 120
echo DONE
