"""Aktivointiavustaja: oma POTA-, WWFF- tai SOTA-aktivointi kentältä.

- Lähimmät kohteet GPS-sijainnista (tai kotisijainnista) paikallisista kohdeluetteloista; ohjelma ehdottaa lähintä,
  käyttäjä vahvistaa. Kohteen piste on luettelon koordinaatti (puiston keskipiste tms.), ei aluerajaa – siksi ehdotus.
- Kohdeluettelot ladataan vain käyttäjän pyynnöstä (Päivitä kohdeluettelot), enintään kerran vuorokaudessa:
  POTA https://api.pota.app/program/parks/<maa> (kotimaa ja GPS-sijainnin maa),
  WWFF https://wwff.co/wwff-data/wwff_directory.csv (koko luettelo; tallennetaan vain voimassa olevat koordinaatteineen).
- SOTA: huippuluetteloa ei ladata (SOTAn tietojen käyttö vaatii SOTAn ennakkohyväksynnän); kohde annetaan käsin.
- Käynnissä oleva aktivointi (asetus activations.mine) täyttää lokiin MY_POTA_REF / MY_WWFF_REF / MY_SOTA_REF ja GPS:n
  lokaattorin. Yhdellä painalluksella oma ilmoitus POTAan ja WWFF:ään sekä APRS-objekti (kohde, taajuus ja moodi).
- Laskuri: POTA 10 yhteyttä saman UTC-päivän aikana, WWFF 44 eri yhteyttä (kutsu, kaista, moodi) yhteensä,
  SOTA 4 yhteyttä saman UTC-päivän aikana.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import math
import re
import time
from pathlib import Path

from .i18n import tr

log = logging.getLogger("bmmonitor.actassist")

POTA_PROGRAM_PARKS = "https://api.pota.app/program/parks/{cc}"
WWFF_DIRECTORY = "https://wwff.co/wwff-data/wwff_directory.csv"
UPDATE_GAP = 86400              # luettelot päivitetään enintään kerran vuorokaudessa
STALE = 30 * 86400              # vanhempi luettelo: kehotus päivittää
WWFF_MAX_BYTES = 80 * 1024 * 1024
NEAR_KM = (2, 5, 10, 25)
TARGETS = {"pota": 10, "wwff": 44, "sota": 4}
OBJ_SYMBOL = "/;"               # APRS: kannettava asema / leiri (portable operation)

REF_RE = {"pota": re.compile(r"^[A-Z0-9]{1,4}-\d{4,5}$"),
          "wwff": re.compile(r"^[A-Z0-9]{1,4}FF-\d{4}$"),
          "sota": re.compile(r"^[A-Z0-9]{1,4}/[A-Z0-9]{2}-\d{3}$")}

DEFAULT_MINE = {"pota": "", "wwff": "", "sota": "", "start": 0, "mhz": "", "mode": "SSB", "aprs": True, "radius": 5,
                "obj": ""}       # obj: lähetetyn APRS-objektin nimi (poistetaan lopetettaessa)


def normalize_mine(new: dict, old: dict) -> dict:
    out = {**DEFAULT_MINE, **(old or {})}
    if not isinstance(new, dict):
        return out
    for k in ("pota", "wwff", "sota"):
        if k in new:
            v = str(new[k] or "").strip().upper().replace(" ", "")
            if v and not REF_RE[k].match(v):
                raise ValueError(tr("Virheellinen kohde: {x}", x=v))
            out[k] = v
    if "mhz" in new:
        v = str(new["mhz"] or "").strip().replace(",", ".")
        if v:
            try:
                f = float(v)
            except ValueError:
                raise ValueError(tr("Virheellinen taajuus")) from None
            if not 0.1 < f < 300000:
                raise ValueError(tr("Virheellinen taajuus"))
            v = f"{f:.4f}".rstrip("0").rstrip(".")
        out["mhz"] = v
    if "mode" in new:
        m = str(new["mode"] or "SSB").upper()
        out["mode"] = m if re.match(r"^[A-Z0-9]{2,8}$", m) else "SSB"
    if "aprs" in new:
        out["aprs"] = bool(new["aprs"])
    if "radius" in new:
        try:
            r = int(new["radius"])
        except (TypeError, ValueError):
            r = 5
        out["radius"] = r if r in NEAR_KM else 5
    return out


def active(mine: dict) -> bool:
    return bool(mine and mine.get("start") and (mine.get("pota") or mine.get("wwff") or mine.get("sota")))


def dist_km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


def bearing(a, b) -> int:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return int(round(math.degrees(math.atan2(y, x)))) % 360


def _f(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def parse_pota_parks(data) -> list[list]:
    """POTAn ohjelman puistot → [[tunnus, nimi, lat, lon], …] (vain koordinaatilliset, voimassa olevat)."""
    out = []
    for p in data if isinstance(data, list) else []:
        if not isinstance(p, dict):
            continue
        ref = str(p.get("reference") or "").upper()
        la, lo = _f(p.get("latitude")), _f(p.get("longitude"))
        if not REF_RE["pota"].match(ref) or la is None or lo is None or (la, lo) == (0.0, 0.0):
            continue
        if str(p.get("active", 1)) in ("0", "False", "false"):
            continue
        if -90 <= la <= 90 and -180 <= lo <= 180:
            out.append([ref, str(p.get("name") or "")[:80], round(la, 5), round(lo, 5)])
    return out


def parse_wwff_csv(text: str) -> list[list]:
    """WWFF-hakemisto (CSV) → [[tunnus, nimi, lat, lon], …]; vain voimassa olevat (status active) koordinaatteineen."""
    rd = csv.DictReader(io.StringIO(text))
    if not rd.fieldnames:
        return []
    keys = {k.strip().lower(): k for k in rd.fieldnames if k}
    kr, kn, ks = keys.get("reference"), keys.get("name"), keys.get("status")
    kla, klo = keys.get("latitude") or keys.get("lat"), keys.get("longitude") or keys.get("lon")
    if not (kr and kla and klo):
        raise ValueError(tr("WWFF-luettelon muoto on muuttunut"))
    out = []
    for row in rd:
        ref = str(row.get(kr) or "").strip().upper()
        if not REF_RE["wwff"].match(ref):
            continue
        if ks and str(row.get(ks) or "active").strip().lower() not in ("active", ""):
            continue
        la, lo = _f(row.get(kla)), _f(row.get(klo))
        if la is None or lo is None or (la, lo) == (0.0, 0.0) or not (-90 <= la <= 90 and -180 <= lo <= 180):
            continue
        out.append([ref, str(row.get(kn) or "")[:80] if kn else "", round(la, 5), round(lo, 5)])
    return out


def aprs_object(name: str, lat: float, lon: float, comment: str, kill: bool = False, now: float | None = None) -> str:
    """APRS-objekti: ;NIMI_____*DDHHMMzDDMM.mmN/DDDMM.mmE;kommentti (nimi 9 merkkiä, '_' = poistettu objekti)."""
    from .station import position_info
    t = time.gmtime(time.time() if now is None else now)
    pos = position_info(lat, lon, OBJ_SYMBOL)[1:]          # ilman '='-alkua
    return f";{name[:9]:<9}{'_' if kill else '*'}{t.tm_mday:02d}{t.tm_hour:02d}{t.tm_min:02d}z{pos}{comment[:43]}"


def object_comment(mine: dict, call: str) -> str:
    f = mine.get("mhz") or ""
    out = ""
    for x in (f and f + "MHz", mine.get("mode") or "", mine.get("pota"), mine.get("wwff"), mine.get("sota"), call):
        if x and len(out) + len(x) + (1 if out else 0) <= 43:       # kokonaisina sanoina (APRS-objektin kommentti 43 merkkiä)
            out = f"{out} {x}" if out else x
    return out


def counts(db, mine: dict, now: float | None = None) -> dict:
    """Aktivoinnin yhteydet kohteittain: POTA ja SOTA tämän UTC-päivän, WWFF kaikki eri yhteydet."""
    now = time.time() if now is None else now
    day0 = now - now % 86400
    out = {}
    for k in ("pota", "wwff", "sota"):
        ref = mine.get(k)
        if not ref:
            continue
        if k == "wwff":
            n = db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT call, band, mode, submode FROM qsos WHERE my_wwff_ref=?)",
                           (ref,)).fetchone()[0]
        else:
            n = db.execute(f"SELECT COUNT(*) FROM (SELECT DISTINCT call, band, mode, submode FROM qsos WHERE my_{k}_ref=? AND start>=?)",
                           (ref, day0)).fetchone()[0]
        out[k] = {"ref": ref, "n": n, "need": TARGETS[k]}
    return out


class RefDirectory:
    """Paikalliset kohdeluettelot (config-kansio/act_directory.json)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.pota: dict[str, dict] = {}       # maa → {"t": aika, "refs": [...]}
        self.wwff: dict = {"t": 0, "refs": []}
        self.last_try = 0.0
        self.busy = False
        self.error: str | None = None
        self._near_key = None
        self._near = None
        try:
            d = json.loads(self.path.read_text("utf-8"))
            self.pota = {k: v for k, v in (d.get("pota") or {}).items() if isinstance(v, dict)}
            if isinstance(d.get("wwff"), dict):
                self.wwff = d["wwff"]
        except (OSError, ValueError, AttributeError):
            pass

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"pota": self.pota, "wwff": self.wwff}, separators=(",", ":")), "utf-8")
        tmp.replace(self.path)

    def info(self) -> dict:
        now = time.time()
        ts = [v.get("t", 0) for v in self.pota.values()] + ([self.wwff.get("t", 0)] if self.wwff.get("refs") else [])
        return {"pota": {cc: {"n": len(v.get("refs") or []), "t": v.get("t")} for cc, v in sorted(self.pota.items())},
                "wwff": {"n": len(self.wwff.get("refs") or []), "t": self.wwff.get("t") or None},
                "stale": bool(ts) and now - min(ts) > STALE, "empty": not ts, "busy": self.busy, "error": self.error}

    def nearby(self, lat: float, lon: float, km: float, limit: int = 8) -> dict:
        key = (round(lat, 3), round(lon, 3), km, id(self.wwff), tuple(sorted((k, v.get("t")) for k, v in self.pota.items())))
        if key == self._near_key:
            return self._near
        here = (lat, lon)
        dlat = km / 111.0 + 0.01
        dlon = km / max(1.0, 111.0 * math.cos(math.radians(lat))) + 0.01

        def scan(refs):
            got = []
            for r in refs:
                if abs(r[2] - lat) > dlat or abs(r[3] - lon) > dlon:
                    continue
                d = dist_km(here, (r[2], r[3]))
                if d <= km:
                    got.append({"ref": r[0], "name": r[1], "km": round(d, 2), "dir": bearing(here, (r[2], r[3])),
                                "lat": r[2], "lon": r[3]})
            return sorted(got, key=lambda x: x["km"])[:limit]
        pota = scan([r for v in self.pota.values() for r in v.get("refs") or []])
        self._near_key, self._near = key, {"pota": pota, "wwff": scan(self.wwff.get("refs") or [])}
        return self._near

    def find(self, prog: str, ref: str) -> list | None:
        refs = (self.wwff.get("refs") or []) if prog == "wwff" else [r for v in self.pota.values() for r in v.get("refs") or []]
        return next((r for r in refs if r[0] == ref), None)

    async def update(self, ccs: list[str], ua: str, force: bool = False) -> dict:
        """Lataa POTAn puistot annetuille maille ja WWFF-hakemiston. Käyttäjän pyynnöstä; virheet palautetaan."""
        from .messaging import friendly_error, http_session
        now = time.time()
        if self.busy:
            raise ValueError(tr("Kohdeluetteloiden päivitys on jo käynnissä"))
        if not force and now - self.last_try < 60:
            raise ValueError(tr("Odota hetki ennen uutta päivitystä"))
        self.busy, self.last_try, self.error = True, now, None
        res = {"pota": {}, "wwff": None, "errors": []}
        try:
            async with http_session(timeout=120) as sess:
                h = {"User-Agent": ua, "Accept": "application/json"}
                for cc in [c for c in dict.fromkeys(ccs) if c and re.match(r"^[A-Z]{2}$", c)]:
                    old = self.pota.get(cc) or {}
                    if not force and now - (old.get("t") or 0) < UPDATE_GAP:
                        res["pota"][cc] = len(old.get("refs") or [])
                        continue
                    try:
                        async with sess.get(POTA_PROGRAM_PARKS.format(cc=cc), headers=h) as r:
                            if r.status == 404:
                                raise RuntimeError(tr("POTAlla ei ole ohjelmaa maalle {x}", x=cc))
                            if r.status != 200:
                                raise RuntimeError(f"HTTP {r.status}")
                            refs = parse_pota_parks(await r.json(content_type=None))
                        if not refs:
                            raise RuntimeError(tr("POTAlla ei ole ohjelmaa maalle {x}", x=cc))
                        self.pota[cc] = {"t": now, "refs": refs}
                        res["pota"][cc] = len(refs)
                    except Exception as e:  # noqa: BLE001
                        res["errors"].append(f"POTA {cc}: {friendly_error(e)}")
                if force or now - (self.wwff.get("t") or 0) >= UPDATE_GAP:
                    try:
                        async with sess.get(WWFF_DIRECTORY, headers={**h, "Accept": "text/csv"}) as r:
                            if r.status != 200:
                                raise RuntimeError(f"HTTP {r.status}")
                            buf, size = [], 0
                            async for chunk in r.content.iter_chunked(1 << 16):
                                size += len(chunk)
                                if size > WWFF_MAX_BYTES:
                                    raise RuntimeError(tr("WWFF-luettelo on odotettua suurempi"))
                                buf.append(chunk)
                        refs = parse_wwff_csv(b"".join(buf).decode("utf-8", "replace"))
                        if not refs:
                            raise RuntimeError(tr("WWFF-luettelon muoto on muuttunut"))
                        self.wwff = {"t": now, "refs": refs}
                        res["wwff"] = len(refs)
                    except Exception as e:  # noqa: BLE001
                        res["errors"].append(f"WWFF: {friendly_error(e)}")
                else:
                    res["wwff"] = len(self.wwff.get("refs") or [])
            self.save()
        finally:
            self.busy = False
            self.error = "; ".join(res["errors"]) or None
            self._near_key = None
        log.info("Kohdeluettelot: POTA %s, WWFF %s%s", res["pota"], res["wwff"],
                 f" ({self.error})" if self.error else "")
        return res
