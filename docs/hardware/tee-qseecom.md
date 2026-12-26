# TrustZone (QSEE), Keymaster, RPMB

Коротко: Linux умеет загружать и вызывать приложения защищённого мира, на этом работает отпечаток. Хранилища ключей для Linux нет.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026 (op6t1), [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
- TrustZone в SDM845, прошивка TZ.XF.5.0.1 (разделы `tz_a` и `tz_b` одной версии) [Т]. Интерфейс QSEECOM 0x1400000 [Т]. Это старый QSEE, а не новый QTEE.
- Память: `8ab00000`, 20 МБ [Т]. У OnePlus область приложений 62 МБ с `86d00000` [К].
- RPMB: защищённая от подмены область UFS, 65536 блоков по 256 байт = 16 МБ [Т].
- Разделы: `keymaster`, `cmnlib`, `cmnlib64`, `storsec`, `keystore` [Т].

## Драйвер
- `drivers/tee/qseecom/core.c` (стек wrobelda, патчи 0005-0049 и 0053), `qcom_scm.c`: открытые, в mainline нет. Устройства `/dev/tee0`, `/dev/teepriv0` [Т].
- `qseecom-supplicant` отвечает TrustZone за файлы, RPMB и время; открытый [Р]. Приложения (`gfp9508`, `keymaster64`) закрытые.
- `CONFIG_QCOMTEE` это драйвер нового QTEE, нам не подходит [П].

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Загрузка подписанных приложений | есть | все приложения Android | `gfp9508` загружается, видно в журнале [Т] | подпись Qualcomm/OnePlus: своё не загрузить [П] |
| Отпечаток | - | есть | работает, см. [отпечаток](fingerprint.md) | - |
| Gatekeeper (PIN с замедлением перебора) | в `keymaster64` | есть | вызывается только при записи пальца [Р] | нет клиента для входа |
| Keymaster (ключи не покидают чип) | в `keymaster64` | есть | сеанс открывается (`impl_id=5`) [Р], ключами не пользуемся | нет клиента |
| RPMB | 16 МБ | хранилище защищённого мира | `CONFIG_RPMB` выключен, `/dev/rpmb` нет [Т]; что делает с ним supplicant, не проверял | ключ записи известен только TrustZone [П] |
| Переменные UEFI | - | не нужны | «untested machine, skipping» [Т] | это для ноутбуков, не нужно |
| DRM видео (Widevine L1) | было в Android [П] | не проверял | нет | закрыто, не делать |

## Для чего пригодится
Отпечаток; в будущем ключ диска, привязанный к телефону, и защита от перебора PIN.

## Что улучшить
1. Клиент Gatekeeper/Keymaster для ключа `/home`: недели, риск средний. Браться только после обычного fscrypt, см. [ICE](ice-encryption.md).
2. Не пробовать снова буфер из CMA в `qseecomtee`: телефон перезагрузился [Р].
3. RPMB из Linux не трогать. Неверный ключ пишется один раз и навсегда [П].

## Чего не хватает драйверу (сверено 26.12.2026)
| Возможность | Где есть готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Ключи диска с паролем внутри TrustZone (создать, поставить, сменить пароль, стереть) | ядро OnePlus: [структуры](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/include/uapi/linux/qseecom.h#L136-L159), [код](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/misc/qseecom.c#L6187) [К] | в `drivers/tee/qseecom` этих вызовов нет | недели, риск высокий: на 6T никто не проверял [П], ошибка стоит данных |
| Клиент Keymaster | [nyl/linux-qseecom-mobile](https://github.com/nyl/linux-qseecom-mobile): открытый, `keymaster64` вместе с отпечатком; автор пишет про Fairphone 4 (SM7225) [Д], сами не запускали | сеанс открывается, ключами не пользуемся | дни на разбор; у 6T команды могут отличаться [П] |
| Gatekeeper для входа и ключа `/home` | готового клиента для Linux не нашли | вызывается при записи пальца [Р] | недели |

## Источники
- [fingerprint/README.md](../../patches/fingerprint/README.md), [kernel/README.md](../../patches/kernel/README.md), [crashlog/README.md](../../patches/crashlog/README.md)
- [wrobelda/linux, qcom-qseecom-tee](https://github.com/wrobelda/linux/tree/qcom-qseecom-tee): ветка, откуда наш драйвер; в master на 26.12.2026 его нет, только `qcomtee` [К]
- [К] `qcom_scm.c` (`qcom_scm_qseecom_allowlist`), `ufshcd.c` (размер RPMB), DT OnePlus `sdm845.dtsi` (`qseecom@86d00000`)
