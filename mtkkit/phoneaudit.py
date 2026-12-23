"""Android security audit over adb — read-only «поиск дыр» в ОС телефона.

Checks well-known weaknesses of the phone OS: outdated security patch
level, debug/insecure build flags, exposed adb, unencrypted storage, missing
screen lock and so on. Nothing on the phone is modified — the audit only
reads settings and build properties.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable, Optional

log = logging.getLogger("mtkkit.phoneaudit")

Progress = Callable[[str], None]

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"


@dataclass
class CheckResult:
    status: str  # ok | warn | fail | info
    name: str
    detail: str
    advice: str = ""


def _safe(adb, func, *args) -> Optional[str]:
    try:
        return func(*args)
    except Exception as exc:
        log.debug("adb call failed: %s", exc)
        return None


def _patch_check(adb) -> CheckResult:
    raw = _safe(adb, adb.getprop, "ro.build.version.security_patch")
    if not raw or len(raw) < 10:
        return CheckResult(INFO, "Дата обновлений безопасности",
                           "не удалось узнать", "Проверьте вручную: Настройки → О телефоне")
    try:
        patch_date = datetime.strptime(raw.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return CheckResult(INFO, "Дата обновлений безопасности", raw.strip())
    age = (date.today() - patch_date).days
    pretty = patch_date.strftime("%d.%m.%Y")
    if age > 365:
        return CheckResult(FAIL, "Обновления безопасности",
                           f"последнее {pretty} — больше года назад",
                           "Обновите телефон: Настройки → О телефоне → Обновление системы. "
                           "Без обновлений в системе остаются известные дыры.")
    if age > 180:
        return CheckResult(WARN, "Обновления безопасности",
                           f"последнее {pretty} — больше полугода назад",
                           "Проверьте обновления: Настройки → О телефоне → Обновление системы.")
    return CheckResult(OK, "Обновления безопасности", f"свежие ({pretty})")


def _android_version_check(adb) -> CheckResult:
    raw = _safe(adb, adb.getprop, "ro.build.version.release")
    if not raw:
        return CheckResult(INFO, "Версия Android", "не удалось узнать")
    try:
        ver = float(raw.strip().split(".")[0])
    except ValueError:
        return CheckResult(INFO, "Версия Android", raw.strip())
    if ver < 9:
        return CheckResult(FAIL, "Версия Android", f"Android {raw.strip()} — очень старая",
                           "В старых версиях Android много известных дыр. "
                           "По возможности обновите телефон или смените на новый.")
    if ver < 11:
        return CheckResult(WARN, "Версия Android", f"Android {raw.strip()} — старовата",
                           "Обновите телефон, если производитель ещё выпускает обновления.")
    return CheckResult(OK, "Версия Android", f"Android {raw.strip()}")


def _build_flags_checks(adb) -> list[CheckResult]:
    out = []
    secure = _safe(adb, adb.getprop, "ro.secure")
    if secure == "1":
        out.append(CheckResult(OK, "Защита системы (ro.secure)", "включена"))
    elif secure is not None:
        out.append(CheckResult(FAIL, "Защита системы (ro.secure)",
                               "ВЫКЛЮЧЕНА — небезопасная сборка",
                               "Такая система как решето. Перепрошейте официальную прошивку."))

    debuggable = _safe(adb, adb.getprop, "ro.debuggable")
    if debuggable == "1":
        out.append(CheckResult(FAIL, "Отладочная сборка (ro.debuggable)",
                               "включена — известная дыра",
                               "Отладочная прошивка позволяет выполнять код с правами "
                               "системы. Установите официальную прошивку."))

    selinux = _safe(adb, adb.shell, "getenforce")
    if selinux:
        s = selinux.strip()
        if s.lower() == "enforcing":
            out.append(CheckResult(OK, "Защита SELinux", "включена (Enforcing)"))
        else:
            out.append(CheckResult(WARN, "Защита SELinux",
                                   f"ослаблена ({s})",
                                   "SELinux должен быть в режиме Enforcing — "
                                   "так система защищена от вредоносов."))
    return out


def _adb_exposure_checks(adb) -> list[CheckResult]:
    out = []
    adb_enabled = _safe(adb, adb.shell, "settings", "get", "global", "adb_enabled")
    if adb_enabled == "1":
        out.append(CheckResult(WARN, "Отладка по USB",
                               "включена — это открытый доступ к телефону с ПК",
                               "Выключайте, когда не пользуетесь: Настройки → Для "
                               "разработчиков → «Отладка по USB»."))
    elif adb_enabled == "0":
        out.append(CheckResult(OK, "Отладка по USB", "выключена"))

    tcp = _safe(adb, adb.getprop, "service.adb.tcp.port")
    if tcp and tcp.strip().isdigit():
        out.append(CheckResult(FAIL, "Отладка по сети (adb over TCP)",
                               f"включена на порту {tcp.strip()}",
                               "Любой в вашей сети может подключиться к телефону. "
                               "Выключите: adb usb, или перезагрузите телефон."))
    return out


def _boot_checks(adb) -> list[CheckResult]:
    out = []
    vbs = _safe(adb, adb.getprop, "ro.boot.verifiedbootstate")
    locked = _safe(adb, adb.getprop, "ro.boot.flash.locked")
    if vbs:
        s = vbs.strip().lower()
        if s == "green":
            out.append(CheckResult(OK, "Целостность прошивки (Verified Boot)", "не нарушена"))
        elif s == "orange":
            out.append(CheckResult(WARN, "Целостность прошивки (Verified Boot)",
                                   "загрузчик разблокирован",
                                   "Это нормально, если вы сами разблокировали его для рута. "
                                   "Но защита телефона ниже, чем была."))
        else:
            out.append(CheckResult(FAIL, "Целостность прошивки (Verified Boot)",
                                   f"состояние: {s}",
                                   "Прошивка изменена или повреждена. "
                                   "Лучше вернуть официальную прошивку."))
    elif locked == "0":
        out.append(CheckResult(WARN, "Загрузчик", "разблокирован",
                               "Защита ниже, чем с заблокированным загрузчиком."))

    enc = _safe(adb, adb.getprop, "ro.crypto.state")
    if enc:
        s = enc.strip().lower()
        if s == "encrypted":
            out.append(CheckResult(OK, "Шифрование данных", "включено"))
        elif s == "unencrypted":
            out.append(CheckResult(WARN, "Шифрование данных", "выключено",
                                   "Данные на телефоне читаются без пароля. "
                                   "Включите шифрование в настройках безопасности."))
    return out


def _misc_checks(adb) -> list[CheckResult]:
    out = []
    lock = _safe(adb, adb.shell, "locksettings", "get-disabled")
    if lock:
        s = lock.strip().lower()
        if s == "true":
            out.append(CheckResult(WARN, "Блокировка экрана", "отключена",
                                   "Без пароля/графического ключа любой, кто взял "
                                   "телефон, получит доступ. Включите блокировку экрана."))
        elif s == "false":
            out.append(CheckResult(OK, "Блокировка экрана", "включена"))

    dev = _safe(adb, adb.shell, "settings", "get", "global", "development_settings_enabled")
    if dev == "1":
        out.append(CheckResult(INFO, "Режим разработчика", "включён",
                               "Это не дыра само по себе, но лучше выключить, "
                               "когда не нужно."))

    su = _safe(adb, adb.shell, "which", "su")
    if su and su.strip():
        out.append(CheckResult(INFO, "Root-доступ (su)", "обнаружен",
                               "Вы сами включили полный доступ — это снижает защиту, "
                               "но даёт возможности. Не давайте root неизвестным программам."))
    else:
        out.append(CheckResult(OK, "Root-доступ (su)", "не обнаружен"))
    return out


def run_audit(adb, progress: Optional[Progress] = None) -> list[CheckResult]:
    """Run all checks against the adb-connected phone. Read-only."""
    results: list[CheckResult] = []

    def say(msg: str) -> None:
        if progress:
            progress(msg)

    say("Проверяю обновления безопасности...")
    results.append(_patch_check(adb))
    say("Проверяю версию Android...")
    results.append(_android_version_check(adb))
    say("Проверяю защиту системы...")
    results.extend(_build_flags_checks(adb))
    say("Проверяю открытые доступы (adb)...")
    results.extend(_adb_exposure_checks(adb))
    say("Проверяю загрузчик и шифрование...")
    results.extend(_boot_checks(adb))
    say("Проверяю блокировку экрана и root...")
    results.extend(_misc_checks(adb))
    return results


def summarize(results: list[CheckResult]) -> str:
    fails = sum(1 for r in results if r.status == FAIL)
    warns = sum(1 for r in results if r.status == WARN)
    oks = sum(1 for r in results if r.status == OK)
    if fails:
        return f"Найдено серьёзных проблем: {fails}. Предупреждений: {warns}. В порядке: {oks}."
    if warns:
        return f"Серьёзных дыр нет, но есть предупреждения: {warns}. В порядке: {oks}."
    return f"Всё в порядке! Проверок пройдено: {oks}."
