# SIM: два слота

Коротко: одна SIM работает. Железо и Android держат две SIM сразу, а ModemManager так не умеет: активна только одна.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026, [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
Два слота nano-SIM [Д1], подключены прямо к модему. В нашем DT их нет, это нормально. eSIM в характеристиках не указан [Д1].

## Драйвер
Драйвера ядра нет, доступ через QMI UIM. Программа: ModemManager, открытый; прошивка модема закрытая. После загрузки слот выбирает `sim-slot2.service` [Р].

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Слоты | 2 | 2 [Д1] | видны 2, активен слот 2 [Т] | ничего |
| Две SIM на связи сразу | DSDV: обе с VoLTE [Д2] | Dual VoLTE [Д3] | одна | код ModemManager: «We don't really support Dual Sim Dual Standby yet» [К1] |
| Переключение слота | есть | есть | `mmcli -m any --set-primary-sim-slot` [Р] | связь на время пропадает |
| PIN, PUK | есть | есть | счётчики попыток видны [Т]; ввод не проверен | - |
| Меню SIM (STK) | есть в QMI [П] | есть | не проверено | готовой программы не искал |

[К1]: `src/mm-modem-helpers-qmi.c`, разбор ответа Get Card Status. Берётся только карта `primary GW`, вторая подписка отбрасывается.

## Для чего пригодится
Рабочий и личный номер, местная SIM в поездке, запасной оператор.

## Что улучшить
1. **Вторая SIM и быстрый выбор слота в настройках.** Сначала проверить, что карта во втором лотке видна. Труд малый, риск малый.
2. **Настоящий режим двух SIM.** Нужно вести две подписки QMI в ModemManager, NetworkManager, звонилке и сообщениях. Труд: месяцы, риск высокий. Своими силами не советую, лучше следить за upstream.

## Чего не хватает драйверу (сверено 26.12.2026)
Драйвера ядра здесь нет, не хватает программ. Android держит обе SIM (`persist.radio.multisim.config=dsds`) [К].

| Возможность | Готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Интернет на модеме с двумя подписками | [разбор #1124](https://gitlab.freedesktop.org/mobile-broadband/ModemManager/-/issues/1124) и [правка !1549](https://gitlab.freedesktop.org/mobile-broadband/ModemManager/-/merge_requests/1549) от 21.12.2026, 70 строк: привязать канал данных к первой подписке. На Poco F1 (тоже SDM845, прошивка другая) без неё интернета нет даже с одной SIM [Д] | в 1.24.2 привязки нет [К]; у нас с одной SIM интернет работает [Т] | малый, риск малый. Вспомнить о ней, если со второй SIM пропадёт интернет [П] |
| Помнить выбранный слот | [просьба #1111](https://gitlab.freedesktop.org/mobile-broadband/ModemManager/-/issues/1111), кода нет | свой `sim-slot2.service` [Р] | ничего не делать |
| Узнать и задать, какие подписки активны | [libqmi !476](https://gitlab.freedesktop.org/mobile-broadband/libqmi/-/merge_requests/476), не принята, проверена на Lumia 950 XL [Д] | в libqmi 1.38 этих команд нет [К] | прочитать: малый; менять: риск средний |
| Две SIM на связи | [MM !330](https://gitlab.freedesktop.org/mobile-broadband/ModemManager/-/merge_requests/330): интерфейс рассчитан на две, сделан для одной. В libqmi 1.38 привязка к подписке есть в [WDS](https://gitlab.freedesktop.org/mobile-broadband/libqmi/-/blob/1.38.0/data/qmi-service-wds.json#L2362), в голосе и сети (NAS) её нет [К] | одна SIM | месяцы |
| Меню SIM (STK) | в libqmi 1.38 файла службы CAT нет [К]; в [oFono](https://git.kernel.org/pub/scm/network/ofono/ofono.git/tree/drivers/qmimodem) для QMI тоже нет [К] | нет | готового кода не нашли |

## Источники
- [Д1] [OnePlus 6T](https://www.oneplus.com/uk/6t/specs): Dual Nano SIM Slot.
- [Д2] [Qualcomm, Snapdragon 845](https://www.qualcomm.com/smartphones/products/8-series/snapdragon-845-mobile-platform.md): Dual SIM Dual VoLTE.
- [Д3] [Википедия, OnePlus 6T](https://en.wikipedia.org/wiki/OnePlus_6T): dual VoLTE.
- [patches/modem](../../patches/modem/README.md): почему нужен `sim-slot2`.
- [LineageOS, vendor.prop](https://github.com/LineageOS/android_device_oneplus_sdm845-common/blob/lineage-20/vendor.prop#L164): режим `dsds`.
- [Вики postmarketOS, OnePlus 6](https://wiki.postmarketos.org/wiki/OnePlus_6_(oneplus-enchilada)#Dual_SIM): советуют держать в телефоне одну SIM.
