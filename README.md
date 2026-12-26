# ALT Linux Mobile на OnePlus 6T (fajita)

Патчи, службы и заметки. Состояние и правила работы: [HANDOFF.md](HANDOFF.md), список патчей: [patches/README.md](patches/README.md),
сравнение с OxygenOS: [patches/OXYGEN-DIFF.md](patches/OXYGEN-DIFF.md).

Приложения подключены как submodule на исходных коммитах, правки для 6T лежат в `patches/<приложение>/`:

    git clone --recurse-submodules https://altlinux.space/toxblh/oneplus-6t.git
    git -C camera-ppp apply ../patches/camera-ppp/*.patch

Основной репозиторий: https://altlinux.space/toxblh/oneplus-6t. На GitHub лежит его копия: `tools/publish-github` делает её, убирая личное
(имена сетей, адреса, снимки с камер), поэтому номера коммитов там другие.

Закрытых файлов OnePlus и Qualcomm (прошивки, калибровки, TA) здесь нет, только скрипты, которые берут их с самого телефона.

**Карта железа, 94 строки с пределами и источниками: [docs/hardware/README.md](docs/hardware/README.md).** Прежний обзор функций: `docs/hardware-status.md`. Что проверить с человеком: `docs/human-checks.md`.
