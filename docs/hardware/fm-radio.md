# FM-радио

Коротко: приёмник есть в чипе WCN3990, но в телефоне им не пользовался и Android. Антенна не найдена, драйвера в основном Linux нет, открытые части есть только от Android. Браться не стоит.

Метки: [К] код или DT, [Т] видно на телефоне, [Р] записано у нас, [Д] документация, [П] предположение.

## Железо

- **Чип**: DeviWiki пишет у WCN3990 «BT 5.0, FM» [Д: 1]. Драйвер Qualcomm знает его звуковые порты FM на SLIMbus (`CHRK_SB_PGD_PORT_TX1_FM`, `TX2_FM`) [Д: 2].
- **Плата OnePlus 6T**: свидетельства антенны FM не нашёл. Обычно антенной служит провод наушников, а разъёма 3,5 мм у 6T нет. Ведёт ли что-то к USB-C, неизвестно.
- OnePlus в характеристиках FM не называет [Д: 3]. Приложения нет ни в одном заводском слоте [Р]. `vendor.audio.feature.fm.enable=true` в `build.prop` [Р] это общий файл Qualcomm, а не доказательство.

## Драйвер

В нашем ядре нет: ни в `drivers/media/radio`, ни в DT Qualcomm поиск ничего не дал [К]; `/dev/radio*` нет [Т]. В ядре OnePlus лежит [`radio-iris.c`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/media/radio/radio-iris.c), но в настройках ядра он не включён [Д: 5].
Для WCN3990 команды FM идут по тому же UART, что и Bluetooth: [открытая часть Android, `fm_hci.cpp`](https://github.com/LineageOS/android_hardware_qcom_fm/blob/lineage-17.0/fm_hci/fm_hci.cpp).

## Возможности

| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Приём FM | в чипе есть [Д: 1, 2] | приложения нет [Р] | нет | антенна не подтверждена, драйвера нет |
| Звук FM | два порта SLIMbus [Д: 2] | не использовался | порты в нашем `wcn3990-slim` не заведены [К] | то же |
| RDS, диапазон, чувствительность | не нашёл | - | - | даташит закрыт |

## Чего не хватает драйверу (поиск 26.12.2026)

| Возможность | Где готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Включение и настройка | [чужой опыт на Moto G82 с WCN3990](https://github.com/d4rks1d33/kali-nethunter-rhodep/blob/main/research/wi-fi/RESEARCH_wcn3990_fm_hci_nores.md), сентябрь 2026: команды собраны верно, **чип не отвечает**. Автор винит закрытую службу `wcnss_filter` или запрет в `crnv21.bin`, это его догадка | нет | большой, исход неизвестен |
| Звук | порты FM в [`btfm_slim_wcn3990.h`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/bluetooth/btfm_slim_wcn3990.h) | нет | средний, после первого пункта |

## Для чего пригодится

Радио без интернета, оповещения при аварии сети. Сейчас это заменяет USB-приёмник (RTL-SDR) через OTG [П, не проверено].

## Что улучшить

Ничего. Труд большой (протокол, драйвер, звук), результат скорее всего шум без антенны.

## Источники

1. [DeviWiki, Qualcomm](https://deviwiki.com/wiki/Qualcomm): строка WCN3990 «AC1200 MU-MIMO, BT 5.0, FM».
2. [btfm_slim_wcn3990.h](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/drivers/bluetooth/btfm_slim_wcn3990.h): порты FM в чипе.
3. [OnePlus 6T, характеристики](https://www.oneplus.com/global/6t/specs): FM не упомянут.
4. Наше: [hardware-status](../hardware-status.md), [OXYGEN-DIFF](../../patches/OXYGEN-DIFF.md).
5. [Настройки ядра OnePlus 6/6T](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/configs/enchilada_defconfig): ни `RADIO_IRIS`, ни `BTFM` в файле нет.
