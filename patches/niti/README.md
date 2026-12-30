# niti mobile третьим сеансом

Оболочка [niti](https://altlinux.space/cheetah) для Pixel 7 Pro поверх niri с телефонным патчем автора. Phosh, GNOME и phrog остаются.

| | |
|---|---|
| `niri-op6t.diff` | поверх `niri-phone.diff` автора (cheetah10): неподвижный экран больше не перерисовывается; окна с app-id `*.Locked` не показываются поверх замка |
| `config.kdl` | `/etc/niri/config.kdl`, масштаб 2,25 (480x1040, как у автора) |
| `isolate.sh`, `niri-service.conf`, `only-niti.conf` | запускать root после каждой установки или обновления пакетов: niri и служба звонков только у пользователя `niti`, тема не задевает phosh, экран входа Seni и службы автора выключены, `gnome-calls` и Chatty в этом сеансе не стартуют |
| `nested.sh` | проверка на виртуальном экране: снимки, расход, замок (`lock`, PIN на stdin) |

**Установка.** Пакеты автора: niri, niti, niti-phone, niti-keyboard, niti-caller, niti-messages, seni, yantar, runy-icon-theme (`~/niti/rpms`).
Репозиторий автора не подключать: в нём своя libcamera. `niri-settings` не ставить: конфликтует с модулями Tuner.
Исправленный niri лежит в `/usr/local/bin/niri`, собран на ноутбуке из src.rpm 26.04-alt1 с двумя патчами. Затем пользователь `niti` (группы video, audio, camera) и `isolate.sh`.

**Вход:** на экране входа пользователь Niti, сеанс Niri. Под другим пользователем сеанс сразу закрывается.

**Состояние на 24.12.2026** (с тех пор не менялось и не проверялось). Вход из phrog на настоящем экране работает. На виртуальном экране проверены стол, шторка, обзор; в покое каждый процесс оболочки берёт меньше 1 % процессора. `seni-unlock-helper` принимает верный PIN и отвергает неверный.

- Не проверены: разблокировка через интерфейс замка, касания, звонки, сон, отпечаток.
- Фонарик в шторке не найдёт светодиод: ищет имя с `torch`, у нас `white:flash` и `yellow:flash`.
- Камера с экрана блокировки не откроется, это следствие правки `*.Locked`.
- Автоматического сна нет: экран гаснет через минуту, телефон не засыпает.

**Откат:** `sudo apt-get remove niri niti niti-phone niti-keyboard niti-caller niti-messages seni yantar runy-icon-theme swaybg swayidle dart-sass`, удалить `/usr/local/bin/niri`, `/etc/niri`, `/etc/systemd/user/niri.service.d`, `/etc/systemd/user/niti-phoned.service.d`.
