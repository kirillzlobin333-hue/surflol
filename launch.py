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

    # 1) virtual environment
    if os.name == "nt":
        venv_py = os.path.join(here, ".venv", "Scripts", "python.exe")
    else:
        venv_py = os.path.join(here, ".venv", "bin", "python")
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
    subprocess.call([venv_py, "-m", "mtkkit", "setup", "--yes"])

    # 4) self-update (quiet, never blocks the launch)
    say("[i] Проверяю обновления программы...")
    subprocess.call([venv_py, "-m", "mtkkit", "update", "--auto"])

    # 5) run the program itself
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
