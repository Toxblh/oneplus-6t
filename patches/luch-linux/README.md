# «Луч» на телефоне

[luch-linux](https://github.com/Luch-stream/luch-linux) (подмодуль `../../luch-linux`): показ экрана на телевизор и компьютер и приём чужого экрана по сети.
Кабелем экран с 6T не вывести, см. [`../displayport`](../displayport/README.md).

`0001-install-refresh-icon-cache.patch`: `install.sh` обновляет `icon-theme.cache`, если он уже есть. Без этого в меню phosh вместо значка «Луча» стоял знак вопроса.

    cd luch-linux && patch -p1 < ../patches/luch-linux/0001-install-refresh-icon-cache.patch && ./install.sh

Состояние на 30.12.2026: установлен в `~/.local/bin`, службы пользователя `luchd` и `luch-recv` работают.

Рядом:
- [`../video/luch-recv-wayland.conf`](../video/README.md): приём без копирования кадров процессором;
- [`../video/0002`, `0003`](../video/README.md): кодер через VA-API держит битрейт и берёт кадр без копии.
