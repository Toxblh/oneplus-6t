# Ускоритель сети IPA 3.5.1

Коротко: работает и служит дорогой между модемом и Linux. Аппаратная раздача интернета (NAT без процессора) в открытом драйвере не сделана, но на скоростях LTE она почти не нужна.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026, [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
Блок IPA версии 3.5.1 по адресу `1e40000`, со своим движком DMA (GSI) [К, Т]. Прошивка `ipa_fws.mbn`, загружает её Linux (`qcom,gsi-loader = "self"`) [К].

## Драйвер
- `drivers/net/ipa/`, настройки в `data/ipa_data-v3.5.1.c`; каналы разбирает `drivers/net/ethernet/qualcomm/rmnet/`. Открытые, прошивка закрытая.
- Интерфейсы: `rmnet_ipa0`, поверх него `qmapmux0.0` (интернет) и `qmapmux0.1` (IMS) [Т].

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Передача данных модема | не нашёл | есть | работает, ошибок приёма 0 [Т] | ничего |
| Запрос полосы памяти | не нашёл | не смотрел | пик 600 МБ/с, средняя 80 МБ/с, частота блока 75 МГц (`ipa_data-v3.5.1.c`) [К] | для 1 Гбит/с (125 МБ/с) запас по пику есть |
| Склейка пакетов на приём | есть | есть | да, буфер 8 КБ, ожидание до 500 мкс [К] | - |
| Контрольные суммы | есть | есть | в обе стороны, MAPv4 [Т] | MAPv5 только с IPA 4.5 [К] |
| Размер пакета | не нашёл | не смотрел | 1500 (`IPA_MTU`) [К] | - |
| Несколько каналов (APN) | есть [Д1] | есть | 2 сразу: интернет и IMS [Т] | - |
| NAT, фильтры, маршруты в железе | есть [К] | есть [П] | нет | `ipa_main.c`: «more advanced functionality is not currently supported» |

## Для чего пригодится
Мобильный интернет, раздача по Wi-Fi и USB, VoLTE. Данные по LTE будят телефон прерыванием `ipa` [Р].

## Что улучшить
1. **Ничего срочного.** Предел скорости сейчас задают сеть и модем, а не IPA [П].
2. Аппаратный NAT для раздачи: большая работа в ядре, выигрыш только в заряде при долгой раздаче. Не стоит.

## Чего не хватает драйверу (сверено 26.12.2026)
| Возможность | Готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Зависание передачи после простоя | [правка в ядре, август 2026](https://github.com/torvalds/linux/commit/3cbfd627ee720f3d2460d2cbe2fe9e4130240db6): на Fairphone 6 интернет пропадал насовсем за часы [Д] | есть, `0084`, стоит модулем `ipa` [К] | сделано |
| NAT в железе | OnePlus: [таблица NAT](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/platform/msm/ipa/ipa_v3/ipa_nat.c#L851), [фильтры](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/platform/msm/ipa/ipa_v3/ipa_flt.c#L1089), [маршруты](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/platform/msm/ipa/ipa_v3/ipa_rt.c#L1128); управляет ими [ipacfg-mgr](https://android.googlesource.com/platform/hardware/qcom/sdm845/data/ipacfg-mgr/) | нет | месяцы, риск высокий. Патчей для основного ядра не нашли |
| Раздача по USB и Wi-Fi мимо процессора | [rndis_ipa](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/platform/msm/ipa/ipa_clients/rndis_ipa.c), [Wi-Fi (WDI)](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-20/drivers/platform/msm/ipa/ipa_v3/ipa_uc_wdi.c) | нет, через процессор | то же |
| Склейка пакетов на передачу | уже в ядре: `rmnet_vnd.c`, `ETHTOOL_COALESCE_TX_AGGR` [К] | какие значения стоят, не смотрели | `ethtool -c` на интерфейсе, минуты; польза не измерена |

## Источники
- [Д1] Документация ядра `Documentation/networking/device_drivers/cellular/qualcomm/rmnet.rst`: каналы и склейка пакетов.
- Код ядра 7.1: `ipa_main.c`, `ipa_endpoint.h`, `ipa_sysfs.c`, `data/ipa_data-v3.5.1.c`, `sdm845-oneplus-common.dtsi`.
- [patches/sleep](../../patches/sleep/README.md): пробуждения от LTE.
- [История драйвера IPA](https://github.com/torvalds/linux/commits/master/drivers/net/ipa): в 2026 году добавляли новые чипы и чинили ошибки, раздачи в железе нет.
