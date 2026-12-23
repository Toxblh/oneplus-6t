# ICP и IPE: вторая ступень аппаратной камеры (SDM845)

Отдельный модуль ядра 7.1: процессор ICP (Cortex-A5) с заводской прошивкой и блок IPE как устройство V4L2 mem2mem, NV12 → NV12.
Нужен для видео: временное шумоподавление (TF), пространственное (ANR), резкость (ASF), деформация кадра (ICA: сдвиг, поворот,
перспектива, до 9 полос по высоте для покатых строк) без GPU.

**На телефоне работает** на искусственных кадрах: без обработки бит в бит, TF+ANR снимают шум, ICA двигает кадр, ASF добавляет резкость,
2304x1728 → 1920x1080 со всем сразу 9–11 мс. С живой камерой не запускалось, расход не измерен.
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

## Откатить

Перезагрузка: модули не прописаны в автозагрузку. Файл прошивки убрать: `sudo rm /lib/firmware/CAMERA_ICP.elf`.
Если всё отвечало и устройство закрыто, можно без перезагрузки: `sudo rmmod icp-ipe icp-node`.
