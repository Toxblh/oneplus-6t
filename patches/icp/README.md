# ICP и IPE: вторая ступень аппаратной камеры (SDM845)

Отдельный модуль ядра 7.1: процессор ICP (Cortex-A5) с заводской прошивкой и блок IPE как устройство V4L2 mem2mem, NV12 → NV12.
Нужен для видео: временное шумоподавление (TF), пространственное (ANR), резкость (ASF), деформация кадра (ICA: сдвиг, поворот,
перспектива, до 9 полос по высоте для покатых строк) без GPU.

**На телефоне работает** на искусственных кадрах: без обработки бит в бит, TF+ANR снимают шум, ICA двигает кадр, ASF добавляет резкость,
2304x1728 → 1920x1080 со всем сразу 9–11 мс. С живой камерой пишет 1080p 30 и 60 (`camera-ppp/0026`, там же ватты и шум), на двух ядрах IPE и 4K 30 и 60 (`camera-ppp/0053`).
Замеры, API и пределы: `docs/isp/icp-driver.md`.

| Файл | Что |
|---|---|
| `icp-ipe.c` | драйвер: питание, загрузка ELF, очереди HFI, V4L2 |
| `icp-ipe.h` | формат «рецепта» кадра, его проверка и сборка запроса; ioctl `VIDIOC_IPE_RECIPE` и `VIDIOC_IPE_ICA`, расчёт матрицы |
| `icp-node.c` | добавляет узел DT на ходу, чтобы не менять DTB |
| `icp.dtsi` | тот же узел для `sdm845.dtsi` |
| `tools/ipe_recipe.py` | готовит рецепт на ноутбуке из `camera.qcom.so` и файлов настройки **своего** телефона |
| `tools/ipe-run.c` | прогоняет кадры, печатает время и отличие от входа |
| `tools/test-frame.c` | проверка `icp-ipe.h` на ноутбуке, в том числе на испорченных рецептах |

Закрытые файлы и готовые рецепты в репозиторий не класть.

## Сборка

    make -C <дерево ядра телефона> M=$PWD modules          # на телефоне
    # на ноутбуке добавить ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- и взять Module.symvers и имя выпуска с телефона
    cc -O2 tools/ipe-run.c -o ipe-run -lm

## Поставить (до перезагрузки)

    sudo debugfs -c -R "cat /firmware/CAMERA_ICP.elf" /dev/disk/by-partlabel/vendor_a | sudo tee /lib/firmware/CAMERA_ICP.elf >/dev/null
    sudo modprobe -a v4l2-mem2mem videobuf2-dma-contig
    sudo insmod icp-node.ko && sudo insmod icp-ipe.ko

Загрузка модулей питание не включает. На новом ядре пройти шаги из `docs/isp/icp-driver.md`.

## Автозагрузка на телефоне
Модули в `/lib/modules/<ядро>/updates/op6t`, имена в `/etc/modules-load.d/op6t-icp.conf`. Питание включается только при записи.
Выключить: удалить этот файл или `PPP_NO_IPE=1` для camera-ppp.

## Рецепты для camera-ppp

Файл настройки IMX519 и `camera.qcom.so` взять со своего телефона.

    for g in 1 2 4 8 16 32; do tools/ipe_recipe.py --lib camera.qcom.so --tuning com.qti.tuned.semco_imx519.bin --size 2304x1728 \
        --out-size 1920x1080 --ica 1 --gain $g --anr --tf --asf -o ipe-$g.bin; done      # на телефон в ~/.local/share/camera-ppp

Для 4K то же с `--size 4096x2304 --out-size 3840x2160` и именами `ipe4k-$g.bin`.

Приложение берёт рецепт по усилению, помноженному на лишнее осветление ISP (сверх 14 раз).

## Откатить

Перезагрузка: модули не прописаны в автозагрузку. Файл прошивки убрать: `sudo rm /lib/firmware/CAMERA_ICP.elf`.
Если всё отвечало и устройство закрыто, можно без перезагрузки: `sudo rmmod icp-ipe icp-node`.
