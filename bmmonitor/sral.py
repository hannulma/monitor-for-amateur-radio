"""Suomen radioamatöörien automaattiasemat (toistimet, majakat, APRS-digit, ATV, dataverkko) SRALin avoimesta
rajapinnasta automatic.sral.fi/api (MIT-lisenssi). Luettelo (~260 asemaa, ~200 kt) haetaan vain pyynnöstä
(Työkalut-välilehti, karttataso tai autonäkymän lähimmät toistimet) ja enintään kerran vuorokaudessa;
välimuisti asetuskansioon."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from . import __version__
from .i18n import tr

log = logging.getLogger("bmmonitor.sral")

BASE = "https://automatic.sral.fi/api"
STATION_URL = "https://automatic.sral.fi/station/{id}"
UA = f"MonitorForAmateurRadio/{__version__} (+https://github.com/hannulma/monitor-for-amateur-radio)"
REFRESH = 24 * 3600          # luettelo päivitetään enintään kerran vuorokaudessa
RETRY = 15 * 60              # epäonnistuneen haun jälkeen uusi yritys aikaisintaan 15 min päästä
MAX_BYTES = 5_000_000
TYPES = {1: "rep", 2: "beacon", 3: "digi", 4: "atv", 5: "data"}
BM_TTL = 300                 # BrandMeister Suomen laitetila (SRALin välityspalvelu) enintään 5 min välein, vain pyynnöstä
FALLBACK_MODES = {1: "FM", 2: "DMR", 3: "DSTAR", 4: "C4FM", 5: "P25", 6: "TETRA", 7: "APRS", 9: "ATV",
                  10: "CW", 11: "SSB", 12: "AM", 13: "OTHER", 14: "PI4"}


def _f(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _s(v, n=200) -> str:
    return " ".join(str(v or "").split())[:n]


def normalize(raw: list, modes: dict, networks: dict) -> list[dict]:
    """Rajapinnan asemat yhtenäiseen muotoon. Poistetut ja piilotetut ohitetaan, samoin asemat ilman sijaintia."""
    out = []
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict) or s.get("status") not in ("QRV", "QRT", "EVENT"):
            continue
        lat, lon = _f(s.get("wgs84_lat")), _f(s.get("wgs84_lon"))
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
            continue
        try:
            sid = int(s.get("station_id"))
        except (TypeError, ValueError):
            continue
        acc = []
        for a in s.get("repeater_access") or []:
            if isinstance(a, dict):
                lbl = _s(a.get("code_label") or a.get("code_value"), 30)
                code = _s(a.get("type_code"), 12)
                if code == "OPEN":
                    acc.append("open")
                elif code == "DMR_CC" and a.get("code_value") not in (None, ""):
                    acc.append("CC" + _s(a.get("code_value"), 4))
                elif code in ("CTCSS", "DCS") and lbl:
                    acc.append(f"{code} {lbl}")
                elif lbl:
                    acc.append(lbl)
        out.append({
            "id": sid, "type": TYPES.get(s.get("station_type"), "other"),
            "call": _s(s.get("callsign"), 16).upper(), "name": _s(s.get("station_name"), 80),
            "city": _s(s.get("qth_city"), 60), "loc": _s(s.get("mh_locator"), 10).upper(),
            "lat": round(lat, 5), "lon": round(lon, 5),
            "freq": _f(s.get("tx_freq")), "shift": _f(s.get("rep_shift")), "band": _s(s.get("band_name"), 24),
            "channel": _s(s.get("channel_number"), 10), "power": _f(s.get("tx_power")),
            "asl": _f(s.get("altitude_asl")), "agl": _f(s.get("altitude_agl")),
            "pol": _s(s.get("tx_polarisation"), 4), "antenna": _s(s.get("tx_antenna"), 60),
            "status": s.get("status"), "remarks": _s(s.get("remarks"), 400),
            "modes": [modes.get(m) or FALLBACK_MODES.get(m) or str(m) for m in s.get("radio_modes") or [] if isinstance(m, int)],
            "access": acc[:6],
            "networks": [networks.get(n) for n in s.get("network_memberships") or [] if networks.get(n)],
            "url": STATION_URL.format(id=sid),
        })
    return out


def bm_match(items: list[dict], bm: list[dict]) -> dict[int, dict]:
    """SRALin DMR-toistimet ↔ BrandMeister Suomen tällä hetkellä yhdistetyt laitteet (kutsu ja taajuus).
    Palauttaa SRAL-id → {id: BM-laitetunnus, name, type}."""
    by: dict[str, list[dict]] = {}
    for b in bm or []:
        if not isinstance(b, dict) or not b.get("number"):
            continue
        call = str(b.get("name") or "").split(" ")[0].upper()
        if call:
            by.setdefault(call, []).append(b)
    out = {}
    for r in items or []:
        if r.get("type") != "rep" or "DMR" not in (r.get("modes") or []):
            continue
        cands = by.get(r.get("call") or "")
        if not cands:
            continue
        f = r.get("freq")

        def dist(b):
            fs = [x for x in (_f(b.get("frequency1")), _f(b.get("frequency2"))) if x]
            return min((abs(f - x) for x in fs), default=99) if f else 0
        best = min(cands, key=dist)
        if len(cands) > 1 and f and dist(best) > 0.02:
            continue
        out[r["id"]] = {"id": int(best["number"]), "name": _s(best.get("name"), 40), "type": _s(best.get("type"), 40)}
    return out


class SralStations:
    def __init__(self, cfg_dir: Path | None, demo: bool = False):
        self.path = (cfg_dir / "sral_stations.json") if cfg_dir else None
        self.demo = demo
        self.items: list[dict] = []
        self.updated = 0.0        # milloin luettelo haettu
        self.tried = 0.0
        self.error: str | None = None
        self.busy = False
        self.bm: list[dict] = []
        self.bm_at = 0.0
        self.bm_tried = 0.0
        self.bm_error: str | None = None
        self._load()

    def _load(self):
        if self.demo:
            self.items, self.updated = demo_items(), time.time()
            return
        try:
            d = json.loads(self.path.read_text("utf-8")) if self.path and self.path.exists() else None
            if isinstance(d, dict) and isinstance(d.get("items"), list):
                self.items, self.updated = d["items"], float(d.get("updated") or 0)
        except Exception as e:  # noqa: BLE001
            log.warning("SRAL-välimuistin luku epäonnistui: %s", e)

    def stale(self) -> bool:
        return not self.demo and time.time() - self.updated > REFRESH

    def snapshot(self) -> dict:
        return {"items": self.items, "updated": self.updated, "error": self.error, "busy": self.busy,
                "source": "automatic.sral.fi"}

    async def refresh(self, force: bool = False) -> None:
        """Hakee luettelon, jos vanhentunut (tai force ja edellisestä hausta yli 10 min). Virhe jää tilaan."""
        now = time.time()
        if self.demo or self.busy:
            return
        if not force and not self.stale():
            return
        if now - self.tried < (600 if force else RETRY) and self.items:
            return
        if now - self.tried < 60:
            return
        from .messaging import friendly_error, http_session, read_body
        self.busy, self.tried = True, now
        try:
            async with http_session(timeout=60) as sess:
                h = {"User-Agent": UA, "Accept": "application/json"}

                async def get(path):
                    async with sess.get(f"{BASE}/{path}", headers=h) as r:
                        if r.status != 200:
                            raise RuntimeError(f"HTTP {r.status}")
                        return json.loads((await read_body(r, MAX_BYTES)).decode("utf-8", "replace"))
                raw = await get("stations")
                modes, nets = {}, {}
                try:
                    modes = {m["mode_id"]: m.get("mode_code") for m in await get("radiomodes") if isinstance(m, dict)}
                    nets = {n["id"]: n.get("network_name") for n in await get("networks") if isinstance(n, dict)}
                except Exception as e:  # noqa: BLE001  viitetiedot ovat lisätietoa; varatauluilla eteenpäin
                    log.info("SRAL-viitetietojen haku epäonnistui: %s", e)
            items = normalize(raw, modes, nets)
            if not items:
                raise RuntimeError(tr("Luettelon muoto on muuttunut"))
            self.items, self.updated, self.error = items, time.time(), None
            if self.path:
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"updated": self.updated, "items": items}, ensure_ascii=False), "utf-8")
                tmp.replace(self.path)
            log.info("SRAL: %d asemaa haettu", len(items))
        except Exception as e:  # noqa: BLE001
            self.error = friendly_error(e)
            log.warning("SRAL-haku epäonnistui: %s", self.error)
        finally:
            self.busy = False


    async def refresh_bm(self) -> None:
        """BrandMeister Suomen yhdistetyt laitteet (automatic.sral.fi/api/bm-dmr-fi-status), enintään 5 min välein."""
        now = time.time()
        if now - self.bm_tried < (BM_TTL if self.bm_error is None else 120):
            return
        self.bm_tried = now
        if self.demo:
            self.bm = [{"number": 244000 + i, "name": r["call"], "frequency1": r["freq"], "type": "MMDVM Host"}
                       for i, r in enumerate(self.items) if r["type"] == "rep" and "DMR" in r["modes"]]
            self.bm_at, self.bm_error = now, None
            return
        from .messaging import friendly_error, http_session, read_body
        try:
            async with http_session(timeout=30) as sess:
                async with sess.get(f"{BASE}/bm-dmr-fi-status", headers={"User-Agent": UA, "Accept": "application/json"}) as r:
                    if r.status != 200:
                        raise RuntimeError(f"HTTP {r.status}")
                    data = json.loads((await read_body(r, MAX_BYTES)).decode("utf-8", "replace"))
            if not isinstance(data, list):
                raise RuntimeError(tr("Luettelon muoto on muuttunut"))
            self.bm = [{k: d.get(k) for k in ("number", "name", "frequency1", "frequency2", "type", "link", "color")}
                       for d in data if isinstance(d, dict)]
            self.bm_at, self.bm_error = time.time(), None
        except Exception as e:  # noqa: BLE001
            self.bm_error = friendly_error(e)
            log.info("BrandMeister-tilan haku epäonnistui: %s", self.bm_error)


def demo_items() -> list[dict]:
    raw = [
        (1, "OH2RUF", "Vantaa DMR", "Vantaa", 60.32, 25.04, "438.075", "-7.6", "433MHz/70cm", [2], [{"type_code": "DMR_CC", "code_value": "1"}], [7]),
        (1, "OH2RAA", "Espoo", "Espoo", 60.205, 24.656, "145.700", "-0.6", "145MHz/2m", [1], [{"type_code": "CTCSS", "code_label": "118.8 Hz"}], []),
        (1, "OH2RUA", "Helsinki", "Helsinki", 60.17, 24.94, "434.725", "-2.0", "433MHz/70cm", [1, 4], [{"type_code": "CTCSS", "code_label": "118.8 Hz"}], []),
        (1, "OH3RAC", "Tampere", "Tampere", 61.5, 23.76, "145.725", "-0.6", "145MHz/2m", [1], [{"type_code": "TONE", "code_label": "1750 Hz"}], []),
        (2, "OH2SIX", "Kirkkonummi", "Kirkkonummi", 60.12, 24.44, "50.050", None, "50MHz/6m", [10], [], []),
        (3, "OH2RDK-7", "Helsinki APRS", "Helsinki", 60.16, 24.95, "144.800", None, "145MHz/2m", [7], [], []),
    ]
    out = []
    for i, (t, call, name, city, lat, lon, f, sh, band, modes, acc, nets) in enumerate(raw, 1):
        out.append({"station_id": i, "station_type": t, "callsign": call, "station_name": name, "qth_city": city,
                    "wgs84_lat": lat, "wgs84_lon": lon, "tx_freq": f, "rep_shift": sh, "band_name": band,
                    "radio_modes": modes, "repeater_access": acc, "network_memberships": nets, "status": "QRV"})
    return normalize(out, {}, {7: "FinDMR"})



# ---------------- Näköyhteys (maastoprofiili) ----------------
ELEV_URL = "https://api.open-meteo.com/v1/elevation"     # Copernicus DEM GLO-90, enintään 100 pistettä / haku
EARTH_R = 6371.0
K_FACTOR = 4 / 3                                          # normaali ilmakehän taittuminen
LOS_MAX_KM = 400
_elev_cache: dict = {}


def _interp(a, b, n):
    """n pistettä isoympyrää pitkin a → b (mukaan lukien päät)."""
    import math
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    d = 2 * math.asin(math.sqrt(math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2))
    pts = []
    for i in range(n):
        f = i / (n - 1)
        if d < 1e-12:
            pts.append((a[0], a[1]))
            continue
        A, B = math.sin((1 - f) * d) / math.sin(d), math.sin(f * d) / math.sin(d)
        x = A * math.cos(la1) * math.cos(lo1) + B * math.cos(la2) * math.cos(lo2)
        y = A * math.cos(la1) * math.sin(lo1) + B * math.cos(la2) * math.sin(lo2)
        z = A * math.sin(la1) + B * math.sin(la2)
        pts.append((math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))))
    return pts, d * EARTH_R


def los_analyze(dist_km: float, ground: list, ha: float, hb: float, f_mhz: float, hb_abs: float | None = None) -> dict:
    """Maastoprofiilin analyysi: maan kaarevuus (k = 4/3), suora näköyhteysviiva ja 1. Fresnel-vyöhyke."""
    import math
    n = len(ground)
    ya = ground[0] + ha
    # SRALin korkeus merenpinnasta on (yleensä) antennin korkeus; joissain asemissa se on maanpinnan korkeus →
    # ei koskaan alle maaston + antennin korkeuden maasta
    yb = max(hb_abs, ground[-1] + hb) if hb_abs is not None else ground[-1] + hb
    fghz = max(f_mhz, 1.0) / 1000
    out = {"d": [], "ground": [], "eff": [], "line": [], "fres": []}
    worst, worst_i = math.inf, None
    for i, g in enumerate(ground):
        di = dist_km * i / (n - 1)
        bulge = di * (dist_km - di) / (2 * K_FACTOR * EARTH_R) * 1000
        line = ya + (yb - ya) * (di / dist_km if dist_km else 0)
        r1 = 17.32 * math.sqrt(di * (dist_km - di) / (fghz * dist_km)) if 0 < di < dist_km else 0.0
        eff = g + bulge
        out["d"].append(round(di, 3)); out["ground"].append(round(g, 1)); out["eff"].append(round(eff, 1))
        out["line"].append(round(line, 1)); out["fres"].append(round(line - r1, 1))
        if 0 < i < n - 1 and r1 > 0:
            ratio = (line - eff) / r1
            if ratio < worst:
                worst, worst_i = ratio, i
    if worst_i is None:
        worst = 1.0
    verdict = "clear" if worst >= 0.6 else ("partial" if worst >= 0 else "blocked")
    fspl = 32.45 + 20 * math.log10(max(dist_km, 0.001)) + 20 * math.log10(max(f_mhz, 1.0))
    res = {**out, "km": round(dist_km, 2), "ya": round(ya, 1), "yb": round(yb, 1), "verdict": verdict,
           "clear_ratio": round(worst, 2), "fspl": round(fspl, 1)}
    if worst_i is not None:
        r1 = 17.32 * math.sqrt(out["d"][worst_i] * (dist_km - out["d"][worst_i]) / (fghz * dist_km))
        res["worst"] = {"km": out["d"][worst_i], "above_line": round(out["eff"][worst_i] - out["line"][worst_i], 1),
                        "fresnel_r": round(r1, 1)}
    return res


async def los_profile(a, b, ha: float, hb: float, f_mhz: float, hb_abs: float | None = None) -> dict:
    """Hakee maaston korkeudet Open-Meteosta (100 pistettä) ja analysoi näköyhteyden."""
    pts, dist = _interp(a, b, 100)
    if dist > LOS_MAX_KM:
        raise ValueError(tr("Etäisyys on liian pitkä (enintään {n} km)").format(n=LOS_MAX_KM))
    key = tuple((round(p[0], 4), round(p[1], 4)) for p in (pts[0], pts[-1]))
    ground = _elev_cache.get(key)
    if ground is None:
        from .messaging import http_session, read_body
        params = {"latitude": ",".join(f"{p[0]:.5f}" for p in pts), "longitude": ",".join(f"{p[1]:.5f}" for p in pts)}
        async with http_session(timeout=30) as sess:
            async with sess.get(ELEV_URL, params=params, headers={"User-Agent": UA}) as r:
                if r.status != 200:
                    raise RuntimeError(f"Open-Meteo HTTP {r.status}")
                data = json.loads((await read_body(r, 200_000)).decode("utf-8", "replace"))
        ground = [float(x) if x is not None else 0.0 for x in (data.get("elevation") or [])]
        if len(ground) != len(pts):
            raise RuntimeError(tr("Korkeustietoja ei saatu"))
        if len(_elev_cache) > 200:
            _elev_cache.clear()
        _elev_cache[key] = ground
    return los_analyze(dist, ground, ha, hb, f_mhz, hb_abs)


def chirp_csv(items: list[dict]) -> str:
    """CHIRP-yhteensopiva CSV analogisille (FM) toistimille ja simplex-asemille."""
    import csv
    import io
    import re as _re
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["Location", "Name", "Frequency", "Duplex", "Offset", "Tone", "rToneFreq", "cToneFreq", "DtcsCode",
                "DtcsPolarity", "Mode", "TStep", "Skip", "Comment", "URCALL", "RPT1CALL", "RPT2CALL"])
    loc = 1
    for r in items:
        if not r.get("freq") or "FM" not in (r.get("modes") or []):
            continue
        tone = ""
        for a in r.get("access") or []:
            m = _re.search(r"(\d{2,3}\.\d)", a) if a.startswith("CTCSS") else None
            if m:
                tone = m.group(1)
                break
        sh = r.get("shift") or 0
        comment = " · ".join(x for x in (r.get("name"), ", ".join(r.get("access") or []), r.get("loc")) if x)
        w.writerow([loc, (r.get("call") or "")[:8], f"{r['freq']:.6f}", "-" if sh < 0 else ("+" if sh > 0 else ""),
                    f"{abs(sh):.6f}", "Tone" if tone else "", tone or "88.5", "88.5", "023", "NN", "FM", "12.50", "",
                    comment[:100], "", "", ""])
        loc += 1
    return buf.getvalue()
