"""Aktivoinnit: POTA- ja WWFF-aktivoijien spotit, POTAn suunnitellut aktivoinnit ja JOTA-viikonloppu.

Lähteet (avoimet, ei avainta; haku vain, kun Aktivoinnit on kytketty päälle):
- POTA: https://api.pota.app/spot/activator (käynnissä olevat), https://api.pota.app/activation (suunnitellut)
- WWFF: https://spots.wwff.co/static/spots.json
SOTA ei ole mukana: SOTA-rajapinnan käyttöehdot vaativat ennakkohyväksynnän (ks. README).

Alue määräytyy ohjelman kotisijainnista (Ohjelma → Kotisijainti), ei kiinteästi mistään maasta:
kotimaa (Natural Earth -maarajat, static/countries.json), enintään 500 tai 1500 km, oma säde tai koko maailma.

Kohteiden sijainnit (suunnitellut aktivoinnit): spottien koordinaatit muistiin ja POTAn puistot
https://api.pota.app/park/<ref> (enintään REF_FETCH_MAX uutta kerrallaan, välimuisti 60 vrk). WWFF-kohteille
ei ole yksittäistä hakua (koko luettelo ~25 Mt), joten niille käytetään aiemmista spoteista opittua sijaintia.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import math
import re
import time
from pathlib import Path

from . import __version__, logquiet
from .i18n import tr

log = logging.getLogger("bmmonitor.activations")

POTA_SPOTS = "https://api.pota.app/spot/activator"
POTA_PLANNED = "https://api.pota.app/activation"
WWFF_SPOTS = "https://spots.wwff.co/static/spots.json"
WWFF_AGENDA = "https://spots.wwff.co/static/agendas.json"
POTA_PARK = "https://api.pota.app/park/{ref}"
POTA_SPOT_POST = "https://api.pota.app/spot"      # sama kuin pota.app:n Add Spot -lomake (POTAn lupa 6.12.2026)
WWFF_API = "https://spots.wwff.co/api"            # WWFF Spotline, avain X-API-Key-otsakkeessa (avain saatu 7.12.2026)
WWFF_REF_RE = re.compile(r"^[A-Z0-9]{1,4}FF-\d{4}$")
WWFF_MODES = ("SSB", "CW", "FM", "AM", "FT8", "FT4", "RTTY", "PSK31", "JS8", "DATA")
UA = f"MonitorForAmateurRadio/{__version__} (+https://github.com/hannulma/monitor-for-amateur-radio)"
SELF_SPOT_GAP = 60          # oma ilmoitus enintään kerran minuutissa
POTA_MODES = ("SSB", "CW", "FM", "AM", "FT8", "FT4", "RTTY", "PSK31", "JS8", "DATA")
POTA_REF_RE = re.compile(r"^[A-Z0-9]{1,4}-\d{4,5}$")
REF_FETCH_MAX = 25          # uusia puistohakuja yhdellä suunniteltujen kierroksella
REF_KEEP = 60 * 24 * 3600
AREA_KM_MIN, AREA_KM_MAX = 5, 5000
APRS_WATCH_MAX = 40         # aktivoijia APRS-IS-suodattimessa enintään
APRS_KEEP = 6 * 3600        # aktivoijan APRS-sijainti näkyy kartalla 6 h
ARRIVE_KM = 2.0             # "saapui kohteeseen": APRS-sijainti näin lähellä kohteen pistettä
SPOT_INTERVAL = 60          # s; lähteiden pyytämä vähimmäisväli on minuutin luokkaa
PLANNED_INTERVAL = 1800
SPOT_MAX_AGE = 3600         # WWFF-listassa on myös vanhoja spotteja
ALERT_HOLD = 12 * 3600      # sama aktivoija + kohde hälytetään enintään kerran 12 h:ssa
PROGRAMS = ("pota", "wwff")
AREAS = ("country", "500", "1500", "km", "world")
MODE_GROUPS = ("FM", "SSB", "CW", "DATA", "OTHER")
BANDS = ("160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m", "4m", "2m", "70cm", "23cm")
_BAND_KHZ = ((1800, 2000, "160m"), (3500, 4000, "80m"), (5060, 5450, "60m"), (7000, 7300, "40m"),
             (10100, 10150, "30m"), (14000, 14350, "20m"), (18068, 18168, "17m"), (21000, 21450, "15m"),
             (24890, 24990, "12m"), (28000, 29700, "10m"), (50000, 54000, "6m"), (70000, 71000, "4m"),
             (144000, 148000, "2m"), (420000, 450000, "70cm"), (1240000, 1300000, "23cm"))

DEFAULT_ACT = {
    "enabled": False,       # haku päällä
    "programs": ["pota", "wwff"],
    "area": "country",      # country / 500 / 1500 / km (oma säde) / world
    "area_km": 100,         # oma säde (km), kun area = km
    "bands": [],            # tyhjä = kaikki
    "modes": [],            # tyhjä = kaikki (FM, SSB, CW, DATA, OTHER)
    "alert_friends": True,  # Kaverit-listan asema aloittaa aktivoinnin (alueesta riippumatta)
    "alert_new": False,     # uusi aktivointi suodattimilla
    "alert_planned": False, # suunniteltu aktivointi alkaa 24 h:n sisällä (suodattimilla)
    "alert_arrive": False,  # aktivoija saapuu kohteeseen (APRS-sijainti kohteen lähellä)
    "sms": False,           # hälytykset myös radioon
    "jota": True,           # JOTA-JOTI-muistutus (viikkoa ennen ja alkaessa)
    "jota_log": True,       # JOTA-viikonlopun yhteydet merkitään lokiin (CONTEST_ID=JOTA)
}


def normalize_act(new: dict, old: dict) -> dict:
    out = {**DEFAULT_ACT, **(old or {})}
    for k in ("enabled", "alert_friends", "alert_new", "alert_planned", "alert_arrive", "sms", "jota", "jota_log"):
        if k in new:
            out[k] = bool(new[k])
    if "area" in new:
        a = str(new["area"])
        if a not in AREAS:
            raise ValueError(tr("Virheellinen arvo: {x}", x=a))
        out["area"] = a
    if "area_km" in new:
        try:
            km = int(float(new["area_km"]))
        except (TypeError, ValueError):
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["area_km"])) from None
        out["area_km"] = max(AREA_KM_MIN, min(AREA_KM_MAX, km))
    for k, allowed in (("programs", PROGRAMS), ("bands", BANDS), ("modes", MODE_GROUPS)):
        if k in new:
            v = new[k] if isinstance(new[k], list) else []
            out[k] = [x for x in allowed if x in v]
    return out


def band_khz(khz) -> str:
    try:
        f = float(khz)
    except (TypeError, ValueError):
        return ""
    for lo, hi, b in _BAND_KHZ:
        if lo <= f <= hi:
            return b
    return ""


def mode_group(mode: str) -> str:
    m = (mode or "").upper().strip()
    if m in ("FM", "NFM", "WFM"):
        return "FM"
    if m in ("SSB", "USB", "LSB", "PHONE", "AM"):
        return "SSB" if m != "AM" else "OTHER"
    if m in ("CW",):
        return "CW"
    if re.match(r"^(FT8|FT4|JS8|PSK|RTTY|DATA|DIGI|MFSK|OLIVIA|Q65|JT65|JT9|FSK|VARA|SSTV|WSPR|PKT|PACKET)", m):
        return "DATA"
    return "OTHER"


def dist_km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def bearing(a, b) -> int:
    """Suunta a:sta b:hen asteina (0 = pohjoinen)."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return round(math.degrees(math.atan2(y, x))) % 360


def _spot_fields(call: str, ref: str, mhz, mode: str, ref_re, modes) -> tuple[str, str, float, str]:
    call = base_call(str(call or "").split("-")[0])
    ref = str(ref or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3,10}", call or ""):
        raise ValueError(tr("Oma kutsu puuttuu (Lokit → Asetukset)"))
    if not ref_re.match(ref):
        raise ValueError(tr("Virheellinen kohde: {x}", x=ref))
    try:
        khz = float(str(mhz).replace(",", ".")) * 1000
    except (TypeError, ValueError):
        raise ValueError(tr("Virheellinen taajuus: {x}", x=mhz)) from None
    if not 1800 <= khz <= 1300000:
        raise ValueError(tr("Virheellinen taajuus: {x}", x=mhz))
    mode = str(mode or "").upper()
    if mode not in modes:
        raise ValueError(tr("Virheellinen arvo: {x}", x=mode))
    return call, ref, khz, mode


def pota_spot_body(call: str, ref: str, mhz, mode: str, comment: str = "") -> dict:
    """POTAn spottirajapinnan viesti (kuten pota.app:n lomake): taajuus kHz:nä merkkijonona, nollat pois."""
    call, ref, khz, mode = _spot_fields(call, ref, mhz, mode, POTA_REF_RE, POTA_MODES)
    f = f"{khz:.2f}".rstrip("0").rstrip(".")
    cm = re.sub(r"\s+", " ", str(comment or "")).strip()[:80]
    return {"activator": call, "spotter": call, "frequency": f, "reference": ref, "mode": mode,
            "source": "Monitor for Amateur Radio", "comments": cm}


def wwff_spot_body(call: str, ref: str, mhz, mode: str, comment: str = "", dryrun: bool = False) -> dict:
    """WWFF Spotlinen /api/spots/add -viesti: taajuus kHz:nä lukuna; dryrun = tarkistus julkaisematta."""
    call, ref, khz, mode = _spot_fields(call, ref, mhz, mode, WWFF_REF_RE, WWFF_MODES)
    cm = re.sub(r"\s+", " ", str(comment or "")).strip()[:80]
    body = {"activator": call, "spotter": call, "frequency_khz": round(khz, 2), "reference": ref, "mode": mode,
            "remarks": cm}
    if dryrun:
        body["dryrun"] = True
    return body


WWFF_BANDS = ("160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m", "4m", "2m", "70cm", "23cm")
AGENDA_MAX_AHEAD = 366 * 86400
AGENDA_MAX_LEN = 7 * 86400


def _utc(value) -> dt.datetime:
    try:
        t = dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(tr("Virheellinen aika: {x}", x=value)) from None
    if t.tzinfo is None:
        raise ValueError(tr("Virheellinen aika: {x}", x=value))
    return t.astimezone(dt.timezone.utc).replace(microsecond=0)


def wwff_agenda_body(call: str, ref: str, start, end, band: str = "", mode: str = "", comment: str = "",
                     pin: str = "", dryrun: bool = False, now: float | None = None) -> dict:
    """WWFF Spotlinen /api/agendas/add -viesti (suunniteltu aktivointi). Ajat UTC:nä ISO 8601 -muodossa;
    PIN (≥ 4 merkkiä) tarvitaan ilmoituksen muokkaukseen WWFF:n sivuilla."""
    call = base_call(str(call or "").split("-")[0])
    ref = str(ref or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3,10}", call or ""):
        raise ValueError(tr("Oma kutsu puuttuu (Lokit → Asetukset)"))
    if not WWFF_REF_RE.match(ref):
        raise ValueError(tr("Virheellinen kohde: {x}", x=ref))
    t0, t1 = _utc(start), _utc(end)
    now = time.time() if now is None else now
    if t0.timestamp() < now - 300:
        raise ValueError(tr("Alkamisajan pitää olla tulevaisuudessa"))
    if t0.timestamp() > now + AGENDA_MAX_AHEAD:
        raise ValueError(tr("Alkamisaika on liian kaukana (enintään vuoden päähän)"))
    if not 0 < (t1 - t0).total_seconds() <= AGENDA_MAX_LEN:
        raise ValueError(tr("Päättymisajan pitää olla alkamisen jälkeen (enintään 7 vrk)"))
    band = str(band or "").strip().lower()
    if band and band not in WWFF_BANDS:
        raise ValueError(tr("Virheellinen arvo: {x}", x=band))
    mode = str(mode or "").strip().upper()
    if mode and mode not in WWFF_MODES:
        raise ValueError(tr("Virheellinen arvo: {x}", x=mode))
    pin = str(pin or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{4,12}", pin):
        raise ValueError(tr("PIN-koodissa pitää olla 4–12 kirjainta tai numeroa"))
    z = "%Y-%m-%dT%H:%M:%SZ"
    body = {"activator_call": call, "reference": ref, "utc_start": t0.strftime(z), "utc_end": t1.strftime(z),
            "pin": pin, "poster": call, "remarks": re.sub(r"\s+", " ", str(comment or "")).strip()[:80]}
    if band:
        body["band"] = band
    if mode:
        body["mode"] = mode
    if dryrun:
        body["dryrun"] = True
    return body


def parse_wwff_ref(data) -> dict | None:
    """/api/references/validate: {"valid", "reference", "name", "latitude", "longitude", "is_active"}."""
    if not isinstance(data, dict) or not data.get("valid") or not data.get("reference"):
        return None
    pos = parse_park(data)
    return {"ref": str(data["reference"]).upper()[:12], "name": str(data.get("name") or "")[:80],
            "location": str(data.get("region") or "").strip("- ")[:20], "active": bool(data.get("is_active", True)),
            "lat": pos[0] if pos else None, "lon": pos[1] if pos else None}


def wwff_error(status: int, data) -> str:
    """WWFF Spotlinen virhevastaus selkokielisenä."""
    msg = ""
    if isinstance(data, dict):
        msg = str(data.get("message") or data.get("error") or "")
        errs = data.get("errors")
        if isinstance(errs, dict):
            msg = (msg + " " + "; ".join(f"{k}: {v[0] if isinstance(v, list) and v else v}" for k, v in errs.items())).strip()
        msg = re.sub(r"^Error:\s*", "", msg)[:200]
    if status == 401:
        return tr("WWFF ei hyväksynyt ohjelman avainta")
    if status == 409:
        return tr("Sama ilmoitus on jo WWFF:ssä")
    return msg or f"HTTP {status}"


def parse_park(data) -> tuple[float, float] | None:
    if isinstance(data, dict) and _num(data.get("latitude")) and _num(data.get("longitude")):
        la, lo = float(data["latitude"]), float(data["longitude"])
        if -90 <= la <= 90 and -180 <= lo <= 180 and (la, lo) != (0.0, 0.0):
            return la, lo
    return None


# ---------------------------------------------------------------- maat
class Countries:
    """Piste → maa (ISO 3166-1 alpha-2) Natural Earth -rajoista (static/countries.json)."""

    def __init__(self, path: Path):
        self.items: list[tuple[str, list[float], list[list[float]]]] = []
        try:
            data = json.loads(Path(path).read_text("utf-8"))
            for c in data.get("countries") or []:
                self.items.append((c["c"], c["v"], c["r"]))
        except (OSError, ValueError, KeyError) as e:
            log.warning("Maarajoja ei voitu lukea: %s", e)

    @staticmethod
    def _inside(ring: list[float], lon: float, lat: float) -> bool:
        inside = False
        n = len(ring) // 2
        j = n - 1
        for i in range(n):
            xi, yi, xj, yj = ring[2 * i], ring[2 * i + 1], ring[2 * j], ring[2 * j + 1]
            if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
                inside = not inside
            j = i
        return inside

    def at(self, lat, lon, near_deg: float = 0.5) -> str:
        """Maa, jonka rajojen sisällä piste on. Rajat on yksinkertaistettu, joten rannikon ja saariston pisteille
        (esim. Helsinki) valitaan lähin maa, jos jonkin rajan kärkipiste on alle near_deg asteen (~50 km) päässä."""
        if lat is None or lon is None:
            return ""
        try:
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError):
            return ""
        best, best_d = "", near_deg * near_deg
        kx = math.cos(math.radians(lat))
        for cc, v, rings in self.items:
            if v[0] - near_deg <= lon <= v[2] + near_deg and v[1] - near_deg <= lat <= v[3] + near_deg:
                if v[0] <= lon <= v[2] and v[1] <= lat <= v[3] and any(self._inside(r, lon, lat) for r in rings):
                    return cc
                for r in rings:
                    for i in range(0, len(r) - 1, 2):
                        d = ((r[i] - lon) * kx) ** 2 + (r[i + 1] - lat) ** 2
                        if d < best_d:
                            best, best_d = cc, d
        return best


# ---------------------------------------------------------------- JOTA
def jota_window(year: int) -> tuple[dt.datetime, dt.datetime]:
    """JOTA-JOTI: lokakuun kolmas viikonloppu, perjantaista sunnuntaihin (paikallista aikaa)."""
    d = dt.date(year, 10, 1)
    first_sat = d + dt.timedelta(days=(5 - d.weekday()) % 7)
    sat = first_sat + dt.timedelta(days=14)
    start = dt.datetime.combine(sat - dt.timedelta(days=1), dt.time(0, 0))
    end = dt.datetime.combine(sat + dt.timedelta(days=2), dt.time(0, 0))
    return start, end


def jota_info(now: float | None = None) -> dict:
    now = now or time.time()
    local = dt.datetime.fromtimestamp(now)
    start, end = jota_window(local.year)
    if local >= end:
        start, end = jota_window(local.year + 1)
    return {"start": start.timestamp(), "end": end.timestamp(), "active": start <= local < end,
            "days": max(0, (start.date() - local.date()).days)}


def in_jota(ts: float) -> bool:
    local = dt.datetime.fromtimestamp(ts)
    start, end = jota_window(local.year)
    return start <= local < end


# ---------------------------------------------------------------- jäsennys
def _iso_utc(s) -> float | None:
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "")).replace(tzinfo=dt.timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def parse_pota(data, countries: Countries) -> list[dict]:
    out = []
    for s in data or []:
        if not isinstance(s, dict) or s.get("invalid"):
            continue
        call, ref = str(s.get("activator") or "").upper().strip(), str(s.get("reference") or "").upper().strip()
        if not call or not ref:
            continue
        lat, lon = s.get("latitude"), s.get("longitude")
        cc = countries.at(lat, lon) or str(s.get("locationDesc") or "")[:2].upper()
        khz = s.get("frequency")
        out.append({"prog": "pota", "call": call, "ref": ref, "name": str(s.get("name") or s.get("parkName") or "")[:80],
                    "khz": float(khz) if _num(khz) else None, "band": band_khz(khz), "mode": str(s.get("mode") or "").upper()[:8],
                    "time": _iso_utc(s.get("spotTime")) or time.time(), "lat": lat, "lon": lon, "cc": cc,
                    "comment": str(s.get("comments") or "")[:80], "spotter": str(s.get("spotter") or "")[:12]})
    return out


def parse_wwff(data, countries: Countries, now: float | None = None) -> list[dict]:
    now = now or time.time()
    out = []
    for s in data or []:
        if not isinstance(s, dict):
            continue
        call, ref = str(s.get("activator") or "").upper().strip(), str(s.get("reference") or "").upper().strip()
        t = s.get("spot_time")
        if not call or not ref or not isinstance(t, (int, float)) or now - t > SPOT_MAX_AGE:
            continue
        lat, lon = s.get("latitude"), s.get("longitude")
        khz = s.get("frequency_khz")
        out.append({"prog": "wwff", "call": call, "ref": ref, "name": str(s.get("reference_name") or "")[:80],
                    "khz": float(khz) if _num(khz) else None, "band": band_khz(khz), "mode": str(s.get("mode") or "").upper()[:8],
                    "time": float(t), "lat": lat, "lon": lon, "cc": countries.at(lat, lon),
                    "comment": str(s.get("remarks") or "")[:80], "spotter": str(s.get("spotter") or "")[:12]})
    return out


def parse_planned(data, now: float | None = None) -> list[dict]:
    now = now or time.time()
    out = []
    for s in data or []:
        if not isinstance(s, dict):
            continue
        call, ref = str(s.get("activator") or "").upper().strip(), str(s.get("reference") or "").upper().strip()
        start = _iso_utc(f"{s.get('startDate')}T{s.get('startTime') or '00:00'}")
        end = _iso_utc(f"{s.get('endDate') or s.get('startDate')}T{s.get('endTime') or '23:59'}")
        if not call or not ref or start is None:
            continue
        if end is not None and end < start:
            end = start + 24 * 3600
        if (end or start) < now or start - now > 48 * 3600 or end and end - start > 3 * 24 * 3600:
            continue        # menneet, yli 2 vrk:n päässä alkavat ja kuukausien \"aktivoinnit\" pois
        out.append({"prog": "pota", "id": s.get("scheduledActivitiesId"), "call": call, "ref": ref,
                    "name": str(s.get("name") or "")[:80], "start": start, "end": end,
                    "cc": str(s.get("locationDesc") or "")[:2].upper(), "freqs": str(s.get("frequencies") or "")[:60],
                    "comment": str(s.get("comments") or "")[:80]})
    out.sort(key=lambda p: p["start"])
    return out


def wwff_cc(ref: str, countries: "Countries") -> str:
    """WWFF-kohteen maa ohjelmatunnuksesta: OHFF-0123 → OH → FI (etuliitteen sijainti + maarajat)."""
    from .prefixes import call_latlon
    r = str(ref or "").upper()
    p = r.split("FF-")[0]
    if "FF-" not in r or not p or not re.fullmatch(r"[A-Z0-9]{1,4}", p):
        return ""
    ll = call_latlon(p if p[-1].isdigit() else p + "1")
    return countries.at(*ll) if ll else ""


def parse_wwff_agenda(data, countries: "Countries", now: float | None = None) -> list[dict]:
    """WWFF Spotlinen ennakkoilmoitukset (agendas.json), samat rajaukset kuin POTAn suunnitelluissa."""
    now = now or time.time()
    out = []
    for s in data or []:
        if not isinstance(s, dict):
            continue
        call, ref = str(s.get("activator_call") or "").upper().strip(), str(s.get("reference") or "").upper().strip()
        start = _iso_utc(str(s.get("utc_start") or "").replace(" ", "T"))
        end = _iso_utc(str(s.get("utc_end") or "").replace(" ", "T"))
        if not call or not ref or start is None:
            continue
        if end is not None and end < start:
            end = start + 24 * 3600
        if (end or start) < now or start - now > 48 * 3600 or end and end - start > 3 * 24 * 3600:
            continue
        freqs = ", ".join(x for x in (str(s.get("band") or ""), str(s.get("mode") or "")) if x)
        out.append({"prog": "wwff", "id": f"wwff-{s.get('id')}", "call": call, "ref": ref, "name": "",
                    "start": start, "end": end, "cc": wwff_cc(ref, countries), "freqs": freqs[:60],
                    "comment": str(s.get("remarks") or "")[:80]})
    return out


def _num(v) -> bool:
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def base_call(call: str) -> str:
    parts = [p for p in (call or "").upper().split("/") if p]
    return max(parts, key=len) if parts else ""


# ---------------------------------------------------------------- palvelu
class Activations:
    def __init__(self, mon, countries_path: Path, state_path: Path, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.countries = Countries(countries_path)
        self.state_path = Path(state_path)
        self.refs_path = self.state_path.with_name("activations_refs.json")
        self.refs: dict[str, list] = {}       # "PROG|REF" -> [lat, lon, aika]
        try:
            raw = json.loads(self.refs_path.read_text("utf-8"))
            now = time.time()
            self.refs = {k: v for k, v in raw.items() if isinstance(v, list) and len(v) == 3 and now - v[2] < REF_KEEP}
        except (OSError, ValueError, AttributeError):
            pass
        self._refs_dirty = False
        from .actassist import RefDirectory
        self.dir = RefDirectory(self.state_path.with_name("act_directory.json"))   # aktivointiavustajan kohdeluettelot
        self._self_spot_at = 0.0
        self._wk: tuple[str, str] | None = None
        self.aprs_watch: dict[str, dict] = {}   # peruskutsu -> aktivointi (spotti tai suunniteltu), APRS-seurannassa
        self.aprs_pos: dict[str, dict] = {}     # peruskutsu -> viimeisin APRS-sijainti
        self.spots: list[dict] = []
        self.planned: list[dict] = []
        self.status = {"ok": None, "error": None, "updated": None, "sources": {}}
        self._planned_at = 0.0
        self._seeded = False
        self._wake = asyncio.Event()
        self._home_key = None
        self._home_cc = ""
        self.alerted: dict[str, float] = {}
        try:
            self.alerted = {k: float(v) for k, v in json.loads(self.state_path.read_text("utf-8")).get("alerted", {}).items()}
        except (OSError, ValueError, AttributeError):
            pass

    @property
    def cfg(self) -> dict:
        return self.mon.cfg["activations"]

    def home(self):
        loc = self.mon.cfg["services"]["location"]
        return (loc["lat"], loc["lon"]) if loc.get("lat") is not None else None

    def home_cc(self) -> str:
        h = self.home()
        if h != self._home_key:
            self._home_key = h
            self._home_cc = self.countries.at(*h) if h else ""
        return self._home_cc

    def reconfigure(self):
        self._wk = None
        self._seeded = False
        self._planned_at = 0.0
        self._wake.set()
        self.mon.dirty = True

    # ---------- suodatus ----------
    def area_limit_km(self) -> float | None:
        a = self.cfg.get("area") or "country"
        if a == "km":
            return float(self.cfg.get("area_km") or DEFAULT_ACT["area_km"])
        return float(a) if a in ("500", "1500") else None

    def area_ok(self, s: dict, home, hcc: str) -> bool:
        a = self.cfg.get("area") or "country"
        if a == "world" or not home:          # ilman kotisijaintia: koko maailma
            return True
        lim = self.area_limit_km()
        if a == "country":
            if hcc:
                return s.get("cc") == hcc
            lim = 500.0                        # kodin maata ei tunnistettu (esim. merellä): lähialue
        if s.get("lat") is None or s.get("lon") is None:
            return bool(hcc) and s.get("cc") == hcc       # ilman koordinaatteja: oma maa
        return dist_km(home, (s["lat"], s["lon"])) <= lim

    # ---------- oma ilmoitus POTAan / WWFF:ään ----------
    def wwff_key(self) -> tuple[str, str]:
        """Välimuistissa: salasanavarastoa ei lueta jokaisella tilapäivityksellä (nollataan reconfigure()ssa)."""
        if self._wk is None:
            from .keys import wwff_key
            self._wk = wwff_key(self.cfg)
            if self.demo and not self._wk[0]:
                self._wk = ("", "demo")          # demossa lomake näyttää suoran reitin (mitään ei lähetetä)
        return self._wk

    async def park_info(self, ref: str) -> dict | None:
        """Puiston nimi ja sijainti POTAsta (kohteen tarkistus ennen omaa ilmoitusta). None = ei löydy."""
        from .messaging import http_session
        ref = str(ref or "").strip().upper()
        if not POTA_REF_RE.match(ref):
            return None
        async with http_session(timeout=15) as sess:
            data = await self._get_json(sess, POTA_PARK.format(ref=ref))
        if not isinstance(data, dict) or not data.get("reference"):
            return None
        pos = parse_park(data)
        if pos:
            self.refs[f"pota|{ref}"] = [pos[0], pos[1], time.time()]
            self._refs_dirty = True
            self._save_refs()
        return {"ref": ref, "name": str(data.get("name") or "")[:80], "location": str(data.get("locationDesc") or "")[:20],
                "active": bool(data.get("active", 1))}

    async def _wwff_ref(self, sess, ref: str, key: str) -> dict | None:
        from urllib.parse import quote
        data = await self._get_json(sess, f"{WWFF_API}/references/validate?reference={quote(ref)}", key=key, ok=(200, 404, 400))
        info = parse_wwff_ref(data)
        if info and info["lat"] is not None:
            self.refs[f"wwff|{ref}"] = [info["lat"], info["lon"], time.time()]
            self._refs_dirty = True
        return info

    async def wwff_ref_info(self, ref: str) -> dict | None:
        """WWFF-kohteen nimi ja sijainti Spotlinesta (vaatii avaimen). None = ei löydy."""
        from .messaging import http_session
        ref = str(ref or "").strip().upper()
        key = self.wwff_key()[0]
        if self.demo and not key and WWFF_REF_RE.match(ref):
            return {"ref": ref, "name": "Demo", "location": "", "active": True}
        if not WWFF_REF_RE.match(ref) or not key:
            return None
        async with http_session(timeout=15) as sess:
            info = await self._wwff_ref(sess, ref, key)
        self._save_refs()
        if info:
            info = {k: v for k, v in info.items() if k not in ("lat", "lon")}
        return info

    async def ref_info(self, prog: str, ref: str) -> dict | None:
        return await (self.wwff_ref_info(ref) if prog == "wwff" else self.park_info(ref))

    def _spot_gap(self):
        wait = SELF_SPOT_GAP - (time.time() - self._self_spot_at)
        if wait > 0:
            raise ValueError(tr("Odota {n} s ennen seuraavaa ilmoitusta", n=int(wait) + 1))

    async def self_spot(self, call: str, ref: str, mhz, mode: str, comment: str = "", prog: str = "pota",
                        test: bool = False) -> dict:
        """Käyttäjän oma aktivointi-ilmoitus POTAan tai WWFF:ään (vain käsin, enintään kerran minuutissa).
        Ei uudelleenyrityksiä: virhe palautetaan käyttäjälle, joka voi lähettää APSPOTin kautta (hallittu epäonnistuminen)."""
        if prog == "wwff":
            return await self._self_spot_wwff(call, ref, mhz, mode, comment, test)
        from .messaging import friendly_error, http_session
        body = pota_spot_body(call, ref, mhz, mode, comment)
        self._spot_gap()
        park = await self.park_info(body["reference"])
        if not park:
            raise ValueError(tr("Kohdetta {x} ei löydy POTAsta", x=body["reference"]))
        self._self_spot_at = time.time()
        try:
            async with http_session(timeout=20) as sess:
                async with sess.post(POTA_SPOT_POST, json=body, headers={"User-Agent": UA, "Accept": "application/json"}) as r:
                    text = (await r.text())[:300]
                    if r.status >= 400:
                        raise RuntimeError(f"HTTP {r.status}: {text.strip() or r.reason}")
        except Exception as e:  # noqa: BLE001
            log.warning("Oma ilmoitus POTAan epäonnistui: %s", e)
            raise RuntimeError(tr("POTA ei ottanut ilmoitusta vastaan: {e}", e=friendly_error(e))) from None
        log.info("Oma ilmoitus POTAan: %s %s %s kHz %s", body["activator"], body["reference"], body["frequency"], body["mode"])
        self._wake.set()                        # haetaan spotit heti: ilmoitus näkyy listassa
        return {"spot": body, "park": park}

    async def _self_spot_wwff(self, call, ref, mhz, mode, comment, test) -> dict:
        from .messaging import friendly_error, http_session
        body = wwff_spot_body(call, ref, mhz, mode, comment, dryrun=test)
        key = self.wwff_key()[0]
        if not key:
            raise ValueError(tr("Suora WWFF-ilmoitus ei ole käytettävissä tässä asennuksessa – lähetä APSPOTin kautta"))
        if not test:
            self._spot_gap()
        try:
            async with http_session(timeout=20) as sess:
                park = await self._wwff_ref(sess, body["reference"], key)
                if not park:
                    raise ValueError(tr("Kohdetta {x} ei löydy WWFF:stä", x=body["reference"]))
                if not test:
                    self._self_spot_at = time.time()
                async with sess.post(f"{WWFF_API}/spots/add", json=body, headers={
                        "User-Agent": UA, "Accept": "application/json", "X-API-Key": key}) as r:
                    try:
                        data = json.loads((await r.text())[:4000] or "null")
                    except ValueError:
                        data = None
                    if r.status >= 400 or not (isinstance(data, dict) and data.get("success")):
                        raise RuntimeError(wwff_error(r.status, data))
        except ValueError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("Oma ilmoitus WWFF:ään epäonnistui: %s", e)
            raise RuntimeError(tr("WWFF ei ottanut ilmoitusta vastaan: {e}", e=friendly_error(e))) from None
        self._save_refs()
        log.info("Oma ilmoitus WWFF:ään%s: %s %s %s kHz %s", " (koe)" if test else "", body["activator"], body["reference"],
                 body["frequency_khz"], body["mode"])
        if not test:
            self._wake.set()
        park = {k: v for k, v in park.items() if k not in ("lat", "lon")}
        return {"spot": {**body, "frequency": f"{body['frequency_khz']:g}"}, "park": park, "test": bool(test)}

    async def announce(self, call: str, mine: dict, targets: list[str], comment: str = "", test: bool = False) -> dict:
        """Aktivointiavustaja: oma ilmoitus POTAan ja WWFF:ään yhdellä painalluksella (molemmat kohteet samalla kertaa).
        Vähimmäisväli koskee painallusta, ei yksittäistä ilmoitusta. → {"pota": {...}, "wwff": {...}}"""
        if not mine.get("mhz"):
            raise ValueError(tr("Anna taajuus"))
        if not test:
            self._spot_gap()
        res = {}
        for prog in ("pota", "wwff"):
            ref = mine.get(prog)
            if prog not in targets or not ref:
                continue
            if prog == "pota" and test:
                res[prog] = {"ok": False, "skip": True, "error": tr("POTAan ei voi lähettää koeilmoitusta")}
                continue
            other = " ".join(f"{p.upper()} {mine[p]}" for p in ("pota", "wwff", "sota") if p != prog and mine.get(p))
            cmt = " ".join(x for x in (comment, other) if x)[:60]
            mode = mine.get("mode") or "SSB"
            allowed = WWFF_MODES if prog == "wwff" else POTA_MODES
            if mode not in allowed:
                mode = "DATA" if mode not in ("USB", "LSB") else "SSB"
            saved, self._self_spot_at = self._self_spot_at, 0.0
            try:
                r = await self.self_spot(call, ref, mine["mhz"], mode, cmt, prog=prog, test=test)
                res[prog] = {"ok": True, **r}
            except (ValueError, RuntimeError) as e:
                res[prog] = {"ok": False, "error": str(e)}
                self._self_spot_at = max(self._self_spot_at, saved)
        if not test and any(v.get("ok") for v in res.values()):
            self._self_spot_at = time.time()
        return res

    async def wwff_agenda(self, call, ref, start, end, band="", mode="", comment="", pin="", test=False) -> dict:
        """Oma suunniteltu WWFF-aktivointi Spotlinen agendaan (vain käsin, enintään kerran minuutissa)."""
        from .messaging import friendly_error, http_session
        body = wwff_agenda_body(call, ref, start, end, band, mode, comment, pin, dryrun=test)
        key = self.wwff_key()[0]
        if not key:
            raise ValueError(tr("Suora WWFF-ilmoitus ei ole käytettävissä tässä asennuksessa – lähetä APSPOTin kautta"))
        if not test:
            self._spot_gap()
        try:
            async with http_session(timeout=20) as sess:
                park = await self._wwff_ref(sess, body["reference"], key)
                if not park:
                    raise ValueError(tr("Kohdetta {x} ei löydy WWFF:stä", x=body["reference"]))
                if not test:
                    self._self_spot_at = time.time()
                async with sess.post(f"{WWFF_API}/agendas/add", json=body, headers={
                        "User-Agent": UA, "Accept": "application/json", "X-API-Key": key}) as r:
                    try:
                        data = json.loads((await r.text())[:4000] or "null")
                    except ValueError:
                        data = None
                    if r.status >= 400 or not (isinstance(data, dict) and data.get("success")):
                        raise RuntimeError(wwff_error(r.status, data))
        except ValueError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("Suunniteltu aktivointi WWFF:ään epäonnistui: %s", e)
            raise RuntimeError(tr("WWFF ei ottanut ilmoitusta vastaan: {e}", e=friendly_error(e))) from None
        self._save_refs()
        log.info("Suunniteltu aktivointi WWFF:ään%s: %s %s %s–%s", " (koe)" if test else "", body["activator_call"],
                 body["reference"], body["utc_start"], body["utc_end"])
        if not test:
            self._planned_at = 0.0              # suunnitellut haetaan heti uudelleen
            self._wake.set()
        park = {k: v for k, v in park.items() if k not in ("lat", "lon")}
        out = {k: v for k, v in body.items() if k != "dryrun"}
        return {"agenda": out, "park": park, "test": bool(test)}

    # ---------- aktivoijat APRS:ssä ----------
    def _update_aprs_watch(self):
        """Käynnissä olevat (näkyvät) ja 12 h sisällä alkavat suunnitellut aktivoinnit -> APRS-seuranta."""
        if not self.cfg.get("enabled"):
            self.aprs_watch = {}
            return
        now = time.time()
        w: dict[str, dict] = {}
        for s in self.visible():
            b = base_call(s["call"])
            if b and b not in w:
                pos = self.ref_pos(s["prog"], s["ref"])
                w[b] = {"prog": s["prog"], "ref": s["ref"], "name": s.get("name", ""), "call": s["call"],
                        "khz": s.get("khz"), "mode": s.get("mode", ""), "planned": False,
                        "rlat": pos[0] if pos else s.get("lat"), "rlon": pos[1] if pos else s.get("lon")}
        for p in self.visible_planned():
            b = base_call(p["call"])
            if b and b not in w and p["start"] - now < 12 * 3600 and (p.get("end") or p["start"] + 6 * 3600) > now:
                w[b] = {"prog": p["prog"], "ref": p["ref"], "name": p.get("name", ""), "call": p["call"], "khz": None,
                        "mode": "", "planned": True, "start": p["start"], "freqs": p.get("freqs", ""),
                        "rlat": p.get("lat"), "rlon": p.get("lon")}
            if len(w) >= APRS_WATCH_MAX:
                break
        self.aprs_watch = dict(list(w.items())[:APRS_WATCH_MAX])
        self.aprs_pos = {k: v for k, v in self.aprs_pos.items() if now - v["ts"] < APRS_KEEP}

    def is_filter(self) -> str:
        """APRS-IS-suodatin aktivoijien kutsuille (b/OH2ABC*/…), jotta heidän sijaintinsa tulevat mistä tahansa."""
        calls = sorted(c for c in self.aprs_watch if re.fullmatch(r"[A-Z0-9]{3,7}", c))
        return "b/" + "/".join(f"{c}*" for c in calls) if calls else ""

    def handle_aprs(self, src: str, pos, sym: str | None, source: str, now: float | None = None):
        """APRS-paketti (radiolta tai APRS-IS:stä): aktivoijan sijainti talteen ja saapumishälytys."""
        if not pos or not self.aprs_watch:
            return
        b = base_call(str(src).split("-")[0])
        a = self.aprs_watch.get(b)
        if not a:
            return
        now = now or time.time()
        d = dist_km(pos, (a["rlat"], a["rlon"])) if a.get("rlat") is not None and a.get("rlon") is not None else None
        self.aprs_pos[b] = {"call": src.upper(), "lat": pos[0], "lon": pos[1], "ts": now, "sym": sym, "source": source,
                            "ref_km": round(d, 2) if d is not None else None}
        if d is not None and d <= ARRIVE_KM and self.cfg.get("alert_arrive") and self._once(f"arr|{b}|{a['ref']}"):
            self._alert(tr("{c} saapui kohteeseen", c=src.upper()),
                        f"{a['prog'].upper()} {a['ref']} {a.get('name') or ''}".strip(),
                        f"{a['prog'].upper()} {src.upper()} {a['ref']}")
        self.mon.dirty = True

    def aprs_snapshot(self) -> list[dict]:
        now = time.time()
        out = []
        for b, p in self.aprs_pos.items():
            a = self.aprs_watch.get(b)
            if not a or now - p["ts"] > APRS_KEEP:
                continue
            out.append({**p, "prog": a["prog"], "ref": a["ref"], "name": a.get("name", ""), "khz": a.get("khz"),
                        "mode": a.get("mode", ""), "planned": a["planned"], "start": a.get("start"),
                        "freqs": a.get("freqs", ""), "rlat": a.get("rlat"), "rlon": a.get("rlon"),
                        "friend": self.friend(a["call"]), "at_ref": p.get("ref_km") is not None and p["ref_km"] <= ARRIVE_KM})
        return out

    # ---------- kohteiden sijainnit ----------
    def ref_pos(self, prog: str, ref: str):
        v = self.refs.get(f"{prog}|{ref}")
        return (v[0], v[1]) if v and v[0] is not None else None      # [None, None, t] = haettu, ei sijaintia

    def _learn_refs(self, spots: list[dict]):
        now = time.time()
        for s in spots:
            if s.get("lat") is None or s.get("lon") is None or not _num(s["lat"]) or not _num(s["lon"]):
                continue
            k = f"{s['prog']}|{s['ref']}"
            old = self.refs.get(k)
            if not old or now - old[2] > 24 * 3600:
                self.refs[k] = [round(float(s["lat"]), 4), round(float(s["lon"]), 4), now]
                self._refs_dirty = True

    def _save_refs(self):
        if not self._refs_dirty:
            return
        self._refs_dirty = False
        try:
            self.refs_path.write_text(json.dumps(self.refs), "utf-8")
        except OSError:
            pass

    async def _fetch_parks(self, sess):
        """POTAn suunniteltujen kohteiden sijainnit puistorajapinnasta (vain puuttuvat, rajoitetusti)."""
        missing = [p["ref"] for p in self.planned if p["prog"] == "pota" and f"pota|{p['ref']}" not in self.refs]
        for ref in list(dict.fromkeys(missing))[:REF_FETCH_MAX]:
            if not re.fullmatch(r"[A-Z0-9]{1,4}-\d{1,5}", ref):
                continue
            try:
                pos = parse_park(await self._get_json(sess, POTA_PARK.format(ref=ref)))
            except Exception as e:  # noqa: BLE001
                log.info("POTA-puisto %s: %s", ref, e)
                break
            # puistoa ei löydy -> muistetaan "ei sijaintia" (None-koordinaatit), ettei haeta joka kerta
            self.refs[f"pota|{ref}"] = [pos[0], pos[1], time.time()] if pos else [None, None, time.time()]
            self._refs_dirty = True
            await asyncio.sleep(0.3)
        # WWFF: kohteen sijainti Spotlinesta (vain ohjelman tai käyttäjän avaimella)
        key = self.wwff_key()[0]
        if not key:
            return
        missing = [p["ref"] for p in self.planned if p["prog"] == "wwff" and f"wwff|{p['ref']}" not in self.refs]
        for ref in list(dict.fromkeys(missing))[:REF_FETCH_MAX]:
            if not WWFF_REF_RE.match(ref):
                continue
            try:
                info = await self._wwff_ref(sess, ref, key)
            except Exception as e:  # noqa: BLE001
                log.info("WWFF-kohde %s: %s", ref, e)
                break
            if not info or info["lat"] is None:
                self.refs[f"wwff|{ref}"] = [None, None, time.time()]
                self._refs_dirty = True
            await asyncio.sleep(0.3)

    def match(self, s: dict, home=None, hcc=None) -> bool:
        c = self.cfg
        home = home if home is not None else self.home()
        hcc = hcc if hcc is not None else self.home_cc()
        if s["prog"] not in (c.get("programs") or PROGRAMS):
            return False
        if c.get("bands") and s.get("band") not in c["bands"]:
            return False
        if c.get("modes") and mode_group(s.get("mode", "")) not in c["modes"]:
            return False
        return self.area_ok(s, home, hcc)

    def friend(self, call: str) -> bool:
        lst = {str(x).upper() for x in (self.mon.cfg.get("watch") or {}).get("list") or []}
        return base_call(call) in lst

    def visible(self) -> list[dict]:
        home, hcc = self.home(), self.home_cc()
        out = []
        for s in self.spots:
            fr = self.friend(s["call"])
            if self.match(s, home, hcc) or (fr and s["prog"] in (self.cfg.get("programs") or PROGRAMS)):
                pos = (s["lat"], s["lon"]) if home and s.get("lat") is not None and s.get("lon") is not None else None
                out.append({**s, "friend": fr, "km": round(dist_km(home, pos)) if pos else None,
                            "brg": bearing(home, pos) if pos else None, "mg": mode_group(s.get("mode", ""))})
        out.sort(key=lambda x: x["time"], reverse=True)
        return out[:150]

    def visible_planned(self) -> list[dict]:
        home, hcc = self.home(), self.home_cc()
        progs = self.cfg.get("programs") or PROGRAMS
        out = []
        for p in self.planned:
            if p["prog"] not in progs:
                continue
            pos = self.ref_pos(p["prog"], p["ref"])
            pos = pos if pos and pos[0] is not None else None
            q = {**p, "lat": pos[0] if pos else None, "lon": pos[1] if pos else None}
            fr = self.friend(p["call"])
            if not (fr or self.area_ok(q, home, hcc)):
                continue
            q.update(friend=fr, km=round(dist_km(home, pos)) if home and pos else None,
                     brg=bearing(home, pos) if home and pos else None)
            out.append(q)
        return out[:40]

    def find_ref(self, call: str, band: str = "", at: float | None = None) -> dict | None:
        """Lokikirjaukseen: käynnissä olevan aktivoinnin kohde kutsun (ja bandin) mukaan."""
        b = base_call(call)
        at = at or time.time()
        best = None
        for s in self.spots:
            if base_call(s["call"]) != b or abs(at - s["time"]) > 2 * 3600:
                continue
            same = not band or not s.get("band") or s["band"] == band
            # sama bandi ensin; muuten uusin (lomakkeen bandi voi olla vielä oletus)
            if not best or (same, s["time"]) > (best[0], best[1]["time"]):
                best = (same, s)
        best = best[1] if best else None
        return {"prog": best["prog"], "ref": best["ref"], "name": best["name"]} if best else None

    # ---------- haku ----------
    async def _get_json(self, sess, url: str, key: str = "", ok: tuple = (200,)):
        h = {"User-Agent": UA, "Accept": "application/json"}
        if key:
            h["X-API-Key"] = key
        async with sess.get(url, headers=h) as r:
            if r.status not in ok:
                raise RuntimeError(f"HTTP {r.status}")
            return await r.json(content_type=None)

    async def fetch_once(self):
        from .messaging import http_session
        progs = self.cfg.get("programs") or PROGRAMS
        spots: list[dict] = []
        sources = {}
        now = time.time()
        async with http_session(timeout=20) as sess:
            for prog, url, parse in (("pota", POTA_SPOTS, lambda d: parse_pota(d, self.countries)),
                                     ("wwff", WWFF_SPOTS, lambda d: parse_wwff(d, self.countries, now))):
                if prog not in progs:
                    continue
                try:
                    got = parse(await self._get_json(sess, url))
                    spots += got
                    sources[prog] = {"ok": True, "count": len(got)}
                except Exception as e:  # noqa: BLE001
                    from .messaging import friendly_error
                    sources[prog] = {"ok": False, "error": friendly_error(e)}
                    spots += [s for s in self.spots if s["prog"] == prog]       # vanhat säilyvät
            if now - self._planned_at > PLANNED_INTERVAL:
                planned, ok = [], True
                for prog, url, parse in (("pota", POTA_PLANNED, lambda d: parse_planned(d, now)),
                                         ("wwff", WWFF_AGENDA, lambda d: parse_wwff_agenda(d, self.countries, now))):
                    if prog not in progs:
                        continue
                    try:
                        planned += parse(await self._get_json(sess, url))
                        logquiet.ok(log, f"{prog.upper()}, suunnitellut")
                    except Exception as e:  # noqa: BLE001
                        ok = False
                        planned += [p for p in self.planned if p["prog"] == prog]
                        logquiet.fail(log, f"{prog.upper()}, suunnitellut", logging.INFO, "%s, suunnitellut: %s", prog.upper(), e)
                self.planned = sorted(planned, key=lambda p: p["start"])
                if ok:
                    self._planned_at = now
                await self._fetch_parks(sess)
        self._set_spots(spots, sources)

    def _set_spots(self, spots: list[dict], sources: dict):
        latest: dict[tuple, dict] = {}
        for s in spots:
            k = (s["prog"], s["call"], s["ref"])
            if k not in latest or s["time"] > latest[k]["time"]:
                latest[k] = s
        self.spots = sorted(latest.values(), key=lambda s: s["time"], reverse=True)
        self._learn_refs(self.spots)
        self._save_refs()
        self._update_aprs_watch()
        ok = any(v.get("ok") for v in sources.values()) if sources else True
        errs = [f"{k.upper()}: {v['error']}" for k, v in sources.items() if not v.get("ok")]
        self.status = {"ok": ok, "error": "; ".join(errs) or None, "updated": time.time(), "sources": sources}
        self.check_alerts()
        self.mon.dirty = True

    def demo_spots(self) -> list[dict]:
        home = self.home() or (60.17, 24.94)
        hcc = self.home_cc() or "FI"
        now = time.time()
        rows = [("pota", "OH2XYZ", f"{hcc}-0012", "Nuuksio National Park", 433500, "FM", 0.25, -0.35, 7),
                ("wwff", "OH3QWE", f"{hcc}FF-0123", "Torronsuo", 145525, "FM", 0.6, -0.9, 18),
                ("pota", "OH8ABC/P", f"{hcc}-0456", "Oulanka National Park", 7120, "SSB", 6.2, 4.5, 3),
                ("pota", "SM5ABC", "SE-0101", "Tyresta", 14285, "SSB", -0.9, -6.6, 25),
                ("wwff", "ES1XYZ", "ESFF-0050", "Lahemaa", 10118, "CW", -0.6, 0.9, 40)]
        out = []
        for prog, call, ref, name, khz, mode, dla, dlo, ago in rows:
            lat, lon = home[0] + dla, home[1] + dlo
            out.append({"prog": prog, "call": call, "ref": ref, "name": name, "khz": float(khz), "band": band_khz(khz),
                        "mode": mode, "time": now - ago * 60, "lat": lat, "lon": lon,
                        "cc": self.countries.at(lat, lon) or hcc, "comment": "", "spotter": call})
        self.planned = [{"prog": "pota", "id": 1, "call": "OH6AAA/P", "ref": f"{hcc}-0789", "name": "Pyhä-Luosto",
                         "start": now + 18 * 3600, "end": now + 22 * 3600, "cc": hcc, "freqs": "145.500 FM", "comment": ""},
                        {"prog": "wwff", "id": "wwff-1", "call": "OH8DEF/P", "ref": f"{hcc}FF-0456", "name": "",
                         "start": now + 26 * 3600, "end": now + 30 * 3600, "cc": hcc, "freqs": "40m, 2m, SSB, FM", "comment": ""}]
        for prog, ref, dla, dlo in (("pota", f"{hcc}-0789", 6.8, 2.6), ("wwff", f"{hcc}FF-0456", 0.4, 0.5)):
            self.refs[f"{prog}|{ref}"] = [home[0] + dla, home[1] + dlo, now]
        return out

    async def run(self):
        while True:
            self._wake.clear()
            if self.cfg.get("enabled"):
                try:
                    if self.demo:
                        self._set_spots(self.demo_spots(), {"pota": {"ok": True}, "wwff": {"ok": True}})
                        for call, ref_off, kind in (("OH2XYZ-7", (0.25, -0.35), "/["), ("OH6AAA-9", (6.75, 2.5), "/>")):
                            h = self.home() or (60.17, 24.94)
                            self.handle_aprs(call, (round(h[0] + ref_off[0] + 0.004, 5), round(h[1] + ref_off[1] + 0.006, 5)),
                                             kind, "is")
                    else:
                        await self.fetch_once()
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001
                    from .messaging import friendly_error
                    self.status = {**self.status, "ok": False, "error": friendly_error(e)}
                    self.mon.dirty = True
            elif self.spots or self.planned or self.aprs_watch:
                self.spots, self.planned = [], []
                self.aprs_watch, self.aprs_pos = {}, {}
                self.mon.dirty = True
            self.check_jota()
            try:
                await asyncio.wait_for(self._wake.wait(), SPOT_INTERVAL)
            except asyncio.TimeoutError:
                pass

    # ---------- hälytykset ----------
    def _once(self, key: str, hold: float = ALERT_HOLD) -> bool:
        now = time.time()
        if now - self.alerted.get(key, 0) < hold:
            return False
        self.alerted[key] = now
        self.alerted = {k: v for k, v in self.alerted.items() if now - v < 14 * 24 * 3600}
        try:
            self.state_path.write_text(json.dumps({"alerted": self.alerted}), "utf-8")
        except OSError:
            pass
        return True

    def _alert(self, title: str, body: str, sms: str):
        w = self.mon.watcher
        w.seq += 1
        w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": "activations",
                             "service_title": tr("Aktivoinnit"), "title": title, "body": body, "level": "info",
                             "call": "", "tg": None, "via": ""})
        if self.cfg.get("sms"):
            self.mon.hub.announce("", sms, source="activations")
        self.mon.touch()

    @staticmethod
    def _freq(s: dict) -> str:
        if not s.get("khz"):
            return ""
        return f"{s['khz'] / 1000:.3f}".rstrip("0").rstrip(".") + " MHz"

    def check_alerts(self):
        c = self.cfg
        if not self._seeded:            # ensimmäinen haku: nykyiset eivät ole uusia
            self._seeded = True
            for s in self.spots:
                self.alerted.setdefault(f"s|{s['prog']}|{s['call']}|{s['ref']}", time.time())
            for p in self.planned:
                self.alerted.setdefault(f"p|{p['id']}", time.time())
            return
        home, hcc = self.home(), self.home_cc()
        for s in self.spots[:50]:
            fr = c.get("alert_friends") and self.friend(s["call"])
            if not fr and not (c.get("alert_new") and self.match(s, home, hcc)):
                continue
            if not self._once(f"s|{s['prog']}|{s['call']}|{s['ref']}"):
                continue
            where = f"{s['ref']} {s['name']}".strip()
            info = " ".join(x for x in (self._freq(s), s.get("mode")) if x)
            title = (tr("{c} aktivoi nyt", c=s["call"]) if fr else tr("Uusi aktivointi: {c}", c=s["call"]))
            self._alert(title, f"{s['prog'].upper()} {where} · {info}".strip(" ·"),
                        f"{s['prog'].upper()} {s['call']} {s['ref']} {info}".strip())
        if c.get("alert_planned"):
            now = time.time()
            for p in self.visible_planned():
                if 0 <= p["start"] - now <= 24 * 3600 and self._once(f"p|{p['id']}", 7 * 24 * 3600):
                    t = dt.datetime.fromtimestamp(p["start"]).strftime("%d.%m. %H.%M")
                    self._alert(tr("Suunniteltu aktivointi: {c}", c=p["call"]),
                                f"{p['prog'].upper()} {p['ref']} {p['name']} · {t} {p['freqs']}".replace("  ", " ").strip(),
                                f"{p['prog'].upper()} {p['call']} {p['ref']} {t}")

    def check_jota(self):
        if not (self.cfg.get("jota") and self.cfg.get("enabled")):
            return
        j = jota_info()
        yr = dt.datetime.fromtimestamp(j["start"]).year
        now = time.time()
        if j["active"] and self._once(f"jota|{yr}|start", 30 * 24 * 3600):
            self._alert(tr("JOTA-JOTI alkoi"), tr("Partiolaisten radioviikonloppu on käynnissä sunnuntaihin asti."),
                        "JOTA-JOTI alkoi")
        elif 0 < j["start"] - now <= 7 * 24 * 3600 and self._once(f"jota|{yr}|week", 30 * 24 * 3600):
            d = dt.datetime.fromtimestamp(j["start"]).strftime("%d.%m.")
            self._alert(tr("JOTA-JOTI viikon päästä"), tr("Partiolaisten radioviikonloppu alkaa perjantaina {d}.", d=d),
                        f"JOTA-JOTI {d}")

    def snapshot(self) -> dict:
        return {**self.status, "enabled": bool(self.cfg.get("enabled")), "home": bool(self.home()),
                "home_cc": self.home_cc(), "area_km": self.area_limit_km(), "spots": self.visible() if self.cfg.get("enabled") else [],
                "planned": self.visible_planned() if self.cfg.get("enabled") else [],
                "total": len(self.spots), "jota": jota_info(),
                "aprs": self.aprs_snapshot() if self.cfg.get("enabled") else [], "aprs_watch": len(self.aprs_watch),
                "wwff_direct": self.wwff_key()[1], "mine": self._mine_snapshot()}

    def _mine_snapshot(self) -> dict | None:
        from .actassist import active
        m = self.cfg.get("mine") or {}
        return {k: m.get(k) for k in ("pota", "wwff", "sota", "start", "mhz", "mode")} if active(m) else None
