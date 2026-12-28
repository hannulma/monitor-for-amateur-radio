"""AIS:n binääriviestien (tyypit 6 ja 8) sisältö selkokielen pohjaksi.

Kenttien paikat: IMO SN.1/Circ.289 (FI 19, 20, 22, 23, 26 ja 31) ja SN/Circ.236 (FI 11). Muista tunnetuista viesteistä
palautetaan vain laji. Palautettava sanakirja: what = laji (nimet static/js/02-valvonta.js:ssä) ja luetut tiedot;
puuttuvat ("ei saatavilla") arvot jätetään pois. Yksiköt: tuuli solmuina, näkyvyys meripeninkulmina, muut SI.
"""
from __future__ import annotations

NAMES = {2: "query", 3: "query", 4: "query", 5: "ack", 12: "cargo", 13: "fairway", 14: "tide", 15: "shipinfo", 16: "vts", 17: "vts",
         18: "clearance", 21: "shipwx", 24: "shipinfo", 25: "cargo", 27: "route", 28: "route", 32: "tide", 40: "persons"}
REPORT = 112               # FI 26: yhden anturitiedon pituus bitteinä
AREA = 87                  # FI 22 ja 23: yhden alueen pituus bitteinä


def _pos(b, lon_at: int, lat_at: int, lon_n: int = 25, div: float = 60000) -> dict:
    lon, lat = b.s(lon_at, lon_n), b.s(lat_at, lon_n - 1)
    if lon is None or lat is None or abs(lon / div) > 180 or abs(lat / div) > 90 or (not lon and not lat):
        return {}
    return {"lat": round(lat / div, 5), "lon": round(lon / div, 5)}


def _put(out: dict, key: str, v, top: int, scale: float = 1, add: float = 0, low: int | None = None):
    """Arvo talteen, jos se on sallitulla alueella (top = suurin kelvollinen raaka-arvo)."""
    if v is not None and v <= top and (low is None or v >= low):
        out[key] = round(v * scale + add, 2)


def _when(b, at: int) -> dict:
    d, h, m = b.u(at, 5), b.u(at + 5, 5), b.u(at + 10, 6)
    return {"day": d, "at": f"{h:02d}:{m:02d}"} if d and h is not None and h < 24 and m is not None and m < 60 else {}


def _wind(b, out: dict, at: int, top: int):
    _put(out, "wind", b.u(at, 7), top)
    _put(out, "gust", b.u(at + 7, 7), top)
    _put(out, "wdir", b.u(at + 14, 9), 359)


def _met31(b, p: int) -> dict:
    out = {"what": "met", **_pos(b, p, p + 25), **_when(b, p + 50)}
    _wind(b, out, p + 66, 126)
    _put(out, "temp", b.s(p + 98, 11), 600, 0.1, low=-600)
    _put(out, "hum", b.u(p + 109, 7), 100)
    _put(out, "press", b.u(p + 126, 9), 402, add=799)
    _put(out, "vis", b.u(p + 138, 7), 126, 0.1)
    _put(out, "level", b.u(p + 145, 12), 4000, 0.01, -10)
    _put(out, "wave", b.u(p + 220, 8), 251, 0.1)
    _put(out, "wavedir", b.u(p + 234, 9), 359)
    _put(out, "water", b.s(p + 270, 10), 500, 0.1, low=-100)
    return out


def _met11(b, p: int) -> dict:
    out = {"what": "met", **_pos(b, p + 24, p), **_when(b, p + 49)}
    _wind(b, out, p + 65, 126)
    _put(out, "temp", b.u(p + 97, 11), 1200, 0.1, -60)
    _put(out, "hum", b.u(p + 108, 7), 100)
    _put(out, "press", b.u(p + 125, 9), 400, add=800)
    _put(out, "vis", b.u(p + 136, 8), 250, 0.1)
    _put(out, "level", b.u(p + 144, 9), 400, 0.1, -10)
    _put(out, "wave", b.u(p + 216, 8), 251, 0.1)
    _put(out, "wavedir", b.u(p + 230, 9), 359)
    _put(out, "water", b.u(p + 266, 10), 600, 0.1, -10)
    return out


def _env26(b, p: int) -> list[dict]:
    """Anturitiedot asemittain (site)."""
    sites: dict[int, dict] = {}
    while p + REPORT <= len(b.b):
        kind, q = b.u(p, 4), p + 27
        out = sites.setdefault(b.u(p + 20, 7), {"what": "met", "site": b.u(p + 20, 7)})
        out.update(_when(b, p + 4))
        if kind == 0:
            out.update(_pos(b, q, q + 28, 28, 600000))
        elif kind == 1:
            name = b.t(q, 84)
            if name:
                out["station"] = name
        elif kind == 2:
            _wind(b, out, q, 121)
        elif kind == 3:
            _put(out, "level", b.s(q + 1, 16), 32767, 0.01, low=-32767)
        elif kind == 7:
            _put(out, "water", b.u(q + 30, 10), 600, 0.1, -10)
            _put(out, "wave", b.u(q + 50, 8), 246, 0.1)
            _put(out, "wavedir", b.u(q + 64, 9), 359)
        elif kind == 9:
            _put(out, "temp", b.s(q, 11), 600, 0.1, low=-600)
            _put(out, "vis", b.u(q + 16, 8), 241, 0.1)
            _put(out, "press", b.u(q + 37, 9), 402, add=799)
        p += REPORT
    return list(sites.values())


def _signal(b, p: int) -> dict:
    out = {"what": "signal", "station": b.t(p + 10, 120), **_pos(b, p + 130, p + 155)}
    s, nxt, h, m = b.u(p + 181, 5), b.u(p + 197, 5), b.u(p + 186, 5), b.u(p + 191, 6)
    if s:
        out["signal"] = s
    if nxt and h is not None and h < 24 and m < 60:
        out.update(next=nxt, at=f"{h:02d}:{m:02d}")
    return out


def _berth(b, p: int) -> dict:
    out = {"what": "berth", "station": b.t(p + 103, 120), **_pos(b, p + 223, p + 248)}
    _put(out, "length", b.u(p + 10, 9), 511, low=1)
    _put(out, "depth", b.u(p + 19, 8), 255, 0.1, low=1)
    mon, day = b.u(p + 30, 4), b.u(p + 34, 5)
    if mon and day and mon <= 12:
        out["date"] = f"{mon:02d}-{day:02d}"
        out.update(_when(b, p + 34))
    return out


def _area(b, p: int) -> dict:
    out = {"what": "area", "notice": b.u(p + 10, 7), **_when(b, p + 21)}
    mon, dur, text = b.u(p + 17, 4), b.u(p + 37, 18), []
    if mon and mon <= 12 and out.get("day"):
        out["date"] = f"{mon:02d}-{out['day']:02d}"
    if dur is not None and dur < 262143:
        out["minutes"] = dur
    q = p + 55
    while q + AREA <= len(b.b):
        shape = b.u(q, 3)
        if shape == 5:
            text.append(b.t(q + 3, 84))
        elif shape in (0, 1, 2) and "lat" not in out:
            out.update(_pos(b, q + 5, q + 30))
        q += AREA
    if any(text):
        out["text"] = " ".join(x for x in text if x)
    return out


def describe(b, t: int) -> list[dict]:
    """Viestin 6 tai 8 sisältö: yleensä yksi kohta, ympäristöviestissä (FI 26) yksi jokaista asemaa kohti."""
    at = 72 if t == 6 else 40
    dac, fi, p = b.u(at, 10), b.u(at + 10, 6), at + 16
    raw = {"what": "binary", "dac": dac, "fi": fi}
    if dac is None or fi is None:
        return [{"what": "binary"}]
    if dac == 200:                                           # sisävesiliikenne (UNECE)
        return [{"what": "inland"}]
    if dac in (235, 250) and fi == 10:
        return [{"what": "atonmon"}]
    if dac != 1:
        return [raw]
    if fi == 16 and t == 6:
        n = b.u(p, 13)
        return [{"what": "persons", **({"count": n} if n else {})}]
    full = {31: _met31, 11: _met11, 19: _signal, 20: _berth, 22: _area, 23: _area}.get(fi)
    if full and len(b.b) >= p + {31: 294, 11: 290, 19: 202, 20: 272}.get(fi, 55):
        return [full(b, p)]
    if fi == 26:
        return _env26(b, p) or [{"what": "met"}]
    return [{"what": NAMES[fi]}] if fi in NAMES else [raw]
