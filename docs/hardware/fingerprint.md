# Отпечаток пальца под экраном: Goodix (gfp9508)

**30.12.2026:** телефон зависал сразу после загрузки приложения отпечатка. Модуль `qseecomtee` с одним постоянным буфером (`kernel/0068`) прошёл 88 кругов без зависаний, причина до конца не доказана: [разбор](../../patches/crashlog/README.md#30122026-зависания-на-экране-блокировки).

Коротко: работает, снимок и сравнение идут в защищённой зоне процессора. Скорость касания у нас не измерена; защита держится на правах root: устройство `/dev/tee0` закрыто для остальных.

Метки: [К] код, DT или заводской реестр датчиков, [Т] видно на телефоне 24.12.2026, [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
- Оптический датчик Goodix под панелью, зона 200x200 точек с началом (431, 1953) [К, Т]. Прошивка датчика 02.01.02.00033 [Т]. Точное имя кристалла не знаем: в DT `gf3626` означает образец драйвера, `gfp9508` это имя защищённого приложения.
- Питание L22 3,2 В, сброс GPIO 35, прерывание GPIO 121 [К]. Данные по SPI видит только TrustZone.
- Снимок освещает сам экран: чистый зелёный круг, полная яркость [Р].

## Драйвер
| Слой | Что | Открыт |
|---|---|---|
| Ядро | `goodix_fp_spi.c` (питание, сброс), `qseecomtee` (доступ к TrustZone); патчи 0005-0060 и 0068, не mainline | да |
| Службы | `qseecom-supplicant`, `libfprint` с `goodixqsee`, `fprintd`, `fp-spot` | да |
| Распознавание | приложение `gfp9508` и модель против подделок, из раздела vendor | нет |

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Скорость | не нашёл в даташите | 0,34 с по OnePlus [Д1]; в обзоре «до секунды и больше» [Д2] | владелец: «открывает сразу» [Р]; в секундах не измерено | - |
| Подготовка при блокировке | - | приложение загружено постоянно [П] | 0,6 с при живом `fprintd`, 2,8 с с запуском службы [Т] | загрузка приложения на каждое открытие |
| Узнавание | ложный допуск 0,002 %, «по слухам» [Д2] | - | свой 4 из 5, чужие 0 из 7 [Р] | выборка мала, вывода о стойкости нет |
| Число пальцев | - | 5 [П] | 5 (`GF_MAX_TEMPLATES`) [К] | - |
| Запись | - | - | 20 касаний (`nr_enroll_stages`) [К] | - |
| Дообучение после входа | да | да | да, как в заводском HAL [К] | - |
| Защита от подделки | оптика, плоская картинка | модель Goodix | та же модель [К] | глубины датчик не видит [П] |
| Пробуждение касанием | палец замечает **сенсорный экран**, см. ниже [К] | да | от датчика не будит (0060), касание видит тачскрин [К] | без `pocketd` тёмный экран не зажигает [Р]; жест «палец на датчике» у экрана не включаем |

## Безопасность
- Шаблоны лежат зашифрованными приложением [П], сравнение в TrustZone.
- Разрешение на запись пальца драйвер выписывает себе сам, постоянным паролем: кто открыл `/dev/tee0`, тот может записать палец мимо `fprintd` (так и сказано в `goodixqsee`) [К]. Права верные: `/dev/tee0`, `/dev/teepriv0`, `/dev/goodix_fp` открывает только root [Т]. Значит, root равен доступу к отпечатку. В Android запись привязана к PIN владельца.
- После 5 отказов phosh просит PIN [Р]. Отпечаток не расшифровывает диск и не должен.

## Для чего пригодится
Разблокировка, `sudo` и polkit, подтверждение в менеджере паролей.

## Что улучшить
1. **Измерить касание → вход** (20 раз по журналу) и только потом ускорять. Час.
2. Держать приложение загруженным между блокировками: минус 0,6 с после погасания и меньше загрузок, рядом с которыми телефон зависал. Дни, риск: оно зависало примерно после 11 инициализаций [Р].
3. Отпечаток для `sudo` и polkit: пример PAM готов. Час, риск мал.
4. Запись, привязанная к PIN: неделя, польза при нынешнем доступе root мала. Не советую.

## Кто замечает палец на тёмном экране (разобрано 26.12.2026)
**Прошивка сенсорного экрана Synaptics S3706**, не Goodix и не SLPI. Код ядра OnePlus открыт [К]:
1. Блок отпечатка пишет 1 в `tp_gesture_touch_hold`, драйвер ставит бит 0 регистра `0x2c` на странице 4 (полный адрес `0x042c`): [`touch_hold_en`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/input/touchscreen/synaptics_driver_s3320.c#L3946-L3973).
   Право писать туда дано службе отпечатка: [genfs_contexts](https://github.com/LineageOS/android_device_oneplus_sdm845-common/blob/lineage-20/sepolicy/vendor/genfs_contexts#L15), [hal_fingerprint_device.te](https://github.com/LineageOS/android_device_oneplus_sdm845-common/blob/lineage-20/sepolicy/vendor/hal_fingerprint_device.te#L20).
2. При погасшем экране сенсор ждёт жеста, его прерывание будит телефон (`enable_irq_wake`): [suspend](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/input/touchscreen/synaptics_driver_s3320.c#L6243-L6252). Палец на зоне даёт код `0x0F`, снятый `0x1F`,
   там же, где двойной тап (`0x000A`): [`gesture_judge`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/input/touchscreen/synaptics_driver_s3320.c#L1461-L1490). Где зона, решает прошивка: координат драйвер ей не передаёт [К].
3. Драйвер зовёт [`gf_opticalfp_irq_handler`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/oneplus/drivers/input/fingerprint/goodix/gf_spi.c#L688-L709): сообщение «палец опущен» закрытому HAL и запрет сна на 10 с.
4. Экран зажигает круг, ядро шлёт HAL «картинка готова» ([`UI_READY`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/oneplus/drivers/input/fingerprint/goodix/gf_spi.c#L785-L800)), только потом снимок. Кто именно включает круг, в открытом коде не видно: закрытые HAL и SystemUI [П].

Своё прерывание Goodix OnePlus тоже держит пробуждающим, но событие пальца приходит от сенсорного экрана [К]. SLPI лишь запрещает: датчик `pocket` через
[`proximity_state`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/oneplus/drivers/input/fingerprint/goodix/gf_spi.c#L655-L676) выключает прерывание Goodix в кармане.

## Чего не хватает драйверу
| Возможность | Готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Палец на датчике будит из сна | шаги 1-3 выше; `rmi_f12.c` с нашим `0063` уже читает тот же регистр жеста | `0063` знает только `0x03` и `0x10` | около 20 строк: бит `0x042c` и код `0x0F` дают `KEY_WAKEUP`. Дни, риск средний: ложные пробуждения в кармане, расход не измерен. На телефоне не проверено |
| То же без сна, экран просто погашен | [патч Wild OS](https://github.com/wildorigins/wildos-mobile/blob/53baaea94e7878c29f7b165989f9da66ba758f91/kernel/sdm845/patches/linux-7.2-sdm845/0005-Input-synaptics-rmi4-follow-the-panel-and-tap-to-wake.patch) для 6T: сенсор следит за панелью и сам входит в режим жестов. Коды только двойного и одиночного тапа, `0x0F` нет | сенсор работает в полном режиме, жесты считает `dt2w` | дни; рисунки `dt2w` перестанут работать |
| Полная яркость HBM под палец | [патч Wild OS](https://github.com/wildorigins/wildos-mobile/blob/53baaea94e7878c29f7b165989f9da66ba758f91/kernel/sdm845/patches/linux-7.2-sdm845/0004-drm-panel-s6e3fc2x01-fingerprint-HBM.patch) | обычный максимум подсветки | не нужно: в помещении [20 из 20 и без HBM](https://github.com/andmike1968/fajita-fingerprint#key-findings) (чужая проверка), на солнце не проверено |

После пробуждения останется задержка: в темноте phosh отпускает сканер и берёт его снова 1-2 с [Р].
Оговорка Wild OS: после сна сенсор [сообщал сброс вместо касания](https://github.com/wildorigins/wildos-mobile/blob/53baaea94e7878c29f7b165989f9da66ba758f91/packages/wild-shell/debian/changelog#L303-L305), и они смотрят, кто разбудил телефон.

## Источники
- Чужие работы по 6T: [andmike1968](https://github.com/andmike1968/fajita-fingerprint), [wrobelda, протокол и драйвер](https://github.com/wrobelda/goodix-fp-spi-linux/tree/master/docs), [Wild OS, порт `gf_spi`](https://github.com/wildorigins/wildos-mobile/blob/53baaea94e7878c29f7b165989f9da66ba758f91/kernel/sdm845/patches/linux-7.2-sdm845/0002-misc-goodix-oneplus-fp-OnePlus-6T-optical-fingerprint-sensor.patch): касание ему сообщает программа.
- [Д1] [Пресс-релиз OnePlus](https://www.oneplus.in/press-releases/unlock-the-speed-with-the-oneplus-6t): «Taking just .34 seconds to unlock».
- [Д2] [Android Central](https://www.androidcentral.com/how-improve-fingerprint-recognition-oneplus-6t): «anywhere up to a second or more», 0,002 %, датчик на 1,6 мм под экраном, Goodix «вероятно».
- Репозиторий: [отпечаток](../../patches/fingerprint/README.md), [драйвер libfprint](../../patches/fingerprint/libfprint/0003-goodixqsee-Add-driver-for-Goodix-in-display-sensors-.patch), [проверено рукой](../human-checks.md).
