"""APRS-aseman kuuntelutaajuus kommentissa tai tilaviestissä (0.52.0b3; aprs.org/info/freqspec.txt).

Muoto "FFF.FFFMHz Tnnn +nnn": T/C = CTCSS (ilman desimaalia, T088 = 88,5 Hz), D = DCS, toistinväli kymmeninä kilohertseinä.
Lisäksi tunnistetaan vapaa teksti, jossa on MHz tai QRV/QRG taajuuden edellä. Vain amatöörialueet 28 MHz:stä ylöspäin;
APRS-taajuuksia ei pidetä kuuntelutaajuutena, koska niillä ei puhuta.
"""
from __future__ import annotations

import re

CTCSS = (670, 693, 719, 744, 770, 797, 825, 854, 885, 915, 948, 974, 1000, 1035, 1072, 1109, 1148, 1188, 1230, 1273, 1318, 1365, 1413,
         1462, 1514, 1567, 1598, 1622, 1655, 1679, 1713, 1738, 1773, 1799, 1835, 1862, 1899, 1928, 1966, 1995, 2035, 2065, 2107, 2181,
         2257, 2291, 2336, 2418, 2503, 2541)                      # kymmenesosina, kuten Hamlibissa
BANDS = ((28.0, 29.7), (50.0, 54.0), (70.0, 70.5), (144.0, 148.0), (219.0, 225.0), (420.0, 450.0), (902.0, 928.0), (1240.0, 1300.0))
APRS_HZ = {144_800_000, 144_390_000, 145_825_000, 432_500_000, 433_775_000, 439_912_500}       # muut maan mukaan (parse_freq: skip)
_SPEC = re.compile(r"(?<![\d.,])(\d{2,4})[.,](\d{2,6})\s?MHZ\b", re.I)
_WORD = re.compile(r"\b(?:QRV|QRG|QSY|LISTENING(?: ON)?|MONITORING|KUUNTELEN|KUULOLLA)\b[:\s@]{1,3}(\d{2,4})[.,](\d{3,6})(?![\d.,])", re.I)
_TONE = re.compile(r"^\s{0,2}([TCD])(\d{3})\b", re.I)
_SHIFT = re.compile(r"^\s{0,2}([+-])(\d{3})\b")


def ham_freq(hz: int) -> bool:
    return any(a * 1e6 <= hz <= b * 1e6 for a, b in BANDS)


def tone_of(n: int) -> int:
    """T088 → 885: kolme numeroa ilman desimaalia."""
    return next((t for t in CTCSS if t // 10 == n), 0)


def _hz(mhz: str, dec: str) -> int:
    """Kolme desimaalia ei riitä 12,5 kHz:n rasteriin: 145.612 ja 145.613 ovat 145,6125."""
    khz = int(dec[:3].ljust(3, "0"))
    if len(dec) == 3 and khz % 25 in (12, 13):
        return int(mhz) * 1_000_000 + khz // 25 * 25_000 + 12_500
    return int(mhz) * 1_000_000 + int(dec.ljust(6, "0"))


def parse_freq(text: str | None, skip=()) -> dict | None:
    """{"hz", "tone" (kymmenesosina, 0 = ei), "dcs", "sh" ("", "+", "-"), "of" (Hz)} tai None."""
    t = str(text or "")
    for rx in (_SPEC, _WORD):
        for m in rx.finditer(t):
            hz = _hz(m[1], m[2])
            if not ham_freq(hz) or hz in APRS_HZ or hz in skip:
                continue
            out = {"hz": hz, "tone": 0, "dcs": "", "sh": "", "of": 0}
            rest = t[m.end():]
            for _ in range(2):
                a, b = _TONE.match(rest), _SHIFT.match(rest)
                if a:
                    if a[1].upper() == "D":
                        out["dcs"] = a[2]
                    else:
                        out["tone"] = tone_of(int(a[2]))
                    rest = rest[a.end():]
                elif b:
                    if int(b[2]):
                        out["sh"], out["of"] = b[1], int(b[2]) * 10_000
                    rest = rest[b.end():]
            return out
    return None


def freq_text(hz: int, tone: int = 0) -> str:
    """Majakan kommentin alku: "145.500MHz T088 ". MHz-luku aina kolme numeroa, jotta radiot tunnistavat kentän."""
    khz = round(hz / 1000)
    return f"{khz // 1000:03d}.{khz % 1000:03d}MHz " + (f"T{tone // 10:03d} " if tone else "")
