"""Перевод подсказок движка mtkclient на русский язык.

Сам движок (mtkclient) общается на английском — для чайника это
непонятно. Поэтому известные сообщения движка программа показывает
в журнале по-русски. Оригинал по-английски всегда сохраняется в файле
журнала (mtkkit.log) — его удобно присылать в поддержку.
"""

from __future__ import annotations

from typing import Optional

#: Правила полной замены: (подстрока в нижнем регистре, перевод всей строки)
FULL_PHRASES = [
    ("port - hint:",
     "📖 Как подключить телефон (подсказка движка):"),
    ("power off the phone before connecting",
     "Выключите телефон перед подключением."),
    ("for brom mode, press and hold vol up, vol dwn, or all hw buttons and connect usb",
     "Режим BROM: зажмите ОБЕ кнопки громкости (или все кнопки) и, "
     "удерживая их, подключите USB-кабель."),
    ("for preloader mode, don't press any hw button and connect usb",
     "Режим Preloader: ничего не зажимайте — просто подключите кабель."),
    ("if it is already connected and on, hold power for 10 seconds to reset",
     "Если телефон уже подключён и включён — зажмите кнопку питания "
     "на 10 секунд, чтобы его выключить."),
    ("waiting for preloader vcom, please reconnect mobile to brom mode",
     "Жду телефон в режиме BROM: выключите его, зажмите обе кнопки "
     "громкости и подключите кабель."),
    ("waiting for preloader vcom",
     "Жду подключения телефона... Выключите его и подключите кабель."),
    ("device not detected",
     "Телефон не найден — проверьте кабель и попробуйте подключить снова."),
    ("device detected",
     "Телефон найден и подключён. ✓"),
    ("no serial port",
     "Телефон не найден ни на одном порту — подключите его кабелем."),
    ("handshake failed",
     "Связь с телефоном не установилась — попробуйте переподключить кабель."),
    ("payload was sent",
     "Загрузчик отправлен в телефон. ✓"),
    ("successfully sent payload",
     "Загрузчик отправлен в телефон. ✓"),
    ("da extensions successfully added",
     "Связь с телефоном налажена. ✓"),
    ("successfully unlocked",
     "Загрузчик успешно разблокирован! ✓"),
    ("successfully locked",
     "Загрузчик заблокирован. ✓"),
    ("unknown chip",
     "Неизвестный процессор — движок не поддерживает этот чип."),
    # обход защиты: движок сам подбирает известную уязвимость чипа
    ("exploitation succeeded",
     "Защита телефона успешно обойдена. ✓"),
    ("exploit failed",
     "Этот способ не сработал — пробую другой..."),
    ("exploiting",
     "Подбираю известную уязвимость процессора и обхожу защиту (это автоматически)..."),
    ("bypassing sla",
     "Обхожу защиту производителя (SLA/DAA)..."),
    ("uploading payload",
     "Загружаю инструмент для работы с памятью телефона..."),
    ("sending payload to device",
     "Отправляю инструмент в телефон..."),
    ("payload was sent successfully",
     "Инструмент доставлен в телефон. ✓"),
]

#: Правила замены начала строки: (префикс в нижнем регистре, русский префикс)
PREFIX_PHRASES = [
    ("cpu:", "Процессор:"),
    ("hw code:", "Код железа:"),
    ("hardware code:", "Код железа:"),
    ("chip:", "Чип:"),
    ("mode:", "Режим:"),
    ("status:", "Статус:"),
]


def translate(line: str) -> Optional[str]:
    """Вернуть русский перевод строки движка или None, если не знаем её."""
    if not line or not line.strip():
        return None
    stripped = line.strip()
    low = stripped.lower()
    for substr, ru in FULL_PHRASES:
        if substr in low:
            return ru
    for prefix, ru_prefix in PREFIX_PHRASES:
        if low.startswith(prefix):
            return ru_prefix + stripped[len(prefix):]
    return None
