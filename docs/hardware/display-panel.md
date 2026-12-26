# Экран: Samsung S6E3FC2X01 (AMS641RW)

**26.12.2026: часы горят, пока телефон спит** (`0067`, пробное ядро `#9`): [ход опыта](../aod-sleep.md).

**25.12.2026: HBM, AOD и профили цвета есть в рабочем ядре `#8`** и принимают команды. **26.12: часы работают**, расход в `patches/aod/README.md`; HBM и профили глазами не проверены.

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
| HBM, ярче максимума | команды в DT есть [К]; пик в данных HDR 540 нит [К] | в OxygenOS **нет**, подтвердил OnePlus [Д]; в LineageOS есть узел `hbm` [К] | в op6t1 нет [К]; `0066` проверен сборкой на op6t1, phosh op6t4 включает сам от 7000 лк [К] | собрать ядро с `0065` и `0066` (панель встроена в `Image`), проверить на солнце |
| Часы (AOD) | режимы 10 и 50 нит [К] | есть команды и узел [К] | работают, +0,1-0,3 Вт, от яркости цифр не зависит [Р] | то же ядро; во сне часов нет: DRM гасит панель |
| Цвет | таблицы sRGB, P3, широкая [К] | Standard, sRGB, DCI-P3 [Д: Notebookcheck] | одна таблица mainline [К]; в `0066` пять [Р] | то же ядро |
| HDR10 | `hdr-enabled`, пик 540, среднее 200, чёрный 0,2 нит [К] | панель объявлена HDR; показ HDR в программах не проверял | нет: драйвер msm не создаёт HDR_OUTPUT_METADATA [К] | нужны ядро и композитор; 540 нит дают мало |
| Мерцание (ШИМ) | 240 Гц в таблице, 125 Гц в тексте одного обзора [Д], противоречие | DC dimming: порог 260 [Р] | написано для phosh, выключено [Р] | проверить глазами |
| Самопроверка (ESD) | чтение регистра 0x0A, ждёт 0x9F [К] | включена [К] | нет в драйвере [К] | зависшую панель оживит только выключение экрана |

## Для чего пригодится
Читаемость на солнце, часы без включения телефона, верные цвета фото (sRGB), меньше усталости глаз (DC dimming).

## Что улучшить
1. `0065` и `0066` собраны в пробном ядре `#8`, команды проходят без ошибок. Проверить HBM, профили, AOD глазами. `0065` нужен и сам по себе: без него команда яркости погашенной панели вешала телефон. HBM греет и изнашивает панель, предел по времени оставить.
2. **Полный вход в режим часов.** Режим 10 нит выходил дороже обычного на 0,2 Вт (26.12). Вероятная причина: `0066` шлёт только бит `53 23`,
   а OnePlus и Oppo ещё усыпляют панель, меняют `CD` и `C7`. См. «Другие телефоны» ниже. Не проверено.
3. Проверка ESD по образцу OnePlus. Труд средний, риск средний; только если экран правда зависает.
4. HDR и частоту выше 60 Гц не делать: первое даёт мало, второго в описании панели нет.

## Другие телефоны с этим контроллером (сравнено 26.12.2026)
Открытого описания (datasheet) не нашли, автор драйвера в Linux [тоже писал без него](https://lkml.org/lkml/2025/10/16/1194). Источник один: команды в DT других телефонов.

| Команда | Где | Смысл | У нас |
|---|---|---|---|
| `28, 10, 11, F0, CD 02, 53 22, B0 A5, C7 00, 12, 29` | 6T, набор `aod-on-command-5` | полный вход в режим часов, экран чёрный около 0,3 с | только `53 22/23` |
| `28, 10, F4 01, 11, 53 23, B0 A5, C7 00` | [Oppo, ams641rw16](https://github.com/LineageOS/android_kernel_oneplus_sm8150/blob/lineage-20/arch/arm64/boot/dts/19111/dsi-panel_oplus19111samsung_ams641rw16_1080_2340.dtsi) | то же, со «стабилизацией VCI» | нет |
| `CD 04` / `CD 08` | [платформа 18115](https://github.com/LineageOS/android_kernel_oneplus_sm8150/blob/lineage-20/arch/arm64/boot/dts/18115/dsi-panel-samsung-s6e3fc2x01-amoled-dsc-fhd-plus-cmd.dtsi) | «FD setting»: обычный режим / часы | `CD 01` |
| `BD 00 00` / `BD 00 02` | [OnePlus 7](https://github.com/LineageOS/android_kernel_oneplus_sm8150/blob/lineage-20/arch/arm64/boot/dts/18857/dsi-panel-samsung_s6e3fc2x01.dtsi), 7T | вокруг HBM, смысл не подписан | нет |
| чтение `0A`, ждут `9F` | 6T, 7T, Oppo | самопроверка (ESD) | нет |

**Часов, которые рисует сам контроллер, нет ни в одном из шести наборов.** Они есть у других контроллеров Samsung (`self_display`).

Чужая работа рядом: [зависание DPU при включении экрана 6T под KWin](https://github.com/pocketblue/pocketblue/issues/282),
[часы во сне на Lumia 950 XL](https://github.com/a7ex-turcan/relumia-950xl/issues/49) (по ней сделан наш `0067`),
[драйвер S6E3HC2 для OnePlus 7T Pro](https://github.com/omamobile/linux-omamobile/pull/470).

## Источники
- [DT на 60 Гц: OnePlus 7, 7T, Oppo](https://github.com/LineageOS/android_kernel_oneplus_sm8150/tree/lineage-20/arch/arm64/boot/dts): каталоги 18857, 18865, 18115, 19031, 19111.
- [DT панели OnePlus](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/boot/dts/qcom/dsi-panel-samsung_s6e3fc2x01.dtsi): режим, HDR, команды HBM, AOD, цвета.
- [DT fajita](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/boot/dts/qcom/fajita.dtsi): предел 1023.
- [Драйвер в основном ядре](https://raw.githubusercontent.com/torvalds/linux/master/drivers/gpu/drm/panel/panel-samsung-s6e3fc2x01.c): те же команды, без HBM и AOD.
- [SunlightEnhancement.cpp LineageOS](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/livedisplay/SunlightEnhancement.cpp): узел `hbm`.
- [ComputerBase](https://www.computerbase.de/2018-11/oneplus-6t-high-brightness-mode/?amp=1): 431 кд/м², HBM в 6T убрали.
- [Notebookcheck](https://www.notebookcheck.net/OnePlus-6T-Smartphone-Review.354071.0.html): 454 кд/м², профили, ШИМ (прочитана не вся страница).
- [patches/display](../../patches/display/README.md), [patches/aod](../../patches/aod/README.md).
