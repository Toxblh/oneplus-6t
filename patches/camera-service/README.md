# op6t-camerad: камера camera-ppp для других программ

`op6t-camerad.service`: пользовательская служба, запускает `~/.local/bin/op6t-camerad` вместе с PipeWire.
Программа показывает три камеры узлами PipeWire, но проявляет их движок camera-ppp, а не SoftISP. Камера включена, только пока узел читают.
Код в патче [`camera-ppp/0029`](../camera-ppp/README.md).

**Состояние 30.12.2026: выключено, на телефоне не стоит.** Другие программы берут камеру через [libcamera](../libcamera/README.md).

- 0029 не ложится вместе с 0033 и более поздними патчами: расходятся `meson.build` и `src/camera-private.h`. Чтобы вернуть службу, его надо переделать под нынешнее приложение.

Поставить, когда программа собрана:

    install -Dm755 op6t-camerad ~/.local/bin/op6t-camerad
    install -Dm644 op6t-camerad.service ~/.config/systemd/user/op6t-camerad.service
    systemctl --user daemon-reload && systemctl --user enable --now op6t-camerad
