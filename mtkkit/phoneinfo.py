# -*- coding: utf-8 -*-
"""Паспорт телефона и проверка совместимости (только чтение, через adb)."""

from __future__ import annotations

import re
from typing import Callable, Optional

from .devices import CHIPS, popular_models


def _prop(adb, name: str) -> str:
    try:
        return adb.getprop(name) or ""
    except Exception:
        return ""


def battery_level(adb) -> Optional[int]:
    """Заряд батареи в процентах или None, если не удалось узнать."""
    try:
        out = adb.shell("dumpsys", "battery")
    except Exception:
        return None
    m = re.search(r"level:\s*(\d+)", out)
    return int(m.group(1)) if m else None


def battery_status(adb) -> str:
    """Словами: заряжается / от батареи / заряжен."""
    try:
        out = adb.shell("dumpsys", "battery")
    except Exception:
        return ""
    m = re.search(r"status:\s*(\d+)", out)
    if not m:
        return ""
    return {2: "заряжается", 3: "от батареи", 5: "заряжен"}.get(
        int(m.group(1)), "")


def _bootloader_state(adb) -> str:
    locked = _prop(adb, "ro.boot.flash.locked")
    if locked == "1":
        return "заблокирован"
    if locked == "0":
        return "разблокирован ✓"
    state = _prop(adb, "ro.boot.verifiedbootstate")
    return {"green": "заблокирован", "orange": "разблокирован ✓"}.get(state,
                                                                     "неизвестно")


def device_passport(adb, progress: Optional[Callable[[str], None]] = None):
    """Собрать паспорт телефона: список пар (название, значение)."""
    def say(msg: str) -> None:
        if progress:
            progress(msg)

    say("Собираю информацию о телефоне...")
    rows = []
    model = _prop(adb, "ro.product.model") or "неизвестно"
    brand = _prop(adb, "ro.product.brand") or _prop(adb, "ro.product.manufacturer")
    rows.append(("Модель", f"{brand} {model}".strip() if brand else model))
    market = _prop(adb, "ro.product.marketname") or _prop(adb, "ro.product.name")
    if market and market != model:
        rows.append(("Название", market))
    rows.append(("Android", _prop(adb, "ro.build.version.release") or "неизвестно"))
    patch = _prop(adb, "ro.build.version.security_patch")
    if patch:
        rows.append(("Патч безопасности", patch))
    platform = _prop(adb, "ro.board.platform") or _prop(adb, "ro.hardware")
    rows.append(("Процессор", platform or "неизвестно"))
    rows.append(("Архитектура", _prop(adb, "ro.product.cpu.abi") or "неизвестно"))
    lvl = battery_level(adb)
    if lvl is not None:
        st = battery_status(adb)
        rows.append(("Заряд батареи", f"{lvl}%" + (f" ({st})" if st else "")))
    try:
        wm = adb.shell("wm", "size")
        m = re.search(r"(\d+x\d+)", wm or "")
        if m:
            rows.append(("Экран", m.group(1)))
    except Exception:
        pass
    rows.append(("Загрузчик", _bootloader_state(adb)))
    try:
        su = adb.shell("which", "su")
        rows.append(("Root-доступ", "есть (su найден) ⚠" if su else "нет"))
    except Exception:
        rows.append(("Root-доступ", "нет"))
    return rows


def compatibility(adb) -> tuple:
    """Подходит ли телефон для программы. Возвращает (подходит, текст)."""
    platform = (_prop(adb, "ro.board.platform")
                or _prop(adb, "ro.hardware")
                or _prop(adb, "ro.mediatek.platform"))
    m = re.search(r"mt\d{4,5}", platform.lower())
    if not m:
        if platform:
            return (False,
                    f"Процессор «{platform}» — это не MediaTek (или его не "
                    f"удалось распознать). Программа работает только "
                    f"с телефонами на процессорах MediaTek.")
        return (False,
                "Не удалось определить процессор. Убедитесь, что телефон "
                "подключён и отладка по USB включена.")
    chip = m.group(0).upper()
    for code, name in CHIPS.items():
        if chip in name.upper():
            text = f"Процессор {chip} — поддерживается программой! ✓"
            models = popular_models(code)
            if models:
                text += f"\nПохожие телефоны на этом чипе: {models}"
            return (True, text)
    return (False,
            f"Процессор {chip} не найден в базе поддержки. Попробовать можно, "
            f"но гарантий нет — движок может не знать этот чип.")
