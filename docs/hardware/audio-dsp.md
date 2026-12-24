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

## Источники
1. [mixer_paths_tavil.xml](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/audio/mixer_paths_tavil.xml) и `audio_platform_info.xml` OnePlus: номера PCM до 41, OFFLOAD 1-8, ULL, MMAP (копии с телефона).
2. [audio_policy_configuration.xml](https://github.com/LineageOS/android_device_oneplus_sdm845-common/blob/lineage-20/audio/audio_policy_configuration.xml): `direct_pcm`, `compressed_offload` (прочитана копия с телефона). Объявлено не значит проверено.
3. [ALSA Compress-Offload API](https://docs.kernel.org/sound/designs/compress-offload.html): зачем нужен, экономия, переход без пауз.
4. [common.mk LineageOS](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/common.mk): `android.hardware.audio.pro`, `low_latency`.
5. `audio_effects.xml` OnePlus: `dirac_gef`, `audiosphere`, `shoebox` (копия с телефона).
6. [sound_trigger_platform_info.xml](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/audio/sound_trigger_platform_info.xml): `max_ape_sessions=8`, `max_wdsp_sessions=2`.
7. Наше: [звук](../../patches/audio/README.md).
