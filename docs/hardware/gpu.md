# Графика Adreno 630

Коротко: работает на полной частоте с открытым драйвером, который умеет больше фирменного. Главный недостаток против Android: нет вытеснения заданий, поэтому тяжёлый расчёт задерживает экран.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026, [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
- Adreno 630, `06030002`, адрес `5000000`, своей памяти плиток (GMEM) 1 МБ [Т, К]. Питанием и частотой управляет микроконтроллер GMU `506a000` [К].
- Прошивки: `a630_sqe.fw`, `a630_gmu.bin` из linux-firmware и подписанный `a630_zap.mbn` с самого телефона [Т].

## Драйвер
- Ядро: `drivers/gpu/drm/msm/adreno/a6xx_gpu.c`, `a6xx_gmu.c`, описание чипа в `a6xx_catalog.c`. Открытый, прошивки закрытые.
- Mesa 26.3.3: Turnip (Vulkan), freedreno (OpenGL), rusticl (OpenCL, включается `RUSTICL_ENABLE=msm`) [Т]. Открытые.
- Строка «у `506a000.gmu` нет драйвера» не ошибка: GMU обслуживает драйвер GPU (`a6xx_gmu_init`) [К]. Побочный эффект: `sync_state` часов не наступает [Т, Р].

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Частота | 710 МГц: 7 ступеней от 257 [К] | те же 257-710 [Д2] | 257-710 МГц, до верхней доходит [Т] | ничего |
| Vulkan | 1.1 у Qualcomm [Д1] | 1.1 по странице чипа [Д1], на самом Android не проверял | 1.3 [Т] | Mesa даёт 1.4 только с серии 7 (`tu_device.cc`, `apiVersion`) [Д3] |
| OpenGL ES | 3.2 [Д1] | 3.2 [Д1] | ES 3.2 и настольный OpenGL 4.6 [Т] | ничего |
| OpenCL | 2.0 Full [Д1] | 2.0 [Д1] | 3.1 через rusticl, есть `cl_khr_fp16`, нет fp64 [Т] | по умолчанию выключен |
| Скорость fp16 / fp32 | официального числа не нашёл | - | 293 / 105 млрд операций/с нашим тестом [Р] | возможно, тест не достаёт до предела [П] |
| 16-битные буферы в Vulkan | не нашёл | не нашёл | нет, `storageBuffer16BitAccess=false`; fp16 в вычислениях есть [Т] | в Mesa это включено с поколения `a6xx_gen3` [Д3] |
| Сжатие кадра UBWC | 2.0 [К] | есть | работает: кадры экрана сжаты [Т] | часть кадров без сжатия [Т] |
| Вытеснение заданий | есть | включено: `ADRENO_PREEMPTION` [Д4] | нет, одна очередь [К] | `a6xx_catalog.c`: признак только у новых GPU; параметр `enable_preemption=-1` [Т] |
| Сон между кадрами (IFPC) | есть | включён: `ADRENO_IFPC` [Д4] | GPU засыпает через 66 мс простоя (`DRM_MSM_INACTIVE_PERIOD`) [К]; выключен около 86 % времени [Т] | IFPC для A630 в коде не включён [К] |
| Системный кэш для GPU | доля до 2304 КБ [К] | есть | код включает долю `LLCC_GPU` (`a6xx_llc_activate`) [К], пользу не мерили | - |
| Лучи, сетки, новые шейдеры | нет в чипе [П] | нет | нет | железо |

## Для чего пригодится
Интерфейс; обработка камеры (сейчас через GPU, но он греет руки [Р]); шумоподавление и склейка кадров; игры через Vulkan; небольшие нейросети через `llama.cpp-vulkan` и `whisper.cpp-vulkan` (стоят [Т], скорость не мерили).

## Что улучшить
1. Тяжёлые расчёты делить на куски по несколько миллисекунд и считать в fp16 [Р]. Труд малый, риска нет.
2. Вытеснение для A630. Android его использовал, значит, железо умеет. В mainline код писали для серии 7 [Д5]; `enable_preemption=1` на A630 не поможет: очередей станет четыре, но `a6xx_submit` не пишет команд переключения, они есть только в `a7xx_submit` [К]. Не включать. Труд: недели, риск высокий. Сначала п. 1.
3. IFPC: экономия между кадрами. Труд: дни на пробу, до надёжной работы недели, риск высокий, выигрыш не измерен.
4. Сборка 16-битных буферов ради скорости: не стоит, обходится образами и `shaderFloat16`.
5. Прошивку GPU в initrd не класть частично: опасно [Р].

## Чего не хватает драйверу
| Возможность | Готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Вытеснение заданий | для A630: [`adreno_a6xx_preempt.c`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/gpu/msm/adreno_a6xx_preempt.c), 875 строк; в ядре есть [каркас для серии 7](https://github.com/torvalds/linux/blob/v7.4/drivers/gpu/drm/msm/adreno/a6xx_preempt.c) | нет; в 7.4 для A630 тоже нет [К] | недели, риск высокий |
| Сон между кадрами (IFPC) | список регистров для A630: [`a6xx_ifpc_pwrup_reglist`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/gpu/msm/adreno_a6xx.c#L319); механизм в ядре готов | нет | дни на пробу, риск высокий |
| Голос L3 от GPU | [`qcom,l3-pwrlevels`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/arch/arm64/boot/dts/qcom/sdm845-gpu.dtsi#L163) | нет | дни, польза не измерена |

Про IFPC [автор механизма пишет](https://lkml.indiana.edu/hypermail/linux/kernel/2507.2/10428.html): большинству чипов нужен только список регистров, но старая прошивка GMU семейства a630 «might have some quirks»;
у него такого железа нет, помочь готов. Это самый близкий к готовому пробел.

## Источники
- [Д1] [Qualcomm, страница 845](https://www.qualcomm.com/products/mobile/snapdragon/smartphones/snapdragon-8-series-mobile-platforms/snapdragon-845-mobile-platform): OpenGL ES 3.2, OpenCL 2.0 Full, Vulkan 1.1, DirectX 12.
- [Д2] [sdm845-v2.dtsi ядра OnePlus](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/boot/dts/qcom/sdm845-v2.dtsi): `qcom,gpu-pwrlevels`, 710-257 МГц.
- [Д3] Mesa 26.3.3: [freedreno_devices.py](https://gitlab.freedesktop.org/mesa/mesa/-/raw/mesa-26.3.3/src/freedreno/common/freedreno_devices.py) (A630 = `a6xx_gen1`), [tu_device.cc](https://gitlab.freedesktop.org/mesa/mesa/-/raw/mesa-26.3.3/src/freedreno/vulkan/tu_device.cc).
- [Д4] [adreno-gpulist.h ядра OnePlus](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/drivers/gpu/msm/adreno-gpulist.h): возможности A630.
- [Д5] По выдаче поиска: [серия «Preemption support for A7XX»](https://lists.freedesktop.org/archives/freedreno/2024-August/033007.html). Описание есть в ядре: `Documentation/gpu/msm-preemption.rst`.
- [Mesa, freedreno](https://docs.mesa3d.org/drivers/freedreno.html): Turnip и ключи `TU_DEBUG`.
- Код: `sdm845.dtsi` (`gpu_opp_table`), `drivers/soc/qcom/ubwc_config.c` (`sdm845_data`). Репозиторий: [замеры](../../patches/compute/README.md), [initrd](../../patches/minor/README.md).
