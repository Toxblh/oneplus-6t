# SMS/MMS: Chatty + mmsd-tng

## Почему не было уведомлений о SMS
`/etc/xdg/autostart/sm.puri.Chatty-daemon.desktop` помечен `X-GNOME-HiddenUnderSystemd=true`:
gnome-session (phosh) его не запускает и рассчитывает на user-юнит
`sm.puri.Chatty-daemon.service`. В ALT действует политика `disable *`
(`/usr/lib/systemd/user-preset/99-default-disable.preset`), а у chatty нет ни
своего preset-файла, ни `%post`. Поэтому юнит остаётся disabled, демон не работает,
и входящие SMS лежат в ModemManager. У mmsd-tng то же самое: `%post` вызывает
`systemd-update-helper install-user-units`, но preset запрещает включение.

Предложение для пакетов ALT: `alt-spec.patch` + `80-chatty.preset`, `80-mmsd-tng.preset`.

## Вручную (сделано на телефоне)
```sh
systemctl --user enable --now sm.puri.Chatty-daemon.service mmsd-tng.service
```
Chatty сразу забрал SMS из MM (`mmcli -m any --messaging-list-sms` → пусто, сообщение
лежит в `~/.config/purple/chatty/db/chatty-history.db`).

## MMS
Конфиг: `~/.mms/modemmanager/mms`, пример в `mms.example`. Те же параметры можно
задать в Chatty: Настройки → SMS/MMS.

ВНИМАНИЕ: в телефоне SIM **Т-Мобайл (Тинькофф Мобайл), IMSI 250-62**, а не Tele2. Это
MVNO в сети Tele2, оператор в сети показывается как 25020. Поэтому:
* APN данных — `m.tinkoff`. Создано NM-соединение «T-Mobile internet», оно активно.
  Старое «TELE2 internet» привязано к другой SIM (sim-id 89701206…), с этой SIM оно
  не поднимается.
* mmsd-tng умеет работать только через уже поднятый bearer (`MMS_APN` должен совпадать
  с APN активного подключения), поэтому `MMS_APN=m.tinkoff`.
  MMSC и прокси взяты от Tele2: `http://mmsc.tele2.ru`, `193.12.40.65:8080`. Официальных
  MMS-настроек Т-Мобайла найти не удалось. Если MMS не проходят — попробовать
  `CarrierMMSProxy=NULL` или узнать настройки у оператора.
* Проверить MMS сейчас нельзя: мобильные данные не передают трафик вообще
  (подробнее в общем отчёте).

## 23.12.2026: стоит SIM Tele2 (250-20), MMS были выключены

При смене SIM mmsd-tng сбросил настройки на `mms.invalid`. Вписано в `~/.mms/modemmanager/mms` (копия рядом, `mms.before-tele2`), при остановленном mmsd-tng:

    CarrierMMSC=http://mmsc.tele2.ru
    MMS_APN=internet.tele2.ru        # совпадает с APN интернета, отдельное подключение mmsd-tng не поднимает
    CarrierMMSProxy=193.12.40.65:8080

Проверено: mmsd-tng включает контекст на `qmapmux0.1`, канал `ims` ему не мешает; прокси отвечает через мобильный интернет (HTTP 400 на пустой запрос).
Сами MMS не отправлялись. Откат: `systemctl --user stop mmsd-tng`, вернуть копию, `start`.

## Остальное вокруг звонков и SMS

- **USSD и переадресация:** интерфейс Ussd в ModemManager есть, набирать в Calls: `*100#`, `*#21#`, `**21*номер#`, `##21#`. Не проверено. Экрана настройки переадресации нет.
- **Антиспам:** `phosh-antispam` 3.5 стоит, но выключен (`org.kop316.antispam enable false`). Сбрасывает всех, кого нет в контактах, кроме
  разрешённых шаблонов. Базы спам-номеров нет. Включать решает человек: можно пропустить важный звонок.
- **Запись звонка:** в Calls её нет. Голос идёт внутри ADSP, в PipeWire он не попадает. Нужен захват в q6voice, отдельная работа в ядре.
- **Экстренные оповещения:** `cellbroadcastd` стоит, но ModemManager 1.24.2 не умеет их принимать по QMI. См. `modemmanager/0004`.
