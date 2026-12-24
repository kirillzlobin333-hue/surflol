/*
 * surflol.exe - native Windows launcher for surflol (mtkkit inside).
 *
 * Double-click friendly: no .bat parsing quirks, the window never closes
 * silently - whenever something is wrong a clear Russian MessageBox is
 * shown and every step is written to mtkkit-launch.log.
 *
 * Build command (cross-compiled from Linux with the zig toolchain):
 *   python -m ziglang cc -target x86_64-windows-gnu -O2 -s -static \
 *       -o surflol.exe launcher.c launcher.res -luser32
 */
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <stdarg.h>
#include <stdlib.h>

static FILE *g_log = NULL;

static void logf_(const char *fmt, ...) {
    va_list ap;
    if (!g_log) return;
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fputc('\n', g_log);
    fflush(g_log);
}

static int file_exists(const char *path) {
    DWORD a = GetFileAttributesA(path);
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

static void pause_exit(int code) {
    printf("\nНажмите Enter, чтобы закрыть окно...");
    fflush(stdout);
    getchar();
    exit(code);
}

/* Show the problem BOTH in the console and in a MessageBox, then wait. */
static void fail_box(const char *utf8_msg) {
    printf("\n[!] %s\n", utf8_msg);
    logf_("[!] %s", utf8_msg);
    int wl = MultiByteToWideChar(CP_UTF8, 0, utf8_msg, -1, NULL, 0);
    if (wl > 0) {
        wchar_t *wide = (wchar_t *)malloc((size_t)wl * sizeof(wchar_t));
        if (wide) {
            MultiByteToWideChar(CP_UTF8, 0, utf8_msg, -1, wide, wl);
            MessageBoxW(NULL, wide, L"surflol", MB_OK | MB_ICONWARNING);
            free(wide);
        }
    }
    pause_exit(1);
}

static int run_wait(char *cmdline, DWORD *exit_code) {
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof(si));
    si.cb = sizeof(si);
    memset(&pi, 0, sizeof(pi));
    if (!CreateProcessA(NULL, cmdline, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi))
        return 0;
    WaitForSingleObject(pi.hProcess, INFINITE);
    GetExitCodeProcess(pi.hProcess, exit_code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return 1;
}

/* Check that a python command really is a working Python >= 3.9. */
static int check_python(const char *pycmd) {
    char cmd[1200];
    DWORD code = 1;
    snprintf(cmd, sizeof(cmd),
             "%s -c \"import sys;raise SystemExit(0 if sys.version_info>=(3,9) else 1)\"",
             pycmd);
    cmd[sizeof(cmd) - 1] = 0;
    if (!run_wait(cmd, &code)) return 0;
    return code == 0;
}

static int find_python(char *out, size_t outsz) {
    static const char *simple[] = {"py -3", "python", "python3"};
    size_t i;
    for (i = 0; i < 3; i++) {
        if (check_python(simple[i])) {
            snprintf(out, outsz, "%s", simple[i]);
            return 1;
        }
    }
    /* python.org per-user install without PATH: %LOCALAPPDATA%\Programs\Python\Python3* */
    {
        char base[MAX_PATH];
        DWORD n = GetEnvironmentVariableA("LOCALAPPDATA", base, MAX_PATH);
        if (n > 0 && n < MAX_PATH) {
            char pattern[MAX_PATH];
            WIN32_FIND_DATAA fd;
            HANDLE h;
            snprintf(pattern, sizeof(pattern), "%s\\Programs\\Python\\Python3*", base);
            h = FindFirstFileA(pattern, &fd);
            if (h != INVALID_HANDLE_VALUE) {
                do {
                    if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
                        char exe[MAX_PATH + 64];
                        snprintf(exe, sizeof(exe), "%s\\Programs\\Python\\%s\\python.exe",
                                 base, fd.cFileName);
                        if (file_exists(exe)) {
                            char quoted[MAX_PATH + 96];
                            snprintf(quoted, sizeof(quoted), "\"%s\"", exe);
                            if (check_python(quoted)) {
                                snprintf(out, outsz, "%s", quoted);
                                FindClose(h);
                                return 1;
                            }
                        }
                    }
                } while (FindNextFileA(h, &fd));
                FindClose(h);
            }
        }
    }
    return 0;
}

/* The updater leaves mtkkit.exe.new / run.bat.new behind; a running exe
 * can be renamed (but not overwritten), so swap them in right here. */
static void apply_pending_update(const char *exedir, const char *exename) {
    char cur[MAX_PATH + 16], newexe[MAX_PATH + 20], oldexe[MAX_PATH + 20];
    snprintf(cur, sizeof(cur), "%s\\%s", exedir, exename);
    snprintf(newexe, sizeof(newexe), "%s\\%s.new", exedir, exename);
    snprintf(oldexe, sizeof(oldexe), "%s\\%s.old", exedir, exename);
    if (file_exists(oldexe)) DeleteFileA(oldexe); /* leftover from last update */
    if (file_exists(newexe)) {
        if (MoveFileExA(cur, oldexe, MOVEFILE_REPLACE_EXISTING)) {
            if (MoveFileExA(newexe, cur, MOVEFILE_REPLACE_EXISTING)) {
                logf_("[i] launcher updated to the new version");
                printf("[i] Лаунчер обновлён до новой версии.\n");
            } else {
                MoveFileExA(oldexe, cur, MOVEFILE_REPLACE_EXISTING); /* roll back */
                logf_("[!] failed to swap in the new launcher");
            }
        }
    }
    {
        char batnew[MAX_PATH + 16], bat[MAX_PATH + 16];
        snprintf(batnew, sizeof(batnew), "%s\\run.bat.new", exedir);
        snprintf(bat, sizeof(bat), "%s\\run.bat", exedir);
        if (file_exists(batnew)) {
            if (MoveFileExA(batnew, bat, MOVEFILE_REPLACE_EXISTING))
                logf_("[i] run.bat updated");
        }
    }
}

int main(void) {
    char exepath[MAX_PATH], exedir[MAX_PATH + 16], exename[MAX_PATH];
    char logpath[MAX_PATH + 32];
    char pycmd[MAX_PATH * 2 + 96];
    char cmd[MAX_PATH * 2 + 160];
    DWORD code = 1;

    SetConsoleOutputCP(65001);
    SetConsoleCP(65001);

    GetModuleFileNameA(NULL, exepath, MAX_PATH);
    exepath[MAX_PATH - 1] = 0;
    strcpy(exedir, exepath);
    exename[0] = 0;
    {
        char *slash = strrchr(exedir, '\\');
        if (slash) {
            snprintf(exename, sizeof(exename), "%s", slash + 1);
            *slash = 0;
        }
    }
    SetCurrentDirectoryA(exedir);

    snprintf(logpath, sizeof(logpath), "%s\\surflol-launch.log", exedir);
    g_log = fopen(logpath, "a");
    logf_("============ surflol.exe start ============");

    apply_pending_update(exedir, exename);
    if (lstrcmpiA(exename, "surflol.exe") == 0 && file_exists("mtkkit.exe")) {
        if (DeleteFileA("mtkkit.exe"))
            logf_("[i] removed stale mtkkit.exe from the old version");
        else
            logf_("[i] mtkkit.exe is in use - it can be deleted later");
    }

    if (!file_exists("launch.py")) {
        fail_box("Файлы программы не найдены рядом с surflol.exe.\n\n"
                 "Похоже, вы запустили программу ПРЯМО ИЗ АРХИВА.\n"
                 "Сначала полностью РАСПАКУЙТЕ архив: правой кнопкой\n"
                 "по архиву - \"Извлечь всё\" - в любую папку, например\n"
                 "D:\\surflol-prog, и запускайте surflol.exe уже оттуда.");
    }

    printf("[i] Ищу Python...\n");
    logf_("[i] searching python");
    if (!find_python(pycmd, sizeof(pycmd))) {
        fail_box("Рабочий Python 3.9+ не найден.\n\n"
                 "1) Если Python не установлен - скачайте его с https://python.org\n"
                 "   и установите (галочка \"Add python.exe to PATH\" - желательна).\n"
                 "2) Если Python уже установлен: нажмите Win, введите\n"
                 "   \"Управление псевдонимами приложений\" и ВЫКЛЮЧИТЕ там\n"
                 "   python.exe и python3.exe, затем запустите программу снова.");
    }
    printf("[i] Python найден: %s\n", pycmd);
    logf_("[i] python: %s", pycmd);

    snprintf(cmd, sizeof(cmd), "%s launch.py", pycmd);
    logf_("[i] running: %s", cmd);
    printf("[i] Запускаю surflol...\n\n");
    if (!run_wait(cmd, &code)) {
        fail_box("Не удалось запустить Python.\n\n"
                 "Попробуйте переустановить Python с https://python.org");
    }
    logf_("[i] launch.py finished with code %lu", (unsigned long)code);
    if (code != 0) {
        printf("\n[!] Программа завершилась с ошибкой (код %lu).\n", (unsigned long)code);
        printf("    Пришлите мне файл mtkkit-launch.log из этой папки -\n");
        printf("    по нему сразу видно причину.\n");
    }
    logf_("============ surflol.exe end ============");
    if (g_log) fclose(g_log);
    pause_exit((int)code);
    return (int)code;
}
