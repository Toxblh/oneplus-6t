# ALT Linux Mobile на OnePlus 6T (fajita)

Патчи, службы, измерения и заметки: как из OnePlus 6T (SDM845) сделать повседневный телефон на обычном Linux. Система: ALT Sisyphus, phosh 0.59, ядро 7.1. Состояние на 30.12.2026.

## Куда смотреть

| Нужно | Файл |
|---|---|
| что работает, что нет, что осталось, чего нельзя делать | [HANDOFF.md](HANDOFF.md) |
| все патчи и службы | [patches/README.md](patches/README.md) |
| железо по модулям: что есть, что работает, каков предел | [docs/hardware/README.md](docs/hardware/README.md) |
| камера | [docs/camera-plan.md](docs/camera-plan.md) |
| зависания и как их ловить | [patches/crashlog/README.md](patches/crashlog/README.md) |
| что проверить руками | [docs/human-checks.md](docs/human-checks.md) |
| сравнение с OxygenOS | [patches/OXYGEN-DIFF.md](patches/OXYGEN-DIFF.md) |

## Попробовать, не собирая

Атомарный образ со всем этим: [phosphophyllite-op6t](https://altlinux.space/toxblh/phosphophyllite-op6t). Собран и проверен в контейнере, на телефон его ещё никто не ставил. Установка с нуля стирает данные.

## Исходники

Приложения подключены как submodule на исходных коммитах, правки для 6T лежат в `patches/<приложение>/`:

    git clone --recurse-submodules https://altlinux.space/toxblh/oneplus-6t.git
    git -C camera-ppp apply ../patches/camera-ppp/*.patch

Основной репозиторий: https://altlinux.space/toxblh/oneplus-6t. На GitHub лежит его копия: `tools/publish-github` делает её, убирая личное
(имена сетей, адреса, снимки с камер), поэтому номера коммитов там другие.

Закрытых файлов OnePlus и Qualcomm (прошивки, калибровки, TA) здесь нет, только скрипты, которые берут их с самого телефона.
