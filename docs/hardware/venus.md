# Видеокодек Venus (AR50, HFI 4xx)

**25.12.2026: VA-API** больше не смазывает движение и отдаёт кадр GPU кодеру без копии. Один кадр 906x1964: 7,8 мс на 533 МГц, 11,2 на 330; быстрее железо не умеет. См. [video](../../patches/video/README.md).

Коротко: аппаратное кодирование и декодирование работают через V4L2 и VA-API. Не используются 10 бит при записи. 4K60 с 26.12 пишется двумя сеансами.

Метки: **[К]** код или DT, **[Т]** на телефоне 24.12.2026, **[Р]** репозиторий, **[Д]** документация, **[П]** предположение.

## Железо
`aa00000`, два ядра (`vcodec0`, `vcodec1`), до 533 МГц, общий предел 3110400 макроблоков/с (4096x2160@90) [К: `sdm845_res_v2`; то же в драйвере Qualcomm].

## Драйвер
`drivers/media/platform/qcom/venus/`, открытый; прошивка `venus.mbn` закрытая. Узлы `qcom-venus-encoder` и `-decoder` [Т]. Программы: GStreamer `v4l2h264dec`, `v4l2h265enc`, ffmpeg `*_v4l2m2m`; VA-API через `msm_drv_video.so`.
Новый драйвер **iris** в основном ядре SDM845 пока не знает [К], но [набор от 18.12.2026](https://patchwork.linuxtv.org/project/linux-media/cover/20261218-iris-sc7180-v1-0-2600d5dd35b2@oss.qualcomm.com/) его добавляет: оба ядра, та же прошивка 5.2, проверено на плате RB3 [Д]. Последние три патча автор пометил «не вливать», они ждут чужой набор. Пока остаёмся на venus.

## Возможности

| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Декодер | H.264, HEVC, VP8, VP9, MPEG-2 [К] | те же [К] | те же [Т], совпадение кадров проверено, кроме MPEG-2 [Р] | AV1 нет в железе |
| Размер | 4096x4096 по таблице, 36864 макроблока в кадре [К] | 4096x2304 [К] | 4096x4096 объявлено [Т]; декодер 4K не измерен | - |
| Скорость декодера | 2073600 мб/с: 4K60 [К], «4K60 10 бит» [Д] | 1080p до 240, 4K60 [К] | 1080p 111 к/с при 200 МГц [Р]; op6t1 считает поток 30-кадровым и теряет кадры 1080p60 [Р] | `video/kernel/0006`, не загружался |
| Декодер, 10 бит | HEVC Main10, VP9 профиль 2 [К] | есть | работает через VA-API [Р] | HDR на экран не выводится |
| Кодер | H.264, HEVC, VP8 [К] | те же и HEIC [К] | те же три [Т] | - |
| Скорость кодера | 1036800 мб/с на сеанс (4K30) [К]; «4K60», 1080p240, 720p480 [Д] | 4K60, 1080p240, 720p480 [К] | 4K30: 37 к/с на ядро; 4K60: 49-52; 1080p240: 188-202 [Р, op6t2] | один сеанс на двух ядрах не ускоряется; два сеанса складываются |
| Кодер, 10 бит | Main10, P010 и TP10 [К: `hfi_platform_v4.c`], «10 бит HDR» [Д] | Main10 в драйвере [К] | **нет**: на вход только NV12, `venc_formats[]` [К, Т] | формат P010 не добавлен |
| Метаданные HDR10 | есть [К] | есть | ручки CLL и mastering есть [Т], без 10 бит бесполезны | то же |
| B-кадры | 1 подряд [К], до 1080p60 [К: драйвер Qualcomm] | те же пределы [К] | ошибка сеанса 100e [Р] | см. ниже |
| Битрейт | 120 Мбит/с, пик 160 [К] | 120 [К] | 160 объявлено [Т] | - |
| Постоянное качество (CQ) | HEVC [К] | HEVC [К] | драйвер отвечает ERANGE [Р] | ошибка в драйвере, см. «Чего не хватает» |
| Поворот, размытие в кодере | HEVC, VP8 [К] | не нашёл | нет | нет кода |
| Оценка движения (TME) | отдельный режим кодера, векторы [К: драйвер Qualcomm] | внутренний | нет | нет кода и описания формата |
| Сжатый вход UBWC | кодер принимает [К] | есть | декодер отдаёт Q08C [Т], кодер только NV12 [Т] | нет формата на входе |

## Для чего пригодится
Запись камеры и экрана, просмотр без нагрева, браузер, видеозвонки. 10 бит: запись HLG с большим запасом в небе и тенях.

## Что улучшить
1. **HEVC 10 бит**: добавить P010 на вход `venc.c`. Прошивка по таблице умеет, экрану это не нужно, нужно камере. Труд средний, риск средний: размеры буферов, на них уже ловили сбой IOMMU.
2. **Загрузить `video/kernel/0002-0007`**: 4K без сбоев, 1080p60 без потерь, перемотка. Код готов (0006 и 0007 не проверены), ждёт устойчивого ядра.
3. **4K60 двумя сеансами** через группу кадров. По замерам хватает (2 x 37). **Сделано 26.12 в camera-ppp 0040.** Тепло и пропускная способность камеры тоже.
4. **B-кадры**: ядро посылает прошивке «не больше 4» (`NUM_B_FRAMES_MAX`), а её предел 1; драйвер OnePlus этого свойства не шлёт [К]. Возможно, дело в этом [П]. Труд малый, выигрыш в битрейте скромный.
5. Проверить VA-API в браузерах. TME не трогать: описания формата нет.

## Чего не хватает драйверу (сверено 26.12.2026)

| Возможность | Где есть готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Постоянное качество (CQ), HEVC | причина ERANGE: в [`venc_ctrls.c`](https://github.com/torvalds/linux/blob/master/drivers/media/platform/qcom/venus/venc_ctrls.c#L443-L449) верхний предел меню CBR (1), а CQ это 2; в `hfi_cmds.c` качество отправляется только для 6xx. Ошибка есть и в основном ядре [К]. [Драйвер OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/media/platform/msm/vidc/hfi_packetization.c#L1261-L1274) шлёт то же свойство [К] | не работает | **малый**, несколько строк; примет ли прошивка, не проверено |
| HEVC 10 бит | [iris для HFI Gen1, 05.12.2026](https://patchwork.linuxtv.org/project/linux-media/cover/20261206-b4-iris-gen1-10bit-v1-0-a01a8b901ce1@oss.qualcomm.com/): P010 и QC10C на входе, размеры буферов для 10 бит [Д]; форматы в [msm_venc.c](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/media/platform/msm/vidc/msm_venc.c#L1329-L1349) [К] | нет | средний: перенести в venus или перейти на iris |
| Сжатый вход UBWC | вход QC08C уже есть в iris [К]; NV12_UBWC в [msm_venc.c](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/media/platform/msm/vidc/msm_venc.c#L1287-L1293) [К] | только NV12 | средний; меньше нагрузка на память [П] |
| Два ядра на разные сеансы | в [наборе iris](https://patchwork.linuxtv.org/project/linux-media/cover/20261218-iris-sc7180-v1-0-2600d5dd35b2@oss.qualcomm.com/) сеанс идёт на менее занятое ядро [Д, К] | маска обоих ядер, `video/kernel/0001` [Р] | вместе с iris |
| Поворот в кодере | свойство прошивки в [драйвере OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/media/platform/msm/vidc/hfi_packetization.c#L1487) [К] | нет, поворот пишется в файл или делает GPU [П] | средний, польза мала |

**Перейти на iris сейчас рано, но следить стоит.** По замерам автора декодер не хуже venus: H.264 78 из 135, HEVC 131 из 147 на SDM845, у venus на SC7180 77-80 и до 133 [Д].
Мешает другое: HEVC Main10 на SC7180 не играет или роняет прошивку (у нас через venus играет), патчи для SDM845 не для слияния, а кодер автор проверил только `v4l2-compliance` [Д].
VP8 добавляет [ещё один набор](https://patchwork.linuxtv.org/project/linux-media/cover/20261213-iris-vp8-v3-0-5ad9bb1e08a8@oss.qualcomm.com/).

## Источники
- [msm_vidc_platform.c](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/drivers/media/platform/msm/vidc/msm_vidc_platform.c): предел нагрузки, B-кадры, TME.
- [media_codecs_vendor.xml](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/configs/media_codecs_vendor.xml): размеры и частоты, которые Android объявляет для этих телефонов.
- [Листок Snapdragon 845](https://www.qualcomm.com/content/dam/qcomm-martech/dm-assets/documents/qcomm_4743_845productbrief_may2018.pdf): 4K60 10 бит на запись и показ, 1080p240, 720p480.
- [Список чипов iris](https://raw.githubusercontent.com/torvalds/linux/master/drivers/media/platform/qcom/iris/iris_probe.c), [кодер в основном ядре](https://raw.githubusercontent.com/torvalds/linux/master/drivers/media/platform/qcom/venus/venc.c): P010 нет и там.
- [patches/video](../../patches/video/README.md), [её патчи](../../patches/video/kernel/README.md), [план камеры](../camera-plan.md).
