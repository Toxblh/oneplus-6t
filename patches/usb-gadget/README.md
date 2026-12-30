# USB-гаджет: NCM (сеть) + ACM (последовательная консоль)

**Стоит и работает** (служба включена, 30.12.2026): запасной вход, когда нет Wi-Fi.

В ALT нет готового пакета для гаджета. `usb-gadget.target` — штатный target systemd
(пакет `systemd`), его поднимает udev, когда появляется UDC (`a600000.usb`). К нему
привязан наш юнит.

* `usb-gadget-setup` — создаёт через configfs гаджет `g1`: `ncm.usb0` и `acm.GS0`,
  VID:PID 1d6b:0104, фиксированные MAC (телефон 02:1e:a0:00:00:01, хост …:02),
  привязывает его к первому UDC. `stop` разбирает гаджет.
* `usb-gadget-ncm-acm.service` — system-юнит, `WantedBy=usb-gadget.target`, тянет за
  собой `serial-getty@ttyGS0`.
* `86-usb-gadget-nm.rules` — без него NetworkManager не управляет `usb0`: правило
  `85-nm-unmanaged.rules` пропускает устройства с `DEVTYPE=gadget`.
* NM-соединение `usb-gadget`: `ipv4.method shared` с адресом 172.16.42.1/24. NM сам
  запускает dnsmasq (DHCP 172.16.42.10–254).
* `usb0-no-gateway.conf` → `/etc/NetworkManager/dnsmasq-shared.d/`: телефон не
  раздаёт себя как шлюз и DNS, иначе ноутбук пустит свой интернет через телефон.

## Установка
```sh
sudo install -m755 usb-gadget-setup /usr/local/sbin/
sudo install -m644 usb-gadget-ncm-acm.service /etc/systemd/system/
sudo install -m644 86-usb-gadget-nm.rules /etc/udev/rules.d/
sudo install -Dm644 usb0-no-gateway.conf /etc/NetworkManager/dnsmasq-shared.d/
sudo udevadm control --reload
sudo systemctl daemon-reload && sudo systemctl enable --now usb-gadget-ncm-acm
sudo nmcli c add type ethernet ifname usb0 con-name usb-gadget \
     ipv4.method shared ipv4.addresses 172.16.42.1/24 ipv6.method disabled
```

## Проверка
На телефоне: `cat /sys/kernel/config/usb_gadget/g1/UDC` → `a600000.usb`,
`cat /sys/class/udc/a600000.usb/state` → `configured` (когда кабель вставлен в ПК).
На ноутбуке: появляются `enp…u2` (MAC 02:1e:a0:00:00:02) и `/dev/ttyACM0`.
```sh
ssh toxblh@172.16.42.1
screen /dev/ttyACM0 115200      # или picocom; на телефоне это getty на ttyGS0
```

## Файлы с ноутбука и другие режимы Android

- Файлы: в файловом менеджере `sftp://toxblh@172.16.42.1`. MTP нет: в ALT нет сервера MTP (`android-file-transfer` это клиент), нужен он только Windows без SFTP.
- `usb-signaller` из Sisyphus (переключатель режимов через D-Bus) не ставили: он займёт гаджет вместо нашей службы.
- Телефон как веб-камера или микрофон для ПК: в рабочем ядре выключены `USB_CONFIGFS_F_UVC` и `F_UAC2`; включает их `../kernel-next/0093`, он был только в пробном op6t2.
- С флешкой, клавиатурой или доком телефон становится host, гаджет на это время пропадает. Проверка: `op6t-usb-status` (`../charging`).
