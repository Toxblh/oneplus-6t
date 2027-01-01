# Plasma Mobile четвёртым сеансом

Plasma Mobile 6.7.6 из Sisyphus рядом с phosh, GNOME и niti. Пересобирать ничего не нужно. Основной остаётся phosh, в него телефон и загружается.

**Установка**
```sh
sudo apt-get update
sudo systemctl mask dm.service prefdm.service   # до установки: xinitrc включает второй запуск экрана входа
sudo apt-get install plasma-mobile plasma-nano kwin plasma-dialer spacebar plasma-settings plasma-keyboard powerdevil \
  plasma-nm plasma-nm-connect-mobile plasma-pa bluedevil xdg-desktop-portal-kde plasma6-integration plasma6-breeze \
  qqc2-breeze-style icon-theme-breeze plasma6-libkscreen-utils plasma6-libksysguard
sudo sh isolate.sh
```
`isolate.sh` повторить после обновления `plasma-mobile`, `plasma-dialer` или `spacebar`.

**Вход:** завершить сеанс phosh, на экране входа выбрать сеанс «Plasma Mobile». Назад так же, или просто перезагрузить.

**Что исправлено**
- Службы звонков, модема и SMS от KDE включались в любой оболочке и мешали бы «Звонкам» и Chatty. Теперь только в KDE.
- В пакете `plasma-mobile` не указана зависимость `plasma6-libkscreen-utils`. Без неё `plasmashell` и мастер настройки бесконечно ищут модуль экрана и занимают по ядру каждый.
- Мастер первой настройки переподключал мобильный интернет 45 раз за 25 с (страница сотовой сети вызывает сама себя). Одна строка исправлена, сам мастер отключён. Исправление на экране не проверено.

**Состояние на 01.01.2027.** Проверено временным пользователем, около трёх минут на настоящем экране: вход при загрузке, 1080x2340 60 Гц, масштаб 2,5, рабочий стол, настройки, окно номеронабирателя, русский язык.
- **Номеронабиратель не работает:** `modem-daemon` падает с SIGSEGV в `CallUtils::formatNumber` (разбор номера библиотекой libphonenumber), повторяется каждый раз. Предположение: пакет собран с другой версией библиотеки. Для звонков нужен phosh.
- На настоящем экране `plasmashell` занимал 74-79 % ядра. Это было после шторма переподключений, без него не измерено. На виртуальном экране в покое около 1 %.
- Не проверены: вход через экран входа под основным пользователем, касания, входящие звонки, SMS, сон, отпечаток, звук, камера.
- Часы на погасшем экране, подсветка отпечатка и оттенок экрана завязаны на phosh и в KDE выключены.

**Не проверять так:** `systemd-run` с `TTYPath`, `TTYVHangup` и `chvt` рядом с работающим phosh. Оба раза после остановки такой службы телефон перезагружался (в записи второго раза сторож: systemd перестал отвечать). KWin при этом даже не запускался. Для проверки годится `kwin_wayland --virtual` или `initial_session` в `/etc/phrog/greetd-config.toml` на одну загрузку.

**Откат:** `sudo apt-get remove kwin plasma-workspace plasma-mobile plasma-nano plasma-dialer spacebar plasma-settings plasma-keyboard powerdevil`, затем удалить `/etc/systemd/user/*.d/10-plasma-mobile.conf`, `/etc/xdg/phosh-mimeapps.list`, `org.kde.*` из `/usr/local/share/applications` и `~/.config/autostart`. Список пакетов до установки: `~/kde/rpm-before.txt` на телефоне.
