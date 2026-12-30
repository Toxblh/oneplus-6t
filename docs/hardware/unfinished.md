# Драйверы, которые не раскрывают железо

Снимок 30.12.2026. Разбивка сделана по [карте железа](README.md): из 94 строк 44 работают полностью. Ниже те, где железо умеет больше.
Подробности и источники на страницах модулей.

## Материал есть, можно дописать: 17

| Железо | Чего не хватает | Откуда взять | Страница |
|---|---|---|---|
| Экран S6E3FC2X01 | полный режим часов (патч `0068` собран, не измерен), самопроверка, HDR | [6T](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/dsi-panel-samsung_s6e3fc2x01.dtsi), [7 и 7T](https://github.com/LineageOS/android_kernel_oneplus_sm8150/tree/lineage-20/arch/arm64/boot/dts) | [display-panel](display-panel.md) |
| Контроллер экрана | видео отдельным слоем, сон при неподвижной картинке | ядро OnePlus, `sde_*` | [display-dpu](display-dpu.md) |
| Микрофоны | второй микрофон в звонке: патч есть, не испытан | `audio/kernel/0008` | [microphones](microphones.md) |
| Аудиокодек | Hi-Fi для наушников, 24 бита на запись | ядро OnePlus, `wcd934x` | [audio-codec](audio-codec.md) |
| ISP, первая ступень | фронтальная и вторая камера | открытый `camera-kernel` Qualcomm | [camera-ife](camera-ife.md) |
| Аппаратный JPEG | работает опытный драйвер; нет в приложении, только 4:2:0 | [patches/jpeg](../../patches/jpeg/README.md) | [camera-jpeg-fd-lrme](camera-jpeg-fd-lrme.md) |
| Векторы движения LRME | карта глубин работает; камера её не берёт, при загрузке не ставится | [patches/lrme](../../patches/lrme/README.md) | [camera-jpeg-fd-lrme](camera-jpeg-fd-lrme.md) |
| Громкая связь в звонке | стоит с 30.12.2026, нужен живой звонок | `audio/kernel/op6t1/0001` | [call-audio](call-audio.md) |
| Наушники 3,5 мм через USB-C | ключ не перенесён на рабочее ядро | [usb-headset](../../patches/usb-headset/README.md) | [audio-usb-c](audio-usb-c.md) |
| Bluetooth | звонок через гарнитуру на рабочем ядре, потом 16 кГц | [bt-headset](../../patches/bt-headset/README.md) | [bluetooth](bluetooth-wcn3990.md) |
| Накопитель | скорость HS-G3: патч готов, нужна копия диска | [patches/ufs](../../patches/ufs/README.md) | [ufs](ufs.md) |
| Графика | вытеснение задач | код для серии 7 в `drm/msm` | [gpu](gpu.md) |
| Зарядка | повторный подбор тока (AICL) | ядро OnePlus, `smb2` | [charger](charger.md) |
| Компас | сохранение калибровки | реестр SLPI | [compass](compass.md) |
| Сенсорный экран | жесты при любом тёмном экране | ядро OnePlus, `synaptics_s3706` | [screen-off-gestures](screen-off-gestures.md) |
| Системный кэш | доля для видео | ядро OnePlus, `llcc` | [memory-cache](memory-cache.md) |
| Отладчик EUD | путь через U-Boot, узел в DT не нужен | опыт на OnePlus 6 | [debug-blocks](debug-blocks.md) |

## Дописано с 26.12
Видеокодер (10 бит, 4K60 двумя сеансами, постоянное качество), вторая ступень ISP (4K 30 и 60 с шумодавом по времени), статистика ISP, поиск лиц FD (на живых лицах не проверен), часы во сне. Музыка на DSP рассмотрена и не взята: проигрыватели отдают уже разжатый звук.

## Упирается в закрытое или в плату
Свой код на CDSP (нужна подпись), Dash (протокол и защиты), SPU (отключён OnePlus),
DisplayPort (на плате, вероятно, не разведён), звонки через Wi-Fi, KVM (место занято гипервизором Qualcomm), криптоблок QCE (роняет телефон), FM (антенна не подтверждена).

## С чего начать
Громкая связь в звонке: стоит, нужен звонок с человеком. Второй микрофон: код написан и выключен, нужен звонок с человеком.
