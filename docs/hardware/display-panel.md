# Экран: Samsung S6E3FC2X01 (AMS641RW)

Коротко: AMOLED 1080x2340, 60 Гц, работает. Усиленная яркость, экономный режим часов и профили цвета написаны (`0066`), но на экране ещё ни разу не показаны.

Метки: **[К]** код или DT, **[Т]** видно на телефоне 24.12.2026, **[Р]** записано в репозитории, **[Д]** документация, **[П]** предположение.

## Железо
- Контроллер S6E3FC2X01, панель AMS641RW, 68 x 145 мм; DSI0, 4 линии, 24 бита на точку, около 1037 Мбит/с на линию [К: DT OnePlus, `panel-samsung-s6e3fc2x01.c`].
- Командный режим: `encoder-0/status` = `INTF_MODE_CMD` [Т]. У панели своя память кадра, неподвижную картинку она показывает сама.
- Подсветки нет, яркость задаётся командой DCS, шкала 0-1023 [К, Т].

## Драйвер
`drivers/gpu/drm/panel/panel-samsung-s6e3fc2x01.c`, открытый, есть в основном ядре. Прошивка не загружается. Сверху phosh или niri, автояркость в phosh.

## Возможности

| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Частота | в DT один режим, 60 Гц [К] | 60 Гц | 60 Гц, `ams641rw_mode` [К] | предел панели, другого режима нет |
| Обычная яркость | 431 [Д: ComputerBase], 454 кд/м² [Д: Notebookcheck] | то же | 1023 из 1023 [К] | ничего |
| Самая тёмная | 1,93 кд/м² [Д: Notebookcheck] | то же | уровень 1, не измерено | - |
| HBM, ярче максимума | команды в DT есть [К]; пик в данных HDR 540 нит [К] | в OxygenOS **нет**, подтвердил OnePlus [Д]; в LineageOS есть узел `hbm` [К] | в op6t1 нет [К]; в `0066` есть, 2 минуты [Р] | загрузить ядро с `0066`, проверить на солнце |
| Часы (AOD) | режимы 10 и 50 нит [К] | есть команды и узел [К] | не показаны ни разу [Р] | то же ядро; во сне часов нет: DRM гасит панель |
| Цвет | таблицы sRGB, P3, широкая [К] | Standard, sRGB, DCI-P3 [Д: Notebookcheck] | одна таблица mainline [К]; в `0066` пять [Р] | то же ядро |
| HDR10 | `hdr-enabled`, пик 540, среднее 200, чёрный 0,2 нит [К] | панель объявлена HDR; показ HDR в программах не проверял | нет: драйвер msm не создаёт HDR_OUTPUT_METADATA [К] | нужны ядро и композитор; 540 нит дают мало |
| Мерцание (ШИМ) | 240 Гц в таблице, 125 Гц в тексте одного обзора [Д], противоречие | DC dimming: порог 260 [Р] | написано для phosh, выключено [Р] | проверить глазами |
| Самопроверка (ESD) | чтение регистра 0x0A, ждёт 0x9F [К] | включена [К] | нет в драйвере [К] | зависшую панель оживит только выключение экрана |

## Для чего пригодится
Читаемость на солнце, часы без включения телефона, верные цвета фото (sRGB), меньше усталости глаз (DC dimming).

## Что улучшить
1. Проверить `0066`: HBM, профили, AOD. Труд малый, код готов; риск средний, ядро op6t2 само перезагружалось. HBM греет и изнашивает панель, предел по времени оставить.
2. Измерить расход AOD с `AOD_PANEL_LP=10`. Труд малый.
3. Проверка ESD по образцу OnePlus. Труд средний, риск средний; только если экран правда зависает.
4. HDR и частоту выше 60 Гц не делать: первое даёт мало, второго в описании панели нет.

## Источники
- [DT панели OnePlus](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/boot/dts/qcom/dsi-panel-samsung_s6e3fc2x01.dtsi): режим, HDR, команды HBM, AOD, цвета.
- [DT fajita](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/boot/dts/qcom/fajita.dtsi): предел 1023.
- [Драйвер в основном ядре](https://raw.githubusercontent.com/torvalds/linux/master/drivers/gpu/drm/panel/panel-samsung-s6e3fc2x01.c): те же команды, без HBM и AOD.
- [SunlightEnhancement.cpp LineageOS](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/livedisplay/SunlightEnhancement.cpp): узел `hbm`.
- [ComputerBase](https://www.computerbase.de/2018-11/oneplus-6t-high-brightness-mode/?amp=1): 431 кд/м², HBM в 6T убрали.
- [Notebookcheck](https://www.notebookcheck.net/OnePlus-6T-Smartphone-Review.354071.0.html): 454 кд/м², профили, ШИМ (прочитана не вся страница).
- [patches/display](../../patches/display/README.md), [patches/aod](../../patches/aod/README.md).
