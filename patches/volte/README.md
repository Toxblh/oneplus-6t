# VoLTE (IMS) на OnePlus 6T / ALT Mobile

## РАБОТАЕТ (с 2026-12-22 19:30, Tele2 RU, ядро op6t1)

На 30.12.2026 службы `81voltd`, `volte` и `call-watch` стоят и запускаются при загрузке.

IMS зарегистрирован, входящий звонок 38 с целиком на LTE, звук есть. Рабочая установка:

```sh
sudo ./efs-files.sh on && sudo reboot            # модем работает на копии EFS в /var/lib/rmtfs-volte
sudo python3 qmi-pdc.py 46:31:A6:88:FF:A1:24:78:98:E8:37:FC:E5:BC:5A:34:3F:CD:51:23   # ROW_Commercial на обе подписки
# модем при загрузке сам выбирает Oversea-Commercial_DS по SIM, поэтому удалить его (из копии):
sudo qmicli -d qrtr://0 -p --pdc-delete-config=software,76:36:D5:50:47:47:D7:8D:C9:A1:E8:5F:78:75:93:CB:3D:E7:87:F2
sleep 30                                         # модем пишет EFS с задержкой ~20 с
sudo install -m755 volte.sh /usr/local/bin/ && sudo install -m644 volte.service /etc/systemd/system/
sudo systemctl enable 81voltd volte.service && sudo reboot
sudo python3 qmi-imsa.py                         # sub 0: reg 0x12 = 2 -> зарегистрирован
```

Откат: `sudo systemctl disable 81voltd volte.service; sudo ./efs-files.sh off; sudo reboot` (разделы EFS не менялись).

- `qmicli --imsa-get-*` всегда отвечает `InvalidOperation (70)`: нужна привязка к подписке (IMSA bind),
  её делает `qmi-imsa.py`. Это не признак выключенного IMS. Вывод содержит номер телефона.
- Звонки 2026-12-22 19:31–19:40: оба входящих остались на LTE; из трёх исходящих на LTE прошёл один (19:34),
  два (19:35, 19:37) ушли в 3G (CSFB) ещё при наборе. Причина не найдена.
- В исходящих 19:34 (LTE) и 19:35 (3G) собеседник сначала не слышал голос, во втором он появился сам.
  В 19:39 (входящий, LTE) всё работает. Причина не найдена; подозрение на AEC, когда оба телефона в одной комнате.
  Для сравнения: `AEC=0` в `/etc/default/oneplus-aec`, затем вне звонка `sudo systemctl restart oneplus-aec`.
- Не проверено: эхо у собеседника, SMS через IMS, экстренные вызовы.

Ниже исходный план и история: «сейчас» в них значит 22.12.2026, днём.

Состояние до включения VoLTE (2026-12-22, днём). Голос шёл через CSFB (2G/3G), данные по LTE работают.

## Как это устроено на SDM845

* Весь IMS-стек (SIP, регистрация, IPSec, AMR/EVS RTP) работает **в модеме**. Android-часть
  QTI IMS отвечает только за конфигурацию и UI.
* Linux нужно сделать три вещи:
  1. **MBN (MCFG) с включённым IMS.** Сейчас активен `Oversea-Commercial_DS`, и в нём вообще
     нет `/nv/item_files/ims/*`: IMS выключен, IMSA/IMSS отвечают `InvalidOperation (70)`.
     В `ROW_Commercial` (`generic/common/row/commerci`) есть `IMS_enable`, `voice_domain_pref`,
     `sms_domain_pref` и полный набор `qp_ims_*` с APN `ims`. Это Qualcomm-овский профиль
     «остальной мир с VoLTE», он уже загружен в PDC. Российского MBN (Tele2/MTS/Beeline/MegaFon)
     в прошивке нет (см. `mbn-on-modem_a.txt`).
  2. **QMI-сервис «IMS Data» (770) на стороне AP.** Модем сам просит AP поднять ims PDN
     (IMSD req 0x20). Это делает `81voltd` (Richard Acayan, postmarketOS): он создаёт через
     ModemManager bearer `apn=ims`. В ALT Sisyphus есть пакет **`81voltd` 1.2.0**. Я поставил
     его на телефон, юнит **выключен** (`disabled`/`inactive`). Скриптов в rpm нет.
  3. **Поднять netdev ims-bearer'а** (`qmapmux0.1`) и назначить на него адрес из bearer'а.
     Без этого SMS-over-IMS и регистрация падают (опыт на этом же 6T:
     danieljohnmorris.com/writing/omarchy-6t-calls-and-sms). Маршрут по умолчанию туда не ставим.
* **Звонки.** VoLTE-звонок модем отдаёт через тот же QMI VOICE. ModemManager видит его как
  обычный звонок: `mmcli --voice-create-call` и входящие работают без изменений (подтверждено
  на 6T с Three UK).
* **Звук.** Ядро уже открывает сессию `VoiceMMode1` (PCM `hw:0,6`, VSID `11C05000`, multimode).
  Через неё на SDM845 идут и CS-, и VoLTE-звонки (Android HAL тоже использует VOICEMMODE1
  для обоих). Поэтому путь q6voice/q6voiced должен остаться прежним. Риск: у автора блога
  на 6T звук при VoLTE так и не пошёл (PCM застрял в PREPARED). Вероятно, это их собственная
  поломка q6voiced (`PartOf=`). Проверять придётся вживую.

## Снятое состояние (только чтение)

| | |
|---|---|
| Прошивка | `MPSS.AT.4.0.c2.15-00007-SDM845_GEN_PACK-1.234724.1.235768.2` (2019-11) |
| Активный MBN | `Oversea-Commercial_DS` (без IMS) |
| В PDC загружено | 25 конфигов, в т.ч. `ROW_Commercial` id `46:31:A6:88:FF:A1:24:78:98:E8:37:FC:E5:BC:5A:34:3F:CD:51:23` |
| Сеть | Tele2 250/20, LTE B40, `IMS voice support: 'no'` (сеть не даёт VoPS, пока UE не заявит IMS) |
| NAS | `Voice domain preference: cs-preferred`, `Usage: voice-centric` |
| SIM | слот 2, есть **ISIM** (`isim (5)`, detected): IMPI/IMPU будут с карты |
| WDS профили | только `[1]` (APN пустой); attach APN `tt` |
| IMSA/IMSS | `InvalidOperation`; IMSP: `Internal` (сервис не поднят) |
| MM | 1.24.2, bearer multiplexed `qmapmux0.0`, ims станет `qmapmux0.1` |
| rmtfs | `rmtfs -r -P -s`: **EFS read-only**, записи модема живут только в RAM rmtfs |

Из последней строки следует, что смена MBN **не переживает перезагрузку телефона**
(откат «последней надежды» = reboot). Зато переживает рестарт модема (SSR): rmtfs при этом
не перезапускается. Поэтому для постоянной работы есть `volte.service`, он применяет MBN
на каждой загрузке. Альтернатива: убрать `-r` у rmtfs, чтобы EFS писался на диск. Это
постоянно, и решать это отдельно.

Бэкап EFS снят: на телефоне `~/volte/efs-backup/{modemst1,modemst2,fsg,fsc}.img`
(в образах IMEI, в git их не кладём).

## Файлы

* `volte.sh`: `status` (только чтение) | `mbn-row` | `mbn-orig` | `start` | `iface` | `stop`
* `volte.service`: автозапуск, проверен перезагрузками 22.12.2026
* `efs-files.sh`: `on` | `off`, модем работает на копии EFS в файлах, разделы не трогаются
* `qmi-pdc.py`: выбрать MBN на обеих подписках; `qmi-imsa.py`: состояние регистрации IMS
* `call-watch.py`, `call-watch.service`: каким путём прошёл звонок, см. ниже
* `mbn-on-modem_a.txt`: список MBN в `modem_a`
* `81voltd-protocol.md`: README 81voltd (протокол IMSD 0x20/0x21)

## Первый план, история (рабочая установка вверху)

Время: ~10 минут, из них ~1 минута модем недоступен.

```sh
ssh ТЕЛЕФОН
cd ~/volte
sudo ./volte.sh status                 # 0. исходное состояние

# 1. MBN с IMS. Модем перезагрузится (SSR), MM пересоздаст modem0, данные пропадут на ~30-60 с
sudo ./volte.sh mbn-row
#    проверить: SIM в слоте 2 (иначе: mmcli -m any --set-primary-sim-slot=2)
#               qmicli -d qrtr://0 -p --nas-get-system-selection-preference | grep Voice
#               -> ожидаем ims-ps-preferred / ps-preferred

# 2. IMS Data service + ims bearer
sudo ./volte.sh start                  # systemctl start 81voltd, ждёт bearer apn=ims, поднимает qmapmux0.1
journalctl -u 81voltd -b               # (для подробностей: G_MESSAGES_DEBUG=all через systemctl edit)

# 3. проверка регистрации
sudo ./volte.sh status
#    ожидаем: IMS voice support 'yes', imsa registration 'registered', services voip available

# 4. тестовый звонок (mmcli --voice-create-call / Calls); во время звонка смотреть
#    mmcli -o <call> (state active), journalctl -u ModemManager (call mode), /proc/asound/card0/pcm6*/sub0/status = RUNNING
```

Если модем не попросил ims PDN (у 81voltd пусто), а MM не может создать bearer с
`profile-id`, создать профиль вручную и перезапустить шаг 2:

```sh
mmcli -m any --3gpp-profile-manager-set="apn=ims,ip-type=ipv4v6,apn-type=ims"
```

Если ROW не регистрируется на Tele2, следующий кандидат: `Volte_OEM_Lab` (`oem/lab/volte_te`,
generic lab VoLTE). Переключение такое же: `activate` с другим описанием, через `cfg_id`.

### Откат

```sh
sudo ./volte.sh mbn-orig      # останавливает 81voltd и возвращает Oversea-Commercial_DS (модем снова SSR)
# или просто reboot телефона: rmtfs -r, EFS на диске не менялся
```

Восстанавливать бэкап EFS (`dd` обратно в modemst1/2) нужно только если когда-нибудь убрали
`-r` у rmtfs и что-то сломалось.

### Риски

* **Tele2 RU** может давать VoLTE только сертифицированным TAC/IMEI. OnePlus 6T официально
  продавался в РФ, но гарантии нет. Если IMS регистрируется, а `IMS voice support` остаётся `no`,
  значит, сеть не включила VoPS для этого абонента или аппарата.
* Прошивка модема 2019 года. ROW-профиль не настроен под Tele2: возможны проблемы с
  IPv4/IPv6 типом ims PDN (у Tele2 ims, по наблюдениям, IPv4v6).
* SMS при регистрации в IMS могут пойти по IMS (`sms_domain_pref`). Если отправка сломается,
  проверить `volte.sh iface` (адрес на qmapmux0.1).
* Аварийные вызовы при ROW тоже пойдут по IMS (APN `sos`); при неудаче модем откатится на CS.

## Состояние экосистемы (поиск)

* pmaports #1878 «VoLTE for OnePlus 6» (архив): дальше идеи «PDC + IMS QMI» не продвинулось.
* **81voltd** (gitlab.postmarketos.org/modem/81voltd): пакет в Debian, Alpine, pmOS и ALT.
  Работает на части SDM845/SDM670 (Pixel 3a с одним AU-оператором да, с другим нет).
  План: внести в ModemManager.
* **OpenIMSd** (NLnet NGI0, 2024+): снифф QMI из Android (qmi-frida-tracer на 6T с LineageOS),
  чтобы понять, что Android дополнительно шлёт в IMSS/IMSA. Это fallback, если ROW сам не
  включит VoLTE.
* ModemManager 1.24: отдельного «IMS API» нет. Есть профили (`--3gpp-profile-manager-*`),
  `apn-type=ims` и multiplex bearers. Этого хватает 81voltd.
* libqmi 1.38: IMSA/IMS/IMSP только get-запросы (`--ims-get-ims-services-enabled-setting`).
  Set-запросов (`set_ims_service_enable_config`) в qmicli нет. Если понадобятся, придётся писать.

## Попытка 2026-12-22 19:05 (ядро op6t1)

- Сеть теперь отдаёт `IMS voice support: yes` ещё до смены MBN.
- `mbn-row`: ROW_Commercial активен, SSR **не было**; `ps-preferred`, появились профили `ims`, `sos`. Звонки идут через CSFB.
- IMSA/IMS всё равно `InvalidOperation`, ims PDN модем не просит. low-power -> online не помогает: похоже, IMS
  инициализируется только при старте модема.
- **Не делать:** `dms-set-operating-mode=offline` + `reset` (reset не сработал, модем застрял в offline, `InvalidTransition`),
  и **stop/start remoteproc mss: телефон падает в 900e (crash dump)**, нужна жёсткая перезагрузка.
- После перезагрузки MBN снова Oversea-Commercial_DS, modemst1/2, fsg, fsc побайтно равны бэкапу.
- Значит, MBN должен быть активен уже при старте модема. Это и сделали вечером: копия EFS в файлах (`efs-files.sh`).
  Бэкап EFS есть и на ноутбуке: `~/oneplus-6t-efs-backup` (внутри IMEI, не публиковать).

## Каким путём идёт звонок: `call-watch` (23.12.2026)

ModemManager не пишет, прошёл ли вызов по LTE. `call-watch` пишет это на каждый звонок вместе с регистрацией IMS, без номеров. Ждёт записи
ModemManager, сам модем в покое не опрашивает.

    sudo install -m644 call-watch.py /usr/local/lib/ && sudo install -m644 call-watch.service /etc/systemd/system/
    sudo systemctl daemon-reload && sudo systemctl enable --now call-watch
    sudo python3 /usr/local/lib/call-watch.py now      # [] есть = звонков нет, IMS зарегистрирован
    journalctl -u call-watch                            # после звонка: LTE = VoLTE, UMTS/GSM = ушёл в 3G/2G

Откат: `sudo systemctl disable --now call-watch`, удалить оба файла. Проверено: служба работает, IMS «есть»; на живом звонке не проверено.

- Настройки в порядке: `ps-preferred`, сеть отвечает `IMS voice support: yes`, IMS зарегистрирован. Домен выбирает модем: в QMI Dial Call
  от ModemManager только номер.
- Один вызов с LTE, похоже, не уходил: `ca-watch` (опрос раз в 5 с) не потерял несущую.
- Другой вызов ушёл в 3G: за 18 с до него модем заново зарегистрировался в сети, а через 4 с пришёл отказ в UMTS.
- Гипотеза: в 3G уходят вызовы, сделанные до восстановления IMS (после падения модема, пропажи сети, засыпания). Подтвердит `call-watch`.

## VoWiFi: что нужно (23.12.2026)

- **Сеть.** ePDG Tele2 в DNS есть (`epdg.epc.mnc020.mcc250.pub.3gppnetwork.org`). У Т-Мобайла (250-62) там `127.0.0.1`, стандартным путём VoWiFi у него нет.
- **Путь OxygenOS, IMS в модеме.** Туннель строит модем, а его пакеты в Wi-Fi выводят закрытые `netmgrd` (обратные каналы rmnet, iwlan) и `cnd`.
  В Linux этого нет, `81voltd` поднимает только ims PDN. Нужно снять обмен QMI под Android и написать замену. Недели или месяцы, без гарантии.
- **Путь мимо модема, IMS в Linux.** SIM для AKA через QMI UIM, туннель strongSwan (в ALT 6.2.0, плагин EAP-AKA есть, доступа к USIM через QMI нет), сверху
  SIP-клиент с IMS AKA и IPsec. Заготовки: ветка Asterisk от sysmocom (2025), `vowifi-go` (2026, AGPL; автор пишет, что на настоящем устройстве
  не доказано), `wwand-ims` для OpenWrt (только VoLTE). Готового для телефона нет. Две регистрации IMS (модем и Linux) могут мешать друг другу.
- Дешёвая первая проверка: построить туннель до ePDG и увидеть, пускает ли оператор. Это дни работы, запрос к SIM и сети, поэтому только с согласия пользователя.
