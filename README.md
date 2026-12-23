# ALT Linux Mobile на OnePlus 6T (fajita)

Патчи, службы и заметки. Состояние и правила работы: [HANDOFF.md](HANDOFF.md), список патчей: [patches/README.md](patches/README.md),
сравнение с OxygenOS: [patches/OXYGEN-DIFF.md](patches/OXYGEN-DIFF.md).

Приложения подключены как submodule на исходных коммитах, правки для 6T лежат в `patches/<приложение>/`:

    git clone --recurse-submodules https://altlinux.space/toxblh/oneplus-6t.git
    git -C camera-ppp apply ../patches/camera-ppp/*.patch

Закрытых файлов OnePlus и Qualcomm (прошивки, калибровки, TA) здесь нет, только скрипты, которые берут их с самого телефона.

Состояние железа: `docs/hardware-status.md`. Что проверить с человеком: `docs/human-checks.md`.
