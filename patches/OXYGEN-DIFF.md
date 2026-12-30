# OnePlus 6T: что OxygenOS делает через железо, а у нас нет (23.12.2026)

На телефоне ничего не менял, разделы монтировал ro,noload. На ноутбуке новые клоны: `$S/hwaudit/{k,dc,df}` (ядро OnePlus, LineageOS common и fajita), `v/` (выборка из vendor_b), `ml/` (исходники mainline). vendor_a и system_a не сравнивал.
Метки: **[Ф]** видел на телефоне или в коде, **[П]** предположение. Ничего из предложенного не испытано.
«fajita.dtsi» ниже: `$S/hwaudit/k/arch/arm64/boot/dts/qcom/fajita.dtsi`. «7.1-dev»: ветка `sdm845/7.1-dev` в gitlab.com/sdm845-mainline/linux, с деревом ALT её не сверял.

## Что с тех пор сделано (30.12.2026)
Таблицы ниже это снимок 23.12, графа «У нас» в них тоже на тот день.

| Пункт | Сейчас |
|---|---|
| Сила вибрации | предел 2,09 В и торможение стоят: [haptics](haptics/README.md) |
| zram | настроен: [system](system/README.md) |
| Карман | `dt2w` спрашивает датчик; `pocketd` готов, но выключен: [pocket](pocket/README.md) |
| Регион Wi-Fi | страна берётся из сети: [wifi](wifi/README.md) |
| Видеокодеки | работают, 4K и 10 бит тоже: [video](video/README.md) |
| Гарнитура через USB-C | плата с ключами на GPIO, без FSA4480; драйвер написан, в рабочем ядре его нет: [usb-headset](usb-headset/README.md) |
| HBM, цвет, DC dimming | стоят, глазами не проверены: [display](display/README.md) |
| Часы на погашенном экране | работают, телефон под ними спит: [aod](aod/README.md). Панель и так была в командном режиме |
| Температура корпуса | зона и пороги есть: [thermal](thermal/README.md) |
| Жесты по тёмному экрану | O, V, L рисуются, пока телефон не спит: [dt2w](dt2w/README.md) |
| Шаги, подъём, переворот | работают через прямой запрос к SLPI: [motion](motion/README.md) |
| OIS | драйвер есть: [camera-kernel](camera-kernel/README.md) |
| ISP Spectra | свои драйверы IFE и IPE работают, вывод в разделе D неверен: [isp](isp/README.md), [icp](icp/README.md) |
| Глубокий сон | работает, около 12 мА: [sleep](sleep/README.md) |
| Звонок через Bluetooth-гарнитуру | патчи есть, в рабочем ядре их нет: [bt-headset](bt-headset/README.md) |
| Dash, PD выше 5 В, ICE, FM, keymaster | не делали |

## Главное (23.12)
1. **Вибрация, вероятно, идёт с завышенным напряжением**: наш драйвер доходит до 3,6 В, в DT OnePlus стоит 2,088 В.
2. **Аналоговая гарнитура через USB-C**: железо есть, вывод `patches/minor/README.md` §6 («разъёма нет, вред нулевой») неполон.
3. **HBM, цветовые режимы и AOD**: команды панели известны целиком, это правка одного драйвера.

## A. Лёгкое: userspace или настройка
| Возможность | OxygenOS | У нас | Чего не хватает | Труд / польза |
|---|---|---|---|---|
| Сила вибрации | fajita.dtsi:1105: `vmax-mv=2088`, sine, 4255 мкс, brake 3-3-3-3 | [Ф] драйвер `qcom_spmi_haptics` работает, 4255 мкс совпадает, brake 3-3-2-1. [Ф, 7.1-dev, `spmi_haptics` ~753-770] `vmax=116+3480*mag/100` при mag 0..255, ограничение 3596 мВ. Из формулы: 2088 мВ уже при ~22 % силы, потолок при ~39 %. `max-haptic-strength`=1.0 | Для пробы `gsettings set org.sigxcpu.feedbackd max-haptic-strength 0.22`; правильно: предел vmax в драйвере | минуты / высокая |
| zram | `fstab.qcom`: zram 1 ГиБ | [Ф] swap 0, `CONFIG_ZRAM=y`, zram0 не настроен | unit или zram-generator | минуты / высокая (снимает и запрет на большие сборки) |
| Защита от пробуждения в кармане | LineageOS `pocketmode`, датчик приближения | [Ф] `HasProximity=true`, но `dt2w` его не читает (пробел записан в его README) | проверка близости в `dt2w.py` | часы / средняя |
| Регион Wi-Fi | страна берётся из сети (`gCountryCodePriority=1`) | [Ф] global RU, но phy0 `US: DFS-FCC`; каналы 12-13 и 100-128 отключены, 52-64 no-IR | понять, откуда US (board-файл или regd ath10k) | часы / средняя. [П] связь с потерями на канале 52 не доказана |
| Видеокодеки venus | OMX: H.264, HEVC, VP8, VP9, MPEG2; кодирование H.264, HEVC, VP8 | [Ф] `/dev/video12` (enc) и `video13` (dec), те же форматы, элементы gst `v4l2h264dec/enc` и др. есть, у chromium флаги включены | проверить, что браузер и камера их реально берут; пригодится для видео в camera-ppp | часы / высокая |
| Точка доступа, P2P | hostapd, Wi-Fi Direct | [Ф] phy умеет AP, P2P-GO, 2 managed + 2 AP; `dnsmasq` стоит | испытать | минуты / средняя |
| Кодеки Bluetooth | SBC, AAC, aptX, aptX HD, LDAC, с выгрузкой в DSP | [Ф] в PipeWire есть SBC, AAC, aptX, LDAC, mSBC, LC3 | только проверка с наушниками; выгрузки в DSP нет, кодирует CPU | минуты / средняя |
| Шифрование через ICE | `fstab.qcom`: `fileencryption=ice` | [Ф] ICE v3.1.75 найден, AES-256-XTS, 32 слота, `FS_ENCRYPTION_INLINE_CRYPT=y`. Корень не зашифрован, в ext4 нет флага `encrypt` | fscrypt с `inlinecrypt` для /home; нужны tune2fs и копия данных | дни / высокая при потере телефона, есть риск для данных |

## B. Device tree или небольшой патч
| Возможность | OxygenOS | У нас | Чего не хватает | Труд / польза |
|---|---|---|---|---|
| Гарнитура и переходник 3,5 мм через USB-C | Два варианта плат: FSA4480 на i2c se7, адрес 0x42 (fajita.dtsi:418), либо ключи usb_sw = PMI8998 GPIO10, ldo_sw = PMI8998 GPIO6, mbhc_sw = TLMM 36, hp_sw = TLMM 103. Порядок: `techpack/audio/asoc/sdm845.c`, `cc_audio_adapter_detect_callback` | [Ф] `i2c@89c000` disabled, узла FSA нет. Модуль `fsa4480` собран и умеет `TYPEC_MODE_AUDIO`; порт PMIC в mainline читает Ra/Ra; в UCM есть Headphones/Headset | Для FSA: узел DT и связь с коннектором. Для GPIO: маленький typec-mux. Ещё пороги `qcom,mbhc-*`. Какая плата здесь, неизвестно | 1-3 дня / высокая |
| HBM (яркость на солнце) | `/sys/class/drm/card0-DSI-1/hbm`; `dsi-panel-samsung_s6e3fc2x01.dtsi:207`: `53 E0`, `51 03 FF` плюс B7; выкл. `53 20` | [Ф] в mainline и 7.1-dev всегда `53 20`, управления нет, максимум 1023 | sysfs или свойство в `panel-samsung-s6e3fc2x01.c`, автоматика по датчику света. Патчей в рассылках не нашёл | 1-2 дня / высокая. Нагрев и выгорание: ограничить время |
| Цвет sRGB / P3 / wide | узлы `native_display_*_mode`; таблицы `B1 …` там же, :425-:470 | [Ф] одна таблица B1 зашита при включении | там же, вместе с HBM | +полдня / средняя |
| Температура корпуса | `pa1_therm`, канал 0x50 PM8998, порог 65 °C (fajita.dtsi:2221) | [Ф] такой зоны нет; у зон CPU нет cooling-maps (намеренно, LMh, см. `minor/`), у GPU есть | канал ADC и thermal-zone в DT | день / средняя |
| Двойной тап в самом сенсоре S3706 | исследует координатор | | | |

## C. Нужен драйвер или заметная разработка
| Возможность | OxygenOS | У нас | Чего не хватает | Труд / польза |
|---|---|---|---|---|
| AOD (часы на тёмном экране) | узел `aod`; команды `53 22/23`, `CD 02`, `12`, 10 и 50 нит (:274-:345) | [Ф] у OnePlus панель в командном режиме, наш драйвер в видеорежиме (`MIPI_DSI_MODE_VIDEO_BURST`) | командный режим, затем LP-состояние и поддержка в phosh. [П] сам командный режим может сберечь заряд. Старая заготовка: коммит `46061632` в ветке `bluetooth-hfp-6.10` | недели / средняя |
| DC dimming | `dimlayer_bl_en`: затемнение слоем при постоянной яркости | нет | затемнение в композиторе или CTM | дни / низкая-средняя |
| Жесты по тёмному экрану (O, M, S, W, стрелки, один тап) | `/proc/touchpanel/*_enable`; `dc/touch/include/TouchscreenGestureConfig.h` | нет | та же база, что двойной тап в сенсоре | после него / средняя |
| Датчики SSC: шаги, подъём, резкое движение, наклон | `etc/sensors/config/sns_{pedometer,smd,amd,tilt,tilt_to_wake}.json` | [Ф] `ssccli` знает только proximity, light, accelerometer, magnetometer, compass | протокол в libssc. По прежним записям алгоритмы SEE не поднимались (реестр) | 1-2 недели / средняя |
| OIS основной камеры | fajita.dtsi:1850: питание L21, GPIO 40; в драйвере OnePlus `ROHM_BU24218GWL_OIS.h`, загрузка `.prog/.coeff` | [Ф, 7.1-dev] описано только питание, драйвера нет | драйвер и прошивка; в проверенных каталогах vendor_b файлов прошивки не видно | недели / средняя, сначала фокус и видео |
| Звонок через Bluetooth-гарнитуру | HFP, звук в DSP по SLIMbus | [П] голос идёт в ADSP, маршрута к BT нет | DAI SLIMBUS_7 и маршрут q6voice. Начато: `73c5bee6` (second SLIMBus controller) в `bluetooth-hfp-6.10` | недели / высокая с гарнитурой |
| Глубокий сон SoC | cxsd/aosd | [Ф] оба Count 0 за 6,5 ч; `psci: failed to set PC mode: -3` | поиск, кто держит CX; см. `sleep/` | недели / очень высокая |

## D. Нереалистично или не нужно
- **Dash 5 В / 4 А**: железо есть (MCU 0x26, `/dev/dash`, закрытый `dashd`), разобрано в `charging/`. Недели и риск для батареи.
- **PD выше 5 В**: PD работает, но sink-pdos только 5 В / 3 А. Без Dash сток даёт те же 1,8 А и HVDCP не включает.
- **ISP Spectra (IPE/BPS)**: нужен закрытый CamX; у нас CAMSS с приёмом RAW и SoftISP. Поддержки в mainline не нашёл.
- **FM-радио**: файлы (`init.qti.fm.sh`, `radio-iris.c`) общие для Qualcomm, работу на 6T они не доказывают; mainline-драйвера не нашёл.
- **Keymaster/Gatekeeper**: QSEECOM TEE уже загружает приложения (`gfp9508`), но клиента keymaster для Linux нет; для диска хватит ICE.
- **ANC наушников**: в HAL включён `anc_headset`; без гарнитуры смысла нет.
- **Буст 2,8 ГГц**: оставить выключенным, см. `minor/`.

## E. Нет самого железа на 6T
- **Светодиод уведомлений**: LPG disabled, `/sys/class/leds` только две вспышки; узлы red/green/blue в init.oem.rc общие. Тема feedbackd fajita мигает вместо него вспышкой.
- **USB 3 и DisplayPort**: контроллер ограничен high-speed, PHY только USB2, mainline прямо пишет «device only supports USB2». `sde_dp` в DT OnePlus [П] остаток от эталонной платы.
- **Второй громкий динамик**: включён один усилитель TFA9894 (0x34), второй (max98927) disabled.
- Беспроводная зарядка, ToF, awinic haptic: тоже общие строки init.oem.rc, в DT fajita их не искал отдельно.

## F. По признакам уже есть
- TFA9894 принимает `tfa98xx.cnt`, `tfa_dev_start success`.
- Вспышка: 2 диода, до 1,5 А. Hall: `SW_LID`. OTG: `dr_mode=otg`, роли dual, VBUS описан.
- Wi-Fi 2x2 (антенны 0x3), power save включён, WoWLAN есть. GPU 257-710 МГц, big до 2,65 ГГц.
- Свет, приближение, акселерометр и компас отдаются через iio-sensor-proxy.

## Проверить не удалось
- **Вариант платы гарнитуры**: нужен включённый `i2c@89c000` и чтение адреса 0x42, то есть новый DTB и перезагрузка.
- Напряжение вибрации не измерял; установленный модуль с исходником 7.1-dev не сверял.
- Venus, OTG, точку доступа, Bluetooth-звук и фонарик не запускал.
- Wideband в BT, скорость 5 ГГц, наличие FM-тракта и антенны не проверены.
- Patchwork API отвечал 401, вики postmarketOS не нашлась: «патчей не нашёл» значит «не нашёл в поиске и в проверенных файлах», а не «их нет».

## Предлагавшийся порядок (23.12, пройден)
Сила вибрации → zram → проверка venus → близость в dt2w → HBM и цвет одним патчем панели → гарнитура USB-C (сначала узнать вариант платы).

Ссылки: [драйвер панели](https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/panel/panel-samsung-s6e3fc2x01.c), [fsa4480](https://github.com/torvalds/linux/blob/master/drivers/usb/typec/mux/fsa4480.c), [haptics 7.1-dev](https://gitlab.com/sdm845-mainline/linux/-/blob/sdm845/7.1-dev/drivers/input/misc/qcom-spmi-haptics.c), [ядро OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845), [libssc](https://codeberg.org/craftyguy/libssc)