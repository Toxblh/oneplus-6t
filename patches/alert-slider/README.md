# Alert Slider → профиль feedbackd

Трёхпозиционный переключатель OnePlus 6T на mainline — это input-устройство
`Alert slider` (gpio-keys, `EV_ABS`/`ABS_SND_PROFILE`). Значения по dt-bindings:
`0 = SND_PROFILE_SILENT`, `1 = VIBRATE`, `2 = RING`.

Демон (Python, только stdlib) при старте читает текущее положение (`EVIOCGABS`), потом
слушает события и выставляет `gsettings org.sigxcpu.feedbackd profile`:

| положение | значение | профиль feedbackd |
|-----------|----------|-------------------|
| верх      | 0        | `silent`          |
| середина  | 1        | `quiet` (только вибро) |
| низ       | 2        | `full` (звонок)   |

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
Подвигай переключатель: верх → `silent`, середина → `quiet`, низ → `full`. Если верх и
низ перепутаны — поменяй значения в словаре `PROFILE` в скрипте.
