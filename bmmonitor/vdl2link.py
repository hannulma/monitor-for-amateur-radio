"""VDL2-yhteyden omat kehykset (dumpvdl2): koneen paikka ja määräkenttä yhteyttä avattaessa, maa-asemat, kirjautuminen lennonjohtoon
ja sijaintiraportit lennonjohdolle (ADS-C, versio 2).

- XID, kone → maa-asema: "ac_location" (0,1 astetta, 1000 jalkaa) ja "dst_airport". Kaikki koneet eivät lähetä niitä.
- XID, maa-asema (GSIF): "nearest_airport_id", "airport_coverage" ja "gs_location".
- X.25/ATN, context management: lennon tunnus sekä lähtö- ja määräkenttä.
- X.25/ATN, "adsc_v2": koneen paikka, liike, sää ja seuraavat reittipisteet sekä lennonjohdon tilaus raporteista.
Kehyksissä ei ole koneen rekisteritunnusta, vain 24-bittinen osoite. Tiedot pysyvät muistissa ja tässä ohjelmassa."""
from __future__ import annotations

import re
import time
from collections import deque

AIRPORT = re.compile(r"[A-Z]{4}")
KEEP_S, MAX_AIR, MAX_GROUND = 3 * 3600, 400, 100
MAX_ROWS, SAME_S = 120, 120                # yhteysrivit listalle; toistettu sama tapahtuma pysyy samalla rivillä
XID_KIND = {"XID_CMD_LE": "LE", "XID_RSP_LE": "LE_R", "XID_CMD_HO": "HO", "XID_RSP_HO": "HO", "XID_CMD_LPM": "LPM", "XID_RSP_LPM": "LPM",
            "XID_CMD_LCR": "LCR", "XID_RSP_LCR": "LCR"}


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


def _val(d, key: str):
    """Mittaus {"val": 35000, "unit": "ft"} → luku tai None."""
    x = d.get(key) if isinstance(d, dict) else None
    x = x.get("val") if isinstance(x, dict) else x
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _dms(p) -> tuple[float, float] | None:
    """{"lat": {"deg", "min", "sec", "dir"}, "lon": …} → asteet."""
    try:
        la, lo = ((float(p[k]["deg"]) + float(p[k]["min"]) / 60 + float(p[k]["sec"]) / 3600) * (-1 if p[k]["dir"] in ("south", "west") else 1) for k in ("lat", "lon"))
    except (KeyError, TypeError, ValueError):
        return None
    return (round(la, 5), round(lo, 5)) if abs(la) <= 90 and abs(lo) <= 180 else None


def _hms(t) -> str:
    try:
        return f"{int(t['hour']):02d}:{int(t['min']):02d}:{int(t.get('sec') or 0):02d}"
    except (KeyError, TypeError, ValueError):
        return ""


def adsc(x25) -> dict | None:
    """ADS-C, versio 2: raportti {"lat", "lon", "alt", …} tai lennonjohdon tilaus {"request", "every"}. Kuittauksista None."""
    a = _dig(x25, "adsc_v2")
    if a is None:
        return None
    req = a.get("request_contract")
    if isinstance(req, dict):
        how = str(req.get("choice") or "").split("-")[0]
        rate = (_dig(req, "reporting_rate") or {}) if how == "periodic" else {}
        n = rate.get("val")
        return {"request": how, "every": f"{n:g} {rate.get('unit') or ''}".strip() if isinstance(n, (int, float)) else ""} if how else None
    r = _dig(a.get("adsc_report"), "report_data")
    loc = _dms(r.get("position")) if r else None
    if loc is None:
        return None
    gv, met = r.get("ground_vector") or {}, r.get("meteo_data") or {}
    wind = _dig(met.get("wind_speed"), "wind_speed") or {}
    out = {"lat": loc[0], "lon": loc[1], "alt": _val(r["position"], "alt"), "at": _hms((r.get("timestamp") or {}).get("time")), "trk": _val(gv, "ground_track"),
           "gs": _val(gv, "ground_speed"), "vr": _val(gv, "vertical_rate"), "wdir": _val(met, "wind_direction"), "wspd": wind.get("val"), "wunit": str(wind.get("unit") or ""),
           "temp": _val(met, "temperature"), "event": str((_dig(a["adsc_report"], "event_report") or {}).get("reported_event") or "")[:60], "c": r.get("contract_number")}
    wps = (r.get("extended_projected_profile") or {}).get("extended_waypoint_sequence")
    pts = [w.get("waypoint_data") for w in wps if isinstance(w, dict)] if isinstance(wps, list) else []
    out["route"] = [[str(w.get("waypoint_name"))[:12], _hms(w.get("eta"))] for w in pts if isinstance(w, dict) and w.get("waypoint_name")][:40]
    return {k: x for k, x in out.items() if x not in (None, "", [])}


def adsc_text(d: dict) -> str:
    """Raportti yhtenä rivinä: alkuperäisen viestin tilalla, koska raportti on siirretty bitteinä."""
    n = [d.get("at", "") and d["at"] + "Z", f"{abs(d['lat']):.4f}{'N' if d['lat'] >= 0 else 'S'} {abs(d['lon']):.4f}{'E' if d['lon'] >= 0 else 'W'}", f"{d['alt']:.0f} ft" if "alt" in d else "",
         f"{d['trk']:.0f}° {d['gs']:.0f} kt" if "trk" in d and "gs" in d else "", " ".join(w[0] for w in d.get("route", []))]
    return "ADS-C " + ", ".join(x for x in n if x)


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


def is_beacon(v) -> bool:
    """Maa-aseman oma säännöllinen lähetys (GSIF): kuuluu saman verran yötä päivää."""
    xid = ((v.get("avlc") or {}).get("xid") or {}) if isinstance(v, dict) and isinstance(v.get("avlc"), dict) else {}
    return isinstance(xid, dict) and xid.get("type") == "GSIF"


def event(v: dict, d: dict) -> dict | None:
    """Kehys → yhteysrivi listalle tai None. d = frame():n tiedot. Radioyhteyden kuittaukset ja tuntemattomat kehykset jäävät pois."""
    avlc = v["avlc"]
    xid, x25 = avlc.get("xid"), avlc.get("x25")
    k, more = XID_KIND.get(str(xid.get("type") or "")) if isinstance(xid, dict) else None, {}
    if isinstance(x25, dict):
        req = adsc(x25)
        if _dig(x25, "atn_context_mgmt_logon_request"):
            k = "LOGON"
        elif isinstance(_dig(x25, "cm_ground_message"), dict):
            c = str(_dig(x25, "cm_ground_message").get("choice") or "")
            k = {"cmLogonResponse": "LOGON_R", "cmContactRequest": "CONTACT"}.get(c)
            more = {"fac": str((_dig(x25, "atn_context_mgmt_contact_request") or {}).get("facility_designation") or "")[:8]} if k == "CONTACT" else {}
        elif req and "request" in req:
            k, more = "ADSC", req
    if not k:
        return None
    src, dst = avlc.get("src") or {}, avlc.get("dst") or {}
    up = str(src.get("type") or "").lower() == "ground station"
    ac, gs = (dst, src) if up else (src, dst)
    link = {"k": k, "gs": str(gs.get("addr") or "").upper()[:6], **{x: d[x] for x in ("lat", "lon", "alt", "dst", "dep") if not up and d.get(x) is not None}, **{x: y for x, y in more.items() if y}}
    try:
        mhz = round(float(v.get("freq")) / 1e6, 3)
    except (TypeError, ValueError):
        mhz = None
    return {"t": d["t"], "kind": "VDL2", "freq": mhz, "hex": str(ac.get("addr") or "").upper()[:6] if str(ac.get("type") or "").lower() == "aircraft" else "",
            "reg": "", "flight": d.get("flight", ""), "label": "", "text": "", "msgno": "", "up": up, "link": link}


class Links:
    def __init__(self):
        self.air: dict[str, dict] = {}
        self.gs: dict[str, dict] = {}
        self.events: deque[dict] = deque(maxlen=MAX_ROWS)
        self.pos: tuple | None = None                           # viimeksi lisätyn kehyksen koneen paikka: (osoite, tiedot)

    def add(self, v: dict) -> bool:
        """Lisää kehyksen tiedot. True, kun koneesta tai maa-asemasta selvisi jotain uutta."""
        self.pos = None
        f = frame(v)
        if f is None:
            return False
        kind, addr, d = f
        if kind == "air" and d.get("pt") and d.get("lat") is not None:
            self.pos = (addr, d)
        tbl, cap = (self.air, MAX_AIR) if kind == "air" else (self.gs, MAX_GROUND)
        old = tbl.pop(addr, None)
        if old and kind == "air" and d["t"] - old["t"] > KEEP_S:
            old = None                                          # kone on ehtinyt vaihtaa lentoa
        new = {**(old or {}), **d}
        tbl[addr] = new                                         # uusin viimeiseksi: vanhin poistuu ensin
        while len(tbl) > cap:
            tbl.pop(next(iter(tbl)))
        if kind == "gs" and ((v["avlc"].get("xid") or {}).get("type") == "GSIF"):
            new.update(gt=d["t"], gn=new.get("gn", 0) + 1, freq=v.get("freq"))          # aseman oma lähetys: yksi rivi asemaa kohti
        e = event(v, d)
        if e:
            same = next((x for x in self.events if x["hex"] == e["hex"] and x["link"]["k"] == e["link"]["k"] and x["link"]["gs"] == e["link"]["gs"] and x["up"] == e["up"] and abs(e["t"] - x["t"]) < SAME_S), None)
            if same:
                self.events.remove(same)
                e["link"] = {**same["link"], **e["link"], "n": same["link"].get("n", 1) + 1}
            self.events.appendleft(e)
        return bool(e) or any(new.get(k) != (old or {}).get(k) for k in ("lat", "lon", "dst", "dep", "flight", "apt"))

    def rows(self, names: dict) -> list[dict]:
        """Yhteysliikenne listalle: tapahtumat ja jokaisen maa-aseman viimeisin oma lähetys."""
        out = []
        for e in self.events:
            reg, flight, t = names.get(e["hex"], ("", "", 0))
            out.append({**e, "reg": reg, "flight": e["flight"] or (flight if abs(e["t"] - t) < KEEP_S else "")})
        for k, g in self.gs.items():
            if g.get("gt"):
                f = g.get("freq")
                out.append({"t": g["gt"], "kind": "VDL2", "freq": round(f / 1e6, 3) if isinstance(f, (int, float)) else None, "hex": "", "reg": "", "flight": "", "label": "", "text": "", "msgno": "", "up": True,
                            "link": {"k": "GSIF", "gs": k, "n": g["gn"], **{x: g[x] for x in ("lat", "lon", "cover") if g.get(x)}}})
        return out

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
        return sorted(({"id": k, **{x: y for x, y in d.items() if x not in ("gt", "gn", "freq")}} for k, d in self.gs.items() if now - d["t"] < KEEP_S), key=lambda d: -d["t"])
