# Шифрование диска: ICE

Коротко: блок шифрования на пути к UFS найден и готов, но данные на телефоне **не зашифрованы**. Это самое полезное неиспользуемое железо в этой группе.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026 (op6t1), [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
Inline Crypto Engine 3.1.75 внутри контроллера UFS, регистры `1d90000` [К, Т]. 32 ячейки ключей, AES-256-XTS [Т]. Как узнали: журнал ядра и `/sys/block/sda/queue/crypto`.

## Драйвер
`drivers/soc/qcom/ice.c` и `ufshcd-crypto.c`, открытые. Ключ в ячейку ставит закрытая TrustZone по вызову `qcom_scm_ice_set_key` [К].
Пользовательская часть: `fscrypt` с модулем PAM; у нас не настроена.

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| AES-256-XTS без нагрузки на CPU | есть [Т] | `fileencryption=ice` для `/data` [Д1] | готово, никто не использует [Т] | у ext4 нет признака `encrypt` [Т] |
| Шифрование каталогов | ext4 и f2fs с `inlinecrypt` [Д2] | есть | `FS_ENCRYPTION_INLINE_CRYPT=y` [Т] | не настроено |
| Шифрование всего раздела через ICE | обычный `dm-crypt` идёт через CPU | не использовал | `DM_CRYPT=y` [Т]; готового слоя с ICE в нашем `drivers/md` нет [К] | `dm-inlinecrypt` появился в ядре 7.2, см. ниже |
| Ключ, не видимый Linux (HWKM) | с ICE 3.2 [К] | нет | «HWKM is not present» [Т] | железо |
| Размер блока | от 512 байт до 64 КБ [Т] | 4 КБ [П] | 4 КБ | - |

## Для чего пригодится
Потерянный телефон: загрузчик открыт, поэтому сейчас данные можно прочитать без PIN, загрузив свой образ [П].

## Что улучшить
1. **fscrypt для `/home` с `inlinecrypt`.** Полдня-день. Риск для данных средний: сначала полная копия вне телефона, затем `tune2fs -O encrypt`, новый зашифрованный каталог и перенос; существующие файлы сами не зашифруются.
   Решить заранее: до ввода PIN домашний каталог закрыт, значит, после перезагрузки не будет будильника и уведомлений (будильник и сейчас ждёт входа [Р]).
   Ключ из короткого PIN перебирается на другом компьютере, ведь аппаратной привязки нет. Нужна длинная фраза либо помощь [TrustZone](tee-qseecom.md).
2. Проверить, что U-Boot и `fsck` понимают признак `encrypt` на корне: `/boot` лежит в этом же ext4. **Если U-Boot откажется читать, телефон не загрузится.** Сначала проверить на образе.
3. Шифрование всего корня не советую: ради ввода пароля нужен экран в initramfs.

## Чего не хватает драйверу (сверено 26.12.2026)
| Возможность | Где есть готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Шифрование целого раздела через ICE | [dm-inlinecrypt.c](https://github.com/torvalds/linux/blob/v7.2/drivers/md/dm-inlinecrypt.c), в основном ядре с 7.2; AES-256-XTS, наш режим [К] | в 7.1 нет [К] | перенос одного файла [П]: день. LUKS и `cryptsetup` его не знают, только [`dmsetup`](https://docs.kernel.org/7.3/admin-guide/device-mapper/dm-inlinecrypt.html) [Д]. Нужен отдельный раздел, данные стираются |
| Ключ диска создаёт и хранит TrustZone, Linux даёт хеш пароля | ядро OnePlus, [`qseecom_create_key`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/misc/qseecom.c#L6187), назначение «UFS ICE» [К]; `qcom,support-fde` в DT [К] | нет: ключ в ICE даёт сам Linux | недели, риск высокий; примет ли прошивка 6T такой вызов, не известно [П] |

Сам драйвер ICE железо раскрывает. Пробел выше него: никто не включил шифрование. Для `/home` проще fscrypt, он уже есть в ядре.

## Источники
- [Д1] [fstab.qcom](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-20/rootdir/etc/fstab.qcom)
- [Д2] [fscrypt](https://docs.kernel.org/filesystems/fscrypt.html): раздел Inline encryption support; [inline-encryption](https://docs.kernel.org/block/inline-encryption.html)
- [К] `drivers/soc/qcom/ice.c` (`qcom_ice_check_supported`, версии HWKM), `sdm845.dtsi` (`reg-names = "std", "ice"`)
- [OXYGEN-DIFF.md](../../patches/OXYGEN-DIFF.md), [functions/README.md](../../patches/functions/README.md)
