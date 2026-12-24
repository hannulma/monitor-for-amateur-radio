"""Tilauspalvelut: salamahälytys, säävaroitukset, avaruussää ja tieliikennetiedotteet.

Jokainen palvelu on erikseen päälle/pois kytkettävä. Uudet tapahtumat näkyvät
Hälytykset-listassa ja ilmoituksina, ja ne voi lähettää tekstiviestinä radioon.

Lähteet:
- Salamat:      FMI avoin data, WFS fmi::observations::lightning::simple
- Varoitukset:  FMI CAP-syöte https://alerts.fmi.fi/cap/feed/atom_fi-FI.xml
                tai MeteoAlarm https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-<maa>
                tai NWS (Yhdysvallat) https://api.weather.gov/alerts/active?point=<lat>,<lon>
                tai ECCC (Kanada) https://api.weather.gc.ca/collections/weather-alerts/items?bbox=…
- Revontulet:   FMI magnetometrit tai NOAA SWPC ovation_aurora_latest.json
- Avaruussää:   NOAA SWPC planetary_k_index_1m.json ja alerts.json
- Tieliikenne:  Digitraffic tie.digitraffic.fi/api/traffic-message/v2/<tyyppi> (v1 poistuu 13.4.2027)
                tai Trafikverket (Ruotsi) api.trafikinfo.trafikverket.se/v2/data.json, Situation 1.5 (CC0)
                tai Via Lietuva (Liettua) https://restrictions.eismoinfo.lt/ (CC BY 4.0)
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlencode
from datetime import datetime, timezone

from . import __version__
from .i18n import NOW_WORD, WEEKDAY_SHORT, bearing, dist, get_lang, num, tr
from .messaging import friendly_error, http_session
from . import satellites as sat

log = logging.getLogger("bmmonitor.services")

PROVINCES = ["Ahvenanmaa", "Etelä-Karjala", "Etelä-Pohjanmaa", "Etelä-Savo", "Kainuu", "Kanta-Häme",
             "Keski-Pohjanmaa", "Keski-Suomi", "Kymenlaakso", "Lappi", "Pirkanmaa", "Pohjanmaa",
             "Pohjois-Karjala", "Pohjois-Pohjanmaa", "Pohjois-Savo", "Päijät-Häme", "Satakunta",
             "Uusimaa", "Varsinais-Suomi"]
TRAFFIC_TYPES = {"TRAFFIC_ANNOUNCEMENT": "Liikennetiedotteet (onnettomuudet, häiriöt)",
                 "ROAD_WORK": "Tietyöt",
                 "WEIGHT_RESTRICTION": "Painorajoitukset",
                 "EXEMPTED_TRANSPORT": "Erikoiskuljetukset"}
COLORS = {"yellow": 1, "orange": 2, "red": 3}
# MeteoAlarmin maat (syötteen nimi -> näyttönimi). Syöte: meteoalarm-legacy-atom-<nimi>
MA_COUNTRIES = {"austria": "Itävalta", "belgium": "Belgia", "bosnia-herzegovina": "Bosnia ja Hertsegovina",
                "bulgaria": "Bulgaria", "croatia": "Kroatia", "cyprus": "Kypros", "czechia": "Tšekki",
                "denmark": "Tanska", "estonia": "Viro", "finland": "Suomi", "france": "Ranska", "germany": "Saksa",
                "greece": "Kreikka", "hungary": "Unkari", "iceland": "Islanti", "ireland": "Irlanti",
                "israel": "Israel", "italy": "Italia", "latvia": "Latvia", "lithuania": "Liettua",
                "luxembourg": "Luxemburg", "malta": "Malta", "moldova": "Moldova", "montenegro": "Montenegro",
                "netherlands": "Alankomaat", "republic-of-north-macedonia": "Pohjois-Makedonia", "norway": "Norja",
                "poland": "Puola", "portugal": "Portugali", "romania": "Romania", "serbia": "Serbia",
                "slovakia": "Slovakia", "slovenia": "Slovenia", "spain": "Espanja", "sweden": "Ruotsi",
                "switzerland": "Sveitsi", "ukraine": "Ukraina", "united-kingdom": "Iso-Britannia"}
MA_FEED = "https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-{}"

DEFAULT_SERVICES = {
    "location": {"lat": None, "lon": None, "label": ""},
    "lightning": {"enabled": False, "radius_km": 30, "cooldown_min": 30, "ground_only": False, "sms": False},
    "warnings": {"enabled": False, "source": "fmi", "country": "", "areas": [], "min_color": "yellow",
                 "traffic_weather": True, "sms": False},
    "space": {"enabled": False, "kp_threshold": 5, "forecasts": True, "flares": True, "sms": False},
    "aurora": {"enabled": False, "source": "fmi", "threshold_nt": 100, "min_prob": 10, "dark_only": True,
               "skip_overcast": False, "sms": False},
    "radiation": {"enabled": False, "source": "stuk", "threshold": 0.4, "radius_km": 100, "sms": False},
    "traffic": {"enabled": False, "source": "digitraffic", "use_location": True, "radius_km": 30, "provinces": [], "roads": [],
                "types": ["TRAFFIC_ANNOUNCEMENT"], "updates": False, "details": False, "sms": False},
    "satellites": {"enabled": False, "lead_min": 30, "min_el": 20, "alert_sats": [25544], "iss_visible": True,
                   "only_alerted": False, "sms": False},
}


# --------------------------------------------------------------------------
# Paikkatieto
# --------------------------------------------------------------------------
def locator_to_latlon(loc: str) -> tuple[float, float]:
    loc = loc.strip().upper()
    if not re.fullmatch(r"[A-R]{2}\d{2}([A-X]{2}(\d{2})?)?", loc):
        raise ValueError(tr("Virheellinen lokaattori (esim. KP20LE)"))
    lon = (ord(loc[0]) - 65) * 20 - 180
    lat = (ord(loc[1]) - 65) * 10 - 90
    lon += int(loc[2]) * 2
    lat += int(loc[3])
    w, h = 2.0, 1.0
    if len(loc) >= 6:
        w, h = 2 / 24, 1 / 24
        lon += (ord(loc[4]) - 65) * w
        lat += (ord(loc[5]) - 65) * h
    if len(loc) == 8:
        w, h = w / 10, h / 10
        lon += int(loc[6]) * w
        lat += int(loc[7]) * h
    return round(lat + h / 2, 5), round(lon + w / 2, 5)


def latlon_to_locator(lat: float, lon: float) -> str:
    lon += 180
    lat += 90
    s = chr(65 + int(lon // 20)) + chr(65 + int(lat // 10))
    s += str(int((lon % 20) // 2)) + str(int(lat % 10))
    s += chr(97 + int((lon % 2) * 12)) + chr(97 + int((lat % 1) * 24))
    return s[:4] + s[4:].upper()


def parse_location(text: str) -> tuple[float, float]:
    t = (text or "").strip()
    m = re.fullmatch(r"(-?\d+(?:[.,]\d+)?)\s*[,; ]\s*(-?\d+(?:[.,]\d+)?)", t)
    if m:
        lat, lon = float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError(tr("Koordinaatit eivät ole sallitulla alueella"))
        return lat, lon
    return locator_to_latlon(t)


def distance_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bearing_name(lat1, lon1, lat2, lon2) -> str:
    y = math.sin(math.radians(lon2 - lon1)) * math.cos(math.radians(lat2))
    x = (math.cos(math.radians(lat1)) * math.sin(math.radians(lat2)) -
         math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(math.radians(lon2 - lon1)))
    b = (math.degrees(math.atan2(y, x)) + 360) % 360
    return bearing(int((b + 22.5) // 45))


def point_in_polygon(lat, lon, poly: list[tuple[float, float]]) -> bool:
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        yi, xi = poly[i]
        yj, xj = poly[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def _iso_to_ts(s) -> float | None:
    if not s:
        return None
    try:
        s = str(s).replace("Z", "+00:00")
        if re.fullmatch(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(\.\d+)?", s):
            s += "+00:00"
        return datetime.fromisoformat(s.replace(" ", "T")).timestamp()
    except ValueError:
        return None


# --------------------------------------------------------------------------
class Service:
    name = ""
    title = ""
    interval = 300

    def __init__(self, hub: "ServiceHub"):
        self.hub = hub
        self.status: dict = {"checked": None, "error": None, "last_event": None}
        self.wake = asyncio.Event()
        self.primed = False

    @property
    def cfg(self) -> dict:
        return self.hub.cfg[self.name]

    @property
    def loc(self):
        loc = self.hub.cfg["location"]
        return (loc["lat"], loc["lon"]) if loc.get("lat") is not None else None

    def reset(self):
        """Asetukset muuttuivat – seuraava haku vain merkitsee nykytilan nähdyksi."""
        self.primed = False
        self.wake.set()

    async def run(self):
        while True:
            if self.cfg.get("enabled"):
                try:
                    await self.check()
                    self.status["error"] = None
                except Exception as e:  # noqa: BLE001
                    self.status["error"] = friendly_error(e)
                    log.warning("%s: %s", self.title, self.status["error"])
                self.status["checked"] = time.time()
                self.hub.touch()
                wait = self.interval
            else:
                wait = 5
            try:
                await asyncio.wait_for(self.wake.wait(), wait)
            except asyncio.TimeoutError:
                pass
            self.wake.clear()

    async def check(self):
        raise NotImplementedError

    def alert(self, title: str, body: str, sms_text: str, level: str = "info", extra: dict | None = None):
        self.status["last_event"] = time.time()
        self.hub.alert(self.name, title, body, sms_text if self.cfg.get("sms") else None, level, extra)


async def fetch_text(url: str, timeout=40, headers=None) -> str:
    async with http_session(timeout) as s:
        async with s.get(url, headers=headers or {}) as r:
            r.raise_for_status()
            return await r.text()


async def fetch_json(url: str, timeout=30, headers=None):
    return json.loads(await fetch_text(url, timeout, headers))


# --------------------------------------------------------------------------
# Salamahälytys
# --------------------------------------------------------------------------
class Lightning(Service):
    name = "lightning"
    title = "Salamahälytys"
    interval = 120
    WFS = "https://opendata.fmi.fi/wfs"

    def __init__(self, hub):
        super().__init__(hub)
        self.seen: dict[tuple, float] = {}
        self.strikes: list[dict] = []
        self.last_alert = 0.0
        self.last_alert_dist = None

    async def check(self):
        if not self.loc:
            raise ValueError(tr("Aseta oma sijainti"))
        lat, lon = self.loc
        r = float(self.cfg.get("radius_km") or 30)
        dlat = r / 111.0 + 0.05
        dlon = r / (111.0 * max(0.2, math.cos(math.radians(lat)))) + 0.05
        start = time.gmtime(time.time() - 3600)
        url = (f"{self.WFS}?service=WFS&version=2.0.0&request=getFeature"
               f"&storedquery_id=fmi::observations::lightning::simple&parameters=cloud_indicator"
               f"&starttime={time.strftime('%Y-%m-%dT%H:%M:%SZ', start)}"
               f"&bbox={lon - dlon:.4f},{lat - dlat:.4f},{lon + dlon:.4f},{lat + dlat:.4f}")
        xml = await fetch_text(url, 60)
        pts = re.findall(r"<gml:pos>([\d.\-]+) ([\d.\-]+)</gml:pos>\s*</gml:Point>\s*</BsWfs:Location>\s*"
                         r"<BsWfs:Time>([^<]+)</BsWfs:Time>\s*<BsWfs:ParameterName>cloud_indicator</BsWfs:ParameterName>"
                         r"\s*<BsWfs:ParameterValue>([^<]*)</BsWfs:ParameterValue>", xml)
        now = time.time()
        new, recent = [], []
        for la, lo, ts, cloud in pts:
            la, lo = float(la), float(lo)
            t = _iso_to_ts(ts) or now
            ground = cloud.strip() in ("0", "0.0")
            if self.cfg.get("ground_only") and not ground:
                continue
            d = distance_km(lat, lon, la, lo)
            if d > r:
                continue
            s = {"time": t, "lat": la, "lon": lo, "km": round(d, 1), "dir": bearing_name(lat, lon, la, lo),
                 "ground": ground}
            recent.append(s)
            key = (ts, la, lo)
            if key not in self.seen:
                self.seen[key] = now
                if self.primed and now - t < 1800:
                    new.append(s)
        self.seen = {k: v for k, v in self.seen.items() if now - v < 7200}
        self.strikes = sorted(recent, key=lambda s: -s["time"])[:50]
        self.status.update(count_60min=len(recent),
                           nearest=min(recent, key=lambda s: s["km"]) if recent else None,
                           latest=self.strikes[0] if self.strikes else None)
        if not self.primed:
            self.primed = True
            return
        if not new:
            return
        nearest = min(new, key=lambda s: s["km"])
        cooldown = float(self.cfg.get("cooldown_min") or 30) * 60
        closer = self.last_alert_dist is not None and nearest["km"] < self.last_alert_dist - 5
        if now - self.last_alert < cooldown and not closer:
            return
        self.last_alert = now
        self.last_alert_dist = nearest["km"]
        n15 = sum(1 for s in recent if now - s["time"] < 900)
        kind = tr("maasalama") if nearest["ground"] else tr("salama")
        km = dist(nearest["km"])
        txt = tr("Salama {km} {dir}, {n} iskua/15 min", km=km, dir=nearest["dir"], n=n15)
        self.alert(tr("⚡ {kind} {km} {dir}", kind=kind.capitalize(), km=km, dir=nearest["dir"]),
                   tr("{n} iskua 15 min aikana {r} säteellä", n=n15, r=dist(self.cfg.get("radius_km"))), txt, "bad")


# --------------------------------------------------------------------------
# Säävaroitukset (FMI CAP)
# --------------------------------------------------------------------------
CAP_NS = {"a": "http://www.w3.org/2005/Atom", "c": "urn:oasis:names:tc:emergency:cap:1.2"}


def parse_cap_feed(xml: str, lang: str = "fi") -> list[dict]:
    """Ilmatieteen laitoksen CAP-syöte. Jokaisessa varoituksessa on tekstit suomeksi, ruotsiksi ja englanniksi;
    muilla kielillä käytetään englantia. Tunniste on sama kaikilla kielillä."""
    want = {"fi": "fi-FI", "sv": "sv-FI"}.get(lang, "en-GB")
    root = ET.fromstring(xml)
    out = []
    for entry in root.findall("a:entry", CAP_NS):
        al = entry.find(".//c:alert", CAP_NS)
        if al is None:
            continue
        infos = al.findall("c:info", CAP_NS)
        if not infos:
            continue
        info = next((i for i in infos if (i.findtext("c:language", "", CAP_NS) or "").strip() == want), infos[0])
        g = lambda el, tag: (el.findtext(f"c:{tag}", default="", namespaces=CAP_NS) or "").strip()  # noqa: E731
        params = {p.findtext("c:valueName", "", CAP_NS): p.findtext("c:value", "", CAP_NS)
                  for p in info.findall("c:parameter", CAP_NS)}
        codes = [e.findtext("c:value", "", CAP_NS) for e in info.findall("c:eventCode", CAP_NS)]
        areas = []
        for a in info.findall("c:area", CAP_NS):
            polys = []
            for ptxt in [p.text or "" for p in a.findall("c:polygon", CAP_NS)]:
                pts = []
                for pair in ptxt.split():
                    try:
                        la, lo = pair.split(",")
                        pts.append((float(la), float(lo)))
                    except ValueError:
                        continue
                if len(pts) >= 3:
                    polys.append(pts)
            areas.append({"name": g(a, "areaDesc"), "polygons": polys})
        out.append({
            "id": g(al, "identifier"), "msgType": g(al, "msgType"), "references": g(al, "references"),
            "sent": _iso_to_ts(g(al, "sent")), "event": g(info, "event"), "code": codes[0] if codes else "",
            "severity": g(info, "severity"), "headline": g(info, "headline"), "description": g(info, "description"),
            "onset": _iso_to_ts(g(info, "onset")) or _iso_to_ts(g(info, "effective")),
            "expires": _iso_to_ts(g(info, "expires")), "color": params.get("color", ""), "areas": areas,
            "params": params,
        })
    return out


CAUSES = {"snow": "lumi", "sleet": "räntä", "snowOrSleet": "lumi/räntä", "rain": "sade", "heavyRain": "rankkasade",
          "freezingDrizzle": "jäätävä tihku", "freezingRain": "jäätävä sade", "waterOnIce": "vesi jään päällä",
          "snowDrift": "pyry", "blowingSnow": "pyry", "wind": "tuuli", "ice": "jää", "frost": "kuura",
          "hail": "rakeet", "thunderstorm": "ukkonen", "fog": "sumu", "slush": "sohjo", "blackIce": "musta jää",
          "frozenSlush": "jäätynyt sohjo", "snowAndIce": "lumi ja jää"}
EVENTS = {"Tuulivaroitus merelle": "tuuli merellä", "Tuulivaroitus maa-alueille": "tuuli", "Aallokkovaroitus": "aallokko",
          "Metsäpalovaroitus": "metsäpalo", "Ruohikkopalovaroitus": "ruohikkopalo", "Pakkasvaroitus": "pakkanen",
          "Hellevaroitus": "helle", "Tulvavaroitus": "tulva", "Ukkosvaroitus": "ukkonen", "Merivedenkorkeus": "merivesi",
          "Vedenkorkeusvaroitus merelle": "merivesi", "Sadevaroitus": "sade", "Lumivaroitus": "lumi",
          "UV-varoitus": "UV", "Jäätämisvaroitus merelle": "jäätäminen merellä"}
COLORFI = {"yellow": "Keltainen", "orange": "Oranssi", "red": "Punainen"}
WD = ["P", "KO", "I", "KA", "E", "LO", "L", "LU"]


def _clock(ts, lang: str) -> str:
    """Suomeksi '14' tai '14.30', muilla kielillä '14:00' ja '14:30'."""
    t = time.localtime(ts)
    if lang != "fi":
        return f"{t.tm_hour}:{t.tm_min:02d}"
    return f"{t.tm_hour}" if t.tm_min == 0 else f"{t.tm_hour}.{t.tm_min:02d}"


def _span(a, b, lang: str | None = None) -> str:
    """'nyt–24', 'to 14–pe 12', 'la 0–24', 'pe 8–17'; englanniksi 'now–24:00', 'Thu 14:00–Fri 12:00'.
    Keskiyöllä päättyvä = edellisen päivän 24."""
    if not a:
        return ""
    lang = lang or get_lang()
    wd = WEEKDAY_SHORT[lang]
    now = time.time()
    ta = time.localtime(a)
    start = NOW_WORD[lang] if a <= now + 60 else f"{wd[ta.tm_wday]} {_clock(a, lang)}"
    start_day = time.localtime(max(a, now)).tm_yday
    if not b:
        return start
    tb = time.localtime(b)
    if tb.tm_hour == 0 and tb.tm_min == 0:
        prev = time.localtime(b - 60)
        end_day, end_txt, end_wd = prev.tm_yday, "24" if lang == "fi" else "24:00", prev.tm_wday
    else:
        end_day, end_txt, end_wd = tb.tm_yday, _clock(b, lang), tb.tm_wday
    if end_day == start_day:
        return f"{start}–{end_txt}"
    return f"{start}–{wd[end_wd]} {end_txt}"


def short_warning(w: dict) -> str:
    """Ilmatieteen laitoksen varoitus suomeksi, esim. 'Keltainen liikennesää: lumi/räntä, to 14–pe 12 (30 %)'."""
    p = w.get("params") or {}
    ev = EVENTS.get(w.get("event", ""), re.sub(r"varoitus", "", (w.get("event") or "varoitus")).strip().lower() or "varoitus")
    head = f"{COLORFI.get(w.get('color'), '')} {ev}".strip()
    bits = []
    causes = [CAUSES.get(c) for c in (p.get("eventCause") or "").split()]
    causes = [c for c in causes if c]
    if causes:
        bits.append(" + ".join(dict.fromkeys(causes)))
    if p.get("windIntensity"):
        d = ""
        try:
            d = WD[int((float(p.get("windDirection", 0)) + 22.5) // 45) % 8] + " "
        except ValueError:
            pass
        bits.append(f"{d}{_qty(p['windIntensity'])} m/s")
    if p.get("waveHeight"):
        bits.append(f"aallot {_qty(p['waveHeight'])} m")
    for k, unit in (("temperature", "°C"), ("rainAmount", "mm"), ("snowAmount", "cm")):
        if p.get(k):
            bits.append(f"{_qty(p[k])} {unit}")
    span = _span(w.get("onset"), w.get("expires"), "fi")
    if span:
        bits.append(span)
    prob = p.get("probability")
    text = f"{head}: {', '.join(bits)}" if bits else head
    if prob and prob not in ("90", "100"):
        text += f" ({prob} %)"
    if w.get("msgType") == "Cancel":
        text = "POISTETTU: " + head
    return text


def parse_meteoalarm(xml: str) -> list[dict]:
    """MeteoAlarmin Atom-syöte: yksi entry per varoitus ja alue. Palauttaa varoitukset ryhmiteltyinä
    tunnisteen mukaan, alueina nimi, EMMA_ID ja mahdolliset monikulmiot."""
    ns = {"a": "http://www.w3.org/2005/Atom", "c": "urn:oasis:names:tc:emergency:cap:1.2"}
    root = ET.fromstring(xml)
    out: dict[str, dict] = {}
    for e in root.findall("a:entry", ns):
        g = lambda tag: (e.findtext(f"c:{tag}", default="", namespaces=ns) or "").strip()  # noqa: E731
        ident = g("identifier") or (e.findtext("a:id", "", ns) or "")
        title = (e.findtext("a:title", "", ns) or "").strip()
        m = re.match(r"(yellow|orange|red)\b", title, re.I)
        color = m.group(1).lower() if m else {"Severe": "orange", "Extreme": "red"}.get(g("severity"), "yellow")
        polys = []
        for p in e.findall("c:polygon", ns):
            pts = []
            for pair in (p.text or "").split():
                try:
                    la, lo = pair.split(",")
                    pts.append((float(la), float(lo)))
                except ValueError:
                    continue
            if len(pts) >= 3:
                polys.append(pts)
        emma, codes = "", []
        for gc in e.findall("c:geocode", ns):
            vn = next((x.text for x in gc if x.tag.endswith("valueName")), "")
            val = (next((x.text for x in gc if x.tag.split("}")[-1] == "value"), "") or "").strip()
            if val:
                codes.append(val)                         # muut tunnukset (NUTS3…) karttaa varten
            if vn == "EMMA_ID":
                emma = val
        w = out.setdefault(ident, {
            "id": ident, "msgType": g("message_type") or g("msgType") or "Alert", "references": "",
            "sent": _iso_to_ts(g("sent")), "event": g("event"), "code": "", "severity": g("severity"),
            "headline": re.sub(r"\s+-\s+[^-]*$", "", title) or g("event"), "description": "",
            "onset": _iso_to_ts(g("onset")) or _iso_to_ts(g("effective")), "expires": _iso_to_ts(g("expires")),
            "color": color, "areas": [], "params": {}})
        w["areas"].append({"name": g("areaDesc"), "emma": emma, "codes": codes, "polygons": polys})
    return list(out.values())


def ma_areas(items: list[dict]) -> list[dict]:
    """Syötteen alueet valintalistaksi (nimi ja EMMA_ID)."""
    seen = {}
    for w in items:
        for a in w["areas"]:
            if a["name"]:
                seen[(a["emma"], a["name"])] = bool(a["polygons"])
    return [{"id": k[0], "name": k[1], "poly": v} for k, v in sorted(seen.items(), key=lambda x: x[0][1].lower())]


def short_ma(w: dict) -> str:
    """Esim. 'Keltainen: Wind Level 1, nyt–24' tai 'Yellow: Wind warning, now–24:00'."""
    color = tr(COLORFI.get(w.get("color"), ""))
    if w.get("msgType") == "Cancel":
        return tr("Poistettu: {x}", x=f"{color}: {w.get('event') or w.get('headline')}")
    span = _span(w.get("onset"), w.get("expires"))
    prob = (w.get("params") or {}).get("probability")
    return f"{color}: {w.get('event') or w.get('headline')}" + (f", {span}" if span else "") \
        + (f" ({prob} %)" if prob and prob not in ("90", "100") else "")


# --------------------------------------------------------------------------
# Pohjois-Amerikka: NWS (Yhdysvallat) ja ECCC (Kanada)
# --------------------------------------------------------------------------
NWS_URL = "https://api.weather.gov/alerts/active?point={:.2f},{:.2f}"      # noin 1 km tarkkuus riittää
ECCC_URL = "https://api.weather.gc.ca/collections/weather-alerts/items?f=json&limit=500&bbox={:.1f},{:.1f},{:.1f},{:.1f}"
# NWS ei käytä värejä: CAP-vakavuus → väri (Extreme punainen, Severe oranssi, muut keltainen)
NWS_COLOR = {"Extreme": "red", "Severe": "orange"}
WARN_SOURCES = ("fmi", "meteoalarm", "nws", "eccc")
NA_UA = {"User-Agent": f"MonitorForAmateurRadio/{__version__} (+https://github.com/hannulma/monitor-for-amateur-radio)"}


def parse_nws(data: dict) -> list[dict]:
    """api.weather.gov/alerts (GeoJSON): pistehaku palauttaa vain sijaintiin osuvat varoitukset."""
    out = []
    for f in data.get("features") or []:
        p = f.get("properties") or {}
        if p.get("status") not in (None, "Actual"):
            continue
        area = (p.get("areaDesc") or "").split(";")[0].strip()
        out.append({
            "id": p.get("id") or f.get("id") or "", "msgType": p.get("messageType") or "Alert", "references": "",
            "sent": _iso_to_ts(p.get("sent")), "event": p.get("event") or "", "code": "", "severity": p.get("severity") or "",
            "headline": p.get("headline") or p.get("event") or "", "description": (p.get("description") or "").strip(),
            "onset": _iso_to_ts(p.get("onset")) or _iso_to_ts(p.get("effective")),
            "expires": _iso_to_ts(p.get("ends")) or _iso_to_ts(p.get("expires")),
            "color": NWS_COLOR.get(p.get("severity"), "yellow"), "areas": [{"name": area, "polygons": []}], "params": {}})
    return out


def _geo_polys(geom) -> list[list[tuple[float, float]]]:
    """GeoJSON Polygon/MultiPolygon (lon, lat) → ulkoreunat (lat, lon)."""
    if not geom:
        return []
    rings = [geom["coordinates"][0]] if geom.get("type") == "Polygon" else \
        [p[0] for p in geom.get("coordinates") or []] if geom.get("type") == "MultiPolygon" else []
    return [[(float(la), float(lo)) for lo, la, *_ in r] for r in rings if len(r) >= 3]


def parse_eccc(data: dict, lang: str = "en") -> list[dict]:
    """api.weather.gc.ca weather-alerts (GeoJSON): yksi kohde per varoitus ja alue. Teksti englanniksi tai ranskaksi."""
    sfx = "fr" if lang == "fr" else "en"
    out = []
    for f in data.get("features") or []:
        p = f.get("properties") or {}
        st = p.get("status_en") or ""
        name = p.get(f"alert_name_{sfx}") or p.get("alert_name_en") or ""
        color = (p.get("risk_colour_en") or "").lower()
        out.append({
            "id": f"{p.get('feature_id', '')}|{p.get('alert_code', '')}|{p.get('validity_datetime', '')}",
            "msgType": "Cancel" if st == "ended" else "Update" if st == "continued" else "Alert", "references": "",
            "sent": _iso_to_ts(p.get("publication_datetime")), "event": name[:1].upper() + name[1:], "code": p.get("alert_code") or "",
            "severity": p.get("alert_type") or "", "headline": name[:1].upper() + name[1:],
            "description": (p.get(f"alert_text_{sfx}") or "").strip(),
            "onset": _iso_to_ts(p.get("validity_datetime")),
            "expires": _iso_to_ts(p.get("event_end_datetime")) or _iso_to_ts(p.get("expiration_datetime")),
            "color": color if color in COLORS else "yellow",
            "areas": [{"name": p.get(f"feature_name_{sfx}") or p.get("feature_name_en") or "", "polygons": _geo_polys(f.get("geometry"))}],
            "params": {}})
    return out


class Warnings(Service):
    name = "warnings"
    title = "Säävaroitukset"
    interval = 300
    FEED = "https://alerts.fmi.fi/cap/feed/atom_fi-FI.xml"

    def __init__(self, hub):
        super().__init__(hub)
        self.seen: set[str] = set()
        self.alerted_headlines: dict[str, str] = {}   # id -> headline
        self.active: list[dict] = []

    async def _geocodes(self, items: list[dict], lat):
        """MeteoAlarm: osa maista antaa vain alueen tunnuksen. Rajat haetaan silloin geokooditiedostosta, jotta
        kotisijainti riittää. Käsin valitut alueet: ei tarvita. None = rajoja ei tarvita tai ei saatu."""
        if lat is None or self.cfg.get("areas") or not any(not a["polygons"] for w in items for a in w["areas"]):
            return None
        geo = getattr(getattr(self.hub, "mon", None), "warnareas", None)
        if not geo:
            return None
        if geo.geo.areas is None:
            self.status["note"] = tr("Haetaan maan aluerajoja (noin 31 Mt, vain kerran)…")
            self.hub.touch()
        await geo.geo.ready()
        return geo.geo if geo.geo.areas else None

    def _match_areas(self, w: dict, lat, lon, geo=None) -> list[str]:
        """Osuvat alueet: oma sijainti alueen rajojen sisällä tai alue valittu nimellä / EMMA_ID:llä."""
        from .warnareas import near_polys
        wanted = {x.strip().lower() for x in self.cfg.get("areas") or [] if x.strip()}
        hit = []
        for a in w["areas"]:
            if lat is not None and any(point_in_polygon(lat, lon, p) for p in a["polygons"]):
                hit.append(a["name"])
            elif geo and not a["polygons"] and near_polys(lat, lon, geo.find(a.get("codes") or [])):
                hit.append(a["name"])
            elif wanted and (a["name"].lower() in wanted or (a.get("emma") or "").lower() in wanted):
                hit.append(a["name"])
        return hit

    async def check(self):
        src = self.cfg.get("source")
        ma = src in ("meteoalarm", "nws", "eccc")       # lyhyt muoto ja otsikkovertailu kuten MeteoAlarmissa
        lat, lon = self.loc or (None, None)
        geo, unknown = None, 0
        if src in ("nws", "eccc"):
            if lat is None:
                raise ValueError(tr("Aseta oma sijainti"))
            if src == "nws":
                try:
                    items = parse_nws(json.loads(await fetch_text(NWS_URL.format(lat, lon), 40, {**NA_UA, "Accept": "application/geo+json"})))
                except Exception as e:
                    if getattr(e, "status", None) in (400, 404):      # "point out of bounds"
                        raise ValueError(tr("Sijainti ei ole Yhdysvalloissa – valitse toinen lähde")) from e
                    raise
            else:
                items = parse_eccc(json.loads(await fetch_text(ECCC_URL.format(lon - 0.6, lat - 0.6, lon + 0.6, lat + 0.6), 60, NA_UA)),
                                   get_lang())
                items = [w for w in items if not w["areas"][0]["polygons"]
                         or any(point_in_polygon(lat, lon, p) for p in w["areas"][0]["polygons"])]
            for w in items:                    # palvelin rajasi jo sijainnin mukaan
                w["areas"] = [{**a, "polygons": [], "emma": "", "hit": True} for a in w["areas"]]
        elif ma:
            country = self.cfg.get("country") or ""
            if country not in MA_COUNTRIES:
                raise ValueError(tr("Valitse maa"))
            if not self.cfg.get("areas") and lat is None:
                raise ValueError(tr("Aseta oma sijainti tai valitse alue"))
            items = [w for w in parse_meteoalarm(await fetch_text(MA_FEED.format(country), 60))
                     if not w["expires"] or w["expires"] > time.time()]
            geo = await self._geocodes(items, lat)
            if not self.cfg.get("areas"):         # varoitukset, joiden aluetta ei tunneta: kerrotaan, ei ohiteta hiljaa
                unknown = sum(1 for w in items if any(not a["polygons"] and not (geo and geo.find(a["codes"])) for a in w["areas"]))
        else:
            if lat is None:
                raise ValueError(tr("Aseta oma sijainti"))
            items = parse_cap_feed(await fetch_text(self.FEED, 60), get_lang())
        min_level = COLORS.get(self.cfg.get("min_color", "yellow"), 1)
        now = time.time()
        mine = []
        for w in items:
            hit = [a["name"] for a in w["areas"]] if src in ("nws", "eccc") else self._match_areas(w, lat, lon, geo) if ma else \
                [a["name"] for a in w["areas"] if any(point_in_polygon(lat, lon, p) for p in a["polygons"])]
            if not hit:
                continue
            if ma and w["msgType"] == "Cancel":
                continue
            if not self.cfg.get("traffic_weather", True) and w["code"] == "trafficWeather":
                continue
            if COLORS.get(w["color"], 1) < min_level and w["msgType"] != "Cancel":
                continue
            w = {k: v for k, v in w.items() if k != "areas"}
            w["here"] = hit[0]
            w["short"] = short_ma(w) if ma or get_lang() != "fi" else short_warning(w)
            mine.append(w)
        cancelled_refs = {r for w in mine if w["msgType"] == "Cancel" for r in re.findall(r"urn:oid:[\d.]+", w["references"])}
        self.active = sorted([w for w in mine if w["msgType"] != "Cancel" and w["id"] not in cancelled_refs
                              and (not w["expires"] or w["expires"] > now)],
                             key=lambda w: (-COLORS.get(w["color"], 1), w["onset"] or 0))
        self.status.update(active=len(self.active), note=tr(
            "{n} varoituksen aluetta ei tunnistettu, joten sijaintiasi ei voitu verrata niihin. Voit valita alueen itse.", n=unknown) if unknown else "")
        fresh = [w for w in mine if w["id"] not in self.seen]
        self.seen |= {w["id"] for w in mine}
        if not self.primed:
            self.primed = True
            return
        for w in sorted(fresh, key=lambda w: w["sent"] or 0):
            refs = set(re.findall(r"urn:oid:[\d.]+", w["references"]))
            if w["msgType"] == "Cancel":
                if not refs & set(self.alerted_headlines):
                    continue
            elif w["msgType"] == "Update":
                prev = {self.alerted_headlines.get(r) for r in refs} if refs else set(self.alerted_headlines.values())
                if (w["short"] if not refs else w["headline"]) in prev:
                    self.alerted_headlines[w["id"]] = w["headline"]
                    continue
            self.alerted_headlines[w["id"]] = w["short"] if ma else w["headline"]
            color = {"yellow": "Keltainen", "orange": "Oranssi", "red": "Punainen"}.get(w["color"], "")
            level = "bad" if w["color"] in ("orange", "red") else "warn"
            body = f"{w['description'] or w['headline']} ({w['here']})"
            red = w["color"] == "red" and w["msgType"] != "Cancel"      # punainen varoitus myös hiljaisina tunteina
            self.alert(f"⚠ {w['short']}", body, w["short"] + (f" ({w['here']})" if ma else ""),
                       level if w["msgType"] != "Cancel" else "info", {"urgent": True} if red else None)
            log.info("Varoitus: %s %s", color, w["headline"])


# --------------------------------------------------------------------------
# Avaruussää (NOAA SWPC)
# --------------------------------------------------------------------------
class SpaceWeather(Service):
    name = "space"
    title = "Avaruussää"
    interval = 300
    KP = "https://services.swpc.noaa.gov/json/planetary_k_index_1m.json"
    ALERTS = "https://services.swpc.noaa.gov/products/alerts.json"

    def __init__(self, hub):
        super().__init__(hub)
        self.seen: set[str] = set()
        self.storm = False
        self.recent: list[dict] = []

    async def check(self):
        kp_data = await fetch_json(self.KP)
        last = kp_data[-1] if kp_data else {}
        kp = float(last.get("estimated_kp") or last.get("kp_index") or 0)
        hist = [float(x.get("estimated_kp") or 0) for x in kp_data[-360:]]
        self.status.update(kp=kp, kp_time=_iso_to_ts(last.get("time_tag")), kp_max6h=max(hist) if hist else None)
        thr = float(self.cfg.get("kp_threshold") or 5)
        alerts = await fetch_json(self.ALERTS)
        msgs = []
        for a in alerts:
            m = a.get("message", "").replace("\r", "")
            key = f"{a.get('product_id')}|{a.get('issue_datetime')}"
            title = self.describe(m, thr)
            if title:
                msgs.append({"key": key, "time": _iso_to_ts(a.get("issue_datetime")), "title": title[0], "kind": title[1]})
        msgs.sort(key=lambda x: -(x["time"] or 0))
        self.recent = msgs[:10]
        new = [x for x in msgs if x["key"] not in self.seen]
        self.seen |= {x["key"] for x in msgs}
        if not self.primed:
            self.primed = True
            self.storm = kp >= thr
            return
        if kp >= thr and not self.storm:
            self.storm = True
            self.alert(tr("Geomagneettinen myrsky: Kp {kp}", kp=num(kp)),
                       tr("Revontulikelit VHF:llä mahdollisia, HF-kelit voivat heiketä."),
                       tr("Avaruussaa: Kp {kp} - myrsky, revontulikelit mahdollisia", kp=f"{kp:.1f}"), "warn")
        elif kp < thr - 1:
            self.storm = False
        for x in reversed(new):
            if x["kind"] == "flare" and self.cfg.get("flares", True):
                self.alert(x["title"], tr("HF-yhteydet voivat katketa auringon puoleisella maapallolla."), x["title"], "warn")
            elif x["kind"] == "forecast" and self.cfg.get("forecasts", True):
                self.alert(x["title"], tr("NOAA:n ennuste"), x["title"], "info")

    @staticmethod
    def describe(m: str, thr: float):
        f = re.search(r"X-ray (?:Flux exceeded|Event exceeded) (M5|X\d+)", m, re.I)
        if f:
            return (tr("Auringonpurkaus: röntgenvuo ylitti {c}", c=f.group(1).upper()), "flare")
        k = re.search(r"WARNING: Geomagnetic K-index of (\d) expected", m)
        if k and int(k.group(1)) >= thr:
            valid = re.search(r"Valid To: \d{4} (\w{3} \d+ \d{4}) UTC", m)
            return (tr("Ennuste: K-indeksi {k} odotettavissa", k=k.group(1)) + (tr(" (voimassa {t} UTC asti)", t=valid.group(1)) if valid else ""),
                    "forecast")
        return None


# --------------------------------------------------------------------------
# Paikallinen revontulihälytys (FMI magnetometrit)
# --------------------------------------------------------------------------
MAG_STATIONS = {(69.76, 27.01): "Kevo", (69.06, 20.77): "Kilpisjärvi", (68.56, 27.29): "Ivalo",
                (68.02, 23.52): "Muonio", (66.9, 24.08): "Pello", (65.9, 26.41): "Ranua",
                (64.51, 27.23): "Oulujärvi", (62.77, 30.97): "Mekrijärvi", (62.25, 26.6): "Hankasalmi",
                (60.51, 24.66): "Nurmijärvi", (58.26, 26.46): "Tartto"}


def sun_elevation(lat: float, lon: float, ts: float | None = None) -> float:
    """Auringon korkeuskulma asteina (NOAA:n likikaava, tarkkuus ~1°)."""
    t = datetime.fromtimestamp(ts or time.time(), timezone.utc)
    doy = t.timetuple().tm_yday
    hour = t.hour + t.minute / 60 + t.second / 3600
    g = 2 * math.pi / 365 * (doy - 1 + (hour - 12) / 24)
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g)
                    - 0.040849 * math.sin(2 * g))
    tst = hour * 60 + eqt + 4 * lon
    ha = math.radians(tst / 4 - 180)
    la = math.radians(lat)
    cosz = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    return 90 - math.degrees(math.acos(max(-1, min(1, cosz))))


def mag_name(lat, lon) -> str:
    best = min(MAG_STATIONS, key=lambda k: abs(k[0] - lat) + abs(k[1] - lon))
    return MAG_STATIONS[best] if abs(best[0] - lat) + abs(best[1] - lon) < 0.2 else f"{lat:.1f}N {lon:.1f}E"


async def fetch_clouds(lat: float, lon: float) -> tuple[float | None, str]:
    """Lähimmän sääaseman pilvisyys (oktaa 0–8)."""
    start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
    url = (f"https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature"
           f"&storedquery_id=fmi::observations::weather::multipointcoverage&parameters=n_man"
           f"&bbox={lon - 1.2:.3f},{lat - 0.6:.3f},{lon + 1.2:.3f},{lat + 0.6:.3f}&starttime={start}")
    xml = await fetch_text(url, 40)
    names = re.findall(r'locationcode/name">([^<]+)<', xml)
    pos = re.search(r"<gmlcov:positions>(.*?)</gmlcov:positions>", xml, re.S)
    vals = re.search(r"<gml:doubleOrNilReasonTupleList>(.*?)</gml:doubleOrNilReasonTupleList>", xml, re.S)
    if not (pos and vals):
        return None, ""
    rows = [r.split() for r in pos.group(1).strip().splitlines()]
    vs = vals.group(1).split()
    # sijainnit -> asema: asemat tulevat järjestyksessä, kukin omalla koordinaatillaan
    coords = []
    for r in rows:
        c = (float(r[0]), float(r[1]))
        if not coords or coords[-1] != c:
            coords.append(c)
    latest: dict[tuple, float] = {}
    for r, v in zip(rows, vs):
        try:
            fv = float(v)
        except ValueError:
            continue
        if fv == fv:  # ei NaN
            latest[(float(r[0]), float(r[1]))] = fv
    if not latest:
        return None, ""
    c = min(latest, key=lambda k: distance_km(lat, lon, k[0], k[1]))
    idx = coords.index(c) if c in coords else -1
    return latest[c], names[idx] if 0 <= idx < len(names) else ""


OPEN_METEO = "https://api.open-meteo.com/v1/forecast?latitude={lat:.3f}&longitude={lon:.3f}&current=cloud_cover"


def in_finland(lat: float, lon: float) -> bool:
    """Karkea rajaus: Ilmatieteen laitoksen havaintoasemien alue."""
    return 59.3 <= lat <= 70.2 and 19.0 <= lon <= 31.7


async def fetch_clouds_any(lat: float, lon: float, cache: dict) -> tuple[float | None, str]:
    """Pilvisyys oktina: Suomessa lähimmän IL:n havaintoaseman havainto, muualla (tai jos havaintoa ei ole)
    Open-Meteon malliarvo (CC BY 4.0). Open-Meteo haetaan enintään 30 min välein."""
    if in_finland(lat, lon):
        try:
            c, st = await fetch_clouds(lat, lon)
            if c is not None:
                return c, st
        except Exception:  # noqa: BLE001
            pass
    key = (round(lat, 2), round(lon, 2))
    hit = cache.get("om")
    if hit and hit[0] == key and time.time() - hit[1] < 1800:
        return hit[2], "Open-Meteo"
    try:
        d = await fetch_json(OPEN_METEO.format(lat=lat, lon=lon), 30)
        pct = (d.get("current") or {}).get("cloud_cover")
        okta = None if pct is None else round(float(pct) / 100 * 8, 1)
    except Exception:  # noqa: BLE001
        return (hit[2], "Open-Meteo") if hit and hit[0] == key else (None, "")
    cache["om"] = (key, time.time(), okta)
    return okta, "Open-Meteo"


def ovation_prob(data: dict, lat: float, lon: float, radius_km: float = 300) -> tuple[int, int]:
    """NOAA OVATION -ruudukosta (1° x 1°, pituuspiiri 0–359) todennäköisyys omalla kohdalla ja suurin
    arvo radius_km säteellä. Revontulet näkyvät taivaanrannassa kauempaakin kuin suoraan yläpuolella."""
    lon360 = lon % 360
    here, best = 0, 0
    for c in data.get("coordinates") or []:
        try:
            clon, clat, v = float(c[0]), float(c[1]), float(c[2])
        except (TypeError, ValueError, IndexError):
            continue
        if abs(clat - lat) > radius_km / 111 + 1:
            continue
        dlon = min(abs(clon - lon360), 360 - abs(clon - lon360))
        if round(clat) == round(lat) and dlon < 0.5:
            here = max(here, int(v))
        if distance_km(lat, lon, clat, clon if clon <= 180 else clon - 360) <= radius_km:
            best = max(best, int(v))
    return here, max(best, here)


class Aurora(Service):
    name = "aurora"
    title = "Revontulihälytys"
    interval = 300
    WFS = "https://opendata.fmi.fi/wfs"
    OVATION = "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json"
    RADIUS = 300

    def __init__(self, hub):
        super().__init__(hub)
        self.level = 0          # 0 = ei, 1 = mahdollisia, 2 = todennäköisiä, 3 = voimakkaita
        self.stations: list[dict] = []

    async def _check_noaa(self, lat, lon):
        data = await fetch_json(self.OVATION, 60)
        here, prob = ovation_prob(data, lat, lon, self.RADIUS)
        thr = float(self.cfg.get("min_prob") or 10)
        lvl = 3 if prob >= min(100, 4 * thr) else 2 if prob >= min(100, 2 * thr) else 1 if prob >= thr else 0
        self.stations = []
        return {"source": "noaa", "prob": prob, "prob_here": here, "radius": self.RADIUS,
                "forecast_time": _iso_to_ts(data.get("Forecast Time")), "nearest": None}, lvl, prob, thr

    async def check(self):
        if not self.loc:
            raise ValueError(tr("Aseta oma sijainti"))
        lat, lon = self.loc
        if self.cfg.get("source") == "noaa":
            info, lvl, val, thr = await self._check_noaa(lat, lon)
            await self._decide(lat, lon, info, lvl, val, thr,
                               lambda word, cl: tr("Revontulet {word}: NOAA-ennuste {p} %{cl}", word=word, p=val, cl=cl),
                               tr("NOAA:n OVATION-ennuste: näkyvien revontulien todennäköisyys {r} säteellä. "
                                  "VHF-revontulikelit mahdollisia.", r=dist(self.RADIUS)))
            return
        start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3900))
        xml = await fetch_text(f"{self.WFS}?service=WFS&version=2.0.0&request=getFeature"
                               f"&storedquery_id=fmi::observations::magnetometer::simple"
                               f"&parameters=MAGNX_PT1M_AVG&starttime={start}", 60)
        series: dict[tuple, list[tuple[float, float]]] = {}
        for la, lo, ts, v in re.findall(r"<gml:pos>([\d.\-]+) ([\d.\-]+)\s*</gml:pos>.*?<BsWfs:Time>([^<]+)</BsWfs:Time>"
                                        r".*?<BsWfs:ParameterValue>([^<]*)</BsWfs:ParameterValue>", xml, re.S):
            try:
                fv = float(v)
            except ValueError:
                continue
            if fv != fv:
                continue
            series.setdefault((float(la), float(lo)), []).append((_iso_to_ts(ts) or 0, fv))
        now = time.time()
        sts = []
        for (la, lo), vals in series.items():
            recent = [v for t, v in vals if now - t <= 3600]
            if len(recent) < 10:
                continue
            sts.append({"name": mag_name(la, lo), "lat": la, "lon": lo, "range": round(max(recent) - min(recent)),
                        "km": round(distance_km(lat, lon, la, lo))})
        if not sts:
            raise ValueError(tr("Magnetometridataa ei saatu"))
        self.stations = sorted(sts, key=lambda s: -s["lat"])
        near = min(sts, key=lambda s: s["km"])
        thr = float(self.cfg.get("threshold_nt") or 100)
        rng = near["range"]
        lvl = 3 if rng >= 4 * thr else 2 if rng >= 2 * thr else 1 if rng >= thr else 0
        await self._decide(lat, lon, {"source": "fmi", "nearest": near}, lvl, rng, thr,
                           lambda word, cl: tr("Revontulet {word}: {name} {rng} nT/h{cl}", word=word, name=near["name"],
                                               rng=rng, cl=cl),
                           tr("Magneettinen aktiivisuus lähimmällä magnetometrillä ({name}, {km}). "
                              "VHF-revontulikelit mahdollisia.", name=near["name"], km=dist(near["km"])))

    async def _decide(self, lat, lon, info: dict, lvl: int, val: float, thr: float, text, body: str):
        """Yhteinen hälytyslogiikka: uusi hälytys, kun taso nousee ja revontulet voivat näkyä."""
        elev = sun_elevation(lat, lon)
        dark = elev < -6
        if not hasattr(self, "_cloud_cache"):
            self._cloud_cache = {}
        clouds, cloud_st = await fetch_clouds_any(lat, lon, self._cloud_cache)
        for k in ("prob", "prob_here", "radius", "forecast_time"):
            self.status.pop(k, None)
        self.status.update(**info, sun=round(elev, 1), dark=dark, clouds=clouds, cloud_station=cloud_st, level=lvl)
        if not self.primed:
            self.primed = True
            self.level = lvl if (dark or not self.cfg.get("dark_only", True)) else 0
            return
        visible_ok = dark or not self.cfg.get("dark_only", True)
        if self.cfg.get("skip_overcast") and clouds is not None and clouds >= 7:
            visible_ok = False
        if lvl == 0 and val < thr * 0.6:
            self.level = 0
            return
        if lvl > self.level and visible_ok:
            self.level = lvl
            word = tr({1: "mahdollisia", 2: "todennäköisiä", 3: "voimakkaita"}[lvl])
            cl = tr(", pilvisyys {c}/8", c=int(clouds)) if clouds is not None else ""
            txt = text(word, cl)
            self.alert(f"🌌 {txt}", body, txt, "warn" if lvl < 3 else "bad")


# --------------------------------------------------------------------------
# Säteilyvalvonta (STUK tai Safecast)
# --------------------------------------------------------------------------
SAFECAST_URL = "https://api.safecast.org/measurements.json"
SAFECAST_WINDOW = 2 * 3600      # vain tuoreet mittaukset
CPM_PER_USV = 334.0             # LND 7317 -putki (bGeigie, Pointcast), Cs-137-kalibrointi


def _median(xs: list[float]) -> float:
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def _iso_ts(s: str) -> float | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def safecast_stations(rows: list, loc: tuple | None, now: float | None = None) -> list[dict]:
    """Safecastin mittaukset -> asemat. Mukaan vain tuoreet (SAFECAST_WINDOW) kiinteiden laitteiden mittaukset:
    ajomittaukset (bGeigie-tuonnit) jätetään pois. cpm muunnetaan µSv/h:ksi, aseman arvo on sen viimeisimpien
    mittausten mediaani. Jos kiinteitä laitteita löytyy, kertaluontoiset mittaukset jätetään pois."""
    now = now or time.time()
    groups: dict[tuple, list] = {}
    for x in rows if isinstance(rows, list) else []:
        if not isinstance(x, dict) or x.get("measurement_import_id"):
            continue
        try:
            val, la, lo = float(x["value"]), float(x["latitude"]), float(x["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        t = _iso_ts(x.get("captured_at"))
        if t is None or t > now + 600 or t < now - SAFECAST_WINDOW:
            continue           # myös laitteiden virheelliset tulevaisuuden aikaleimat pois
        unit = str(x.get("unit") or "").lower().replace("µ", "u")
        if unit == "cpm":
            if not 3 <= val <= 1e6:
                continue
            dr = val / CPM_PER_USV
        elif unit in ("usv", "usv/h", "usvh"):
            dr = val
        else:
            continue
        if not 0 < dr < 5000:
            continue
        dev = x.get("device_id") or x.get("sensor_id") or x.get("station_id")
        key = (f"d{dev}" if dev else f"u{x.get('user_id')}", round(la, 2), round(lo, 2))
        groups.setdefault(key, []).append((t, dr, bool(dev)))
    out = []
    for (ident, la, lo), g in groups.items():
        g.sort(reverse=True)
        st = {"name": f"Safecast {'#' + ident[1:] if ident[0] == 'd' else ident} ({la:.2f}, {lo:.2f})",
              "lat": la, "lon": lo, "dr": round(_median([r[1] for r in g[:5]]), 3), "time": g[0][0], "n": len(g),
              "fixed": len(g) >= 3 or g[0][2]}
        if loc:
            st["km"] = round(distance_km(loc[0], loc[1], la, lo))
        out.append(st)
    if any(s["fixed"] for s in out):
        out = [s for s in out if s["fixed"]]
    return sorted(out, key=lambda s: s.get("km", 0))


class Radiation(Service):
    name = "radiation"
    title = "Säteilyvalvonta"
    interval = 600
    URL = ("https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature"
           "&storedquery_id=stuk::observations::external-radiation::latest::multipointcoverage")

    def __init__(self, hub):
        super().__init__(hub)
        self.alerted: dict[str, float] = {}
        self.stations: list[dict] = []

    async def check(self):
        if self.cfg.get("source") == "safecast":
            return await self.check_safecast()
        self.status.pop("median", None)
        self.status["source"] = "stuk"
        radius = float(self.cfg.get("radius_km") or 0)
        if radius > 0 and not self.loc:
            raise ValueError(tr("Aseta oma sijainti tai valitse koko Suomi (säde 0)"))
        xml = await fetch_text(self.URL, 60)
        names = re.findall(r'locationcode/name">([^<]+)<', xml)
        pos = re.search(r"<gmlcov:positions>(.*?)</gmlcov:positions>", xml, re.S)
        vals = re.search(r"<gml:doubleOrNilReasonTupleList>(.*?)</gml:doubleOrNilReasonTupleList>", xml, re.S)
        if not (pos and vals):
            raise ValueError(tr("Säteilydataa ei saatu"))
        rows = [r.split() for r in pos.group(1).strip().splitlines()]
        vrows = [r.split() for r in vals.group(1).strip().splitlines()]
        sts = []
        for i, (r, v) in enumerate(zip(rows, vrows)):
            try:
                dr = float(v[0])
            except (ValueError, IndexError):
                continue
            if dr != dr:
                continue
            la, lo = float(r[0]), float(r[1])
            st = {"name": names[i] if i < len(names) else f"{la:.2f},{lo:.2f}", "lat": la, "lon": lo, "dr": dr,
                  "time": float(r[2]) if len(r) > 2 else None}
            if self.loc:
                st["km"] = round(distance_km(self.loc[0], self.loc[1], la, lo))
            sts.append(st)
        if not sts:
            raise ValueError(tr("Säteilydataa ei saatu"))
        area = [s for s in sts if radius <= 0 or s.get("km", 1e9) <= radius]
        self.stations = sorted(area, key=lambda s: s.get("km", 0))[:8]
        fin_max = max(sts, key=lambda s: s["dr"])
        area_max = max(area, key=lambda s: s["dr"]) if area else None
        nearest = min(sts, key=lambda s: s.get("km", 0)) if self.loc else None
        self.status.update(count=len(area), nearest=nearest, area_max=area_max, fin_max=fin_max)
        thr = float(self.cfg.get("threshold") or 0.4)
        high = [s for s in area if s["dr"] >= thr]
        for s in area:
            if s["name"] in self.alerted and s["dr"] < thr * 0.8:
                self.alerted.pop(s["name"], None)
        if not self.primed:
            self.primed = True
            self.alerted.update({s["name"]: time.time() for s in high})
            return
        new = [s for s in high if s["name"] not in self.alerted]
        if not new:
            return
        for s in new:
            self.alerted[s["name"]] = time.time()
        top = max(new, key=lambda s: s["dr"])
        more = tr(" (+{n} asemaa)", n=len(new) - 1) if len(new) > 1 else ""
        dist_ = f", {dist(top['km'])}" if "km" in top else ""
        txt = tr("Säteily koholla: {name} {dr} µSv/h{more}", name=top["name"], dr=num(top["dr"], 2), more=more)
        self.alert(f"☢ {txt}", tr("Raja {thr} µSv/h{dist}. Normaali taso Suomessa n. 0,05–0,3 µSv/h. "
                                 "Tarkista tilanne STUK:n sivuilta.", thr=num(thr, 2), dist=dist_),
                   txt.replace("µSv/h", "uSv/h"), "bad")

    async def check_safecast(self):
        """Safecast (CC0, ei avainta). Kysely tehdään 0,1°:een pyöristetyllä sijainnilla. Hälytys perustuu
        lähiasemien arvojen mediaaniin, jottei yksittäinen virheellinen laite hälytä."""
        if not self.loc:
            raise ValueError(tr("Aseta oma sijainti"))
        radius = max(10.0, float(self.cfg.get("radius_km") or 100))
        lat, lon = round(self.loc[0], 1), round(self.loc[1], 1)
        since = datetime.fromtimestamp(time.time() - SAFECAST_WINDOW, timezone.utc).strftime("%Y-%m-%d %H:%M")
        # captured_before jätetään pois: sen kanssa API ohittaa järjestyksen ja palauttaa vanhimmat ensin.
        # Vastaus on enintään 1000 riviä; tiheästi raportoivat laitteet täyttävät sitä nopeasti, siksi lyhyt ikkuna.
        q = urlencode({"latitude": lat, "longitude": lon, "distance": int(radius * 1000), "captured_after": since,
                       "order": "captured_at desc", "per_page": 1000})
        rows = await fetch_json(f"{SAFECAST_URL}?{q}", 60)
        area = [s for s in safecast_stations(rows, self.loc) if s.get("km", 0) <= radius]
        self.stations = area[:8]
        if not area:
            self.status.update(source="safecast", count=0, nearest=None, area_max=None, fin_max=None, median=None)
            raise ValueError(tr("Safecastissa ei ole tuoreita mittauksia {r} säteellä", r=dist(radius)))
        med = round(_median([s["dr"] for s in area]), 3)
        self.status.update(source="safecast", count=len(area), nearest=area[0], fin_max=None, median=med,
                           area_max=max(area, key=lambda s: s["dr"]))
        thr = float(self.cfg.get("threshold") or 0.4)
        key = "safecast"
        if key in self.alerted and med < thr * 0.8:
            self.alerted.pop(key, None)
        if not self.primed:
            self.primed = True
            if med >= thr:
                self.alerted[key] = time.time()
            return
        if med < thr or key in self.alerted:
            return
        self.alerted[key] = time.time()
        txt = tr("Säteily koholla: mediaani {dr} µSv/h ({n} Safecast-asemaa)", dr=num(med, 2), n=len(area))
        self.alert(f"☢ {txt}", tr("Raja {thr} µSv/h, {r} säteellä. Safecastin mittarit ovat vapaaehtoisten; "
                                 "tarkista tilanne viranomaisen sivuilta.", thr=num(thr, 2), r=dist(radius)),
                   txt.replace("µSv/h", "uSv/h"), "bad")


# --------------------------------------------------------------------------
# Tieliikennetiedotteet (Digitraffic)
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# Ruotsi: Trafikverketin avoin rajapinta (Situation 1.5, data CC0)
# --------------------------------------------------------------------------
TRV_URL = "https://api.trafikinfo.trafikverket.se/v2/data.json"
TRV_FIELDS = ("Deviation.Id", "Deviation.Header", "Deviation.Message", "Deviation.MessageType",
              "Deviation.MessageCode", "Deviation.LocationDescriptor", "Deviation.RoadNumber",
              "Deviation.RoadNumberNumeric", "Deviation.SeverityCode", "Deviation.SeverityText",
              "Deviation.StartTime", "Deviation.EndTime", "Deviation.VersionTime", "Deviation.CreationTime",
              "Deviation.Geometry.Point.WGS84", "Deviation.Geometry.Line.WGS84", "Deviation.TrafficRestrictionType",
              "Deviation.ValidUntilFurtherNotice", "Deleted")    # Situation.Id ei kelpaa INCLUDE-kenttänä
TRAFFIC_SOURCES = ("digitraffic", "trafikverket", "vialietuva")


# Situation on nimiavaruudessa Road.TrafficInfo; versio kokeillaan järjestyksessä ja toimiva muistetaan
TRV_OBJECTS = (("Road.TrafficInfo", "1.6"), ("Road.TrafficInfo", "1.5"), ("Road.TrafficInfo", "1"), ("", "1.5"))


def trv_query(key: str, center=None, radius_km: float = 0, include: bool = True,
              obj: tuple[str, str] = TRV_OBJECTS[1], limit: int = 2000) -> str:
    """Kysely XML-muodossa. Säteellä haettaessa palvelin rajaa pisteen ympäriltä (WGS84, metreinä)."""
    return trv_request(key, "Situation", obj, "Deviation.Geometry.Point.WGS84", center, radius_km, TRV_FIELDS if include else (), limit)


def trv_request(key: str, objecttype: str, obj: tuple[str, str], geo_field: str = "", center=None, radius_km: float = 0,
                fields: tuple = (), limit: int = 2000) -> str:
    """Yleinen kysely: objektityyppi, (nimiavaruus, versio) ja halutessa rajaus pisteen ympäriltä."""
    from xml.sax.saxutils import quoteattr
    flt = "<FILTER/>"
    if center and radius_km:
        flt = (f'<FILTER><WITHIN name="{geo_field}" shape="center" '
               f'value="{center[1]:.4f} {center[0]:.4f}" radius="{int(radius_km * 1000)}m"/></FILTER>')
    inc = "".join(f"<INCLUDE>{f}</INCLUDE>" for f in fields)
    ns = f' namespace="{obj[0]}"' if obj[0] else ""
    return (f'<REQUEST><LOGIN authenticationkey={quoteattr(key)}/>'
            f'<QUERY objecttype="{objecttype}"{ns} schemaversion="{obj[1]}" limit="{limit}">{flt}{inc}</QUERY></REQUEST>')


async def trv_post(body: str) -> dict:
    """RuntimeError = palvelin ei hyväksy kyselyä (voi yrittää toisella versiolla), ValueError = avain ei kelpaa."""
    async with http_session(60) as s:
        async with s.post(TRV_URL, data=body.encode(), headers={"Content-Type": "text/xml", **NA_UA}) as r:
            txt = await r.text()
            if r.status in (401, 403):
                raise ValueError(tr("Trafikverket hylkäsi avaimen"))
            if r.status >= 400:
                try:
                    msg = next((x["ERROR"].get("MESSAGE") for x in json.loads(txt)["RESPONSE"]["RESULT"] if x.get("ERROR")), "")
                except (ValueError, KeyError, TypeError, AttributeError):
                    msg = ""
                raise RuntimeError(f"Trafikverket: {msg or 'HTTP ' + str(r.status)}")
            return json.loads(txt)


def _wkt(s: str | None) -> list[list[float]]:
    """'POINT (18.06 59.33)' / 'LINESTRING (lon lat, …)' → [[lat, lon], …]."""
    out = []
    for m in re.finditer(r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)", s or ""):
        out.append([round(float(m.group(2)), 5), round(float(m.group(1)), 5)])
    return out


def trv_type(d: dict) -> str:
    t = f"{d.get('MessageType', '')} {d.get('MessageCode', '')}".lower()
    if "vägarbete" in t or "arbete" in t:
        return "ROAD_WORK"
    if "restriktion" in t or "bärighet" in t or "viktbegränsning" in t:
        return "WEIGHT_RESTRICTION"
    return "TRAFFIC_ANNOUNCEMENT"


def parse_trafikverket(data: dict) -> list[dict]:
    """Vastaus → tiedotteet samassa muodossa kuin Digitrafficin (yksi per Deviation)."""
    out = []
    for res in (data.get("RESPONSE") or {}).get("RESULT") or []:
        if res.get("ERROR"):
            raise ValueError(str((res["ERROR"] or {}).get("MESSAGE") or res["ERROR"]))
        sits = res.get("Situation") or next((v for k, v in res.items() if k not in ("INFO", "ERROR") and isinstance(v, list)), [])
        for sit in sits:
            if sit.get("Deleted"):
                continue
            for d in sit.get("Deviation") or []:
                g = d.get("Geometry") or {}
                line = _wkt((g.get("Line") or {}).get("WGS84"))
                pt = _wkt((g.get("Point") or {}).get("WGS84"))
                geo = [x for x in (line[:60], pt[:1]) if x]
                kind = (d.get("MessageType") or "").strip()
                head = (d.get("Header") or d.get("MessageCode") or "").strip()
                road = (d.get("RoadNumber") or "").strip()
                short = ": ".join(x for x in (kind, head if head.lower() != kind.lower() else "") if x) or "Trafikmeddelande"
                if road:
                    short += f", {road}"
                sev = d.get("SeverityCode") or 0
                text = f"{kind} {head} {d.get('TrafficRestrictionType') or ''}".lower()
                out.append({
                    "id": d.get("Id") or sit.get("Id"), "version": _iso_to_ts(d.get("VersionTime")) or 0, "short": short[:140],
                    "type": trv_type(d), "title": head, "what": (d.get("MessageCode") or "").strip(),
                    "where": (d.get("LocationDescriptor") or "").strip(), "municipality": "", "km": None, "why": "",
                    "time": _iso_to_ts(d.get("CreationTime")) or _iso_to_ts(d.get("VersionTime")),
                    "start": _iso_to_ts(d.get("StartTime")), "end": _iso_to_ts(d.get("EndTime")),
                    "comment": (d.get("Message") or "")[:300], "geo": geo,
                    "road": d.get("RoadNumberNumeric"), "src": "Trafikverket",
                    "severe": bool(re.search(r"olycka|avstängd|stängd", text)) or (isinstance(sev, int) and sev >= 5)})
    return out


# --------------------------------------------------------------------------
# Liettua: Via Lietuvan avoin aineisto (tietyöt, vauriot ja rajoitukset; CC BY 4.0, ei avainta, ei onnettomuuksia)
# --------------------------------------------------------------------------
LT_URL = "https://restrictions.eismoinfo.lt/"
LT_TTL = 600
LT_KIND = {"damagedRoadSurface": "Vaurioitunut tie", "weakBridge": "Heikko silta", "damagedBridge": "Vaurioitunut silta",
           "obstructionType": "Este tiellä", "flooding": "Tulva tiellä", "infrastructureDamageType": "Vaurio tierakenteessa"}
LT_TYPE = {"CONSTRUCTION": "Tietyö", "ACCIDENT": "Onnettomuus", "ROAD_CLOSED": "Tie suljettu", "JAM": "Ruuhka"}
# rajoitus → (teksti, yksikkö); järjestys = tärkeys. Muut koodit (LD, SVKD) ohitetaan: merkitystä ei ole julkaistu
LT_LIMITS = (("roadClosed", "tie suljettu", ""), ("weightLimit", "paino {v}", "t"), ("axleWeightLimit", "akselipaino {v}", "t"),
             ("heightLimit", "korkeus {v}", "m"), ("widthLimit", "leveys {v}", "m"), ("speedLimit", "{v}", "km/h"))


def _lim(v) -> str:
    """8.0 → '8', 2.75 → '2,75' (englanniksi 2.75)"""
    s = f"{v:g}" if v is not None else ""
    return s if get_lang() == "en" else s.replace(".", ",")


def lt_road(street: str) -> tuple[int | None, str, str]:
    """'A11 Šiauliai–Palanga 98.700-99.405km.' → (11, 'A11 Šiauliai–Palanga', 'km 98,7–99,4'). Liittymän rampit ovat muodossa
    '0001002008 A01_012.355_08 (Gariūnų sankr.) 0.000-0.100km.' → (1, 'A1 Gariūnų sankr.', '')."""
    ramp = re.match(r"\s*(\d{4})\d{6}\s[^(]*\(([^)]+)\)", street or "")
    if ramp:
        n, name = int(ramp.group(1)), ramp.group(2).strip()
        return n, name if name.startswith(f"A{n} ") else f"A{n} {name}", ""
    m = re.match(r"\s*(?:([A-Z])?(\d{1,4})\s+)?(.*?)(?:\s+(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*km\.?)?\s*$", street or "")
    letter, no, name, a, b = m.groups()
    where = "km " + "–".join(dict.fromkeys((num(float(a)), num(float(b))))) if a and b else ""
    return int(no) if no else None, " ".join(x for x in ((letter or "") + (no or ""), name.replace("*", "").strip(" .")) if x), where


def lt_lines(pts: list) -> list:
    """Yhtenä jonona annetut ajosuunnat omiksi viivoikseen (hyppy takaisin alkuun ei piirry kartalle), yhteensä noin 60 pistettä."""
    lines, cur = [], [pts[0]]
    for a, b in zip(pts, pts[1:]):
        gap = distance_km(a[0], a[1], b[0], b[1])
        if gap > 0.15 and distance_km(cur[0][0], cur[0][1], b[0], b[1]) < gap / 3:
            lines.append(cur)
            cur = [b]
        elif gap > 0:
            cur.append(b)
    lines.append(cur)
    step = max(1, -(-len(pts) // 60))
    return [ln[::step] + ([ln[-1]] if (len(ln) - 1) % step else []) for ln in lines]


def parse_vialietuva(data: list) -> list[dict]:
    """Tiedotteet samassa muodossa kuin Digitrafficin. Tyyppi ja rajoitukset käyttäjän kielellä, kuvaus liettuaksi."""
    out = []
    for d in data if isinstance(data, list) else []:
        loc = d.get("location") or {}
        nums = re.findall(r"-?\d+(?:\.\d+)?", loc.get("polyline") or "")
        pts = [[round(float(nums[i]), 5), round(float(nums[i + 1]), 5)] for i in range(0, len(nums) - 1, 2)]
        if not pts:
            continue
        lim: dict[str, float | None] = {}
        for r in d.get("restrictions") or []:
            k, v = r.get("restrictionType"), r.get("value")
            if k and (k not in lim or (v is not None and v < (lim[k] or 1e9))):      # sama rajoitus kahdesti: tiukin
                lim[k] = v
        effects = [f"{tr(t, v=_lim(lim[k]))} {u}" if u else tr(t) for k, t, u in LT_LIMITS
                   if k in lim and (not u or lim[k])]
        typ = d.get("type") or ""
        kind = tr(LT_TYPE.get(typ) or LT_KIND.get(d.get("subtype") or "", "Vaaratekijä tiellä"))
        no, road, km = lt_road(loc.get("street") or "")
        while True:                                       # yhteen radioviestiin: vähiten tärkeä rajoitus pois ensin
            short = f"{kind}: {road}" + "".join(f", {e}" for e in effects) if road else ", ".join([kind, *effects])
            if len(short) <= 67 or not effects:
                break
            effects.pop()
        if len(short) > 67:
            short = short[:66].rstrip(" –,") + "…"
        out.append({
            "id": d.get("_id"), "version": _iso_to_ts(d.get("updateTime")) or 0, "short": short,
            "type": "ROAD_WORK" if typ == "CONSTRUCTION" else "WEIGHT_RESTRICTION" if typ == "HAZARD" and
                    ("weightLimit" in lim or "axleWeightLimit" in lim) and "roadClosed" not in lim else "TRAFFIC_ANNOUNCEMENT",
            "title": kind, "what": "", "where": " ".join(x for x in (road, km) if x), "municipality": "", "km": None, "why": "",
            "time": _iso_to_ts(d.get("creationTime")), "start": _iso_to_ts(d.get("startTime")), "end": _iso_to_ts(d.get("endTime")),
            "comment": (d.get("description") or "")[:300], "geo": lt_lines(pts), "road": no, "src": "Via Lietuva",
            "severe": typ in ("ACCIDENT", "ROAD_CLOSED") or "roadClosed" in lim})
    return out


class Traffic(Service):
    name = "traffic"
    title = "Tieliikennetiedotteet"
    interval = 180
    API = "https://tie.digitraffic.fi/api/traffic-message/v2/"
    PATHS = {"TRAFFIC_ANNOUNCEMENT": "traffic-announcements", "ROAD_WORK": "roadworks",
             "WEIGHT_RESTRICTION": "weight-restrictions", "EXEMPTED_TRANSPORT": "exempted-transports"}
    HEADERS = {"Digitraffic-User": "BMMonitor", "Accept-Encoding": "gzip"}

    def __init__(self, hub):
        super().__init__(hub)
        self.seen: dict[str, int] = {}
        self.active: list[dict] = []
        self.all: list[dict] = []          # kaikki Suomen aktiiviset (valitut tyypit) – autonäkymä suodattaa auton ympäriltä

    def center(self):
        if self.cfg.get("use_location", True):
            return self.loc
        c = self.cfg.get("center")
        return (c["lat"], c["lon"]) if c else None

    async def trv_obj(self, key: str) -> tuple[str, str]:
        """Objektityypin nimiavaruus ja versio: ensimmäinen, jonka palvelin tuntee."""
        if not getattr(self, "_trv_obj", None):
            last = None
            for cand in TRV_OBJECTS:
                try:
                    await trv_post(trv_query(key, include=False, obj=cand, limit=1))
                    self._trv_obj = cand
                    break
                except RuntimeError as e:
                    last = e
                    log.info("Trafikverket %s %s: %s", cand[0] or "-", cand[1], e)
            else:
                raise last
        return self._trv_obj

    async def check_trafikverket(self, types, radius, center, roads):
        from .keys import trafikverket_key
        key = trafikverket_key()
        if not key:
            raise ValueError(tr("Ruotsin tiedotteet ovat käytettävissä vain valmiissa ohjelmapaketeissa (avain puuttuu)"))
        if not center:
            raise ValueError(tr("Ruotsin tiedotteet haetaan säteellä: aseta säde ja sijainti"))
        # pisteen ympäriltä rajattu haku vain tarvittavin kentin; jos palvelin ei hyväksy kenttiä tai rajausta,
        # yritetään ilman niitä (viimeisenä koko maa)
        obj = await self.trv_obj(key)
        err = None
        for q in (trv_query(key, center, radius + 20, obj=obj), trv_query(key, center, radius + 20, include=False, obj=obj),
                  trv_query(key, include=False, obj=obj)):
            try:
                data = await trv_post(q)
                break
            except RuntimeError as e:
                err = e
                log.info("Trafikverket: %s", e)
        else:
            raise err
        return self._select(parse_trafikverket(data), types, radius, center, roads)

    async def check_vialietuva(self, types, radius, center, roads):
        if not (center or roads):
            raise ValueError(tr("Valitse sijainti tai tienumero"))
        return self._select(parse_vialietuva(await self.lt_data()), types, radius, center, roads)

    async def lt_data(self) -> list:
        """Koko maan tiedotteet (noin 100 kt); muuttuvat harvoin, joten haetaan enintään 10 min välein."""
        t, data = getattr(self, "_lt", (0.0, []))
        if time.time() - t > LT_TTL:
            data = json.loads(await fetch_text(LT_URL, 40, NA_UA))
            self._lt = (time.time(), data)
        return data

    @staticmethod
    def _select(found, types, radius, center, roads):
        """Kaikki voimassa olevat ja niistä säteelle tai valituille teille osuvat."""
        every, items = [], []
        for it in found:
            if it["type"] not in types or (it["end"] and it["end"] < time.time()):
                continue
            pts = [p for ln in it["geo"] for p in ln]
            d_km = min((distance_km(center[0], center[1], la, lo) for la, lo in pts), default=None) if center else None
            it["km"] = round(d_km, 1) if d_km is not None else None
            why = []
            if d_km is not None and d_km <= radius:
                why.append(dist(d_km))
            if it.get("road") in roads:
                why.append(tr("tie {roads}", roads=str(it["road"])))
            it["why"] = "; ".join(why)
            every.append(it)
            if why:
                items.append(it)
        return every, items

    async def check(self):
        types = [t for t in self.cfg.get("types", []) if t in TRAFFIC_TYPES] or ["TRAFFIC_ANNOUNCEMENT"]
        radius = float(self.cfg.get("radius_km") or 0)
        center = self.center() if radius > 0 else None
        provinces = set(self.cfg.get("provinces") or [])
        roads = {int(r) for r in self.cfg.get("roads") or []}
        src = self.cfg.get("source") or "digitraffic"
        if src != getattr(self, "_src", src):             # lähde vaihtui: vanhan maan tiedotteet pois
            self.active, self.all = [], []
            self.status.update(active=0)
        self._src = src
        if src == "trafikverket":
            every, items = await self.check_trafikverket(types, radius, center, roads)
            return self._publish(every, items)
        if src == "vialietuva":
            return self._publish(*await self.check_vialietuva(types, radius, center, roads))
        if not (center or provinces or roads):
            raise ValueError(tr("Valitse sijainti, maakunta tai tienumero"))
        items, every = [], []
        for it, geom, prov, rds in self.fi_items(await self.fi_features(types)):
            d_km = _min_dist(center, geom) if center else None
            why = []
            if center and d_km is not None and d_km <= radius:
                why.append(dist(d_km))
            if prov & provinces:
                why.append(", ".join(sorted(prov & provinces)))
            if rds & roads:
                why.append(tr("tie {roads}", roads=", ".join(str(r) for r in sorted(rds & roads))))
            it.update(km=d_km, why="; ".join(why))
            every.append(it)
            if why:
                items.append(it)
        self._publish(every, items)

    async def fi_features(self, types) -> list[dict]:
        feats = []
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        for t in types:
            d = await fetch_json(f"{self.API}{self.PATHS[t]}?from={now_iso}", headers=self.HEADERS)
            for f in d.get("features", []):
                traffic_v2_norm(f.get("properties") or {})
                feats.append(f)
        return feats

    @staticmethod
    def fi_items(feats: list[dict]):
        """Digitrafficin kohteet: (tiedote, geometria, maakunnat, tienumerot)."""
        for f in feats:
            p = f.get("properties", {})
            ann = (p.get("announcements") or [{}])[0]
            ld = (ann.get("locationDetails") or {}).get("roadAddressLocation") or {}
            pts = [x for x in (ld.get("primaryPoint"), ld.get("secondaryPoint")) if x]
            prov = {x.get("province") for x in pts if x.get("province")}
            muni = [x.get("municipality") for x in pts if x.get("municipality")]
            rds = {(x.get("roadAddress") or {}).get("road") for x in pts} - {None}
            feats_txt = ", ".join(x.get("name", "") for x in ann.get("features", []) if x.get("name"))
            tt = ann.get("timeAndDuration") or {}
            it = {"id": p.get("situationId"), "version": p.get("version") or 0, "short": short_traffic(p, ann),
                  "type": p.get("situationType"), "title": (ann.get("title") or "").strip(),
                  "what": feats_txt, "where": ((ann.get("location") or {}).get("description") or "").strip(),
                  "municipality": ", ".join(dict.fromkeys(muni)), "km": None, "why": "",
                  "time": _iso_to_ts(p.get("releaseTime")) or _iso_to_ts(p.get("versionTime")),
                  "start": _iso_to_ts(tt.get("startTime")), "end": _iso_to_ts(tt.get("endTime")),
                  "comment": (ann.get("comment") or "")[:300],
                  "geo": geo_lines(f.get("geometry")), "severe": bool(re.search(r"onnettomuus|suljettu|katkaistu",
                                                                                   short_traffic(p, ann).lower()))}
            yield it, f.get("geometry"), prov, rds

    @staticmethod
    def has_country(cc: str) -> bool:
        """Onko maan tiedotteet saatavilla tässä ohjelmapaketissa (Matkavahti)."""
        from .keys import trafikverket_key
        return cc in ("FI", "LT") or (cc == "SE" and bool(trafikverket_key()))

    async def nationwide(self, cc: str) -> list[dict]:
        """Maan kaikki voimassa olevat tiedotteet ilman rajausta (Matkavahti rajaa ne itse, joten sijaintia ei lähetetä)."""
        if cc == "FI":
            return [it for it, *_ in self.fi_items(await self.fi_features(("TRAFFIC_ANNOUNCEMENT", "ROAD_WORK", "WEIGHT_RESTRICTION")))]
        if cc == "SE":
            from .keys import trafikverket_key
            key = trafikverket_key()
            obj = await self.trv_obj(key)
            try:
                data = await trv_post(trv_query(key, obj=obj, limit=5000))
            except RuntimeError as e:                         # palvelin ei tunne jotakin kenttää: kaikki kentät
                log.info("Trafikverket: %s", e)
                data = await trv_post(trv_query(key, include=False, obj=obj, limit=5000))
            return parse_trafikverket(data)
        if cc == "LT":
            return parse_vialietuva(await self.lt_data())
        return []

    def _publish(self, every, items):
        self.all = every
        self.active = sorted(items, key=lambda i: (i["km"] if i["km"] is not None else 9999))
        self.status.update(active=len(items))
        for i in sorted(items, key=lambda i: i["time"] or 0):
            prev = self.seen.get(i["id"])
            self.seen[i["id"]] = i["version"]
            if not self.primed:
                continue
            if prev is None or (self.cfg.get("updates") and i["version"] > prev):
                lvl = "bad" if i.get("severe") or re.search(r"onnettomuus|suljettu|katkaistu", i["short"].lower()) else "warn"
                pt = next((ln[0] for ln in i.get("geo") or [] if ln), None)
                self.alert(f"🚧 {i['short']}", f"{i['why']}" + (f" · {i['where']}" if self.cfg.get("details") else ""),
                           i["short"], lvl, {"pos": pt, "ref": i["id"], "short": i["short"]} if pt else None)
        self.primed = True


    def near(self, center) -> list[dict]:
        """Kaikista aktiivisista ne, jotka ovat asetetun säteen sisällä annetusta pisteestä (autonäkymä)."""
        radius = float(self.cfg.get("radius_km") or 0) or 30
        out = []
        for i in self.all:
            pts = [pt for line in i.get("geo") or [] for pt in line]
            if not pts:
                continue
            d = min(distance_km(center[0], center[1], la, lo) for la, lo in pts)
            if d <= radius:
                out.append({**i, "km": round(d, 1)})
        return sorted(out, key=lambda i: i["km"])


def geo_lines(geom, max_pts: int = 60) -> list[list[list[float]]]:
    """GeoJSON (Point/LineString/Multi…/GeometryCollection) → viivat [[lat, lon], …], harvennettuna ja pyöristettynä."""
    out: list = []

    def line(coords):
        if not coords:
            return
        step = max(1, -(-len(coords) // max_pts))
        pts = coords[::step] + ([coords[-1]] if (len(coords) - 1) % step else [])
        out.append([[round(c[1], 5), round(c[0], 5)] for c in pts if isinstance(c, (list, tuple)) and len(c) >= 2])

    def walk(g):
        if not g:
            return
        t, c = g.get("type"), g.get("coordinates")
        if t == "Point" and c:
            line([c])
        elif t in ("LineString", "MultiPoint"):
            line(c)
        elif t in ("MultiLineString", "Polygon"):
            for x in c or []:
                line(x)
        elif t == "MultiPolygon":
            for poly in c or []:
                for x in poly:
                    line(x)
        elif t == "GeometryCollection":
            for x in g.get("geometries") or []:
                walk(x)
    walk(geom)
    return [x for x in out if x][:20]


# Tiedotteiden lyhennys: pitkät vakioilmaukset -> lyhyet, tärkeysjärjestyksessä (pienempi = tärkeämpi)
SHORT_FEATURES = [
    (r"^onnettomuus, jossa on mukana raskas ajoneuvo", "onnettomuus, raskas ajoneuvo", 0),
    (r"^onnettomuus", "onnettomuus", 0),
    (r"^tie on suljettu liikenteeltä", "tie suljettu", 1),
    (r"^tie on ajoittain suljettu", "tie ajoittain suljettu", 1),
    (r"kiertotie", "kiertotie", 2),
    (r"^ajokaistoja suljettu", "kaistoja suljettu", 3),
    (r"^ajokaista suljettu", "kaista suljettu", 3),
    (r"^ajokaistoja on kavennettu", "kaistat kavennettu", 4),
    (r"^liikenne on jonoutunut", "jonoa", 4),
    (r"^liikenne pysäytetään ajoittain", "pysäytyksiä", 5),
    (r"^liikenne ohjataan vuorotellen", "vuorottainen liikenne", 5),
    (r"liikennevalo", "liikennevalot", 6),
    (r"liikenteenohjaus", "liikenteenohjaus", 6),
    (r"^kelirikko", "kelirikko", 3),
    (r"^lauttaliikenne keskeytetään", "lauttaliikenne keskeytetty", 1),
    (r"^lautan kantavuus", "lautan kantavuus muuttunut", 6),
    (r"^ajoneuvon suurin sallittu massa", "max {q} t", 7),
    (r"^ajoneuvon suurin sallittu leveys", "leveys max {q} m", 7),
    (r"^ajoneuvon suurin sallittu korkeus", "korkeus max {q} m", 7),
    (r"^nopeusrajoitus", "nopeus {q}", 8),
    (r"^liikennejärjestelyt ovat muuttuneet", "järjestelyt muuttuneet", 8),
]


def _qty(v) -> str:
    try:
        f = float(v)
        return str(int(f)) if f.is_integer() else str(f).replace(".", ",")
    except (TypeError, ValueError):
        return ""


def _enum(v):
    """Digitraffic v2: luetteloarvot pienillä ja välilyönnein ("road work") → v1-muoto ("ROAD_WORK")."""
    return v.strip().upper().replace(" ", "_").replace("-", "_") if isinstance(v, str) else v


def traffic_v2_norm(props: dict) -> dict:
    """Liikennetiedotteen v2-ominaisuudet ohjelman sisäiseen (v1:n kaltaiseen) muotoon paikallaan."""
    for k in ("situationType", "trafficAnnouncementType"):
        if k in props:
            props[k] = _enum(props[k])
    for ann in props.get("announcements") or []:
        for ph in ann.get("roadWorkPhases") or []:
            if "workTypes" not in ph and "worktypes" in ph:
                ph["workTypes"] = ph.pop("worktypes")
            for w in ph.get("workTypes") or []:
                if isinstance(w, dict):
                    w["type"] = _enum(w.get("type"))
    return props


def short_traffic(props: dict, ann: dict, max_effects: int = 2) -> str:
    """Esim. 'Tie 4 Oulu–Ii: onnettomuus, raskas ajoneuvo, liikenteenohjaus'."""
    ld = (ann.get("locationDetails") or {}).get("roadAddressLocation") or {}
    pts = [x for x in (ld.get("primaryPoint"), ld.get("secondaryPoint")) if x]
    road = next(((x.get("roadAddress") or {}).get("road") for x in pts if (x.get("roadAddress") or {}).get("road")), None)
    munis = list(dict.fromkeys(re.sub(r"\s+(kunta|stad|kommun|kaupunki)$", "", x.get("municipality"))
                               for x in pts if x.get("municipality")))
    munis = [{"Pedersören": "Pedersöre"}.get(m, m) for m in munis]
    title = re.sub(r"\s+", " ", ann.get("title") or "").strip()
    # Tarkempi paikka (AlertC-sijaintinimet): "Välillä A - B" -> "A–B", "Paikasta A ..., suuntaan B" -> "A"
    p1, p2 = ld.get("primaryPoint") or {}, ld.get("secondaryPoint") or {}
    n1 = ((p1.get("alertCLocation") or {}).get("name") or "").strip()
    n2 = ((p2.get("alertCLocation") or {}).get("name") or "").strip()
    desc = ((ann.get("location") or {}).get("description") or "")
    segment = bool(n1 and n2 and n1 != n2 and re.search(r"Tarkempi paikka:\s*Välillä", desc))
    detail_full = f"{n1}–{n2}" if segment else n1
    street = (p1.get("roadName") or "").strip() if not road else ""
    if road:
        base = f"Tie {road} "
    elif street:
        base = f"{street} "
    else:
        base = ""
    if not road and not street:
        # aluetiedote tai tuntematon muoto: otsikon alku, esim. "Rautatienkatu, Tampere"
        place_plain = ", ".join(x.strip() for x in title.split(".")[0].split(",")[:2]).strip()
    else:
        place_plain = (base + "–".join(munis[:2])).strip()

    def make_place(detail: str) -> str:
        if not detail or not (road or street):
            return place_plain
        if detail.lower() in (street.lower(), *(m.lower() for m in munis)):
            return place_plain
        return f"{base}{munis[0] if munis else ''}, {detail}".replace(" ,", ",").strip()

    place = make_place(detail_full)
    effects: list[tuple[int, str]] = []
    for f in ann.get("features") or []:
        name = (f.get("name") or "").strip()
        low = name.lower()
        for pat, short, prio in SHORT_FEATURES:
            if re.search(pat, low):
                txt = short.format(q=_qty(f.get("quantity")))
                if "{q}" in short and not _qty(f.get("quantity")):
                    txt = short.split(" {q}")[0]
                effects.append((prio, txt))
                break
        else:
            if name:
                effects.append((9, name[0].lower() + name[1:]))
    # tietyön laji ja arvioitu viive
    event = ""
    delay = None
    for ph in ann.get("roadWorkPhases") or []:
        for w in ph.get("workTypes") or []:
            d = (w.get("description") or "").strip()
            if d and w.get("type") != "OTHER" and not event:
                event = d
        for r in ph.get("restrictions") or []:
            rn = (r.get("restriction") or {}).get("name", "")
            if "viivytys" in rn.lower() and "ruuhka" not in rn.lower():
                delay = _qty((r.get("restriction") or {}).get("quantity"))
    if not event and props.get("situationType") == "ROAD_WORK":
        event = "tietyö"
    if not event and props.get("situationType") == "WEIGHT_RESTRICTION":
        event = "painorajoitus"
    if not event and props.get("situationType") == "EXEMPTED_TRANSPORT":
        event = "erikoiskuljetus"
    seen, parts = {event.lower()} if event else set(), []
    for _, e in sorted(effects, key=lambda x: x[0]):
        if e.lower() not in seen:
            seen.add(e.lower())
            parts.append(e)
    parts = parts[:max_effects + (1 if parts and parts[0].startswith("onnettomuus") else 0)]
    if delay:
        parts.append(f"viive ~{delay} min")
    if place and event and place.lower() in event.lower() or (place and place.lower() in [p.lower() for p in parts]):
        place = ""
    prefix = "OHI: " if props.get("trafficAnnouncementType") == "ENDED" or "tilanne ohi" in title.lower() else ""

    def build(ps, pl):
        allp = ([event[0].upper() + event[1:]] if event else []) + ps
        text = ", ".join(allp) or "liikennetiedote"
        text = text[0].upper() + text[1:]
        return f"{prefix}{pl}: {text}" if pl else prefix + text

    out = build(parts, place)
    # Mahdu yhteen 67 merkin radioviestiin. Järjestys:
    # 1) pudota vähiten tärkeitä vaikutuksia, 2) välistä vain alkupiste, 3) lyhennä paikan nimeä,
    # 4) jätä tarkka paikka pois.
    while len(out) > 67 and len(parts) > 1:
        parts.pop()
        out = build(parts, place)
    if len(out) > 67 and segment:
        place = make_place(n1)
        out = build(parts, place)
    if len(out) > 67 and n1 and place != place_plain:
        over = len(out) - 67
        name = n1 if not segment else n1
        if len(name) - over - 1 >= 6:
            place = make_place(name[: len(name) - over - 1].rstrip(" -,") + ".")
            out = build(parts, place)
    if len(out) > 67 and place != place_plain:
        out = build(parts, place_plain)
    return out


def _min_dist(center, geom) -> float | None:
    if not geom:
        return None
    lat, lon = center
    best = None

    def walk(c):
        nonlocal best
        if not c:
            return
        if isinstance(c[0], (int, float)):
            d = distance_km(lat, lon, c[1], c[0])
            best = d if best is None or d < best else best
        else:
            step = max(1, len(c) // 50) if isinstance(c[0], list) and c and isinstance(c[0][0], (int, float)) else 1
            for x in c[::step]:
                walk(x)
            if step > 1:
                walk(c[-1])
    walk(geom.get("coordinates"))
    if geom.get("type") == "GeometryCollection":
        for g in geom.get("geometries", []):
            d = _min_dist(center, g)
            if d is not None and (best is None or d < best):
                best = d
    return best


# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# Satelliittien ylilennot
# --------------------------------------------------------------------------
def _hm(ts: float) -> str:
    return time.strftime("%H.%M" if get_lang() == "fi" else "%H:%M", time.localtime(ts))


def _compass(az: float) -> str:
    return bearing(int((az + 22.5) // 45))


class Satellites(Service):
    name = "satellites"
    title = "Satelliittien ylilennot"
    interval = 60
    RECOMPUTE = 1800

    def __init__(self, hub):
        super().__init__(hub)
        cache = None
        try:
            cache = hub.mon.cfg_path.parent / "satellites.json"
        except AttributeError:
            pass
        self.data = sat.SatData(cache)
        self.passes: list[dict] = []
        self.computed = (0.0, None)
        self.alerted: dict[tuple, float] = {}

    def _compute(self, lat, lon) -> list[dict]:
        out = []
        start = time.time() - 1200          # myös käynnissä oleva ylilento
        for n in self.data.active():
            try:
                orb = sat.Orbit(n, self.data.tle[n])
                out += sat.find_passes(orb, lat, lon, start, 25, 30, visible=(n == sat.ISS))
            except Exception as e:  # noqa: BLE001 – yksi rikkinäinen ratatieto ei kaada muita
                log.warning("Satelliitti %s: %s", n, e)
        return sorted(out, key=lambda p: p["aos"])

    async def _refresh(self):
        tle = await fetch_text(sat.TLE_URL, 60)
        tx = await fetch_json(sat.TX_URL, 120)
        self.data.update(tle, tx)

    def freqs(self, norad: int) -> list[str]:
        return [sat.freq_text(t) for t in self.data.tx.get(norad, [])[:3]]

    def _alert_text(self, p) -> tuple[str, str, str]:
        vis = p.get("visible") if self.cfg.get("iss_visible", True) else None
        mins = max(0, round((p["aos"] - time.time()) / 60))
        title = tr("🛰 {name} ylittää klo {t} ({m} min)", name=p["name"], t=_hm(p["aos"]), m=mins)
        body = tr("Nousu {a} {az1}, korkein {el}° {az2} klo {tca}, lasku {l} {az3}.", a=_hm(p["aos"]),
                  az1=_compass(p["aos_az"]), el=p["max_el"], az2=_compass(p["tca_az"]), tca=_hm(p["tca"]),
                  l=_hm(p["los"]), az3=_compass(p["los_az"]))
        if vis:
            body += " " + tr("Näkyy taivaalla klo {a}–{b} (korkeimmillaan {el}°).", a=_hm(vis["start"]),
                             b=_hm(vis["end"]), el=vis["max_el"])
        fr = self.freqs(p["norad"])
        if fr:
            body += " " + tr("Taajuudet: {f}.", f=", ".join(fr))
        sms = tr("{name} klo {t} max {el}° {az}", name=p["name"], t=_hm(p["aos"]), el=p["max_el"], az=_compass(p["tca_az"]))
        if vis:
            sms += " " + tr("näkyy {a}–{b}", a=_hm(vis["start"]), b=_hm(vis["end"]))
        elif fr:
            sms += " " + fr[0]
        return title, body, sms

    def wanted(self, p) -> bool:
        """Täyttääkö ylilento rajat: korkeuskulma tai (ISS) näkyvä ylilento."""
        if p["max_el"] >= float(self.cfg.get("min_el") or 0):
            return True
        return bool(p.get("visible") and self.cfg.get("iss_visible", True))

    async def check(self):
        if not self.loc:
            raise ValueError(tr("Aseta oma sijainti"))
        lat, lon = self.loc
        if self.data.stale():
            try:
                await self._refresh()
            except Exception as e:  # noqa: BLE001
                if not self.data.tle:
                    raise
                log.warning("Satelliittitietojen päivitys: %s (käytetään vanhoja)", friendly_error(e))
        now = time.time()
        key = (lat, lon, self.data.fetched)
        if now - self.computed[0] > self.RECOMPUTE or self.computed[1] != key:
            self.passes = await asyncio.get_running_loop().run_in_executor(None, self._compute, lat, lon)
            self.computed = (now, key)
        lead = float(self.cfg.get("lead_min") or 30) * 60
        alert_sats = set(self.cfg.get("alert_sats") or [])
        for p in self.passes:
            k = (p["norad"], p["aos"] // 60)
            if p["norad"] in alert_sats and self.wanted(p) and 0 < p["aos"] - now <= lead and k not in self.alerted:
                self.alerted[k] = now
                title, body, sms = self._alert_text(p)
                self.alert(title, body, sms, "info")
        self.alerted = {k: v for k, v in self.alerted.items() if now - v < 86400}
        self.status.update(sats=len(self.data.active()), data_time=self.data.fetched or None)

    def upcoming(self) -> list[dict]:
        now = time.time()
        alert_sats = set(self.cfg.get("alert_sats") or [])
        out = []
        for p in self.passes:
            if p["los"] < now or not self.wanted(p):
                continue
            if self.cfg.get("only_alerted") and p["norad"] not in alert_sats:
                continue
            out.append({**p, "freqs": self.freqs(p["norad"]), "alert": p["norad"] in alert_sats,
                        "visible": p.get("visible") if self.cfg.get("iss_visible", True) else None})
            if len(out) >= 25:
                break
        return out

    def map_data(self) -> dict:
        """Satelliitit-välilehti: hälytettävien satelliittien paikat, maajäljet, seuraava ylilento
        ja sen taivaskartan reitti."""
        now = time.time()
        lat, lon = self.loc or (None, None)
        out = {"time": now, "sun": sat.sun_subpoint(now), "location": None if lat is None else [lat, lon],
               "enabled": bool(self.cfg.get("enabled")), "sats": []}
        cache = getattr(self, "_orbits", {})
        for n in sorted(set(self.cfg.get("alert_sats") or [])):
            if n not in self.data.tle:
                continue
            orb = cache.get(n)
            if orb is None or orb.name != self.data.tle[n]["name"] or getattr(orb, "_l1", None) != self.data.tle[n]["l1"]:
                orb = sat.Orbit(n, self.data.tle[n])
                orb._l1 = self.data.tle[n]["l1"]
                cache[n] = orb
            tr_ = sat.track(orb, now, lat, lon)
            if not tr_:
                continue
            nxt = next((p for p in self.passes if p["norad"] == n and p["los"] > now), None)
            item = {"norad": n, "name": sat.short_name(self.data.tle[n]["name"]), "freqs": self.freqs(n), **tr_,
                    "pass": None}
            if nxt and lat is not None:
                item["pass"] = {**{k: nxt[k] for k in ("aos", "los", "tca", "max_el", "aos_az", "tca_az", "los_az")},
                                "visible": nxt.get("visible") if self.cfg.get("iss_visible", True) else None,
                                "path": sat.sky_path(orb, nxt["aos"], nxt["los"], lat, lon)}
            out["sats"].append(item)
        self._orbits = cache
        return out

    def sat_list(self) -> list[dict]:
        return [{"norad": n, "name": sat.short_name(self.data.tle[n]["name"]), "freqs": self.freqs(n)}
                for n in self.data.active()]


class ServiceHub:
    def __init__(self, mon):
        self.mon = mon
        self.services = {s.name: s for s in (Lightning(self), Warnings(self), SpaceWeather(self), Aurora(self),
                                             Radiation(self), Traffic(self), Satellites(self))}

    @property
    def cfg(self):
        return self.mon.cfg["services"]

    def touch(self):
        self.mon.touch()

    def alert(self, service: str, title: str, body: str, sms: str | None, level: str, extra: dict | None = None):
        w = self.mon.watcher
        w.seq += 1
        w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": service,
                             "service_title": tr(self.services[service].title), "title": title, "body": body,
                             "level": level, "call": "", "tg": None, "via": "", "sms": sms or "", **(extra or {})})
        if sms:
            self.mon.hub.announce("", sms, source=service, urgent=bool((extra or {}).get("urgent")))
        self.touch()

    def reconfigure(self, changed: set[str]):
        for name in changed:
            if name in self.services:
                self.services[name].reset()
        if "location" in changed:
            for n in ("lightning", "warnings", "traffic", "aurora", "radiation", "satellites"):
                self.services[n].reset()

    def snapshot(self) -> dict:
        loc = self.cfg["location"]
        out = {"location": {**loc, "locator": latlon_to_locator(loc["lat"], loc["lon"]) if loc.get("lat") is not None else ""}}
        act = getattr(self.mon, "act", None)              # kotimaan tieliikennelähde asennuksen tarkistukseen
        out["location"]["traffic_source"] = (suggest_sources(act.home_cc()).get("traffic") or {}).get("source", "") if act else ""
        L, W, S, T = (self.services[n] for n in ("lightning", "warnings", "space", "traffic"))
        out["lightning"] = {**L.status, "strikes": L.strikes[:10]}
        out["warnings"] = {**W.status, "items": [{k: w[k] for k in ("headline", "short", "description", "color", "onset", "expires", "here", "event", "id")}
                                                for w in W.active[:10]]}
        out["space"] = {**S.status, "recent": S.recent}
        out["traffic"] = {**T.status, "items": T.active[:15]}
        A, R = self.services["aurora"], self.services["radiation"]
        out["aurora"] = {**A.status, "stations": A.stations}
        out["radiation"] = {**R.status, "stations": R.stations}
        SA = self.services["satellites"]
        out["satellites"] = {**SA.status, "passes": SA.upcoming(), "sat_list": SA.sat_list()}
        out["provinces"] = PROVINCES
        out["ma_countries"] = {k: tr(v) for k, v in sorted(MA_COUNTRIES.items(), key=lambda x: tr(x[1]))}
        out["traffic_types"] = {k: tr(v) for k, v in TRAFFIC_TYPES.items()}
        return out

    async def run(self):
        await asyncio.gather(*(s.run() for s in self.services.values()))


# Maa (ISO 3166-1) → MeteoAlarmin syötteen nimi. Suomella ja Ahvenanmaalla on oma lähde (Ilmatieteen laitos).
CC_METEOALARM = {"AT": "austria", "BE": "belgium", "BA": "bosnia-herzegovina", "BG": "bulgaria", "HR": "croatia",
                 "CY": "cyprus", "CZ": "czechia", "DK": "denmark", "EE": "estonia", "FR": "france", "DE": "germany",
                 "GR": "greece", "HU": "hungary", "IS": "iceland", "IE": "ireland", "IL": "israel", "IT": "italy",
                 "LV": "latvia", "LT": "lithuania", "LU": "luxembourg", "MT": "malta", "MD": "moldova",
                 "ME": "montenegro", "NL": "netherlands", "MK": "republic-of-north-macedonia", "NO": "norway",
                 "PL": "poland", "PT": "portugal", "RO": "romania", "RS": "serbia", "SK": "slovakia",
                 "SI": "slovenia", "ES": "spain", "SE": "sweden", "CH": "switzerland", "UA": "ukraine",
                 "GB": "united-kingdom"}
CC_NWS = ("US", "PR", "VI", "GU", "MP", "AS")        # Yhdysvallat ja alueet, joista NWS vastaa
SOURCE_KEYS = {"warnings": ("source", "country"), "traffic": ("source",), "aurora": ("source",), "radiation": ("source",)}


def suggest_sources(cc: str) -> dict[str, dict]:
    """Palvelujen lähteet kotimaan mukaan. Puuttuva palvelu = maalle ei ole lähdettä."""
    if not cc:
        return {}
    fi = cc in ("FI", "AX")
    out = {"aurora": {"source": "fmi" if fi else "noaa"}, "radiation": {"source": "stuk" if fi else "safecast"}}
    if fi:
        out["warnings"] = {"source": "fmi", "country": ""}
        out["traffic"] = {"source": "digitraffic"}
    elif cc in CC_NWS:
        out["warnings"] = {"source": "nws", "country": ""}
    elif cc == "CA":
        out["warnings"] = {"source": "eccc", "country": ""}
    elif cc in CC_METEOALARM:
        out["warnings"] = {"source": "meteoalarm", "country": CC_METEOALARM[cc]}
    if cc == "SE":
        from .keys import trafikverket_key
        if trafikverket_key():
            out["traffic"] = {"source": "trafikverket"}
    elif cc == "LT":
        out["traffic"] = {"source": "vialietuva"}
    return out


def source_locked(sec: dict) -> bool:
    """Onko lähde käyttäjän oma valinta: vaihdettu itse, tai palvelu otettu käyttöön ennen kuin valinta kirjattiin."""
    by = sec.get("source_by")
    return by == "user" or (not by and bool(sec.get("enabled")))


def apply_sources(services: dict, cc: str) -> set[str]:
    """Asettaa ehdotetut lähteet niihin palveluihin, joissa käyttäjä ei ole valinnut lähdettä itse. Ei kytke mitään päälle."""
    changed = set()
    suggested = suggest_sources(cc)
    for name in SOURCE_KEYS if suggested else ():
        sec, sug = services[name], suggested.get(name)
        if source_locked(sec):
            continue
        if sug is None:
            sec["source_by"] = "none"                     # maalle ei ole lähdettä: edellisen maan ehdotus ei jää näkyviin
            continue
        before = json.dumps(sec, sort_keys=True)
        if name == "warnings" and sug.get("country") != sec.get("country"):
            sec["areas"] = []                             # edellisen maan alueet eivät kelpaa
        sec.update(sug, source_by="auto")
        if name == "radiation" and sug["source"] == "safecast" and float(sec.get("radius_km") or 0) < 10:
            sec["radius_km"] = 100
        if json.dumps(sec, sort_keys=True) != before:
            changed.add(name)
    return changed


def normalize_services(new: dict, old: dict) -> tuple[dict, set[str]]:
    out = json.loads(json.dumps(old))
    changed = set()

    def setb(sec, key):
        if key in new.get(sec, {}):
            out[sec][key] = bool(new[sec][key])

    def setn(sec, key, lo, hi):
        if key in new.get(sec, {}):
            out[sec][key] = min(hi, max(lo, float(new[sec][key] or lo)))

    if "location" in new:
        loc = new["location"]
        if loc.get("text") is not None:
            text = str(loc["text"]).strip()
            if text:
                lat, lon = parse_location(text)
                out["location"] = {"lat": lat, "lon": lon, "label": text}
            else:
                out["location"] = {"lat": None, "lon": None, "label": ""}
        elif loc.get("lat") is not None:
            lat, lon = float(loc["lat"]), float(loc["lon"])
            out["location"] = {"lat": round(lat, 5), "lon": round(lon, 5), "label": loc.get("label") or f"{lat:.5f}, {lon:.5f}"}
    for sec in ("lightning", "warnings", "space", "traffic", "aurora", "radiation", "satellites"):
        if sec in new:
            setb(sec, "enabled")
            setb(sec, "sms")
    setn("lightning", "radius_km", 1, 300)
    setn("lightning", "cooldown_min", 0, 1440)
    setb("lightning", "ground_only")
    nw = new.get("warnings", {})
    if "source" in nw:
        out["warnings"]["source"] = nw["source"] if nw["source"] in WARN_SOURCES else "fmi"
    if "country" in nw:
        c = str(nw["country"] or "")
        if c and c not in MA_COUNTRIES:
            raise ValueError(tr("Tuntematon maa: {c}", c=c))
        out["warnings"]["country"] = c
    if "areas" in nw:
        a = nw["areas"]
        a = re.split(r"[;\n]" if ";" in a or "\n" in a else ",", a) if isinstance(a, str) else a
        out["warnings"]["areas"] = [str(x).strip()[:80] for x in a if str(x).strip()][:30]
    if out["warnings"].get("source") == "meteoalarm" and out["warnings"].get("enabled") and not out["warnings"].get("country"):
        raise ValueError(tr("Valitse maa"))
    if new.get("aurora", {}).get("source") in ("fmi", "noaa"):
        out["aurora"]["source"] = new["aurora"]["source"]
    setn("aurora", "min_prob", 1, 100)
    if new.get("warnings", {}).get("min_color") in COLORS:
        out["warnings"]["min_color"] = new["warnings"]["min_color"]
    setb("warnings", "traffic_weather")
    setn("space", "kp_threshold", 1, 9)
    setb("space", "forecasts")
    setb("space", "flares")
    setn("aurora", "threshold_nt", 20, 2000)
    setb("aurora", "dark_only")
    setb("aurora", "skip_overcast")
    if new.get("radiation", {}).get("source") in ("stuk", "safecast"):
        out["radiation"]["source"] = new["radiation"]["source"]
    setn("radiation", "threshold", 0.1, 100)
    setn("radiation", "radius_km", 0, 1500)
    setn("satellites", "lead_min", 1, 240)
    setn("satellites", "min_el", 0, 90)
    setb("satellites", "iss_visible")
    setb("satellites", "only_alerted")
    if "alert_sats" in new.get("satellites", {}):
        ids = []
        for x in new["satellites"]["alert_sats"] or []:
            try:
                ids.append(int(x))
            except (TypeError, ValueError):
                continue
        out["satellites"]["alert_sats"] = sorted(set(ids))[:100]
    if new.get("traffic", {}).get("source") in TRAFFIC_SOURCES:
        out["traffic"]["source"] = new["traffic"]["source"]
    setb("traffic", "use_location")
    setb("traffic", "updates")
    setb("traffic", "details")
    setn("traffic", "radius_km", 0, 500)
    trf = new.get("traffic", {})
    if "provinces" in trf:
        out["traffic"]["provinces"] = [p for p in trf["provinces"] if p in PROVINCES]
    if "roads" in trf:
        r = trf["roads"]
        r = r.replace(",", " ").split() if isinstance(r, str) else r
        roads = []
        for x in r:
            x = str(x).strip()
            if not x:
                continue
            if not x.isdigit():
                raise ValueError(tr("Tienumeron pitää olla numero: {x}", x=x))
            roads.append(int(x))
        out["traffic"]["roads"] = roads
    if "types" in trf:
        out["traffic"]["types"] = [t for t in trf["types"] if t in TRAFFIC_TYPES] or ["TRAFFIC_ANNOUNCEMENT"]
    if "center" in trf:
        c = str(trf["center"] or "").strip()
        if c:
            lat, lon = parse_location(c)
            out["traffic"]["center"] = {"lat": lat, "lon": lon, "label": c}
        else:
            out["traffic"].pop("center", None)
    for k, keys in SOURCE_KEYS.items():                  # käyttäjä vaihtoi lähteen → ohjattu käyttöönotto ei muuta sitä
        if any(out[k].get(x) != (old.get(k) or {}).get(x) for x in keys):
            out[k]["source_by"] = "user"
    for k in out:
        if out[k] != old.get(k):
            changed.add(k)
    if out["radiation"].get("source") == "safecast" and out["radiation"].get("radius_km", 0) < 10:
        raise ValueError(tr("Safecastissa säde on 10–1500 km"))
    for sec in ("lightning", "warnings", "traffic", "aurora", "radiation", "satellites"):
        if sec == "radiation" and not out[sec].get("radius_km") and out[sec].get("source") != "safecast":
            continue
        if sec == "warnings" and out[sec].get("source") == "meteoalarm" and out[sec].get("areas"):
            continue
        if out[sec].get("enabled") and out["location"].get("lat") is None and not (
                sec == "traffic" and (not out["traffic"].get("use_location") and out["traffic"].get("center")
                                      or out["traffic"]["provinces"] or out["traffic"]["roads"])):
            raise ValueError(tr("Aseta ensin oma sijainti (koordinaatit tai lokaattori)"))
    return out, changed
