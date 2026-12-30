# OnePlus 6T (fajita): подэкранный сканер отпечатка (Goodix gfp9508) на ALT Mobile

Userspace-часть. Ядро (QSEECOM TEE + goodix_fp_spi + touch_area + DTS) — в
`../kernel/` (0005–0057, 0060, 0068), здесь не трогается.

Состояние на 30.12.2026: работает; phosh `op6t16`, libfprint2 `op6t2`, `qseecomtee` с `0068`. Круг светится с той же яркостью, что и часы на погашенном экране.

Стек — как у Henry Hiles (его рецепт для NixOS fajita), без Android-userspace:

```
fprintd ── libfprint (драйвер goodixqsee) ── /dev/tee0 ──► QSEE: gfp9508 (TA), keymaster64 (Gatekeeper)
                     │                        /dev/teepriv0 ◄── qseecom-supplicant (FS / GPFS / RPMB / time)
                     ├── /dev/goodix_fp (питание, reset)
                     └── тачскрин (палец на зоне сенсора)
fp-spot (overlay) ◄── D-Bus finger-needed / finger-present ── зелёный круг 0x00FF00 + полная яркость
phosh lockscreen ──► fprintd Claim/VerifyStart (D-Bus, не PAM) ──► unlock
```

## Откуда что

| Здесь | Источник |
| --- | --- |
| `goodix-fp-firmware.sh` | извлечение TA и `g_default_fake_params` — по `goodix-fp-firmware` из [Henry-Hiles/nixos clients/quadphone/fingerprint](https://git.federated.nexus/Henry-Hiles/nixos/src/branch/main/clients/quadphone/fingerprint) |
| `qseecom-supplicant/` | unit + udev-правило; сам бинарь — [Henry-Hiles/qseecom-supplicant](https://git.federated.nexus/Henry-Hiles/qseecom-supplicant) @ `cba9bc8` (GPL-2.0), `make` |
| `libfprint/0001–0003` | [Henry-Hiles/libfprint `goodixqsee`](https://gitlab.freedesktop.org/Henry-Hiles/libfprint/-/tree/goodixqsee) @ `f6055316` — ровно поверх v1.94.100, т.е. ALT-версии |
| `libfprint/0004`, `0005` | наши: версия прошивки сенсора в журнале fprintd; буфер 4 МБ берётся один раз |
| `libfprint/libfprint2.spec` | ALT `libfprint2-1.94.100-alt1` + патчи, release `alt1.op6t2` |
| `overlay/fp-spot` | наш; raw Wayland layer-shell по мотивам [andmike1968 overlay/circle_overlay.py](https://github.com/andmike1968/fajita-fingerprint), логика показа — как `Fingerprint.qml` в [quadshell](https://git.federated.nexus/Henry-Hiles/quadshell) |
| `phosh/phosh-0.59-lockscreen-fingerprint.patch` | наш (у andmike в репо только PAM-воркер, самого патча phosh нет; upstream phosh 0.59 отпечаток не умеет) |
| `phosh/phosh-0.59-fingerprint-rest.patch`, `-sleep.patch` | наши: сканер отпускается в темноте и перед сном |
| `phosh/phosh.spec` | ALT `phosh-0.59.0-alt1` + патч, release `alt1.op6t2` |
| `pam/` | `pam-try.c` (проверка, что PAM не виснет) и необязательный пример для sudo/polkit |
| `gfharness` | [wrobelda/goodix-fp-spi-linux](https://github.com/wrobelda/goodix-fp-spi-linux) @ `4663eb9` `harness/`, только для проверки TEE |

Ключевые находки (issue #3 у wrobelda, andmike1968 / Henry Hiles): свет только
чистый зелёный `0x00FF00` (иначе anti-spoof → ошибка 1140), enroll и verify под
одним светом; `(1000,12)` после совпадения; TA грузится на open и выгружается на
close (зависает после ~11 init); enroll требует HAT от Gatekeeper в keymaster64 —
всё это уже внутри драйвера goodixqsee.

**Проприетарные файлы (gfp9508.*, fake_params) в git не кладутся** — только скрипт.
Они живут в `/var/lib/goodix-fp/` (0700 root), в `/lib/firmware/` — симлинки.

## Установка (как делалось 22.12.2026; phosh теперь собирается из `../ux/phosh`)

Сборка на телефоне: `~/rpmbuild-fp` (не `~/RPM` — там ядро), `nice -n 19`, phosh с `--define '__nprocs 3'`
(с полным -j телефон вместе со сборкой ядра ушёл в load 70 и завис).

```sh
# 1. blobs (монтирует modem_X vfat ro и vendor_X ext4 ro,noload)
sudo install -m755 goodix-fp-firmware.sh /usr/local/sbin/goodix-fp-firmware
sudo goodix-fp-firmware

# 2. supplicant + gfharness (сборка на телефоне: make / gcc -O2)
sudo install -m755 qseecom-supplicant gfharness /usr/local/bin/
sudo install -m644 qseecom-supplicant/qseecom-supplicant.service /etc/systemd/system/
sudo install -m644 qseecom-supplicant/60-qseecom-supplicant.rules /etc/udev/rules.d/
sudo install -Dm644 qseecom-supplicant/fprintd-goodixqsee.conf /etc/systemd/system/fprintd.service.d/goodixqsee.conf
sudo systemctl daemon-reload; sudo udevadm control --reload
#    supplicant не enabled: его стартует udev при появлении /dev/teepriv*

# 3. libfprint (rpmbuild на телефоне, topdir ~/rpmbuild-fp)
sudo rpm -Uvh ~/rpmbuild-fp/RPMS/aarch64/libfprint2-1.94.100-alt1.op6t2.aarch64.rpm

# 4. overlay
sudo install -m755 overlay/fp-spot /usr/local/bin/
sudo install -m644 overlay/fp-spot.service /etc/systemd/user/
sudo systemctl --global enable fp-spot.service; systemctl --user start fp-spot
systemd-run --user --wait --pipe -E WAYLAND_DISPLAY=wayland-0 fp-spot --test 8
                          # круг 4 с, затем 4 с как при касании (яркость + затемнение); печатает ok

# 5. phosh — ТОЛЬКО по команде: перезапуск phosh убивает сессию
cd ~/rpmbuild-fp/RPMS && sudo rpm -Uvh aarch64/{phosh,libphosh,phosh-devel}-0.59.0-alt1.op6t2.aarch64.rpm \
    noarch/phosh-data-0.59.0-alt1.op6t2.noarch.rpm     # rpm --test: OK
sudo systemctl restart phosh
```

Откат: `sudo apt-get install --reinstall libfprint2 phosh libphosh phosh-data phosh-devel` (Sisyphus
alt1), `sudo rm /etc/udev/rules.d/60-qseecom-supplicant.rules
/etc/systemd/system/fprintd.service.d/goodixqsee.conf`, `sudo systemctl --global disable fp-spot`.

## После загрузки ядра с CONFIG_TEE_QSEECOM

```sh
ls -l /dev/tee* /dev/goodix_fp                 # tee0, teepriv0, goodix_fp
cat /sys/class/misc/goodix_fp/device/firmware_name   # gfp9508
cat /sys/class/misc/goodix_fp/device/touch_area      # 431 1953 200 200
systemctl status qseecom-supplicant            # active (стартовал от udev)
journalctl -b -u qseecom-supplicant
sudo gfharness keymaster64                     # impl_id=5, "session opened"
sudo gfharness gfp9508                         # грузит TA; без --invoke ничего не шлёт
fprintd-enroll -f right-thumb                  # круг зелёный, ~24 касаний
journalctl -b -u fprintd | grep -E 'goodixqsee|firmware'   # "sensor firmware 02.01.02.00033"
fprintd-verify
# затем: заблокировать экран (после установки phosh op6t1), коснуться круга
```

Если enroll/verify не идёт: `sudo systemctl edit fprintd` → `Environment=G_MESSAGES_DEBUG=all`,
`journalctl -u fprintd -f`. Нет 4 MiB подряд для algo init → drop-in уже делает
`compact_memory` при старте fprintd; вручную: `echo 1 | sudo tee /proc/sys/vm/compact_memory`.
Шаблоны TA: `/var/lib/goodix-fp/data/vendor_de/0/fpdata/`, fprintd: `/var/lib/fprint/`.

## Как устроена разблокировка в phosh

- PIN не тронут: `auth.c` и `/etc/pam.d/phosh` без изменений.
- Lockscreen при создании асинхронно: system bus → `Manager.GetDefaultDevice` →
  `Device.Claim("")` → `VerifyStart("any")`. Нет fprintd / сенсора / пальцев /
  любая ошибка D-Bus → тихо, только PIN.
- Verify идёт, только когда на экране часы (страница info), нет звонка и
  `require-unlock`. На странице PIN-клавиатуры и при звонке — `VerifyStop`: круг
  иначе лежал бы на кнопках клавиатуры/звонка (сенсор у нижнего края, y≈2053).
- `verify-match` → unlock; `verify-no-match` → повтор, до 5 за блокировку, потом только PIN.
- `finger-present` на погасшем экране: экран зажигает `pocketd` (`../pocket/`), сначала спросив датчик приближения, иначе ладонь мигает экраном.
- При уничтожении lockscreen → `VerifyStop` + `Release` (TA выгружается).

## PAM

`pam_fprintd` в стек `phosh` **не** добавлен специально: phosh вызывает PAM уже
после ввода PIN, и pam_fprintd задержал бы каждый ввод PIN на `timeout`.
Проверено `pam/pam-try.c`: сервис с `pam_fprintd.so max-tries=1 timeout=10`
без сенсора отвечает за 0.32 с (из ssh — мгновенно, pam_fprintd пропускает
remote-сессии). Пример для sudo/polkit — `pam/fp-sudo-polkit.pam`, не установлен.

## Риски

- TA и сенсор под питанием, пока экран заблокирован и горит. Через 20 с темноты phosh отпускает сканер
  (`phosh/phosh-0.59-fingerprint-rest.patch`): иначе чип не спит целиком, 57 мА вместо 12. После включения экрана
  сканер берётся снова, на это уходит до секунды или двух.
- `fp-spot` берёт касания в квадрате вокруг круга, пока он виден; виден он только
  пока fprintd ждёт палец.
- Яркость на время касания ставится в max через logind (вся панель), а остальной экран на столько же
  затемняется чёрным слоем под кругом, как на Android: видимо ярче становится только круг. Точность
  подбора: `FP_GAMMA` в unit (2.2; меньше значение = темнее фон). Автояркость phosh может перебить.
- Позиция круга `531 2053 r100` (DT 431,1953 200×200) — `FP_SPOT` в unit для подстройки.
- Только портретная ориентация.
- Драйвер goodixqsee и supplicant проверены авторами на одном-двух телефонах.

## Состояние на 2026-12-22 19:00

- Enroll правого большого: 20/20. Verify: чужие пальцы отвергнуты 7/7; свой узнан 4/5 в серии с новым кругом.
- `fp-spot`: ждёт палец — тёмный круг с символом отпечатка; палец на сенсоре — зелёный круг, экран вокруг затемнён.
- Строку статуса на экране блокировки phosh держит выше любого чужого overlay, поэтому на время касания
  её прячет сам phosh (`phosh_shell_set_top_panel_hidden`, op6t2).
- Экран запускает `phrog.service` (greetd), а `phosh.service` выключен: перезапуск — `systemctl restart phrog`
  (сессия закроется, вход по PIN). `restart phosh` не использовать.
- Откат: `~/phosh-rollback/rollback.sh` на телефоне (штатные RPM лежат рядом).
- Мерцание при касании: кадр и подсветка доходят до панели не одновременно (на видео — провал на 1 кадр),
  поэтому затемнение и яркость идут навстречу плавно, 0,18 с вверх и 0,25 с вниз (`UP`, `DOWN` в `fp-spot`).
  Лёгкий перелив остаётся, пользователя устраивает. Полный ноль — только не менять подсветку; хватит ли её
  сенсору без максимума, не проверено.
- После `verify-match` круг убирается сразу, после отказа остаётся до следующей попытки.

## Отпечаток предлагался не всегда (24.12.2026)

При каждой блокировке драйвер просил у ядра 4 МБ одним куском. `fprintd` живёт долго, поэтому `compact_memory` из `ExecStartPre` срабатывал один раз,
и через несколько часов такого куска не находилось: `page allocation failure: order:10` в журнале ядра, четыре раза за утро, экран блокировки без отпечатка.
`libfprint/0005` берёт буфер один раз на всю жизнь службы.

Старый опыт с модулем `qseecomtee`, берущим буфер из CMA через `dma_alloc_pages`, кончился перезапуском на втором `fprintd-verify`; причина тогда не доказана.
Похоже на то, что нашлось 30.12, см. ниже.

## Зависания на экране блокировки (30.12.2026)

За день телефон завис не меньше пяти раз, каждый раз в первые секунды после загрузки `gfp9508`. Штатный `qseecomtee` на каждый вызов приложения берёт у CMA 4–9 МБ
одним куском и возвращает, около 15 раз на одну разблокировку. [`kernel/0068`](../kernel/0068-tee-qseecom-keep-one-staging-buffer.patch) держит один буфер 12 МБ.

| Модуль | Кругов «разблокировать, погасить, открыть камеру» | Зависаний |
|---|---|---|
| прежний | около 6 | 2 |
| с 0068 | 88, и ещё 18 загрузок приложения в руках владельца | 0 |

**Похоже, исправлено, но не доказано:** к прежнему модулю в тех же условиях не возвращались, и что именно останавливает ядра процессора, неизвестно.
Подробности и запись с места: [crashlog](../crashlog/README.md#30122026-зависания-на-экране-блокировки).

Установка (модуль собирается под своё ядро): `qseecomtee.ko` → `/lib/modules/$(uname -r)/updates/`, `sudo depmod`, перезагрузка.
Проверить: `cat /sys/module/qseecomtee/taint` печатает `O`. Откат: удалить файл, `sudo depmod`, перезагрузка.
Если зависания вернутся: `sudo systemctl mask --now fprintd`, вход останется по PIN.
