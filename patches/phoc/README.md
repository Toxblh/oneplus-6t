# phoc: раскладка после отключения клавиатуры

Когда исчезала текущая клавиатура, у seat не оставалось никакой, и новые окна получали `wl_keyboard.enter` и `modifiers` без `keymap`.
GTK это терпит, Chromium 156 падает (`xkb_state_update_mask` с NULL). Патч ставит текущей одну из оставшихся.
Обход без патча: `systemctl --user restart mobi.phosh.OSK.service`.

`phoc-0.59.0-keymap-after-keyboard-removal.patch` входит в пакет phoc из [`../ux/gestures`](../ux/gestures/) (стоит `0.59.0-alt1.op6t2`), отдельной сборки здесь нет.
Проверена причина (WAYLAND_DEBUG и gdb). Что с патчем Chromium больше не падает, отдельно не проверяли.
