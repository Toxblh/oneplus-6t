# ADSP и SLPI: сопроцессоры звука и датчиков

Коротко: оба запущены и заняты делом: ADSP ведёт звук и звонки, SLPI датчики. SLPI спит почти всегда. ADSP раньше не засыпал и мешал глубокому сну, с патчем `0073` спит весь сон телефона [Р, 25.12].

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026, [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
| | ADSP | SLPI |
|---|---|---|
| Роль | звук, голос, эхоподавление | датчики при спящем телефоне |
| Прошивка | `adsp.mbn`, `ADSP.HT.4.1`, 26 МБ памяти [Т] | `slpi.mbn`, 20 МБ памяти [Т] |
| Связь | GLINK, APR, fastrpc, SLIMbus | GLINK, QRTR (QMI SSC), fastrpc |
| Узел | `remoteproc-adsp` | `5c00000.remoteproc` |

Оба на Hexagon; Qualcomm выделяет «скалярный DSP для звука» и «All-Ways Aware Sensor Hub» [Д1]. Векторы HVX заявлены отдельным блоком.

## Драйвер
- Запуск: `drivers/remoteproc/qcom_q6v5_pas.c` (`sdm845_adsp_resource_init`, `sdm845_slpi_resource_init`). Звук: `sound/soc/qcom/qdsp6/`. Открытые, прошивки закрытые.
- Программы: `hexagonrpcd-adsp-rootpd` (наша сборка) и `hexagonrpcd-sdsp` отдают DSP файлы [Т]; `libssc`, `iio-sensor-proxy`, `motiond` [Р].

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Звук и звонки через ADSP | да | да | работает [Р] | - |
| Эхоподавление на ADSP | фирменный модуль [Р] | да | работает «у уха» [Р] | громкой связи и гарнитуры нет [Р] |
| Кодеки Bluetooth на ADSP | да | SBC, AAC, aptX, LDAC с выгрузкой [Р] | кодирует CPU [Р] | нет драйвера выгрузки |
| Датчики и жесты на SLPI | десятки алгоритмов: шаги, подъём, карман [Р] | да | работают подъём, шаги, ориентация [Р] | часть жестов не проверена рукой |
| Сон ADSP | да | да | спит весь сон телефона [Р, 25.12]; без `0073` засыпал лишь в первые 32 с после загрузки [Т] | ничего |
| Сон SLPI | да | да | около 99 % времени, 98973 пробуждения за 5,7 ч [Т] | ничего |
| Свой код на DSP | только подписанный [Д2] | нет | нет: `unsigned_support = false` [К] | подпись Qualcomm |

## Для чего пригодится
ADSP: звонки, запись с шумоподавлением, долгое воспроизведение при спящем процессоре. SLPI: шагомер, подъём телефона, карман и поворот почти без расхода.

## Что улучшить
1. **Сон ADSP**: сделано, патч `0073` (mainline 099460e42aa8) в рабочем ядре, см. [сон](../../patches/sleep/README.md).
2. Проверить рукой неиспытанные жесты SLPI (`tilt_to_wake`, `bring_to_ear`). Труд: час, риска нет.
3. Выгрузка кодеков Bluetooth в ADSP: недели, польза малая, не советую.
4. Не перезапускать оба сопроцессора и `hexagonrpcd-adsp-rootpd` на живом телефоне [Р].

## Чего не хватает драйверу
| Возможность | Где готово | У нас | Труд и риск |
|---|---|---|---|
| Кодирование Bluetooth на ADSP | [q6afe.c Qualcomm](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/techpack/audio/dsp/q6afe.c#L3270-L3420): команды кодера, упаковки и скорости | в `sound/soc/qcom/qdsp6/` этих команд нет [К] | недели, нужна и правка звукового сервера; польза малая |
| Запись файлов с DSP | [правка hexagonrpcd](https://github.com/MeowArch-open/MeowArchMobile_hexagonrpc/commit/c9dab74c3393a6089db1ecba0472a867b1dadfb6) | наш `hexagonrpcd` только читает | 1-2 дня, см. [компас](compass.md) |

Свой код на этих DSP закрыт подписью, материалы тут не помогут.

## Источники
- [Д1] [Qualcomm, анонс 845](https://www.qualcomm.com/news/releases/2017/12/qualcomm-snapdragon-845-mobile-platform-introduces-new-innovative): состав Hexagon 685.
- [Д2] [Список рассылки ядра](https://lkml.iu.edu/2511.2/06159.html): «ADSP supports only signed modules».
- Код: `drivers/misc/fastrpc.c` (`fastrpc_rpmsg_probe`), `drivers/soc/qcom/qcom_stats.c` (счётчики сна; доли посчитаны при 19,2 МГц, что сходится со временем работы).
- Репозиторий: [сон](../../patches/sleep/README.md), [эхо](../../patches/echo/README.md), [датчики](../../patches/motion/README.md), [сравнение с OxygenOS](../../patches/OXYGEN-DIFF.md).
