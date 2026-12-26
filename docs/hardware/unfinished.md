# Драйверы, которые не раскрывают железо

Снимок 26.12.2026. Разбивка сделана по [карте железа](README.md): из 94 строк 41 работает полностью. Ниже те, где железо умеет больше.
Подробности и источники на страницах модулей.

## Материал есть, можно дописать: 17

| Железо | Чего не хватает | Откуда взять | Страница |
|---|---|---|---|
| Экран S6E3FC2X01 | полный режим часов, самопроверка, HDR | [6T](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/dsi-panel-samsung_s6e3fc2x01.dtsi), [7 и 7T](https://github.com/LineageOS/android_kernel_oneplus_sm8150/tree/lineage-20/arch/arm64/boot/dts) | [display-panel](display-panel.md) |
| Контроллер экрана | видео отдельным слоем, сон при неподвижной картинке | ядро OnePlus, `sde_*` | [display-dpu](display-dpu.md) |
| Видеокодер | 10 бит, 4K60 двумя сеансами | ядро OnePlus, `msm_vidc` | [venus](venus.md) |
| Звуковой DSP | музыка без процессора | `sdm845-db845c.dts` в основном ядре | [audio-dsp](audio-dsp.md) |
| Микрофоны | второй микрофон в звонке | калибровка снята с телефона | [microphones](microphones.md) |
| Аудиокодек | 24 бита и Hi-Fi для наушников | ядро OnePlus, `wcd934x` | [audio-codec](audio-codec.md) |
| ISP, первая ступень | фронтальная и вторая камера, статистика | открытый `camera-kernel` Qualcomm | [camera-ife](camera-ife.md) |
| ISP, вторая ступень | 4K 30, шумодав по времени | свой драйвер `icp-ipe` | [camera-icp-ipe](camera-icp-ipe.md) |
| Аппаратный JPEG | драйвера нет | чужой драйвер, регистры сверить | [camera-jpeg-fd-lrme](camera-jpeg-fd-lrme.md) |
| Bluetooth | звонок 16 кГц | `QCA_CAP_WIDEBAND_SPEECH`, `hci_qca` | [bluetooth](bluetooth-wcn3990.md) |
| Накопитель | скорость HS-G3 | `ufs_qcom_freq_to_gear_speed` | [ufs](ufs.md) |
| Графика | вытеснение задач | код для серии 7 в `drm/msm` | [gpu](gpu.md) |
| Зарядка | повторный подбор тока (AICL) | ядро OnePlus, `smb2` | [charger](charger.md) |
| Компас | сохранение калибровки | реестр SLPI | [compass](compass.md) |
| Сенсорный экран | жесты при любом тёмном экране | ядро OnePlus, `synaptics_s3706` | [screen-off-gestures](screen-off-gestures.md) |
| Системный кэш | доля для видео | ядро OnePlus, `llcc` | [memory-cache](memory-cache.md) |
| Отладчик EUD | путь через U-Boot, узел в DT не нужен | опыт на OnePlus 6 | [debug-blocks](debug-blocks.md) |

## Упирается в закрытое или в плату
Свой код на CDSP (нужна подпись), поиск лиц и векторы движения (закрытые настройки), Dash (протокол и защиты), SPU (отключён OnePlus),
DisplayPort (на плате, вероятно, не разведён), звонки через Wi-Fi, KVM (место занято гипервизором Qualcomm), криптоблок QCE (роняет телефон), FM (антенна не подтверждена).

## С чего начать
Экран (часы во сне), музыка на DSP, второй микрофон в звонке: польза видна каждый день, материал уже собран.
