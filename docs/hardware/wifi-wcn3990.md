# Wi-Fi: Qualcomm WCN3990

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
| Monitor | - | не нашёл | режим заявлен [Т], отдельный vdev в `ath10k_monitor_start` [К] | не проверено; рвёт обычную связь [П] |
| Расстояние до точки (RTT/FTM) | прошивка: `RTT enabled`, роль ответчика нет [Т] | настройка RTT в ini [Р]; LineageOS функцию не объявляет [Д: 5] | нет | `ath10k_wmi_event_rtt_measurement_report` только пишет в отладку [К] |
| NAN (Wi-Fi Aware) | прошивка: `NAN enabled` [Т] | `gEnableNanSupport=1` [Р]; LineageOS не объявляет [Д: 5] | нет | в ath10k нет кода NAN [К] |
| Пробуждение (WoWLAN) | разрыв, magic packet, 22 образца, поиск 16 сетей [Т] | не нашёл | выключено [Т] | не настроено |
| Спектр эфира | - | не нашёл | `CONFIG_ATH10K_SPECTRAL=y`, узлы `spectral_*` есть [Т], команды в `wmi-tlv.c` есть [К] | на WCN3990 не проверено; пишут 64-256 точек, 64 не годятся для 80 МГц [Д: 6] |
| Снижение мощности (SAR) | - | не проверяли | `set_sar_specs` есть [Т, К] | никто не задаёт |
| Wi-Fi 6, 6 ГГц | нет в чипе | нет | нет | железо |

`iw` пишет про ширину «(reserved)»: прошивка заявляет 160/80+80 вместе с полем Extended NSS = 1, такого сочетания в таблице стандарта нет [Т, Д: 7].

## Для чего пригодится

Интернет, раздача, экран на ТВ (Miracast), передача файлов напрямую. RTT: положение внутри здания, где GPS не слышен. Спектр: увидеть, чем забит эфир.
WoWLAN: будить спящий телефон сообщением по сети.

## Что улучшить

1. **Собрать ядро с `wifi/0001-0003`** и проверить 5 ГГц на 80 МГц. Самое полезное.
2. После успеха снять закрепление на 2,4 ГГц: до трёх раз быстрее по расчёту. Одна команда.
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
8. «ini» с меткой [Р]: заводской файл настроек Wi-Fi OxygenOS, разобран нами, в репозиторий не кладём. Наше: [patches/wifi](../../patches/wifi/README.md), [OXYGEN-DIFF](../../patches/OXYGEN-DIFF.md).
