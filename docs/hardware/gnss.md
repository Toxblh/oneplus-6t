# Навигация: GPS, ГЛОНАСС, Galileo, BeiDou

Коротко: приёмник есть, 24.12.2026 он впервые быстро нашёл место: 13 секунд, 7 спутников. Дома не ловит, точность и устойчивость не проверены.

Метки: [К] код или DT, [Т] видно на телефоне 24.12.2026, [Р] наш репозиторий, [Д] документация, [П] предположение.

## Железо
Приёмник внутри модема, на той же прошивке. Доступ через QMI LOC (служба 16) [Р]. Внешним усилителем и антенной управляет модем, в DT OnePlus для GPS ничего нет [Р].

## Драйвер
- Драйвера ядра нет, `/dev/gnss*` тоже. Координаты считает закрытая прошивка модема.
- Программы, все открытые: ModemManager, `gnss-all.service` (подсказки и журнал), `gnss-unlock.service`, GeoClue 2.8.2 с нашей правкой, GPS Test [Т].

## Возможности
| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Системы | GPS, ГЛОНАСС, BeiDou, Galileo, QZSS [Д1] | GPS, ГЛОНАСС, BeiDou, Galileo [Д2] | включены GPS, ГЛОНАСС, BeiDou, Galileo (`gnss_config` 0x0f) [Р]; значение битов предположительное | ModemManager сам просит только GPS, остальное включает `gnss-all` |
| Две частоты L1+L5 | у Qualcomm появились в Snapdragon 855 [Д3] | не заявлены [Д2] | нет [П] | железо |
| Первый фикс | не нашёл | на этом аппарате 3D не было, со слов владельца [Р] | 13 с, 7 спутников, HDOP 1,0, с подсказками [Т]; 23.12 было 10 минут, 2D [Р] | дома сигнала нет |
| Точность | не нашёл | не нашёл | не измерена | нужна сверка на улице |
| Орбиты XTRA | есть | есть | вводятся, запас 158 ч [Т] | ModemManager шлёт старую команду, обошли своим скриптом |
| Время и примерное место | есть | есть | вводятся при включении [Т] | - |
| Помощь сети (SUPL, MSA/MSB) | есть, модем объявляет обе [Т] | настроен `supl.google.com` [Р] | не используется | подсказок хватает |
| Геозоны в модеме | команды есть в QMI LOC [К] | не проверял | не используется | нет программы, ответ прошивки не проверен |
| Накопление точек во сне | команды есть в QMI LOC [К] | не проверял | не используется | то же |
| Сырые измерения | сообщение `0x0086` есть в QMI LOC [К] | не проверял | нет | не проверено на этой прошивке |

**Про «слышен только шум».** Записи 22.12 верны для того дня и места: «видны» были и спутники под горизонтом. Фикс 24.12 с 7 спутниками показывает, что тракт не мёртв. Он один, и с картой его в журнале не сверяли.

## Для чего пригодится
Карты и такси, запись прогулок, точное время, место в экстренном случае, поиск телефона.

## Что улучшить
1. **Три выхода на улицу с GPS Test**, сверить с картой и посмотреть `journalctl -u gnss-all`. Труд малый, риска нет. Без этого остальное рано.
2. **Проверить контакт антенны** при вскрытии: усиление бывало почти на пределе [Р]. Польза высокая, риск вскрытия.
3. **Слот B**: новая прошивка модема. После фикса 24.12 ради одного GPS рисковать не стоит.
4. Геозоны и накопление точек: экономят заряд при записи пути. Сначала узнать, отвечает ли прошивка. Труд средний, риск малый.
5. Предложить правку GeoClue в upstream. Труд малый.

## Чего не хватает драйверу (сверено 26.12.2026)
| Возможность | Готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Орбиты XTRA через ModemManager | [#1128](https://gitlab.freedesktop.org/mobile-broadband/ModemManager/-/issues/1128), правка приложена: ответ модема приходит раньше, чем его ждут | [ошибка есть в 1.24.2](https://gitlab.freedesktop.org/mobile-broadband/ModemManager/-/blob/1.24.2/src/mm-shared-qmi.c#L6683) [К]; вероятно, поэтому он и не видит ввод орбит [П]. Обошли `gnss-all` | малый, риск малый, но команду ввода `0x35` это не меняет |
| Все системы в строках NMEA | [MM !1459](https://gitlab.freedesktop.org/mobile-broadband/ModemManager/-/merge_requests/1459), не принята; нужна [libqmi !467](https://gitlab.freedesktop.org/mobile-broadband/libqmi/-/merge_requests/467) | делает `gnss-all` [Р] | ждать, потом убрать своё |
| Узнать, какие системы включены | QMI LOC [`0x00BF` чтение, `0x00B8` запись](https://github.com/qualcomm-linux/location-apis-qcom/blob/aa950a783a4b8fbb41807bab4d840d44643878a9/loc_api/loc_api_v02/location_service_v02.h#L26279), биты описаны [там же](https://github.com/qualcomm-linux/location-apis-qcom/blob/aa950a783a4b8fbb41807bab4d840d44643878a9/loc_api/loc_api_v02/location_service_v02.h#L20430) | судим по битам `gnss_config`, это догадка [Р] | чтение: час, риска нет; ответ прошивки не проверен |
| Сырые измерения | [сообщение `0x0086`](https://github.com/qualcomm-linux/location-apis-qcom/blob/aa950a783a4b8fbb41807bab4d840d44643878a9/loc_api/loc_api_v02/location_service_v02.h#L26162), включается [битом `0x01000000`](https://github.com/qualcomm-linux/location-apis-qcom/blob/aa950a783a4b8fbb41807bab4d840d44643878a9/loc_api/loc_api_v02/location_service_v02.h#L712) | не запрашивали | день; ответ прошивки не проверен |
| Геозоны и накопление точек | [`0x0063`](https://github.com/qualcomm-linux/location-apis-qcom/blob/aa950a783a4b8fbb41807bab4d840d44643878a9/loc_api/loc_api_v02/location_service_v02.h#L26071), [`0x0076`](https://github.com/qualcomm-linux/location-apis-qcom/blob/aa950a783a4b8fbb41807bab4d840d44643878a9/loc_api/loc_api_v02/location_service_v02.h#L26124) | нет | средний, сначала спросить прошивку |

## Источники
- [Д1] [Qualcomm, Snapdragon 845](https://www.qualcomm.com/smartphones/products/8-series/snapdragon-845-mobile-platform.md): список спутниковых систем; двух частот на странице нет.
- [Д2] [OnePlus 6T](https://www.oneplus.com/uk/6t/specs): GPS, GLONASS, BeiDou, Galileo.
- [Д3] [EUSPA о Snapdragon 855](https://www.euspa.europa.eu/newsroom-events/news-archive/qualcomm-launches-snapdragon-dual-frequency-and-5g): двухчастотный приём E1/E5a, L1/L5.
- [К] [заголовок QMI LOC](https://github.com/qualcomm-linux/location-apis-qcom/blob/aa950a783a4b8fbb41807bab4d840d44643878a9/loc_api/loc_api_v02/location_service_v02.h) (читали копию): 0x0063 геозона, 0x0075 и 0x0076 накопление.
- [patches/modem](../../patches/modem/README.md), [tuner-gnss/RESEARCH.md](../../tuner-gnss/RESEARCH.md).
- [ex_location](https://github.com/mlainez/ex_location): чужой клиент QMI LOC через QRTR для Fairphone 3, пример без ModemManager.
- [libqmi !493](https://gitlab.freedesktop.org/mobile-broadband/libqmi/-/merge_requests/493): в 1.38 состояние спутника сдвинуто на единицу, а BeiDou и QZSS не названы. Нас не касается, пока читаем NMEA.
