"""Junat, ajokeli ja kelikamerat. Suomi: Fintraffic Digitraffic, Ruotsi: Trafikverket (ajokeli ja kamerat).

- Junat: sijainnit /api/v1/train-locations.geojson/latest (koko Suomi, haetaan pyynnöstä enintään 10 s välein) ja
  junien tiedot GraphQL:llä currentlyRunningTrains (tyyppi, lähiliikenteen linja, liikennöitsijä, lähtö- ja pääteasema;
  enintään 5 min välein). Rajaus näytettävään alueeseen tehdään ohjelmassa.
- Ajokeli: tiesääasemat /api/weather/v2/stations (vrk:n välimuisti) ja lähimmän aseman mittaukset
  /api/weather/v2/stations/{id}/data (5 min välimuisti asemaa kohden). Liukkaus: keli kuura/lumi/jää/sohjo,
  varoitus Varo/Häly/Kuura tai kitka < 0,4.
- Kelikamerat: /api/weathercam/v1/stations (tunnin välimuisti); kuvat ladataan selaimeen suoraan
  weathercam.digitraffic.fi:stä.
Kaikki avoimia (CC BY 4.0), ei avainta. Haut tehdään vain, kun junataso tai autonäkymän ajokeli/kamerat ovat käytössä.

Ruotsi (Trafikverketin avoin rajapinta, CC0, ohjelman yhteinen avain vain valmiissa paketeissa):
- Kamerat: Camera (koko maa, tunnin välimuisti); kuvat selaimeen suoraan api.trafikinfo.trafikverket.se:stä ilman avainta.
- Ajokeli: WeatherMeasurepoint, koko maan asemat kerralla (5 min välimuisti), joten sijaintia ei lähetetä.
Maa päätellään sijainnista: rajan lähellä kysytään molemmilta ja lähin asema voittaa."""
from __future__ import annotations

import asyncio
import logging
import math
import re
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
# (nimiavaruus, versio): ensimmäinen toimiva muistetaan
TRV_CAMERA = (("road.infrastructure", "1.1"), ("Road.Infrastructure", "1.1"), ("road.infrastructure", "1"), ("", "1"))
TRV_WEATHER = (("Road.WeatherInfo", "2.1"), ("road.weatherinfo", "2.1"), ("", "2.1"), ("", "2"))
TRV_CAM_FIELDS = ("Id", "Name", "Description", "Direction", "CameraGroup", "Active", "Deleted", "Type", "Geometry.WGS84",
                  "PhotoUrl", "PhotoTime")
TRV_WX_FIELDS = ("Id", "Name", "Deleted", "Geometry.WGS84", "Observation.Sample", "Observation.Air.Temperature.Value",
                 "Observation.Air.Dewpoint.Value", "Observation.Air.VisibleDistance.Value", "Observation.Wind.Direction.Value",
                 "Observation.Wind.Speed.Value", "Observation.Aggregated30minutes.Wind.SpeedMax.Value",
                 "Observation.Weather.Precipitation", "Observation.Surface.Temperature.Value", "Observation.Surface.Ice",
                 "Observation.Surface.Snow", "Observation.Surface.Water", "Observation.Surface.Grip.Value")
TRV_IMG = "https://api.trafikinfo.trafikverket.se/"
TRV_RETRY = 900                       # epäonnistuneen haun jälkeen
WX_OLD = 3 * 3600                     # tätä vanhempaa mittausta ei näytetä
# maiden karkeat rajat (etelä, länsi, pohjoinen, itä): kumpaa palvelua kysytään
BOX = {"FI": ((59.3, 18.9, 70.2, 31.7),), "SE": ((55.2, 10.8, 64.2, 21.0), (64.2, 11.9, 69.2, 24.3)), "LT": ((53.9, 20.9, 56.5, 26.9),)}
LT_WX = "https://eismoinfo.lt/weather-conditions-service"      # Via Lietuva, CC BY 4.0: koko maan tiesääasemat
SLIPPERY_KELI = {5, 6, 7, 9}          # kuura, lumi, jää, sohjo
SLIPPERY_WARN = {1, 2, 3}             # Varo, Häly, Kuura


def km(a_lat, a_lon, b_lat, b_lon) -> float:
    p = math.pi / 180
    x = (b_lon - a_lon) * p * math.cos((a_lat + b_lat) / 2 * p)
    y = (b_lat - a_lat) * p
    return 6371 * math.hypot(x, y)


def near_country(cc: str, lat: float, lon: float, radius_km: float) -> bool:
    dy = radius_km / 111
    dx = dy / max(0.2, math.cos(math.radians(lat)))
    return any(s - dy <= lat <= n + dy and w - dx <= lon <= e + dx for s, w, n, e in BOX[cc])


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


# ---------- Ruotsi (Trafikverket) ----------
def _trv_items(data: dict, name: str) -> list[dict]:
    try:
        return [x for r in data["RESPONSE"]["RESULT"] for x in r.get(name) or [] if isinstance(x, dict)]
    except (KeyError, TypeError, AttributeError):
        return []


def _point(o: dict) -> tuple[float, float] | None:
    m = re.search(r"\(\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)", str((o.get("Geometry") or {}).get("WGS84") or ""))
    return (float(m.group(2)), float(m.group(1))) if m else None


def _true(v) -> bool | None:
    return None if v is None else v is True or str(v).lower() == "true"


def parse_trv_cams(data: dict) -> list[dict]:
    """Saman paikan kamerat (CameraGroup) yhdeksi: yksi merkki, monta kuvaa."""
    out: dict[tuple, dict] = {}
    for c in _trv_items(data, "Camera"):
        pos, url = _point(c), str(c.get("PhotoUrl") or "")
        if not pos or _true(c.get("Deleted")) or _true(c.get("Active")) is False or not url.startswith(TRV_IMG):
            continue
        key = (c.get("CameraGroup") or c.get("Id"), round(pos[0], 2), round(pos[1], 2))
        g = out.setdefault(key, {"id": str(c.get("Id") or ""), "name": str(c.get("Name") or c.get("Description") or ""), "lat": pos[0], "lon": pos[1],
                                 "imgs": [], "ts": _iso(c.get("PhotoTime")), "src": "Trafikverket",
                                 "flow": "flöde" in str(c.get("Type") or "").lower()})
        if len(g["imgs"]) < 6 and url not in g["imgs"]:
            g["imgs"].append(url)
    return list(out.values())


def summarize_trv_wx(p: dict) -> dict | None:
    """Trafikverketin mittauspiste → sama tiivistelmä kuin Suomen tiesääasemista. None = ei tuoretta mittausta."""
    o = p.get("Observation") or {}

    def val(*path):
        v = o
        for k in path:
            if isinstance(v, list):
                v = v[0] if v else None
            v = v.get(k) if isinstance(v, dict) else None
        if isinstance(v, dict):
            v = v.get("Value")
        return v

    def f(*path):
        try:
            return float(val(*path))
        except (TypeError, ValueError):
            return None
    t = _iso(val("Sample"))
    if not t or t < time.time() - WX_OLD:
        return None
    ice, snow, water = (_true(val("Surface", k)) for k in ("Ice", "Snow", "Water"))
    road, grip, vis = f("Surface", "Temperature"), f("Surface", "Grip"), f("Air", "VisibleDistance")
    keli = tr("Jäätä tiellä") if ice else tr("Lunta tiellä") if snow else tr("Märkä tie") if water \
        else tr("Kuiva tie") if water is False else ""
    precip = {"no": tr("Pouta"), "rain": tr("Vesisade"), "freezing_rain": tr("Jäätävä sade"), "snow": tr("Lumisade"),
              "sleet": tr("Räntäsade"), "yes": tr("Sadetta")}.get(str(val("Weather", "Precipitation") or "").lower(), "")
    return {"air": f("Air", "Temperature"), "road": road, "keli": keli, "warn": "", "friction": grip,
            "wind": f("Wind", "Speed"), "gust": f("Aggregated30minutes", "Wind", "SpeedMax"), "wdir": f("Wind", "Direction"),
            "vis": vis / 1000 if vis is not None else None, "precip": precip, "dew": f("Air", "Dewpoint"),
            "slippery": bool(ice or snow or (grip is not None and 0 < grip < 0.4) or (water and road is not None and road <= 0)),
            "measured": t}


def summarize_lt_wx(p: dict) -> dict | None:
    """Via Lietuvan tiesääasema → sama tiivistelmä kuin Suomesta ja Ruotsista. None = ei tuoretta mittausta."""
    def f(k):
        try:
            return float(p.get(k))
        except (TypeError, ValueError):
            return None
    t = f("surinkimo_data_unix")
    if not t or t < time.time() - WX_OLD:
        return None
    s, rain = str(p.get("kelio_danga") or "").lower(), str(p.get("krituliu_tipas") or "").lower()
    ice, snow = any(x in s for x in ("led", "plikled", "slid", "šerkšn")), any(x in s for x in ("snieg", "pažliug"))
    wet, road, grip, vis = "šlap" in s or "drėgn" in s, f("dangos_temperatura"), f("sukibimo_koeficientas"), f("matomumas")
    keli = tr("Jäätä tiellä") if ice else tr("Lunta tiellä") if snow else tr("Märkä tie") if "šlap" in s else tr("Kostea tie") if wet \
        else tr("Kuiva tie") if "saus" in s else ""
    precip = next((tr(v) for k, v in (("nėra", "Pouta"), ("šlapdrib", "Räntäsade"), ("lijundr", "Jäätävä sade"), ("snieg", "Lumisade"),
                                      ("liet", "Vesisade"), ("dulksn", "Sadetta")) if k in rain), "")
    return {"air": f("oro_temperatura"), "road": road, "keli": keli, "warn": "", "friction": grip, "wind": f("vejo_greitis_vidut"),
            "gust": f("vejo_greitis_maks"), "wdir": None, "vis": vis / 1000 if vis is not None else None, "precip": precip, "dew": f("rasos_taskas"),
            "slippery": bool(ice or snow or (grip is not None and 0 < grip < 0.4) or (wet and road is not None and road <= 0)), "measured": t}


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
        self.se_cams: list[dict] = []
        self.se_cams_at = 0.0
        self.se_wx: list[dict] = []
        self.se_wx_at = 0.0
        self.lt_wx: list = []
        self.lt_wx_at = 0.0
        self._trv_obj: dict[str, tuple] = {}            # objektityyppi → (toimiva nimiavaruus ja versio, kentät)
        self._trv_wait: dict[str, float] = {}
        self._trv_lock = asyncio.Lock()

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

    async def _trv(self, objecttype: str, cands: tuple, fields: tuple) -> list[dict] | None:
        """Trafikverketin kysely; None = avain puuttuu tai äskeinen virhe (uusi yritys TRV_RETRY:n kuluttua)."""
        from .keys import trafikverket_key
        from .services import trv_post, trv_request
        key = trafikverket_key()
        if not key or time.time() < self._trv_wait.get(objecttype, 0):
            return None
        known = self._trv_obj.get(objecttype)
        err: Exception | None = None
        for obj, inc in [known] if known else [(c, f) for f in (fields, ()) for c in cands]:     # viimeisenä ilman kenttärajausta
            try:
                d = await trv_post(trv_request(key, objecttype, obj, fields=inc, limit=10000))
                self._trv_obj[objecttype] = (obj, inc)
                return _trv_items(d, objecttype)
            except RuntimeError as e:                    # palvelin ei tunne versiota tai kenttää
                err = e
                log.info("Trafikverket %s %s %s: %s", objecttype, obj[0] or "-", obj[1], e)
            except Exception as e:  # noqa: BLE001       # yhteys tai avain: muista versioista ei ole apua
                err = e
                break
        self._trv_obj.pop(objecttype, None)
        self._trv_wait[objecttype] = time.time() + TRV_RETRY
        raise err or RuntimeError("Trafikverket")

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
        found, err = [], None
        for cc, get in (("FI", self._wx_fi), ("SE", self._wx_se), ("LT", self._wx_lt)):
            if near_country(cc, lat, lon, WX_MAX_KM):
                try:
                    r = await get(lat, lon, lang)
                    if r:
                        found.append(r)
                except Exception as e:  # noqa: BLE001
                    log.info("Ajokeli %s: %s", cc, e)
                    err = e
        if found:
            return min(found, key=lambda r: r["km"])
        if err:
            from .messaging import friendly_error
            return {"ok": False, "error": tr("Ajokeli: {e}", e=friendly_error(err))}
        return {"ok": True, "station": None}

    async def _wx_se(self, lat: float, lon: float, _lang: str) -> dict | None:
        async with self._trv_lock:                           # koko maa kerralla: auton sijaintia ei kerrota palvelimelle
            if time.time() - self.se_wx_at > WX_DATA_TTL:
                pts = await self._trv("WeatherMeasurepoint", TRV_WEATHER, TRV_WX_FIELDS)
                if pts is None:
                    return None
                self.se_wx, self.se_wx_at = pts, time.time()
        near = sorted(((km(lat, lon, *pos), p, pos) for p in self.se_wx if not _true(p.get("Deleted")) and (pos := _point(p))), key=lambda x: x[0])
        for d, p, pos in near:
            if d > WX_MAX_KM:
                break
            s = summarize_trv_wx(p)
            if s and (s["air"] is not None or s["road"] is not None):
                return {"ok": True, "station": str(p.get("Name") or ""), "roadnum": "", "km": round(d, 1), "lat": pos[0], "lon": pos[1],
                        "src": "Trafikverket", **s}
        return None

    async def _wx_lt(self, lat: float, lon: float, _lang: str) -> dict | None:
        if time.time() - self.lt_wx_at > WX_DATA_TTL:            # koko maa kerralla (noin 160 asemaa)
            self.lt_wx_at = time.time()
            self.lt_wx = await self._get(LT_WX)
        near = []
        for p in self.lt_wx if isinstance(self.lt_wx, list) else []:
            try:
                near.append((km(lat, lon, float(p["lat"]), float(p["lng"])), p))
            except (KeyError, TypeError, ValueError):
                continue
        for d, p in sorted(near, key=lambda x: x[0]):
            if d > WX_MAX_KM:
                break
            s = summarize_lt_wx(p)
            if s and (s["air"] is not None or s["road"] is not None):
                name = re.sub(r"\s+[A-Z]?\d+\s+[\d,.]+\s*$", "", str(p.get("irenginys") or "")) or str(p.get("pavadinimas") or "")
                return {"ok": True, "station": name, "roadnum": str(p.get("numeris") or ""), "km": round(d, 1),
                        "lat": float(p["lat"]), "lon": float(p["lng"]), "src": "Via Lietuva", **s}
        return None

    async def _wx_fi(self, lat: float, lon: float, lang: str) -> dict | None:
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
        return None

    # ---------- kelikamerat ----------
    async def cams_near(self, lat: float, lon: float, radius_km: float) -> list[dict]:
        if self.demo:
            return demo_cams(lat, lon)
        out = []
        if near_country("FI", lat, lon, radius_km):
            out += await self._cams_fi(lat, lon, radius_km)
        if near_country("SE", lat, lon, radius_km):
            out += await self._cams_se(lat, lon, radius_km)
        out.sort(key=lambda c: c["km"])
        return out[:150]

    async def _cams_se(self, lat: float, lon: float, radius_km: float) -> list[dict]:
        async with self._trv_lock:
            if time.time() - self.se_cams_at > CAM_TTL or not self.se_cams:
                try:
                    items = await self._trv("Camera", TRV_CAMERA, TRV_CAM_FIELDS)
                    if items is not None:
                        self.se_cams, self.se_cams_at = await asyncio.to_thread(parse_trv_cams, {"RESPONSE": {"RESULT": [{"Camera": items}]}}), time.time()
                        log.info("Ruotsin kamerat: %d paikkaa", len(self.se_cams))
                except Exception as e:  # noqa: BLE001
                    log.info("Ruotsin kamerat: %s", e)
        return [{**c, "km": round(d, 1)} for c in self.se_cams if (d := km(lat, lon, c["lat"], c["lon"])) <= radius_km]

    async def _cams_fi(self, lat: float, lon: float, radius_km: float) -> list[dict]:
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
        return out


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
