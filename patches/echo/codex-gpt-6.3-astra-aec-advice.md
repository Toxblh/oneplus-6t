**Я бы сейчас занялся загрузкой `mmecns_module.so.1` через FastRPC и запуском `0x10F89`, затем отправил только шесть параметров из родной ACDB через `SET_PARAM_V2`.** Это наиболее перспективный короткий путь для вашего OnePlus 6T.

Нашёл несколько существенных деталей, причём часть из них проверил непосредственно на ваших файлах ACDB и опубликованных бинарниках прошивки OnePlus SDM845.

## 1. Какие параметры действительно управляют SM_ECNS

**Уверенность высокая.** Нашёл заголовки Qualcomm AVS с описанием алгоритмов, включая структуры калибровки и исходники менеджера топологий. Это исходники SDM670, близкого поколения DSP, поэтому переносимость отдельных внутренних деталей на SDM845 требует проверки. ID второго поколения дополнительно подтверждаются вашей ACDB.

### SM_ECNS первого поколения — `0x10F71`

| Имя | ID | Назначение |
|---|---|---|
| `VOICE_MODULE_SMECNS` | `0x10EE0` | Сам модуль |
| `VOICE_PARAM_MOD_ENABLE` | `0x10E00` | Включение модуля |
| `VOICE_PARAM_SMECNS` | `0x10E01` | Старый формат настройки EC, 92 байта |
| `VOICE_PARAM_SMECNS_EXT` | `0x10E27` | Версионированная настройка EC |
| `VOICE_PARAM_SMECNS_PRESET` | `0x10E02` | Начальные коэффициенты фильтра |
| `VOICE_PARAM_AF_COEFFS` | `0x10E19` | Коэффициенты адаптивного фильтра |
| `VOICE_PARAM_FNS` | `0x10E0B` | Шумоподавление |

Таким образом, для `0x10F71` правильный MID — **`0x10EE0`**. Предложенный `0x10F95` для этой задачи не подтверждается.

Источники — [smecns_calib.h](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/api/algos/prop/smecns_calib.h), [ecns_common_param_calib.h](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/api/algos/prop/ecns_common_param_calib.h), [таблица модулей топологий](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/voice/services/voice_common/src/prop/voice_module_topo_db_if.cpp).

### Минимальный эксперимент без ACDB

Отправить в **CVP session handle** после успешного `TOPOLOGY_COMMIT`:

```c
struct {
    struct apr_hdr hdr;
    u32 mem_handle;
    u64 mem_address;
    u32 mem_size;

    u32 module_id;
    u32 param_id;
    u16 param_size;
    u16 reserved;

    u16 enable;
    u16 reserved2;
} __packed cmd = {
    .hdr.opcode = 0x0001133D,
    .hdr.pkt_size = sizeof(cmd),
    .mem_handle = 0,
    .mem_address = 0,
    .mem_size = 16,
    .module_id = 0x00010EE0,
    .param_id = 0x00010E00,
    .param_size = 4,
    .enable = 1,
};

ret = q6voice_common_send(cvp, &cmd.hdr);
```

Формат подтверждён [voice_param_mod_enable_calib.h](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/api/algos/voice_param_mod_enable_calib.h) и [vss_common_public_if.h](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/api/cvd/vss_common_public_if.h).

**Однако вероятность, что одного этого хватит, низкая.**

В описании модуля SMECNS значение `Enable` по умолчанию уже `1`. При этом в структуре `voice_param_smecns_ext_t` отдельное поле `Mode` управляет активацией внутренних блоков EC, и его значение по умолчанию в метаданных калибровки равно `0`.

Есть также следующие поля:

- `echo_path_delay`
- `AF_limit`
- `AF_twoalpha`
- `AF_erl`
- `input_gain`
- `output_gain`
- `Rx_Ref_Gain`

Для `VOICE_PARAM_SMECNS_EXT` версия 0 занимает 96 байт, версия 1 — 112 байт.

Я не нашёл достоверной расшифровки битов `Mode` первого поколения. Советовать произвольную маску вроде `0x1`, `0x7` или `0xFFFF` здесь было бы гаданием. Значения из метаданных QACT также не гарантируют фактическое состояние алгоритма после создания в DSP.

### Сначала сделать GET_PARAM

Это даст больше информации, чем дальнейший перебор топологий.

| Команда | Opcode |
|---|---|
| `VSS_ICOMMON_CMD_GET_PARAM_V2` | `0x1133E` |
| `VSS_ICOMMON_RSP_GET_PARAM` | `0x11008` |
| `VSS_ICOMMON_CMD_GET_PARAM_V3` | `0x13246` |
| `VSS_ICOMMON_RSP_GET_PARAM_V3` | `0x13247` |

Для V2 структура запроса после APR header:

```c
struct {
    u32 mem_handle;
    u64 mem_address;
    u16 mem_size;
    u32 module_id;
    u32 param_id;
} __packed;
```

Проверил бы последовательно `0x10E00`, `0x10E27`, `0x10E0B` для MID `0x10EE0`. Для начала достаточно выделить `mem_size = 256` под in-band ответ `0x10E27`.

В вашем `ksrc/sound/soc/qcom/qdsp6/q6voice-common.h` уже есть `q6voice_common_send_resp()`, но обнаружил ограничение:

```c
u32 resp_data[4];
```

Это всего 16 байт. Даже ответ на чтение `MOD_ENABLE` с заголовком параметра и статусом требует 20 байт. Увеличьте хотя бы до `u32 resp_data[256]`, сохраняйте реальную длину ответа и проверяйте status внутри ответа.

Ещё одна важная деталь из [Vptx_Modules.cpp](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/voice/services/voice_proc_tx/src/Vptx_Modules.cpp) — AVS поддерживает **virtual stub** для алгоритмов. Для такого модуля код пропускает инициализацию и устанавливает `is_enabled = FALSE`.

Поэтому успешный commit `0x10F71` сам по себе не доказывает, что на вашей прошивке работает настоящий алгоритм SMECNS. Это одна из моих гипотез.

### EC_REF

**Уверенность высокая.** Для обычного handset используется:

```c
vocproc_mode   = 0x00010F7C; // EC_INT_MIXING
ec_ref_port_id = 0xFFFF;
```

При таком режиме ADSP сам формирует reference из внутреннего аудио и голосового тракта. Поле `ec_ref_port_id` игнорируется.

Внешний режим:

```c
vocproc_mode = 0x00010F7D; // EC_EXT_MIXING
```

Тогда нужны настоящий AFE reference port и соответствующее описание канала.

| Параметр | ID |
|---|---|
| `VSS_MODULE_CVD_GENERIC` | `0x1316E` |
| `VSS_PARAM_VOCPROC_EC_REF_CHANNEL_INFO` | `0x13290` |
| `VSS_PARAM_EC_REF_PORT_ENDPOINT_MEDIA_INFO` | `0x13255` |

Ваш `q6cvp.c` уже использует правильный режим внутреннего смешивания. Я бы пока его оставил. [Описание режима Qualcomm](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/api/cvd/vss_ivocproc_public_if.h).

---

## 2. Что такое `0x10F8A` и `0x10F8B`

**Уверенность высокая. Это RX-топологии.**

| ID | Имя Qualcomm |
|---|---|
| `0x10F70` | `VPM_TX_NONE` / `VPM_RX_NONE` |
| `0x10F71` | `VPM_TX_SM_ECNS` |
| `0x10F72` | `VPM_TX_DM_FLUENCE` |
| `0x10F73` | `VPM_TX_SM_FLUENCEV5` |
| `0x10F74` | `VPM_TX_DM_FLUENCEV5` |
| `0x10F86` | `VPM_TX_DM_VPECNS` |
| `0x10F87` | `VPM_TX_QM_FLUENCE_PROV2` |
| `0x10F88` | `VPM_TX_DM_FLUENCEV5_BROADSIDE` |
| `0x10F89` | `VPM_TX_SM_ECNS_V2` |
| `0x10F77` | `VPM_RX_DEFAULT` |
| `0x10F8A` | `VPM_RX_DEFAULT_V2` |
| `0x10F8B` | `VPM_RX_DEFAULT_V3` |

Источник — [adsp_vpm_topo_api.h](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/api/voice/inc/prop/adsp_vpm_topo_api.h).

Почему они проходят commit на TX — предположительно, проверка обращается к общей базе voice-топологий без строгой проверки направления. Достоверно механизм именно вашей версии DSP не установил.

Из дальнейших тестов TX их можно исключить.

---

## 3. Почему падает `0x10F89`

### Нашёл конкретную библиотеку для OnePlus SDM845

**Это наиболее важная находка.**

В [опубликованном комплекте firmware-oneplus-sdm845](https://gitlab.com/sdm845-mainline/firmware-oneplus-sdm845/-/tree/3e31a0c3e5a061645c09f805387b49fa9d35acbf/usr/share/qcom/sdm845/OnePlus/oneplus6/dsp/adsp) присутствуют:

```text
mmecns_module.so.1
fluence_voiceplus_module.so.1
map_AVS_SHARED_LIBS_845.adsp.prodQ.txt
```

Я проверил содержимое ELF `mmecns_module.so.1`. Внутри действительно есть:

```text
capi_v2_voice_sm_ecns_v2_init
capi_v2_voice_sm_ecns_v2_get_static_properties
capi_v2_voice_sm_fv5_init
capi_v2_voice_dm_fv5_bs_init
capi_v2_voice_dm_fv5_ef_init
```

В `fluence_voiceplus_module.so.1` присутствуют:

```text
voice_dmecns_capi_v2_init
voice_vpecns_capi_v2_init
```

И обе библиотеки перечислены в [карте динамических модулей AVS для SDM845](https://gitlab.com/sdm845-mainline/firmware-oneplus-sdm845/-/blob/3e31a0c3e5a061645c09f805387b49fa9d35acbf/usr/share/qcom/sdm845/OnePlus/oneplus6/dsp/adsp/map_AVS_SHARED_LIBS_845.adsp.prodQ.txt).

Это очень хорошо объясняет именно ваш набор результатов.

| TX | Результат | Вероятная причина |
|---|---|---|
| `10F70` | OK | Нет EC |
| `10F71` | OK | Старый встроенный алгоритм или stub |
| `10F72` | FAIL | `fluence_voiceplus_module.so.1` |
| `10F73` | FAIL | `mmecns_module.so.1` |
| `10F74` | FAIL | `mmecns_module.so.1` |
| `10F86` | FAIL | `fluence_voiceplus_module.so.1` |
| `10F88` | FAIL | `mmecns_module.so.1` |
| `10F89` | FAIL | `mmecns_module.so.1` |

**Моя основная гипотеза — ADSP не может загрузить динамические библиотеки алгоритмов.** Уверенность высокая, но подтвердить причинно-следственную связь можно только на устройстве.

Для SDM845 искать нужно прежде всего **`mmecns_module.so.1`**, хотя на surya библиотека называется `smecns_v2_module.so.1`.

### Что проверить на телефоне

```bash
find /usr/share/qcom /lib/firmware /vendor /dsp \
    \( -iname '*ecns*' -o -iname '*fluence*' \
    -o -iname '*AVS_SHARED*' \) 2>/dev/null

strings -a adsp.mbn |
    grep -Ei 'mmecns|sm_ecns|smecns|fluence_voiceplus|audio_process'

readelf -Ws mmecns_module.so.1 |
    grep -Ei 'sm_ecns_v2|fv5'

readelf -d mmecns_module.so.1
```

Простое присутствие ID `0x10F1F` в `adsp.mbn` ничего не доказывает — он может содержаться в базе AMDB, описывающей динамический модуль.

Проверить загрузчик:

```bash
systemctl list-units | grep -Ei 'fastrpc|hexagonrpc'
journalctl -b | grep -Ei 'fastrpc|audiopd|mmecns|fluence|dlopen'
```

Нужны доступность библиотек для DSP, работающий listener, подходящий FastRPC PD и возможность выделять remote heap. Начал бы с трассировки запросов открытия файлов во время `TOPOLOGY_COMMIT`.

Библиотеки берите из комплекта, совместимого с вашим `adsp.mbn`.

Рабочий пример surya действительно подтверждает этот механизм с audio PD и root PD. [Разбор реализации surya](https://github.com/woodyst/surya-pmos/blob/main/docs/echo-cancellation.es.md).

### Нужны ли 16 кГц?

**Скорее нет.**

В [Vptx_utils.cpp](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/voice/services/voice_proc_tx/src/prop/Vptx_utils.cpp) функция `vptx_validate_sample_rate_for_static_topology()` ограничивает частоту обработки до 16 кГц для старых `SM_ECNS`, `DM_FLUENCE`, `DM_VPECNS`.

Для `SM_ECNS_V2` такого ограничения в этой функции нет.

Кроме того, частота физического AFE endpoint и частота обработки vocproc — разные величины. В вашей ACDB есть комбинации портов 48000/48000 с обработкой речи 8000, 16000, 32000 и 48000.

Оставил бы endpoint 48 кГц, если именно на этой частоте реально открыт SLIMbus.

### Нужна ли регистрация ACDB до commit?

Для стандартной `0x10F89` — маловероятно. В таблице Qualcomm она присутствует как статически определённая топология. Её алгоритм при этом может загружаться динамически.

Для `0x1000BFF1` и `0x1000BFF2` регистрация custom topologies действительно нужна.

---

## 4. Что конкретно извлечь из OnePlus ACDB

Я разобрал обе локальные версии `MTP_Handset_cal.acdb`, от 2019 и 2021 года.

### Реальные пары устройств

| ACDB ID | Имя | Voice topology |
|---|---|---|
| TX 4 | `HANDSET_MIC` | `0x10F89` |
| TX 5 | `HANDSET_MIC_BROADSIDE_FLUENCEV5` | `0x10F88` |
| TX 6 | `HANDSET_MIC_ENDFIRE` | `0x10F72` |
| TX 40 | `HANDSET_MIC_FLUENCEV5` | `0x10F73` |
| TX 41 | `HANDSET_MIC_ENDFIRE_FLUENCEV5` | `0x1000BFF1` |
| RX 7 | `HANDSET_SPKR` | `0x1000BFF2` |

Учитывая `persist.vendor.audio.fluence.voicecall=true`, Android вполне мог выбирать TX 41. Для вашего эксперимента с одним микрофоном я бы выбрал **TX 4 / RX 7**.

### Реальные параметры SMECNS V2

Для пары `4/7`, endpoint `48000/48000`, LTE AMR-WB я получил из `VPST` следующие данные:

**`VOICE_MODULE_SMECNS_V2 = 0x00010F1F`**

| PID | Имя | Размер | Содержимое |
|---|---|---:|---|
| `0x10E00` | `VOICE_PARAM_MOD_ENABLE` | 4 | `1` |
| `0x10E61` | `VOICE_PARAM_SMECNS_V2_EC` | 168 | Version 2, Mode `0x0480032D` |
| `0x10E62` | `VOICE_PARAM_SMECNS_V2_NS` | 96 | Version 0 |
| `0x10E63` | `VOICE_PARAM_SMECNS_V2_EC_DELAY` | 4 | `0` |
| `0x10E82` | `VOICE_PARAM_MUTE_DET` | 24 | Калибровка детектора |
| `0x10EAB` | `VOICE_PARAM_FLUENCE_FLEC` | 68 | Калибровка FLEC |

Все шесть блоков для этой пары и частоты портов одинаковы во всех найденных строках с MID `0x10F1F`, включая NB и WB.

Форматы структур подтверждены [smecns_v2_calib.h](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/api/algos/prop/smecns_v2_calib.h).

Интересный момент — `EC_DELAY` задаётся в единицах отсчётов **8 кГц**, то есть по 125 мкс. В родной калибровке 48/48 он нулевой.

Для старого `0x10EE0` я не нашёл соответствующих записей в проверенных CDFT OnePlus. Переносить туда параметры `0x10F1F` нельзя — ABI алгоритмов разный.

### Готовый минимальный экстрактор

Следующий код проверил на обеих ваших версиях ACDB. Он извлекает родные параметры и формирует **готовый payload `VSS_ICOMMON_CMD_SET_PARAM_V2` без APR-заголовка**.

```python
from pathlib import Path
from struct import pack, unpack_from
from hashlib import sha256

b = Path("acdb/etc/acdbdata/MTP/MTP_Handset_cal.acdb").read_bytes()
assert b[:8] == b"QCMSNDDB"

def u(b, i):
    return unpack_from("<I", b, i)[0]

i = 32
while b[i:i+8] != b"DATAPOOL":
    i += 12 + u(b, i+8)

pool = b[i+12:i+12+u(b, i+8)]

data = bytearray()

for pid, offset in [
    (0x10E00, 0x0200),
    (0x10E61, 0xC3DC),
    (0x10E62, 0x11B8),
    (0x10E63, 0x06A0),
    (0x10E82, 0x2A40),
    (0x10EAB, 0x5EAC),
]:
    n = u(pool, offset)
    data += pack("<IIHH", 0x10F1F, pid, n, 0)
    data += pool[offset+4:offset+4+n]

payload = pack("<IQI", 0, 0, len(data)) + data

assert len(data) == 436
assert len(payload) == 452
assert sha256(payload).hexdigest() == (
    "b0e76bf5db2317d05d5825d25d2c6a61"
    "069da855f53de8f2025af84909678182"
)

Path("smecns-v2-handset.bin").write_bytes(payload)
```

Смещения здесь намеренно фиксированные именно для проверенных OnePlus ACDB. Контрольная сумма защищает от случайного применения к другой версии.

В ядре достаточно `request_firmware()`, выделить `APR_HDR_SIZE + 452`, скопировать payload сразу за заголовком, установить opcode `0x1133D` и отправить в CVP.

Для диагностики сначала можно разделить шесть параметров на отдельные команды, чтобы узнать, какой именно PID отвергается.

**Это мой рекомендуемый минимальный эксперимент после устранения ошибки commit.** Структуру и данные я проверил, результат на физическом DSP пока неизвестен.

---

## 5. Порядок команд

### Вариант A — минимальная калибровка

```text
1. Поднять FastRPC и обеспечить доступ к mmecns_module.so.1

2. Создать MVM / CVS passive sessions

3. CVP CREATE_FULL_CONTROL_SESSION_V3     0x13169
   TX topology = 0x10F89
   RX topology = 0x10F77
   mode        = 0x10F7C
   ec_ref      = 0xFFFF

4. CVP SET_PARAM_V2                       0x1133D
   MID = 0x1316E
   RX_CHANNEL_INFO                       0x1328F
   TX_CHANNEL_INFO                       0x1328E
   RX_PORT_ENDPOINT_MEDIA_INFO           0x13254
   TX_PORT_ENDPOINT_MEDIA_INFO           0x13253

5. CVP TOPOLOGY_COMMIT                    0x13198

6. CVP SET_PARAM_V2                       0x1133D
   MID = 0x10F1F
   шесть параметров из ACDB

7. CVP ENABLE                             0x100C6
8. MVM ATTACH_VOCPROC                     0x1123E
9. MVM START_VOICE                        0x11190

10. Проверить GET_PARAM и при необходимости
    повторить шаг 6 на работающем звонке.
```

Последний шаг важен, потому что изменение состояния голосового сервиса может вызвать повторную конфигурацию алгоритмов.

В вашем `ksrc/.../q6voice.c` обнаружил ещё один потенциальный источник ложных результатов — `session_create_v3()` продолжает работу после неудачного `q6cvp_topology_commit()`. Ошибки `send_channel_info()` и `send_media_format()` тоже не проверяются. Для экспериментов я бы сделал все пять операций обязательными с проверкой возврата.

### Вариант B — полная калибровка производителя

| Этап | Opcode |
|---|---|
| CORE `SHARED_MEM_MAP_REGIONS` | `0x12924` |
| CORE `REGISTER_TOPOLOGIES` | `0x12923` |
| MVM `MAP_PHYSICAL` | `0x11334` |
| CVS `REGISTER_STATIC_CALIBRATION_DATA` | `0x1307D` |
| CVP `REGISTER_DEVICE_CONFIG` | `0x11371` |
| CVP `REGISTER_STATIC_CALIBRATION_DATA` | `0x13079` |
| CVP `REGISTER_DYNAMIC_CALIBRATION_DATA` | `0x1307B` |

Для per-vocoder формата используйте `static` и `dynamic` с соответствующими колонками. Старые V2 registration opcodes — `0x11373`, `0x11374`, `0x11369`.

Custom topologies регистрировать до создания CVP. Device config и таблицы CVP — после commit, до enable. Для MVM mapping начал бы с `is_cached=1`, как в рабочем примере surya.

В вашем `MTP_Global_cal.acdb` действительно есть `GPROPLUT` property `0x131A7`, размер 864 байта, 25 custom topologies. Включая следующие:

```text
0x1000BFF1 → содержит MID 0x1000B500
0x1000BFF0 → содержит MID 0x1000B500
0x1000BFF2 → содержит MID 0x1000B501
```

Это дополнительный аргумент начать с `0x10F89 + 0x10F77`, чтобы исключить зависимость от проприетарных модулей OnePlus.

### Формат `.acdb`

Конкретно ваши файлы имеют такую структуру:

```text
QCMSNDDB
32-byte file header

повторяющиеся chunks:
    char tag[8]
    uint32_le length
    uint8 data[length]
```

Основные таблицы:

| Chunk | Назначение |
|---|---|
| `DPROPLUT` | Свойства устройств, включая topology ID `0x113AF` |
| `VDPILUT0` | Vocproc device configuration |
| `VPSTLUT0` | Static calibration по TX/RX device и частотам |
| `VPSTCVD0` | Network, sample rates, media ID и другие CVD-колонки |
| `VPSTOFST` | Смещения в CDFT/CDOT |
| `VPSTCDFT` | Список пар MID/PID |
| `VPSTCDOT` | Смещения данных параметров |
| `VPDY*` | Dynamic / volume calibration |
| `VST2*` | Stream calibration в Global ACDB |
| `DATAPOOL` | Данные с префиксом длины `uint32_le` |

Для вашей строки LTE AMR-WB получил:

```text
VPSTLUT0  = (4, 7, 48000, 48000, 0x714, 0)
CVD index = 65

CVD key =
    0x11363  16000  0  0x13085  0x13085  0x10FC7  0x1308A

CDFT offset = 0x220
CDOT offset = 0x454
```

Готового поддерживаемого открытого парсера именно этого формата я не нашёл. Для полной калибровки ваш существующий подход с `acdb-capture/shim.c`, `libaudcal.so`, `libacdbloader.so` и перехватом ioctl выглядит разумно.

Обратите внимание, что текущий `make-cal.py` не сохраняет stream и stream-col. При переходе к полной калибровке я бы добавил их.

---

## 6. Как проверить, что линейный AEC действительно работает

У SMECNS V2 есть особенно полезный параметр:

```text
MID = 0x10F1F
PID = 0x10E64  VOICE_PARAM_SMECNS_V2_EC_STATE
```

Read-only структура состояния занимает 700 или 708 байт в зависимости от версии.

В ней Qualcomm описывает поля:

```text
AF_Transfer_Flag[2]
AF_Divg_Frame[2]
AF_ERLE_DT_Flag[2]
AF_ERLE_Flag[2]
AF_Far_Vad
AF_DT_Flag[2]
AF_Clip_Flag
PP_Rx_Eng_Bands[32]
PP_Echo_Eng_Bands[32]
PP_NL_Echo_Eng_Bands[32]
```

Если конкретная сборка разрешает чтение этого RTM-параметра через GET_PARAM, это практически идеальная диагностика для вашей задачи.

- `PP_Rx_Eng_Bands` остаётся нулевым при громком far-end — проверять reference.
- Есть энергия RX, но адаптация отсутствует — проверять Mode, delay, enable и состояние фильтра.
- Есть clipping — уменьшать ADC/DEC.
- Меняются флаги адаптации и ERLE — можно уже исследовать качество калибровки.

Поддержку чтения `0x10E64` через обычный GET_PARAM на конкретном SDM845 я не подтвердил. В заголовке параметр отмечен как RTM.

Ваш результат `DEC7 +9 дБ → эхо +25 дБ` действительно указывает на сильную нелинейность тракта. Но сам по себе он ещё не исключает существование адаптивного фильтра с плохой сходимостью или отсутствующей опорой.

---

## 7. Возможен ли программный AEC на CPU

**Да, архитектурно возможен.** Причём у CVD есть более подходящий интерфейс, чем обычный incall recording.

### Vocoder PCM — VSS_IVPCM

| Команда | ID |
|---|---|
| `VSS_IVPCM_CMD_START_V2` | `0x11339` |
| `VSS_IVPCM_EVT_PUSH_BUFFER_V2` | `0x1133A` |
| `VSS_IVPCM_EVT_NOTIFY_V2` | `0x1133B` |
| `VSS_IVPCM_CMD_STOP` | `0x1100B` |
| `VSS_IVPCM_TAP_POINT_TX_DEFAULT` | `0x11289` |
| `VSS_IVPCM_TAP_POINT_RX_DEFAULT` | `0x1128A` |

Направления:

```c
OUT    = 0;
IN     = 1;
OUT_IN = 2;
```

Поддерживаемые явно заданные частоты — 8000, 16000, а также AUTO.

[Спецификация VSS_IVPCM](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/adsp_proc/avs/main/api/cvd/vss_ivpcm_public_if.h).

Предполагаемая схема:

```text
RX tap OUT ────────────→ reference ─┐
                                    ↓
TX tap OUT ────────────→ WebRTC AEC3
                                    ↓
TX tap IN  ←────────── обработанный PCM
```

Нужно реализовать shared memory, push/notify, синхронизацию, а главное — подтвердить, что TX `OUT_IN` позволяет заменить исходный поток в вашей сборке CVD и доступен для модемной passive session.

Обычные команды:

```text
VSS_IRECORD_CMD_START    0x112BE
VSS_IPLAYBACK_CMD_START  0x112BD
```

дают запись и подмешивание аудио. Без отдельного механизма удаления исходного микрофонного сигнала полноценного AEC таким способом не получится. Сам `VoiceMMode1` также не гарантирует доступ CPU к PCM звонка.

Я бы рассматривал этот путь как запасной.

---

## Мой приоритет работ

| Приоритет | Действие | Ожидаемый результат |
|---|---|---|
| 1 | Проверить наличие и доступность `mmecns_module.so.1` через FastRPC | Устранение причины отказа `0x10F89` |
| 2 | Добиться успешного commit `10F89/10F77` | Рабочий граф SMECNS V2 |
| 3 | Отправить 452-байтный payload из экстрактора | Проверка AEC без полной регистрации ACDB |
| 4 | Реализовать GET_PARAM, прочитать `0x10E64` | Диагностика reference и адаптации |
| 5 | Подключить полную родную калибровку | Корректные профили, уровни, задержки |
| 6 | Исследовать IVPCM | Резервный CPU AEC |

**Главный вывод:** у вашего SDM845 есть конкретная динамическая реализация SMECNS V2, и в ваших файлах ACDB уже есть согласованный набор параметров для неё. Обе части я проверил. Осталось подтвердить загрузку библиотеки и применение этих параметров на живом DSP. На подбор недокументированных битов старой `0x10F71` я бы сейчас много времени не тратил.
