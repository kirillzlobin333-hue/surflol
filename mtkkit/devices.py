"""SoC identification table for MediaTek devices.

Maps the hardware code (reported by the BootROM/preloader handshake) to the
marketing name of the SoC. Data compiled from public mtkclient chip database
(bkerler/mtkclient, GPLv3) — protocol facts, used as reference material.
"""

from __future__ import annotations

from typing import Optional

#: hwcode -> SoC name
CHIPS: dict[int, str] = {
0x0279: 'MT6797/MT6767',
0x0321: 'MT6735/T,MT8735A',
0x0326: 'MT6755/MT6750/M/T/S',
0x0335: 'MT6737M/MT6735G',
0x0337: 'MT6753',
0x0507: 'MT6759',
0x0551: 'MT6757/MT6757D',
0x0562: 'MT6799',
0x0571: 'MT0571',
0x0598: 'ELBRUS/MT0598',
0x0601: 'MT6750',
0x0633: 'MT6570/MT8321',
0x0688: 'MT6758',
0x0690: 'MT6763',
0x0699: 'MT6739/MT6731/MT8765',
0x0707: 'MT6768/MT6769',
0x0717: 'MT6761/MT6762/MT3369/MT8766B/MT8761/AC8259/AC8257',
0x0725: 'MT6779',
0x0766: 'MT6765/MT8768t',
0x0788: 'MT6771/MT8385/MT8183/MT8666',
0x0813: 'MT6785',
0x0816: 'MT6885/MT6883/MT6889/MT6880/MT6890',
0x0886: 'MT6873',
0x0907: 'MT6983',
0x0908: 'MT8696',
0x0930: 'MT8195 Chromebook',
0x0950: 'MT6891/MT6893',
0x0959: 'MT6877/MT6877V/MT8791N',
0x0989: 'MT6833',
0x0992: 'MT6880/MT6890 Modem',
0x0996: 'MT6853',
0x1066: 'MT6781',
0x1129: 'MT6855',
0x1172: 'MT6895',
0x1203: 'MT6897',
0x1208: 'MT6789/MT8781V',
0x1209: 'MT6835V/ZA',
0x1229: 'MT6886',
0x1236: 'MT6989W',
0x1296: 'MT6985',
0x1357: 'MT6991',
0x1375: 'MT6878',
0x1471: 'MT6993',
0x2523: 'MT2523',
0x2601: 'MT2601',
0x2625: 'MT2625',
0x3967: 'MT3967',
0x5932: 'MT5932',
0x6225: 'MT6225',
0x6226: 'MT6226',
0x6236: 'MT6236',
0x6238: 'MT6238',
0x6253: 'MT6253',
0x6255: 'MT6255',
0x6256: 'MT6256',
0x625a: 'MT625a',
0x6261: 'MT6261/MT2503',
0x6268: 'MT6268',
0x6270: 'MT6270',
0x6276: 'MT6276',
0x6280: 'MT6280',
0x6291: 'MT6291',
0x6516: 'MT6516',
0x6571: 'MT6571',
0x6572: 'MT6572',
0x6573: 'MT6573/MT6260',
0x6575: 'MT6575/MT8317',
0x6577: 'MT6577',
0x6580: 'MT6580',
0x6582: 'MT6582/MT6574/MT8382',
0x6583: 'MT6583/6589',
0x6592: 'MT6592/MT8392',
0x6595: 'MT6595',
0x6752: 'MT6752',
0x6795: 'MT6795',
0x6899: 'MT6899',
0x7682: 'MT7682',
0x7686: 'MT7686',
0x8127: 'MT8127/MT3367/AC8227L',
0x8135: 'MT8135',
0x8163: 'MT8163',
0x8167: 'MT8167/MT8516/MT8362',
0x8168: 'MT8168/MT6357',
0x8172: 'MT8173',
0x8176: 'MT8176',
0x8512: 'MT8512',
0x8518: 'MT8518 VoiceAssistant',
0x8590: 'MT8590/MT7683/MT8521/MT7623',
0x8695: 'MT8695',
}


#: hwcode -> популярные модели телефонов на этом процессоре (для подсказки)
POPULAR_MODELS: dict[int, str] = {
    0x0717: "Honor 8S, Honor 8C, Huawei Y6 (2019), Huawei Y5 (2019), Xiaomi Redmi 6A",
    0x0766: "Xiaomi Redmi 8A, Samsung Galaxy A10s, Nokia 2.4",
    0x0707: "Xiaomi Redmi Note 8, Xiaomi Redmi 9, Realme C11",
    0x0788: "OPPO F7, Realme 1, Nokia 5.1 Plus",
    0x0699: "Nokia 1, Honor 7A",
    0x0989: "Xiaomi Redmi Note 10 5G, POCO M3 Pro 5G",
    0x1066: "Xiaomi Redmi Note 11S",
}


def popular_models(hwcode: int) -> Optional[str]:
    """Известные популярные телефоны на этом процессоре (или None)."""
    return POPULAR_MODELS.get(hwcode)


def chip_name(hwcode: int) -> Optional[str]:
    """Return the SoC name for a hardware code, or None if unknown."""
    return CHIPS.get(hwcode)


def describe(hwcode: int) -> str:
    name = CHIPS.get(hwcode)
    return f"{name} (hwcode {hwcode:#06x})" if name else f"unknown SoC (hwcode {hwcode:#06x})"
