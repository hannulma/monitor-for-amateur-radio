"""Lentokoneet (ADS-B) APRS-kartalle.

Lähteet:
- adsb.fi (opendata.adsb.fi/api/v2/lat/{lat}/lon/{lon}/dist/{NM}) ja adsb.lol (api.adsb.lol/v2/…): koneet enintään
  250 NM (≈ 463 km) säteeltä, ADSBexchange v2 -muoto ("ac"-lista). adsb.fi: julkiset rajapinnat 1 pyyntö/s,
  henkilökohtainen ei-kaupallinen käyttö, lähdemaininta ja linkki vaaditaan. Haku 15 s välein.
- Radarcape (lähiverkossa: http://<laite>/aircraftlist.json) ja oma vastaanotin (dump1090-fa / readsb / tar1090:
  .../data/aircraft.json): kaikki antennin kuulemat koneet, säde suodatetaan ohjelmassa. Haku 5 s välein.
- SDR-tikku tässä koneessa (sdr.py): ohjelman käynnistämän dump1090:n aircraft.json levyltä, 3 s välein.

Oman vastaanottimen rinnalle voi valita verkon koneet (own_only = False, net = palvelu): molemmat haetaan omaan tahtiinsa
ja yhdistetään ICAO-tunnuksen mukaan. rf = kone on kuultu omalla vastaanottimella.

Koneita vain näytetään kartalla ja niistä voidaan hälyttää (hätäkoodit 7700, 7500 ja valinnaisesti 7600);
mitään ei lähetetä eteenpäin. Kotisijainti pyöristetään verkkopalveluiden pyynnöissä 0,1 asteeseen.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import random
import re
import time
from urllib.parse import urlsplit

from . import __version__, logquiet
from .acars import kinds
from .gpswatch import accuracy
from .i18n import tr
from .ranges import heard

log = logging.getLogger("bmmonitor.adsb")

SOURCES = ("adsbfi", "adsblol", "radarcape", "local", "sdr")
NET_URL = {"adsbfi": "https://opendata.adsb.fi/api/v2/lat/{lat}/lon/{lon}/dist/{nm}",
           "adsblol": "https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{nm}"}
SOURCE_NAME = {"adsbfi": "adsb.fi", "adsblol": "adsb.lol", "radarcape": "Radarcape", "local": "", "sdr": ""}
SOURCE_LINK = {"adsbfi": "https://globe.adsb.fi/?icao={hex}", "adsblol": "https://adsb.lol/?icao={hex}"}
TRAIL_MAX = 6 * 3600                 # jäljen enimmäispituus (s)
TRAIL_POINTS = 720
RADII = (25, 50, 100, 200, 450)
ALT_FILTERS = ("all", "lt3000", "lt1000", "gt6000")
NET_INTERVAL, LOCAL_INTERVAL, SDR_INTERVAL = 15, 5, 3
OWN = ("radarcape", "local", "sdr")
OWN_LEAD = 10               # s: oma havainto voittaa verkon, ellei se ole tätä enempää vanhempi
MAX_AGE = 120               # s: tätä vanhempi sijainti ei näy
EMERGENCY = {"7500": "hijack", "7600": "radio", "7700": "emergency"}
ALERT_HOLD = 3600           # sama kone ja koodi hälyttää enintään kerran tunnissa
FT, KT = 0.3048, 1.852
DEFAULT_ADSB = {
    "enabled": False,        # lentokonetaso päällä (kartan tasovalinta)
    "source": "adsbfi",
    "own_only": True,        # oma vastaanotin lähteenä: vain sen kuulemat koneet; False = myös verkon koneet
    "msg_pos": True,         # myös koneet, joiden paikka on kuultu viesteissä (ACARS/VDL2)
    "net": "adsbfi",         # palvelu, josta verkon koneet haetaan oman vastaanottimen rinnalle
    "url": "",               # Radarcape / oma vastaanotin: osoite lähiverkossa
    "km": 100,
    "alt": "all",            # korkeussuodatin
    "msg_rows": 0,           # viimeisimmät ACARS/VDL2-viestit kartan alareunassa: 0 = ei näytetä, 1–3 riviä
    "msg_hide": ["ack"],     # viestilajit, joita ei näytetä kartalla (acars.KINDS)
    "hide_ground": True,
    "labels": True,          # tunnus, tyyppi ja korkeus symbolin vieressä (zoomilla)
    "icon": "normal",        # kuvakkeiden koko: small / normal / large
    "alert": False,          # hälytys squawk 7700 / 7500
    "alert_7600": False,
    "sms": False,            # hälytys myös radioon
}


def normalize_adsb(new: dict, old: dict) -> dict:
    out = {**DEFAULT_ADSB, **(old or {})}
    for k in ("enabled", "hide_ground", "labels", "alert", "alert_7600", "sms", "own_only", "msg_pos"):
        if k in new:
            out[k] = bool(new[k])
    if "source" in new:
        if new["source"] not in SOURCES:
            raise ValueError(tr("Virheellinen valinta"))
        out["source"] = new["source"]
    if "net" in new:
        if new["net"] not in NET_URL:
            raise ValueError(tr("Virheellinen valinta"))
        out["net"] = new["net"]
    if "msg_rows" in new:
        if new["msg_rows"] not in (0, 1, 2, 3) or isinstance(new["msg_rows"], bool):
            raise ValueError(tr("Virheellinen valinta"))
        out["msg_rows"] = new["msg_rows"]
    if "msg_hide" in new:
        out["msg_hide"] = kinds(new["msg_hide"])
    if "icon" in new:
        if new["icon"] not in ("small", "normal", "large"):
            raise ValueError(tr("Virheellinen valinta"))
        out["icon"] = new["icon"]
    if "alt" in new:
        if new["alt"] not in ALT_FILTERS:
            raise ValueError(tr("Virheellinen valinta"))
        out["alt"] = new["alt"]
    if "km" in new:
        try:
            km = int(new["km"])
        except (TypeError, ValueError):
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["km"])) from None
        if km not in RADII:
            raise ValueError(tr("Sallitut arvot: {v}", v=", ".join(map(str, RADII))))
        out["km"] = km
    if "url" in new:
        out["url"] = local_url(new["url"], out["source"]) if str(new["url"] or "").strip() else ""
    return out


def local_url(u: str, source: str) -> str:
    """Radarcapen tai oman vastaanottimen osoite: pelkkä laitenimi/IP täydennetään oletuspolulla."""
    u = str(u or "").strip()
    if not u:
        return ""
    if "://" in u and not re.match(r"^https?://", u, re.I):
        raise ValueError(tr("Virheellinen osoite: {x}", x=u))
    if not re.match(r"^https?://", u, re.I):
        u = "http://" + u
    p = urlsplit(u)
    if not p.hostname or p.username or p.password or p.scheme.lower() not in ("http", "https"):
        raise ValueError(tr("Virheellinen osoite: {x}", x=u))
    if p.path in ("", "/"):
        u = u.rstrip("/") + ("/aircraftlist.json" if source == "radarcape" else "/data/aircraft.json")
    return u[:300]


def _dist_km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


def _bearing(a, b) -> int:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return round(math.degrees(math.atan2(y, x))) % 360


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _s(v, n=12) -> str:
    return re.sub(r"[^\w\- ]", "", str(v or "")).strip()[:n]


# Konetyypit kuvakkeita varten: ensisijaisesti ADS-B:n emitter category, muuten ICAO-tyyppitunnus.
HEAVY_RE = re.compile(r"^(A3[3-5]\d|A3[3-5]N|A388|A3ST|B74\w|B76\w|B77\w|B78\w|IL96|IL76|A124|A225|MD11|DC10|L101|C5M?|C17|K35R|A400|B52)$")
TURBOPROP_RE = re.compile(r"^(AT[4-7]\d|DH8[A-D]|DHC[67]|ATP|SF34|SB20|F50|JS3[12]|JS41|D328|E120|C130|C30J|AN2[46]|AN32|L410|BE20|BE30|BE35|BE9L|BE99|B190|B350|PC12|PC6T|PC21|C208|TBM\d|P180|SW4|C212|CN35|M28|DO28)$")
HELI_RE = re.compile(r"^(EC\d\d|H1[2-7]\d|H160|AS3[25]\d?|AS50|AS55|AS65|R22|R44|R66|B06|B407|B412|B429|B505|A109|A119|A139|A149|A169|A189|AW\d+|S76|S92|UH\d+|NH90|MI8|MI17|K32|BK17|EXPL|H500|MD52|MD60|G2CA|CABR)$")
LIGHT_RE = re.compile(r"^(C1\d\d|C2\d\d|C3\d\d|PA\d\d|P28\w|P32\w|DA\d\d|DV20|SR2\d|M20\w|BE3[36]|BE23|BE24|BE76|RV\d+|PK23|TB\d\d|AA5|C42|WT9|ULAC|GLID|PIVI|EV97|SIRA|ZLIN|Z\d\d\d|SAVG|ECHO|ATEC|TOBA|D2\d\d|J3|CH\d\d|DR\d\d\d?|ROBI)$")


def aircraft_kind(cat: str, typ: str) -> str:
    """heavy / jet / turboprop / heli / light / glider / other (kuvakkeen muoto ja koko)."""
    t = (typ or "").upper()
    if cat == "A7" or HELI_RE.match(t):
        return "heli"
    if cat in ("B1", "B4") or t in ("GLID",):
        return "glider" if cat == "B1" or t == "GLID" else "light"
    if HEAVY_RE.match(t) or cat == "A5":
        return "heavy"
    if TURBOPROP_RE.match(t):
        return "turboprop"
    if cat == "A1" or LIGHT_RE.match(t):
        return "light"
    if cat in ("A2", "A3", "A4", "A6") or t:
        return "jet"
    return "other"


def parse_aircraft(a: dict, now: float) -> dict | None:
    """Yksi kone ADSBexchange v2- / readsb- / dump1090-muodosta tai Radarcapen aircraftlist.json-muodosta →
    yhtenäinen tietue (korkeus metreinä, nopeus km/h, nousu m/s)."""
    if not isinstance(a, dict):
        return None
    hx = _s(a.get("hex") or a.get("icao"), 7).lower().lstrip("~")
    lat, lon = _f(a.get("lat")), _f(a.get("lon"))
    if not re.fullmatch(r"[0-9a-f]{6}", hx) or lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180:
        return None
    cat = _s(a.get("category") or a.get("cat"), 2).upper()
    if cat.startswith("C"):                 # maa-ajoneuvot ja esteet (C0–C7, esim. "TWR"), eivät lentokoneita
        return None
    alt = a.get("alt_baro", a.get("alt"))
    ground = alt == "ground" or bool(a.get("gda") == "G") or a.get("ground") is True
    alt_ft = None if ground else _f(alt if alt is not None else a.get("alt_geom"))
    gs = _f(a.get("gs", a.get("spd")))
    vr = _f(a.get("baro_rate", a.get("geom_rate", a.get("vrt"))))
    seen = _f(a.get("seen_pos", a.get("seen")))
    heard = _f(a.get("seen"))                            # mikä tahansa viesti: usein tuoreempi kuin sijainti
    heard = seen if heard is None else heard
    sq = _s(a.get("squawk", a.get("squ")), 4)
    sq = sq if re.fullmatch(r"[0-7]{4}", sq) else ""
    return {"hex": hx, "lat": round(lat, 5), "lon": round(lon, 5),
            "call": _s(a.get("flight", a.get("fli")), 8).replace(" ", ""),
            "reg": _s(a.get("r", a.get("reg")), 10), "type": _s(a.get("t", a.get("typ")), 4).upper(), "cat": cat,
            "kind": aircraft_kind(cat, _s(a.get("t", a.get("typ")), 4)),
            "desc": _s(a.get("desc"), 40), "ground": ground,
            "alt_m": round(alt_ft * FT) if alt_ft is not None else None,
            "fl": round(alt_ft / 100) if alt_ft is not None else None,
            "kmh": round(gs * KT) if gs is not None else None, "kt": round(gs) if gs is not None else None,
            "track": _heading(a),
            "vr_ms": round(vr * FT / 60, 1) if vr is not None else None, "vr_fpm": round(vr) if vr is not None else None,
            "squawk": sq, "emergency": EMERGENCY.get(sq, ""),
            **accuracy(a),                                # koneen oma ilmoitus paikan tarkkuudesta (GPS-häiriöiden kooste)
            "ts": now - seen if seen is not None and 0 <= seen < 3600 else now,
            "heard": now - heard if heard is not None and 0 <= heard < 3600 else now}


def _heading(a: dict) -> int | None:
    """Kulkusuunta; maassa koneet lähettävät usein vain nokan suunnan (true/mag/nav_heading) ilman tracka."""
    for k in ("track", "trk", "true_heading", "mag_heading", "nav_heading", "calc_track"):
        v = _f(a.get(k))
        if v is not None:
            return round(v) % 360
    return None


def parse_list(data, now: float) -> list[dict]:
    if isinstance(data, dict):
        rows = data.get("ac") or data.get("aircraft") or data.get("aircraftlist") or []
    else:
        rows = data or []
    out = []
    for a in rows if isinstance(rows, list) else []:
        r = parse_aircraft(a, now)
        if r:
            out.append(r)
    return out


def merge(own: list[dict], net: list[dict]) -> list[dict]:
    """Oman vastaanottimen ja verkon koneet yhdeksi listaksi. Verkko täydentää puuttuvat tiedot (rekisteritunnus, tyyppi)."""
    by = {a["hex"]: {**a, "net": True} for a in net}
    for a in own:
        n = by.get(a["hex"])
        if n is None:
            by[a["hex"]] = {**a, "rf": True}
            continue
        first, second = (a, n) if a["ts"] >= n["ts"] - OWN_LEAD else (n, a)
        out = {**second, **{k: v for k, v in first.items() if v is not None and v != ""}, "heard": a["heard"], "rf": True, "net": True}
        out.update(kind=aircraft_kind(out.get("cat") or "", out.get("type") or ""), emergency=EMERGENCY.get(out.get("squawk") or "", ""))
        if out.get("ground"):
            out.update(alt_m=None, fl=None)
        by[a["hex"]] = out
    return list(by.values())


def alt_ok(a: dict, f: str) -> bool:
    if f == "all":
        return True
    m = a.get("alt_m")
    if a.get("ground"):
        return f in ("lt3000", "lt1000")
    if m is None:
        return False
    return {"lt3000": m < 3000, "lt1000": m < 1000, "gt6000": m > 6000}[f]


class AdsbFeed:
    """Lentokoneet valitulta säteeltä kotisijainnista."""

    def __init__(self, mon, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.planes: dict[str, dict] = {}
        self.trails: dict[str, list[tuple[float, float, float]]] = {}      # hex → [(ts, lat, lon)] jälkeä varten
        self.last_track: dict[str, tuple[int, float]] = {}
        self.state = {"ok": None, "error": None, "updated": None}
        self.alerted: dict[str, float] = {}
        self._wake = asyncio.Event()
        self._net: dict = {"rows": [], "at": 0.0, "err": None}      # verkon koneet oman vastaanottimen rinnalle
        self._net_task: asyncio.Task | None = None

    @property
    def cfg(self) -> dict:
        return self.mon.cfg["adsb"]

    def home(self):
        car = self.mon.car_center("planes") if hasattr(self.mon, "car_center") else None
        if car:
            return car              # autonäkymä: haetaan auton ympäriltä
        loc = self.mon.cfg["services"]["location"]
        return (loc["lat"], loc["lon"]) if loc.get("lat") is not None else None

    def wanted(self) -> bool:
        """Haku päällä: kartan taso päällä tai autonäkymä pyytää tätä tasoa."""
        return bool(self.cfg.get("enabled")) or bool(hasattr(self.mon, "car_center") and self.mon.car_center("planes"))

    def both(self) -> bool:
        """Oma vastaanotin ja verkko yhtä aikaa."""
        return self.cfg.get("source") in OWN and not self.cfg.get("own_only", True) and not self.demo

    def reconfigure(self):
        self.planes.clear()
        if self._net_task:
            self._net_task.cancel()
        self._net_task, self._net = None, {"rows": [], "at": 0.0, "err": None}
        self.state = {"ok": None, "error": None, "updated": None}
        self._wake.set()

    def _ua(self) -> str:
        return f"MonitorForAmateurRadio/{__version__}"

    def _url(self, home, src: str = "") -> str:
        src = src or self.cfg.get("source")
        if src in NET_URL:
            nm = min(250, math.ceil(self.cfg["km"] / KT))
            return NET_URL[src].format(lat=round(home[0], 1), lon=round(home[1], 1), nm=nm)
        if not self.cfg.get("url"):
            raise ValueError(tr("Aseta vastaanottimen osoite"))
        return self.cfg["url"]

    async def _fetch(self, home, src: str = "") -> list[dict]:
        src = src or self.cfg.get("source")
        if src == "sdr":
            return parse_list(await asyncio.to_thread(self.mon.sdr.aircraft), time.time())
        from .messaging import http_session, read_body
        async with http_session(20) as sess:
            async with sess.get(self._url(home, src), headers={"User-Agent": self._ua(), "Accept": "application/json"}) as r:
                if r.status != 200:
                    raise RuntimeError(f"HTTP {r.status}")
                raw = await read_body(r, 8_000_000)
        return parse_list(json.loads(raw.decode("utf-8", "replace")), time.time())

    def _net_start(self, home):
        """Verkon koneet taustalla, jotta hidas palvelu ei viivytä oman vastaanottimen tietoja."""
        wait = 60 if self._net["err"] else NET_INTERVAL
        if (self._net_task and not self._net_task.done()) or time.time() - self._net["at"] < wait:
            return

        async def go():
            net = self._net
            try:
                rows = await self._fetch(home, self.cfg["net"])
                net.update(rows=rows, err=None)
                logquiet.ok(log, "ADS-B verkko")
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                from .messaging import friendly_error
                net["err"] = friendly_error(e)
                logquiet.fail(log, "ADS-B verkko", logging.INFO, "ADS-B verkosta: %s", e)
            net["at"] = time.time()
        self._net_task = asyncio.create_task(go())

    async def _collect(self, home, src: str) -> tuple[list[dict], str]:
        """Koneet valituista lähteistä ja huomautus, jos toinen lähteistä ei vastaa."""
        if self.demo:
            return self._demo_rows(home, time.time()), ""
        if src not in OWN:
            return await self._fetch(home, src), ""
        if not self.both():
            return [{**a, "rf": True} for a in await self._fetch(home, src)], ""
        self._net_start(home)
        try:
            own, note = await self._fetch(home, src), ""
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            from .messaging import friendly_error
            if not self._net["rows"]:
                raise
            own, note = [], tr("Oma vastaanotin: {e}", e=friendly_error(e))
        fresh = time.time() - MAX_AGE
        return merge([a for a in own if a["ts"] >= fresh], self._net["rows"]), note or (tr("Verkko: {e}", e=self._net["err"]) if self._net["err"] else "")

    def apply(self, rows: list[dict], home, now: float | None = None, note: str = ""):
        """Uudet havainnot → koneet säteen sisällä (etäisyys ja suunta kotoa), hätäkoodien hälytykset."""
        now = now or time.time()
        km = self.cfg["km"]
        fresh, w, rw = {}, getattr(self.mon, "gpswatch", None), getattr(self.mon, "rxwatch", None)
        for a in rows:
            if now - a["ts"] > MAX_AGE:
                continue
            d = _dist_km(home, (a["lat"], a["lon"]))
            if a.get("rf") and rw:
                rw.plane(a["hex"], a["heard"])
            if a.get("rf") and a["heard"] - a["ts"] < 30:          # kuuluvuuskuvioon myös kartan säteen ulkopuolelta
                heard(self.mon, "adsb", a["hex"], a["lat"], a["lon"], a["ts"], 0 if a.get("ground") else a.get("alt_m"))
            gps = w.aircraft(a, now) if w else ""
            if d > km:
                continue
            if gps:
                a = {**a, "gps": gps}
            if a.get("track") is None and a["hex"] in self.last_track:
                a = {**a, "track": self.last_track[a["hex"]][0]}         # edellinen tunnettu suunta (esim. maassa)
            if a.get("track") is not None:
                self.last_track[a["hex"]] = (a["track"], now)
            fresh[a["hex"]] = {**a, "km": round(d, 1), "brg": _bearing(home, (a["lat"], a["lon"]))}
            tr = self.trails.setdefault(a["hex"], [])
            if not tr or tr[-1][0] < a["ts"] - 1:
                tr.append((a["ts"], a["lat"], a["lon"]))
                del tr[:-TRAIL_POINTS]
        self.planes = fresh
        cut = now - TRAIL_MAX
        self.trails = {k: v for k, v in self.trails.items() if v and v[-1][0] > cut}
        for v in self.trails.values():
            while v and v[0][0] < cut:
                v.pop(0)
        self.last_track = {k: v for k, v in self.last_track.items() if now - v[1] < 3600}
        self.state = {"ok": True, "error": None, "updated": now, "note": note}
        logquiet.ok(log, "ADS-B")
        self.check_alerts(now)
        self.mon.dirty = True

    def check_alerts(self, now: float):
        c = self.cfg
        if not c.get("alert") and not c.get("alert_7600"):
            return
        self.alerted = {k: v for k, v in self.alerted.items() if now - v < ALERT_HOLD}
        for a in self.planes.values():
            e = a.get("emergency")
            if not e or (e == "radio" and not c.get("alert_7600")) or (e != "radio" and not c.get("alert")):
                continue
            key = f"{a['hex']}|{a['squawk']}"
            if key in self.alerted:
                continue
            self.alerted[key] = now
            self._alert(a)

    def _alert(self, a: dict):
        what = {"hijack": tr("kaappaus"), "radio": tr("radioyhteys poikki"), "emergency": tr("hätätilanne")}[a["emergency"]]
        who = a.get("call") or a.get("reg") or a["hex"].upper()
        alt = tr("maassa") if a.get("ground") else (f"{a['alt_m']} m" if a.get("alt_m") is not None else "")
        title = tr("{c} squawk {s} ({w})", c=who, s=a["squawk"], w=what)
        body = ", ".join(x for x in (a.get("type") or "", alt, f"{round(a['km'])} km") if x)
        w = self.mon.watcher
        w.seq += 1
        w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": "adsb",
                             "service_title": tr("Lentokoneet"), "title": title,
                             "body": body + ". " + tr("Varmista tieto: koodi voi olla myös väärin asetettu."),
                             "level": "bad", "call": "", "tg": None, "via": ""})
        log.warning("Lentokone: %s %s", title, body)
        if self.cfg.get("sms"):
            self.mon.hub.announce("", f"{who} SQUAWK {a['squawk']} {alt} {round(a['km'])} km", source="adsb")
        self.mon.touch()

    # ---------------- demo ----------------
    def _demo_rows(self, home, now: float) -> list[dict]:
        rnd = random.Random(7)
        if not getattr(self, "_demo", None):
            self._demo = []
            types = [("FIN7KL", "OH-LWA", "A359", 11280, 480), ("SAS1734", "SE-ROK", "A20N", 10670, 455),
                     ("FIN3AC", "OH-LZF", "A321", 2900, 250), ("OHHEL", "OH-HPA", "EC35", 420, 110),
                     ("AY1069", "OH-LXK", "A320", 6400, 380), ("NOZ5RT", "LN-NIH", "B38M", 11890, 470),
                     ("OHCRS", "OH-CRS", "C172", 750, 95), ("DLH1MK", "D-AIZQ", "A320", 0, 0),
                     ("FDX22", "N851FD", "B77L", 12500, 490), ("FIN85R", "OH-ATN", "AT76", 5200, 270)]
            for i, (c, r, t, alt, kt) in enumerate(types):
                ang, dist = rnd.uniform(0, 2 * math.pi), rnd.uniform(0.1, 0.8) * self.cfg["km"]
                self._demo.append({"hex": f"46{i:04x}", "flight": c, "r": r, "t": t,
                                   "lat": home[0] + math.cos(ang) * dist / 111.0,
                                   "lon": home[1] + math.sin(ang) * dist / (111.0 * math.cos(math.radians(home[0]))),
                                   "alt_baro": "ground" if alt == 0 else round(alt / FT), "gs": kt,
                                   "track": rnd.uniform(0, 359), "baro_rate": rnd.choice([0, 0, 1216, -896]),
                                   "squawk": "7700" if c == "FIN3AC" else f"{rnd.randint(1, 7)}{rnd.randint(0, 7)}{rnd.randint(0, 7)}{rnd.randint(0, 7)}"})
        for p in self._demo:
            if p["gs"]:
                d = p["gs"] * KT / 3600 * LOCAL_INTERVAL
                p["lat"] += math.cos(math.radians(p["track"])) * d / 111.0
                p["lon"] += math.sin(math.radians(p["track"])) * d / (111.0 * math.cos(math.radians(p["lat"])))
            p["seen"] = 0
        return parse_list({"ac": self._demo}, now)

    async def run(self):
        while True:
            self._wake.clear()
            home = self.home()
            src = self.cfg.get("source")
            wait = SDR_INTERVAL if src == "sdr" and not self.demo else LOCAL_INTERVAL if (self.demo or src in ("radarcape", "local", "sdr")) else NET_INTERVAL
            if self.wanted() and home:
                try:
                    rows, note = await self._collect(home, src)
                    self.apply(rows, home, note=note)
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001
                    from .messaging import friendly_error
                    self.state = {"ok": False, "error": friendly_error(e), "updated": self.state.get("updated")}
                    self.mon.dirty = True
                    logquiet.fail(log, "ADS-B", logging.INFO, "ADS-B: %s", e)
                    wait = 5 if src == "sdr" else 60
            elif self.planes:
                self.planes.clear()
                self.mon.dirty = True
            try:
                await asyncio.wait_for(self._wake.wait(), wait)
            except asyncio.TimeoutError:
                pass

    def snapshot(self) -> dict:
        return {**self.state, "enabled": bool(self.cfg.get("enabled")), "source": self.cfg.get("source"),
                "count": len(self.planes), "own": sum(1 for a in self.planes.values() if a.get("rf")), "both": self.both(), "home": bool(self.home()),
                "emergencies": sum(1 for a in self.planes.values() if a.get("emergency"))}

    def trail_for(self, hx: str, minutes: int) -> list[list[float]]:
        cut = time.time() - minutes * 60
        return [[la, lo] for t, la, lo in self.trails.get(hx, []) if t >= cut]

    def plane_list(self, trail_min: int = 0) -> list[dict]:
        src = self.cfg.get("net") if self.both() else self.cfg.get("source")
        f = self.cfg.get("alt", "all")
        out = []
        for a in self.planes.values():
            if a.get("ground") and self.cfg.get("hide_ground") and not a.get("emergency"):
                continue
            if not a.get("emergency") and not alt_ok(a, f):
                continue
            item = {**a, "link": SOURCE_LINK[src].format(hex=a["hex"]) if src in SOURCE_LINK and (a.get("net") or not self.both()) else ""}
            if trail_min:
                item["trail"] = self.trail_for(a["hex"], trail_min)
            out.append(item)
        return out
