"""Matkavahti: seuraa liikkuvaa asemaa ja kertoo, mitä edessä on – tieliikennetiedotteet, liukkaus ja säävaroitukset.

Sijainti tulee tässä järjestyksessä: autonäkymän laite (/api/car/pos), ohjelman GPS, oman aseman APRS-paketit (oma radio tai
APRS-IS). Reittiä ei lasketa eikä sijaintia tai määränpäätä lähetetä reittipalveluun: "edessä" on kulkusuunnan sektori, ja jos
määränpää on annettu, myös suora käytävä sitä kohti. Tiedotteet ja tiesää haetaan koko maan listoina ja rajataan täällä.
Ohjelma ei lähetä laitteen sijainnista APRS-majakkaa.

RepeaterBook: Matkavahti ei näytä toistimia eikä käytä RepeaterBookin tietoja (sovelluksen 180 ehdot kieltävät reitti- ja
läheisyyshaun, GPS-pohjaisen valinnan ja autonäkymän). Tätä vahtii myös testi test_trip_has_no_repeater_data."""
from __future__ import annotations

import asyncio
import logging
import math
import re
import time

from .i18n import dist, get_lang, tr
from .services import distance_km, latlon_to_locator, parse_location
from .warnareas import COLORS, WarnAreas, near_polys

log = logging.getLogger("bmmonitor.tripwatch")

DEFAULT_TRIP = {"enabled": False, "call": "", "ahead_km": 30, "works": True, "weights": False, "roadwx": True, "warnings": True,
                "sms": False, "min_gap": 5, "dest": None}
CALL_RE = re.compile(r"^[A-Z0-9]{3,7}(-[0-9A-Z]{1,2})?$")
TICK = 15
FRESH = {"device": 120, "gps": 60, "aprs": 1200}   # s: näin vanha sijainti vielä kelpaa
STOP_AFTER = 900                                   # s ilman liikettä → matka tauolla, mitään ei haeta
MOVE_KM = 0.3                                      # tätä pienempi siirtymä on paikallaan heilumista
MIN_SPEED = 8                                      # km/h
WORK_KM = 15                                       # tietyöt ja rajoitukset vain läheltä, vakavat koko matkalta
SEEN_TTL = {"traffic": 12 * 3600, "warn": 3 * 3600, "slip": 2 * 3600}
SLIP_GAP = 1800
ARRIVED_KM = 2.0
TRAFFIC_TTL = {"FI": 180, "SE": 300, "LT": 600}
WARN_TTL, WX_TTL = 300, 180
RADIO_MAX = 67
# varoitukset, jotka eivät koske tiellä liikkujaa: meri ja rannikko, metsäpalo, helle ja UV (kaikki muut kerrotaan)
OFF_ROAD = re.compile(r"\bmerel|merialue|aallok|vedenkork|metsäpalo|maastopalo|ruohikkopalo|\bhelle|\buv\b|uimavesi|sea areas?|for sea|havsområd|till havs|"
                      r"coastal|marine|small craft|rip current|beach|forest|wild.?fire|high.?temperature|\bheat|extreme heat", re.I)
OFF_ROAD_SEA = re.compile(r"^(near |severe |strong )?gale\b|^(violent )?storm$|^hurricane force", re.I)     # Pohjoismaiden merivaroitukset


def normalize_trip(new: dict, old: dict) -> dict:
    out = {**DEFAULT_TRIP, **(old or {})}
    for k in ("enabled", "works", "weights", "roadwx", "warnings", "sms"):
        if k in new:
            out[k] = bool(new[k])
    if "call" in new:
        c = str(new["call"] or "").strip().upper()
        if c and not CALL_RE.match(c):
            raise ValueError(tr("Virheellinen kutsu: {x}", x=c))
        out["call"] = c
    for k, lo, hi in (("ahead_km", 5, 100), ("min_gap", 1, 60)):
        if k in new:
            try:
                out[k] = max(lo, min(hi, round(float(str(new[k]).replace(",", ".")))))
            except ValueError:
                raise ValueError(tr("Anna luku väliltä {a}–{b}", a=lo, b=hi)) from None
    if "dest" in new:
        d = new["dest"]
        if isinstance(d, dict) and d.get("lat") is not None:
            la, lo = float(d["lat"]), float(d["lon"])
            if not (-90 <= la <= 90 and -180 <= lo <= 180):
                raise ValueError(tr("Virheellinen sijainti"))
            out["dest"] = {"lat": round(la, 5), "lon": round(lo, 5), "label": str(d.get("label") or latlon_to_locator(la, lo))[:60]}
        elif isinstance(d, str) and d.strip():
            la, lo = parse_location(d)
            out["dest"] = {"lat": round(la, 5), "lon": round(lo, 5), "label": d.strip()[:60]}
        else:
            out["dest"] = None
    return out


def course(a, b) -> float:
    la1, la2, dl = math.radians(a[0]), math.radians(b[0]), math.radians(b[1] - a[1])
    return math.degrees(math.atan2(math.sin(dl) * math.cos(la2),
                                   math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl))) % 360


def offset(pos, crs: float, km: float) -> tuple[float, float]:
    """Piste km päässä suuntaan crs (pienille matkoille riittävä tasoarvio)."""
    la = pos[0] + km / 111.2 * math.cos(math.radians(crs))
    return la, pos[1] + km / 111.2 * math.sin(math.radians(crs)) / max(0.05, math.cos(math.radians(pos[0])))


def along_cross(pos, crs: float, pt) -> tuple[float, float]:
    """Pisteen paikka kulkusuunnassa: (km eteenpäin, km sivussa)."""
    y = (pt[0] - pos[0]) * 111.2
    x = (pt[1] - pos[1]) * 111.2 * math.cos(math.radians((pos[0] + pt[0]) / 2))
    s, c = math.sin(math.radians(crs)), math.cos(math.radians(crs))
    return x * s + y * c, abs(x * c - y * s)


def item_ahead(item: dict, pos, crs: float | None, severe: bool, ahead_km: float, dest=None) -> float | None:
    """Kuinka monen kilometrin päässä edessä tapahtuma on, tai None. Vakavat (onnettomuus, suljettu tie) koko matkalta ja
    leveämmältä sektorilta, tietyöt ja rajoitukset vain läheltä ja kapeammalta."""
    reach = ahead_km if severe else min(ahead_km, WORK_KM)
    side0, slope = (1.5, 0.25) if severe else (1.0, 0.12)
    bb = item.get("_bb")
    if bb:                                       # nopea karsinta: kaukana olevien viivoja ei käydä läpi
        dla = reach / 111.2 + 0.02
        dlo = dla / max(0.05, math.cos(math.radians(pos[0])))
        if bb[0] > pos[0] + dla or bb[1] < pos[0] - dla or bb[2] > pos[1] + dlo or bb[3] < pos[1] - dlo:
            return None
    dd = distance_km(*pos, *dest) if dest else None
    dc = course(pos, dest) if dest else None
    best = None
    for ln in item.get("geo") or []:
        for pt in ln:
            ok = False
            if crs is not None:
                al, cr = along_cross(pos, crs, pt)
                ok = -0.2 <= al <= (min(reach, 8) if dest else reach) and cr <= side0 + slope * max(0, al)
            if not ok and dest:                  # käytävä määränpäätä kohti: levein puolivälissä, kapenee perillä
                al, cr = along_cross(pos, dc, pt)
                ok = 0 <= al <= min(reach, dd + 1) and cr <= side0 + slope * min(al, max(0, dd - al))
            if ok:
                d = distance_km(*pos, *pt)
                if d <= reach and (best is None or d < best):
                    best = d
    return best


def on_road(event: str, cc: str = "") -> bool:
    return not (OFF_ROAD.search(event) or (cc in ("NO", "SE", "DK", "FI", "IS") and OFF_ROAD_SEA.search(event.strip())))


def bbox(geo) -> list[float] | None:
    pts = [p for ln in geo or [] for p in ln]
    if not pts:
        return None
    return [min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts)]


def cut(s: str, n: int = RADIO_MAX) -> str:
    return s if len(s) <= n else s[:n - 1].rstrip(" ,–-") + "…"


class Track:
    """Yhden lähteen sijaintihistoria: liikkuuko, mihin suuntaan ja kuinka nopeasti."""

    def __init__(self):
        self.pts: list[tuple[float, float, float]] = []      # (aika, lat, lon), siirtymä vähintään MOVE_KM
        self.at = 0.0
        self.pos: tuple[float, float] | None = None
        self.course: float | None = None
        self.speed: float | None = None
        self.moved = 0.0

    def add(self, lat: float, lon: float, now: float, crs=None, speed=None):
        if self.pts and now - self.at > 2 * STOP_AFTER:         # pitkä tauko: vanha suunta ei enää kerro mitään
            self.pts, self.course = [], None
        self.at, self.pos = now, (lat, lon)
        self.speed = speed
        if not self.pts:
            self.pts = [(now, lat, lon)]
            if speed is not None and speed >= MIN_SPEED and crs is not None:
                self.course, self.moved = float(crs), now
            return
        t0, la, lo = self.pts[-1]
        d = distance_km(la, lo, lat, lon)
        if d >= MOVE_KM:
            v = d / max(1.0, now - t0) * 3600
            if v > 400:                                       # hyppy (virheellinen sijainti tai toinen laite): aloitetaan alusta
                self.pts, self.course = [(now, lat, lon)], None
                return
            self.moved, self.course = now, course((la, lo), (lat, lon))
            if speed is None:
                self.speed = v
            self.pts = [*self.pts, (now, lat, lon)][-10:]
        if speed is not None and speed >= MIN_SPEED and crs is not None:
            self.course, self.moved = float(crs), now

    def moving(self, now: float) -> bool:
        return bool(self.moved) and now - self.moved < STOP_AFTER


class TripAreas(WarnAreas):
    """Varoitusalueet auton kohdalla: sama koodi ja aluerajat kuin kartalla, mutta lähde sijainnin maan mukaan."""

    def __init__(self, mon, src: dict, geo):
        super().__init__(mon, None, False)
        self.src, self.geo = src, geo

    @property
    def cfg(self) -> dict:
        return {"traffic_weather": True, **self.src}


class TripWatch:
    def __init__(self, mon, demo: bool = False):
        self.mon, self.demo = mon, demo
        self.tracks: dict[str, Track] = {}                    # "device", "gps" tai "aprs:KUTSU-9"
        self.seen: dict[str, float] = {}
        self.radio_seen: dict[str, float] = {}
        self.radio_at = 0.0
        self.slip_at = 0.0
        self.events: list[dict] = []
        self.state: dict = {"state": "off"}
        self.notes: list[str] = []
        self._traffic: dict[str, tuple[float, list, str]] = {}
        self._areas: dict[str, TripAreas] = {}
        self._wx: tuple[float, tuple, dict] = (0.0, (), {})
        self._lock = asyncio.Lock()
        self._demo_t0 = time.time()

    @property
    def cfg(self) -> dict:
        c = self.mon.cfg.get("trip")
        return c if isinstance(c, dict) else DEFAULT_TRIP

    def retext(self):
        """Kieli vaihtui: tiedotteiden tekstit jäsennetään uudelleen."""
        self._traffic.clear()
        self._wx = (0.0, (), {})

    # ---------- sijainti ----------
    def own_bases(self) -> set[str]:
        c = self.mon.cfg
        calls = [(c.get("log") or {}).get("my_call"), (c.get("messaging") or {}).get("login"), ((c.get("aprsrx") or {}).get("beacon") or {}).get("call")]
        return {str(x).upper().split("-")[0] for x in calls if x}

    def follows(self, call: str) -> bool:
        """Seurataanko tätä APRS-asemaa: valittu kutsu, tai tyhjänä kaikki omat asemat (kiinteä asema ei liiku, joten se ei haittaa)."""
        want = self.cfg.get("call") or ""
        call = call.upper()
        if want:
            return call == want or ("-" not in want and call.split("-")[0] == want)
        return call.split("-")[0] in self.own_bases()

    def is_filter(self) -> str:
        """APRS-IS-suodatin: seurattavan aseman omat paketit (omat kutsut ovat suodattimessa jo muutenkin)."""
        c = self.cfg.get("call") if self.cfg.get("enabled") else ""
        return f"b/{c.split('-')[0]}*" if c else ""

    def on_aprs(self, call: str, pos, now: float | None = None):
        if not pos or not self.cfg.get("enabled") or not self.follows(call):
            return
        self.tracks.setdefault("aprs:" + call.upper(), Track()).add(pos[0], pos[1], now or time.time())

    def on_is_line(self, line: str):
        """APRS-IS:n rivi: jäsennetään vain seurattavan aseman paketit."""
        call = line.split(">", 1)[0]
        if len(call) > 9 or not self.follows(call):
            return
        from .aprsrx import parse_position
        m = re.match(r"^[^>]+>([A-Z0-9-]{1,9})[^:]*:(.+)$", line)
        if m:
            self.on_aprs(call, parse_position(m[1], m[2].encode("latin-1", "replace")))

    def on_device(self, lat: float, lon: float, crs=None, speed=None, now: float | None = None):
        if self.cfg.get("enabled"):
            self.tracks.setdefault("device", Track()).add(lat, lon, now or time.time(), crs, speed)

    def poll_gps(self, now: float):
        g = self.mon.gps.snapshot()
        if g.get("enabled") and (g.get("fix") or 0) >= 2 and g.get("lat") is not None and (g.get("age") or 0) <= FRESH["gps"]:
            self.tracks.setdefault("gps", Track()).add(g["lat"], g["lon"], now, g.get("course"), g.get("speed"))

    def pick(self, now: float) -> tuple[str, Track] | None:
        """Paras lähde: tuore ja liikkuva ensin, muuten tuorein paikallaan oleva."""
        ok = [(k, t) for k, t in self.tracks.items() if t.pos and now - t.at <= FRESH[k.split(":")[0]]]
        order = {"device": 0, "gps": 1, "aprs": 2}
        ok.sort(key=lambda x: (not x[1].moving(now), order[x[0].split(":")[0]], -x[1].at))
        return ok[0] if ok else None

    # ---------- tiedot ----------
    def country(self, pos) -> str:
        cc = self.mon.act.countries.at(pos[0], pos[1]) or ""
        return "FI" if cc == "AX" else cc

    async def traffic(self, cc: str) -> tuple[list, str]:
        """Maan kaikki voimassa olevat tiedotteet (välimuistissa). Auton sijaintia ei kerrota palvelimelle."""
        T = self.mon.services.services["traffic"]
        at, items, err = self._traffic.get(cc, (0.0, [], ""))
        if time.time() - at < (60 if err else TRAFFIC_TTL[cc]):
            return items, err
        try:
            new = await T.nationwide(cc)
            for i in new:
                i["_bb"] = bbox(i.get("geo"))
            items, err = new, ""
        except Exception as e:  # noqa: BLE001
            from .messaging import friendly_error
            log.info("Matkavahti, tiedotteet %s: %s", cc, e)
            err = friendly_error(e)
        self._traffic[cc] = (time.time(), items, err)
        return items, err

    def warn_source(self, cc: str) -> dict | None:
        from .services import suggest_sources
        return suggest_sources(cc).get("warnings")

    async def areas(self, cc: str, pts: list) -> dict | None:
        src = self.warn_source(cc)
        if not src:
            return None
        A = self._areas.get(cc)
        if A is None:
            A = self._areas[cc] = TripAreas(self.mon, src, self.mon.warnareas.geo)
        la, lo = [p[0] for p in pts], [p[1] for p in pts]
        return await A.get((min(lo), min(la), max(lo), max(la)))

    async def roadwx(self, pos) -> dict:
        at, p0, r = self._wx
        if time.time() - at < WX_TTL and p0 and distance_km(*p0, *pos) < 5:
            return r
        r = await self.mon.roadinfo.roadwx(pos[0], pos[1], get_lang())
        self._wx = (time.time(), tuple(pos), r)
        return r

    # ---------- arvio ----------
    async def look(self, pos, crs, now: float) -> list[dict]:
        """Mitä edessä on: lista tärkeysjärjestyksessä."""
        c, dest = self.cfg, self.cfg.get("dest")
        ahead_km = float(c.get("ahead_km") or 30)
        dpt = (dest["lat"], dest["lon"]) if dest else None
        head = crs if crs is not None else course(pos, dpt) if dpt else None
        reach = min(ahead_km, distance_km(*pos, *dpt)) if dpt else ahead_km
        line = course(pos, dpt) if dpt and distance_km(*pos, *dpt) > 8 else head        # kaukana: määränpään suunta
        pts = [tuple(pos)] + ([offset(pos, line, reach * f) for f in (1 / 3, 2 / 3, 1)] if line is not None else [])
        ccs = list(dict.fromkeys(x for x in (self.country(p) for p in pts) if x))
        out, notes = [], []
        if self.demo:
            return self.demo_events(pos)
        for cc in ccs:
            if cc not in TRAFFIC_TTL or not self.mon.services.services["traffic"].has_country(cc):
                if cc == ccs[0]:
                    notes.append(tr("Tieliikennetiedotteita ei ole saatavilla tässä maassa ({cc}).", cc=cc))
                continue
            items, err = await self.traffic(cc)
            if err:
                notes.append(tr("Tieliikennetiedotteet") + f" ({cc}): {err}")
            out += await asyncio.to_thread(self.traffic_events, items, pos, head, ahead_km, dpt, now)
        if c.get("warnings", True):
            for cc in ccs:
                a = await self.areas(cc, pts)
                if a is None:
                    continue
                if not a.get("ok"):
                    notes.append(tr("Säävaroitukset") + f" ({cc}): {a.get('error')}")
                elif a.get("note"):                          # MeteoAlarmin aluerajat latautuvat
                    notes.append(tr("Säävaroitukset") + f" ({cc}): {a['note']}")
                out += self.warn_events(a, pts, cc)
        if c.get("roadwx", True):
            p = pts[1] if len(pts) > 1 and reach > 9 else pts[0]
            w = await self.roadwx(p)
            if w.get("slippery"):
                txt = tr("Liukasta") + (f": {w['keli']}" if w.get("keli") else "")
                out.append({"key": f"slip|{w.get('station')}|{w.get('keli')}", "kind": "slip", "prio": 2, "km": None, "severe": True,
                            "text": f"{txt}, {w.get('station') or ''}".rstrip(", "), "pos": [w["lat"], w["lon"]] if w.get("lat") is not None else None})
        self.notes = notes
        best: dict[str, dict] = {}
        for e in out:                                # sama varoitus kahden maan listalta tai kahdella alueella: vain kerran
            if e["key"] not in best or (e["km"] or 0) < (best[e["key"]]["km"] or 0):
                best[e["key"]] = e
        return sorted(best.values(), key=lambda e: (e["prio"], e["km"] if e["km"] is not None else 0))

    def traffic_events(self, items, pos, crs, ahead_km, dest, now) -> list[dict]:
        c, out = self.cfg, []
        for i in items:
            t = i.get("type")
            if t == "EXEMPTED_TRANSPORT" or (t == "ROAD_WORK" and not c.get("works", True)) or (t == "WEIGHT_RESTRICTION" and not c.get("weights")):
                continue
            if (i.get("start") and i["start"] > now + 1800) or (i.get("end") and i["end"] < now):
                continue
            sev = bool(i.get("severe"))
            if sev and t == "ROAD_WORK" and not i.get("src"):       # Digitraffic: "kaista suljettu" ei tietyössä ole vakava, "tie suljettu" on
                sev = bool(re.search(r"\b(tie|ajorata|silta) suljettu|katkaistu", i["short"].lower()))
            d = item_ahead(i, pos, crs, sev or t == "TRAFFIC_ANNOUNCEMENT", ahead_km, dest)
            if d is None:
                continue
            pt = min((p for ln in i["geo"] for p in ln), key=lambda p: distance_km(*pos, *p))
            out.append({"key": f"traffic|{i['id']}" + ("|!" if sev else ""), "kind": "traffic", "prio": 0 if sev else 4 if t != "TRAFFIC_ANNOUNCEMENT" else 3,
                        "km": round(d, 1), "text": i["short"], "severe": sev, "type": t, "pos": list(pt), "ref": i["id"], "src": i.get("src") or "Fintraffic"})
        return out

    def warn_events(self, a: dict, pts: list, cc: str = "") -> list[dict]:
        least = COLORS.get((self.mon.cfg["services"].get("warnings") or {}).get("min_color") or "yellow", 1)
        out = {}
        for ar in a.get("areas") or []:
            hit = next((n for n, p in enumerate(pts) if near_polys(p[0], p[1], ar["p"], 0)), None)
            if hit is None:
                continue
            for n in ar["w"]:
                w = a["warnings"][n]
                lvl = COLORS.get(w["c"], 1)
                if w.get("later") or lvl < least or not on_road(w["e"], cc):
                    continue
                k = f"warn|{w['e']}|{w['c']}"
                if k in out and out[k]["_n"] <= hit:
                    continue
                col = {"yellow": tr("keltainen"), "orange": tr("oranssi"), "red": tr("punainen")}.get(w["c"], "")
                out[k] = {"key": k, "kind": "warn", "prio": {3: 1, 2: 2}.get(lvl, 5), "km": None, "severe": lvl >= 3, "color": w["c"], "here": hit == 0,
                          "text": f"{w['e']} ({col}), {ar['n']}" + (f", {w['t']}" if w.get("t") else ""), "pos": None, "_n": hit}
        return list(out.values())

    # ---------- kertominen ----------
    def line(self, e: dict) -> str:
        if e["km"] is not None:
            return (tr("Nyt") if e["km"] < 0.5 else dist(e["km"])) + ": " + e["text"]
        return e["text"] if e.get("here") else tr("Edessä") + ": " + e["text"]

    def tell(self, events: list[dict], now: float, src: str):
        """Yksi hälytys kerrallaan, tärkein ensin; jokaisesta asiasta vain kerran."""
        for d in (self.seen, self.radio_seen):
            for k in [k for k, t in d.items() if now - t > SEEN_TTL.get(k.split("|")[0], 7200)]:
                del d[k]

        def fresh(e, seen):
            return e["key"] not in seen and not (e["kind"] == "slip" and seen is self.seen and now - self.slip_at < SLIP_GAP)
        new = next((e for e in events if fresh(e, self.seen)), None)
        if new:
            self.seen[new["key"]] = now
            if new["kind"] == "slip":
                self.slip_at = now
            self.alert(new)
        if not self.cfg.get("sms") or now - self.radio_at < 60 * float(self.cfg.get("min_gap") or 5):
            return
        e = next((e for e in events if fresh(e, self.radio_seen)), None)
        if not e:
            return
        self.radio_seen[e["key"]], self.radio_at = now, now
        to = self.cfg.get("call") or (src.split(":", 1)[1] if src.startswith("aprs:") else "")
        if to and "-" not in to and src.startswith("aprs:"):
            to = src.split(":", 1)[1]
        if to and to.split("-")[0] not in self.own_bases():     # toisen asemaa voi seurata, mutta sille ei lähetetä viestejä
            to = ""
        self.mon.hub.announce("", cut(self.line(e)), source="trip", urgent=e["kind"] == "warn" and e["severe"], to=to or None)

    def alert(self, e: dict):
        icon = {"traffic": "🚧", "slip": "⚠", "warn": "⚠"}[e["kind"]]
        w = self.mon.watcher
        w.seq += 1
        text = self.line(e)
        w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": "trip", "service_title": tr("Matkavahti"),
                             "title": f"{icon} {text}", "body": tr("Matkavahti"), "level": "bad" if e["severe"] else "warn", "call": "", "tg": None,
                             "via": "", "sms": "", "short": text, "urgent": e["kind"] == "warn" and e["severe"],
                             **({"pos": e["pos"], "ref": e.get("ref")} if e.get("pos") else {})})
        self.mon.touch()

    async def tick(self, now: float | None = None):
        now = now or time.time()
        if not self.cfg.get("enabled"):
            self.state, self.events = {"state": "off"}, []
            self.tracks.clear()
            return
        if self.demo:
            self.demo_move(now)
        self.poll_gps(now)
        got = self.pick(now)
        if not got:
            self.state, self.events = {"state": "nopos"}, []
            return
        src, t = got
        moving = t.moving(now)
        self.state = {"state": "moving" if moving else "still", "src": src.split(":")[0], "call": src.partition(":")[2], "at": t.at,
                      "lat": round(t.pos[0], 5), "lon": round(t.pos[1], 5), "course": round(t.course) % 360 if t.course is not None else None,
                      "speed": round(t.speed) if t.speed is not None and moving else None}
        dest = self.cfg.get("dest")
        if dest:
            d = distance_km(*t.pos, dest["lat"], dest["lon"])
            self.state["dest_km"] = round(d, 1)
            if d < ARRIVED_KM and moving:                      # perillä: määränpää pois, ettei se ohjaa seuraavaa matkaa
                self.mon.update_config({"trip": {"dest": None}})
        if not moving:
            self.events = []
            return
        async with self._lock:
            self.events = await self.look(t.pos, t.course, now)
        self.tell(self.events, now, src)

    async def run(self):
        while True:
            await asyncio.sleep(TICK)
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.exception("Matkavahti")

    def snapshot(self) -> dict:
        return {"now": time.time(), **self.state, "enabled": bool(self.cfg.get("enabled")), "dest": self.cfg.get("dest"), "notes": self.notes if self.state.get("state") == "moving" else [],
                "ahead": [{**{k: e.get(k) for k in ("kind", "km", "text", "severe", "color", "pos", "ref", "src", "type")}, "line": self.line(e)}
                          for e in self.events[:12]]}

    # ---------- demotila ----------
    def demo_move(self, now: float):
        s = (now - self._demo_t0) % 3600                        # keksitty ajo Helsingistä pohjoiseen 80 km/h
        la, lo = offset((60.25, 24.87), 335, s / 3600 * 80)
        self.on_device(la, lo, 335, 80, now)

    def demo_events(self, pos) -> list[dict]:
        def tr_ev(i, km, text, sev, typ):
            return {"key": f"traffic|demo{i}", "kind": "traffic", "prio": 0 if sev else 4, "km": km, "text": text, "severe": sev, "type": typ,
                    "pos": list(offset(pos, 335, km)), "ref": f"demo{i}", "src": "Fintraffic"}
        return [tr_ev(1, 18.0, tr("Tie {n}", n=3) + " Hyvinkää: " + tr("onnettomuus (demo)"), True, "TRAFFIC_ANNOUNCEMENT"),
                {"key": "slip|demo", "kind": "slip", "prio": 2, "km": None, "severe": True, "text": tr("Liukasta") + ", Klaukkala (demo)", "pos": None},
                tr_ev(2, 6.0, tr("Tie {n}", n=3) + " Nurmijärvi: " + tr("tietyö (demo)"), False, "ROAD_WORK")]
