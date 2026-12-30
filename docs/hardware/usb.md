# USB: данные, гаджеты, OTG

Коротко: USB 2.0, сеть и консоль по кабелю работают. Наружу порт с 24.12 настроен на 1,5 А (раньше 0,75 А из-за ошибки таблицы), под нагрузкой не мерили.

Метки: **[К]** код или DT, **[Т]** видно на телефоне 24.12.2026 (ядро op6t1), **[Р]** записано в репозитории, **[Д]** документация, **[П]** предположение.

## Железо
Контроллер DWC3 `a600000.usb`, PHY QUSB2 `88e2000`. Второй контроллер `a8f8800` и оба PHY USB 3 выключены [Т]. У OnePlus тоже `maximum-speed = "high-speed"` [К]. Прошивки нет.

## Драйвер
`dwc3`, `dwc3-qcom-legacy`, `phy-qcom-qusb2`, `qcom_usb_vbus-regulator`, открытые. Службы: `usb-gadget-ncm-acm` (работает [Т]).

## Возможности

| Возможность | Предел железа или документации | Android на 6T | У нас сейчас | Что мешает |
|---|---|---|---|---|
| Скорость | чип умеет USB 3, разъём USB 2.0 [Д] | USB 2.0 | high-speed, 480 Мбит/с [Т] | плата |
| Сеть и консоль (NCM + ACM) | да | RNDIS [П] | работают [Р], служба активна [Т] | |
| Файлы MTP | FunctionFS в ядре есть [Т] | да [П] | нет, есть SFTP | нет сервера в ALT; подойдёт uMTP-Responder |
| Накопитель, HID, RNDIS | модули собраны [Т] | да | не настроены | служба |
| Веб-камера и микрофон для ПК | функции UVC и UAC2 ядра | нет | в ядре выключены [Т]; патч 0093 их включает [Р] | пересборка ядра и программа, подающая кадры |
| OTG: клавиатура, флешка, сеть, звук | роль host | да | драйверы есть [Т], **с устройствами не проверено** | проверка руками |
| Ток наружу | 0,25..2 А шагом 0,25 (`v1_params.otg_cl`) [К], [Д] | 1,5 А, при заряде до 15 % 1 А [К] | 1,5 А: 0x1152 = 05, `charging/0005` [Т] | под нагрузкой не мерили |
| NTFS, exFAT | | exFAT | exFAT в ядре, NTFS через `ntfs-3g` [Т][Р] | |

**Ошибка тока, исправлена `charging/0005`.** DT просит 1,5 А. Драйвер 7.1 знает только таблицу PM8150B (шаг 0,5 А) и пишет номер 2 [К]. В PMI8998 номер 2 значит 0,75 А: у OnePlus для 1,5 А стоит 5 [К]. В новом основном ядре есть отдельная `pmi8998_curr_table` [Д]; у нас это `charging/0005` [Р]. Амперметром не меряли. При этом по USB PD телефон обещает 1,5 А.

## Для чего пригодится
Диски, Ethernet, док, ЦАП, радиоприёмники и программаторы; телефон как сетевая карта и веб-камера ноутбука.

## Что улучшить
1. Снижать ток до 1 А при заряде ниже 15 %, как завод. Таблица PMI8998 уже перенесена.
2. Проверить руками флешку, клавиатуру, Ethernet. Минуты.
3. Веб-камера через UVC: включить функцию при пересборке ядра. Дни.
4. MTP: пакет uMTP-Responder. День, польза только для Windows.
5. USB 3 **не делать**: линий на разъёме, судя по всему, нет.

## Чего не хватает драйверу (сравнено 26.12.2026)
| Возможность | Где есть готовый код или описание | У нас | Труд и риск |
|---|---|---|---|
| Настройка сигнала USB под плату 6T | [таблицы OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-21/arch/arm64/boot/dts/qcom/fajita.dtsi#L674): телефон TUNE1 = 47, TUNE2 = 2b, 0x198 = 12; для OTG TUNE1 = 46, 0x198 = 21 | значения эталонной платы: 45, 29, 20 [К]. Свойства есть: `qcom,preemphasis-level`, `qcom,hsdisc-trim-value`, `qcom,bias-ctrl-value` ([описание](https://www.kernel.org/doc/Documentation/devicetree/bindings/phy/qcom,qusb2-phy.yaml)) | минуты в DT, низкий. Помочь может при обрывах на длинном кабеле [П]. Разные числа для двух ролей драйвер не умеет |
| Перегрузка 5 В наружу | [OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-21/drivers/power/supply/qcom/smb-lib.c#L8174): выключить, подождать, включить снова | не обрабатывается, прерывания нет в DT [К]: прожорливый диск может остаться без питания до переподключения [П] | день, средний |
| Ток наружу 1 А при заряде до 15 % | [OnePlus](https://github.com/LineageOS/android_kernel_oneplus_sdm845/blob/lineage-21/drivers/power/supply/qcom/smb-lib.c#L6210) | нет [К] | часы, низкий |
| Таблица тока PMI8998 | [основное ядро](https://patchwork.kernel.org/series/1218329/) | есть, `charging/0005` [Р] | готово; при новом ядре патч убрать |
| Веб-камера для ПК | [UVC gadget](https://docs.kernel.org/usb/gadget_uvc.html) | функция ядра включается патчем 0093, программы нет | дни, низкий |

## Источники
- [qcom_usb_vbus-regulator.c, основное ядро](https://raw.githubusercontent.com/torvalds/linux/master/drivers/regulator/qcom_usb_vbus-regulator.c): отдельная таблица для PMI8998.
- [Патч PMI8998 VBUS](https://patchew.org/linux/20250211194918.2517593-1-james.a.macinnes@gmail.com/20250211194918.2517593-3-james.a.macinnes@gmail.com): 0,25..2 А шагом 0,25.
- [uMTP-Responder](https://github.com/viveris/uMTP-Responder): GPLv3, FunctionFS.
- [Характеристики OnePlus 6T](https://www.oneplus.com/global/6t/specs): USB 2.0, Type-C.
- [../../patches/usb-gadget/README.md](../../patches/usb-gadget/README.md), `qpnp-smb2.c` ядра OnePlus.
- [Серия VBUS для PMI8998](https://patchwork.kernel.org/series/1218329/): принята в основное ядро, 6 и 6T включены.
