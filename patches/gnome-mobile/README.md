# GNOME Shell mobile вторым сеансом

Мобильная ветка `gitlab.gnome.org/verdre` (`mutter-mobile`, `gnome-shell-mobile`), тег `51.2.mobile.20`, поверх пакетов Sisyphus 51.2-alt1. Phosh и phrog остаются.

| | |
|---|---|
| `mutter.spec.diff`, `gnome-shell.spec.diff` | изменения spec из Sisyphus; mutter `alt1.op6t1`, gnome-shell `alt1.op6t2` |
| `20_op6t-gnome.gschema.override` | `/usr/share/glib-2.0/schemas/`, затем `glib-compile-schemas`: кнопка питания не усыпляет телефон |

**Исходники.** Архив выпуска 51.2 из src.rpm, поверх него файлы тега (`rsync -a --exclude=.git`), упаковано под прежним именем `*-51.2.tar.xz`.
Так остаются подпроекты (gvc, libshew), которых нет в git.
**Удалить из архива выпуска `data/theme/gnome-shell-*.css`:** meson берёт готовый CSS вместо scss, и телефонный вид остаётся без оформления (узкая шторка, мелкие значки; так было в op6t1). Теперь сборка на этом останавливается. Сначала собрать и поставить mutter, потом gnome-shell: он требует ровно ту же мобильную версию.
Сборка на телефоне: `~/gsm/b.sh mutter`, `~/gsm/b.sh gnome-shell`. Готовые пакеты: `~/gnome-mobile/`.

**Откат:** `sudo apt-get remove gnome-shell gdm libmutter-devel libmutter-gir-devel libmutter-gir`, затем `sudo rpm -Uvh --oldpackage ~/gsm/stock/*.rpm`. Phosh нужен пакет mutter (схемы), его не удалять.

**Состояние на 30.12.2026.** Стоят mutter op6t1 и gnome-shell op6t2, с 24.12 не менялись. Проверено 24.12. На виртуальном экране 1080x2340 запускается, рисует через Adreno, около 320 МБ. На настоящем экране вход из phrog работает: масштаб 2,5, 13 минут без падений и ошибок оболочки, gnome-calls запущен. Касания, звонки и сон в этом сеансе не проверены.

- GDM пришёл зависимостью и выключен. Не включать: экран входа у нас phrog.
- Без GDM оболочка не создаёт экран блокировки (`canLock()` спрашивает `org.gnome.DisplayManager`): в этом сеансе нет ни PIN, ни отпечатка.
- Мобильный gnome-settings-daemon не ставили, он общий с phosh. Без него нет погасания экрана по кнопке питания и фонарика в шторке.
- Файл `10_org.gnome.shell.mobile.gschema.override` убран из пакета: он действует и на phosh.
- Нужен пакет `gnome-backgrounds`, без него вместо обоев синий фон.
- gnome-shell op6t2 проверен на виртуальном экране с масштабом 2,5: сетка программ 5x5, шторка во весь экран.
