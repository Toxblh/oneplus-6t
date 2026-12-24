# DisplayPort через USB-C

Коротко: в чипе блок есть, на 6T картинки нет. Док определяется, но канал AUX молчит; вероятно, линии на плате не доведены до разъёма.

Метки: **[К]** код или DT, **[Р]** репозиторий, **[Д]** документация, **[П]** предположение.

## Железо
Контроллер `ae90000`, PHY `88e8000` (общий с USB 3) [К]. В DT OnePlus у `sde_dp` заданы ноги AUX 122, 123 и 38 [К], но в репозитории записано, что узел выключен и остался от эталонной платы [Р]. Разъём работает как USB 2.0 [Р, Д: Notebookcheck].

## Драйвер
`drivers/gpu/drm/msm/dp/` (`qcom,sdm845-dp`), открытый. В нашем DT узел `disabled` [К].

## Возможности

| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Скорость линии | до 8,1 Гбит/с (HBR3) [К: таблица OPP] | вывода нет [П] | выключено | AUX |
| Точечная частота | 675 МГц [К: DT Qualcomm] | - | предел `DP_MAX_PIXEL_CLK_KHZ` [К] | - |
| Режим DisplayPort, HPD | есть | - | в опыте включился, HPD = 1 [Р] | - |
| AUX, чтение EDID | есть | - | `-110` в обоих положениях штекера [Р] | вероятно, не разведено [П] |

## Для чего пригодился бы
Монитор как рабочий стол.

## Что улучшить
Ничего, тот же опыт не повторять. Доказать разводку мог бы запуск USB 3 на этом PHY, но он не поднялся [Р], а риск потерять USB до перезагрузки есть.
Взамен: адаптер DisplayLink (USB 2.0, не проверен) или картинка по Wi-Fi.

## Источники
- [patches/displayport](../../patches/displayport/README.md): опыт 23.12.2026.
- [DT fajita](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/boot/dts/qcom/fajita.dtsi): ноги AUX; [DT дисплея](https://raw.githubusercontent.com/LineageOS/android_kernel_oneplus_sdm845/lineage-20/arch/arm64/boot/dts/qcom/sdm845-sde.dtsi): 675 МГц.
- [Notebookcheck](https://www.notebookcheck.net/OnePlus-6T-Smartphone-Review.354071.0.html): USB 2.0, о видеовыходе ничего.
- [USB-C и PD](usb-c-pd.md).
