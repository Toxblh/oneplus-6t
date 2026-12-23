# Подъём телефона и шаги (OnePlus 6T, датчики SLPI)

Проверено на телефоне 2026-12-23, ядро op6t1.

- `see.py`: клиент датчиков Qualcomm SEE на чистом Python (QRTR, QMI SSC 400, protobuf). Без аргументов печатает, что объявляет SLPI;
  `see.py ТИП [Гц] [секунды]` показывает события.
- `motiond.py`, `motiond.service`: подъём → `KEY_WAKEUP`, шаги по дням. Всё считает SLPI, служба спит на сокете.
- `fix-registry.sh`: возвращает недостающие алгоритмы (`amd`, `tilt` и зависящие от них). Действует с загрузки SLPI, то есть **после перезагрузки**.

## Что объявляет SLPI
Есть и отвечают: `accel`, `gyro`, `mag`, `motion_detect` (lsm6ds3c), `proximity`, `ambient_light`, `rgb` (TMD3702), `pedometer`, `rmd`,
`bring_to_ear`, `facing`, `basic_gestures`, `multishake`, `aont` (Qualcomm), **`pickup`, `pocket`, `op_motion_detect`, `device_orient`** (OnePlus).

Нет: `amd`, `sig_motion`, `step_detect`, `tilt`, `tilt_to_wake`, `gyro_cal`, `mag_cal`, `gravity`, `rotv`, `game_rv`, `geomag_rv`.

Причина (видно, если спросить у SLPI датчик `registry`): `sns_amd.enabled` и `sns_tilt.enabled` там 0, а в файле на диске 1.
droid-juicer распаковал `config/*.json` со временем 1970 года, SLPI счёл их новыми и перечитал; `hw_platform` в `/sys/devices/soc0` нет, отбор
по платформе не работает, и `sns_{amd,tilt}_sw_disabled.json` (для soc 339/340) перебивают настройку.
Что от `amd` зависят остальные отсутствующие, это предположение, его проверит перезагрузка.

## События
Запрос 514 без тела (513 с частотой у `pedometer` даёт ошибку).
| Датчик | Событие | Данные |
|---|---|---|
| `pickup` | 1028 | три float, первый 1 = поднят, 0 = нет; второй код причины (0, 2, 255), смысл не выяснен |
| `pocket` | 1027 | три float, первый 1 = в кармане (по коду LineageOS; у нас видели только 0) |
| `pedometer` | 775, затем 1028 | шаги нарастающим итогом с момента запроса |
| `proximity` | 769 | поле 1: 1 = закрыт |

## Как работает motiond
- `pickup` = 1 при погашенном экране включает датчик приближения, ответ приходит за 45-50 мс. Открыт: экран зажигается. Закрыт: ждём 1 с
  (телефон достают из кармана), потом датчик выключается. Постоянно приближение не работает: у него ток 1 мА.
- Шаги SLPI копит и отдаёт пачкой раз в 30 с. Файл `/var/lib/motiond/steps.csv` (`дата,шаги`), сутки по часовому поясу телефона.
- Настройки в unit: `MOTION_LIFT=0`, `MOTION_STEPS=0`, `MOTION_BATCH_S`, `MOTION_PROX_S`.

## Установка и откат
    sudo install -D -m755 see.py /usr/local/lib/motiond/see.py
    sudo install -m755 motiond.py /usr/local/bin/motiond
    sudo install -m644 motiond.service /etc/systemd/system/
    sudo systemctl daemon-reload && sudo systemctl enable --now motiond
    sudo sh fix-registry.sh          # откат: sudo sh fix-registry.sh undo, затем перезагрузка

Откат службы: `sudo systemctl disable --now motiond`. Проверка логики без железа: `motiond --selftest`.

## Проверка
- Живой подъём со стола 05:56:52: `pickup` через 1,4 с после первого движения, через 0,1 с после него панель включилась, кнопку не нажимали.
  Удары по столу без подъёма срабатывания не дали.
- Не проверено: шаги при ходьбе, карман, наборы датчиков после `fix-registry.sh`.
- После перезагрузки: `python3 /usr/local/lib/motiond/see.py`; в первой строке не должно быть `amd`, `tilt`. Датчики экрана и компас проверить как обычно.

## Батарея
Процессор: около 90 мс на запуск, затем 1-2 мс за три минуты. Ток акселерометра по его описанию 25 мкА; расход SLPI отдельно не измерен.

Во сне (s2idle) подъём телефон не разбудит: у канала `IPCRTR` SLPI пробуждение выключено. Включать его
(`…5c00000.remoteproc:glink-edge.IPCRTR.-1.-1/power/wakeup`, правило по образцу `../sleep/82-modem-wakeup.rules`) не стал: будить начнут
все датчики, подписанные через `iio-sensor-proxy`, и пачки шагов. Не проверялось.
