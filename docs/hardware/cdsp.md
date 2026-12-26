# CDSP: Hexagon 685 с HVX

Коротко: сопроцессор для картинок и нейросетей запущен и считал из Linux фирменным модулем в 15 раз быстрее одного ядра CPU в простом C. Ни одна программа им сейчас не пользуется; свой код он без подписи не берёт.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026, [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
- Hexagon v65 с векторами HVX по 128 байт [Р]; Qualcomm называет их «3-е поколение векторных расширений» [Д1].
- Прошивка `cdsp.mbn`, версия `CDSP.HT.1.1`, 8 МБ памяти по адресу `95d00000` [Т]. Датчик температуры `q6-hvx` [Т].

## Драйвер
- Запуск: `drivers/remoteproc/qcom_q6v5_pas.c` (`sdm845_cdsp_resource_init`). Вызовы: `drivers/misc/fastrpc.c`. Открытые, прошивка закрытая.
- Программы: открытый `hexagonrpcd` с нашим патчем; закрытый `libhexagon_nn_skel.so` из раздела vendor телефона [Р]. Службы для CDSP нет, `/dev/fastrpc-cdsp` доступен только root [Т].

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Свёртки int8 | официального числа для чипа не нашёл | `hexagon_nn` лежит в vendor [Р] | 16,4 млрд умножений/с, 2,16 мс на свёртку 3x3 32→32 [Р] | это один вид свёртки, целую сеть не запускали |
| Цена вызова | - | 611 мкс заложено в DT [К] | 0,24 мс на пустой вызов [Р] | - |
| Одновременных процессов | 8 обычных контекстов в DT, `FASTRPC_MAX_SESSIONS` 14 [К] | в DT OnePlus 10 контекстов CDSP [К] | 8 контекстов [Т] | проверяли один процесс |
| Свой код без подписи (unsigned PD) | Qualcomm: с семейства SM8150, по пересказу MACE [Д2] | нет | нет: `signature verify start failed` [Р] | прошивка. Ядро разрешает (`unsigned_support = true`), решает DSP [К] |
| Свой код с тестовой подписью | SDK 3.3.2 поддерживает SDM845 и HVX v65 [Д3] | для разработчиков | не проверено | нужна учётная запись Qualcomm и подпись под номер чипа |
| Ускорение L3 под задачу | отдельный голос `l3_cdsp` [К] | есть | нет: `fastrpc.c` частоту L3 не просит [К] | нет кода |
| Сон в простое | есть | есть | спит 99,9 % времени [Т] | ничего |

## Для чего пригодится
Поиск лиц, маска фона, распознавание сцены на маленьком кадре без нагрева GPU; постоянные лёгкие задачи. Для речи и больших языковых моделей не годится без переноса сети в граф `hexagon_nn`.

## Что улучшить
1. Запустить одну маленькую int8-сеть (лица или маска фона) и сравнить с CPU и GPU по времени и расходу. Граф `hexagon_nn` вручную писать, возможно, не надо: это делает готовый делегат TensorFlow Lite, см. ниже. Труд: дни на пробу [П], риск малый.
2. Перед этим сделать службу `hexagonrpcd` для CDSP и группу доступа к устройству вместо root. Труд: часы. Без п. 1 не нужно.
3. Тестовая подпись из Hexagon SDK открыла бы свой HVX-код (шум, склейка кадров). Решение за владельцем: нужна учётная запись. Работает ли она на серийном телефоне, не известно.
4. `OWN=1` не запускать: CDSP падал в трёх запусках из трёх [Р].

## Чего не хватает драйверу
| Возможность | Готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Целые сети int8, а не одна свёртка | [делегат Hexagon в TensorFlow Lite](https://github.com/tensorflow/tensorflow/tree/master/tensorflow/lite/delegates/hexagon): сам переводит сеть в граф `hexagon_nn`, лишнее оставляет CPU. [Авторы](https://blog.tensorflow.org/2019/12/accelerating-tensorflow-lite-on-qualcomm.html) называют 845 и Galaxy S9 | не пробовали | собрать для Linux и заменить `libhexagon_interface.so` нашим вызовом [П]; дни |
| Список операций и исходники `hexagon_nn` | [XiaoMi/nnlib](https://github.com/XiaoMi/nnlib), копия кода Qualcomm, [`ops.def`](https://raw.githubusercontent.com/XiaoMi/nnlib/master/interface/ops.def) | вызываем одну операцию | для справки; своя сборка потребует подписи |
| Свои программы для HVX v65 | [tinygrad, `ops_dsp.py`](https://raw.githubusercontent.com/tinygrad/tinygrad/master/tinygrad/runtime/ops_dsp.py) собирает их обычным clang; [модели openpilot под v65](https://github.com/onnxsim/tinygrad/pull/12) (проверено на чипе V69, не на 845) | DSP не берёт без подписи [Р] | мешает прошивка |
| Голос L3 на время расчёта | узел [`l3_cdsp`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/sdm845.dtsi#L1126) | нет, и в `fastrpc.c` основного ядра нет [К] | дни, польза не измерена |

Версия делегата и фирменного `libhexagon_nn_skel.so` с телефона должны подойти друг к другу, это не проверено [П].

## Источники
- [Д1] [Qualcomm, описание 845](https://www.qualcomm.com/content/dam/qcomm-martech/dm-assets/documents/qcomm_4743_845productbrief_may2018.pdf): Hexagon 685, векторные расширения, NPE SDK.
- [Д2] [MACE, обсуждение 757](https://www.github.com/XiaoMi/mace/issues/757): загрузка без подписи «starting in the SM8150 family». Про SDM845 прямо не сказано.
- [Д3] [Qualcomm, заметки к старым Hexagon SDK](https://docs.qualcomm.com/bundle/publicresource/80-77512-2/topics/legacy-release-notes-wrapper.md): SDM845 с 3.3.2; «Signature-free compute processing» только с 3.4.1.
- [Список рассылки ядра](https://lkml.iu.edu/2511.2/06159.html): разработчик Qualcomm о том, что ADSP принимает только подписанное, а у CDSP это зависит от платформы (речь об SDM630/660).
- Код: `drivers/misc/fastrpc.c` (`is_session_rejected`, `fastrpc_init_create_process`). Репозиторий: [замеры и запуск](../../patches/compute/README.md).
