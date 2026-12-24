# -*- coding: utf-8 -*-
"""surflol launcher: prepares the environment and starts the program.

Used by surflol.exe / run.bat / ЗАПУСТИТЬ.bat (Windows) and run.sh
(Linux/macOS).  Everything is written in plain Russian because this is
the very first thing a beginner sees.
"""

import os
import subprocess
import sys


def say(msg=""):
    print(msg, flush=True)


def setup_console():
    """Make Russian text display correctly in the Windows console."""
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def die(msg, code=1):
    say()
    say("[!] " + msg)
    say()
    say("Нажмите Enter, чтобы закрыть окно...")
    try:
        input()
    except (EOFError, KeyboardInterrupt):
        pass
    raise SystemExit(code)


def ensure_shortcut(here):
    """Один раз тихо создать ярлык surflol на рабочем столе."""
    if os.name != "nt":
        return
    marker = os.path.join(here, ".shortcut-done")
    if os.path.exists(marker):
        return
    try:
        sys.path.insert(0, here)
        from mtkkit.shortcut import create_desktop_shortcut

        create_desktop_shortcut(here)
        say("[i] Ярлык surflol создан на рабочем столе - запускайте оттуда.")
        with open(marker, "w") as fh:
            fh.write("1")
    except Exception:
        pass  # не критично - ярлык можно создать и кнопкой в программе


def main():
    setup_console()
    here = os.path.dirname(os.path.abspath(__file__))
    os.chdir(here)

    # launched straight from inside the ZIP archive?
    low = here.lower().replace("/", "\\")
    if "\\appdata\\local\\temp\\" in low:
        die("Похоже, программа запущена ПРЯМО ИЗ АРХИВА.\n"
            "    Сначала полностью распакуйте архив: правой кнопкой по архиву -\n"
            "    «Извлечь всё» - в любую папку, например D:\\surflol-prog,\n"
            "    и запускайте surflol.exe уже оттуда.")

    say("[i] Python %s (%s)" % (sys.version.split()[0], sys.executable))
    ensure_shortcut(here)

    # 1) virtual environment
    if os.name == "nt":
        venv_py = os.path.join(here, ".venv", "Scripts", "python.exe")
    else:
        venv_py = os.path.join(here, ".venv", "bin", "python")
    setup_marker = os.path.join(here, ".setup-done")

    # ---- быстрый запуск: всё уже установлено -> сразу открываем окно ----
    if os.path.exists(venv_py) and os.path.exists(setup_marker):
        say("[i] Быстрый запуск...")
        rc = subprocess.call([venv_py, "-m", "mtkkit", "gui"])
        if rc != 0:
            # что-то сломалось - в следующий раз переустановим зависимости
            try:
                os.remove(setup_marker)
            except OSError:
                pass
        # обновления тихо подтягиваются уже ПОСЛЕ закрытия программы,
        # чтобы окно открывалось мгновенно
        subprocess.call([venv_py, "-m", "mtkkit", "update", "--auto"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return rc

    if not os.path.exists(venv_py):
        say("[i] Создаю окружение Python (самый первый запуск)...")
        subprocess.call([sys.executable, "-m", "venv", ".venv"])
        if not os.path.exists(venv_py):
            extra = "" if os.name == "nt" else " (попробуйте: sudo apt install python3-venv)"
            die("Не удалось создать окружение Python." + extra)

    # 2) dependencies
    subprocess.call([venv_py, "-m", "pip", "install", "--upgrade", "pip"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    say("[i] Проверяю зависимости (первый раз - это несколько минут)...")
    rc = subprocess.call([venv_py, "-m", "pip", "install", "-r", "requirements.txt"])
    if rc != 0:
        die("Не удалось установить зависимости.\n"
            "    Проверьте интернет-соединение и запустите программу снова.")

    # 3) engine + Magisk
    say("[i] Устанавливаю движок и Magisk...")
    rc_setup = subprocess.call([venv_py, "-m", "mtkkit", "setup", "--yes"])

    # 4) self-update (quiet, never blocks the launch)
    say("[i] Проверяю обновления программы...")
    subprocess.call([venv_py, "-m", "mtkkit", "update", "--auto"])

    # 5) run the program itself
    if rc_setup == 0:
        with open(setup_marker, "w") as fh:
            fh.write("1")  # следующие запуски будут мгновенными
    say("[i] Запускаю surflol...")
    rc = subprocess.call([venv_py, "-m", "mtkkit", "gui"])
    if rc != 0:
        say()
        say("[!] Программа завершилась с ошибкой (код %d)." % rc)
        say("    Пришлите мне файлы surflol-launch.log и surflol.log - по ним")
        say("    сразу видно причину.")
    return rc


if __name__ == "__main__":
    sys.exit(main() or 0)
