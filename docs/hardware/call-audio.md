# Звук звонка: эхо, громкая связь, гарнитуры, запись

Коротко: у уха разговор идёт через ADSP с заводским эхоподавлением, и эхо пропало. Громкая связь стоит с 30.12.2026, но живым звонком не проверена. Bluetooth написан, в рабочем ядре его нет. Записи звонка нет.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026 (ядро op6t1), [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
Модем → ADSP (службы MVM, CVS, CVP) → [кодек](audio-codec.md), [динамик](loudspeaker.md) или Bluetooth WCN3990 по второму SLIMbus (0x17240000) [Р]. Процессор и PipeWire в разговоре не участвуют.

## Драйвер
`q6voice.c`, `q6cvp.c`, `q6mvm.c`, `q6cvs.c` (ядро sdm845-mainline и наши патчи). **Открытый, прошивка и калибровка закрытые** (калибровка снята с самого телефона). Программы: `callaudiod`, служба `oneplus-aec` [Т], `bt-call` [Р].

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Эхоподавление у уха | модуль `mmecns` | да | работает: топологии 0x10F89 и 0x1000BFF2 стоят [Т], эха нет в 2 звонках [Р] | речь с двух сторон сразу не проверена |
| Шумоподавление двумя микрофонами | да | путь `voice-dmic-ef` [Д1] | нет, один микрофон [К] | [микрофоны](microphones.md) |
| Громкая связь | да | да | маршрут, калибровка `rx15-tx11` и кнопка стоят, без звонка переключаются чисто [Р] | живой звонок; опорного сигнала с усилителя нет (`ec_ref_port_id = NONE`) [К] |
| Звонок через Bluetooth | CVSD 8 кГц, mSBC 16 кГц | оба, `bt-sco` и `bt-sco-wb` [Д1] | CVSD собран для op6t2, не проверен; 16 кГц (`bt-headset/0008`) только собран [Р] | перенос второго SLIMbus и гарнитура |
| Звонок через USB-гарнитуру | порты USB_AUDIO_RX/TX | да [Д1] | нет, только USB_RX для музыки [К, Р] | большая работа |
| Звонок в проводной гарнитуре | да | да | черновик, не ставить [Р] | [наушники](audio-usb-c.md) |
| Запись звонка | поток из DSP | `VOC_REC_UL` и `VOC_REC_DL`, OnePlus чинил именно её [Д1] | нет | в `qdsp6/` нет портов записи разговора [К] |
| Звук в разговор (автоответчик) | да | вход `voice_tx` объявлен [Д2] | нет | то же |
| Две SIM | сеансы VoiceMMode1 и 2 | оба [Д3] | один VoiceMMode1 [Т] | как ведёт себя вторая SIM, здесь не проверял |
| Свой голос в трубке (sidetone) | да | `afe-sidetone` [Д1] | не настроен | нет кода |
| Полоса голоса HD | определяет сеть и модем | - | поток к порту 48 кГц [К: `q6cvp.c`]; какой кодек выбран, не проверял | - |

## Для чего пригодится
Обычные и VoLTE-звонки, машина, руки заняты, запись важного разговора, автоответчик, расшифровка речи.

## Что улучшить
1. **Перенести на рабочее ядро и проверить громкую связь, затем Bluetooth.** Код написан, нужен звонок с человеком.
2. Опорный сигнал QUAT_MI2S_TX для громкой связи, если будет эхо.
3. Второй микрофон, см. [микрофоны](microphones.md).
4. **Запись звонка**: добавить порты записи разговора в `q6afe` и `q6routing` и команду начала записи в CVS. Дни, код есть (таблица ниже), риск средний; закон требует согласия собеседника во многих странах. Из этого же вырастет автоответчик.
5. mSBC 16 кГц: патч `bt-headset/0008` собран, проверять после 8 кГц.
6. Звонки в USB-гарнитуру: не делать, пока не понадобится.

Не выгружать q6* и не перезапускать ADSP: телефон зависнет [Р].

## Чего не хватает драйверу (сверено 26.12.2026)
| Возможность | Где есть код или описание | У нас | Труд и риск |
|---|---|---|---|
| Запись звонка | [`q6voice: Add call recording`](https://github.com/a9y18qlte-open/android_kernel_samsung_a9y18qlte-ack/commit/1f324f06256f32527c0c1bd44d3aa4f2929460e3): свой голос слева, собеседник справа, 128 строк. Порты записи и маршруты: [сборный патч для SDM660](https://github.com/INFIYCOOL/sdm660-android-kernel/blob/80d67df1ce1f4bdf622f19a12a877f44427becc6/patches/0038-asoc-q6voice-followups.patch). У OnePlus: [`voice_cvs_start_record`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/techpack/audio/dsp/q6voice.c#L5580) | `q6voice.c` не открывает сеанс CVS, портов записи нет [К] | **дни, а не неделя**: код под то же семейство `q6voice`; на SDM845 не проверен |
| Отключение своего микрофона, вторая SIM | мьют в том же сборном патче; [`Add VoiceMMode2 routing`](https://github.com/a9y18qlte-open/android_kernel_samsung_a9y18qlte-ack/commit/2263d2e0de225994824ec7) | только VoiceMMode1 | малый и средний |
| Bluetooth 16 кГц | для 6T: [частота порта](https://github.com/befinitiv/oneplus6t-postmarketos/blob/main/device/community/linux-postmarketos-qcom-sdm845/ASoC-qcom-sdm845-support-bluetooth-sco-on-slimbus-7.patch), [mSBC кодирует сам чип](https://github.com/befinitiv/oneplus6t-postmarketos/blob/main/device/community/linux-postmarketos-qcom-sdm845/Bluetooth-SCO-let-the-controller-encode-msbc.patch); автор [сообщает](https://github.com/befinitiv/oneplus6t-postmarketos#bluetooth-headsets-in-calls) о рабочих звонках | 8 кГц зашиты в `sdm845.c` и `q6cvp.c` [К] | день, после проверки 8 кГц с гарнитурой |
| Громкость на динамике (стоит с 30.12.2026) | [патч усилителя](https://github.com/befinitiv/oneplus6t-postmarketos/blob/main/device/community/linux-postmarketos-qcom-sdm845/ASoC-tfa98xx-add-an-amplifier-volume-control.patch) | нет | [динамик](loudspeaker.md) |
| Верная раскладка каналов | OnePlus шлёт левый и правый (1, 2) | исправлено в `audio/kernel/0008`, на телефон не ставилось [Р] | вместе со вторым микрофоном |

**Громкая связь на 6T у других работает**: [befinitiv](https://github.com/befinitiv/oneplus6t-postmarketos#calls) (PipeWire, проверено звонками на стенде) и [landerwl](https://github.com/landerwl/oneplus6t-nethunter-pro-notes/tree/HEAD/call-audio) (PulseAudio). Оба пишут о ловушках, их стоит проверить у нас:
- смена профиля PipeWire посреди разговора закрывает порт микрофона, и собеседник перестаёт слышать. Наш `callaudiod` меняет именно профиль;
- порт кодека и усилителя живёт, пока открыт обычный поток; PipeWire его усыпляет, и звук пропадает. Лечат тихим потоком на время звонка.

## Источники
1. [mixer_paths_tavil.xml](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/audio/mixer_paths_tavil.xml): `voicemmode1-call *`, `incall-rec-*`, `voice-dmic-ef`, `afe-sidetone` (прочитана копия с телефона).
2. `audio_policy_configuration.xml` OnePlus: `voice_tx`, `voice_rx`, «Telephony Tx/Rx» (копия с телефона).
3. `audio_platform_info.xml` OnePlus: `USECASE_VOICEMMODE1_CALL`, `VOICEMMODE2_CALL` (копия с телефона).
4. Наше: [ядро op6t2](../../patches/kernel-next/README.md), [эхо](../../patches/echo/README.md), [звук](../../patches/audio/README.md), [Bluetooth](../../patches/bt-headset/README.md), [кнопка громкой связи](../../patches/audio/callaudiod/README.md).
5. [befinitiv/oneplus6t-postmarketos](https://github.com/befinitiv/oneplus6t-postmarketos): тот же телефон на postmarketOS, ядро 7.1, патчи звонков, Bluetooth и динамика; [рассказ о громкой связи](https://github.com/befinitiv/oneplus6t-postmarketos#calls).
