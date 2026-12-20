"""Fintraffic Digitraffic: junat (rata.digitraffic.fi) sekä ajokeli ja kelikamerat (tie.digitraffic.fi).

- Junat: sijainnit /api/v1/train-locations.geojson/latest (koko Suomi, haetaan pyynnöstä enintään 10 s välein) ja
  junien tiedot GraphQL:llä currentlyRunningTrains (tyyppi, lähiliikenteen linja, liikennöitsijä, lähtö- ja pääteasema;
  enintään 5 min välein). Rajaus näytettävään alueeseen tehdään ohjelmassa.
- Ajokeli: tiesääasemat /api/weather/v2/stations (vrk:n välimuisti) ja lähimmän aseman mittaukset
  /api/weather/v2/stations/{id}/data (5 min välimuisti asemaa kohden). Liukkaus: keli kuura/lumi/jää/sohjo,
  varoitus Varo/Häly/Kuura tai kitka < 0,4.
- Kelikamerat: /api/weathercam/v1/stations (tunnin välimuisti); kuvat ladataan selaimeen suoraan
  weathercam.digitraffic.fi:stä.
Kaikki avoimia (CC BY 4.0), ei avainta. Haut tehdään vain, kun junataso tai autonäkymän ajokeli/kamerat ovat käytössä."""
from __future__ import annotations

import asyncio
import logging
import math
import time
from datetime import datetime

from .i18n import tr

log = logging.getLogger("bmmonitor.roadinfo")

RATA = "https://rata.digitraffic.fi/api"
TIE = "https://tie.digitraffic.fi/api"
CAM_IMG = "https://weathercam.digitraffic.fi/{}.jpg"
TRAIN_TTL = 10
META_TTL = 300
WX_STATIONS_TTL = 86400
WX_DATA_TTL = 300
CAM_TTL = 3600
WX_MAX_KM = 40
CATS = {"Long-distance": "long", "Commuter": "commuter", "Cargo": "cargo", "Shunting": "shunting",
        "Locomotive": "loco", "On-track machines": "machine", "Test drive": "test"}
GQL = ("{ currentlyRunningTrains { trainNumber departureDate commuterLineid trainType { name trainCategory { name } } "
       "operator { shortCode } first: timeTableRows(where: {type: {equals: \"DEPARTURE\"}}, take: 1) { station { name } } "
       "last: timeTableRows(where: {type: {equals: \"ARRIVAL\"}}, orderBy: {scheduledTime: DESCENDING}, take: 1) "
       "{ station { name } } } }")
SLIPPERY_KELI = {5, 6, 7, 9}          # kuura, lumi, jää, sohjo
SLIPPERY_WARN = {1, 2, 3}             # Varo, Häly, Kuura


def km(a_lat, a_lon, b_lat, b_lon) -> float:
    p = math.pi / 180
    x = (b_lon - a_lon) * p * math.cos((a_lat + b_lat) / 2 * p)
    y = (b_lat - a_lat) * p
    return 6371 * math.hypot(x, y)


def _iso(v) -> float | None:
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp() if v else None
    except ValueError:
        return None


def _station_name(n: str) -> str:
    """Asemanimet ovat muotoa "Helsinki asema" → "Helsinki"."""
    n = (n or "").strip()
    return n[:-6] if n.endswith(" asema") else n


def parse_trains(geo: dict, meta: dict[tuple, dict]) -> list[dict]:
    out = []
    for f in (geo or {}).get("features") or []:
        try:
            p = f["properties"]
            lon, lat = f["geometry"]["coordinates"][:2]
        except (KeyError, TypeError, ValueError):
            continue
        num = p.get("trainNumber")
        m = meta.get((num, p.get("departureDate"))) or meta.get((num, None)) or {}
        out.append({"num": num, "date": p.get("departureDate"), "lat": lat, "lon": lon, "speed": p.get("speed"),
                    "ts": _iso(p.get("timestamp")), "gps": bool(p.get("isGpsLocation", True)), **m})
    return out


def parse_meta(data: dict) -> dict[tuple, dict]:
    out = {}
    for t in ((data or {}).get("data") or {}).get("currentlyRunningTrains") or []:
        if not isinstance(t, dict):
            continue
        tt = t.get("trainType") or {}
        cat = CATS.get(((tt.get("trainCategory") or {}).get("name")) or "", "other")
        first = (t.get("first") or [{}])[0].get("station") or {} if t.get("first") else {}
        last = (t.get("last") or [{}])[0].get("station") or {} if t.get("last") else {}
        m = {"type": tt.get("name") or "", "cat": cat, "line": t.get("commuterLineid") or "",
             "op": ((t.get("operator") or {}).get("shortCode") or "").upper(),
             "from": _station_name(first.get("name")), "to": _station_name(last.get("name"))}
        out[(t.get("trainNumber"), t.get("departureDate"))] = m
        out.setdefault((t.get("trainNumber"), None), m)
    return out


def summarize_wx(values: list, lang: str = "fi") -> dict:
    """Tiesääaseman mittaukset → ajokelin tiivistelmä."""
    by = {v.get("name"): v for v in values or [] if isinstance(v, dict)}
    en = lang != "fi"

    def val(n):
        v = by.get(n)
        return v.get("value") if v else None

    def desc(n):
        v = by.get(n)
        if not v:
            return ""
        return (v.get("sensorValueDescriptionEn") if en else v.get("sensorValueDescriptionFi")) or ""
    keli, warn = val("KELI_1"), val("VAROITUS_1")
    kitka = val("KITKA1_LUKU") if val("KITKA1_LUKU") is not None else val("KITKA1")
    road = val("TIE_1")
    slippery = (keli is not None and int(keli) in SLIPPERY_KELI) or (warn is not None and int(warn) in SLIPPERY_WARN) \
        or (kitka is not None and 0 < kitka < 0.4) \
        or (road is not None and road <= 0 and keli is not None and int(keli) in (2, 3, 4, 8))
    times = [_iso(v.get("measuredTime")) for v in by.values() if v.get("measuredTime")]
    return {"air": val("ILMA"), "road": road, "keli": desc("KELI_1") if keli not in (None, 0) else "",
            "warn": desc("VAROITUS_1") if warn not in (None, 0) else "", "friction": kitka,
            "wind": val("KESKITUULI"), "gust": val("MAKSIMITUULI"), "wdir": val("TUULENSUUNTA"),
            "vis": val("NÄKYVYYS_KM"), "precip": desc("SATEEN_OLOMUOTO_PWDXX") or desc("SADE"),
            "dew": val("KASTEPISTE"), "slippery": bool(slippery), "measured": max([t for t in times if t] or [0]) or None}


class RoadInfo:
    def __init__(self, mon, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.trains: list[dict] = []
        self.trains_at = 0.0
        self.meta: dict[tuple, dict] = {}
        self.meta_at = 0.0
        self.wx_st: list[dict] = []
        self.wx_st_at = 0.0
        self.wx_data: dict[int, tuple[float, dict]] = {}
        self.cams: list[dict] = []
        self.cams_at = 0.0
        self.error: str | None = None
        self._lock = asyncio.Lock()

    def _headers(self) -> dict:
        from . import __version__
        return {"Digitraffic-User": f"MonitorForAmateurRadio/{__version__}", "Accept-Encoding": "gzip",
                "User-Agent": f"MonitorForAmateurRadio/{__version__}"}

    async def _get(self, url: str, timeout: int = 30):
        from .messaging import http_session
        async with http_session(timeout) as s:
            async with s.get(url, headers=self._headers()) as r:
                r.raise_for_status()
                return await r.json(content_type=None)

    async def _post(self, url: str, body: dict, timeout: int = 30):
        from .messaging import http_session
        async with http_session(timeout) as s:
            async with s.post(url, json=body, headers=self._headers()) as r:
                r.raise_for_status()
                return await r.json(content_type=None)

    # ---------- junat ----------
    async def trains_near(self, lat: float, lon: float, radius_km: float) -> list[dict]:
        now = time.time()
        if self.demo:
            return demo_trains(lat, lon)
        async with self._lock:
            if now - self.meta_at > META_TTL:
                self.meta_at = now
                try:
                    self.meta = parse_meta(await self._post(RATA + "/v2/graphql/graphql", {"query": GQL}))
                except Exception as e:  # noqa: BLE001
                    log.info("Junien tiedot: %s", e)
            if now - self.trains_at > TRAIN_TTL:
                self.trains_at = now
                try:
                    self.trains = parse_trains(await self._get(RATA + "/v1/train-locations.geojson/latest"), self.meta)
                    self.error = None
                except Exception as e:  # noqa: BLE001
                    from .messaging import friendly_error
                    self.error = tr("Junien sijainnit: {e}", e=friendly_error(e))
                    log.info("%s", self.error)
        out = []
        for t in self.trains:
            d = km(lat, lon, t["lat"], t["lon"])
            if d <= radius_km and t.get("cat") != "shunting" and (t.get("ts") or now) > now - 900:
                out.append({**t, "km": round(d, 1)})
        return out

    # ---------- ajokeli ----------
    async def _wx_stations(self):
        now = time.time()
        if now - self.wx_st_at < WX_STATIONS_TTL and self.wx_st:
            return
        self.wx_st_at = now
        d = await self._get(TIE + "/weather/v2/stations")
        st = []
        for f in d.get("features") or []:
            try:
                p = f["properties"]
                lon, lat = f["geometry"]["coordinates"][:2]
            except (KeyError, TypeError, ValueError):
                continue
            if p.get("collectionStatus") == "GATHERING":
                st.append({"id": int(p["id"]), "name": str(p.get("name") or ""), "lat": lat, "lon": lon})
        self.wx_st = st

    async def roadwx(self, lat: float, lon: float, lang: str = "fi") -> dict:
        if self.demo:
            return demo_wx(lang)
        try:
            await self._wx_stations()
            near = sorted(((km(lat, lon, s["lat"], s["lon"]), s) for s in self.wx_st), key=lambda x: x[0])[:3]
            for d, s in near:
                if d > WX_MAX_KM:
                    break
                cached = self.wx_data.get(s["id"])
                if not cached or time.time() - cached[0] > WX_DATA_TTL:
                    data = await self._get(f"{TIE}/weather/v2/stations/{s['id']}/data")
                    cached = (time.time(), data)
                    self.wx_data[s["id"]] = cached
                    if len(self.wx_data) > 50:
                        self.wx_data.pop(min(self.wx_data, key=lambda k: self.wx_data[k][0]))
                summ = summarize_wx(cached[1].get("sensorValues") or [], lang)
                if summ["air"] is None and summ["road"] is None:
                    continue                    # asemalla ei lämpötilamittauksia → seuraava
                name = s["name"].split("_", 1)[-1].replace("_", " ") if "_" in s["name"] else s["name"]
                road = s["name"].split("_", 1)[0] if "_" in s["name"] else ""
                return {"ok": True, "station": name, "roadnum": road, "km": round(d, 1), "lat": s["lat"], "lon": s["lon"], **summ}
            return {"ok": True, "station": None}
        except Exception as e:  # noqa: BLE001
            from .messaging import friendly_error
            return {"ok": False, "error": tr("Ajokeli: {e}", e=friendly_error(e))}

    # ---------- kelikamerat ----------
    async def cams_near(self, lat: float, lon: float, radius_km: float) -> list[dict]:
        if self.demo:
            return demo_cams(lat, lon)
        now = time.time()
        if now - self.cams_at > CAM_TTL or not self.cams:
            self.cams_at = now
            try:
                d = await self._get(TIE + "/weathercam/v1/stations")
                cams = []
                for f in d.get("features") or []:
                    try:
                        p = f["properties"]
                        lo, la = f["geometry"]["coordinates"][:2]
                    except (KeyError, TypeError, ValueError):
                        continue
                    pre = [x["id"] for x in p.get("presets") or [] if isinstance(x, dict) and x.get("inCollection")]
                    if p.get("collectionStatus") == "GATHERING" and pre:
                        cams.append({"id": p["id"], "name": str(p.get("name") or ""), "lat": la, "lon": lo, "presets": pre[:6]})
                self.cams = cams
            except Exception as e:  # noqa: BLE001
                log.info("Kelikamerat: %s", e)
        out = []
        for c in self.cams:
            d = km(lat, lon, c["lat"], c["lon"])
            if d <= radius_km:
                out.append({**c, "km": round(d, 1),
                            "imgs": [CAM_IMG.format(p) for p in c["presets"]]})
        out.sort(key=lambda c: c["km"])
        return out[:150]


def demo_trains(lat, lon) -> list[dict]:
    t = time.time()
    a = (t / 60) % 1
    return [{"num": 9, "date": "", "lat": lat + 0.05 + a * 0.2, "lon": lon + 0.1, "speed": 187, "ts": t, "gps": True,
             "type": "IC", "cat": "long", "line": "", "op": "VR", "from": "Helsinki", "to": "Joensuu", "km": 10.0},
            {"num": 9871, "date": "", "lat": lat - 0.03, "lon": lon - 0.05 + a * 0.1, "speed": 72, "ts": t, "gps": True,
             "type": "HL", "cat": "commuter", "line": "R", "op": "VR", "from": "Helsinki", "to": "Riihimäki", "km": 5.0},
            {"num": 3001, "date": "", "lat": lat + 0.08, "lon": lon - 0.12, "speed": 54, "ts": t, "gps": True,
             "type": "T", "cat": "cargo", "line": "", "op": "VR", "from": "Vuosaari", "to": "Kouvola", "km": 12.0}]


def demo_wx(lang: str = "fi") -> dict:
    t, fi = time.time(), lang == "fi"
    return {"ok": True, "station": "Espoo Nupuri", "roadnum": "vt1", "km": 3.2, "lat": 60.228, "lon": 24.596,
            "air": -2.4, "road": -1.1, "keli": "Kuura" if fi else "Frost", "warn": "Varo" if fi else "Caution", "friction": None, "wind": 3.1, "gust": 6.0, "wdir": 200,
            "vis": 8.5, "precip": "Pouta" if fi else "No precipitation", "dew": -3.0, "slippery": True, "measured": t - 240}


def demo_cams(lat, lon) -> list[dict]:
    return [{"id": "C01503", "name": "kt51_Inkoo", "lat": lat + 0.02, "lon": lon + 0.03, "presets": ["C0150301"], "km": 2.5,
             "imgs": [CAM_IMG.format("C0150301")]}]
