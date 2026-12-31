"""VDL2-yhteyden omat kehykset (dumpvdl2): koneen paikka ja määräkenttä yhteyttä avattaessa, maa-asemat ja kirjautuminen lennonjohtoon.

- XID, kone → maa-asema: "ac_location" (0,1 astetta, 1000 jalkaa) ja "dst_airport". Kaikki koneet eivät lähetä niitä.
- XID, maa-asema (GSIF): "nearest_airport_id", "airport_coverage" ja "gs_location".
- X.25/ATN, context management: lennon tunnus sekä lähtö- ja määräkenttä.
Kehyksissä ei ole koneen rekisteritunnusta, vain 24-bittinen osoite. Tiedot pysyvät muistissa ja tässä ohjelmassa."""
from __future__ import annotations

import re
import time

AIRPORT = re.compile(r"[A-Z]{4}")
KEEP_S, MAX_AIR, MAX_GROUND = 3 * 3600, 400, 100


def _airport(v) -> str:
    v = str(v or "").strip().upper()
    return v if AIRPORT.fullmatch(v) else ""


def _loc(v) -> tuple[float, float] | None:
    """Paikka {"lat", "lon"} tai None. Tuntematon paikka on asteikon ulkopuolella tai tasan nollassa."""
    try:
        lat, lon = round(float(v["lat"]), 1), round(float(v["lon"]), 1)
    except (KeyError, TypeError, ValueError):
        return None
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat or lon) else None


def _dig(d, key: str, depth: int = 0):
    """Ensimmäinen avaimen `key` sanakirja sisäkkäisistä protokollakerroksista."""
    if depth > 14 or not isinstance(d, dict):
        return None
    if isinstance(d.get(key), dict):
        return d[key]
    for v in d.values():
        r = _dig(v, key, depth + 1) if isinstance(v, dict) else None
        if r is not None:
            return r
    return None


def frame(v: dict) -> tuple[str, str, dict] | None:
    """dumpvdl2:n kehys → ("air" | "gs", osoite, tiedot) tai None. Tiedoissa on aina t (aika)."""
    avlc = v.get("avlc")
    if not isinstance(avlc, dict):
        return None
    src, dst = avlc.get("src") or {}, avlc.get("dst") or {}
    addr = str(src.get("addr") or "").upper()
    if not re.fullmatch(r"[0-9A-F]{6}", addr):
        return None
    t = float((v.get("t") or {}).get("sec") or time.time())
    xid = avlc.get("xid") if isinstance(avlc.get("xid"), dict) else {}
    par = {p["name"]: p.get("value") for p in xid.get("vdl_params") or [] if isinstance(p, dict) and p.get("name")}
    if str(src.get("type") or "").lower() == "ground station":
        d: dict = {"t": t}
        near = _airport(par.get("nearest_airport_id"))
        cover = AIRPORT.findall(str(par.get("airport_coverage") or "").upper())
        if near or cover:
            d["apt"], d["cover"] = near or cover[0], cover[:12]
        loc = _loc(par.get("gs_location"))
        if loc:
            d["lat"], d["lon"] = loc
        return "gs", addr, d
    d = {"t": t, "gnd": str(src.get("status") or "").lower() == "on ground"}
    if str(dst.get("type") or "").lower() == "ground station":
        d["gs"] = str(dst.get("addr") or "").upper()[:6]
    pos = par.get("ac_location")
    loc = _loc(pos.get("loc")) if isinstance(pos, dict) else None
    if loc:
        alt = pos.get("alt")
        d.update(lat=loc[0], lon=loc[1], pt=t, alt=alt if isinstance(alt, (int, float)) and 0 <= alt <= 60000 else None)
    if _airport(par.get("dst_airport")):
        d["dst"] = _airport(par["dst_airport"])
    cm = _dig(avlc.get("x25"), "atn_context_mgmt_logon_request")
    if cm:
        d.update({k: x for k, x in (("dep", _airport(cm.get("departure_airport"))), ("dst", _airport(cm.get("destination_airport"))),
                                    ("flight", re.sub(r"[^A-Z0-9]", "", str(cm.get("flight_id") or "").upper())[:8])) if x})
    return "air", addr, d


class Links:
    def __init__(self):
        self.air: dict[str, dict] = {}
        self.gs: dict[str, dict] = {}

    def add(self, v: dict) -> bool:
        """Lisää kehyksen tiedot. True, kun koneesta tai maa-asemasta selvisi jotain uutta."""
        f = frame(v)
        if f is None:
            return False
        kind, addr, d = f
        tbl, cap = (self.air, MAX_AIR) if kind == "air" else (self.gs, MAX_GROUND)
        old = tbl.pop(addr, None)
        if old and kind == "air" and d["t"] - old["t"] > KEEP_S:
            old = None                                          # kone on ehtinyt vaihtaa lentoa
        new = {**(old or {}), **d}
        tbl[addr] = new                                         # uusin viimeiseksi: vanhin poistuu ensin
        while len(tbl) > cap:
            tbl.pop(next(iter(tbl)))
        return any(new.get(k) != (old or {}).get(k) for k in ("lat", "lon", "dst", "dep", "flight", "apt"))

    def aircraft(self, names: dict, now: float | None = None) -> list[dict]:
        """Koneet, joista yhteyskehys kertoi paikan, määräkentän tai lennon; tunnus ja lento muista viesteistä."""
        now = now or time.time()
        out = []
        for hx, d in self.air.items():
            if now - d["t"] > KEEP_S or not any(d.get(k) for k in ("pt", "dst", "dep", "flight")):
                continue
            reg, flight, t = names.get(hx, ("", "", 0))
            out.append({"hex": hx, **d, "reg": reg, "flight": (flight if now - t < KEEP_S else "") or d.get("flight", "")})
        return out

    def ground(self, now: float | None = None) -> list[dict]:
        now = now or time.time()
        return sorted(({"id": k, **d} for k, d in self.gs.items() if now - d["t"] < KEEP_S), key=lambda d: -d["t"])
