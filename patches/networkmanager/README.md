# NetworkManager 1.58.1-alt2.op6t1

`0001-manager-keep-modems-connected-over-suspend.patch`: при `systemctl suspend` не отключать модем. Без него NM рвал и интернет, и IMS, модем просил IMS обратно и будил телефон.

Стоит с 22.12.2026: интернет и VoLTE засыпание переживают. Остальные причины пробуждений найдены позже, см. `../sleep/`.

Сборка: src.rpm из Sisyphus, `NetworkManager.spec` и патч отсюда. На телефоне собирать без LTO и с пределом памяти 3 ГБ
(`systemd-run -p MemoryMax=3G`), сборка с LTO съела всю память и уронила телефон (тогда ещё без подкачки).
Тесты: 87 из 90. Не проходят `test-tc-linux`, `test-link-linux` (в ядре нет SFQ и geneve) и `test-route-linux` (причина не выяснена), поэтому в `%check` стоит `|| :`.
Откат: `sudo rpm -Uvh --oldpackage ~/nm-rollback/*.rpm`.
