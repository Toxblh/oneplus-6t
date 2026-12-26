# Криптография: команды ARMv8, блок QCE, генератор случайных чисел

Коротко: шифрует сам процессор, и это лучший путь. Блок QCE выключен намеренно: его включение роняет телефон, а выигрыша нет.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026 (op6t1), [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
- Команды ARMv8 на всех 8 ядрах: AES, PMULL, SHA1, SHA2, CRC32 [Т]. SHA3, SHA512, SM4 и RNDR не объявлены [Т].
- QCE 5.4 (`crypto@1dfa000`, канал DMA `1dc4000`), общий с TrustZone: в DT OnePlus `qcom,ce-hw-shared` [К].
- Генератор PRNG `793000` [К].

## Драйвер
| Часть | Файл | Состояние |
|---|---|---|
| Команды ARMv8 | `arch/arm64/crypto/`, `lib/crypto/` | открытый, включён: `xts-aes-ce`, `gcm-aes-ce` и другие [Т] |
| QCE | `drivers/crypto/qce/` | открытый, собран, узел `disabled` [К, Т] |
| PRNG | `drivers/crypto/qcom-rng.c` | открытый, модуль загружен, `stdrng` = `qcom-rng` [Т] |

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| AES и SHA на CPU | команды ядра | есть | работает [Т]; скорость не мерили | - |
| AES и SHA в QCE | AES, SHA, AEAD; 171 МГц [К] | `qcrypto`, `qcedev` включены [Д1] | выключен | в `sdm845.dtsi`: «trap to TZ and a hard reset» [К] |
| QCE быстрее CPU? | нет: на SM8650 SHA-256 0,10 с на CPU против 4,85-10,76 с в QCE [Д2] | - | - | такова схема работы блока |
| Случайные числа для ядра | PRNG | `msm_rng` | доступен только через crypto API; `/dev/hwrng` пуст (`rng_available=none`) [Т] | `hwrng_support` только у `qcom,trng` [К] |
| Готовность `/dev/urandom` | - | - | готов на первых секундах загрузки [Т] | - |

## Для чего пригодится
TLS, Wi-Fi, SSH, dm-crypt: всё уже идёт через команды процессора.

## Что улучшить
1. **QCE не включать.** Тот же блок отключён и на Galaxy S9 (ошибка в `qce_start`) [Д3]. Сопровождающий криптографии предлагает удалить драйвер [Д2].
2. Генератор: ничего не делать, ядро собирает случайность само.
3. Для диска вместо QCE брать [ICE](ice-encryption.md).

## Что меняется в новых ядрах (сверено 26.12.2026)
- С 7.3 `qcom-rng` стал [драйвером hwrng](https://github.com/torvalds/linux/blob/v7.3/drivers/char/hw_random/qcom-rng.c) и для `qcom,prng-ee` (наш узел) ничего не регистрирует [К]. После обновления `stdrng` даст само ядро, это нормально.
- В Android [`msm_rng.c`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/char/hw_random/msm_rng.c) отдавал этот же блок как hwrng [К]. Переносить незачем: `/dev/urandom` готов и так.
- Драйвер QCE в master (7.4-rc) ещё есть [К], узел SDM845 там тоже выключен. Готового способа обойти сброс не нашли.

## Источники
- [Д1] [enchilada_defconfig](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/configs/enchilada_defconfig): `CRYPTO_DEV_QCRYPTO`, `QCEDEV`, `QCOM_ICE`
- [Д2] [Eric Biggers, lkml](https://lkml.iu.edu/2607.2/17173.html): замеры на SM8650 и предложение удалить драйвер
- [Д3] [starqltechn: disable crypto](https://patchew.org/linux/20231018123033.301005-1-dsankouski@gmail.com/20231018123033.301005-6-dsankouski@gmail.com)
- [К] `sdm845.dtsi`, узел `crypto` с пометкой FIXME; `qcom-rng.c`, `qcom_prng_ee_match_data`
