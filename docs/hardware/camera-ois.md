# Оптический стабилизатор: ROHM BU24218GWL

Коротко: включён у основной камеры и загружается драйвером. Насколько он гасит дрожь руки, никто ещё не измерил.

Метки: **[К]** код, DT или таблицы заводских файлов, **[Т]** на телефоне 24.12.2026 (op6t1), **[Р]** наш репозиторий, **[Д]** документация, **[П]** предположение.

## Железо
- ROHM BU24218GWL, 0x3e на CCI 0; двигает линзу по X и Y, свой гироскоп [К: комментарий драйвера]. Питание PM8998 L21 2,85 В и GPIO 40 [К]. Только у IMX519.
- Прошивка: программа 2132 байта и коэффициенты 448 байт, грузится при каждом включении за 0,2 с; калибровка модуля 38 байт в его EEPROM (0x50, с 0x0112) [К, Р].
- Даташита в открытом доступе не нашёл.

## Драйвер
Внутри `imx519.c`: [camera-kernel 0002, 0003, 0007](../../patches/camera-kernel/README.md). Драйвер открытый, прошивка закрытая: `/lib/firmware/oneplus/bu24218-imx519.bin` [Т], достаётся из своего телефона `ois-firmware.py`.
Ручки [Т]: `image_stabilization` (включён), `stabilizer_mode` (Auto, Preview, Exposure, Video), `stabilizer_state` (время, гироскоп, X и Y линзы). Питание `vois` описано в DT телефона [Т].

## Возможности

| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Гашение дрожи | не нашёл (углы, ступени) | есть, фото и видео [Д: OnePlus] | работает: линза центрируется, контур тихий [Р]; польза не измерена | нужна рука |
| Режимы | предпросмотр, выдержка, видео [К] | `sceneOisSettings` [К] | те же три; Auto выбирает по формату кадра [К: `bu24218_apply`] | режимы 1-3 не проверены [Р] |
| Положение линзы и гироскоп | 0x6040, 0x6058 [К] | для EIS [П] | читаются ручкой, масштаб неизвестен [Р] | описания нет |
| Стабилизатор и программная вместе | - | EIS в 4K 30 и 1080p 30, не в 60 [Д: XDA] | OIS плюс выравнивание по картинке, 30 и 60 [Р] | - |

## Для чего пригодится
Ночные снимки с рук, видео на ходу, панорама. Второй гироскоп прямо у линзы.

## Что улучшить
1. **Измерить пользу**: 20 снимков 1/10 с с рук с ним и без него, сравнить резкость. Полчаса, без правок кода. Без этого неизвестно, какую выдержку можно держать ночью.
2. Режим «Exposure» на время снимка: camera-ppp пока полагается на Auto. Труд мал, после пункта 1.
3. X и Y линзы в `stabilizer_state` при записи тряски всегда 0 [Т], так что масштаб снять нельзя, пока не найдено, что их включает. Было задумано: снять точку, двигая линзу, и посчитать пиксели на единицу. Открывает путь к исправлению «желе» по гироскопу. Труд средний.

## Чего не хватает драйверу (сверено 26.12.2026)
| Возможность | Где есть код или описание | У нас | Труд и риск |
|---|---|---|---|
| Сдвинуть линзу в заданную точку: режим 0x6020 = 4, X в 0x6064, Y в 0x6066 | [Motorola, строка 160](https://github.com/LineageOS/android_kernel_motorola_exynos9610/blob/lineage-20/drivers/media/platform/exynos/fimc-is2/sensor/module_framework/ois/fimc_bu24218_factory.c#L160), [регистры](https://github.com/LineageOS/android_kernel_motorola_exynos9610/blob/lineage-20/drivers/media/platform/exynos/fimc-is2/sensor/module_framework/ois/fimc_bu24218_factory.h#L18) [К] | нет | мал, риск средний: не выходить за заводские ±0x300 |
| Точное положение: защёлка 0x6060 (0 = X, 1 = Y), 16 бит в 0x6062 | там же, строка 237 [К] | только 8 бит из 0x6058 и 0x6059 | мал |
| Самопроверка гироскопа 0x6104, ответ 0x6105 | там же, в списке регистров [К] | нет | мал, смысл ответа не описан |
| Смысл 0x6040-0x6046 | [Motorola, строка 451](https://github.com/LineageOS/android_kernel_motorola_exynos9610/blob/lineage-20/drivers/media/platform/exynos/fimc-is2/sensor/module_framework/ois/fimc-is-ois-bu24218gwl.c#L451) зовёт их «Gyro output 1-4», 0x6058 и 0x6059 «Hall X, Y» [К] | читаем так же | масштаб не описан нигде |

- **Это даёт пункт 3 без руки человека:** ставим линзу в известные точки, снимаем неподвижную сцену и считаем пиксели на единицу.
  Рука нужна только для пункта 1. Программа внутри чипа у Motorola другая, поэтому сначала проверить, что режим 4 отвечает [П].
- Режимы 0x7B (предпросмотр), 0x03 (выдержка), 0x61 (видео) у Motorola те же, что у нас [К]. Перед сменой там центрируют линзу и ждут 100 мс.
- На 6T стабилизатор этим чипом включён и в [hakios-fajita](https://github.com/kiwiiiii-eth/hakios-fajita/blob/main/releases/v0.6-beta.md) [Д]; замеров пользы в описании выпуска нет.

## Источники
- [BU24218 в ядре Motorola: работа](https://github.com/LineageOS/android_kernel_motorola_exynos9610/blob/lineage-20/drivers/media/platform/exynos/fimc-is2/sensor/module_framework/ois/fimc-is-ois-bu24218gwl.c) и [заводская проверка](https://github.com/LineageOS/android_kernel_motorola_exynos9610/blob/lineage-20/drivers/media/platform/exynos/fimc-is2/sensor/module_framework/ois/fimc_bu24218_factory.c), GPL.
- [DT fajita, строка 1850](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/fajita.dtsi#L1850): питание 2,85 В, GPIO 40.
- [Характеристики OnePlus 6T](https://www.oneplus.com/uk/6t/specs): «OIS: Yes, EIS: Yes».
- [Обзор XDA](https://www.xda-developers.com/oneplus-6t-camera-review/): в каких режимах работала EIS.
- [Ядро OnePlus в LineageOS](https://github.com/LineageOS/android_kernel_oneplus_sdm845/tree/lineage-20/drivers/media/platform/msm/camera): каталог `cam_sensor_module`.
- [camera-kernel](../../patches/camera-kernel/README.md): дрожь линзы из-за сдвига калибровки и её причина.
