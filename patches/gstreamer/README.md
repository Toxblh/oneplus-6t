# GStreamer: видео больше не вешает галерею

`0001-v4l2-no-deadlock-on-seek-after-the-end.patch`: к `gst-plugins-good` 1.28.10. После конца ролика перемотка или повтор вешали программу намертво: `gst_v4l2_buffer_pool_flush()` держит
замок пула и вызывает `streamoff()`; освобождённый там буфер шлёт `group-released`, обработчик зовёт `qbuf`, а тот ждёт тот же замок.
Патч не пускает этот сигнал на время `streamoff()`.

Сборка на телефоне одного модуля (целый rpm требует Qt), в `sys/v4l2` нужен только он:
```sh
meson setup b -Dauto_features=disabled -Dv4l2=enabled -Dv4l2-gudev=enabled -Dbuildtype=release && ninja -C b
install -Dm755 b/sys/v4l2/libgstvideo4linux2.so -t ~/.local/share/gstreamer-1.0/plugins/
```
Папка пользователя важнее системной, проверка: `gst-inspect-1.0 v4l2h264dec | grep Filename`. Откат: удалить файл.
После обновления GStreamer собрать заново.

Стоит файлом в папке пользователя. Проверено 24.12.2026: до правки зависание 3 раза из 3, после 28 действий из 28 (повтор, перемотка, конец ролика) на тестовом ролике и на снятом камерой.
Установленная пара с `gallery-ppp/0002` прогнана вместе: тоже 28 из 28.

Не исправлено: телефон уснул во время проигрывания, ядро написало `vcodec0_gdsc status stuck at 'off'` при пробуждении. Декодер после этого работал.
