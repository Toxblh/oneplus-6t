# Alert Slider → профиль feedbackd

Состояние на 30.12.2026: служба пользователя `alert-slider-feedbackd` стоит и работает; рукой плашка и три положения не проверены.

Трёхпозиционный переключатель OnePlus 6T на mainline — это input-устройство
`Alert slider` (gpio-keys, `EV_ABS`/`ABS_SND_PROFILE`). Значения по dt-bindings:
`0 = SND_PROFILE_SILENT`, `1 = VIBRATE`, `2 = RING`.

Демон (Python, stdlib и python3-module-pygobject3) при старте читает текущее положение (`EVIOCGABS`), потом
слушает события и выставляет `gsettings org.sigxcpu.feedbackd profile`:

| положение | значение | профиль feedbackd |
|-----------|----------|-------------------|
| верх      | 0        | `silent`          |
| середина  | 1        | `quiet` (только вибро) |
| низ       | 2        | `full` (звонок)   |

При переключении на экране появляется плашка phosh («Звонок», «Вибрация», «Без звука»; `org.gnome.Shell.ShowOSD`)
и телефон коротко вздрагивает: сильнее для «Вибрации», слабее для «Звонка», для «Без звука» молчит.
Штатный `fbd-alert-slider` из feedbackd делает то же без плашки; вместе с нашим его не включать.

Профиль действует только на звуки feedbackd (звонок, сообщения). Музыка, видео и GNOME Clocks играют сами, поэтому
будильник в «Без звука» должен звучать. Исключений для избранных и повторных звонков нет.

Права: у `/dev/input/event1` есть udev-тег `uaccess` → logind выдаёт ACL активному
пользователю сессии, группа `input` не нужна.

## Установка
```sh
sudo install -m755 alert-slider-feedbackd /usr/local/bin/
sudo install -m644 alert-slider-feedbackd.service /etc/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now alert-slider-feedbackd
```

## Проверка руками
```sh
journalctl --user -fu alert-slider-feedbackd      # «slider=N -> профиль»
watch gsettings get org.sigxcpu.feedbackd profile
```
Подвигай переключатель: верх → `silent`, середина → `quiet`, низ → `full`, каждый раз с плашкой. Если верх и
низ перепутаны — поменяй значения в словаре `MODE` в скрипте.
