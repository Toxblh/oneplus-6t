# iio-sensor-proxy: свет, поворот, приближение

Датчики 6T стоят за процессором SLPI, система видит их через `libssc`. В пакете ALT эта поддержка выключена. Стоит пакет `3.9-alt2.op6t1` (30.12.2026).

| Файл | Куда | Что |
|---|---|---|
| `iio-sensor-proxy.spec.orig` | | spec из ALT, 3.9-alt1 |
| `iio-sensor-proxy-ssc.spec.patch` | к нему | включает SSC, release alt2 |
| `iio-sensor-proxy-3.9-stop-sensors-for-sleep.patch` | в пакет | перед сном датчики останавливаются, после него запускаются снова: иначе их показания будят телефон |
| `81-iio-sensor-proxy-fajita.rules` | `/etc/udev/rules.d/` | включает акселерометр и приближение, задаёт оси |
| `ssc.conf` | `/etc/systemd/system/iio-sensor-proxy.service.d/` | запуск после `hexagonrpcd-sdsp`, перезапуск после падения |
| `proximity.conf` | туда же | порог приближения 128, работает с [`../libssc/0002`](../libssc/README.md) |

После установки: `sudo udevadm control --reload; sudo systemctl daemon-reload; sudo systemctl restart iio-sensor-proxy`, проверка: `monitor-sensor`.

**Открыто:** 24.12 и 30.12 служба падала с SIGSEGV, причина неизвестна. `ssc.conf` её поднимает, без него экран переставал следить за светом и поворотом.
Порог приближения настоящим звонком не проверен.
