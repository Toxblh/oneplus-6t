# Малые блоки камеры: JPEG, лица (FD), LRME

Коротко: в чипе есть аппаратный JPEG и поиск лиц, у нас не работает ни один. LRME (поиск движения) запущен опытным драйвером. JPEG можно поднять по чужому открытому драйверу той же версии блока. LRME не использовал и Android на 6T.

Метки: **[К]** код, DT или таблицы заводских файлов, **[Т]** на телефоне 24.12.2026 (op6t1), **[Р]** наш репозиторий, **[Д]** документация, **[П]** предположение.

## Железо

| Блок | Адрес | Версия и частота | Прерывание |
|---|---|---|---|
| JPEG, кодер | 0xac4e000 | 4.2.0 [К: `cam_jpeg_enc_hw_info_ver_4_2_0.h`], 600 МГц | 474 |
| JPEG, DMA (масштаб) | 0xac52000 | 600 МГц | 475 |
| FD, лица | 0xac5a000 | ядро 4.1, обёртка 1.2, 400-600 МГц; **до 35 лиц** за кадр [К: `cam_fd_hw_v41.h`] | 462 |
| LRME, векторы движения | 0xac6b000, 200–400 МГц, прерывание 476: [DT второй ревизии SDM845](https://android.googlesource.com/kernel/msm/+/e1e85fa160463d8c5e55c58c1806668e9740a117/arch/arm64/boot/dts/qcom/sdm845-v2-camera.dtsi#462) [К], у нас 2.1 [Т]. Раньше тут ошибочно стояло «узла нет»: смотрели DT первой ревизии | такты есть в `camcc-sdm845.c`, до 400 МГц [К] | - |

Своей прошивки у блоков в DT и коде ядра не видно [К].

## Драйвер
В основном ядре драйверов для SDM845 нет; в DT телефона узлов нет [Т], тактовые в `camcc-sdm845` есть [К]. Ядерная часть открыта в ядре OnePlus: `cam_jpeg`, `cam_fd`, `cam_lrme` [Д]. Настройки FD и отбор лиц закрыты: `fdconfig*.bin`, `libcamxfdengine.so`, `libcamxfdalgov7.so` [К: список файлов].
**Для JPEG есть открытый кодер V4L2 на рассмотрении** (Atanas Filipov, [v8, 10.11.2026](https://patchwork.linuxtv.org/project/linux-media/cover/20261110163909.78085-1-atanas.filipov@oss.qualcomm.com/)): заявлен для SM8250 и SC7280, привязка v1 называла версию блока **4.2.0, ту же, что у нас** [Д, К]. SDM845 в нём не назван. На 26.12.2026 в ядро не вошёл [К: в linux-next каталога `jpeg` нет].

## Возможности

| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| JPEG | скорость не нашёл | аппаратный [К: DT включён], есть и программный `libop_jpeg` | процессор, `libjpeg` в camera-ppp [К] | драйвер |
| Поиск лиц | 35 лиц [К]; «ускоренный поиск лиц» [Д] | кадр 3A по лицу, портрет, улыбка [Д, П] | нет вовсе | драйвер, формат настроек, выход FD из IFE |
| Векторы движения | - | не использовался: узла нет [К] | движение считает процессор по RAW [Р] | питание и адрес не подтверждены |

## Для чего пригодится
JPEG: быстрая серия, MJPEG для веб-камеры по USB. Лица: экспозиция и фокус по лицу, рамка в видоискателе.

## Что улучшить
1. **Лица без блока FD**: малая сеть на процессоре раз в 10 кадров или на CDSP ([cdsp.md](cdsp.md)). Заметная польза: лицо против света не тёмное. Труд средний.
2. **JPEG по чужому драйверу: работает на телефоне с 27.12.2026**, замеры в [patches/jpeg](../../patches/jpeg/README.md) [Т]. Прежняя запись: узел DT с адресом и тактами выше, проверить совпадение регистров. Труд средний, риск средний. Выигрыш невелик: снимок занимает 3-6 с из-за сложения кадров, а не сжатия [Р, П]. Брать, если понадобится веб-камера MJPEG.
3. FD: **работает на телефоне с 27.12.2026** опытным драйвером, замеры в [patches/camfd](../../patches/camfd/README.md) [Т]. Раньше стояло «не стоит, нужны закрытые настройки»: неверно, регистры настройки есть в старом открытом драйвере `camera_v2/fd` [К].
4. LRME: **работает на телефоне с 27.12.2026** опытным драйвером, замеры в [patches/lrme](../../patches/lrme/README.md) [Т]. Раньше стояло: возможно. Карта регистров и подача кадров открыты (`cam_lrme` в ядре msm), прошивка не нужна. Настройки поиска приходят из закрытой библиотеки, раскладка результата не описана. На железе не пробовали.

## Чего не хватает драйверу (сверено 26.12.2026)

| Возможность | Где есть готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Аппаратный JPEG | [драйвер, 3500 строк](https://patchwork.linuxtv.org/project/linux-media/patch/20261110163909.78085-5-atanas.filipov@oss.qualcomm.com/). Семь его регистров управления (версия, сброс, пуск, прерывания, размер) стоят там же, где в [заголовке 4.2.0 OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/media/platform/msm/camera/cam_jpeg/jpeg_hw/jpeg_enc_hw/cam_jpeg_enc_hw_info_ver_4_2_0.h) [К]; остальные сверить не с чем, в ядре OnePlus их нет | нет | средний: узел DT, такты, питание и SMMU для SDM845 |
| Масштаб перед JPEG | отдельный блок DMA, [запуск в ядре OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/media/platform/msm/camera/cam_jpeg/jpeg_hw/jpeg_dma_hw/jpeg_dma_core.c) [К]; открытый драйвер масштаб не умеет [Д] | нет | не нужен, это делает GPU |
| Лица, FD | [ядерная часть](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/media/platform/msm/camera/cam_fd/fd_hw_mgr/fd_hw/cam_fd_hw_core.c) открыта [К], настройки распознавания закрыты | нет | мешают закрытые данные |

Ограничения драйвера JPEG по словам автора: стороны кратны 16, без масштаба. Проверен с GStreamer `v4l2jpegenc` на RB5 и RB3 Gen2 [Д].

## Источники
- [Привязка JPEG, v1](https://lkml.rescloud.iu.edu/hypermail/linux/kernel/2606.1/11915.html): версия 4.2.0; SM8250, QCM6490, SM8550. [Обсуждение v4](https://lkml.iu.edu/2607.1/03216.html): спор о месте узла в DT, SM8250.
- [sdm845-camera.dtsi](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/sdm845-camera.dtsi) и [sdm670-camera.dtsi](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/sdm670-camera.dtsi): узлы, адреса, такты.
- [cam_fd_hw_v41.h](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/media/platform/msm/camera/cam_fd/fd_hw_mgr/fd_hw/cam_fd_hw_v41.h): 35 лиц, версии.
- [Листок Snapdragon 845](https://www.qualcomm.com/content/dam/qcomm-martech/dm-assets/documents/qcomm_4743_845productbrief_may2018.pdf): «accelerated face detection».
