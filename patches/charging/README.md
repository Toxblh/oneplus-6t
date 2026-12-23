# Зарядка OnePlus 6T (fajita) на ALT 7.1.0-qualcomm-sdm845-alt1.rc1

## Как устроено сейчас (проверено на телефоне и в исходниках ALT-ядра)

Драйвер `drivers/power/supply/qcom_smbx.c` в ALT-ядре — не тот, что в torvalds
(у того FCC 1 А); это вариант из sdm845-mainline (серия «pmi8998 charger
improvements and smb5 support»):

| Что | Откуда | Значение |
| --- | --- | --- |
| ICL для DCP (вход USB) | `constant-charge-current-max-microamp` узла `battery` в `sdm845-oneplus-fajita.dts` | 1.8 А |
| ICL для SDP / CDP | константы в драйвере | 0.5 / 1.5 А |
| FCC (ток в батарею) | захардкожено в probe, `FAST_CHARGE_CURRENT_CFG` | 1.95 А (рег. 0x1061 = 0x4e) |
| Float voltage | `voltage-max-design-microvolt` | 4.4 В (0x1070 = 0x7a) |
| HVDCP (QC 2/3) | init-последовательность драйвера | выключено (HVDCP_EN = 0) |
| Входное напряжение PMIC | `USBIN_ADAPTER_ALLOW_CFG` (0x1360 = 0x08) | 5–9 В разрешено железом |
| HW JEITA | `JEITA_EN_CFG` (0x1090 = 0x1f) | включено, пороги не проверены |
| USB PD | `qcom,pmi8998-typec` + pdphy, TCPM | работает; sink-pdos = только 5 В / 3 А, op-sink 15 Вт |

`constant_charge_current_max = 1.8 А` у bq27411 — это просто то же DT-значение,
fuel gauge им ничего не ограничивает.

В стоковом ядре OnePlus (LineageOS `android_kernel_oneplus_sdm845`, `fajita.dtsi`)
без Dash: `qcom,usb-icl-ua = 1.8 А`, `ibatmax-normal-ma = 1950`, HVDCP выключен
явно, `disable-pd`. **Mainline уже даёт то же, что сток без Dash.** Чего нет в
mainline — температурных зон стока: выше 45 °C сток режет ток до 875 мА, выше
53 °C останавливает заряд.

## Файлы

- `0001-arm64-dts-qcom-sdm845-oneplus-fajita-raise-DCP-input.patch`: DT,
  ICL для DCP 1.8 → 2.4 А. FCC остаётся 1.95 А. `git apply --check` по ALT-дереву
  проходит. Это выше стока, поэтому патч необязательный.
- `charge-limit.sh` + `charge-limit.service`: userspace, ставить в
  `/usr/local/sbin/` и включить через `systemctl enable --now charge-limit`.
  Раз в 20 с переставляет `pmi8998-charger/current_max` по температуре bq27411:
  <0 °C → 0.5 А, 0–12 → 1.0, 12–45 → `BOOST_UA` (по умолчанию 2.4 А), 45–53 → 1.0,
  ≥53 → 0.5. Работает на DCP и при договоре USB PD (не больше обещанного портом): от дока Dell было 0,5 А,
  стало 1,8 А (23.12.2026). Если оставить `BOOST_UA=1800000`, это
  просто температурная защита как в стоке. Проверка: `charge-limit.sh --selftest`.
  Установлен, `BOOST_UA=1800000`.

## Как измерить до/после (на зарядке)

    cat /sys/class/power_supply/pmi8998-charger/{usb_type,current_max,voltage_now,current_now}
    cat /sys/class/power_supply/bq27411-0/{current_now,voltage_now,temp}
    sudo cat /sys/kernel/debug/regmap/0-02/registers | grep -E '^(1607|1061|1370):'
    # 1607 = ICL после AICL (×25 мА); если меньше 1370, адаптер/кабель проседает

## Dash (5 В / 4 А) — заметки для долгосрочного порта

- MCU: на `i2c@a88000` (тот же шина, что bq27411), адрес 0x26 — нужен только для
  прошивки/проверки firmware. GPIO по даунстриму: mcu-en 102, usb-sw 37 + 51
  (переключают D+/D- с PHY на MCU), ap-clk 43, ap-data 44 (в pinctrl там же
  указан gpio44 как ap_clk), usb-check 95, vbus-ctrl на PMI8998 GPIO3.
- Протокол: MCU сам общается с адаптером по D+/D- и ведёт ток 4 А мимо PMIC
  через свой ключ прямо в батарею. Ядро шлёт и принимает 7-битные слова
  bit-bang'ом (clk 1 мс low / 19 мс high), решения принимает закрытый
  Android-демон `dashd` через `/dev/dash` ioctl; он же записывает прошивку MCU
  через `write()` (`dashchg_firmware_data`). В открытом ядре прошивки нет.
- На время Dash ядро должно усыпить вход PMIC (`notify_check_usb_suspend`).
- Риски: ток мимо PMIC без OVP/JEITA PMIC, следить за температурой (батарея,
  разъём/BTB) должен наш код; ошибка в протоколе или неверная прошивка
  перегреют батарею. Протокол и прошивку надо реверсить из `dashd`.
  Объём работы — недели.
