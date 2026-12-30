# ModemManager 1.24.2-alt2.op6t3

**Стоит op6t3** (30.12.2026). Три исправления из upstream, которых нет в 1.24.2, и приём оповещений:

- `0001`: ModemManager падал при каждом засыпании, если подняты интернет и IMS одновременно
  (`mm_iface_modem_count_bearers: assertion failed`). VoLTE при этом обрывался, модем просил его заново и будил телефон.
- `0002`: use-after-free отмены polkit после пробуждения.
- `0003`: use-after-free в netlink, SEGV при создании `qmapmux0.*` (после пробуждения и при подключении).
- `0004`: экстренные оповещения (Cell Broadcast) через QMI, из ветки main, вместе с исправлением CVE-2026-95622.
  В 1.24.2 `mmcli -m any --cell-broadcast-status` отвечает `modem has no cell broadcast capabilities`.

Установка перезапускает ModemManager, поэтому ставить прямо перед перезагрузкой:

    cd ~/modem-ims/rpm/RPMS/aarch64 && sudo rpm -Uvh ModemManager-1*.rpm libmm-glib-1*.rpm libmm-glib-gir-1*.rpm ModemManager-devel-1*.rpm libmm-glib-devel-1*.rpm
    systemctl --user enable cellbroadcastd && sudo reboot
    mmcli -m any --cell-broadcast-status       # после загрузки: должен быть список каналов

Откат, затем перезагрузка (там лежит и op6t1, поэтому op6t2 в именах обязателен):

    cd ~/mm-build/rpm/RPMS/aarch64 && sudo rpm -Uvh --oldpackage {ModemManager,libmm-glib,libmm-glib-gir,ModemManager-devel,libmm-glib-devel}-1.24.2-alt2.op6t2.aarch64.rpm

Настоящего оповещения ещё не принимали; рассылают ли их в России этим способом, не выяснено.

Сборка: src.rpm из Sisyphus, `ModemManager.spec` и патчи отсюда. Все 32 теста пакета прошли. Нужно `libmbim-glib-devel ppp-devel`.
Откат на штатный: `sudo rpm -Uvh --oldpackage ~/mm-rollback/*.rpm`, затем перезагрузка.

После перезапуска ModemManager на ходу VoLTE может не вернуться (`81voltd` не переподключается, модем не просит ims PDN): перезагрузить телефон.
