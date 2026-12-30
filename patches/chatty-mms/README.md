# SMS/MMS: Chatty + mmsd-tng

**Состояние на 30.12.2026:** обе службы стоят и работают, SMS включены. MMS настроены под Tele2, но ни одно не отправлялось и не принималось.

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

До 23.12 в телефоне стояла SIM Т-Мобайла (250-62, MVNO в сети Tele2). Что из этого пригодится, если её вернут:
* `MMS_APN` должен совпадать с APN активного подключения, иначе mmsd-tng не работает; у Т-Мобайла это `m.tinkoff`.
* Официальных MMS-настроек Т-Мобайла найти не удалось. Пробовать MMSC и прокси Tele2, затем `CarrierMMSProxy=NULL`.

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
- **Экстренные оповещения:** `cellbroadcastd` работает, приём по QMI добавлен в ModemManager op6t3 (`../modemmanager/0004`). Настоящим оповещением не проверено.
