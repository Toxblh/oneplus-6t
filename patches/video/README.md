# Аппаратное видео (venus) на OnePlus 6T

venus это stateful V4L2 M2M: `/dev/video12` кодер (H.264, HEVC, VP8), `/dev/video13` декодер
(H.264, HEVC, VP8, VP9, MPEG-2). Ядро менять не понадобилось.

**Состояние на 23.12.2026: работа прервана, телефон забрали.** Замеров скорости, качества и ЦП ещё нет.

## Что есть
- GStreamer: у `v4l2*dec/enc` ранг 257, у программных 256, у VP9 и HEVC так же [проверено `gst-inspect`].
  Менять ранги не нужно. Берут ли их проигрыватели на деле, не проверено.
- `0001-qcom-va-driver-venus-sdm845.patch`: VA-API для venus. Основа nyanmisaka/libva-v4l2-qcom
  (драйвер для Iris, тот же stateful API). Venus сам умеет выдавать кадры в порядке декодирования.
  Декодер потребовал узнавания `qcom-venus` и запаса в 32 буфера. Кодер: нет `PREPEND_SPSPPS_TO_IDR`,
  `S_PARM` только на OUTPUT, обрезку надо задавать после последнего `S_FMT` (иначе 1088 строк вместо 1080).
  - [проверено] декодерная часть собрана на телефоне, `vainfo` показывает H.264, HEVC Main/Main10, VP9 0/2
    (декодирование) и H.264, HEVC Main (кодирование).
  - [не проверено] ни одного кадра через VA-API ещё не прошло; правки кодера проверены только компилятором.

Другие прослойки: `super617/venus-vaapi-driver` (SM8150, то же поколение HFI 4xx) умеет только H.264,
это запасной вариант. `libva-v4l2-request` работает только со stateless.

## Кому что нужно
| программа | путь | откуда известно |
|---|---|---|
| Livi, Showtime, Clapper | GStreamer `v4l2*dec` | ранги; фактом не проверено |
| Firefox 162 | сначала VA-API, затем `*_v4l2m2m` из ffmpeg | строки в `libxul.so`, Mozilla bug 1833354 |
| Chromium 156 (ALT) | только VA-API: декодера V4L2 stateful в сборке не видно | строки в исполняемом файле |
| mpv | `--hwdec=vaapi` или `v4l2m2m-copy` | не проверено |

Без VA-API Chromium на телефоне остаётся с программным декодированием, хотя флаги в `/etc/chromium/default` есть.

## Продолжить на телефоне
Образцы, сборка и gbm-заголовок лежат в `~/agent-video/`. Каждый шаг до 3 минут, под `flock /tmp/op6t.lock`.
0. `sudo apt-get install ffprobe` (один пакет, нужен test-enc.sh).
1. Скопировать `test-*` в `~/agent-video`, обновить `qcom-va` этим патчем, собрать (под `/tmp/op6t-build.lock`):
   `PKG_CONFIG_PATH=~/agent-video/dev/usr/lib64/pkgconfig meson setup build --prefix=/usr -Dlibdir=lib64
   -Dcdsp_vpp=disabled -Dvulkan_vpp=disabled -Dgpu_copy=enabled -Dv4l2_symlink=false && ninja -j4 -C build`
2. `python3 test-dec.py samples/*`: суммы кадров аппаратного и программного декодера, скорость, ЦП.
3. `bash test-enc.sh samples/h264-1080p60.mp4` (и 2160p30): SSIM, число кадров, высота 1080.
4. `LIBVA_DRIVERS_PATH=$PWD/qcom-va/build LIBVA_DRIVER_NAME=qcom bash test-va.sh samples/h264* samples/hevc* samples/vp9*`
5. Только если 4 совпало: `sudo install -m755 qcom-va/build/qcom_drv_video.so /usr/lib64/dri/msm_drv_video.so`.
   Откат: удалить этот файл.
6. `bash test-who.sh 5 livi файл` и то же для showtime, clapper, firefox, chromium: кто открыл `video13`.
   Включает экран и звук, нужен человек.

`libgbm-devel` через apt не ставить отдельно: тянет обновление mesa. Поэтому заголовок взят из пакета вручную.

## Запись видео для camera-ppp (по коду, не запускалось)
Конвейер: RAW с CAMSS (dmabuf) → дебайер, цвет и стабилизация шейдером → рисование в dmabuf входа кодера (NV12)
→ `/dev/video12` → `h264parse`/`h265parse` → `mp4mux`. Это уже устройство `src/video.c`, отличия venus от Hantro:
- узел ищется по имени `enc-h264`, а у venus оно `qcom-venus-encoder`;
- вход выровнен: шаг строки 128, высота 32. Для 1080p цветность начинается с `stride * 1088`, а в коде `stride * FH`;
- нужен `VIDIOC_S_SELECTION` (OUTPUT, CROP, 1920x1080) после последнего `S_FMT`, иначе в кадре 1088 строк;
- `PREPEND_SPSPPS_TO_IDR` нет, заголовки повторяет `HEADER_MODE_JOINED_WITH_1ST_FRAME` (стоит по умолчанию);
- HEVC: `V4L2_PIX_FMT_HEVC` на CAPTURE и `h265parse`; B-кадры не включать;
- вход кодера только NV12, 8 бит.
Готового NV12 от камеры нет: ISP в CAMSS не используется, дебайер целиком на GPU. Предел записи, вероятно,
задаст он, а не кодер (в драйвере предел 4096x2160 при 90 к/с на все потоки). Не измерено.

## Поставлено на телефон для проверок
`ffmpeg libavdevice63 libcdio-paranoia libva-utils mpv libXScrnSaver libXpresent libluajit libmujs1 libsixel1 showtime
clapper libclapper libmicrodns`. Откат: `apt-get remove` по этому списку. Плюс каталог `~/agent-video`.
