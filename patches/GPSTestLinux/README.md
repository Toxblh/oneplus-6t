# GPS Test: правка для OnePlus 6T

`gpstest-op6t.patch` ложится на [GPSTestLinux](https://github.com/Toxblh/GPSTestLinux) (подмодуль `../../GPSTestLinux`), в сам подмодуль не внесён.

- **GeoClue только вручную.** Он даёт место по сети без спутников, поэтому из автоматического выбора приёмника убран.
- **Компас через `libssc`.** Датчики 6T стоят за процессором SLPI, IIO их не видит. Магнитометр, акселерометр и гироскоп складываются в самой программе. Нужен `libssc-devel` при сборке, без него
  программа собирается как раньше. Частоту просит, только если `libssc` это умеет ([`../libssc/0001`](../libssc/)).
- **Полный путь в ярлыке.** В `PATH` сеанса может не быть `~/.local/bin`, и phosh тогда прячет значок.

## Установка

    cd GPSTestLinux && patch -p1 < ../patches/GPSTestLinux/gpstest-op6t.patch
    meson setup build --prefix=$HOME/.local && ninja -C build install

Состояние на 30.12.2026: стоит в `~/.local/bin/gpstest-linux`. Север компас показывает неверно, пока не откалиброван, см. [compass](../../docs/hardware/compass.md).
Почему дома нет спутников: [`../modem`](../modem/README.md).
