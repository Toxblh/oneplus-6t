# phoc: раскладка после отключения клавиатуры

Когда исчезала текущая клавиатура, у seat не оставалось никакой, и новые окна получали `wl_keyboard.enter` и `modifiers` без `keymap`.
GTK это терпит, Chromium 156 падает (`xkb_state_update_mask` с NULL). Патч ставит текущей одну из оставшихся.
Обход без патча: `systemctl --user restart mobi.phosh.OSK.service`.

Проверено: причина (WAYLAND_DEBUG и gdb). Сам патч собран для пакета `0.59.0-alt1.op6t1`, на экране ещё не проверен: нужен перезапуск phrog.
