# Подъём телефона и шаги (OnePlus 6T, датчики SLPI)

Проверено на телефоне 23.12.2026. На 30.12.2026 `motiond` и `flip-silence` стоят и работают; шаги считаются, но точность с настоящей ходьбой не сверена.

- `see.py`: клиент датчиков Qualcomm SEE на чистом Python (QRTR, QMI SSC 400, protobuf). Без аргументов печатает, что объявляет SLPI;
  `see.py ТИП [Гц] [секунды]` показывает события.
- `motiond.py`, `motiond.service`: подъём → `KEY_WAKEUP`, шаги по дням. Всё считает SLPI, служба спит на сокете.
- `fix-registry.sh`: возвращает недостающие алгоритмы (`amd`, `tilt` и зависящие от них). Действует с загрузки SLPI, то есть **после перезагрузки**.

## Что объявляет SLPI
После `fix-registry.sh` и перезагрузки (проверено 2026-12-23, `see.py`) отвечают:

| Группа | Датчики |
|---|---|
| Железо | `accel`, `gyro`, `motion_detect`, `sensor_temperature` (lsm6ds3c), `mag` (ak0991x), `proximity`, `ambient_light`, `rgb` (TMD3702) |
| Движение | `pedometer`, `sig_motion`, `amd`, `rmd` (покой), `psmd`, `tilt`, `tilt_to_wake`, `multishake`, `basic_gestures`, `facing`, `bring_to_ear`, `device_orient`, `cmc`; OnePlus: `pickup`, `pocket`, `op_motion_detect` |
| Ориентация | `gravity`, `rotv`, `game_rv`, `geomag_rv`, `gyro_rot_matrix`, `fmv`, `gyro_cal`, `mag_cal` |

Событиями и потоком проверены железо, `gravity`, `rotv`, `game_rv`, `geomag_rv`, `fmv`, `pocket`, `rmd`, `device_orient`, `facing`.
`sig_motion`, `tilt`, `tilt_to_wake`, `cmc` запрос приняли и молчат: телефон лежал.

**Барометра нет.** `pressure` не объявлен, в `config/` и реестре нет его настроек, в `slpi.mbn` нет ни одного драйвера давления (bmp, lps, bme),
хотя драйверы стоящих датчиков там видны; в device tree и IIO его тоже нет. Нет и `step_detect`, `stationary_detect` (замена: `rmd`), влажности, Холла.

До исправления не было `amd`, `tilt` и всего, что от них зависит. Причина: droid-juicer распаковал `config/*.json` со временем 1970 года, SLPI
счёл их новыми и перечитал; `hw_platform` в `/sys/devices/soc0` нет, отбор по платформе не работает, и `sns_{amd,tilt}_sw_disabled.json`
(для soc 339/340) выключали датчики.

## Что подключено к системе
- Через `iio-sensor-proxy` идут свет, акселерометр, приближение, компас. Автояркость phosh включена (`../display`); автоповорот выключен замком ориентации (выбор владельца).
- **Компас пока врёт** (замер 23.12): поле 606 мкТл вместо 25-65, `mag_cal` отдаёт нули. Нужна «восьмёрка» рукой (см. «Проверка»).
  Калибровка живёт до перезагрузки: `hexagonrpcd` не даёт SLPI писать в реестр.
- `rgb` берёт `../truetone` напрямую, через `iio-sensor-proxy` он не идёт.

## Шаги на экране (`steps-ui/`)
Окно «Шаги» (`op6t-steps`, GTK4/libadwaita) и плашка в шторке phosh с числом за сегодня; нажатие открывает окно. Читают `steps.csv`, наружу ничего не идёт.

    cd steps-ui
    sudo install -m755 op6t-steps.py /usr/local/bin/op6t-steps
    sudo install -m644 ru.toxblh.Op6tSteps.desktop /usr/share/applications/
    sudo install -m644 ru.toxblh.Op6tSteps-symbolic.svg /usr/share/icons/hicolor/symbolic/apps/
    sudo gtk-update-icon-cache -f /usr/share/icons/hicolor
    gcc -shared -fPIC -O2 -Wall -o libphosh-plugin-op6t-steps.so phosh-steps.c $(pkg-config --cflags --libs gtk+-3.0 gio-unix-2.0 phosh-plugins)
    sudo install -m644 libphosh-plugin-op6t-steps.so op6t-steps.plugin /usr/lib64/phosh/plugins/

Затем добавить `op6t-steps` в `gsettings … mobi.phosh.shell.plugins quick-settings`. Phosh ищет плагины при запуске: плашка появится после
следующего входа. Откат: убрать `op6t-steps` из списка и удалить файлы. После большого обновления phosh плагин пересобрать.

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
- Плашка проверена вне оболочки: `libphosh` 0.59 в отдельном headless `phoc`; число меняется вслед за файлом, нажатие открывает окно. 24.12 видна и в самой шторке.
- 24.12.2026 не посчитано ни одного шага из примерно 2500. Шагомер SLPI спит, пока алгоритм `amd` не увидит движения, а тот застрял на «покое».
  Новый запрос запускает оба заново, поэтому `motiond` повторяет его при подъёме после минуты тишины и раз в 10 минут тишины. При повторе может пропасть
  до 30 с шагов. Повтор проверен по ответам `amd`, при ходьбе счёт пошёл (24.12), точность не сверена.
- Не проверено: точность шагов при ходьбе, счёт при погашенном экране, карман.
- Шаги рукой: `motiond steps`, 100 шагов вслух с погашенным экраном, постоять 40 с, снова `motiond steps`. Норма: +90…110.
- Компас рукой: держать запущенным `python3 /usr/local/lib/motiond/see.py fmv 10 40`, 20 с крутить телефон «восьмёркой» вдали от магнитов и чехла;
  корень из суммы квадратов трёх чисел должен стать 25-65.

## Батарея
Замер 2026-12-23, телефон лежит, по 30 с, два круга (`/sys/kernel/debug/qcom_stats/slpi`):

| Режим | SLPI бодрствует |
|---|---|
| без `motiond` | 0,05 / 0,06 % |
| только шагомер | 0,08 / 0,07 % |
| `motiond` целиком | 0,06 / 0,08 % |

Процессор: 66 мс за 23 минуты вместе с запуском, около 0,005 %. Ток акселерометра по его описанию 25 мкА, это порядка 0,05 мВт (оценка, не замер:
датчик тока батареи так мало не видит). При ходьбе расход не измерен.

Во сне (s2idle) подъём телефон не разбудит: у канала `IPCRTR` SLPI пробуждение выключено. Включать его
(`…5c00000.remoteproc:glink-edge.IPCRTR.-1.-1/power/wakeup`, правило по образцу `../sleep/82-modem-wakeup.rules`) не стал: будить начнут
все датчики, подписанные через `iio-sensor-proxy`, и пачки шагов. Не проверялось.

## Тишина переворотом (`flip-silence`)
Во время входящего телефон положили экраном вниз: `Silence` у «Телефона», звонок не сбрасывается. Наклон берётся у `iio-sensor-proxy`, датчик включён,
только пока звонит. Проверено 25.12.2026 на телефоне с поддельным звонком на отдельной шине D-Bus; живым звонком не проверено.

    sudo install -m755 flip-silence.py /usr/local/bin/flip-silence
    sudo install -m644 flip-silence.service /etc/systemd/user/
    sudo systemctl --global enable flip-silence   # со следующего входа; откат: disable
