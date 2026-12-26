"""APRS-aseman laite tai ohjelma paketin tunnisteista (0.52.0b3).

Kohdekutsu (tocall, esim. APDW18 = Dire Wolf 1.8) kertoo laitteen. Mic-E-paketissa kohdekutsussa on leveysaste, joten tunniste on
kommentissa: uusissa laitteissa kaksi merkkiä lopussa ("_%" = Yaesu FTM-400DR), Kenwoodeissa merkki alussa ja lopussa.
Luettelo: github.com/aprsorg/aprs-deviceid, Hessu OH7LZB ja muut, CC BY-SA 2.0 (static/aprs-devices.json, tools/make_aprs_devices.py).
"""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path

log = logging.getLogger("bmmonitor.aprsdevice")
MICE_TYPES = "`'\x1c\x1d"
OWN = {"APZBMM": ("OH2BEA", "Monitor for Amateur Radio", "software")}        # oma tunniste, jota ei vielä ole luettelossa


@lru_cache(maxsize=1)
def _data() -> dict:
    try:
        d = json.loads((Path(__file__).parent / "static" / "aprs-devices.json").read_text("utf-8"))
    except (OSError, ValueError):
        log.warning("aprs-devices.json puuttuu tai ei kelpaa")
        return {"mice": {}, "legacy": [], "tocalls": []}
    pats = []
    for t, v in d["tocalls"].items():        # n = numero, ? = mikä tahansa merkki, * = mitä tahansa loppuun; täsmällisin ensin
        rx = "".join(r"\d" if c == "n" else "." if c == "?" else ".*" if c == "*" else re.escape(c) for c in t)
        pats.append((sum(c in "n?" for c in t) + 10 * t.count("*"), -len(t), re.compile(rx + r"\Z"), v))
    pats.sort(key=lambda p: p[:2])
    return {"mice": d["mice"], "legacy": sorted(d["legacy"], key=lambda x: not x[1]), "tocalls": pats}


@lru_cache(maxsize=2000)
def by_tocall(dest: str) -> tuple | None:
    d = dest.split("-")[0].upper()
    v = OWN.get(d) or next((tuple(v) for _, _, rx, v in _data()["tocalls"] if rx.match(d)), None)
    return None if v is None or v[1] in ("", "Unknown") else v


def mice_split(info: bytes) -> tuple[str, str, tuple | None]:
    """Mic-E-paketin kommentti ilman laitetunnistetta: (tyyppimerkki, kommentti, laite tai None)."""
    rest = info[9:].rstrip(b"\r\n").decode("utf-8", "replace")
    typ = rest[:1] if rest[:1] in tuple(" >]`'") else ""
    body = rest[len(typ):]
    if typ in ("`", "'") and body[-2:] in _data()["mice"]:
        return typ, body[:-2], tuple(_data()["mice"][body[-2:]])
    for p, s, *v in _data()["legacy"]:
        if typ == p and body.endswith(s):
            return typ, body[:-len(s)] if s else body, tuple(v)
    return typ, body, None


def identify(dest: str, info: bytes) -> tuple | None:
    """(valmistaja, malli, luokka) tai None, jos laite ei kerro itseään."""
    if not dest or not info:
        return None
    if chr(info[0]) in MICE_TYPES and len(info) >= 9:
        return mice_split(info)[2]
    return by_tocall(dest)


def name(d) -> str:
    """"Yaesu FTM-400DR"; valmistaja jää pois, jos se on jo mallin nimessä tai puuttuu."""
    v, m = d[0], d[1]
    return m if not v or v in ("Unknown", "Open Source", "OH2BEA") or m.lower().startswith(v.lower()) else f"{v} {m}".strip()
