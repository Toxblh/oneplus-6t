# OnePlus 6T — проверка AEC

На телефоне вне звонка проверьте активное ядро и модули. Наличие файлов в updates не гарантирует, что ядро загрузило их.

```sh
uname -r
modinfo -n q6voice
modinfo -n q6core
ls /sys/module/q6voice/parameters/cal_dir /sys/module/q6core/parameters/custom_topologies
cat /lib/firmware/qcom/sdm845/oneplus6/voice/rx7-tx4/topology.txt
```

Нужны CVD v2.3 в активном DT и модули из обоих патчей ../kernel для текущего ядра. Сохраните предыдущие модули updates/q6echo перед заменой. После замены выполните depmod -a и перезагрузитесь. Для отката восстановите предыдущие файлы, повторите depmod -a и перезагрузку.

Из этого каталога на телефоне выполните `sudo sh install.sh`. Скрипт обновляет копии данных DSP из разделов слота A и включает службы. Они заработают после перезагрузки: на живом DSP root PD не перезапускается.

```sh
systemctl status hexagonrpcd-adsp-rootpd oneplus-aec
cat /sys/module/q6voice/parameters/cal_dir
sudo journalctl -kf | grep -Ei 'q6voice|q6cvp|calibration|topolog|falling back'
```

Во время звонка проверьте регистрацию калибровки и отсутствие fallback. Сравните записи через ../bench/echo-run.sh с одинаковой громкостью, положением телефона и уровнем микрофона. Проверьте слышимость ближней речи при одновременном разговоре. Успех службы сам по себе не подтверждает подавление эха.

Чтобы отключить калибровку, задайте AEC=0 в /etc/default/oneplus-aec и выполните `sudo systemctl restart oneplus-aec` вне звонка. Это сохраняет службу root PD. Локальные тесты запускаются через `sh test-activate.sh`.
