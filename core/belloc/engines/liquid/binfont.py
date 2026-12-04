"""Шрыфт гульні `fonts/<шрыфт>.binfont` у common.dat (Liquid Engine): загадзя
адмаляваны атлас гліфаў. Растарызатара TTF у гульні няма — бачныя толькі гліфы з
табліцы ў канцы файла:

  …атлас і іншае…
  u32 count
  count раз па 32 байты: 28 байт метрык і месца ў атласе, u16 code point (U+0000–FFFF),
                         u16 (не чапаем); запісы — па ўзрастанні code point
  12 байт хваста

У шрыфтах з кірыліцай для рускай няма І і Ў. Беларускія літары робяцца псеўданімамі
гліфаў, якія ўжо ёсць і выглядаюць так жа: І → лацінская I, Ў → Ŭ (U+016C). Новы запіс —
копія запісу-ўзору з іншым code point: атлас не мяняецца.
"""
from __future__ import annotations

import struct

TRAIL = 12
REC = 32
CP = 28

# беларуская літара → гліф, які маляваць замест яе
BEL_ALIASES = {0x0406: 0x0049, 0x0456: 0x0069, 0x040E: 0x016C, 0x045E: 0x016D}


def glyph_table(data: bytes) -> tuple[int, list[int]]:
    """Дзе ў файле табліца гліфаў (зрух u32 count) і яе code points."""
    end = len(data) - TRAIL
    for n in range(1, (end - 4) // REC + 1):
        pos = end - REC * n - 4
        if struct.unpack_from("<I", data, pos)[0] != n:
            continue
        cps = [struct.unpack_from("<H", data, pos + 4 + REC * i + CP)[0] for i in range(n)]
        if all(a < b for a, b in zip(cps, cps[1:])):
            return pos, cps
    raise SystemExit("binfont: табліца гліфаў не знойдзена")


def has_glyph(data: bytes, cp: int) -> bool:
    return cp in glyph_table(data)[1]


def add_aliases(data: bytes, aliases: dict[int, int] | None = None) -> tuple[int, bytes, list[int]]:
    """Псеўданімы гліфаў: вынік — (зрух, новы канец файла з гэтага зруху, дададзеныя
    code points). Файл = data[:зрух] + новы канец. Калі дадаваць няма чаго (літара ўжо
    ёсць або няма ўзору) — новы канец роўны старому і спіс пусты."""
    aliases = BEL_ALIASES if aliases is None else aliases
    pos, cps = glyph_table(data)
    recs = {cp: data[pos + 4 + REC * i:pos + 4 + REC * (i + 1)] for i, cp in enumerate(cps)}
    added = []
    for new, like in aliases.items():
        if new in recs or like not in recs:
            continue
        r = bytearray(recs[like])
        struct.pack_into("<H", r, CP, new)
        recs[new] = bytes(r)
        added.append(new)
    if not added:
        return pos, data[pos:], []
    body = b"".join(recs[cp] for cp in sorted(recs))
    return pos, struct.pack("<I", len(recs)) + body + data[len(data) - TRAIL:], added
