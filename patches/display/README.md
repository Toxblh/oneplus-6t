# Экран: яркость, HBM, цвет, ночной свет, DC dimming (OnePlus 6T)

**23.12.2026: собрано, на экране ни разу не показано.** Ядро с 0066 на телефоне не загружалось, phosh op6t3 не запускался.
Проверено на телефоне: ядро op6t1 даёт `GAMMA_LUT_SIZE=1024`, значит ночной свет и DC dimming возможны; пакеты op6t3 собраны, `rpm -U --test` чист.

| Файл | Что |
|---|---|
| `kernel/0066-…` | `hbm`, `aod`, `color_mode` в драйвере панели; ложится после `../kernel/0065` |
| `phosh/phosh-0.59-brightness.patch` | плавная автояркость, HBM на солнце, DC dimming; spec в `../aod/phosh/` (op6t3) |
| `op6t-display.conf` | tmpfiles: права группе `video`, цвет после перезагрузки. Уже стоит, без 0066 ничего не делает |

## Узлы ядра
Каталог `/sys/class/backlight/ae94000.dsi.0/device/`. Последовательности взяты из DT ядра OnePlus.

- `hbm` 0/1: ярче обычного максимума. Ядро само выключает его через 2 минуты после последней записи и вместе с панелью.
- `aod` 0/10/50: экономичный режим панели для часов, см. `../aod/`. Заменяет модуль `op6t_panel_aod`; вместе не загружать.
- `color_mode`: `default` (таблица mainline, как сейчас), `oneplus` (заводская по умолчанию), `srgb`, `p3`, `native` (без преобразования).
  Это отображение цветов в самой панели, видео и GPU оно не нагружает. Попробовать: `echo srgb > color_mode`.
  Трёхмерные таблицы QDCM из vendor не перенести: блок GAMUT в mainline-драйвере DPU не описан.

## Phosh
- **Автояркость** в phosh уже была: 9 ступеней с гистерезисом. Рывки давал шаг раз в 150-400 мс; теперь 33 мс при той же длительности, до 4 с.
  Ползунок при автояркости сдвигает её на постоянную величину.
- **HBM**: автояркость включена, подсветка дошла до максимума, датчик показал больше 7000 люкс. Выключение ниже 5000 люкс, при сдвиге ползунка вниз,
  батарее от 45 °C (снова с 42) и при приглушении. Показывает ли датчик под стеклом 7000 люкс, неизвестно: проверить на солнце.
- **DC dimming**, по умолчанию выключен: `gsettings set mobi.phosh.shell.brightness dc-dimming true`. Ниже уровня 260 панель стоит на 260,
  темнеет картинка (порог OnePlus, их таблица совпадает с гаммой 2,2). Цена: ступеньки в тёмных полутонах. Пока палец на датчике
  отпечатка, фон становится светлее; часы AOD темнее заданного.
- **Ночной свет** есть в phosh и работает через gamma. Плитка добавлена в быстрые настройки; сам он выключен, 2700 K, от заката до рассвета.

## Установка (после загрузки op6t2)
phosh op6t3 сам не будит экран пальцем, это делает `pocketd`: ставить вместе.

    cd ~/agent-display/rpms && sudo rpm -Uvh *.rpm
    sudo systemctl --global enable pocketd; sudo systemctl restart phrog

Откат: `sudo systemctl --global disable pocketd; cd ~/rpmbuild-fp/RPMS; sudo rpm -Uvh --oldpackage aarch64/{phosh,libphosh,phosh-devel}-0.59.0-alt1.op6t2.*.rpm noarch/phosh-data-0.59.0-alt1.op6t2.*.rpm; sudo systemctl restart phrog`.
Права: удалить `/etc/tmpfiles.d/op6t-display.conf`. Плитка: `gsettings set mobi.phosh.shell.plugins quick-settings "$(cat ~/agent-display/backup/quick-settings.txt)"`.
