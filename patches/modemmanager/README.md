# ModemManager 1.24.2-alt2.op6t2

Три исправления из upstream (в 1.24.2 их нет):

- `0001`: ModemManager падал при каждом засыпании, если подняты интернет и IMS одновременно
  (`mm_iface_modem_count_bearers: assertion failed`). VoLTE при этом обрывался, модем просил его заново и будил телефон.
- `0002`: use-after-free отмены polkit после пробуждения.
- `0003`: use-after-free в netlink, SEGV при создании `qmapmux0.*` (после пробуждения и при подключении).

Сборка: src.rpm из Sisyphus, `ModemManager.spec` и патчи отсюда. Все 32 теста пакета прошли. Нужно `libmbim-glib-devel ppp-devel`.
Откат: `sudo rpm -Uvh --oldpackage ~/mm-rollback/*.rpm && sudo systemctl restart ModemManager`.

После перезапуска ModemManager на ходу VoLTE может не вернуться (`81voltd` не переподключается, модем не просит ims PDN): перезагрузить телефон.
