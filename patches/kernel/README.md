# Патчи ядра для OnePlus 6T (fajita)

Накладываются поверх ALT-пакета `kernel-image-qualcomm-sdm845-7.1.0-alt1.rc1`
(kernel-source-7.0 + `kernel-image-qualcomm-sdm845-7.1.0-alt1.rc1.patch` из SRPM Sisyphus),
по порядку, `patch -p1` / `git am`.

**На 30.12.2026 телефон работает на `op6t1` сборки `#14`.** Часть патчей в неё не вошла и стоит модулями в `/lib/modules/…/updates` (0060, 0064, 0068, камера, сон, зарядка).
Пробное ядро `op6t2` (`../kernel-next/`) не используется.

`kernel-image-sdm845.spec.patch` — изменения spec из SRPM: release `alt1.rc1.op6t2`,
Patch0 под фиксированным именем, Patch101… = файлы 0001–0062, запись в changelog.
Сборка: `rpmbuild -bb --define "__gcc_version_base 15" kernel-image-sdm845.spec`
(на телефоне по умолчанию gcc 16, исходный пакет собран gcc 15).

| Патчи | Что | Источник |
| --- | --- | --- |
| 0001 | imx371 (фронталка): режим 2x2 binning 2304x1728, верный pixel rate | наш, против vanilla-mobile-nixos; к ALT лёг без правок |
| 0002 | imx376 (основная): VT pixel rate, аналоговое усиление до 16x | наш |
| 0003 | imx519 (вторая): VT pixel rate для C-PHY | наш |
| 0004 | DT sdm845-oneplus: `qcom,cvd-v2.3` в `&q6voicedai` (новый протокол сессии голоса, DSP принимает топологии 0x10F8A/0x10F8B) | наш, `../echo/0001-…`; сдвиг +27 строк, иначе без изменений |
| 0005–0049 | QSEECOM TEE driver (`CONFIG_TEE_QSEECOM`): загрузка legacy QSEE apps в qcom_scm, listeners, mdt_loader, документация — 45 коммитов | https://github.com/wrobelda/linux/tree/qcom-qseecom-tee (`8cd9520d…4855f9e2`) |
| 0050–0052 | Goodix SPI fingerprint (`CONFIG_INPUT_GOODIX_FP_SPI`): питание/reset/IRQ, `/dev/goodix_fp`, биндинг, документация | https://github.com/wrobelda/linux/tree/goodix-fp-spi (`8cd9520d…83178d72`), коммиты 1–3 из 4; в 0051 разрешён конфликт в `drivers/input/misc/Kconfig` с ALT-шным `INPUT_QCOM_SPMI_HAPTICS` (оставлены оба) |
| 0053 | qseecom: ожидание supplicant'а freezable — suspend не висит 20 с | Henry Hiles, https://git.federated.nexus/Henry-Hiles/nixos `clients/quadphone/fingerprint/qseecom-tee-freezable-listener.patch` |
| 0054 | goodix_fp_spi: `touch_area` в sysfs из DT (x/y-origin, x/y-size) | Henry Hiles, `goodix-fp-spi-touch-area.patch` |
| 0055 | rmi4-i2c: тачскрин-wakeup-source не теряет питание в suspend | Henry Hiles, `rmi4-i2c-wake-power.patch` (у него помечен «wip») |
| 0056 | DT fajita: узел `goodix,gf3626` (fw `gfp9508`, vdd L22 3.2 В, reset gpio35 active-low, irq gpio121 rising, gpio80 output-high), панель + `wakeup-source` у rmi4 | оверлей из `clients/quadphone/fingerprint/default.nix` Henry Hiles, оформлен патчем к `sdm845-oneplus-fajita.dts` (L22 на enchilada питает другое, поэтому не в common) |
| 0057 | `sdm845.config`: `CONFIG_TEE_QSEECOM=m`, `CONFIG_INPUT_GOODIX_FP_SPI=m` | наш |
| 0058 | nxp-nci: сообщать MIFARE Classic, включить опрос ISO 15693 | наш, `../nfc/0001-…` |
| 0059 | nxp-nci: self-deadlock в `nxp_nci_remove()` (rmmod после включения) | наш, `../nfc/0002-…` |
| 0060 | goodix_fp_spi: прерывание пальца не будит систему (срывало каждый suspend). В op6t1 нет, стоит модулем в `updates/fp/` | наш, см. `../sleep/` |
| 0061, 0062 | nxp-nci: команды метке и NDEF Type 4, опыт | наши, `../nfc/README.md` |
| 0063 | rmi4 f12: двойной тап во сне самим сенсором. Не установлен: жест не распознаётся | наш, `../dt2w/` |
| 0064 | вибрация не выше 2,09 В, как у OnePlus | наш, `../haptics/` |
| 0065 | s6e3fc2x01: подсветка не шлёт команды погашенной панели (зависания экрана) | наш, в op6t1 с `#8` |
| 0066 | ufshcd: смена частоты UFS и служебная команда больше не ждут друг друга вечно (хранилище встало 27.12.2026 в 10:02) | основное ядро, Joonhoe Kim, `2327df6d2a29`; к 7.1 отличается только контекст |
| 0067 | ufshcd: служебные команды проходят во время восстановления после ошибки, раньше обработчик ошибок ждал сам себя | основное ядро, Stanley Jhu, `b52d695d0620`; без правок, только сдвиг строк |
| 0068 | qseecom: один буфер 12 МБ на всё время вместо нового куска CMA (4–9 МБ) на каждый вызов: подозреваемая причина зависаний на экране блокировки, [разбор](../crashlog/README.md#30122026-зависания-на-экране-блокировки) | наш; в ядре `#14` нет, стоит модулем `updates/qseecomtee.ko` |

**27.12.2026, вечер:** на `#14` телефон завис ещё трижды (13:55, 19:20, 20:03), все три раза с включённой сменой частоты UFS. Связь не доказана, но `ufs-no-clkscale.service`
теперь держит частоту постоянной на любом ядре. Если зависнет и так, UFS clock scaling ни при чём.

0066–0067 собраны в ядро op6t1 `#14` (`#12` плюс эти два патча; номер 13 занят образом с `display/kernel/0070-0072`, который роняет телефон).
**Проверено 27.12.2026, `#14` теперь основное ядро:** `sudo python3 ufs-scale-test.py`, 45 с: 2627 смен частоты и 39983 служебные команды под записью, ошибок 0. На ядре без 0066 не запускать: хранилище зависнет.
На старых ядрах смену частоты UFS выключает [`ufs-no-clkscale.service`](ufs-no-clkscale.service).
Что тест ловит блокировку на старом ядре, не проверялось: это вывод из кода.

Не вошло: коммит 4/4 ветки goodix-fp-spi (`arm64: dts: qcom: sm8250-xiaomi-elish: add the Goodix…`) — DT другого телефона.

Заметка, не исправлено: у imx376 в `sdm845-oneplus-common.dtsi` `rotation = <270>`,
вероятно должно быть `<90>`.

Для работы отпечатка нужен ещё userspace (не в ядре): `qseecom-supplicant`
(https://git.federated.nexus/Henry-Hiles/qseecom-supplicant), TA `gfp9508.mdt/.b0x`
и `fake_params` с телефона в `/lib/firmware`, libfprint с драйвером goodixqsee.
