# Wi-Fi: Qualcomm WCN3990

**26.12.2026, замирания почти исчезли: прошивке не сообщали, что в сети защищены управляющие кадры (PMF) [Т].**
Она слала запрос на склейку пакетов (ADDBA) незащищённым, роутер молчал, склейки не было. То же нашли на Surface Pro X:
[ответы сразу за 105 и 205 мс](https://lists.infradead.org/pipermail/ath10k/2026-November/017489.html), и на comma four (SDM845): [13 → 243 Мбит/с](https://lists.infradead.org/pipermail/ath10k/2026-December/017645.html).
Лечит один бит в `firmware-5.bin`, как поставить: [patches/wifi](../../patches/wifi/README.md). В журнале теперь `features wowlan,mfp,…`.

| После правки, 5 ГГц | Ответов | Дольше 30 мс | В среднем |
|---|---|---|---|
| ping каждые 20 мс | 900 из 900 | 0,9 % (раньше около 20 %) | 5,9 мс |
| ping каждые 100 мс | 150 из 150 | 1,3 % | 5,5 мс |
| ping каждые 200 мс | 100 из 100 | 56 дольше 50 мс (до правки 62) | 61 мс (77) |

Последняя строка: вероятно, энергосбережение, телефон между редкими пакетами спит и забирает их по маяку роутера [П]. Через ssh к телефону 240-266 Мбит/с, от него 99; до правки скорость не мерили.
Прежние 20 % сняты в другой день и, возможно, с другим шагом ping, поэтому сравнение приблизительное.

**25.12.2026, до правки: каждые 1,33-1,43 с связь замирает на 102-113 мс** (один маяк роутера), около 20 % пакетов идут дольше 30 мс. Отсюда
рывки показа экрана. Есть с чистой загрузки и на 2,4, и на 5 ГГц (каналы 8, 44, 52). Не виноваты: роутер, Bluetooth, GPS, радио сотовой, Wi-Fi Direct,
энергосбережение, ANI, «Луч». Ядро и ath10k в это время прошивке ничего не приказывают. **26.12:** файл платы ни при чём
(`bdwlan.bin` 22-25 %, `t0a` 26 %, шаг тот же 1,33 с), зарядка тоже. Не проверены: патчи `0001-0003`, другая прошивка.

**25.12.2026: 5 ГГц работает,** 80 МГц, линия 780 Мбит/с, 2999 пакетов из 3000; закрепление на 2,4 ГГц снято. Задержка скачет 3-130 мс, и без энергосбережения тоже; подозрение на общий с Bluetooth чип. Ниже состояние до этого.

Коротко: Wi-Fi 5 (802.11ac), две антенны, 2,4 и 5 ГГц. На 2,4 ГГц работает устойчиво. На 5 ГГц данные не идут, если роутер работает шириной 160 МГц; патч готов и ждёт сборки ядра ([разбор](../../patches/wifi/README.md)). Пока телефон закреплён на 2,4 ГГц.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026 (ядро op6t1), [Р] записано у нас, [Д] документация, [П] предположение.

## Железо

- Один чип на Wi-Fi и Bluetooth. MAC и процессор Wi-Fi стоят внутри SDM845, регистры `0x18800000` [К: `sdm845.dtsi`, `wifi@18800000`].
- Питание VDD 0,8 / 1,8 / 1,3 / 3,3 В, у каждой антенны своя линия 3,3 В (`ch0`, `ch1`) [К: `sdm845-oneplus-common.dtsi`].
- Прошивка `WLAN.HL.2.0.c8` от 10.09.2019, её запускает модем (`wlanmdsp.mbn`). Модем упал: Wi-Fi упал вместе с ним [Т, Р].
- Плата отвечает номером `0xff`, драйвер берёт запись `oneplus_sdm845`. Она для ранних инженерных плат; с 24.12 стоит и загружен верный `bdwlan.t0a` [Р: [patches/wifi](../../patches/wifi/README.md)].

## Драйвер

`ath10k_snoc` + `ath10k_core` + `mac80211`, `drivers/net/wireless/ath/ath10k/`. **Открытый, прошивка закрытая.** В Android был другой драйвер, `qcacld` (`CONFIG_QCA_CLD_WLAN=y`) [Д: 1].
Программы: wpa_supplicant 2.12.2, NetworkManager 1.58.1, `iw` 6.17 [Т].

## Возможности

| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Стандарт, потоки | 802.11ac, 2x2, MU-MIMO [Д: 2, 3] | то же, `gEnable2x2=1` [Р: ini] | 2x2, антенны 0x3 [Т] | ничего |
| Скорость 5 ГГц, 80 МГц | 867 Мбит/с (2 потока, MCS 9, расчёт по стандарту) | то же | заявлено MCS 0-9 на 2 потоках [Т], скорость не мерили | обрывы на 5 ГГц [Р] |
| Скорость 2,4 ГГц | 300 Мбит/с при 40 МГц (расчёт) | 20 МГц: `gChannelBondingMode24GHz=0` [Р] | приём 270 Мбит/с, 40 МГц, MCS 15 [Т] | VHT на 2,4 ГГц ath10k не включает [К: `ath10k_mac_setup_ht_vht_cap`] |
| 160 и 80+80 МГц | прошивка заявляет оба (VHT cap `0x739139fa`) [Т] | ограничено 80 МГц: `gVhtChannelWidth=2` [Р] | **заявлено, но данные не проходят** [Т] | патч `wifi/0001` убирает заявку |
| MU-MIMO, направленный луч | приём MU, луч SU в обе стороны | `gEnableMuBformee=1` [Р] | заявлено: SU beamformer и beamformee, MU beamformee [Т] | нужен роутер с MU |
| Каналы | 1-13, 36-165 | страна из сети [Р] | 12, 13 и 100-128 выключены, регион радио US [Т] | в файлах платы OnePlus регион 0, ядро читает его как США [Т]; патч `wifi/0003` |
| WPA3, 802.11r, 802.11w | не нашёл | не проверяли | дома вход по FT-SAE [Р]; сейчас сеть WPA2 с защитой кадров [Т] | - |
| 802.11k/v | - | `gRrmEnable=1` [Р] | RRM заявлен [Т], переход не проверен | проверить |
| OWE, DPP (вход по QR) | - | не проверяли | wpa_supplicant собран с DPP 2 [Т], не проверено | нет приложения |
| Точка доступа, P2P | 2 канала сразу | до 8 клиентов [Р, Д: 4] | до 32 клиентов (`TARGET_TLV_NUM_STATIONS`) [К, Т], см. [раздачу](hotspot-tethering.md) | не проверено |
| Прямая связь TDLS | прошивка умеет, и вне канала [Т] | включена [Р] | 1 интерфейс TDLS (`TARGET_TLV_NUM_TDLS_VDEVS`) [К] | не проверено |
| Monitor | - | не нашёл | режим заявлен [Т], отдельный vdev в `ath10k_monitor_start` [К] | **не включать:** на 6T с прошивкой c8-00025 через 1-2 с [падает прошивка и с ней модем](https://lists.infradead.org/pipermail/ath10k/2026-December/017618.html) [Д] |
| Расстояние до точки (RTT/FTM) | прошивка: `RTT enabled`, роль ответчика нет [Т] | настройка RTT в ini [Р]; LineageOS функцию не объявляет [Д: 5] | нет | `ath10k_wmi_event_rtt_measurement_report` только пишет в отладку [К] |
| NAN (Wi-Fi Aware) | прошивка: `NAN enabled` [Т] | `gEnableNanSupport=1` [Р]; LineageOS не объявляет [Д: 5] | нет | в ath10k нет кода NAN [К] |
| Пробуждение (WoWLAN) | разрыв, magic packet, 22 образца, поиск 16 сетей [Т] | не нашёл | выключено [Т] | не настроено |
| Спектр эфира | - | не нашёл | `CONFIG_ATH10K_SPECTRAL=y`, узлы `spectral_*` есть [Т], команды в `wmi-tlv.c` есть [К] | на WCN3990 не проверено; пишут 64-256 точек, 64 не годятся для 80 МГц [Д: 6] |
| Снижение мощности (SAR) | - | не проверяли | `set_sar_specs` есть [Т, К] | никто не задаёт |
| Wi-Fi 6, 6 ГГц | нет в чипе | нет | нет | железо |

`iw` пишет про ширину «(reserved)»: прошивка заявляет 160/80+80 вместе с полем Extended NSS = 1, такого сочетания в таблице стандарта нет [Т, Д: 7].

## Чего не хватает драйверу (поиск 26.12.2026)

| Возможность | Где готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Флаг PMF: склейка пакетов в сетях WPA3 и WPA2 с PMF | бит `mfp-support` в `firmware-5.bin`, [файл и проверка](https://lists.infradead.org/pipermail/ath10k/2026-December/017630.html); [патч ядра](https://lists.infradead.org/pipermail/ath10k/2026-October/017358.html) с тем же действием отозван в пользу файла, но [проверен на OnePlus 6 и 6T](https://lists.infradead.org/pipermail/ath10k/2026-December/017626.html); так же делает [драйвер OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/staging/qcacld-3.0/core/wma/src/wma_mgmt.c) (`WMI_PEER_PMF`) | да, с 26.12.2026 [Т] | один байт и перезагрузка; откат: удалить файл |
| Модем спит после отключения от Wi-Fi | [VDEV_STOP раньше VDEV_DOWN](https://lists.infradead.org/pipermail/ath10k/2026-December/017651.html): на OnePlus 6 во сне было 100-270 мА, стало 18-20 | `wifi/0004`, без двух правок до него [Т] | малый, нужны и [две правки до него](https://lists.infradead.org/pipermail/ath10k/2026-December/017633.html); на рассмотрении |
| Не ждать 3 с при удалении ключа | [одна строка в `wmi-tlv.c`](https://lists.infradead.org/pipermail/ath10k/2026-December/017649.html): ответ приходит через 1,6 мс, его не слушали | свой обход, `wifi/0002` | малый; чище нашего |
| Сон с WoWLAN без ложных пробуждений | [фильтр action-кадров и причина пробуждения](https://lists.infradead.org/pipermail/ath10k/2026-December/017641.html), v3; без него OnePlus 6 просыпался за 1 с | нет [К]; WoWLAN включает `op6t-sleep`, у нас сон держится [Р] | средний; брать, если появятся пробуждения с причиной 38 |
| Склейка, разрезанная между сообщениями прошивки | [v3, август 2026](https://lists.infradead.org/pipermail/ath10k/2026-August/017217.html) | другой вариант уже в ядре [Р] | при обновлении ядра |
| Расстояние до точки (RTT) | [`wma_features.c`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/staging/qcacld-3.0/core/wma/src/wma_features.c), `wma_start_oem_req_cmd`: драйвер лишь передаёт запрос, разбор в закрытой службе [П] | нет | большой |
| NAN | [`wma_nan_datapath.c`](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/staging/qcacld-3.0/core/wma/src/wma_nan_datapath.c) | нет | большой, собеседников нет |

**Проверка PMF** (шаг 2 сделан 26.12.2026, стоит на телефоне):
1. Без файлов: отключить PMF в профиле (`nmcli con modify СЕТЬ wifi-sec.key-mgmt wpa-psk wifi-sec.pmf disable`), если роутер пускает по WPA2, и повторить ping. Замирания пропали: причина та. Вернуть прежние значения.
2. Файл в каталог, который ядро читает раньше штатного: копию `firmware-5.bin` (60 байт, md5 `d16e3444f68ee48c548a891b9f9279e1`) положить в
   `/lib/firmware/updates/ath10k/WCN3990/hw1.0/`, затем `printf '\x10' | dd of=firmware-5.bin bs=1 seek=33 conv=notrunc`. Должно выйти md5 `7218bcced78fedb354472ea6c6510539`
   (проверено на ноутбуке, совпадает с письмом). После перезагрузки в журнале `features wowlan,mfp,…`. Откат: удалить копию.

## Для чего пригодится

Интернет, раздача, экран на ТВ (Miracast), передача файлов напрямую. RTT: положение внутри здания, где GPS не слышен. Спектр: увидеть, чем забит эфир.
WoWLAN: будить спящий телефон сообщением по сети.

## Что улучшить

1. Сделано: бит PMF в `firmware-5.bin`.
2. Патч «VDEV_STOP раньше VDEV_DOWN» стоит (`wifi/0004`), польза у нас не доказана: см. [сон](sleep-power.md). (`wifi/0001-0003` стоят, 2,4 ГГц больше не закреплён.)
3. WoWLAN по образцу: сообщения и звонки мессенджеров во сне. Труд средний. Риск: лишние пробуждения и расход батареи; сначала замер.
4. RTT: свой код в ath10k (команда, разбор ответа, cfg80211 PMSR). Труд большой, нужна точка с FTM. Пока не стоит.
5. 160 МГц, NAN: не делать. На первом нет данных, для второго нет программ и собеседников.

## Источники

1. [Настройки ядра OnePlus 6/6T в LineageOS](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/configs/enchilada_defconfig): `CONFIG_QCA_CLD_WLAN=y`.
2. [Snapdragon 845, описание Qualcomm](https://www.qualcomm.com/media/documents/files/snapdragon-845-mobile-platform-product-brief.pdf): 802.11ac 2x2 с MU-MIMO.
3. [OnePlus 6T, характеристики](https://www.oneplus.com/global/6t/specs): 2x2 MIMO, 802.11 a/b/g/n/ac. [DeviWiki](https://deviwiki.com/wiki/Qualcomm): WCN3990, AC1200, MU-MIMO.
4. [WCNSS_qcom_cfg.ini из LineageOS](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-21/wifi/WCNSS_qcom_cfg.ini): `gVhtChannelWidth=2` (80 МГц), `gSoftApMaxPeers=8`, NAN, RTT.
5. [common.mk из LineageOS](https://raw.githubusercontent.com/LineageOS/android_device_oneplus_sdm845-common/lineage-21/common.mk): объявлены wifi, direct, passpoint; aware и rtt нет.
6. [ath10k spectral scan](https://wireless.docs.kernel.org/en/latest/en/users/drivers/ath10k/spectral.html).
7. [iw, util.c](https://git.kernel.org/pub/scm/linux/kernel/git/jberg/iw.git/plain/util.c): таблица `nss_ratio_tbl`.
8. Чужие работы рядом: [тот же разбор PMF для 6T](https://github.com/atoll-os/linux-fajita/issues/23), [замер энергосбережения на 6T](https://github.com/atoll-os/atoll/issues/287) (ping 73 и 52 мс, без него 9 и 8), [похожие шаги 102 и 204 мс на RG 55G1](https://github.com/retroforge-linux/os-build/issues/27), причину там не нашли. Ядро с патчами: [sdm845-next](https://codeberg.org/sdm845/linux).
9. «ini» с меткой [Р]: заводской файл настроек Wi-Fi OxygenOS, разобран нами, в репозиторий не кладём. Наше: [patches/wifi](../../patches/wifi/README.md), [OXYGEN-DIFF](../../patches/OXYGEN-DIFF.md).
