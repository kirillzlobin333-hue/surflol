"""Tkinter GUI for mtkkit — beginner-friendly version.

Big tabs («Подключение», «Разблокировка», «Рут», «Прошивка и установка»),
one big green button per action and plain-Russian hints. All heavy work runs
in worker threads; the journal pane is fed through a queue.

The root wizard is fully automatic: it detects the phone in each mode by
itself and only asks the user for physical actions (plug the cable, tap in
Magisk).
"""

from __future__ import annotations

import logging
import queue
import threading
import traceback
import tkinter as tk
import webbrowser
from tkinter import END, filedialog, messagebox, simpledialog, ttk

from . import engine as engine_mod
from . import rootflow
from . import transport as T

log = logging.getLogger("mtkkit.gui")

MAGISK_URL = "https://github.com/topjohnwu/Magisk/releases/latest"

BIG = ("", 12, "bold")
NORM = ("", 10)
HINT = ("", 9)
TITLE = ("", 14, "bold")


class App:
    def __init__(self, root: "tk.Tk"):
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        root.title("mtkkit — разблокировка и рут для телефонов MediaTek")
        root.minsize(820, 640)
        root.protocol("WM_DELETE_WINDOW", root.destroy)

        self._build()
        self._poll_status()
        self._poll_log()
        self.log_line("Добро пожаловать! Начните со вкладки «1. Подключение».")

    # -- layout -------------------------------------------------------------

    def _build(self) -> None:
        top = ttk.Frame(self.root, padding=(10, 8))
        top.pack(fill="x")
        self.status_var = tk.StringVar(value="Проверяю подключение...")
        ttk.Label(top, textvariable=self.status_var, font=NORM).pack(side="left")
        ttk.Button(top, text="Обновить", command=self._poll_status).pack(side="right")

        workrow = ttk.Frame(self.root, padding=(10, 0))
        workrow.pack(fill="x")
        ttk.Label(workrow, text="Папка данных (бэкапы, загрузки):", font=HINT).pack(side="left")
        self.workdir_var = tk.StringVar(value=self._current_workdir())
        ttk.Label(workrow, textvariable=self.workdir_var, foreground="#0055aa", font=HINT).pack(side="left", padx=6)
        ttk.Button(workrow, text="Выбрать папку...", command=self.on_choose_workdir).pack(side="left")

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=10, pady=8)
        self._build_tab_connect()
        self._build_tab_unlock()
        self._build_tab_root()
        self._build_tab_flash()

        bottom = ttk.Frame(self.root, padding=(10, 4))
        bottom.pack(fill="both", expand=False)
        ttk.Label(bottom, text="Журнал (что делает программа):", font=NORM).pack(anchor="w")
        logframe = ttk.Frame(bottom)
        logframe.pack(fill="both", expand=True)
        self.log_widget = tk.Text(logframe, height=10, wrap="word",
                                  state="disabled", font=("Consolas", 9))
        scroll = ttk.Scrollbar(logframe, command=self.log_widget.yview)
        self.log_widget.configure(yscrollcommand=scroll.set)
        self.log_widget.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _tab(self, title: str) -> ttk.Frame:
        frame = ttk.Frame(self.nb, padding=16)
        self.nb.add(frame, text=title)
        return frame

    def _hint(self, parent, text: str) -> None:
        ttk.Label(parent, text=text, font=HINT, foreground="#444",
                  wraplength=740, justify="left").pack(anchor="w", pady=(6, 2))

    # -- tab 1: connection ----------------------------------------------------

    def _build_tab_connect(self) -> None:
        tab = self._tab("1. Подключение")
        ttk.Label(tab, text="Шаг 1. Подключите телефон к компьютеру", font=TITLE).pack(anchor="w")
        ttk.Label(tab, textvariable=self.status_var, font=BIG, foreground="#0055aa",
                  wraplength=740).pack(anchor="w", pady=6)
        self._hint(tab,
                   "Обычный способ: включите телефон и включите «Отладку по USB» "
                   "(Настройки → О телефоне → 7 раз нажмите «Номер сборки» → появится "
                   "меню «Для разработчиков» → «Отладка по USB»). Подключите кабель и "
                   "разрешите отладку на экране телефона.")
        self._hint(tab,
                   "Для разблокировки и рута чаще нужен режим BROM: выключите телефон, "
                   "зажмите и держите кнопку громкости (обычно «+») и подключите кабель. "
                   "Программа сама увидит телефон.")
        row = ttk.Frame(tab)
        row.pack(anchor="w", pady=10)
        ttk.Button(row, text="Что за телефон? (инфо)", command=self.on_info).pack(side="left", padx=4)
        ttk.Button(row, text="Перевести в fastboot", command=self.on_fastboot_mode).pack(side="left", padx=4)
        row2 = ttk.Frame(tab)
        row2.pack(anchor="w", pady=4)
        ttk.Button(row2, text="Перезагрузить телефон", command=lambda: self.on_reboot("")).pack(side="left", padx=4)
        ttk.Button(row2, text="Перезагрузка в bootloader", command=lambda: self.on_reboot("bootloader")).pack(side="left", padx=4)

    # -- tab 2: unlock --------------------------------------------------------

    def _build_tab_unlock(self) -> None:
        tab = self._tab("2. Разблокировка")
        ttk.Label(tab, text="Разблокировка загрузчика (bootloader)", font=TITLE).pack(anchor="w")
        self._hint(tab,
                   "Загрузчик (он же bootloader) — программа, которая запускает телефон. "
                   "Заводская блокировка не даёт ставить рут и свои прошивки. Разблокировка "
                   "снимает эту блокировку. ВАЖНО: при этом ВСЕ ДАННЫЕ с телефона стираются.")
        self._hint(tab,
                   "Слово «fastboot» — это просто служебный режим телефона, «разблокировать "
                   "fastboot» не нужно. Кнопки ниже и так делают всё правильно: разблокируют "
                   "именно загрузчик. Если производитель не разрешает разблокировку через "
                   "fastboot, используйте большую кнопку — она работает в обход, почти на всех "
                   "телефонах.")
        big = ttk.Button(tab, text="  РАЗБЛОКИРОВАТЬ ЗАГРУЗЧИК (рекомендуется)  ",
                         command=self.on_unlock_brom)
        big.pack(anchor="w", pady=12, ipady=8)
        self._hint(tab,
                   "Для этой кнопки: выключите телефон, зажмите громкость (обычно «+») и "
                   "подключите кабель — программа увидит его и сделает всё сама.")
        ttk.Button(tab, text="Разблокировать через fastboot",
                   command=self.on_unlock_fastboot).pack(anchor="w", pady=4)
        self._hint(tab, "Этот способ — если телефон уже в режиме fastboot (кнопка на вкладке «1»).")

    # -- tab 3: root ----------------------------------------------------------

    def _build_tab_root(self) -> None:
        tab = self._tab("3. Рут")
        ttk.Label(tab, text="Рут — полный доступ к телефону", font=TITLE).pack(anchor="w")
        self._hint(tab,
                   "Нажмите большую кнопку и просто следуйте подсказкам в журнале. "
                   "Программа сама найдёт телефон, сама всё скачает и прошьёт. "
                   "От вас нужно только: когда попросит — подключить кабель в нужном "
                   "режиме, и 3 раза нажать в приложении Magisk на экране телефона.")
        self._hint(tab,
                   "Мастер также разблокирует загрузчик — поэтому ВСЕ ДАННЫЕ БУДУТ СТЁРТЫ. "
                   "Это нормально и необходимо. Заряд телефона — желательно больше 50%.")
        big = ttk.Button(tab, text="  ►  РУТИРОВАТЬ ТЕЛЕФОН (всё сделает сама)  ",
                         command=self.on_oneclick_root)
        big.pack(anchor="w", pady=12, ipady=8)

        ttk.Separator(tab, orient="horizontal").pack(fill="x", pady=8)
        ttk.Label(tab, text="По шагам (если хотите контролировать каждый шаг):", font=NORM).pack(anchor="w")
        row = ttk.Frame(tab)
        row.pack(anchor="w", pady=6)
        ttk.Button(row, text="Шаг 1: дамп boot", command=self.on_root_dump).pack(side="left", padx=4)
        ttk.Button(row, text="Шаг 2: патч Magisk", command=self.on_root_patch).pack(side="left", padx=4)
        ttk.Button(row, text="Шаг 3: прошивка", command=self.on_root_flash).pack(side="left", padx=4)

    # -- tab 4: flash & install ----------------------------------------------

    def _build_tab_flash(self) -> None:
        tab = self._tab("4. Прошивка и установка")
        ttk.Label(tab, text="Прошивка и служебные кнопки", font=TITLE).pack(anchor="w")
        ttk.Button(tab, text="Прошить образ в раздел...", command=self.on_flash).pack(anchor="w", pady=6)
        ttk.Button(tab, text="Перезагрузка в recovery", command=lambda: self.on_reboot("recovery")).pack(anchor="w", pady=2)
        ttk.Separator(tab, orient="horizontal").pack(fill="x", pady=10)
        ttk.Label(tab, text="Установка и загрузки:", font=NORM).pack(anchor="w")
        row = ttk.Frame(tab)
        row.pack(anchor="w", pady=6)
        ttk.Button(row, text="Установить движок mtkclient", command=self.on_setup).pack(side="left", padx=4)
        ttk.Button(row, text="Скачать Magisk APK", command=self.on_download_magisk).pack(side="left", padx=4)
        row2 = ttk.Frame(tab)
        row2.pack(anchor="w", pady=2)
        ttk.Button(row2, text="Установить Magisk на телефон", command=self.on_install_magisk).pack(side="left", padx=4)
        self._hint(tab,
                   "Движок mtkclient и Magisk программа скачивает сама в папку данных. "
                   "Кнопка «Установить Magisk на телефон» ставит Magisk на подключённый "
                   "кабелем телефон через adb.")

    # -- logging ------------------------------------------------------------

    def log_line(self, msg: str) -> None:
        self.q.put(msg)

    def _poll_log(self) -> None:
        try:
            while True:
                msg = self.q.get_nowait()
                if isinstance(msg, str) and msg.startswith("__STATUS__"):
                    self._apply_status(msg[len("__STATUS__"):])
                    continue
                self.log_widget.configure(state="normal")
                self.log_widget.insert(END, msg + "\n")
                self.log_widget.see(END)
                self.log_widget.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(120, self._poll_log)

    # -- status -------------------------------------------------------------

    def _poll_status(self) -> None:
        def work():
            parts = []
            try:
                cands = T.scan()
                for c in cands:
                    parts.append(c.describe())
            except Exception as exc:
                parts.append(f"usb: {exc}")
            try:
                from .adb import try_adb

                adb = try_adb()
                if adb:
                    parts.append(f"[adb] {adb.state()}")
            except Exception:
                pass
            eng = engine_mod.find_engine()
            parts.append(f"движок: {eng.name if eng else 'нет'}")
            self.q.put("__STATUS__" + (" | ".join(parts) if parts else "ничего не подключено"))

        threading.Thread(target=work, daemon=True).start()
        self.root.after(3000, self._poll_status)

    def _apply_status(self, text: str) -> None:
        self.status_var.set(text)

    def _current_workdir(self) -> str:
        from . import config

        try:
            return config.workdir()
        except RuntimeError:
            return "(не задана)"

    def on_choose_workdir(self) -> None:
        from . import config

        initial = self._current_workdir()
        path = filedialog.askdirectory(
            title="Куда сохранять бэкапы и загрузки (лучше всего — диск D:)",
            initialdir=initial if initial != "(не задана)" else None,
        )
        if not path:
            return
        try:
            config.set_workdir(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror("mtkkit", f"Не удалось выбрать папку: {exc}")
            return
        self.workdir_var.set(self._current_workdir())
        self.log_line(f"Папка данных: {self._current_workdir()}")

    # -- worker helper ------------------------------------------------------

    def run_bg(self, title: str, fn) -> None:
        if self.busy:
            messagebox.showinfo("mtkkit", "Другая операция ещё выполняется — дождитесь конца.")
            return

        def work():
            self.busy = True
            self.q.put(f"——— {title} ———")
            try:
                fn()
            except Exception as exc:
                self.q.put(f"ОШИБКА: {exc}")
                log.debug("worker error:\n%s", traceback.format_exc())
            finally:
                self.busy = False
                self.q.put("——— готово ———")

        threading.Thread(target=work, daemon=True).start()

    # -- actions ------------------------------------------------------------

    def on_setup(self) -> None:
        self.run_bg("установка движка", lambda: engine_mod.setup())

    def on_info(self) -> None:
        def work():
            eng = engine_mod.find_engine()
            if eng is not None:
                self.q.put(f"через движок ({eng.name}): gettargetconfig")
                eng.get_target_config(on_line=self.q.put)
                return
            from .preloader import PreloaderError, open_session

            try:
                with open_session(timeout_s=15) as session:
                    self.q.put(session.identify().summary())
            except PreloaderError as exc:
                self.q.put(str(exc))

        self.run_bg("информация об устройстве", work)

    def on_fastboot_mode(self) -> None:
        def work():
            eng = engine_mod.find_engine()
            if eng is not None:
                self.q.put("payload --metamode FASTBOOT (телефон должен быть в BROM)")
                eng.payload_fastboot(on_line=self.q.put)
                return
            from .adb import try_adb

            adb = try_adb()
            if adb and adb.is_ready():
                adb.reboot("bootloader")
                self.q.put("adb reboot bootloader отправлен")
                return
            self.q.put("Нет движка mtkclient и adb — установите движок (вкладка «4»).")

        self.run_bg("переход в fastboot", work)

    def on_reboot(self, target: str) -> None:
        if not messagebox.askyesno("mtkkit", f"Перезагрузить телефон{(' → ' + target) if target else ''}?"):
            return

        def work():
            from .adb import try_adb

            adb = try_adb()
            if adb and adb.is_ready():
                adb.reboot(target)
                self.q.put("перезагрузка через adb")
                return
            from .fastboot import open_fastboot

            with open_fastboot() as fb:
                fb.reboot(target)
                self.q.put("перезагрузка через fastboot")

        self.run_bg("перезагрузка", work)

    def on_unlock_fastboot(self) -> None:
        if not messagebox.askyesno(
            "mtkkit",
            "ВНИМАНИЕ: разблокировка загрузчика СТИРАЕТ ВСЕ ДАННЫЕ с телефона.\n\n"
            "Это ваше устройство? Продолжить?",
        ):
            return

        def work():
            from .fastboot import open_fastboot

            with open_fastboot() as fb:
                rootflow.cmd_unlock(fb, assume_yes=True, on_line=self.q.put)

        self.run_bg("разблокировка загрузчика (fastboot)", work)

    def on_unlock_brom(self) -> None:
        if not messagebox.askyesno(
            "mtkkit",
            "ВНИМАНИЕ: разблокировка загрузчика СТИРАЕТ ВСЕ ДАННЫЕ\n"
            "(фото, приложения, аккаунты) — это необходимо и нормально.\n\n"
            "Выключите телефон, зажмите кнопку громкости и подключите кабель.\n"
            "Продолжить?",
        ):
            return

        def work():
            rootflow.cmd_unlock_brom(assume_yes=True, on_line=self.q.put)

        self.run_bg("разблокировка загрузчика", work)

    def on_flash(self) -> None:
        path = filedialog.askopenfilename(
            title="Выберите образ",
            filetypes=[("Образы", "*.img *.bin"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        part = simpledialog.askstring(
            "mtkkit", "Имя раздела (например: boot, recovery, vbmeta):", initialvalue="boot"
        )
        if not part:
            return
        if not messagebox.askyesno("mtkkit", f"Прошить {path}\nв раздел «{part}»?"):
            return

        def work():
            eng = engine_mod.find_engine()
            if eng is not None:
                self.q.put(f">> mtk w {part} {path}")
                eng.write_partition(part, path, on_line=self.q.put)
                return
            from .fastboot import open_fastboot

            with open_fastboot() as fb:
                rootflow.cmd_flash(fb, part, path, assume_yes=True, on_line=self.q.put)

        self.run_bg(f"прошивка {part}", work)

    # -- root wizard --------------------------------------------------------

    def on_oneclick_root(self) -> None:
        if not messagebox.askyesno(
            "mtkkit",
            "РУТ В ОДИН КЛИК\n\n"
            "Программа сама: разблокирует загрузчик и рутирует телефон.\n"
            "ВСЕ ДАННЫЕ С ТЕЛЕФОНА БУДУТ СТЁРТЫ.\n\n"
            "От вас понадобится только:\n"
            "• подключить кабель, когда программа попросит (2-3 раза);\n"
            "• 3 раза нажать в приложении Magisk на экране телефона.\n\n"
            "Заряд телефона желателен больше 50%. Начать?",
        ):
            return

        def work():
            rootflow.oneclick_root(on_line=self.q.put)

        self.run_bg("рут в один клик", work)

    def _last_dump(self) -> str:
        import glob
        import os

        from . import config

        try:
            base = config.workdir()
        except RuntimeError:
            return ""
        files = sorted(glob.glob(os.path.join(base, "boot-stock-*.img")))
        return files[-1] if files else ""

    def on_root_dump(self) -> None:
        if not messagebox.askyesno(
            "mtkkit",
            "Шаг 1: дамп стокового boot через BROM.\n"
            "Телефон должен быть ВЫКЛЮЧЕН и подключён по USB (зажата громкость).\n"
            "Продолжить?",
        ):
            return

        def work():
            path = rootflow.brom_dump_boot(on_line=self.q.put)
            self.q.put(f"ЗАПОМНИЛИ: {path} — понадобится на шаге 3.")

        self.run_bg("рут, шаг 1: дамп boot", work)

    def on_root_patch(self) -> None:
        boot = self._last_dump()
        if not boot:
            messagebox.showinfo("mtkkit", "Сначала выполните шаг 1 (дамп boot).")
            return
        if not messagebox.askyesno(
            "mtkkit",
            "Шаг 2: патч через Magisk.\n"
            "1) Включите телефон и разрешите adb.\n"
            "2) Magisk скачан программой в папку данных — установите его "
            "кнопкой «Установить Magisk на телефон» (вкладка «4»).\n"
            "3) Magisk → Установка → Выбрать и пропатчить файл → boot.img "
            "из /sdcard/Download.\n\n"
            "Когда начнёте патч — нажмите Да, программа сама дождётся "
            "и скачает magisk_patched-*.img.",
        ):
            return

        def work():
            patched = rootflow.adb_patch_phase(boot, on_line=self.q.put)
            self.q.put(f"ЗАПОМНИЛИ: {patched} — понадобится на шаге 3.")

        self.run_bg("рут, шаг 2: патч Magisk", work)

    def on_root_flash(self) -> None:
        import glob
        import os

        from . import config

        try:
            base = config.workdir()
        except RuntimeError:
            base = "mtkkit-backup"
        patched_files = sorted(glob.glob(os.path.join(base, "boot-magisk-patched-*.img")))
        patched = patched_files[-1] if patched_files else ""
        if not patched:
            patched = filedialog.askopenfilename(title="Пропатченный boot-образ")
        if not patched:
            return
        if not messagebox.askyesno(
            "mtkkit",
            "Шаг 3: прошивка пропатченного boot через BROM.\n"
            "Телефон должен быть снова ВЫКЛЮЧЕН и подключён в BROM.\n"
            f"Образ: {patched}\n\nПродолжить?",
        ):
            return

        def work():
            rootflow.brom_flash_patched(patched, on_line=self.q.put)

        self.run_bg("рут, шаг 3: прошивка", work)

    # -- magisk --------------------------------------------------------------

    def on_download_magisk(self) -> None:
        def work():
            from .downloader import DownloadError, download_magisk

            last = [-1]

            def progress(got, total):
                pct = int(got * 100 / total) if total else 0
                if pct != last[0] and pct % 10 == 0:
                    self.q.put(f"загрузка Magisk: {pct}%")
                    last[0] = pct

            try:
                path = download_magisk(progress=progress, force=True)
                self.q.put(f"Magisk APK скачан: {path}")
            except DownloadError as exc:
                self.q.put(f"ошибка загрузки: {exc}")
                self.q.put("открываю страницу Magisk в браузере как запасной вариант ...")
                webbrowser.open(MAGISK_URL)

        self.run_bg("загрузка Magisk", work)

    def on_install_magisk(self) -> None:
        if not messagebox.askyesno(
            "mtkkit",
            "Установить Magisk APK на телефон через adb?\n"
            "Телефон должен быть включён, с разрешённой отладкой по USB.",
        ):
            return

        def work():
            rootflow.adb_install_magisk(on_line=self.q.put)

        self.run_bg("установка Magisk", work)


def run_gui(verbose: bool = False) -> int:
    try:
        root = tk.Tk()
    except Exception as exc:
        print(f"не удалось запустить GUI: {exc}")
        print("на Linux установите tkinter: sudo apt install python3-tk")
        return 3

    App(root)

    if verbose:
        logging.basicConfig(level=logging.DEBUG)
    root.mainloop()
    return 0
