"""DXCC-maat (ARRL:n DXCC-lista): kutsusta maa etuliitteen perusteella.

Aineisto: static/dxcc.json, tehty k0swe/dxcc-json -aineistosta (Apache-2.0, ks. static/dxcc.LICENSE.txt) työkalulla
tools/make_dxcc.py. Etuliite ei aina riitä (esim. TO = useita Ranskan alueita, poikkeuskutsut); silloin tunnistus on
paras arvaus. Tarkempi tieto ADIF-tiedoston tai LoTW:n DXCC-kentästä menee aina edelle.
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

_PATH = Path(__file__).with_name("static") / "dxcc.json"
# kutsun loppuliitteet, jotka eivät ole etuliitteitä (W1AW/P, OH2BEA/QRP …)
SUFFIXES = {"P", "M", "A", "B", "QRP", "QRPP", "LH", "J", "T", "R", "LGT", "N", "Q", "X", "Y", "Z"}
NO_ENTITY = {"MM", "AM"}           # meri- ja ilmailumobiili: ei DXCC-maata


@functools.lru_cache(maxsize=1)
def _data() -> tuple[dict, list]:
    rows = json.loads(_PATH.read_text(encoding="utf-8"))
    by_code = {r[0]: {"code": r[0], "name": r[1], "cont": r[2], "flag": r[3], "deleted": bool(r[4])} for r in rows}
    current = [(re.compile(r[5]), r[0]) for r in rows if not r[4] and r[5]]
    return by_code, current


def entity(code) -> dict | None:
    try:
        return _data()[0].get(int(code))
    except (TypeError, ValueError):
        return None


def count_current() -> int:
    return sum(1 for e in _data()[0].values() if not e["deleted"])


def prefix_part(call: str) -> str | None:
    """Kutsun osa, josta maa päätellään: DL/OH2BEA → DL, OH2BEA/P → OH2BEA, OH0/OH2BEA → OH0. None = /MM, /AM."""
    parts = [p for p in str(call or "").strip().upper().split("/") if p]
    if not parts:
        return None
    if parts[-1] in NO_ENTITY:
        return None
    cands = [p for p in parts if p not in SUFFIXES and not (len(p) == 1 and p.isdigit())]
    if not cands:
        return parts[0]
    if len(cands) == 1:
        return cands[0]
    return min(cands[:2], key=len)       # lyhyempi osa on etuliite (DL/OH2BEA, OH2BEA/DL)


@functools.lru_cache(maxsize=4096)
def lookup(call: str) -> int | None:
    """Kutsun DXCC-maan numero (ADIF DXCC) tai None."""
    p = prefix_part(call)
    if not p:
        return None
    raw = str(call or "").strip().upper()
    if p.startswith("SV") and raw.endswith("/A"):
        return 180                        # Athos-vuori: SV…/A
    if re.match(r"^R[A-Z]?1F", p):
        return 61                         # Frans Joosefin maa
    ru = re.match(r"^(?:R[A-Z]?|U[A-I])(\d)(.?)", p)
    if ru:                                # Venäjä: piirin numero ratkaisee (2F/2K Kaliningrad, 0/8/9 Aasia)
        d, nxt = ru.groups()
        return 126 if d == "2" and (nxt in ("F", "K") or p[:2] in ("UA", "RA")) else 15 if d in "089" else 54
    if p[0] in "M2":                      # Iso-Britannia: M- ja 2-alkuiset kuten G (MM = GM Skotlanti, 2E = Englanti)
        p = "G" + p[1:]
    ft = re.match(r"^FT\d([A-Z])", p)
    if ft:                                # Ranskan eteläiset alueet: FT5Z → FT/Z
        p = "FT/" + ft.group(1)
    best, bl = None, 0
    for rx, code in _data()[1]:
        m = rx.match(p)
        if m and m.end() > bl:
            best, bl = code, m.end()
    return best
