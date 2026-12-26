# Зарядка: SMB2 внутри PMI8998

**25.12.2026: предел 80 % стоит на op6t1** (пороги 75 и 80), зарядка встала на 79 %. Питание мимо батареи не проверено. Ниже состояние до этого.

Коротко: заряжает так же, как OxygenOS без Dash: до 1,8 А со входа и до 1,95 А в батарею. Предел 80 % и работа от кабеля мимо батареи написаны, ждут ядра op6t2.

Метки: **[К]** код или DT, **[Т]** видно на телефоне 24.12.2026 (ядро op6t1), **[Р]** записано в репозитории, **[Д]** документация, **[П]** предположение.

## Железо
Импульсный зарядник SMB2, блок `charger@1000` в PMI8998 (SPMI, адрес 2). Он сам делит ток между телефоном и батареей. Прошивки нет.

## Драйвер
`qcom_smbx`, `drivers/power/supply/qcom_smbx.c`, открытый. В ALT вариант из sdm845-mainline: в батарею 1,95 А, в torvalds 1 А [К][Д]. Программы: `charge-limit` (температура и PD, работает [Т]), `op6t-charge` (уведомление).

## Возможности

| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Ток со входа (ICL) | 4,8 А, шаг 25 мА (`v1_params.usb_icl` в ядре OnePlus; `smb_set_current_limit`) [К] | 1,8 А [К][Д] | сетевая 1,8 А, порт ПК 0,5, CDP 1,5 А (`smb_status_change_work`) [К] | намеренно как у завода |
| Ток в батарею (FCC) | 4,5 А (`v1_params.fcc`) [К] | 1,95 А [К][Д] | 1,95 А, регистр 0x1061 = 4e [Т] | предел батареи по заводу |
| Напряжение батареи | 3,4875..4,92 В, шаг 7,5 мВ [К] | 4,40 В | 0x7a = 4,4025 В [Т]; на шаг выше, исправлено в op6t2 [Р] | |
| Quick Charge 2/3 | чип умеет (HVDCP) [К] | выключен ядром `HVDCP_EN_BIT` = 0 [К] | выключен [К], 0x1362 = 19 [Т] | не нужен: ток батареи тот же |
| AICL, подбор тока под слабый адаптер | есть | включён, старт с нуля [К] | включён, 0x1380 = 47 [Т]. Периодический повтор в `smb2_init_seq` не включён, хотя интервал 3 с задан [К] | после просадки ток может не вернуться до переподключения [П] |
| Зоны температуры | аппаратный JEITA (0x1090 = 1f [Т]) | 8 зон, до 53 °C [К] | программа меняет ток входа раз в 20 с; по зонам OxygenOS в `charging/0003` [Р] | op6t2 |
| Предел заряда 80 % | бит `CHARGING_ENABLE_CMD` (0x1042) [К] | не нашёл | **нет**; в `0003` пороги `charge_control_*_threshold` [К] | op6t2, проверка |
| Питание мимо батареи | да: заряд выключен, вход работает (разные регистры 0x1042 и 0x1340) [К] | не нашёл | **нет**, в `0003` так устроен предел [К]; на телефоне не испытано | op6t2 |
| Вход DC (беспроводная) | 6 А (`dc_icl`) [К] | нет в характеристиках [Д] | - | не разведён |

Осторожно: запись «Unknown» в `status` зарядника ставит `USBIN_SUSPEND`. Это **обратное**: телефон работает от батареи при вставленном кабеле [К].

## Для чего пригодится
Телефон на док-станции или как сервер живёт у кабеля годами: предел 80 % бережёт батарею, а питание мимо неё убирает нагрев.

## Что улучшить
1. Проверить `charging/0003` на op6t2: предел 80 %, ток батареи около нуля при вставленном кабеле, зоны температуры. Часы, риск средний. Высший приоритет.
2. Включить повтор AICL: одна строка в `smb2_init_seq`. Риск низкий; сначала увидеть просадку на слабом адаптере.
3. Во сне `0003` не работает: спящий телефон может перешагнуть 80 %. Лечится остановкой заряда перед сном.
4. Поднимать вход до 2,4 А (`charging/0001`) **не стоит**: выше завода, выигрыш мал.

## Чего не хватает драйверу (сравнено 26.12.2026)
Железо раскрыто не до конца, но материал есть почти на всё: код OnePlus открыт, а основное ядро за осень 2026 починило несколько ошибок.

| Возможность | Где есть готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Верное «здоровье» батареи | [основное ядро](https://patchwork.kernel.org/series/1144372/): проверять биты по одному | `smb2_get_prop_health` сравнивает весь регистр; стоит рядом другой бит, и перегрев виден как «Good» [К]. В `kernel-next` из этой серии взяты только сторож и напряжение [К] | минуты, низкий |
| Сообщать, что заряд закончился или встал | [основное ядро](https://patchwork.kernel.org/series/1178954/), прерывание `chg-state-change` | нет ни в драйвере, ни в DT [К]: состояние на экране может отставать [П] | час, низкий |
| Включать заряд после выбора программного управления | [основное ядро](https://patchwork.kernel.org/series/1178701/) | порядок старый [К]; на Moto X4 заряд не шёл после долгого fastboot до переподключения кабеля | минуты, низкий |
| Повтор AICL после просадки | [OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-21/drivers/power/supply/qcom/smb-lib.c#L6869); [замеры на PM660](https://github.com/sprout-mainline/linux/pull/7): без повтора 450 мА вместо 800 | нет [К] | час, низкий |
| Ток в тёплой батарее | [разбор на OnePlus 6](https://github.com/charioxai/chariox/pull/2475): чип сам вычитает 1 А (0x1092 = 28) | в зоне 45..53 °C `0003` ставит 875 мА, минус 1 А выходит ноль [П]. Сверить на 6T: 0x1092 и 0x100a | минуты на чтение, затем одна запись; средний |
| Защита от обратного тока в кабель | [OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-21/drivers/power/supply/qcom/smb-lib.c#L5303) | нет [К] | день, средний |
| Предел времени (10 ч) и «полная» по току и напряжению | [OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-21/drivers/power/supply/qcom/smb-lib.c#L6236), [там же](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-21/drivers/power/supply/qcom/smb-lib.c#L7135) | только сам чип [К] | часы, низкий |
| Напряжение заряда из программы | [патч, проверен на 6T](https://patchwork.kernel.org/series/1252762/), ещё не принят | меняет только `0003` по зонам [К]. Автор пишет: после снижения бит перенапряжения висит до перезагрузки | час, средний |
| `charge_behaviour`: не заряжать, но питаться от кабеля | [sdm845-mainline, !149](https://gitlab.com/sdm845-mainline/linux/-/merge_requests/149) | то же делает предел 80 % из `0003` | не нужно |
| Режим хранения (ship mode) | [OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-21/drivers/power/supply/qcom/smb-lib.c#L3404) | нет | не нужен |

## Источники
- [../../patches/charging/README.md](../../patches/charging/README.md): замеры и патчи.
- [qcom_smbx.c, основное ядро](https://raw.githubusercontent.com/torvalds/linux/master/drivers/power/supply/qcom_smbx.c): 1 А, порогов заряда нет и там.
- [fajita.dtsi, LineageOS](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-21/arch/arm64/boot/dts/qcom/fajita.dtsi): 1,8 А, 1950 мА, `disable-pd`.
- [sysfs-class-power](https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-class-power): смысл порогов заряда.
- Таблица `v1_params`: `qpnp-smb2.c` ядра OnePlus (локальная копия).
- [qcom_smbx.c, основное ядро с историей](https://github.com/torvalds/linux/blob/master/drivers/power/supply/qcom_smbx.c), [smb-lib.c](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-21/drivers/power/supply/qcom/smb-lib.c) и [qpnp-smb2.c](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-21/drivers/power/supply/qcom/qpnp-smb2.c) OnePlus.
- [Замеры на OnePlus 6](https://github.com/Pinniped-OS/packages/issues/44): ядро 6.16 против 7.3, ток и предел входа.
