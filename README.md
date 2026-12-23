# mtkkit

**Оркестратор для телефонов на MediaTek**: удобный GUI и CLI поверх движка
[mtkclient](https://github.com/bkerler/mtkclient), `adb` и `fastboot`.
Разблокировка загрузчика, прошивка разделов, перевод в fastboot, рут через Magisk.

> ⚠️ **Только для ваших собственных устройств.** Разблокировка загрузчика стирает
> все данные, может «окирпичить» телефон и лишить гарантии. Работа с чужими
> устройствами без разрешения владельца — незаконна.

## Где скачать

1. Кнопка **Code → Download ZIP** на странице репозитория:
   `https://github.com/kirillzlobin333-hue/surflol`
   (пока изменения не влиты в main, архив ветки с программой:
   `https://github.com/kirillzlobin333-hue/surflol/archive/refs/heads/arena/4261e080-surflol.zip`)
2. Распакуйте архив куда удобно.

## Как выглядит программа

Окно с большими вкладками «для чайника»:

* **1. Подключение** — программа сама показывает, видит ли телефон и в каком он режиме.
* **2. Разблокировка** — одна большая кнопка «РАЗБЛОКИРОВАТЬ ЗАГРУЗЧИК» + простые подсказки.
* **3. Рут** — одна большая кнопка «РУТИРОВАТЬ ТЕЛЕФОН (всё сделает сама)».
* **4. Прошивка и установка** — прошивка образов, движок, Magisk.

Внизу — журнал, где по-русски написано каждое действие программы.

### Рут в один клик

Кнопка «РУТИРОВАТЬ ТЕЛЕФОН» запускает автомат: программа сама находит
телефон, сама разблокирует загрузчик, сама качает всё нужное и прошивает.
От человека нужно только:

1. когда попросит — выключить телефон и подключить кабель с зажатой кнопкой
   громкости (2–3 раза за весь процесс, программа сама скажет когда);
2. 3 раза нажать в приложении Magisk на экране телефона.

Всё остальное — автоматически, с подсказками в журнале.

> Загрузчик и bootloader — одно и то же. «Разблокировка» = разблокировка
> загрузчика. Fastboot — это просто режим телефона, «разблокировать fastboot»
> не нужно — программа всё делает правильно сама.

## Быстрый старт

**Windows** (нужен [Python 3.9+](https://python.org) — при установке отметить
«Add python.exe to PATH»):

```
дважды кликните run.bat
```

**Если Python уже установлен, а run.bat пишет «Python не найден»** — это
частая беда Windows: вместо настоящего Python срабатывает заглушка Microsoft
Store. Новый run.bat сам умеет находить Python даже без PATH, но если всё же
не находит:

1. Нажмите Win → введите «Управление псевдонимами приложений» →
   **выключите** там `python.exe` и `python3.exe` → запустите `run.bat` снова;
2. или переустановите Python с [python.org](https://python.org), отметив
   галочку **Add python.exe to PATH**.

Скрипт сам создаст окружение, установит всё нужное (включая движок mtkclient)
и откроет графическую программу. Совет: распакуйте архив сразу на **диск D:** —
тогда и сама программа, и все её загрузки будут не на системном диске C.

**Linux / macOS**:

```bash
./run.sh
```

Вручную:

```bash
pip install -r requirements.txt   # зависимости + модули движка
python -m mtkkit setup            # сам движок mtkclient (из офиц. архива GitHub)
python -m mtkkit gui              # графический интерфейс
python -m mtkkit --help           # или командная строка
```

## Как это устроено

Весь «тяжёлый» низкоуровневый код выполняет **mtkclient** (BROM/preloader,
Download Agent, эксплойты, прошивка). `mtkkit` — прослойка-оркестратор:

```
mtkkit (GUI + CLI)
 ├── mtkclient  — BROM/DA: da seccfg unlock, w/r разделов, payload, reset
 ├── adb        — связь с загружённой системой (push/pull, Magisk, перезагрузки)
 └── fastboot   — встроенный Python-fastboot (бинарник не нужен)
```

Движок ставится одной командой `mtkkit setup` (pip-архив mtkclient, git не
нужен). Если хотите именно склонировать его в проект:

```bash
python -m mtkkit setup --clone    # git clone в engine/mtkclient
```

## Где хранятся данные (бэкапы и загрузки)

По умолчанию программа **не пишет на диск C:**:

* **Windows с диском D:** — папка `D:\mtkkit` (создаётся автоматически,
  `run.bat` прописывает её при первом запуске);
* если диска D: нет — `C:\Users\<вы>\mtkkit`;
* Linux/macOS — `~/mtkkit`.

**Выбрать другой диск или папку** можно в окне программы: строка
«Папка данных» → кнопка **«Выбрать папку...»**. Выбор запоминается в файле
`mtkkit.json` рядом с программой.

В CLI — флаг `--workdir` у команды `root` (там же дампы стоковых образов).

Что куда попадает:

| Что | Куда |
|---|---|
| бэкапы boot/vbmeta, magisk_patched, дампы | папка данных (по умолчанию `D:\mtkkit`) |
| Magisk APK | папка данных — программа качает его сама, без браузера |
| сама программа и её движок (venv) | папка, куда вы распаковали архив (совет: `D:\`) |

**Всё качает сама программа.** При первом запуске `run.bat` ставит движок
mtkclient **и** сразу скачивает Magisk APK в папку данных — всё в одном месте.
Кнопки в GUI: «Скачать Magisk APK» (обновить/скачать заново) и «Установить
Magisk на телефон» (ставит APK на подключённый телефон через adb, без
ручного копирования). В CLI то же самое: `mtkkit magisk` и
`mtkkit adb install <файл>`.

## Команды CLI

| Команда | Что делает |
|---|---|
| `mtkkit gui` | графический интерфейс |
| `mtkkit setup` | установка движка mtkclient |
| `mtkkit monitor` | следит за USB: BROM / preloader / fastboot / adb |
| `mtkkit brom info` | чип, версии, флаги защиты (SBC/SLA/DAA), ME ID |
| `mtkkit unlock` | разблокировка загрузчика через fastboot |
| `mtkkit unlock --via-brom` | то же через BROM-движок: `da seccfg unlock` + стирание данных + `da vbmeta 3` |
| `mtkkit flash boot img` | прошивка раздела (fastboot или `--via-brom`) |
| `mtkkit fastboot-mode` | перевод телефона в fastboot (`payload --metamode FASTBOOT`) |
| `mtkkit root --via-brom` | мастер-сценарий рута: дамп boot → патч Magisk → прошивка |
| `mtkkit root --boot stock.img --patched magisk.img` | рут через fastboot |
| `mtkkit reboot [bootloader]` | перезагрузка (adb или fastboot) |
| `mtkkit magisk` | скачать Magisk APK в папку данных |
| `mtkkit engine -- printgpt` | любая команда mtkclient напрямую |
| `mtkkit adb -- devices` | любая команда adb напрямую |

## Рут через Magisk (сценарий через BROM)

Работает на большинстве MediaTek-телефонов, даже если производитель закрыл
fastboot-разблокировку:

1. **Шаг 1** (`mtkkit root --via-brom`, или кнопка «Рут: шаг 1» в GUI):
   выключенный телефон подключается в BROM, программа сохраняет стоковый
   `boot` (+ `vbmeta`) в `mtkkit-backup/`.
2. **Шаг 2**: телефон включается; программа кладёт boot.img на телефон по adb,
   вы патчите его в приложении **Magisk** («Установка → Выбрать и пропатчить
   файл»), программа сама дождётся и скачает `magisk_patched-*.img`.
3. **Шаг 3**: телефон снова выключается и подключается в BROM; программа
   отключает verity (`da vbmeta 3`), прошивает пропатченный boot и
   перезагружает телефон.

Если что-то пойдёт не так — стоковый образ всегда лежит в `mtkkit-backup/`
и прошивается обратно (`mtkkit flash boot mtkkit-backup/boot-stock-*.img`).

## Разблокировка загрузчика

* **Через fastboot** (`mtkkit unlock`) — стандартные команды `flashing unlock` /
  `oem unlock`; годится, если производитель разрешает разблокировку.
* **Через BROM** (`mtkkit unlock --via-brom`) — схема mtkclient:
  `da seccfg unlock` → стирание `userdata,metadata,md_udc,cache` →
  `da vbmeta 3` → `reset`. Не требует fastboot и токенов производителя.

Оба варианта **стирают данные**.

## Подключение телефона

* **BROM**: выключенный телефон + зажатая громкость+ / громкости− при
  подключении USB (зависит от модели).
* **Preloader**: выключенный телефон, USB без кнопок (живёт несколько секунд).
* **Fastboot**: `adb reboot bootloader` или кнопки.
* **ADB**: включённый телефон с «Отладка по USB».

`mtkkit monitor` (или верхняя строка в GUI) показывает, в каком режиме
устройство сейчас.

**Windows**: для BROM/preloader нужен драйвер MediaTek VCOM (из SP Flash Tool)
или WinUSB через [Zadig](https://zadig.akeo.ie/); для fastboot — Google USB
Driver; для adb — [platform-tools](https://developer.android.com/tools/releases/platform-tools).

**Linux**:

```bash
sudo cp mtkkit/udev/99-mtkkit.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger
```

## Чего программа не делает

Не обходит FRP/аккаунт Google, пароль экрана, SIM-локи — и не пытается.

## Архитектура

```
mtkkit/
  gui.py         Tkinter-интерфейс (пошаговый мастер рута)
  cli.py         командная строка
  engine.py      оркестрация движка mtkclient (pip / PATH / engine/mtkclient)
  adb.py         обёртка adb
  fastboot.py    чистый Python-fastboot клиент
  rootflow.py    сценарии unlock / flash / root / monitor
  transport.py   USB/serial + handshake (для быстрого определения чипа)
  preloader.py   мини-драйвер идентификации BROM (fallback без движка)
  devices.py     таблица hwcode → SoC (89 чипов)
```

Вся работа с BROM/DA — в движке
[mtkclient](https://github.com/bkerler/mtkclient) (GPLv3, © B.Kerler).
Встроенный мини-драйвер используется только для быстрого определения чипа
без установки движка. Таблица чипов — по открытой базе mtkclient.

## Тесты

```bash
python -m unittest discover -s tests -v
```

## Частые проблемы

* **«движок mtkclient не установлен»** — запустите `python -m mtkkit setup`.
* **`no MediaTek boot device found`** — телефон выключен? другой кабель/порт?
  Проверьте драйвер (Windows) или udev-правила (Linux).
* **adb не видит телефон** — включите «Отладка по USB» и подтвердите RSA-ключ
  на экране телефона; установите platform-tools.
* **Зацикливание на логотипе после рута** — прошьйте стоковый boot обратно
  из `mtkkit-backup/`.
