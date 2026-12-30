# Мелочи из аудита OnePlus 6T (fajita)

Ядро 7.1.0-qualcomm-sdm845-alt1.rc1. Патчей ядра и DT здесь нет: ни для одного
пункта они не понадобились, см. ниже.

## 1. CPU boost (2803.2 МГц на big-ядрах): оставить ВЫКЛЮЧЕННЫМ

LMh работает аппаратно: `qcom-lmh` привязан к `17d70800.lmh`/`17d78800.lmh`,
прерывания `lmh-irq`/`dcvsh-irq-{0,4}` срабатывали. Пороги в DT: arm 65 °C,
low 94.5 °C, high 95 °C. У CPU-зон нет cooling-maps (upstream их убрал в пользу
LMh), есть passive 90/95 и critical 110 °C. 2803200 в `qcom-cpufreq-hw` — это
turbo-строка LUT (`CPUFREQ_BOOST_FREQ`), под kbuild на 4 ядрах её всё равно
не дают: после включения `time_in_state` для 2803200 остался 0.

22.12 в 14:41:49 boost включили вживую (`echo 1 > …/cpufreq/boost`). Журнал
обрывается в 14:41:53, через 10 с упала температура (работа встала), load
дошёл до 72, `free`/`pgrep` зависали в D-state, Wi-Fi пропал, понадобился
жёсткий сброс. ADSP к тому моменту уже сыпал `APR: service is not registered`
(с 14:40, от работы над звуком), так что виновника точно не назвать, но по
времени зависание совпало с boost. Выигрыш — +6 % только на 1–2 ядрах.
Поэтому tmpfiles-правило удалено с телефона и сюда не кладётся.
Проверять заново можно только на спокойном телефоне, с `taskset` на одно ядро.

## 2. MAC Wi-Fi / Bluetooth

Почему MAC каждый раз новый: `bootmac` (пакет bootmac) ставит стабильный
`02:00:00:00:00:03` (sha256 от machine-id), но потом NetworkManager по
`/usr/lib/NetworkManager/conf.d/qcom_disable_rand_mac.conf` (пакет
startup-config-qualcomm) с `wifi.cloned-mac-address=permanent` возвращает
«permanent»-адрес. У ath10k_snoc это как раз случайный адрес из
`invalid MAC address; choosing random`. Отсюда новый IP при каждой загрузке
(.143 → .132 → .130 → .230).

Заводской MAC лежит в разделе `persist` (ext4, `/dev/disk/by-partlabel/persist`),
в файле `wlan_mac.bin`: `Intf0MacAddress=64A2F9AE5049`, OUI 64:A2:F9 — OnePlus.
Его на Android пишет cnss-daemon из NV. У файла mtime 2026-12-22 10:58 UTC,
это раньше всех сегодняшних загрузок Linux.

Варианты:
- (а) `local-mac-address` в узле `&wifi`: `ath10k_core` его читает через
  `device_get_mac_address()`. Но адрес свой у каждого аппарата, в общий DT
  ALT-ядра его не вписать. U-Boot мог бы подставлять его из env, но
  постоянного env на телефоне нет.
- (б) **выбран:** userspace, до NetworkManager.
  - `systemd/network/10-op6t-wlan-mac.link` → `/etc/systemd/network/`: udev
    ставит MAC при появлении wlan0, пока интерфейс ещё опущен. NM ждёт,
    пока udev обработает устройство, так что гонки нет.
  - `NetworkManager/conf.d/90-op6t-wlan-mac.conf` → `/etc/NetworkManager/conf.d/`:
    `[connection] wifi.cloned-mac-address=preserve`. Этот же ключ из /etc
    перекрывает /usr/lib; `NetworkManager --print-config` это подтверждает.
  - `udev/rules.d/59-op6t-read-only.rules` → `/etc/udev/rules.d/`: калибровка (`persist`), загрузчики и прошивки безопасности только для чтения.
    Запись в них случайной командой теперь невозможна; снять на время: `blockdev --setrw`. Разделы модема, `boot_*` и `misc` открыты: в них пишут.
  - `udev/rules.d/90-bootmac-wifi.rules` → `/dev/null` в `/etc/udev/rules.d/`:
    bootmac больше не трогает Wi-Fi, Bluetooth за ним остаётся.

  Перегенерировать .link на другом аппарате:
  ```sh
  m=$(mktemp -d); sudo mount -o ro,noload /dev/disk/by-partlabel/persist $m
  sudo sed -n 's/^Intf0MacAddress=\(..\)\(..\)\(..\)\(..\)\(..\)\(..\)/\1:\2:\3:\4:\5:\6/p' $m/wlan_mac.bin
  sudo umount $m
  ```

Bluetooth: hci0 = `02:00:00:00:00:04` (bootmac, от machine-id). Адрес одинаковый
во всех загрузках в журнале; сменится только при переустановке системы.
Заводского BD-адреса в persist нет (`persist/bluetooth/` пуст): на Android он
в NV модема (item 447), прочитать его нечем. У DT `local-bd-address` та же
проблема, что у (а). Оставлено как есть.

**Установлено 22.12, работает:** wlan0 поднимается с заводским MAC,
адрес по DHCP больше не меняется при каждой загрузке. Откат: удалить три
файла из /etc.

## 3. ath10k `failed to install key … -110`

За всю историю журнала ошибка одна (13:42:09), и это не rekey: так было при
роуминге между двумя точками. mac80211 удаляет ключи старого AP
(DISABLE_KEY) ещё при поднятом vdev, ath10k 3 с ждёт HTT security indication
(`install_key_done`), прошивка её не прислала → `-ETIMEDOUT`. Последствия:
роуминг на 3 с дольше и строчка в логе. Данные не теряются.

- `nohwcrypt` / `cryptmode=1` не подходят: прошивке нужен raw mode
  (`ATH10K_FW_FEATURE_RAW_MODE_SUPPORT`), у WLAN.HL.2.0.c8-00050 его нет
  (features: wowlan, mgmt-tx-by-reference, non-bmi). ath10k просто не
  поднимется: «cryptmode > 0 requires raw mode support from firmware».
- `qcom,snoc-host-cap-8bit-quirk` уже есть в DT. `skip_otp` к snoc/wcn3990
  отношения не имеет.
- Патч «не ждать на DISABLE_KEY при `!arvif->is_up`» не годится: по
  `ieee80211_set_disassoc()` ключи удаляются до `BSS_CHANGED_ASSOC`, vdev в
  этот момент ещё поднят.

**С 25.12 исправлено:** `../wifi/0002`, ошибка больше не появляется.

Прежняя рекомендация: не трогать. Если роуминг станет заметной проблемой — снять
`ATH10K_DBG_MAC|HTT` (`debug_mask=0x…`) на повторе и только потом писать
патч, например укоротить ожидание для DISABLE_KEY.

## 4. ramoops `uncorrectable error in header`

DT совпадает с downstream (`sdm845_enchilada_soc.dtsi`, OnePlusOSS
SDM845_P_9.0): 0xac300000, 4 МиБ, record/console/ftrace 256 КиБ,
pmsg 2 МиБ. Отличия только в `ecc-size` (downstream 0, mainline 16; 16 лучше)
и в OEM-поле `devinfo-size`. Девять ошибок соответствуют девяти зонам
(6 dump + console + ftrace + pmsg): в регионе мусор.

Причина не в DT: `/sys/kernel/reboot/mode` = `cold`, `reboot` идёт через PSCI
SYSTEM_RESET, это холодный сброс PMIC, и DRAM не сохраняется. Даже после
чистой перезагрузки `/sys/fs/pstore` пуст. PSCI 1.1, так что должен работать
SYSTEM_RESET2 (warm). DT-патч не нужен. Проверка (только руками, при плановой
перезагрузке):

```sh
echo warm | sudo tee /sys/kernel/reboot/mode && sudo reboot
# после загрузки: ls /sys/fs/pstore  → console-ramoops-0
```

**С 26.12 решено:** `reboot` идёт тёплым сбросом, журнал переживает его
(`../quiet-boot`, `../crashlog`).

Запись от 22.12: если сработает — закрепить через `reboot=warm` в append extlinux или tmpfiles
`w /sys/kernel/reboot/mode - - - - warm`. Не установлено: не проверено,
как ABL OnePlus поведёт себя при warm reset.

## 5. a630_sqe.fw в initrd: только подготовлено, initrd НЕ пересобран

`DRM_MSM=y`, GPU пробуется в initrd, где прошивок нет вообще (0 файлов
firmware из 1790). Позже ядро загружает их с корня («loaded … from new
location»), GPU работает. Так что это только шум в логе.

Просто положить sqe/gmu в initrd опасно. zap (`qcom/sdm845/OnePlus/enchilada/a630_zap.mbn`)
есть только в `/lib/firmware/droid-juicer/…`, а `firmware_class.path` на этот
каталог выставляет `configure-firmware-path.service` уже после initrd. С
sqe+gmu, но без zap `a6xx_hw_init` получит ошибку загрузки zap. При `-ENODEV`
ядро ещё и пишет `SECVID_TRUST_CNTL`, а на защищённом SoC это XPU violation.
Поэтому нужно либо всё вместе, либо ничего:

1. `initrd/initrd.mk.append` дописать в конец `/etc/initrd.mk`. В
   `/etc/initrd.mk.d/*.mk` класть нельзя: каждый файл там собирается в
   отдельный образ.
2. в `append` обоих пунктов `/boot/extlinux/extlinux.conf` добавить
   `firmware_class.path=/lib/firmware/droid-juicer`: кроме этого пути ядро
   всё равно ищет в /lib/firmware.
3. `sudo cp -a /boot/initrd-$V.img{,.bak}; sudo make-initrd -k $V`, сравнить
   `zcat … | cpio -t` до и после: должны добавиться только 3 файла.

Отката в extlinux нет: оба пункта ссылаются на один и тот же initrd. Поэтому
сделано не было. /etc/initrd.mk возвращён в исходный вид. Initrd собирали в
12:38 (не я), он не тронут.

## 6. MBHC / «OnePlus 6T Headset Jack»

Убрать через DT нельзя: jack создаёт `sound/soc/qcom/sdm845.c`
(`snd_soc_card_jack_new_pins("Headset Jack")`) безусловно для любой карты, а
`wcd934x` включает MBHC через `set_jack`. Вред нулевой: все MBHC-прерывания
(`mbhc sw intr`, Elect Insert/Remove, Button, HPH OCP) = 0, kcontrol
`Headphone Jack` = off, и UCM таких устройств не показывает. Предупреждения
`missing qcom,mbhc-…` косметические. Оставлено. Убирать пришлось бы патчем
драйвера (флаг «нет jack» в машинном драйвере), это не стоит того. Разъём здесь
всё же есть, через USB-C: аналоговый переходник, см. `../usb-headset`.

## Wi-Fi: 5 ГГц теряет пакеты (2026-12-22, ядро op6t1)

На 5 ГГц (канал 52, домашний роутер) связь ~40 мин работала, потом почти все пакеты стали теряться, и после
перезагрузки тоже. На 2,4 ГГц того же роутера 150/150. `power_save` on/off не влияет. Ошибка ath10k
`failed to install key ... -110` есть при каждом роуминге и на старом ядре, сама по себе обрыв не объясняет.
**Причина найдена 25.12 и исправлена:** ширина 160 МГц, см. [`../wifi`](../wifi/README.md). Закрепление за 2,4 ГГц снято.
