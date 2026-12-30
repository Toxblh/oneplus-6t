# Сенсор касаний: Synaptics S3706B

Коротко: 10 пальцев, работает. Не используются перчатки, фильтр краёв, карта ёмкости и жесты самой микросхемы во сне.

Метки: **[К]** код или DT, **[Т]** на телефоне 24.12.2026, **[Р]** репозиторий, **[Д]** документация, **[П]** предположение.

## Железо
S3706B, I2C 12, адрес 0x20, прерывание GPIO 125, сброс GPIO 99 [К, Т]. Прошивка в самой микросхеме, номер 2852315 [Т]. В DT OnePlus сетка электродов 15 x 30 [К].

## Драйвер
`drivers/input/rmi4/` (`rmi_i2c.c`, `rmi_f12.c`), открытый; прошивка закрытая. Функции на телефоне: F01, F12, F34, F54, F55 [Т]. Сверху `dt2w`.

## Возможности

| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Пальцы | не нашёл | 10 по обычным данным [П] | 10 слотов [Т] | - |
| Частота опроса | не нашёл | не нашёл надёжного числа | не измерено | нужен палец и счёт событий |
| Сила, размер пятна | размер, нажим 0-255 [Т] | нажим отключён при сборке [К] | оба отдаются [Т], нажим тут не сила, а пятно [П] | - |
| Перчатки | толстые [Д] | отключено при сборке, `SUPPORT_GLOVES_MODE` [К] | нет | код для S3706 нашёлся, см. ниже; на телефоне не проверен |
| Мокрый экран | «точно и с влагой» [Д] | в прошивке | в прошивке, не проверено | - |
| Перо 1 мм | есть [Д] | не нашёл | не проверено | - |
| Фильтр краёв (хват) | регистр F51 [К] | `tpedge_limit_enable` [К] | нет | код OnePlus есть, см. ниже; что стоит по умолчанию, не читали |
| Жесты во сне | в микросхеме [Д, К] | двойной и одиночный тап, V ^ < > O M S W, полосы, два пальца [К] | своих жестов нет: патч `0063` не установлен, в первой проверке жест не распознался; из сна будит любое касание, рисунки разбирает `dt2w`, пока телефон не спит [Р] | ядро не знает, что экран погас |
| Карта ёмкости | F54, 16 бит [К] | проверка на заводе [К] | функция видна [Т], драйвер выключен: `CONFIG_RMI4_F54` не задан [Т] | настройка ядра |
| Лицо у экрана (FaceDetect) | есть [Д] | в драйвере 6T нет [К] | нет | регистры видны в драйвере S3706 для других телефонов, см. ниже |
| Обновление прошивки | F34 [Т] | есть [К] | `CONFIG_RMI4_F34` не задан [Т] | и не нужно |

Мелочь: разрешение осей перепутано, ядро отдаёт 7 и 34 точки на мм вместо примерно 16 и 16 [Т]. Похоже, `rmi_f12_read_sensor_tuning()` считает миллиметры, поменяв электроды местами, и затирает числа из DT [К, П]. На касания не влияет, важно только программам, которые считают в миллиметрах.

## Чего не хватает драйверу
Нашёлся отдельный [драйвер S3706 от Oppo и OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sm8150/blob/lineage-20/drivers/input/touchscreen/oplus_touchscreen/Synaptics/S3706/synaptics_drivers_s3706.c) (дерево SM8150, 2019). Прошивка там другая, поэтому каждый адрес на 6T сначала прочитать, потом писать.

| Возможность | Готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Режим жестов, когда экран погас | [патч Wild OS для 6T](https://github.com/wildorigins/wildos-mobile/blob/53baaea94e7878c29f7b165989f9da66ba758f91/kernel/sdm845/patches/linux-7.2-sdm845/0005-Input-synaptics-rmi4-follow-the-panel-and-tap-to-wake.patch): сенсор следит за панелью | нет; `0063` (только на время сна) не установлен | дни, средний; рисунки `dt2w` перестанут работать |
| Палец на датчике в темноте | бит 0 в `0x042c`, коды `0x0F` и `0x1F`: [отпечаток](fingerprint.md) | нет | около 20 строк, средний |
| Чувствительность одиночного тапа | OnePlus пишет [четыре регистра](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/input/touchscreen/synaptics_driver_s3320.c#L3975-L4004), `0x0422-0x0425` = 01 1E 1E 32 | `0063` пишет только первый [К] | минуты; проверить, если двойной тап во сне срабатывает не всегда |
| Рисунки силами сенсора | [`gesture_judge`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/input/touchscreen/synaptics_driver_s3320.c#L1356-L1579), вид полосы в 25-м байте F51 | нет | дни, малый |
| Лицо у экрана | [включение](https://github.com/LineageOS/android_kernel_oneplus_sm8150/blob/lineage-20/drivers/input/touchscreen/oplus_touchscreen/Synaptics/S3706/synaptics_drivers_s3706.c#L857-L893): F51 data + 0x29; [ответ](https://github.com/LineageOS/android_kernel_oneplus_sm8150/blob/lineage-20/drivers/input/touchscreen/oplus_touchscreen/Synaptics/S3706/synaptics_drivers_s3706.c#L5549-L5577): data + 5, `0x81` близко, `0x83` и `0x85` тоже | нет | дни, средний: есть ли это в прошивке 6T, неизвестно. Мог бы заменить капризный датчик приближения в звонке [П] |
| Перчатки | [S3706](https://github.com/LineageOS/android_kernel_oneplus_sm8150/blob/lineage-20/drivers/input/touchscreen/oplus_touchscreen/Synaptics/S3706/synaptics_drivers_s3706.c#L605-L624): F12 control 23, бит `0x20`; в драйвере 6T [другой бит](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/input/touchscreen/synaptics_driver_s3320.c#L842-L890), `0x01` в `0x1F`, и он выключен при сборке | нет | часы, средний: два источника расходятся |
| Фильтр краёв | [код 6T](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/input/touchscreen/synaptics_driver_s3320.c#L5378-L5422): F51 control + 0x0A, бит 0, включён всегда | не читали | часы, малый |
| Помехи от зарядки | бит 5 в F01 control 0, [код](https://github.com/LineageOS/android_kernel_oneplus_sm8150/blob/lineage-20/drivers/input/touchscreen/oplus_touchscreen/Synaptics/S3706/synaptics_drivers_s3706.c#L895-L911) | бит в `rmi_f01.c` описан, никто не ставит [К] | часы; только если касания сбоят на кабеле |

В основном ядре ничего из этого нет. Там идёт только [серия для неоригинальных экранов](https://patchew.org/linux/20260324-synaptics-rmi4-v8-0-2168d2df68f5@ixit.cz/) (v8, март 2026, есть и v9), родному сенсору она не нужна.

## Для чего пригодится
Включение тапом, жесты, зимой перчатки, защита от ладони на краях. Карта ёмкости даёт форму касания: ладонь, ухо, капли.

## Что улучшить
1. Довести жест во сне (`0063`): в первой проверке не распознался, доработанный модуль во сне не проверен. Экономия: сенсор сейчас опрашивает экран на полной скорости и при погашенном экране, оценка 10-20 мВт [Р].
2. Перчатки: сперва прочитать оба регистра из таблицы. Завод режим не включал, возможны ложные касания; сбрасывается перезагрузкой.
3. Фильтр краёв: прочитать нынешнее значение, решать, если мешают ложные касания.
4. Измерить частоту опроса, когда владелец сам водит пальцем.
5. F54 включать только ради опытов. Прошивку сенсора не трогать.

## Источники
- [Драйвер OnePlus](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/drivers/input/touchscreen/synaptics_driver_s3320.c): жесты, перчатки, края, регистры S3706.
- [TouchscreenGestureConfig.h](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/include/touch/oneplus/TouchscreenGestureConfig.h): список жестов.
- [Пресс-релиз Synaptics, 2016](https://www.cnbc.com/2016/07/11/globe-newswire-synaptics-clearpad-s3706-touch-controller-offers-flagship-performance-low-power-consumption.html): перчатки, влага, перо, FaceDetect; частоты нет.
- [patches/dt2w](../../patches/dt2w/README.md), [жесты на погашенном экране](screen-off-gestures.md), [приближение](light-proximity.md).
