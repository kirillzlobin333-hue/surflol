"""Tkinter GUI for mtkkit — красивый, beginner-friendly вариант.

Вкладки «для чайника»: 1. Подключение, 2. Разблокировка, 3. Рут,
4. Прошивка и установка, 5. Проверка телефона. Цвета, крупные кнопки,
тёмный журнал. Вся тяжёлая работа — в фоновых потоках.
"""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
import traceback
import tkinter as tk
import webbrowser
from tkinter import END, filedialog, messagebox, simpledialog, ttk

from . import __version__
from . import engine as engine_mod
from . import hints, phoneaudit, rootflow, selfdelete
from . import transport as T

log = logging.getLogger("mtkkit.gui")

MAGISK_URL = "https://github.com/topjohnwu/Magisk/releases/latest"

FONT = ("Segoe UI", 10)
FONT_HINT = ("Segoe UI", 9)
FONT_TITLE = ("Segoe UI", 15, "bold")
FONT_BIGBTN = ("Segoe UI", 11, "bold")

# modern light palette
BG = "#ffffff"          # clean white background
SOFT = "#e8eef7"        # soft blue-grey for buttons/troughs
DARK = "#14213d"        # deep navy for the header
ACCENT = "#3b82f6"      # modern blue
GREEN = "#22a06b"       # modern green
RED = "#e5484d"         # modern red
GREY = "#64748b"        # slate grey for hints


def _lerp_color(c1: str, c2: str, t: float) -> str:
    """Linear interpolation between two #rrggbb colors (для анимаций)."""
    c1 = c1.lstrip("#")
    c2 = c2.lstrip("#")
    r1, g1, b1 = int(c1[0:2], 16), int(c1[2:4], 16), int(c1[4:6], 16)
    r2, g2, b2 = int(c2[0:2], 16), int(c2[2:4], 16), int(c2[4:6], 16)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def _apply_style(root: "tk.Tk") -> ttk.Style:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure(".", background=BG, font=FONT)
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG)
    style.configure("Hint.TLabel", background=BG, foreground=GREY, font=FONT_HINT)
    style.configure("Title.TLabel", background=BG, foreground=DARK, font=FONT_TITLE)
    style.configure("Status.TLabel", background=BG, foreground=ACCENT, font=FONT_BIGBTN)
    style.configure("Header.TFrame", background=DARK)
    style.configure("Header.TLabel", background=DARK, foreground="white",
                    font=("Segoe UI", 12, "bold"))
    style.configure("HeaderSmall.TLabel", background=DARK, foreground="#c7d6e8",
                    font=FONT_HINT)
    style.configure("TNotebook", background=BG, borderwidth=0,
                    tabmargins=(10, 8, 10, 0))
    style.configure("TNotebook.Tab", padding=(16, 8), font=("Segoe UI", 10),
                    background=SOFT, foreground=GREY, borderwidth=0)
    style.map("TNotebook.Tab",
              background=[("selected", "#d6e4fa"), ("active", "#dee9fb")],
              foreground=[("selected", DARK)])
    style.configure("TButton", padding=(12, 7), font=FONT, background=SOFT,
                    borderwidth=0, relief="flat", focusthickness=0, focuscolor=SOFT)
    style.map("TButton", background=[("active", "#d3e0f0"), ("pressed", "#c8d8ec")])
    style.configure("Big.TButton", font=FONT_BIGBTN, padding=(16, 11),
                    background=SOFT, borderwidth=0, relief="flat")
    style.map("Big.TButton", background=[("active", "#d3e0f0"), ("pressed", "#c8d8ec")])
    style.configure("Green.TButton", font=("Segoe UI", 12, "bold"),
                    padding=(18, 12), background=GREEN, foreground="white",
                    borderwidth=0, relief="flat")
    style.map("Green.TButton",
              background=[("active", "#1a8255"), ("pressed", "#166a46")])
    style.configure("Red.TButton", font=("Segoe UI", 10, "bold"),
                    padding=(12, 8), background=RED, foreground="white",
                    borderwidth=0, relief="flat")
    style.map("Red.TButton",
              background=[("active", "#c62a2f"), ("pressed", "#a51f24")])
    style.configure("Treeview", background="white", fieldbackground="white",
                    rowheight=30, font=FONT, borderwidth=0)
    style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"),
                    background=SOFT, relief="flat")
    style.configure("TProgressbar", troughcolor=SOFT, background=ACCENT,
                    thickness=8)
    style.configure("TSeparator", background="#e2e8f0")
    root.configure(background=BG)
    return style


class App:
    def __init__(self, root: "tk.Tk"):
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        root.title(f"surflol {__version__} — разблокировка и рут для MediaTek")
        root.minsize(880, 660)
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        _apply_style(root)
        self._set_icon(root)
        self._logfile = self._open_logfile()
        self._toast = None
        self._restore_geometry()

        self._build()
        self._bind_hotkeys()
        self._poll_status()
        self._poll_log()
        self.log_line("Добро пожаловать! Начните со вкладки «1. Подключение». "
                      "F5 — найти телефон, Ctrl+1…Ctrl+5 — переключение вкладок.")
        self._check_update_quietly()
        self._remind_backup()
        self._fade_in()

    # -- modern behaviours: animations, toasts, geometry, hotkeys ----------

    def _bind_hotkeys(self) -> None:
        for i in range(5):
            self.root.bind(f"<Control-Key-{i + 1}>",
                           lambda e, idx=i: self.nb.select(idx))
        self.root.bind("<F5>", lambda e: self.on_info())

    def _restore_geometry(self) -> None:
        try:
            from . import config

            geo = config.get_option("geometry")
            if isinstance(geo, str) and "x" in geo:
                self.root.geometry(geo)
        except Exception:
            pass

    def _save_geometry(self) -> None:
        try:
            from . import config

            config.set_option("geometry", self.root.geometry())
        except Exception:
            pass

    def _fade_in(self) -> None:
        """Плавное появление окна."""
        try:
            self.root.attributes("-alpha", 0.0)
        except Exception:
            return

        def step(a: float = 0.0):
            a = min(1.0, a + 0.09)
            try:
                self.root.attributes("-alpha", a)
            except Exception:
                return
            if a < 1.0:
                self.root.after(14, step, a)

        self.root.after(40, step)

    def _on_close(self) -> None:
        """Плавное исчезновение окна + запоминание размера."""
        self._save_geometry()
        try:
            current = float(self.root.attributes("-alpha"))
        except Exception:
            self.root.destroy()
            return

        def fade(a: float):
            a = max(0.0, a - 0.14)
            try:
                self.root.attributes("-alpha", a)
            except Exception:
                self.root.destroy()
                return
            if a > 0.0:
                self.root.after(14, fade, a)
            else:
                self.root.destroy()

        fade(current)

    def show_toast(self, text: str, kind: str = "info") -> None:
        """Modern snackbar-уведомление: выезжает снизу справа и тает."""
        try:
            if self._toast is not None:
                try:
                    self._toast.destroy()
                except Exception:
                    pass
            t = tk.Toplevel(self.root)
            t.overrideredirect(True)
            try:
                t.attributes("-topmost", True)
            except Exception:
                pass
            palettes = {
                "info": ("#1e293b", "#ffffff", ACCENT),
                "ok": ("#11301f", "#d9ffec", GREEN),
                "err": ("#3a1215", "#ffd9db", RED),
            }
            bg, fg, bar = palettes.get(kind, palettes["info"])
            frame = tk.Frame(t, background=bg, padx=14, pady=10)
            frame.pack(fill="both", expand=True)
            tk.Frame(frame, background=bar, width=4).pack(side="left", fill="y",
                                                          padx=(0, 10))
            tk.Label(frame, text=text, background=bg, foreground=fg, font=FONT,
                     wraplength=340, justify="left").pack(side="left")
            t.update_idletasks()
            rx = self.root.winfo_rootx()
            ry = self.root.winfo_rooty()
            rw = self.root.winfo_width()
            rh = self.root.winfo_height()
            tw = t.winfo_width()
            th = t.winfo_height()
            x = rx + rw - tw - 24
            y_final = ry + rh - th - 56
            y_start = y_final + 18
            t.geometry(f"+{x}+{y_start}")
            self._toast = t
            try:
                t.attributes("-alpha", 0.0)
            except Exception:
                pass

            def fade(a: float = 1.0):
                if not t.winfo_exists():
                    return
                a = max(0.0, a - 0.12)
                try:
                    t.attributes("-alpha", a)
                except Exception:
                    t.destroy()
                    return
                if a > 0.0:
                    t.after(25, fade, a)
                else:
                    t.destroy()

            def appear(a: float = 0.0, y: int = y_start):
                if not t.winfo_exists():
                    return
                a = min(1.0, a + 0.16)
                y = max(y_final, y - 2)
                try:
                    t.attributes("-alpha", a)
                except Exception:
                    pass
                t.geometry(f"+{x}+{y}")
                if a < 1.0 or y > y_final:
                    t.after(15, appear, a, y)
                else:
                    t.after(2400, fade)

            appear()
        except Exception:
            pass

    def _remind_backup(self) -> None:
        """Один раз при запуске: мягко напомнить про бэкап, если его нет."""
        def work():
            try:
                from . import config

                base = config.workdir()
                if not rootflow.list_backups(base):
                    self.q.put("💡 Совет: у вас пока нет бэкапа разделов телефона. "
                               "Сделайте его перед любыми экспериментами — вкладка "
                               "«4», кнопка «Бэкап разделов телефона». Это страховка.")
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _check_update_quietly(self) -> None:
        """Once at startup: quietly ask GitHub if a newer version exists."""
        def work():
            from . import updater

            try:
                info = updater.check_for_update()
            except Exception:
                return
            if info.get("available"):
                self.q.put(f"Доступна новая версия программы: {info['remote']} "
                           f"(у вас {info['local']}). Нажмите «⟳ Обновить программу» "
                           f"вверху окна.")
                self.q.put("__UPDATEAVAIL__")

        threading.Thread(target=work, daemon=True).start()

    # -- icon & logfile -------------------------------------------------------

    def _logo_path(self) -> str:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "assets", "logo.png")

    def _set_icon(self, root: "tk.Tk") -> None:
        try:
            img = tk.PhotoImage(file=self._logo_path())
            root.iconphoto(True, img)
            self._icon = img  # keep a reference
        except Exception:
            pass

    def _open_logfile(self):
        try:
            from . import config

            path = os.path.join(config.workdir(), "surflol.log")
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(f"\n=== surflol {__version__} session started ===\n")
            return path
        except Exception:
            return None

    # -- layout -------------------------------------------------------------

    def _build(self) -> None:
        header = ttk.Frame(self.root, style="Header.TFrame", padding=(16, 10))
        header.pack(fill="x")
        try:
            logo = tk.PhotoImage(file=self._logo_path())
            factor = max(1, logo.width() // 64)
            self._header_logo = logo.subsample(factor, factor)
            ttk.Label(header, image=self._header_logo,
                      style="Header.TLabel").pack(side="left", padx=(0, 12))
        except Exception:
            pass
        ttk.Label(header, text="surflol — разблокировка и рут для телефонов MediaTek",
                  style="Header.TLabel").pack(side="left")
        ttk.Label(header, text=f"версия {__version__}",
                  style="HeaderSmall.TLabel").pack(side="right", padx=(0, 12))
        self.update_btn = ttk.Button(header, text="⟳ Обновить программу",
                                     command=self.on_update)
        self.update_btn.pack(side="right", padx=(0, 8))
        ttk.Button(header, text="О программе", command=self.on_about).pack(side="right")
        ttk.Button(header, text="🧭 Что делать?",
                   command=self.on_guide).pack(side="right", padx=(0, 8))

        # тонкая градиентная линия под шапкой - современный акцент
        grad = tk.Canvas(self.root, height=3, highlightthickness=0, bd=0)
        grad.pack(fill="x")

        def _paint_gradient(event=None, c=grad):
            c.delete("all")
            w = c.winfo_width() or 1
            steps = 120
            for i in range(steps):
                col = _lerp_color(ACCENT, "#22d3ee", i / steps)
                x0 = int(w * i / steps)
                x1 = int(w * (i + 1) / steps) + 1
                c.create_rectangle(x0, 0, x1, 3, fill=col, outline="")

        grad.bind("<Configure>", _paint_gradient)

        statusbar = ttk.Frame(self.root, padding=(16, 8))
        statusbar.pack(fill="x")
        # пульсирующая точка состояния подключения
        self._dot_canvas = tk.Canvas(statusbar, width=16, height=16,
                                     highlightthickness=0, background=BG)
        self._dot = self._dot_canvas.create_oval(2, 2, 14, 14,
                                                 fill="#b6c2d2", outline="")
        self._dot_canvas.pack(side="left", padx=(0, 8))
        self._dot_on = False
        self._dot_phase = 0.0
        self._pulse_dot()
        self.status_var = tk.StringVar(value="Проверяю подключение...")
        self.status_label = ttk.Label(statusbar, textvariable=self.status_var,
                                      style="Status.TLabel", wraplength=700)
        self.status_label.pack(side="left")
        ttk.Button(statusbar, text="⟳ Обновить", command=self._poll_status).pack(side="right")

        workrow = ttk.Frame(self.root, padding=(16, 0))
        workrow.pack(fill="x")
        ttk.Label(workrow, text="Папка данных (бэкапы, загрузки):", style="Hint.TLabel").pack(side="left")
        self.workdir_var = tk.StringVar(value=self._current_workdir())
        ttk.Label(workrow, textvariable=self.workdir_var, foreground=ACCENT,
                  font=FONT_HINT).pack(side="left", padx=6)
        ttk.Button(workrow, text="Выбрать папку...", command=self.on_choose_workdir).pack(side="left")
        ttk.Button(workrow, text="📂 Открыть папку данных",
                   command=self.on_open_workdir).pack(side="left", padx=(6, 0))

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=12, pady=8)
        self._build_tab_connect()
        self._build_tab_unlock()
        self._build_tab_root()
        self._build_tab_flash()
        self._build_tab_audit()

        bottom = ttk.Frame(self.root, padding=(16, 4))
        bottom.pack(fill="both")
        jhead = ttk.Frame(bottom)
        jhead.pack(fill="x")
        ttk.Label(jhead, text="Журнал (что делает программа):", font=FONT).pack(side="left")
        self.progress = ttk.Progressbar(jhead, mode="indeterminate", length=160)
        self.progress.pack(side="left", padx=10)
        ttk.Button(jhead, text="⧉ Копировать журнал", command=self.on_copy_log).pack(side="right")
        ttk.Button(jhead, text="Открыть файл журнала",
                   command=self.on_open_logfile).pack(side="right", padx=(0, 8))
        ttk.Button(jhead, text="Очистить",
                   command=self.on_clear_log).pack(side="right", padx=(0, 8))
        logframe = ttk.Frame(bottom)
        logframe.pack(fill="both", expand=False)
        self.log_widget = tk.Text(logframe, height=9, wrap="word", state="disabled",
                                  background="#0f1722", foreground="#d5e3f5",
                                  insertbackground="white", font=("Consolas", 9),
                                  relief="flat", padx=8, pady=6)
        scroll = ttk.Scrollbar(logframe, command=self.log_widget.yview)
        self.log_widget.configure(yscrollcommand=scroll.set)
        self.log_widget.tag_configure("err", foreground="#ff8a80")
        self.log_widget.tag_configure("step", foreground="#82b1ff")
        self.log_widget.tag_configure("ok", foreground="#a5d6a7")
        self.log_widget.tag_configure("plain", foreground="#d5e3f5")
        self.log_widget.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        # нижняя строка состояния - как в современных программах
        foot = ttk.Frame(self.root, padding=(16, 2))
        foot.pack(fill="x")
        self.foot_var = tk.StringVar(value="Готов к работе")
        ttk.Label(foot, textvariable=self.foot_var,
                  style="Hint.TLabel").pack(side="left")
        ttk.Label(foot,
                  text=f"surflol v{__version__}  •  F5 — найти телефон  •  "
                       f"Ctrl+1…5 — вкладки",
                  style="Hint.TLabel").pack(side="right")

    def _tab(self, title: str) -> ttk.Frame:
        frame = ttk.Frame(self.nb, padding=18)
        self.nb.add(frame, text=title)
        return frame

    def _hint(self, parent, text: str) -> None:
        ttk.Label(parent, text=text, style="Hint.TLabel",
                  wraplength=780, justify="left").pack(anchor="w", pady=(6, 2))

    # -- tab 1: connection ----------------------------------------------------

    def _build_tab_connect(self) -> None:
        tab = self._tab(" 🔌 1. Подключение ")
        ttk.Label(tab, text="Шаг 1. Подключите телефон к компьютеру",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(tab, textvariable=self.status_var, style="Status.TLabel",
                  wraplength=780).pack(anchor="w", pady=8)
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
        row.pack(anchor="w", pady=12)
        ttk.Button(row, text="Что за телефон? (инфо)", command=self.on_info).pack(side="left", padx=4)
        ttk.Button(row, text="Перевести в fastboot", command=self.on_fastboot_mode).pack(side="left", padx=4)
        row4 = ttk.Frame(tab)
        row4.pack(anchor="w", pady=4)
        ttk.Button(row4, text="📋 Паспорт телефона",
                   style="Big.TButton", command=self.on_passport).pack(side="left", padx=4)
        ttk.Button(row4, text="Подойдёт ли мой телефон?",
                   command=self.on_compat_check).pack(side="left", padx=4)
        row2 = ttk.Frame(tab)
        row2.pack(anchor="w", pady=4)
        ttk.Button(row2, text="Перезагрузить телефон", command=lambda: self.on_reboot("")).pack(side="left", padx=4)
        ttk.Button(row2, text="Перезагрузка в bootloader",
                   command=lambda: self.on_reboot("bootloader")).pack(side="left", padx=4)
        row3 = ttk.Frame(tab)
        row3.pack(anchor="w", pady=4)
        ttk.Button(row3, text="✨ Войти в BROM без кнопок",
                   style="Big.TButton", command=self.on_enter_brom).pack(side="left", padx=4)
        self._hint(tab,
                   "✨ Лайфхак: если телефон включён и отладка по USB работает, многие "
                   "телефоны MediaTek умеют переходить в BROM по обычной команде — "
                   "нажмите кнопку выше, зажимать ничего не нужно. Если модель так "
                   "не умеет, программа честно скажет об этом в журнале — тогда "
                   "используйте кнопки, как написано выше.")

    # -- tab 2: unlock --------------------------------------------------------

    def _build_tab_unlock(self) -> None:
        tab = self._tab(" 🔓 2. Разблокировка ")
        ttk.Label(tab, text="Разблокировка загрузчика (bootloader)",
                  style="Title.TLabel").pack(anchor="w")
        self._hint(tab,
                   "Программа всё делает сама: определяет процессор телефона и сама "
                   "подбирает известную уязвимость именно под него, чтобы обойти "
                   "защиту производителя (поэтому официальный код разблокировки и не "
                   "нужен). Строки в журнале про «уязвимость» и «обход защиты» — это "
                   "нормальная часть работы, пугаться не нужно.")
        self._hint(tab,
                   "Загрузчик (он же bootloader) — программа, которая запускает телефон. "
                   "Заводская блокировка не даёт ставить рут и свои прошивки. Разблокировка "
                   "снимает эту блокировку. ВАЖНО: при этом ВСЕ ДАННЫЕ с телефона стираются.")
        self._hint(tab,
                   "Слово «fastboot» — это просто служебный режим телефона, «разблокировать "
                   "fastboot» не нужно. Если производитель не разрешает разблокировку через "
                   "fastboot, используйте большую кнопку — она работает почти на всех телефонах.")
        ttk.Button(tab, text="  РАЗБЛОКИРОВАТЬ ЗАГРУЗЧИК  ",
                   style="Green.TButton", command=self.on_unlock_brom).pack(anchor="w", pady=14)
        self._hint(tab,
                   "Для этой кнопки: выключите телефон, зажмите громкость (обычно «+») и "
                   "подключите кабель — программа увидит его и сделает всё сама.")
        ttk.Button(tab, text="Разблокировать через fastboot",
                   command=self.on_unlock_fastboot).pack(anchor="w", pady=6)

    # -- tab 3: root ----------------------------------------------------------

    def _build_tab_root(self) -> None:
        tab = self._tab(" 👑 3. Рут ")
        ttk.Label(tab, text="Рут — полный доступ к телефону", style="Title.TLabel").pack(anchor="w")
        self._hint(tab,
                   "Нажмите большую кнопку и просто следуйте подсказкам в журнале. "
                   "Программа сама найдёт телефон, сама всё скачает, сама пропатчит "
                   "образ (официальными средствами Magisk, через кабель — на телефоне "
                   "нажимать ничего не нужно) и сама прошьёт. От вас нужно только: "
                   "когда попросит — подключить кабель в нужном режиме (2-3 раза).")
        self._hint(tab,
                   "Мастер также разблокирует загрузчик — поэтому ВСЕ ДАННЫЕ БУДУТ СТЁРТЫ. "
                   "Это нормально и необходимо. Заряд телефона — желательно больше 50%.")
        self._hint(tab,
                   "Заранее включите на телефоне отладку по USB: Настройки → О телефоне → "
                   "7 раз нажмите на «Номер сборки» → появится меню «Для разработчиков» → "
                   "включите «Отладка по USB». Она понадобится для патча Magisk. "
                   "А вот для входа в BROM отладка НЕ нужна — телефон просто "
                   "полностью выключается (программа сама скажет, когда).")
        ttk.Button(tab, text="  ►  РУТИРОВАТЬ ТЕЛЕФОН (всё сделает сама)  ",
                   style="Green.TButton", command=self.on_oneclick_root).pack(anchor="w", pady=14)

        ttk.Separator(tab, orient="horizontal").pack(fill="x", pady=10)
        ttk.Label(tab, text="По шагам (если хотите контролировать каждый шаг):",
                  font=FONT).pack(anchor="w")
        row = ttk.Frame(tab)
        row.pack(anchor="w", pady=8)
        ttk.Button(row, text="Шаг 1: дамп boot", command=self.on_root_dump).pack(side="left", padx=4)
        ttk.Button(row, text="Шаг 2: патч Magisk", command=self.on_root_patch).pack(side="left", padx=4)
        ttk.Button(row, text="Шаг 3: прошивка", command=self.on_root_flash).pack(side="left", padx=4)

    # -- tab 4: flash & install ----------------------------------------------

    def _build_tab_flash(self) -> None:
        tab = self._tab(" ⚡ 4. Прошивка и установка ")
        ttk.Label(tab, text="Прошивка и служебные кнопки", style="Title.TLabel").pack(anchor="w")
        ttk.Button(tab, text="Прошить образ в раздел...", command=self.on_flash).pack(anchor="w", pady=6)
        ttk.Button(tab, text="Перезагрузка в recovery",
                   command=lambda: self.on_reboot("recovery")).pack(anchor="w", pady=2)
        ttk.Separator(tab, orient="horizontal").pack(fill="x", pady=12)
        ttk.Label(tab, text="Установка и загрузки:", font=FONT).pack(anchor="w")
        row = ttk.Frame(tab)
        row.pack(anchor="w", pady=8)
        ttk.Button(row, text="Установить движок mtkclient", command=self.on_setup).pack(side="left", padx=4)
        ttk.Button(row, text="Ярлык на рабочем столе",
                   command=self.on_create_shortcut).pack(side="left", padx=4)
        ttk.Button(row, text="Скачать Magisk APK", command=self.on_download_magisk).pack(side="left", padx=4)
        row2 = ttk.Frame(tab)
        row2.pack(anchor="w", pady=2)
        ttk.Button(row2, text="Установить Magisk на телефон",
                   command=self.on_install_magisk).pack(side="left", padx=4)
        ttk.Separator(tab, orient="horizontal").pack(fill="x", pady=12)
        ttk.Label(tab, text="Кастомная прошивка (после разблокировки загрузчика):",
                  font=FONT).pack(anchor="w")
        crow = ttk.Frame(tab)
        crow.pack(anchor="w", pady=8)
        ttk.Button(crow, text="1️⃣ Прошить TWRP (рекавери)",
                   command=self.on_flash_twrp).pack(side="left", padx=4)
        ttk.Button(crow, text="2️⃣ Установить прошивку из zip",
                   style="Big.TButton",
                   command=self.on_flash_custom_zip).pack(side="left", padx=4)
        ttk.Button(crow, text="📦 Установить GSI (.img)",
                   style="Big.TButton",
                   command=self.on_flash_gsi).pack(side="left", padx=4)
        self._hint(tab,
                   "Кастомная прошивка ставится через кастомное рекавери (TWRP), и оно "
                   "должно существовать именно для вашей модели (для Honor 8S выбор, "
                   "увы, небольшой). Программа сделает всё сама: прошьёт рекавери и "
                   "отправит прошивку. В самом TWRP нужно будет один раз нажать "
                   "«Advanced → ADB Sideload».")
        self._hint(tab,
                   "Есть GSI (универсальная прошивка — один .img-файл)? Тогда TWRP "
                   "вообще не нужен: кнопка «📦 Установить GSI» прошьтёт её прямо в "
                   "system через fastboot. Для Honor 8S (Android 9) нужен образ arm64 "
                   "БЕЗ пометки AB в названии — например, arm64_bvN или arm64_bgN.")

        ttk.Separator(tab, orient="horizontal").pack(fill="x", pady=12)
        ttk.Label(tab, text="Бэкап и откат (страховка):", font=FONT).pack(anchor="w")
        ttk.Button(tab, text="🗄 Мои бэкапы (список)",
                   command=self.on_show_backups).pack(anchor="w", pady=(6, 0))
        row3 = ttk.Frame(tab)
        row3.pack(anchor="w", pady=8)
        ttk.Button(row3, text="Бэкап разделов телефона", command=self.on_backup).pack(side="left", padx=4)
        ttk.Button(row3, text="Вернуть стоковый boot (откат)",
                   command=self.on_restore).pack(side="left", padx=4)
        self._hint(tab,
                   "Бэкап сохраняет заводские boot/init_boot/vbmeta в папку данных. "
                   "«Откат» возвращает их на телефон — выручает, если после рута "
                   "что-то пошло не так. Обе кнопки требуют телефон в режиме BROM.")
        ttk.Separator(tab, orient="horizontal").pack(fill="x", pady=12)
        ttk.Label(tab, text="Если программа больше не нужна:", font=FONT).pack(anchor="w")
        ttk.Button(tab, text="  Удалить программу с компьютера  ",
                   style="Red.TButton", command=self.on_uninstall).pack(anchor="w", pady=8)
        self._hint(tab,
                   "Удаляется только папка программы. Папка данных с бэкапами "
                   "(например D:\\mtkkit) останется нетронутой.")

    # -- tab 5: phone security audit -------------------------------------------

    def _build_tab_audit(self) -> None:
        tab = self._tab(" 🔍 5. Проверка телефона ")
        ttk.Label(tab, text="Поиск дыр в системе телефона (Android)",
                  style="Title.TLabel").pack(anchor="w")
        self._hint(tab,
                   "Подключите телефон кабелем с включённой отладкой по USB (вкладка «1») "
                   "и нажмите кнопку. Программа проверит обновления безопасности, защиту "
                   "системы, шифрование, блокировку экрана и открытые доступы — и покажет "
                   "простым языком, что исправить. Телефон только проверяется, ничего в нём "
                   "не меняется.")
        arow = ttk.Frame(tab)
        arow.pack(anchor="w", pady=12)
        ttk.Button(arow, text="  ПРОВЕРИТЬ ТЕЛЕФОН НА ДЫРЫ  ",
                   style="Green.TButton", command=self.on_phone_audit).pack(side="left")
        ttk.Button(arow, text="Сохранить отчёт в файл",
                   command=self.on_save_audit).pack(side="left", padx=10)
        self.audit_summary = tk.StringVar(value="Проверка ещё не запускалась.")
        ttk.Label(tab, textvariable=self.audit_summary, style="Status.TLabel",
                  wraplength=780).pack(anchor="w", pady=(0, 8))

        cols = ("status", "name", "detail", "advice")
        self.audit_tree = ttk.Treeview(tab, columns=cols, show="headings", height=10)
        self.audit_tree.heading("status", text="")
        self.audit_tree.heading("name", text="Что проверено")
        self.audit_tree.heading("detail", text="Результат")
        self.audit_tree.heading("advice", text="Что делать")
        self.audit_tree.column("status", width=50, anchor="center")
        self.audit_tree.column("name", width=190)
        self.audit_tree.column("detail", width=250)
        self.audit_tree.column("advice", width=290, stretch=True)
        self.audit_tree.tag_configure("ok", foreground=GREEN)
        self.audit_tree.tag_configure("warn", foreground="#b26a00")
        self.audit_tree.tag_configure("fail", foreground=RED)
        self.audit_tree.tag_configure("info", foreground=GREY)
        self.audit_tree.pack(fill="both", expand=True)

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
                if isinstance(msg, tuple) and msg and msg[0] == "__TOAST__":
                    self.show_toast(msg[1], msg[2])
                    continue
                if isinstance(msg, tuple) and msg and msg[0] == "__AUDIT__":
                    self._show_audit_results(msg[1])
                    continue
                if isinstance(msg, str) and msg == "__UPDATEAVAIL__":
                    self.update_btn.configure(text="⟳ Обновить (новая версия!)")
                    self.show_toast("Доступна новая версия программы!", "info")
                    continue
                if isinstance(msg, str) and msg.startswith("__BUSY__"):
                    if msg.endswith("1"):
                        self.progress.start(12)
                    else:
                        self.progress.stop()
                    continue
                # the ORIGINAL text always goes to the log file
                if self._logfile:
                    try:
                        from datetime import datetime

                        with open(self._logfile, "a", encoding="utf-8") as fh:
                            fh.write(f"{datetime.now():%H:%M:%S} {msg}\n")
                    except OSError:
                        pass
                # known English engine messages are shown in Russian
                ru = hints.translate(msg)
                shown = ru if ru is not None else msg
                self.log_widget.configure(state="normal")
                low = shown.lower()
                if low.startswith("ошибка") or "error" in low[:20]:
                    tag = "err"
                elif shown.startswith("———") or shown.startswith("📖"):
                    tag = "step"
                elif any(k in low for k in ("готово", "сохранено", "установлен",
                                            "скачан", "✓")):
                    tag = "ok"
                else:
                    tag = "plain"
                self.log_widget.insert(END, shown + "\n", (tag,))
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

    def _pulse_dot(self) -> None:
        """Плавная пульсация точки: зелёная - телефон на связи."""
        import math

        self._dot_phase += 0.28
        if self._dot_on:
            k = (math.sin(self._dot_phase) + 1) / 2
            color = _lerp_color(GREEN, "#8ce8c0", k)
        else:
            color = "#b6c2d2"
        try:
            self._dot_canvas.itemconfigure(self._dot, fill=color)
        except Exception:
            return
        self.root.after(70, self._pulse_dot)

    def _apply_status(self, text: str) -> None:
        self.status_var.set(text)
        connected = "ничего не подключено" not in text
        self._dot_on = connected
        try:
            self.status_label.configure(foreground=(GREEN if connected else GREY))
        except Exception:
            pass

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
            messagebox.showerror("surflol", f"Не удалось выбрать папку: {exc}")
            return
        self.workdir_var.set(self._current_workdir())
        self.log_line(f"Папка данных: {self._current_workdir()}")

    def _open_path(self, path: str) -> None:
        """Open a file/folder in the system file manager (best effort)."""
        import subprocess
        import sys

        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:
            messagebox.showerror("surflol", f"Не удалось открыть: {exc}")

    def on_open_workdir(self) -> None:
        from . import config

        try:
            path = config.workdir()
            os.makedirs(path, exist_ok=True)
        except (OSError, RuntimeError) as exc:
            messagebox.showerror("surflol", f"Папка данных не задана: {exc}")
            return
        self.log_line(f"Открываю папку данных: {path}")
        self._open_path(path)

    def on_open_logfile(self) -> None:
        if self._logfile and os.path.exists(self._logfile):
            self._open_path(self._logfile)
        else:
            messagebox.showinfo("surflol", "Файл журнала ещё не создан.")

    # -- worker helper ------------------------------------------------------

    def run_bg(self, title: str, fn) -> None:
        if self.busy:
            messagebox.showinfo("surflol", "Другая операция ещё выполняется — дождитесь конца.")
            return

        def work():
            self.busy = True
            self.q.put("__BUSY__1")
            self.q.put(f"——— {title} ———")
            try:
                fn()
            except Exception as exc:
                self.q.put(f"ОШИБКА: {exc}")
                log.debug("worker error:\n%s", traceback.format_exc())
            finally:
                self.busy = False
                self.q.put("__BUSY__0")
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

    def on_guide(self) -> None:
        """Путеводитель: пошаговый план для новичка с переходом на вкладки."""
        win = tk.Toplevel(self.root)
        win.title("Что делать по шагам — surflol")
        win.configure(background=BG)
        win.resizable(False, False)
        ttk.Label(win, text="🧭 План действий для новичка", font=FONT_TITLE,
                  background=BG, foreground=DARK).pack(anchor="w", padx=20,
                                                       pady=(16, 10))
        steps = [
            ("1", "Подключите телефон",
             "Включите отладку по USB и подключите кабель — вкладка «1».", 0),
            ("2", "Убедитесь, что телефон подходит",
             "Кнопки «📋 Паспорт телефона» и «Подойдёт ли мой телефон?».", 0),
            ("3", "Сделайте бэкап",
             "Вкладка «4» — «Бэкап разделов телефона». Это ваша страховка.", 3),
            ("4", "Разблокируйте загрузчик",
             "Вкладка «2» — большая зелёная кнопка. Внимание: данные сотрутся!", 1),
            ("5", "Получите рут",
             "Вкладка «3» — «РУТИРОВАТЬ ТЕЛЕФОН». Программа всё сделает сама.", 2),
            ("6", "Проверьте безопасность",
             "Вкладка «5» — «Проверить телефон на дыры».", 4),
        ]
        for num, title, hint, tab_idx in steps:
            rowf = ttk.Frame(win, padding=(20, 4))
            rowf.pack(fill="x")
            ttk.Label(rowf, text=num, font=("Segoe UI", 16, "bold"),
                      background=BG, foreground=ACCENT, width=2).pack(side="left")
            mid = ttk.Frame(rowf)
            mid.pack(side="left", fill="x", expand=True, padx=8)
            ttk.Label(mid, text=title, font=("Segoe UI", 10, "bold"),
                      background=BG).pack(anchor="w")
            ttk.Label(mid, text=hint, style="Hint.TLabel",
                      wraplength=420).pack(anchor="w")
            ttk.Button(rowf, text="Перейти →",
                       command=lambda i=tab_idx: (self.nb.select(i),
                                                  win.destroy())).pack(side="left")
        ttk.Button(win, text="Понятно, закрыть", command=win.destroy).pack(pady=12)
        win.transient(self.root)

    def on_show_backups(self) -> None:
        from datetime import datetime

        from . import config

        try:
            base = config.workdir()
        except RuntimeError as exc:
            messagebox.showerror("surflol", f"Папка данных не задана: {exc}")
            return
        items = rootflow.list_backups(base)
        win = tk.Toplevel(self.root)
        win.title("Мои бэкапы — surflol")
        win.configure(background=BG)
        win.resizable(False, False)
        ttk.Label(win, text="🗄 Мои бэкапы", font=FONT_TITLE, background=BG,
                  foreground=DARK).pack(anchor="w", padx=18, pady=(14, 8))
        if not items:
            ttk.Label(win, justify="left", background=BG, font=FONT,
                      foreground=RED,
                      text="Бэкапов пока нет.\n\nСделайте бэкап кнопкой «Бэкап разделов "
                           "телефона» —\nэто ваша страховка на все случаи.").pack(
                anchor="w", padx=18, pady=6)
        else:
            cols = ("file", "size", "date")
            tree = ttk.Treeview(win, columns=cols, show="headings", height=8)
            tree.heading("file", text="Файл")
            tree.heading("size", text="Размер")
            tree.heading("date", text="Дата")
            tree.column("file", width=330)
            tree.column("size", width=90, anchor="e")
            tree.column("date", width=140)
            for name, size, mtime in items:
                tree.insert("", END, values=(
                    name, f"{size / 1024 / 1024:.1f} МБ",
                    datetime.fromtimestamp(mtime).strftime("%d.%m.%Y %H:%M")))
            tree.pack(fill="both", padx=18, pady=4)
        try:
            total = rootflow.folder_size(base) / 1024 / 1024
            info = f"Папка данных: {base} — занимает {total:.1f} МБ"
        except Exception:
            info = f"Папка данных: {base}"
        ttk.Label(win, text=info, style="Hint.TLabel",
                  wraplength=560).pack(anchor="w", padx=18, pady=(4, 2))
        btns = ttk.Frame(win, padding=(18, 10))
        btns.pack(fill="x")
        ttk.Button(btns, text="📂 Открыть папку",
                   command=lambda: self._open_path(base)).pack(side="left")
        ttk.Button(btns, text="Закрыть", command=win.destroy).pack(side="right")
        win.transient(self.root)

    def on_whatsnew(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("Что нового — surflol")
        win.configure(background=BG)
        win.geometry("640x440")
        ttk.Label(win, text="Что нового в surflol", font=FONT_TITLE,
                  background=BG, foreground=DARK).pack(anchor="w", padx=16,
                                                       pady=(12, 6))
        text = tk.Text(win, wrap="word", font=FONT, background="white",
                       relief="flat", padx=10, pady=8)
        text.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        try:
            path = os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "CHANGELOG.md")
            with open(path, encoding="utf-8") as fh:
                content = fh.read()
        except OSError:
            content = "Файл что-нового не найден."
        text.insert("1.0", content)
        text.configure(state="disabled")
        ttk.Button(win, text="Закрыть", command=win.destroy).pack(pady=(0, 12))
        win.transient(self.root)

    def on_report_issue(self) -> None:
        webbrowser.open(
            "https://github.com/kirillzlobin333-hue/surflol/issues/new")

    def on_copy_link(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(
            "https://github.com/kirillzlobin333-hue/surflol")
        self.show_toast("Ссылка на surflol скопирована ✓", "ok")

    def on_passport(self) -> None:
        def work():
            from .adb import try_adb

            adb = try_adb()
            if adb is None or not adb.is_ready():
                self.q.put("Телефон не найден через отладку USB (adb). Включите "
                           "отладку по USB и подключите телефон (вкладка «1»).")
                return
            from . import phoneinfo

            rows = phoneinfo.device_passport(adb, progress=self.q.put)
            self.q.put(("__PASSPORT__", rows))

        self.run_bg("паспорт телефона", work)

    def _show_passport(self, rows) -> None:
        win = tk.Toplevel(self.root)
        win.title("Паспорт телефона — surflol")
        win.configure(background=BG)
        win.resizable(False, False)
        ttk.Label(win, text="📋 Паспорт телефона", font=FONT_TITLE,
                  background=BG, foreground=DARK).pack(anchor="w", padx=18,
                                                       pady=(14, 8))
        table = ttk.Frame(win, padding=(18, 4))
        table.pack(fill="both")
        for name, value in rows:
            r = ttk.Frame(table)
            r.pack(fill="x", pady=2)
            ttk.Label(r, text=name + ":", width=20, anchor="w",
                      background=BG, foreground=GREY,
                      font=FONT).pack(side="left")
            ttk.Label(r, text=value, anchor="w", background=BG,
                      font=("Segoe UI", 10, "bold")).pack(side="left")
        btns = ttk.Frame(win, padding=(18, 12))
        btns.pack(fill="x")

        def copy():
            text = "Паспорт телефона (surflol):\n" + "\n".join(
                f"{n}: {v}" for n, v in rows)
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.show_toast("Паспорт скопирован ✓", "ok")

        ttk.Button(btns, text="⧉ Скопировать", command=copy).pack(side="left")
        ttk.Button(btns, text="Закрыть", command=win.destroy).pack(side="right")
        win.transient(self.root)

    def on_compat_check(self) -> None:
        def work():
            from .adb import try_adb
            from . import phoneinfo

            adb = try_adb()
            if adb is None or not adb.is_ready():
                self.q.put("Телефон не найден через отладку USB (adb). Подключите "
                           "включённый телефон с включённой отладкой (вкладка «1»).")
                return
            ok, text = phoneinfo.compatibility(adb)
            for line in text.splitlines():
                self.q.put(line)
            self.q.put(("__TOAST__", "Телефон подходит! ✓" if ok
                        else "Телефон может не подойти — смотрите журнал",
                        "ok" if ok else "err"))

        self.run_bg("проверка совместимости", work)

    def _battery_guard(self) -> None:
        """Предупредить, если заряд телефона слишком низкий для опасных операций."""
        try:
            from .adb import try_adb
            from . import phoneinfo

            adb = try_adb()
            if adb is None or not adb.is_ready():
                return
            lvl = phoneinfo.battery_level(adb)
            if lvl is not None and lvl < 50:
                self.q.put(f"⚠ ВНИМАНИЕ: заряд телефона всего {lvl}%. Разблокировка "
                           f"и прошивка при низком заряде опасны — поставьте телефон "
                           f"на зарядку (желательно хотя бы 50%).")
                self.q.put(("__TOAST__", f"⚠ Заряд всего {lvl}% — поставьте на зарядку!",
                            "err"))
        except Exception:
            pass

    def on_enter_brom(self) -> None:
        def work():
            from .adb import try_adb

            adb = try_adb()
            if adb is None or not adb.is_ready():
                self.q.put("Телефон не найден через отладку USB (adb).")
                self.q.put("Для этой кнопки телефон должен быть ВКЛЮЧЁН, с включённой "
                           "отладкой по USB и подключён кабелем. Если отладка не "
                           "включена — включите её (подсказка выше) или используйте "
                           "вход в BROM кнопками.")
                return
            ok = rootflow.adb_reboot_to_brom(adb, on_line=self.q.put)
            if ok:
                self.q.put("Теперь смотрите на телефон: если он ушёл в режим BROM — "
                           "программа увидит его сама (вкладки 2 и 3). А если телефон "
                           "просто перезагрузился как обычно — значит, эта модель так "
                           "не умеет, и BROM входит только кнопками: выключите телефон, "
                           "зажмите обе кнопки громкости и подключите кабель.")

        self.run_bg("вход в BROM без кнопок", work)

    def on_reboot(self, target: str) -> None:
        if not messagebox.askyesno("surflol", f"Перезагрузить телефон{(' → ' + target) if target else ''}?"):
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
            "surflol",
            "ВНИМАНИЕ: разблокировка загрузчика СТИРАЕТ ВСЕ ДАННЫЕ с телефона.\n\n"
            "Это ваше устройство? Продолжить?",
        ):
            return

        def work():
            from .fastboot import open_fastboot

            self._battery_guard()
            with open_fastboot() as fb:
                rootflow.cmd_unlock(fb, assume_yes=True, on_line=self.q.put)

        self.run_bg("разблокировка загрузчика (fastboot)", work)

    def on_unlock_brom(self) -> None:
        if not messagebox.askyesno(
            "surflol",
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
            "surflol", "Имя раздела (например: boot, recovery, vbmeta):", initialvalue="boot"
        )
        if not part:
            return
        if not messagebox.askyesno("surflol", f"Прошить {path}\nв раздел «{part}»?"):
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

    # -- custom ROM ----------------------------------------------------------

    def on_flash_twrp(self) -> None:
        path = filedialog.askopenfilename(
            title="Выберите образ кастомного рекавери (TWRP)",
            filetypes=[("Образы", "*.img"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        if not messagebox.askyesno(
            "surflol",
            f"Прошить {os.path.basename(path)} в раздел recovery?\n\n"
            "Загрузчик должен быть уже разблокирован. Данные не стираются.\n"
            "После прошивки телефон сам загрузится в новое рекавери.\n\n"
            "Продолжить?",
        ):
            return

        def work():
            from .adb import try_adb

            adb = try_adb()
            if adb is not None and adb.is_ready():
                self.q.put("Перезагружаю телефон в режим fastboot...")
                try:
                    adb.reboot("bootloader")
                except Exception as exc:
                    self.q.put(f"(не страшно) {exc}")
                time.sleep(6)
            from .fastboot import FastbootError, open_fastboot

            try:
                with open_fastboot() as fb:
                    rootflow.cmd_flash(fb, "recovery", path, assume_yes=True,
                                       on_line=self.q.put)
                    self.q.put("Рекавери прошито! ✓ Загружаю телефон в него...")
                    fb.reboot("recovery")
                    self.q.put("Готово — на экране телефона должно появиться TWRP.")
            except FastbootError as exc:
                self.q.put(f"Не получилось через fastboot: {exc}")
                self.q.put("Телефон должен быть в режиме fastboot (экран с надписью "
                           "FASTBOOT). Либо прошейте этот же образ через BROM кнопкой "
                           "«Прошить образ в раздел...» (раздел: recovery).")

        self.run_bg("прошивка кастомного рекавери", work)

    def on_flash_custom_zip(self) -> None:
        path = filedialog.askopenfilename(
            title="Выберите zip-файл кастомной прошивки",
            filetypes=[("Прошивка (zip)", "*.zip"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        if not messagebox.askyesno(
            "surflol",
            f"Установить прошивку {os.path.basename(path)}?\n\n"
            "Нужно, чтобы загрузчик был разблокирован и стояло кастомное "
            "рекавери (TWRP).\n\n"
            "Программа сама перезагрузит телефон в рекавери и отправит файл.\n"
            "От вас потребуется ОДИН раз нажать в TWRP:\n"
            "Advanced → ADB Sideload → провести свайп.\n\n"
            "ВСЕ ДАННЫЕ ТЕЛЕФОНА БУДУТ СТЁРТЫ. Продолжить?",
        ):
            return

        def work():
            from .adb import try_adb

            adb = try_adb()
            if adb is None:
                self.q.put("adb не найден — установите движок (кнопка на этой же вкладке).")
                return
            if adb.is_ready():
                self.q.put("Перезагружаю телефон в рекавери...")
                try:
                    adb.reboot("recovery")
                except Exception:
                    pass
            else:
                self.q.put("Телефон не виден через adb — возможно, он уже в рекавери. "
                           "Если нет — загрузитесь в TWRP вручную.")
            self.q.put("В TWRP нажмите: Advanced → ADB Sideload → проведите свайп.")
            rc = rootflow.adb_sideload_zip(adb, path, on_line=self.q.put)
            if rc == 0:
                self.q.put("Теперь в TWRP нажмите Reboot → System. Телефон загрузится "
                           "в новую прошивку — первый запуск бывает долгим, до 10 минут. "
                           "Терпение 🙂")

        self.run_bg("установка кастомной прошивки", work)

    def on_flash_gsi(self) -> None:
        path = filedialog.askopenfilename(
            title="Выберите GSI-образ прошивки",
            filetypes=[("Образ", "*.img"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        if not messagebox.askyesno(
            "surflol",
            f"Установить GSI-прошивку {os.path.basename(path)} в раздел system?\n\n"
            "ВСЕ ДАННЫЕ ТЕЛЕФОНА БУДУТ СТЁРТЫ. Загрузчик должен быть разблокирован.\n"
            "Если что-то пойдёт не так — заводскую прошивку можно вернуть через BROM "
            "(бэкап делается кнопкой ниже на этой вкладке).\n\nПродолжить?",
        ):
            return

        def work():
            from .adb import try_adb

            adb = try_adb()
            if adb is not None and adb.is_ready():
                self.q.put("Перезагружаю телефон в fastboot...")
                try:
                    adb.reboot("bootloader")
                except Exception:
                    pass
                time.sleep(6)
            else:
                self.q.put("Если телефон не в fastboot — переведите его туда сами: "
                           "выключите, зажмите громкость ВНИЗ и подключите кабель.")
            from .fastboot import FastbootError, open_fastboot

            try:
                with open_fastboot() as fb:
                    rc = rootflow.flash_gsi(fb, path, on_line=self.q.put)
                    if rc == 0:
                        fb.reboot()
                        self.q.put("Телефон перезагружается в новую прошивку. "
                                   "Первый запуск бывает долгим — до 10 минут.")
            except FastbootError as exc:
                self.q.put(f"Не получилось: {exc}")
                self.q.put("Телефон должен быть в режиме fastboot. Также GSI можно "
                           "поставить через TWRP (кнопка «1️⃣»).")

        self.run_bg("установка GSI-прошивки", work)

    # -- root wizard --------------------------------------------------------

    def on_oneclick_root(self) -> None:
        if not messagebox.askyesno(
            "surflol",
            "РУТ В ОДИН КЛИК\n\n"
            "Программа сама: разблокирует загрузчик и рутирует телефон.\n"
            "ВСЕ ДАННЫЕ С ТЕЛЕФОНА БУДУТ СТЁРТЫ.\n\n"
            "От вас понадобится только:\n"
            "• подключать кабель, когда программа попросит (2-3 раза).\n"
            "Патч Magisk программа сделает сама через кабель — на телефоне\n"
            "нажимать ничего не нужно.\n\n"
            "Заряд телефона желателен больше 50%. Начать?",
        ):
            return

        def work():
            rootflow.oneclick_root(on_line=self.q.put)

        self.run_bg("рут в один клик", work)

    def _last_dump(self, kind: str = "boot") -> str:
        import glob
        import os

        from . import config

        try:
            base = config.workdir()
        except RuntimeError:
            return ""
        files = sorted(glob.glob(os.path.join(base, f"{kind}-stock-*.img")))
        return files[-1] if files else ""

    def on_root_dump(self) -> None:
        if not messagebox.askyesno(
            "surflol",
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
            messagebox.showinfo("surflol", "Сначала выполните шаг 1 (дамп boot).")
            return
        if not messagebox.askyesno(
            "surflol",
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
            init_boot = self._last_dump("init_boot")
            patched = rootflow.adb_patch_phase(boot, on_line=self.q.put,
                                               init_boot_img=init_boot or None)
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
            "surflol",
            "Шаг 3: прошивка пропатченного boot через BROM.\n"
            "Телефон должен быть снова ВЫКЛЮЧЕН и подключён в BROM.\n"
            f"Образ: {patched}\n\nПродолжить?",
        ):
            return

        def work():
            from . import config

            try:
                state = rootflow.load_state(config.workdir())
            except RuntimeError:
                state = {}
            partition = state.get("patch_partition", "boot")
            self.q.put(f"Раздел для прошивки: {partition}")
            rootflow.brom_flash_patched(patched, on_line=self.q.put,
                                        partition=partition)

        self.run_bg("рут, шаг 3: прошивка", work)

    # -- self-update ------------------------------------------------------------

    def on_update(self) -> None:
        def work():
            from . import updater

            try:
                info = updater.check_for_update()
            except updater.UpdateError as exc:
                self.q.put(f"Не удалось проверить обновления: {exc}")
                return
            if not info["available"]:
                self.q.put(f"У вас последняя версия ({info['local']}). Обновление не нужно.")
                return
            self.q.put(f"Доступна новая версия: {info['remote']} (у вас {info['local']}).")
            self.q.put("Обновляю ...")
            try:
                updater.apply_update(on_line=self.q.put)
            except updater.UpdateError as exc:
                self.q.put(f"ОШИБКА обновления: {exc}")
                return
            self.q.put("Обновление установлено!")

            def ask_restart():
                if messagebox.askyesno(
                    "surflol",
                    "Обновление установлено!\n\nПерезапустить программу сейчас, "
                    "чтобы новая версия заработала?",
                ):
                    try:
                        self._save_geometry()
                        updater.restart_program()
                    except Exception as exc:
                        self.q.put(f"Не удалось перезапустить: {exc}")
                        return
                    self.root.destroy()

            self.root.after(0, ask_restart)

        self.run_bg("обновление программы", work)

    # -- backup / restore ------------------------------------------------------

    def on_backup(self) -> None:
        if not messagebox.askyesno(
            "surflol",
            "Бэкап разделов (boot, init_boot, vbmeta) через BROM.\n"
            "Телефон должен быть ВЫКЛЮЧЕН и подключён с зажатой громкостью.\n\n"
            "Продолжить?",
        ):
            return

        def work():
            rootflow.backup_partitions(on_line=self.q.put)

        self.run_bg("бэкап разделов", work)

    def on_restore(self) -> None:
        if not messagebox.askyesno(
            "surflol",
            "ВЕРНУТЬ СТОКОВЫЕ РАЗДЕЛЫ ИЗ БЭКАПА\n\n"
            "Телефон должен быть в режиме BROM. Стоковые образы из папки данных\n"
            "будут прошиты обратно на телефон (откат рута/неудачной прошивки).\n\n"
            "Продолжить?",
        ):
            return

        def work():
            rootflow.restore_stock(assume_yes=True, on_line=self.q.put)

        self.run_bg("откат на стоковые разделы", work)

    # -- about / copy log -------------------------------------------------------

    def on_about(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("О программе — surflol")
        win.resizable(False, False)
        win.configure(background=BG)
        try:
            logo = tk.PhotoImage(file=self._logo_path())
            factor = max(1, logo.width() // 140)
            big = logo.subsample(factor, factor)
            win._logo_ref = big  # keep a reference
            ttk.Label(win, image=big, background=BG).pack(pady=(18, 6))
        except Exception:
            pass
        ttk.Label(win, text="surflol", font=("Segoe UI", 20, "bold"),
                  background=BG, foreground=DARK).pack()
        ttk.Label(win, text=f"версия {__version__}", background=BG,
                  foreground=GREY, font=FONT_HINT).pack(pady=(0, 10))
        ttk.Label(
            win, justify="center", background=BG, font=FONT_HINT,
            text="Разблокировка загрузчика, рут через Magisk, прошивка\n"
                 "и проверка телефонов на MediaTek.\n\n"
                 "Авторская разработка: © 2026 kirillzlobin333-hue.\n"
                 "Все права защищены. Копирование и изменение файлов\n"
                 "без письменного разрешения автора запрещено.\n\n"
                 "Использует: mtkclient (© B.Kerler, GPL-3.0),\n"
                 "Magisk (© topjohnwu, GPL-3.0), adb (© Google, Apache-2.0).\n\n"
                 "Только для своих устройств.",
        ).pack(padx=24)
        abtns = ttk.Frame(win)
        abtns.pack(pady=(6, 0))
        ttk.Button(abtns, text="🆕 Что нового",
                   command=self.on_whatsnew).pack(side="left", padx=4)
        ttk.Button(abtns, text="🐞 Сообщить о проблеме",
                   command=self.on_report_issue).pack(side="left", padx=4)
        ttk.Button(abtns, text="⧉ Скопировать ссылку",
                   command=self.on_copy_link).pack(side="left", padx=4)
        ttk.Button(win, text="Закрыть", command=win.destroy).pack(pady=14)
        win.transient(self.root)
        win.grab_set()

    def on_create_shortcut(self) -> None:
        program_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        try:
            from .shortcut import create_desktop_shortcut

            path = create_desktop_shortcut(program_dir)
            self.show_toast("Ярлык surflol с котёнком — на рабочем столе! 🐱", "ok")
            self.log_line(f"Ярлык создан: {path}")
        except Exception as exc:
            messagebox.showerror("surflol", f"Не удалось создать ярлык: {exc}")

    def on_clear_log(self) -> None:
        self.log_widget.configure(state="normal")
        self.log_widget.delete("1.0", END)
        self.log_widget.configure(state="disabled")

    def on_save_audit(self) -> None:
        rows = getattr(self, "_last_audit", None)
        if not rows:
            messagebox.showinfo("surflol", "Сначала нажмите «Проверить телефон на дыры».")
            return
        try:
            from datetime import datetime

            from . import config

            path = os.path.join(
                config.workdir(),
                f"surflol-audit-{datetime.now():%Y%m%d-%H%M%S}.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("surflol — отчёт о проверке телефона\n")
                fh.write(f"Дата: {datetime.now():%d.%m.%Y %H:%M}\n\n")
                for r in rows:
                    mark = self.AUDIT_MARKS.get(r.status, "?")
                    fh.write(f"{mark} {r.name}\n    Результат: {r.detail}\n")
                    if r.advice:
                        fh.write(f"    Что делать: {r.advice}\n")
                    fh.write("\n")
                fh.write(phoneaudit.summarize(rows) + "\n")
            self.log_line(f"Отчёт сохранён: {path}")
            self.show_toast("Отчёт сохранён ✓", "ok")
            self._open_path(path)
        except Exception as exc:
            messagebox.showerror("surflol", f"Не удалось сохранить отчёт: {exc}")

    def on_copy_log(self) -> None:
        text = self.log_widget.get("1.0", END).strip()
        if not text:
            self.show_toast("Журнал пока пуст", "info")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.show_toast("Журнал скопирован в буфер обмена ✓", "ok")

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
            "surflol",
            "Установить Magisk APK на телефон через adb?\n"
            "Телефон должен быть включён, с разрешённой отладкой по USB.",
        ):
            return

        def work():
            rootflow.adb_install_magisk(on_line=self.q.put)

        self.run_bg("установка Magisk", work)

    # -- phone security audit -------------------------------------------------

    AUDIT_MARKS = {"ok": "✓", "warn": "!", "fail": "✗", "info": "i"}

    def on_phone_audit(self) -> None:
        def work():
            from .adb import AdbError, try_adb

            adb = try_adb()
            if adb is None:
                self.q.put("adb не найден — установите platform-tools (вкладка «1»).")
                return
            if not adb.is_ready():
                self.q.put(f"Телефон не готов (adb: {adb.state()}). Включите его и "
                           f"разрешите отладку по USB.")
                return
            try:
                results = phoneaudit.run_audit(adb, progress=self.q.put)
            except AdbError as exc:
                self.q.put(f"ошибка adb: {exc}")
                return
            self.q.put(("__AUDIT__", results))

        self.run_bg("проверка телефона на дыры", work)

    def _show_audit_results(self, results) -> None:
        self._last_audit = results
        for item in self.audit_tree.get_children():
            self.audit_tree.delete(item)
        for r in results:
            mark = self.AUDIT_MARKS.get(r.status, "?")
            self.audit_tree.insert("", END, tags=(r.status,),
                                   values=(mark, r.name, r.detail, r.advice))
        self.audit_summary.set(phoneaudit.summarize(results))

    # -- uninstall -------------------------------------------------------------

    def on_uninstall(self) -> None:
        if selfdelete.installed_via_pip():
            messagebox.showinfo(
                "surflol",
                "Программа установлена через pip. Удалите её командой:\n\n"
                "pip uninstall mtkkit",
            )
            return
        target = selfdelete.program_dir()
        if not selfdelete.is_safe_program_dir(target):
            messagebox.showerror(
                "surflol",
                f"Не могу удалить {target!r}: папка не похожа на программу mtkkit.\n"
                "Удалите её вручную, если уверены.",
            )
            return
        if not messagebox.askyesno(
            "surflol",
            f"Удалить программу mtkkit?\n\nБудет удалена папка:\n{target}\n\n"
            "Папка данных с бэкапами (например D:\\mtkkit) останется.",
        ):
            return
        if not messagebox.askyesno("surflol", "Точно удалить? Это действие необратимо."):
            return
        try:
            script = selfdelete.schedule_delete(target)
        except (OSError, ValueError) as exc:
            messagebox.showerror("surflol", f"Не удалось запустить удаление: {exc}")
            return
        self.log_line(f"Удаление запущено (скрипт {script}). Программа закрывается...")
        self.root.after(300, self.root.destroy)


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
