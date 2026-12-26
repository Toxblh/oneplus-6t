# ADSP как звуковой процессор

Коротко: весь звук телефона идёт через ADSP. Микширование работает. Умение DSP самому декодировать музыку, пока процессор спит, в коде есть, но не включено.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026 (ядро op6t1), [Р] наш репозиторий, [Д] документация, [П] предположение. Про сам процессор и его сон: [ADSP и SLPI](adsp-slpi.md).

## Железо
Hexagon в SDM845, прошивка `adsp.mbn` версии `ADSP.HT.4.1` [Т]. Соединён с кодеком по SLIMbus, с динамиком по QUAT_MI2S, с Bluetooth по второму SLIMbus, есть порты USB и DisplayPort [К: `q6dsp-lpass-ports.c`].

## Драйвер
`sound/soc/qcom/qdsp6/`: `q6asm` (потоки), `q6adm` и `q6routing` (маршруты), `q6afe` (порты), `q6voice` ([звонки](call-audio.md)). **Открытый, прошивка закрытая.** Фирменные обработчики DSP читает через `hexagonrpcd-adsp-rootpd` [Т].

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Потоков одновременно | предел прошивки не нашёл | больше тридцати PCM [Д1] | 6 общих и 1 голосовой [Т]; в драйвере до 8 (`MAX_SESSIONS`) [К] | хватает, программы сводит PipeWire |
| Формат потока | - | до 384 кГц, 32 бита, 8 каналов заявлено [Д2] | вход 192 кГц, 24 бита, 8 каналов; запись 48 кГц, 24 бита, 4 канала [К: `q6asm-dai.c`]; на выходе 48 кГц, 16 бит | `sdm845_be_hw_params_fixup` |
| **Декодирование в DSP** (compress offload) | MP3, FLAC, AAC, ALAC, APE, WMA и другие | заявлено 14 форматов [Д2] | код для MP3, FLAC, WMA, ALAC, APE есть [К: `q6asm_dai_compr_get_caps`], устройства нет [Т: `/proc/asound/devices`] | в DT нет `is-compress-dai`; в плате DB845c на том же чипе он есть [К] |
| Музыка без пауз между песнями | да [Д3] | да | в коде есть [К] | то же |
| Малая задержка | отдельный режим DSP | `audio-ull-playback`, MMAP, объявлен `audio.pro` [Д1, Д4] | период кратен 480 кадрам (**10 мс**), режим обычный `LEGACY_PCM_MODE` [К: `q6asm-dai.c`]; настроено 480 и 2880 кадров, 60 мс [Р] | драйвер |
| Обработка музыки (Dirac, эквалайзер, объём) | в DSP и на процессоре | Dirac, AudioSphere [Д5] | нет: `NULL_COPP_TOPOLOGY` [К] | закрыто; замена: фильтры PipeWire |
| Распознавание фразы в ADSP | до 8 сеансов [Д6] | да | нет: драйвера LSM в `sound/soc/qcom` нет [К] | драйвер и закрытая модель |

## Для чего пригодится
Долгая музыка с погашенным экраном, звонки, игры и инструменты с малой задержкой.

## Что улучшить
1. **Декодирование в DSP**: добавить в DT `is-compress-dai` и `direction` одному из `dai@N`, как в `sdm845-db845c.dts`. PipeWire на телефоне уже умеет: `pw-cat` знает «ALSA Compress-Offload API», модуль `api.alsa.compress.offload.sink` есть [Т]. Труд: день на опыт, нужны dtb и перезагрузка. Оговорки: обычные плееры так играть не умеют, громкость придётся менять в кодеке, а выигрыш появится лишь когда процессор сможет спать под музыку. Сначала померить расход, до этого не внедрять.
2. **Задержка**: сначала снизить буфер в настройках до 2-3 периодов и проверить на щелчки. Ниже 10 мс нужна правка драйвера. Полезно только для музыкальных программ и игр.
3. Звук «как у Dirac»: коррекция в PipeWire после замера, см. [динамик](loudspeaker.md).
4. Распознавание фразы, фирменные эффекты: не делать.

## Чего не хватает драйверу (сверено 26.12.2026)
| Возможность | Где есть код или описание | У нас | Труд и риск |
|---|---|---|---|
| Узел для сжатого звука | [`sdm845-db845c.dts`](https://github.com/torvalds/linux/blob/master/arch/arm64/boot/dts/qcom/sdm845-db845c.dts), `dai@3`: `direction = <2>; is-compress-dai;` | нет [К] | узел, своя линия `MultiMedia` в карте и перезагрузка. Занять свободный MultiMedia7 или 8, у нас 1-6 заняты [К] |
| Проверенный путь PipeWire | [статья автора](https://sanchayanmaity.net/posts/pipewire-compressed-offload/): MP3 и FLAC играли на DB845c, то есть **на SDM845** | модуль PipeWire есть [Т] | драйвер не отдаёт время воспроизведения, часов у узла нет; замера расхода в статье тоже нет |
| Защита памяти | [основное ядро](https://github.com/torvalds/linux/commit/4c15e549b7ad): слишком большой буфер из программы пишет за край памяти ядра | нет [К] | 3 строки, **обязательно вместе с узлом** |
| AAC | [`q6asm-dai: Decode AAC`](https://github.com/a9y18qlte-open/android_kernel_samsung_a9y18qlte-ack/commit/60c5c3c8dc906acae5845ac6e6441e8963d13dc2), в ядре OnePlus [`msm-compress-q6-v2.c`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/techpack/audio/asoc/msm-compress-q6-v2.c) | MP3, FLAC, WMA, ALAC, APE [К] | около 100 строк |
| Громкость внутри DSP | [команды громкости потока](https://github.com/zhafknight/android_kernel_samsung_msm8976_6.18/commit/3351d56060bd3a0bafabe559b090b8d14365794a) для MSM8976 | нет: пришлось бы крутить кодек, а у динамика регулятора нет | средний, на SDM845 не проверено |
| Малая задержка | [`Add low latency streams`](https://github.com/a9y18qlte-open/android_kernel_samsung_a9y18qlte-ack/commit/666ece8e168b7b0042c7e2357f1d52f207364248): шаг 1 мс вместо 10; у OnePlus [`msm-pcm-q6-noirq.c`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/techpack/audio/asoc/msm-pcm-q6-noirq.c) | константы есть, режим всегда обычный [К] | 30 строк и флаг в DT, потом проверка на щелчки |
| Счёт позиции в буфере | [основное ядро](https://github.com/torvalds/linux/commit/222d04cf55bc): поток, который бросили кормить, не замечает остановки | ошибка есть [К]; соседнее исправление уже взято (`mainline/0080`) | 3 строки |

**Музыка во сне.** Звуковые линии уже помечены `ignore_suspend` [К: `common.c`], сон системы их не глушит. Буфер до 8 МБ [К], это около 3,5 минут MP3 320 кбит/с.
Хватит ли этого, чтобы процессор спал между порциями, не проверено [П]. Порядок опыта: узел и защита памяти, `cplay` из [tinycompress](https://github.com/alsa-project/tinycompress) с MP3, замер тока, и только потом PipeWire.

## Источники
1. [mixer_paths_tavil.xml](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/audio/mixer_paths_tavil.xml) и `audio_platform_info.xml` OnePlus: номера PCM до 41, OFFLOAD 1-8, ULL, MMAP (копии с телефона).
2. [audio_policy_configuration.xml](https://github.com/LineageOS/android_device_oneplus_sdm845-common/blob/lineage-20/audio/audio_policy_configuration.xml): `direct_pcm`, `compressed_offload` (прочитана копия с телефона). Объявлено не значит проверено.
3. [ALSA Compress-Offload API](https://docs.kernel.org/sound/designs/compress-offload.html): зачем нужен, экономия, переход без пауз.
4. [common.mk LineageOS](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/common.mk): `android.hardware.audio.pro`, `low_latency`.
5. `audio_effects.xml` OnePlus: `dirac_gef`, `audiosphere`, `shoebox` (копия с телефона).
6. [sound_trigger_platform_info.xml](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/audio/sound_trigger_platform_info.xml): `max_ape_sessions=8`, `max_wdsp_sessions=2`.
7. [История `qdsp6` в основном ядре](https://github.com/torvalds/linux/commits/master/sound/soc/qcom/qdsp6): за осень 2026 там десятки исправлений, наше 7.1 старее.
8. Наше: [звук](../../patches/audio/README.md).
