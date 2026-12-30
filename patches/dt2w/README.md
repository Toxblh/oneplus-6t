# Double-tap-to-wake (DT2W) — OnePlus 6T, mainline 7.1, phosh 0.59

Userspace only, no new kernel and no reboot. State on 2026-12-30: `dt2w.service` is installed and running; the gestures and the
covered-sensor check were tried on a fake touchscreen only. The part for a sleeping phone (`../kernel/0063`) is not installed.

## How it works

- Mainline `rmi_i2c`/`rmi_core` has no open/close, no inhibit handling and no
  drm panel follower. When phosh blanks the panel (DSI `dpms=Off`, `bl_power=4`),
  the touch controller keeps scanning. Its regulators are not shared with the
  panel: `ldo28` (vdd) and `ts_1p8_supply` (vio) each have one consumer,
  `12-0020`, and stay enabled. `input4/inhibited=0`.
- phoc (`seat.c: handle_touch_down`) drops touches while the output is disabled,
  so with the screen off a tap does not reach apps and does not wake the screen.
- phoc (`seat.c: on_keyboard_activity`) wakes the screen on any key from a device
  whose keys are wakeup keys. gmobile hwdb sets `GM_WAKEUP_KEY_DEFAULT` to 1 by
  default, so `KEY_WAKEUP` from a new uinput device unblanks phosh.
- `dt2w.py` reads the touchscreen evdev node directly, below phoc. It detects
  two short taps close together and, only while `/sys/class/drm/card0-DSI-1/dpms`
  reads `Off`, sends `KEY_WAKEUP` through uinput (a device named `dt2w`). That
  device has only `KEY_WAKEUP`, so udev tags it `ID_INPUT_KEY`, not
  `ID_INPUT_KEYBOARD`, the same as the power key. The OSK is not affected.

Detector defaults, which can be changed with env variables in the unit:
`DT2W_TAP_MS=250` (longest a single tap can last), `DT2W_GAP_MS=300` (longest
pause between the taps), `DT2W_SLOP_PX=40` (how far a finger can move during one
tap), `DT2W_DIST_PX=120` (how far apart the two taps can be). Touch coordinates
are in panel pixels, 0..1079 by 0..2339. A tap with two fingers or a swipe resets
the detector.

## Install

    sudo install -m755 dt2w.py /usr/local/bin/dt2w
    sudo install -m644 dt2w.service /etc/systemd/system/
    sudo systemctl daemon-reload && sudo systemctl enable --now dt2w
    dt2w --selftest                     # detector check, no hardware needed

## Check

1. `journalctl -fu dt2w` shows `watching /dev/input/event4`.
2. Lock the phone with the power button and wait until the screen goes dark.
3. Tap twice. The log shows `double tap -> KEY_WAKEUP` and the lock screen comes up.
4. If the screen does not come on, but `grep rmi4_i2c /proc/interrupts` goes up
   when you touch the dark screen, the touch side works and the problem is the
   wake. Look at `G_MESSAGES_DEBUG=all` from phoc: it logs "Keycode 143 pressed.
   is_wakeup=1".

## Датчик приближения врёт «закрыто» (24.12.2026)

SLPI сам выбирает порог, и он бывает 23, а открытый датчик на свету даёт 90-95: «закрыто» весь день, двойной тап отбрасывался (42 раза за утро, ни одного
срабатывания). Ладонь даёт 255. Теперь `see.near()` верит флагу только при отражении от 128. Этим же пользуется `motiond`.
`iio-sensor-proxy` (экран во время звонка) с 24.12 проверяет тот же порог: `../libssc/0002` и `../iio-sensor-proxy/proximity.conf`; звонком не проверено.

## Жесты на погашенном экране (23.12.2026)

| Рисунок | По умолчанию |
|---|---|
| V | фонарик (белый светодиод, 40 %; ещё раз V: выключить) |
| два пальца вниз | музыка: пуск / пауза |
| < и > | предыдущая и следующая песня |
| O | распознаётся, действия нет: `O=wake` зажжёт экран |

Настройка: `DT2W_GESTURES="V=torch II=play <=prev >=next"` в unit, пусто = выключить. Рисунок от 250 точек, до 2 с, одним движением.
При закрытом датчике приближения не работают. Работают, пока телефон не спит.
Камеру по O не сделали; с 26.12 её открывает двойное нажатие питания (`../ux/phosh`).
Кнопки плеера идут с отдельного устройства `dt2w media`; `70-dt2w.rules` не даёт им зажигать экран.

Проверено на телефоне: поддельный тачскрин через uinput, все пять рисунков узнаны, с закрытым датчиком ни одного; рукой не проверено.

    sudo install -m644 70-dt2w.rules /etc/udev/rules.d/; sudo udevadm control --reload; sudo systemctl restart dt2w

Откат: `sudo install -m755 ~/agent-display/backup/dt2w /usr/local/bin/dt2w; sudo systemctl restart dt2w`.

## Battery

Nothing new is drawn. The controller already runs at full scan rate while the
screen is off, with or without dt2w. The daemon sleeps in `read()` and only gets
events while a finger is on the glass. The controller itself costs an estimated 10–20 mW, roughly 1.5–3 %
of the battery a day. A firmware gesture mode would bring that below 1 mW (see
below).

A double tap with the proximity sensor covered is ignored (since 23.12.2026). The sensor is on
only for this question, about 50 ms, and no answer within `DT2W_PROX_MS=300` counts as "not covered".
It needs `/usr/local/lib/motiond/see.py`; see `../pocket/`, which also covers every other way to wake.

## Background: firmware gesture mode of the vendor driver

Downstream OnePlus (`drivers/input/touchscreen/synaptics_driver_s3320.c`,
LineageOS android_kernel_oneplus_sdm845) does this when the framebuffer blanks:
- page 0, `F12_2D_CTRL20 = F12 ctrl base + 0x06` (S3706): read 3 bytes and set
  `byte[2] |= 0x02` ("report wakeup gestures only"). Clear the bit to leave the mode.
- F01 CTRL00 (device control): `0x80` (nosleep/doze) in gesture mode, `0x01`
  (sleep) when gestures are off.
- IRQ with `F12` (int bit 0x04): read the gesture type at page 0, addr `0x000A`:
  `0x03` = native double tap, `0x10` = single tap.
  On fajita (`project_version 0x03`) they turn on single-tap reports instead:
  page 4 regs `0x22=0x01, 0x23=0x1e, 0x24=0x1e, 0x25=0x32`, then F54 command
  `0x04` (force update). They detect the double tap in the driver from two
  single taps less than 600 ms apart and within 100×120 units, with the
  coordinates from F51 data base (page 4). It reports `KEY_WAKEUP`.
- `enable_irq_wake()` and the regulators stay on in system suspend. Henry Hiles'
  `rmi4-i2c-wake-power.patch` (nixos, clients/quadphone/fingerprint) only does
  this second part: it skips `regulator_bulk_disable` in `rmi_i2c_suspend` when
  `device_may_wakeup()`.

Using it whenever the screen is dark would need a drm_panel_follower in rmi_i2c,
like i2c-hid has, or an inhibit from phoc: mainline rmi4 has nothing that tells it
the screen went off. `../kernel/0063` uses it only in system suspend, see below.

## Во сне: `../kernel/0063`, не установлен

Сейчас спящий телефон будит любое касание. Патч должен оставить только двойное, но на нашем сенсоре это ещё не подтверждено. Опыты 23.12.2026:

`dt2w.py` во сне заморожен, а сенсор оставлен источником пробуждения и будит телефон от любого касания.
`../kernel/0063-Input-rmi4-f12-wake-on-double-tap.patch` включает на время сна жест самого S3706: F12 control 20 (0x19), байт 2, бит 1;
тип жеста в data 4 (0x0A), двойной тап = 0x03. Так же делает `synaptics_driver_s3320.c` OnePlus.
Модули собраны на телефоне в `~/rmi4-gesture` и загружались вручную, после перезагрузки остаются прежние.

Первая проверка во сне (23.12, 05:47): жест не распознан, при засыпании пришли обычные касания с типом 0x00. Бит в control 20 сенсор принимает.

Вторая проверка (23.12, 05:55, без сна, чтение регистров рядом с драйвером): с одним битом control 20
касаний не видно. После включения `tp_single_tap_en` (страница 4, 0x22 = 1) сенсор сообщает
**одиночные** касания (тип 0x10) с координатами; двойного 0x03 не видели ни разу. Поэтому драйвер
складывает два одиночных сам, с порогами OnePlus: 600 мс, 100 x 120 точек. Нужна ли ещё запись 0x80
в F01 control 0, не установлено. Нынешний 0063 уже складывает касания сам; во сне он не проверен.
