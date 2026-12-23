"""Tkinter GUI for mtkkit: one-window orchestrator over mtkclient, adb, fastboot.

Russian UI. Every heavy operation runs in a worker thread; the log pane is
fed through a queue so the window never freezes.
"""

from __future__ import annotations

import logging
import queue
import threading
import traceback
import webbrowser
import tkinter as tk
from tkinter import END, filedialog, messagebox, simpledialog, ttk

from . import engine as engine_mod
from . import rootflow
from . import transport as T

log = logging.getLogger("mtkkit.gui")

MAGISK_URL = "https://github.com/topjohnwu/Magisk/releases/latest"
PLATFORM_TOOLS_URL = "https://developer.android.com/tools/releases/platform-tools"


class App:
    def __init__(self, root: "tk.Tk"):
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        root.title("mtkkit — инструменты для MediaTek")
        root.minsize(760, 560)
        root.protocol("WM_DELETE_WINDOW", root.destroy)

        self._build()
        self._poll_status()
        self._poll_log()
        self.log_line("Добро пожаловать! Подключите телефон по USB.")
        self.log_line("Движок mtkclient: " + (engine_mod.find_engine().name
                                              if engine_mod.find_engine() else
                                              "не установлен → нажмите «Установить движок»"))

    # -- layout -------------------------------------------------------------

    def _build(self) -> None:
        top = ttk.Frame(self.root, padding=(10, 8))
        top.pack(fill="x")
        self.status_var = tk.StringVar(value="Проверяю подключение...")
        ttk.Label(top, textvariable=self.status_var, font=("", 11, "bold")).pack(side="left")
        ttk.Button(top, text="Обновить", command=self._poll_status).pack(side="right")

        grid = ttk.Frame(self.root, padding=(10, 4))
        grid.pack(fill="x")
        buttons = [
            ("Инфо об устройстве", self.on_info),
            ("Установить движок mtkclient", self.on_setup),
            ("Режим fastboot", self.on_fastboot_mode),
            ("Перезагрузка в систему", lambda: self.on_reboot("")),
            ("Перезагрузка в bootloader", lambda: self.on_reboot("bootloader")),
            ("Разблокировка (fastboot)", self.on_unlock_fastboot),
            ("Разблокировка (BROM)", self.on_unlock_brom),
            ("Прошить образ...", self.on_flash),
            ("Рут: шаг 1 — дамп boot", self.on_root_dump),
            ("Рут: шаг 2 — патч Magisk", self.on_root_patch),
            ("Рут: шаг 3 — прошивка", self.on_root_flash),
            ("Скачать Magisk APK", self.on_download_magisk),
            ("Установить Magisk на телефон", self.on_install_magisk),
        ]
        for i, (label, cmd) in enumerate(buttons):
            b = ttk.Button(grid, text=label, command=cmd)
            b.grid(row=i // 3, column=i % 3, sticky="ew", padx=4, pady=4)
            grid.columnconfigure(i % 3, weight=1)

        mid = ttk.Frame(self.root, padding=(10, 2))
        mid.pack(fill="x")
        ttk.Label(mid, text="Папка данных (бэкапы, загрузки):").pack(side="left")
        self.workdir_var = tk.StringVar(value=self._current_workdir())
        ttk.Label(mid, textvariable=self.workdir_var, foreground="#0055aa").pack(side="left", padx=6)
        ttk.Button(mid, text="Выбрать папку...", command=self.on_choose_workdir).pack(side="left")
        ttk.Label(mid, text="Журнал:", font=("", 10, "bold")).pack(side="right")

        body = ttk.Frame(self.root, padding=(10, 4))
        body.pack(fill="both", expand=True)
        self.log_widget = tk.Text(body, height=18, wrap="word",
                                state="disabled", font=("Consolas", 9))
        scroll = ttk.Scrollbar(body, command=self.log_widget.yview)
        self.log_widget.configure(yscrollcommand=scroll.set)
        self.log_widget.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        bottom = ttk.Frame(self.root, padding=(10, 6))
        bottom.pack(fill="x")
        ttk.Label(bottom, text="root-сценарий: шаг 1 (BROM) → шаг 2 (система + Magisk) "
                               "→ шаг 3 (BROM). Подробности — в README.",
                  foreground="#555").pack(side="left")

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
            self.q.put("Нет движка mtkclient и adb — установите движок (кнопка сверху).")

        self.run_bg("переход в fastboot", work)

    def on_reboot(self, target: str) -> None:
        if not messagebox.askyesno("mtkkit", f"Перезагрузить устройство{(' → ' + target) if target else ''}?"):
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

        self.run_bg("разблокировка (fastboot)", work)

    def on_unlock_brom(self) -> None:
        if not messagebox.askyesno(
            "mtkkit",
            "ВНИМАНИЕ: разблокировка через BROM СТИРАЕТ ВСЕ ДАННЫЕ\n"
            "(userdata, metadata, cache) и отключает verity.\n\n"
            "Телефон должен быть выключен и подключён в BROM.\n"
            "Продолжить?",
        ):
            return

        def work():
            rootflow.cmd_unlock_brom(assume_yes=True, on_line=self.q.put)

        self.run_bg("разблокировка (BROM)", work)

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
            "Телефон должен быть ВЫКЛЮЧЕН и подключён по USB (BROM).\n"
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
            "кнопкой «Установить Magisk на телефон».\n"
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
