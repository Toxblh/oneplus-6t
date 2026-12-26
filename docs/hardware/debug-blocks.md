# Блоки отладки: EUD, CoreSight, DCC

Коротко: сейчас не используется ничего. Самое ценное **EUD**: отладчик JTAG/SWD через обычный USB-C, автор из Linaro запустил его на OnePlus 6.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026 (op6t1), [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
- **EUD** `88e0000`: встроенный USB-отладчик [К]. На OnePlus 6 он формально выключен перемычкой, но работает [Д1]. На 6T не проверяли; плата родственная [П].
- **CoreSight**: 8 трассировщиков ядер (ETM), STM, буферы ETF и ETR [Т].
- **DCC** `10a2000`: по аварии сам записывает значения регистров в свою память [Д2]; 8 КБ по DT OnePlus [К].

## Драйвер
| Блок | Драйвер | Состояние |
|---|---|---|
| EUD | `drivers/usb/misc/qcom_eud.c`, открытый; на ноутбуке OpenOCD с поддержкой EUD | модуль собран, узла для SDM845 в DT нет [К, Т] |
| CoreSight | `drivers/hwtracing/coresight/`, открытый | STM, ETF, ETR и связки привязаны [Т]; ETM выключен: `CORESIGHT_SOURCE_ETM4X` не задан [Т] |
| DCC | в mainline нет, узел без драйвера [К, Т]; патчи дошли до [v26, август 2023](https://lwn.net/Articles/940794/) и не приняты | не используется |

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Остановить ядра и посмотреть, где завис телефон | EUD + SWD, проверено на SDM845 [Д1] | `QCOM_EUD=y`, узел включён [К, Д3] | нет | нет узла, нужна проверка перемычек на 6T |
| Последовательный порт через EUD | блок есть; у OnePlus [драйвер порта](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/soc/qcom/eud.c#L376) [К], в OpenOCD не освоен [Д1] | `QCOM_EUD=y` | нет | в `qcom_eud.c` этой части нет |
| Трасса команд ядер | ETM; номера Kryo 385 драйвер знает (`etm4_ids`) [К] | - | нет | сборка ядра; может быть закрыто перемычками [П] |
| Журнал в ETR | STM | - | `stm0` есть [Т], никто не пишет | - |
| Регистры в момент сбоя | DCC | включён, шины и ядра [К] | нет | нет драйвера |

## Для чего пригодится
Зависания без следов в журнале: видно, что делает каждое ядро, без разборки телефона.

## Что улучшить
1. **Опыт с EUD**, если сбросы продолжатся: 1-2 дня. Узел DT не обязателен: для SDM845 описан путь через U-Boot, см. ниже. Риск средний: порт USB переходит к отладчику, SSH по кабелю пропадёт; поможет только при зависании, не при мгновенном сбросе.
   Включать лишь на время опыта: через EUD чужой с кабелем получит полный доступ к памяти.
2. ETM: одна строка настройки, польза без отладчика мала.
3. DCC: перенос патчей ради редкого случая, не советую.

## Чего не хватает драйверу (сверено 26.12.2026)
| Возможность | Где есть готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Включить EUD на SDM845 | [linux-msm/openocd, README](https://github.com/linux-msm/openocd/blob/eud-rebased/README): правка U-Boot в одну строку, `mw.l 0x88e1014 1`, `run fastboot`, затем Linux с `maxcpus=1` [Д] | не пробовали | вечер, нужен свой U-Boot; `maxcpus=1` может скрыть зависание нескольких ядер [П] |
| EUD из Linux с переключением порта | [серия Qualcomm, v6, август 2026](https://lwn.net/Articles/1088295/): PHY и роли порта; проверена на RB3 Gen2, не на SDM845 [Д] | `qcom_eud` старый, в master та же версия [К] | дни |
| Регистры при сбое (DCC) | [DT OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/sdm845.dtsi#L2875) с готовым списком адресов, [dcc_v2.c](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/soc/qcom/dcc_v2.c) [К] | узел есть, драйвера нет | дни; читать обесточенные блоки опасно, риск высокий |
| Трасса шин, памяти, модема (TPDM) | [sdm845-coresight.dtsi](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/sdm845-coresight.dtsi) [К]; драйверы `coresight-tpdm/tpda` в ядре есть | в DT не описаны [К] | дни, польза мала |

## Источники
- [Д1] [Linaro: Hidden JTAG in Qualcomm Snapdragon USB](https://www.linaro.org/blog/hidden-jtag-qualcomm-snapdragon-usb/): SDM845 проверен, OnePlus 6 упомянут; [Hackaday](https://hackaday.com/2025/07/10/embedded-usb-debug-for-snapdragon): кратко о том же
- [Д2] [LWN о серии DCC](https://lwn.net/Articles/914610/): режимы, `/dev/dcc_sram`, SDM845 в списке
- [Д3] [enchilada_defconfig](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/configs/enchilada_defconfig)
- [CoreSight в ядре](https://docs.kernel.org/trace/coresight/coresight.html)
- [К] DT OnePlus `sdm845.dtsi` (`eud`, `dcc_v2`), `coresight-etm4x-core.c`
