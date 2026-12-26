# Память LPDDR4X, кэш L3 и системный кэш LLCC

Коротко: 8 ГБ памяти и оба кэша работают, частоты меняются сами. Против Android у нас грубее правило: частоту памяти поднимает сама частота ядер, даже если программе память не нужна.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026, [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
- LPDDR4X, 4 канала по 16 бит, до 1866 МГц, до 8 ГБ [Д1]. В этом телефоне 8 ГБ: Linux видит 7545 МБ, остальное занимают прошивки [Т]. Производитель микросхемы не определён.
- L3 2 МБ на все ядра, системный кэш 3 МБ на весь чип [Д2]. LLCC по адресу `1100000`, четыре банка [К].
- Нагрузку меряют счётчики `1436400` (ядра → кэш) и `114a000` (кэш → память) [Т].

## Драйвер
Всё открытое; саму память обучает и переключает закрытая прошивка (XBL, AOP).

| Часть | Файл ядра |
|---|---|
| Шины и частота памяти | `drivers/interconnect/qcom/sdm845.c`, голоса через RPMh |
| Счётчики нагрузки | `drivers/soc/qcom/icc-bwmon.c` (`sdm845_cpu_bwmon_data`, `sdm845_llcc_bwmon_data`) |
| L3 | `drivers/interconnect/qcom/osm-l3.c` |
| LLCC | `drivers/soc/qcom/llcc-qcom.c` (`sdm845_data`) |

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Частота памяти | 1866 МГц [Д1] | 10 ступеней 200-1804 МГц [К] | до 1804 МГц: голос 7216000 кБ/с на канал = 1804 × 4 [К] | это и есть верх заводской таблицы |
| Пропускная способность | 29,9 ГБ/с: 1866 МГц × 2 × 8 байт (расчёт) | - | GPU копирует 14,9 ГБ/с [Р]; для CPU не мерили | тест считает и вычисления GPU |
| Частота памяти от ядер | - | по промахам кэша (`arm-memlat-mon`) и по счётчикам [К] | по частоте ядер и по счётчикам: Gold от 1920 МГц сразу просит максимум [К] | в mainline нет аналога memlat для SDM845 |
| Частота L3 | 1593,6 МГц [К] | 1593,6 при ядрах от 2745,6 МГц [Д3] | до 1401,6 МГц [К] | верхняя ступень записана только у частот буста, а он выключен |
| L3 под GPU | - | 806 или 1305,6 МГц [Д4] | GPU голоса L3 не даёт [К] | нет связи в DT |
| Доли LLCC | 18 потребителей в таблице [К] | видео, экран, звук, GPU, модем | сами включаются ядра CPU и блок трансляции адресов (`activate_on_init`); GPU просит свою долю; других заказчиков в коде нет [К] | драйверы видео, экрана и камеры доли не просят |
| Сжатая подкачка | - | zram | 3,7 ГБ, zstd [Т] | - |

## Для чего пригодится
Скорость камеры, GPU и крупных программ; системный кэш снижает обращения к памяти и расход; 8 ГБ хватает для небольшой языковой модели.

## Чего не хватает драйверу
| Возможность | Готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Быстрее снижать частоту после всплеска | [принято в ядро 4.12.2026](https://github.com/torvalds/linux/commit/f72fe18f5ea1): `zone1_thres_count` 16 → 3 у счётчика `sdm845_cpu_bwmon_data`; авторы намерили минус 3-4 % расхода (чип не назван) | 16 [К] | одна строка, риск малый |
| Частота памяти и L3 по промахам кэша | [`arm-memlat-mon.c`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/devfreq/arm-memlat-mon.c), [`governor_memlat.c`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/devfreq/governor_memlat.c), таблицы в [`sdm845.dtsi`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/sdm845.dtsi#L1054) | нет | недели, риск средний |
| Доля LLCC для видео | [`cache-slices` в `sdm845-vidc.dtsi`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/sdm845-vidc.dtsi#L24), включение в [`venus_hfi.c`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/media/platform/msm/vidc/venus_hfi.c#L3906) | нет, в основном ядре тоже [К] | дни, выигрыш неизвестен |

В июне 2026 разработчик Qualcomm [предлагал перенести memlat в основное ядро](https://lkml.rescloud.iu.edu/2606.2/00792.html); готовых патчей для SDM845 не нашли. Новый [драйвер SCMI memlat](https://lkml.iu.edu/2607.0/04772.html) рассчитан на чипы, где это делает прошивка.

## Что улучшить
0. Взять строку `zone1_thres_count` из основного ядра при следующей сборке.
1. Измерить расход при ограничении голоса памяти от частоты ядер и доверить её счётчикам. Правится только таблица в DT. Возможная экономия при коротких всплесках [П]. Труд: день с замерами, риск: рывки.
2. Доля LLCC для видео (`LLCC_VIDSC0`, 512 КБ): Android её заводил, у нас `venus` не просит. Труд: дни, выигрыш не известен.
3. Поднять L3 до 1593,6 МГц на 2649,6 МГц: одна строка DT, но Android так не делал. Выигрыш мал, не советую.
4. Проверить скорость памяти от CPU одним тестом (`mbw` или свой) в спокойный момент: сейчас числа нет.

## Источники
- [Д1] [Qualcomm, описание 845](https://www.qualcomm.com/content/dam/qcomm-martech/dm-assets/documents/qcomm_4743_845productbrief_may2018.pdf): «LPDDR4x, 4x16 bit, up to 1866MHz, 8GB RAM».
- [Д2] [Qualcomm, анонс 845](https://www.qualcomm.com/news/releases/2017/12/qualcomm-snapdragon-845-mobile-platform-introduces-new-innovative): L3 2 МБ, системный кэш 3 МБ.
- [Д3] [sdm845-v2.dtsi ядра OnePlus](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/boot/dts/qcom/sdm845-v2.dtsi): `devfreq_l3lat_4`; ступени L3 совпадают с нашими.
- [Д4] [sdm845-gpu.dtsi ядра OnePlus](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/boot/dts/qcom/sdm845-gpu.dtsi): `qcom,l3-pwrlevels`.
- Код: `sdm845.dtsi` нашего ядра (`cpu4_opp_table`, `llcc_bwmon_opp_table`) и заводской `sdm845.dtsi` (`llccbw`, `memlat_cpu4`).
- Репозиторий: [замеры GPU](../../patches/compute/README.md).
