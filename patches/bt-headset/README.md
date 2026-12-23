# Bluetooth: музыка, звонки через гарнитуру, кнопки. OnePlus 6T (fajita)

Состояние на 2026-12-23. **С настоящей гарнитурой не проверялось ничего**, её не было рядом.

| Что | Состояние |
|---|---|
| Музыка: LDAC, aptX HD, aptX, AAC, SBC, SBC-XQ, LL, FastStream, Opus | всё есть в PipeWire 1.6.12 Sisyphus, кодеки зарегистрированы в BlueZ; передача не проверена |
| Кнопки и название песни | `mpris-proxy` работает как служба сеанса |
| Гарнитура видит звонки (звонок, ответ, отбой, номер) | мост PipeWire → ModemManager включён, модем находит |
| Голос звонка в гарнитуре | нужны ядро op6t2 (`../kernel-op6t2`) и проверка |
| Микрофон гарнитуры в программах | PipeWire через HCI, не проверено |
| Заряд гарнитуры, автоподключение, выбор гарнитуры для музыки | штатные BlueZ, UPower, WirePlumber; не проверено |
| BLE | поиск устройств работает |

aptX Adaptive, aptX Lossless и LE Audio нет: первые закрытые, для LE Audio чип (Bluetooth 5.0) не подходит.

## Установка

    sudo apt-get install bluez-mpris-proxy
    ./install.sh            # от пользователя; откат: ./install.sh uninstall

Ставит `60-bt-calls.conf` (WirePlumber), `KernelExperimental` в `/etc/bluetooth/main.conf`, службу `bt-call` и значок
«Звонок: гарнитура или телефон». WirePlumber читает настройки при запуске, то есть после перезагрузки.
На ядре без `bluetooth-audio` в dtb (op6t1, op6t2-nobt) `bt-call` не запускается, голос звонка остаётся в телефоне.

## Звонок

    модем → ADSP (q6voice) → AFE SLIMBUS_7_RX/TX → SLIMbus 2 (0x17240000) → WCN3990 → SCO → гарнитура

Так же сделано в OxygenOS. `bt-call` ждёт звонка (сигналы ModemManager, без звонка спит), переводит гарнитуру на CVSD,
сам открывает SCO с путём данных 1 и переключает порты в микшере. Если гарнитура закрыла SCO (кнопка, выключение,
расстояние), звук возвращается в телефон до конца звонка. Обратно: значок или `bt-call toggle`.

SCO открывает `bt-call`, а не PipeWire с `bluez5.hw-offload-sco`: тот ключ общий и отключил бы микрофон гарнитуры в программах.

| патч ядра | что делает |
|---|---|
| 0001 | `slim-ngd`: второй контроллер. В mainline для него неверный адрес регистров (0x5000 вместо 0x1000) |
| 0002 | q6afe, q6voice, q6cvp, sdm845: порты `SLIMBUS_7`, 8 кГц моно. Поверх `../echo/kernel` |
| 0003 | кодек `wcn3990-slim`: порты и каналы SCO чипа (157 к гарнитуре, 161 от неё) |
| 0004 | `hci_qca`: разрешить WCN3990 вывод SCO мимо HCI |
| 0005 | DT: второй SLIMbus, его DMA, две линии звуковой карты |
| 0006 | `q6voice`: пересоздать путь при смене портов во время звонка. Нужен и для USB-C, и для громкой связи |

Чип команду Enhanced Setup Synchronous Connection поддерживает (`hciconfig hci0 commands`, октет 29, бит 3).
Черновик sdm845-mainline (MR !99) с двумя контроллерами ронял телефон в EDL. Вероятная причина в адресе из 0001, это
предположение. На этот случай в op6t2 есть пункт загрузки `op6t2-nobt`.

## Проверка человеком

1. **Музыка** (можно на op6t1). Подключить наушники в настройках, включить песню. Кодек:
   `pactl list cards | grep -A1 'Active Profile'`. Проверить паузу кнопкой, громкость, заряд; выключить и включить наушники.
2. **op6t2 без гарнитуры**: `sudo journalctl -k -b | grep -iE 'slim|wcn3990|HFP'` (две строки `SLIM controller Registered`
   и `HFP non-HCI data transport is supported`), `systemctl --user status bt-call` (active). Звонок у уха: слышно, эха нет.
3. **op6t2 с гарнитурой**: позвонить. Голос в гарнитуре в обе стороны. Значок «Звонок: гарнитура или телефон» туда и обратно.
   Входящий: ответить и положить трубку кнопкой.
   Журнал: `journalctl --user -u bt-call`, в ядре `SCO rx up, 8000 Hz, channel 157` и `path 1: ports …`.

| признак | где смотреть |
|---|---|
| `Operation not supported` в журнале `bt-call` | нет патча 0004 или `KernelExperimental` |
| `not on the bus` | ножки 73/74: `sudo grep -E 'gpio7[34]' /sys/kernel/debug/pinctrl/*/pinmux-pins`; ждём, что их переключит ADSP |
| `capability exchange timed-out` | второй контроллер не поднялся в ADSP |
| порты поднялись, тишина | `sudo btmon`: путь данных в `Enhanced Setup Synchronous Connection` должен быть 1 |
| писк или шум | гарнитура осталась на mSBC, нужен CVSD |

## Ограничения

- Звонок только в CVSD, 8 кГц. Для mSBC нужны 16 кГц в `sdm845.c` и `q6cvp.c`; браться после проверки 8 кГц.
- Наушники, умеющие только SBC, получают обычный SBC: так решено в PipeWire ради устойчивости. SBC-XQ один раз выбрать вручную:
  `pactl set-card-profile $(pactl list cards short | awk '/bluez/{print $2}') a2dp-sink-sbc_xq`, дальше выбор запоминается.
- Перевод звука на гарнитуру её собственной кнопкой не работает (SCO тогда принимает PipeWire), только значком.
- `bt-call --selftest` проверяет разбор вывода и порядок переключения без железа.
