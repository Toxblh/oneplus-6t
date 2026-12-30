# Ядро op6t2: все патчи одним комплектом

**Не используется.** Это первый набор op6t2, от 23.12.2026; в тот же день его сменил [`../kernel-next/`](../kernel-next/), там и сказано, чем кончилась проба. Рабочее ядро op6t1: [`../kernel/`](../kernel/).
Папка нужна ради `0090-…`: на него ссылается `../kernel-next/series`. Ниже описание на 23.12.

`7.1.0-qualcomm-sdm845-alt1.rc1.op6t2`, ставится рядом с op6t1. Собрано на ноутбуке 23.12.2026, эта сборка на телефоне не загружалась.
Архив (не в git): `~/.cache/op6t-kernel/kernel-op6t2.tar.zst`.

| Файл | |
|---|---|
| `series` | что и в каком порядке накладывается |
| `apply.sh` | наложить `series` на дерево |
| `build.sh`, `Containerfile` | повторить сборку: стадии `prep build pack` |
| `install.sh` | установка на телефоне, лежит и в архиве |
| `0090-usb-typec-mux-oneplus-usbc-audio-switch.patch` | драйвер ключа USB-C из `../usb-headset/module`, собирается вместе с ядром |

База: kernel-source-7.0 и патч из `kernel-image-qualcomm-sdm845-7.1.0-alt1.rc1.src.rpm` (Sisyphus), конфигурация как в spec:
`defconfig sdm845.config misc.config pmos.config altlinux.config`. Отличия: `../crashlog/kernel/0082` и выключенная отладочная информация.
Компилятор gcc 15.3 (Debian forky, кросс).

## Модули из updates на op6t1

Для op6t2 их пересобирать не нужно, всё внутри:

| op6t1 `updates/` | op6t2 |
|---|---|
| `q6echo/` q6core, q6cvp, q6mvm, q6voice, q6voice-common | `echo/kernel/0001-0002` |
| `haptics/` qcom-spmi-haptics | `kernel/0064` |
| `fp/` goodix_fp_spi | `kernel/0060` |
| `nfc/` nci, nxp-nci, nxp-nci_i2c, s3fwrn5, s3fwrn5_i2c | `kernel/0058-0059, 0061-0062` |
| `~/rmi4-gesture` rmi_core, rmi_i2c (загружались руками) | `kernel/0055, 0063` |
| `op6t_clkfix`, `op6t_quatclk` | `sleep/0070-0072`; на op6t2 **не загружать** |
| `aod/` op6t_panel_aod | `updates/op6t_panel_aod.ko`, сам не загружается |

## Установка

    tar --zstd -xf kernel-op6t2.tar.zst && cd op6t2
    sudo ./install.sh install

Нынешнее ядро и пункт `linux` не меняются. Копия меню: `extlinux.conf.before-op6t2`. Появятся два пункта, к обоим добавлено
`reboot=panic_warm pstore.kmsg_bytes=131072`:

- `op6t2`: всё вместе;
- `op6t2-nobt`: то же ядро, dtb без второго SLIMbus (`bt-headset/0005`). Черновик с двумя контроллерами ронял телефон в EDL, поэтому
  если `op6t2` падает или нет звука, пробовать этот.

Первый раз выбрать пункт в меню загрузки. Если меню недоступно: `sudo ./install.sh try` и перезагрузка. `try` возвращает прежний
пункт службой из корневой системы, поэтому **если ядро упадёт раньше, ещё в initrd, оно останется основным** и прежнее придётся
выбрать в меню. Когда проверено: `keep`. Назад: `default`. Убрать совсем (из-под op6t1): `uninstall`.

0083 (ath10k, опыт) убирается заменой одного файла и перезагрузкой:

    V=7.1.0-qualcomm-sdm845-alt1.rc1.op6t2
    sudo install -Dm644 alt/ath10k_snoc.ko /lib/modules/$V/updates/ath10k_snoc.ko && sudo depmod $V

Обновление пакета ядра ALT может переписать `extlinux.conf`: пункты op6t2 тогда пропадут, повторить `uninstall` и `install`.
Внешние модули под op6t2 на телефоне не собрать (дерева там нет), собирать на ноутбуке: `~/.cache/op6t-kernel/linux`.
