# mtkkit

Инструмент для телефонов на чипах **MediaTek**: подключение к BootROM/preloader,
чистый Python-fastboot, разблокировка загрузчика и рутирование.

> ⚠️ **Только для ваших собственных устройств.** Разблокировка загрузчика стирает
> все данные, может «окирпичить» телефон и лишить гарантии. Работа с чужими
> устройствами без разрешения владельца — незаконна.

## Возможности

| Команда | Что делает |
|---|---|
| `mtkkit monitor` | следит за USB: сообщает, когда телефон подключён в BROM / preloader / fastboot / adb |
| `mtkkit brom info` | определяет чип (hwcode → модель SoC из базы на 89 чипов), версии, флаги защиты (SBC/SLA/DAA), ME ID и SoC ID |
| `mtkkit brom peek/poke` | чтение/запись 32-битных слов по адресу (отладка, низкоуровневый доступ) |
| `mtkkit fastboot …` | полноценный fastboot без бинарника `fastboot` (devices / info / getvar / raw) |
| `mtkkit unlock` | разблокировка загрузчика: `flashing unlock`, `flashing unlock_critical`, `oem unlock` |
| `mtkkit flash boot image.img` | прошивка раздела с учётом A/B-слотов, `mtkkit boot image.img` — временная загрузка |
| `mtkkit root --boot boot.img --patched magisk_patched.img` | рут-флоу: бэкап, прошивка patched boot, отключение verity, A/B-слоты |
| `mtkkit deep -- …` | продвинутые операции через движок [mtkclient](https://github.com/bkerler/mtkclient) (DA-прошивка, `da seccfg unlock` и т.п.) |

## Установка

```bash
pip install -r requirements.txt      # pyusb + pyserial
```

**Linux** — правила udev, чтобы не нужен был root:

```bash
sudo cp mtkkit/udev/99-mtkkit.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger
```

**Windows** — для режима BROM/preloader нужен драйвер: MediaTek VCOM (из
SP Flash Tool) или WinUSB через [Zadig](https://zadig.akeo.ie/). Для fastboot —
обычный Google USB-драйвер.

Запуск:

```bash
python -m mtkkit --help
# или
pip install -e . && mtkkit --help
```

## Как это работает

### Режимы подключения

* **BROM** (USB `0e8d:0003`) — встроенный BootROM чипа. Включается на выключенном
  телефоне при зажатой громкости+ / громкости− (кнопки зависят от модели) при
  подключении USB.
* **Preloader** (`0e8d:2000` и др.) — тоже на выключенном телефоне, но без
  кнопок; живёт несколько секунд.
* **Fastboot** — обычный загрузчик: `adb reboot bootloader` или комбинация
  кнопок.

`mtkkit monitor` покажет, в каком режиме телефон появился.

### Разблокировка загрузчика

```bash
mtkkit unlock
```

Стирает данные! Скрипт проверяет состояние (`getvar:unlocked`) и пробует
стандартные команды fastboot. Если производитель закрыл разблокировку токенами
(Xiaomi, Infinix, Tecno, Huawei…), потребуется официальная процедура или
через движок mtkclient:

```bash
mtkkit deep --install          # один раз, ставит mtkclient
mtkkit deep -- da seccfg unlock
```

### Рут через Magisk

1. `mtkkit unlock` (если ещё не разблокирован).
2. Найти **стоковый boot.img** именно вашей прошивки (из OTA/фуллрома) —
   `mtkkit` не качает прошивки сам.
3. Пропатчить его через приложение Magisk («Установка → Выбрать и пропатчить файл»).
4. Финал:

```bash
mtkkit root --boot stock_boot.img --patched magisk_patched.img
```

Скрипт сохранит копии в `mtkkit-backup/`, прошьёт boot (и второй слот, если
`--both-slots`), при `--vbmeta disable` отключит проверку подписей (запишет
нулевой заголовок vbmeta), выставит активный слот и перезагрузит телефон.

Если телефон зациклился на логотипе — верните сток:

```bash
mtkkit flash boot mtkkit-backup/boot-stock-*.img
```

### Низкоуровневый доступ (BROM)

```bash
mtkkit brom info                     # определение чипа и конфигурации защиты
mtkkit brom peek 0x80000000 --count 4
mtkkit brom poke 0xA01C0108 0x1234   # опасно! спрашивает подтверждение
```

## Поддержка устройств

Работает с любыми устройствами на MediaTek, которые открываются в BROM или
preloader (база покрывает MT65xx–MT69xx, Dimensity, Helio, модемные MT68xx и
др.). Прошивка разделов и fastboot-операции универсальны; разблокировка
зависит от политики производителя (см. выше). Для экзотических случаев —
`mtkkit deep`, который переиспользует базу поддержки mtkclient.

Не работает (и не пытается обходить): блокировки FRP/аккаунта Google, пароли
экрана, SIM-локи.

## Архитектура

```
mtkkit/
  transport.py   USB-bulk и serial транспорт, handshake A0 0A 50 05
  preloader.py   команды BootROM (0xD0–0xFF семейство)
  fastboot.py    чистый Python fastboot-клиент
  rootflow.py    сценарии unlock / flash / root / monitor
  devices.py     таблица hwcode → SoC (89 чипов)
  mtkeng.py      мост к движку mtkclient (опционально)
```

Протокол MediaTek (handshake, команды чтения/записи памяти, идентификация)
реализован по публичным спецификациям; для сверки использованы открытые
проекты [mtkclient](https://github.com/bkerler/mtkclient) (GPLv3) и
документация fastboot (AOSP). Таблица чипов составлена по открытой базе
mtkclient — как справочные данные о железе.

## Тесты

```bash
python -m unittest discover -s tests -v
```

Тесты не требуют устройств: протокольные слои проверяются на скриптованных
транспортах.

## Частые проблемы

* **`no MediaTek boot device found`** — телефон выключен? Другой кабель/порт?
  На Windows проверьте драйвер; на Linux — udev-правила и членство в `plugdev`.
* **`permission denied` (Linux)** — не установлены правила udev.
* **Handshake failed** — попробуйте удерживать другую клавишу громкости при
  подключении; часть чипов эхом возвращает тот же байт, часть — инвертированный,
  `mtkkit` принимает оба варианта.
* **`oem unlock` отклоняется** — производитель требует токен; см. раздел про
  `mtkkit deep`.
