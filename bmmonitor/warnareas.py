"""Säävaroitusten alueet APRS-kartalle (taso "Säävaroitukset").

Lähde on sama kuin säävaroituspalvelussa (Palvelut → Säävaroitukset), mutta kartalla näkyvät kaikki lähteen voimassa
olevat varoitukset, eivät vain oman sijainnin. Haku tehdään vain, kun taso on näkyvissä.

- Ilmatieteen laitos: alueiden rajat ovat CAP-syötteessä.
- MeteoAlarm: osalla maista rajat ovat syötteessä. Muilla on alueen tunnus (EMMA_ID, NUTS…), ja rajat haetaan
  MeteoAlarmin julkaisemasta geokooditiedostosta (noin 31 Mt). Se ladataan kerran käyttäjän omalle koneelle,
  yksinkertaistetaan ja tallennetaan asetuskansioon. Tiedostoa ei jaeta ohjelman mukana.
- NWS: rajat NOAA:n karttapalvelusta (WWA MapServer) näkyvän alueen mukaan, vakavuus rajapinnasta api.weather.gov.
- Environment Canada: rajat ovat varoituksissa, haku näkyvän alueen mukaan."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import math
import time
from pathlib import Path
from urllib.parse import quote

from .i18n import get_lang, tr
from .services import (COLORS, ECCC_URL, MA_COUNTRIES, MA_FEED, NA_UA, NWS_COLOR, Warnings, _iso_to_ts, _span, fetch_text,
                       parse_cap_feed, parse_eccc, parse_meteoalarm)

log = logging.getLogger("bmmonitor.warnareas")

TTL = 280                                   # hieman alle selaimen 5 min päivitysvälin
GEO_REPO = "https://gitlab.com/api/v4/projects/72863924/repository/tree?per_page=100"      # meteoalarm-pm-group/documents
GEO_RAW = "https://gitlab.com/meteoalarm-pm-group/documents/-/raw/master/{}"
GEO_KNOWN = ("MeteoAlarm_Geocodes_2026_11_13.json", "MeteoAlarm_Geocodes-Aliases_2026_11_13.csv")
GEO_CHECK = 30 * 86400                      # uudempaa tiedostoa kysytään kerran kuussa
GEO_RETRY = 1800
GEO_MAX = 80_000_000
WWA = ("https://mapservices.weather.noaa.gov/eventdriven/rest/services/WWA/watch_warn_adv/MapServer/1/query?where=1%3D1"
       "&geometry={bbox}&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&spatialRel=esriSpatialRelIntersects"
       "&outFields=prod_type,sig,cap_id,onset,ends,expiration,issuance&maxAllowableOffset={tol}&geometryPrecision=3&f=geojson")
NWS_SEV = "https://api.weather.gov/alerts/active?status=actual&severity=Extreme,Severe"
MAX_BBOX_DEG = 150                          # koko maailman näkymästä ei haeta
SOURCES = {"fmi": ("Ilmatieteen laitos", "https://www.ilmatieteenlaitos.fi/varoitukset"),
           "meteoalarm": ("EUMETNET – MeteoAlarm", "https://meteoalarm.org"),
           "nws": ("NWS / NOAA", "https://www.weather.gov"),
           "eccc": ("Environment and Climate Change Canada", "https://weather.gc.ca/warnings/index_e.html")}

# Käyttöehtojen mukaan yhden maan varoituksissa näytetään myös maan sääpalvelun nimi
MA_PROVIDER = {
    "austria": "GeoSphere Austria", "belgium": "RMI", "bosnia-herzegovina": "FHMZ / RHMZ", "bulgaria": "NIMH", "croatia": "DHMZ",
    "cyprus": "Department of Meteorology", "czechia": "ČHMÚ", "denmark": "DMI", "estonia": "Keskkonnaagentuur", "finland": "Ilmatieteen laitos",
    "france": "Météo-France", "germany": "DWD", "greece": "HNMS", "hungary": "HungaroMet", "iceland": "Veðurstofa Íslands",
    "ireland": "Met Éireann", "israel": "IMS", "italy": "Aeronautica Militare", "latvia": "LVĢMC", "lithuania": "LHMT",
    "luxembourg": "MeteoLux", "malta": "MetOffice Malta", "moldova": "SHS", "montenegro": "ZHMS", "netherlands": "KNMI",
    "republic-of-north-macedonia": "UHMR", "norway": "MET Norway", "poland": "IMGW-PIB", "portugal": "IPMA", "romania": "ANM",
    "serbia": "RHMZ", "slovakia": "SHMÚ", "slovenia": "ARSO", "spain": "AEMET", "sweden": "SMHI", "switzerland": "MeteoSwiss",
    "ukraine": "UkrHMC", "united-kingdom": "Met Office"}


# ---------- geometria: monikulmio = [ulkoreuna, reikä, …], piste = (lat, lon) ----------
def simplify(ring: list, tol: float) -> list:
    """Douglas–Peucker (astetta, pituusaste kutistettu leveysasteen mukaan). Alle 3 pisteen tulos = tyhjä."""
    if len(ring) < 5:
        return [(round(a, 3), round(b, 3)) for a, b in ring]
    k = max(0.2, math.cos(math.radians(ring[0][0])))
    pts, last = [ring[0]], ring[0]
    for p in ring[1:-1]:                    # tiheät rajat ensin harvemmiksi: nopeampi
        if abs(p[0] - last[0]) + abs(p[1] - last[1]) * k > tol / 2:
            pts.append(p)
            last = p
    pts.append(ring[-1])
    far = max(range(len(pts)), key=lambda i: (pts[i][0] - pts[0][0]) ** 2 + ((pts[i][1] - pts[0][1]) * k) ** 2)
    keep = {0, far, len(pts) - 1}           # rengas on suljettu: jaetaan kauimmaisesta pisteestä
    stack = [(0, far), (far, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ay, ax = pts[a][0], pts[a][1] * k
        dy, dx = pts[b][0] - ay, pts[b][1] * k - ax
        n = math.hypot(dx, dy)
        best, bi = tol, 0
        for i in range(a + 1, b):
            y, x = pts[i][0] - ay, pts[i][1] * k - ax
            d = abs(dx * y - dy * x) / n if n else math.hypot(x, y)
            if d > best:
                best, bi = d, i
        if bi:
            keep.add(bi)
            stack += [(a, bi), (bi, b)]
    out = []
    for i in sorted(keep):
        q = (round(pts[i][0], 3), round(pts[i][1], 3))
        if not out or q != out[-1]:
            out.append(q)
    return out if len(set(out)) >= 3 else []


def simplify_poly(poly: list, tol: float) -> list:
    rings = [simplify(r, tol) for r in poly]
    return [rings[0], *[r for r in rings[1:] if r]] if rings and rings[0] else []


def geo_polys(geom: dict | None) -> list:
    """GeoJSON (lon, lat) → monikulmiot reikineen (lat, lon)."""
    if not geom:
        return []
    polys = [geom["coordinates"]] if geom.get("type") == "Polygon" else geom.get("coordinates") or [] if geom.get("type") == "MultiPolygon" else []
    return [[[(float(c[1]), float(c[0])) for c in r] for r in p if len(r) >= 3] for p in polys if p]


def near_polys(lat: float, lon: float, polys: list, margin_km: float = 1.0) -> bool:
    """Onko piste alueella tai enintään margin_km sen reunasta. Tallennetut rajat ovat yksinkertaistettuja, joten
    alueen reunalla varoitetaan mieluummin molempien alueiden varoituksista kuin jätetään jotain pois."""
    ky, kx = 110.6, 111.3 * math.cos(math.radians(lat))
    for poly in polys:
        inside, best = False, None
        for ring in poly:
            for (y1, x1), (y2, x2) in zip(ring, [*ring[1:], ring[0]]):
                if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                    inside = not inside                     # parillisuussääntö: reiät jäävät ulkopuolelle
                ay, ax, by, bx = (y1 - lat) * ky, (x1 - lon) * kx, (y2 - lat) * ky, (x2 - lon) * kx
                dy, dx = by - ay, bx - ax
                n = dy * dy + dx * dx
                t = max(0.0, min(1.0, -(ay * dy + ax * dx) / n)) if n else 0.0
                d = math.hypot(ay + t * dy, ax + t * dx)
                best = d if best is None else min(best, d)
        if inside or (best is not None and best <= margin_km):
            return True
    return False


def drop_tiny(polys: list, size: float) -> list:
    """Pois saaret, jotka eivät erotu tässä mittakaavassa; suurin jää aina."""
    def extent(poly):
        la, lo = [p[0] for p in poly[0]], [p[1] for p in poly[0]]
        return max(max(la) - min(la), max(lo) - min(lo))
    if len(polys) < 2:
        return polys
    big = max(polys, key=extent)
    return [p for p in polys if p is big or extent(p) > size]


# ---------- MeteoAlarmin aluerajat ----------
class Geocodes:
    """EMMA-alueiden rajat ja muiden aluetunnusten (NUTS, WARNCELLID…) vastaavuudet."""

    def __init__(self, folder: Path | None):
        self.path = folder / "meteoalarm_areas.json" if folder else None
        self.areas: dict[str, list] | None = None
        self.alias: dict[str, list] = {}
        self.name = ""
        self.checked = 0.0
        self.error = ""
        self.busy = False
        self._task: asyncio.Task | None = None

    def _load(self) -> dict | None:
        try:
            return json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.is_file() else None
        except (OSError, ValueError):
            return None

    async def ensure(self):
        """Lukee tallennetut rajat. Käynnistää latauksen taustalle, jos niitä ei ole tai uudempi voi olla saatavilla."""
        if self.areas is None and not self.busy:
            d = await asyncio.to_thread(self._load)
            if d and d.get("areas"):
                self.areas, self.alias, self.name, self.checked = d["areas"], d.get("alias") or {}, d.get("name", ""), d.get("checked", 0)
        due = self.checked + (GEO_CHECK if self.areas else GEO_RETRY)
        if not self.busy and time.time() > due:
            self.busy = True
            self._task = asyncio.create_task(self._update())

    async def ready(self):
        """Kuten ensure(), mutta odottaa ensimmäisen latauksen loppuun (hälytykset tarvitsevat rajat heti)."""
        await self.ensure()
        if self.areas is None and self._task:
            await asyncio.shield(self._task)

    async def _update(self):
        try:
            names = GEO_KNOWN
            try:
                files = [x["path"] for x in json.loads(await fetch_text(GEO_REPO, 30))]
                geo = sorted(f for f in files if f.startswith("MeteoAlarm_Geocodes_") and f.endswith(".json"))
                ali = sorted(f for f in files if f.startswith("MeteoAlarm_Geocodes-Aliases_") and f.endswith(".csv"))
                if geo and ali:
                    names = (geo[-1], ali[-1])
            except Exception as e:  # noqa: BLE001
                log.info("MeteoAlarmin aluetiedostojen luettelo: %s", e)
            self.checked = time.time()
            if self.areas is None or names[0] != self.name:
                raw = await self._get(GEO_RAW.format(quote(names[0])))
                ali_txt = (await self._get(GEO_RAW.format(quote(names[1])))).decode("utf-8", "replace")
                self.areas, self.alias = await asyncio.to_thread(parse_geocodes, raw, ali_txt)
                self.name = names[0]
                log.info("MeteoAlarmin aluerajat: %s, %d aluetta", self.name, len(self.areas))
            self.error = ""
            if self.path:
                await asyncio.to_thread(self._save)
        except Exception as e:  # noqa: BLE001
            from .messaging import friendly_error
            self.checked = time.time()
            self.error = friendly_error(e)
            log.info("MeteoAlarmin aluerajat: %s", e)
        finally:
            self.busy = False

    async def _get(self, url: str) -> bytes:
        from .messaging import http_session, read_body
        async with http_session(600) as s:
            async with s.get(url) as r:
                r.raise_for_status()
                return await read_body(r, GEO_MAX)

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"name": self.name, "checked": self.checked, "areas": self.areas, "alias": self.alias},
                                  separators=(",", ":")), encoding="utf-8")
        tmp.replace(self.path)

    def find(self, codes: list[str]) -> list:
        for c in codes:
            if self.areas and c in self.areas:
                return self.areas[c]
        return [p for c in codes for e in self.alias.get(c, []) for p in (self.areas or {}).get(e, [])]


def parse_geocodes(raw: bytes, aliases: str) -> tuple[dict, dict]:
    areas: dict[str, list] = {}
    for f in json.loads(raw).get("features") or []:
        code = (f.get("properties") or {}).get("code")
        polys = [p for p in (simplify_poly(x, 0.006) for x in geo_polys(f.get("geometry"))) if p]
        if code and polys:
            areas[code] = polys
    alias: dict[str, list] = {}
    for r in csv.DictReader(io.StringIO(aliases)):
        if r.get("ALIAS_CODE") and r.get("CODE") in areas:
            alias.setdefault(r["ALIAS_CODE"], []).append(r["CODE"])
    return areas, alias


# ---------- kartan tiedot ----------
def _label(w: dict) -> str:
    """Varoituksen nimi ilman väriä ja aikaa: ne näytetään kartalla erikseen."""
    s = w.get("event") or w.get("headline") or tr("Säävaroitus")
    return s[:1].upper() + s[1:]


def build(items: list[dict], now: float | None = None) -> dict:
    """items: {event, color, onset, expires, sent, prob, areas: [{name, polys}]} → varoitukset ja alueet.
    Samanrajaiset alueet yhdistetään: yksi alue, jolla on monta varoitusta (väri vakavimman mukaan)."""
    now = now or time.time()
    warns, areas = [], {}
    for w in sorted(items, key=lambda x: (-COLORS.get(x["color"], 1), x.get("onset") or 0)):
        if w.get("expires") and w["expires"] <= now:
            continue
        shapes = [(a["name"], a["polys"]) for a in w["areas"] if a["polys"]]
        if not shapes:
            continue
        n = len(warns)
        warns.append({"c": w["color"] if w["color"] in COLORS else "yellow", "e": _label(w), "t": _span(w.get("onset"), w.get("expires")),
                      "later": bool(w.get("onset") and w["onset"] > now + 60), "sent": w.get("sent"), "prob": w.get("prob"), "d": w.get("text") or ""})
        for name, polys in shapes:
            key = json.dumps(polys)                  # levyltä luetut rajat ovat listoja, muut monikkoja
            a = areas.setdefault(key, {"n": name, "w": [], "p": polys})
            if n not in a["w"]:
                a["w"].append(n)
    return {"warnings": warns, "areas": list(areas.values())}


class WarnAreas:
    def __init__(self, mon, folder: Path | None = None, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.geo = Geocodes(folder)
        self.cache: dict[tuple, tuple[float, dict]] = {}
        self._sev: tuple[float, dict] = (0.0, {})
        self._lock = asyncio.Lock()

    @property
    def cfg(self) -> dict:
        return self.mon.cfg["services"]["warnings"]

    async def get(self, bbox: tuple[float, float, float, float]) -> dict:
        """bbox = (länsi, etelä, itä, pohjoinen). Vastauksessa bbox kertoo, mille alueelle tiedot haettiin (puuttuu = koko maa)."""
        src = self.cfg.get("source") or "fmi"
        name, url = SOURCES.get(src, (src, ""))
        out = {"ok": True, "source": src, "name": name, "url": url, "warnings": [], "areas": [], "note": "", "country": ""}
        if src == "meteoalarm":
            c = self.cfg.get("country")
            out["country"] = tr(MA_COUNTRIES.get(c, ""))
            out["name"] = " / ".join(x for x in (MA_PROVIDER.get(c), name) if x)
        if self.demo:
            return {**out, **demo_areas(bbox)}
        local = src in ("nws", "eccc")
        if local:
            w, s, e, n = bbox
            if e - w > MAX_BBOX_DEG or n - s > MAX_BBOX_DEG:
                return {**out, "note": tr("Lähennä karttaa, niin varoitusalueet näkyvät.")}
            bbox = (math.floor(w), math.floor(s), math.ceil(e), math.ceil(n))       # täysiin asteisiin: pieni siirto ei hae uudelleen
            out["bbox"] = bbox
        key = (src, self.cfg.get("country"), self.cfg.get("traffic_weather", True), get_lang(), bbox if local else None)
        try:
            async with self._lock:                  # monta selainta: yksi haku kerrallaan
                hit = self.cache.get(key)
                if not hit or time.time() - hit[0] > TTL:
                    items, note = await getattr(self, "_" + src)(bbox)
                    data = {**await asyncio.to_thread(build, items), "note": note}
                    soon = note and (self.geo.busy or self.geo.areas is not None)      # lataus kesken tai valmistui juuri: pian uudelleen
                    hit = (time.time() - (TTL - 8 if soon else 0), data)
                    if len(self.cache) > 12:
                        self.cache.pop(min(self.cache, key=lambda k: self.cache[k][0]))
                    self.cache[key] = hit
            return {**out, **hit[1], "busy": self.geo.busy and src == "meteoalarm"}
        except Exception as e:  # noqa: BLE001
            from .messaging import friendly_error
            log.info("Varoitusalueet (%s): %s", src, e)
            return {**out, "ok": False, "error": friendly_error(e)}

    async def _fmi(self, _bbox):
        items = await asyncio.to_thread(parse_cap_feed, await fetch_text(Warnings.FEED, 60), get_lang())
        gone = {r for w in items if w["msgType"] == "Cancel" for r in w["references"].replace(",", " ").split()}
        out = []
        for w in items:
            if w["msgType"] == "Cancel" or w["id"] in gone or (w["code"] == "trafficWeather" and not self.cfg.get("traffic_weather", True)):
                continue
            out.append({**w, "prob": (w.get("params") or {}).get("probability"),
                        "text": (w["description"].split(": ", 1)[-1])[:300],       # "Liikennesää: Ajokeli muuttuu…" → pelkkä kuvaus
                        "areas": [{"name": a["name"], "polys": await asyncio.to_thread(_simple, a["polygons"])} for a in w["areas"]]})
        return out, ""

    async def _meteoalarm(self, _bbox):
        country = self.cfg.get("country") or ""
        if country not in MA_COUNTRIES:
            raise ValueError(tr("Valitse maa"))
        items = await asyncio.to_thread(parse_meteoalarm, await fetch_text(MA_FEED.format(country), 60))
        note = ""
        if any(not a["polygons"] and a["codes"] for w in items for a in w["areas"]):
            await self.geo.ensure()
            if self.geo.areas is None:
                note = tr("Haetaan maan aluerajoja (noin 31 Mt, vain kerran). Alueet tulevat näkyviin hetken kuluttua.") if self.geo.busy \
                    else tr("Aluerajoja ei saatu: {e}", e=self.geo.error or "?")
        out = []
        for w in items:
            out.append({**w, "areas": [{"name": a["name"], "polys": await asyncio.to_thread(_simple, a["polygons"]) if a["polygons"]
                                        else self.geo.find(a["codes"])} for a in w["areas"]]})
        return out, note

    async def _severity(self) -> dict:
        """Vakavuus varoituksen tunnisteella (karttapalvelu ei kerro sitä); samat värit kuin hälytyksissä."""
        if time.time() - self._sev[0] > TTL:
            d = json.loads(await fetch_text(NWS_SEV, 60, {**NA_UA, "Accept": "application/geo+json"}))
            self._sev = (time.time(), {f["properties"]["id"]: f["properties"].get("severity") for f in d.get("features") or []
                                       if (f.get("properties") or {}).get("id")})
        return self._sev[1]

    async def _nws(self, bbox):
        tol = max(0.002, min(0.1, (bbox[2] - bbox[0]) / 700))
        url = WWA.format(bbox=",".join(str(x) for x in bbox), tol=round(tol, 4))
        txt, sev = await asyncio.gather(fetch_text(url, 60, NA_UA), self._severity())
        d = json.loads(txt)
        if d.get("error"):
            raise ValueError(str(d["error"].get("message") or d["error"])[:200])
        out = {}
        for f in d.get("features") or []:
            p = f.get("properties") or {}
            w = out.setdefault(p.get("cap_id") or f.get("id"), {
                "event": p.get("prod_type") or "", "color": NWS_COLOR.get(sev.get(p.get("cap_id")), "yellow"),
                "onset": _iso_to_ts(p.get("onset")) or _iso_to_ts(p.get("issuance")),
                "expires": _iso_to_ts(p.get("ends")) or _iso_to_ts(p.get("expiration")), "sent": _iso_to_ts(p.get("issuance")), "areas": []})
            w["areas"].append({"name": "", "polys": drop_tiny(geo_polys(f.get("geometry")), 3 * tol)})
        return list(out.values()), ""

    async def _eccc(self, bbox):
        d = json.loads(await fetch_text(ECCC_URL.format(*(float(x) for x in bbox)), 60, NA_UA))
        geo = {id(f): geo_polys(f.get("geometry")) for f in d.get("features") or []}
        items = parse_eccc(d, get_lang())
        for w, f in zip(items, d.get("features") or []):
            w["areas"] = [{"name": w["areas"][0]["name"], "polys": [p for p in (simplify_poly(x, 0.01) for x in geo[id(f)]) if p]}]
        return [w for w in items if w["msgType"] != "Cancel"], ""


def _simple(polygons: list) -> list:
    return [p for p in (simplify_poly([r], 0.003) for r in polygons) if p]


def demo_areas(bbox) -> dict:
    la, lo, now = (bbox[1] + bbox[3]) / 2, (bbox[0] + bbox[2]) / 2, time.time()

    def box(dy, dx, h, w):
        return [[[(round(la + dy + a * h, 3), round(lo + dx + b * w, 3)) for a, b in ((0, 0), (1, .1), (1.1, .9), (.1, 1), (0, 0))]]]
    return build([
        {"event": tr("Tuulivaroitus (demo)"), "color": "orange", "onset": now - 3600, "expires": now + 6 * 3600, "sent": now - 7200,
         "areas": [{"name": "Demo 1", "polys": box(.05, .1, .3, .6)}]},
        {"event": tr("Liikennesää (demo)"), "color": "yellow", "onset": now + 7200, "expires": now + 20 * 3600, "sent": now - 3600,
         "areas": [{"name": "Demo 1", "polys": box(.05, .1, .3, .6)}, {"name": "Demo 2", "polys": box(-.4, -.6, .35, .7)}]}], now)
