"""GPS-häiriöiden kooste (0.59): merkit siitä, että satelliittipaikannus ei toimi lähialueella.

Ohjelma ei hae mitään uutta, vaan lukee tietoa, joka sillä on jo:
- lentokoneet (ADS-B): kone ilmoittaa paikkansa tarkkuuden (NACp) ja luotettavuuden (NIC). Lentoliikenteessä vaaditaan
  NACp ≥ 8 ja NIC ≥ 7; tätä heikompi on "heikko". Osuus lasketaan samoin kuin gpsjam.org: (heikot − 1) / kaikki.
- laivat (AIS): laiva ilmoittaa, että paikannuslaite ei toimi tai paikka on laskettu suunnasta ja nopeudesta, tai sen
  paikka hyppää mahdottoman matkan.
- lentokoneiden viestit (ACARS/VDL2): koneen oma vikailmoitus GPS:stä tai ADS-B:stä, tai koneen kello on väärässä.
- oma GPS-vastaanotin: sijainti katoaa tai signaali heikkenee äkisti.

Kooste kertoo havainnot, ei syytä: heikko tarkkuus tai vikailmoitus voi johtua myös laitteesta. Kaikki pysyy muistissa.
"""
from __future__ import annotations

import asyncio
import calendar
import logging
import re
import statistics
import time
from collections import deque

from .i18n import tr
from .ranges import km_brg

log = logging.getLogger("bmmonitor.gpswatch")

DEFAULT_GPSWATCH = {"alert": False}
HOUR = 3600
KEEP = 24 * HOUR
MAX_EVENTS = 200
SAME = 3 * HOUR                 # sama kohde ja havainto: yksi rivi, kertojen määrä kasvaa
GOOD_NACP, GOOD_NIC = 8, 7      # lentoliikenteen vaatimus (14 CFR 91.227): paikka 93 m:n ja 370 m:n rajoissa
YELLOW, RED = 2, 10             # %, gpsjam.orgin rajat
MIN_AIR = 10                    # näin monta konetta ennen kuin osuudesta voi päätellä mitään
ALERT_HOLD = 6 * HOUR

_N = r"[ -]?(?:[12LR]\b)?"
FAULTS = (                      # (valmis nimi tai tyhjä = viestin oma teksti, tunnistus)
    ("", re.compile(r"(?<![A-Z])ADS-?B(?: OUT| RPTG)?" + _N + r" ?(?:FAULT|FAIL(?:ED|URE)?|INOP|NOT AVAIL\w*)\b")),
    ("", re.compile(r"(?<![A-Z])(?:GPS|GNSS)" + _N + r" ?(?:FAULT|FAIL(?:ED|URE)?|INOP|INVALID|LOST|NOT AVAIL\w*|PRIMARY LOST|JAM\w*|INTERFERENCE|SPOOF\w*)\b")),
    ("", re.compile(r"(?<![A-Z])UNABLE RNP\b")),
    ("GPS (MMR)", re.compile(r"(?<![A-Z])MMR\d-GPSSU\d")),          # Airbus A350: molemmat vastaanottimet; laitetunnus ei kerro lukijalle mitään
)
UNIT = re.compile(r"[ -]?\b[12LR]\b|(?<=S)[12](?= )")          # laitteen numero pois: "GPS 1 FAULT" ja "GPS2 FAULT" ovat sama asia lukijalle
PHASE = re.compile(r"(\d\d)NAV (?:GPS|ADS-?B)")          # Airbus: lennon vaihe ennen tekstiä; 01, 02 ja 10 = maassa
CLOCK_TS = re.compile(r"/TS(\d\d)(\d\d)(\d\d),(\d\d)(\d\d)(\d\d)")
CLOCK_POX = re.compile(r"^POX,[A-Z0-9 ]+,(\d\d)([A-Z]{3})(\d\d),(\d\d)(\d\d)(\d\d),")
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def normalize_gpswatch(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_GPSWATCH, **{k: v for k, v in (old or {}).items() if k in DEFAULT_GPSWATCH}}
    if "alert" in new:
        out["alert"] = bool(new["alert"])
    return out


def fault(text: str) -> str:
    """Koneen vikailmoitus paikannuksesta sellaisena kuin se on viestissä. Maassa tehty testi tai huolto ei kelpaa."""
    text = str(text or "")
    for name, rx in FAULTS:
        m = rx.search(text)
        if m:
            ph = PHASE.search(text)
            return "" if ph and ph.group(1) in ("01", "02", "10") else name or UNIT.sub("", m.group(0)).strip()
    return ""


def clock_off(text: str, t: float) -> float | None:
    """Kuinka paljon koneen kello poikkeaa vastaanoton ajasta (s), jos yli puoli tuntia; muuten None."""
    text = str(text or "")
    a, b = CLOCK_TS.search(text), CLOCK_POX.search(text)
    try:
        if a:
            h, mi, s, d, mo, y = map(int, a.groups())
        elif b and b.group(2) in MONTHS:
            d, mo, y, h, mi, s = int(b.group(1)), MONTHS.index(b.group(2)) + 1, *map(int, b.groups()[2:])
        else:
            return None
        if not (1 <= mo <= 12 and 1 <= d <= 31 and h < 24 and mi < 60 and s < 60):
            return None
        off = calendar.timegm((2000 + y, mo, d, h, mi, s)) - t
    except (ValueError, OverflowError):
        return None
    return off if abs(off) > 1800 else None


def accuracy(a: dict) -> dict:
    """ADS-B-lähettimen ilmoittama tarkkuus (readsb, dump1090-fa, adsb.fi). Tyhjä, jos tieto ei ole koneelta itseltään."""
    ty, ver, mlat = str(a.get("type") or ""), a.get("version"), a.get("mlat")
    if (ty and not ty.startswith(("adsb", "adsr"))) or (isinstance(mlat, list) and "lat" in mlat):
        return {}                                        # MLAT, TIS-B: paikan laski joku muu
    nacp, nic = a.get("nac_p"), a.get("nic")
    if not isinstance(ver, int) or ver < 2 or not isinstance(nacp, int) or not 0 <= nacp <= 11:
        return {}                                        # vanha lähetin ei ilmoita tarkkuutta samalla tavalla
    return {"nacp": nacp, "nic": nic if isinstance(nic, int) and 0 <= nic <= 11 else None}


class GpsWatch:
    def __init__(self, mon, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.events: deque[dict] = deque(maxlen=MAX_EVENTS)          # uusin ensin
        self.air: dict[str, dict] = {}
        self.sea: dict[int, dict] = {}
        self.places: dict[str, tuple] = {}                           # kone → (aika, lat, lon) viesteistä
        self.msgs = 0
        self.hist: deque[tuple] = deque(maxlen=360)                  # oma GPS: (aika, taso dB, sijainti on, liikkuu)
        self.alerted = 0.0
        if demo:
            self._demo()

    @property
    def cfg(self) -> dict:
        return self.mon.cfg["gpswatch"]

    # ---------------- havainnot ----------------
    def event(self, src: str, kind: str, key: str, who: str, t: float, **more) -> dict:
        """Uusi havainto tai sama kuin äsken (kertojen määrä kasvaa)."""
        for e in self.events:
            if e["key"] == key and e["kind"] == kind and abs(t - e["t"]) < SAME:
                e["n"] += 1
                e["t"] = max(t, e["t"])
                e.update({k: v for k, v in more.items() if v not in (None, "")})
                self.mon.dirty = True
                return e
        e = {"src": src, "kind": kind, "key": key, "who": who, "t": t, "first": t, "n": 1, **more}
        self.events.appendleft(e)
        self.mon.dirty = True
        return e

    def aircraft(self, a: dict, now: float) -> str:
        """Koneen ilmoittama tarkkuus. Palauttaa "worse" (heikkeni seurannan aikana), "poor" (heikko alusta asti) tai ""."""
        nacp = a.get("nacp")
        if nacp is None or a.get("ground"):
            return ""
        s = self.air.setdefault(a["hex"], {"good": 0, "poor": 0, "since": None, "worse": False, "ts": 0.0, "was": False, "hour": 0.0})
        if a["ts"] <= s["ts"]:
            return "worse" if s["worse"] else "poor" if s["poor"] >= 2 else ""
        gap = a["ts"] - s["ts"]
        s["ts"] = a["ts"]
        if gap > 1800:                                   # eri lento tai toinen alue: aloitetaan alusta
            s.update(good=0, poor=0, since=None, worse=False, was=False)
        if nacp >= GOOD_NACP and (a.get("nic") is None or a["nic"] >= GOOD_NIC):
            s["good"] += 1
            s["was"] = s["was"] or s["good"] >= 2
            s.update(poor=0, since=None, worse=False)
            return ""
        s["good"] = 0
        s["poor"] += 1
        s["since"] = s["since"] or a["ts"]
        if s["poor"] >= 2 and a["ts"] - s["since"] >= 20:          # yksittäinen vajaa viesti ei riitä
            s["hour"] = a["ts"]
            if s["was"] and not s["worse"]:
                s["worse"] = True
                self.event("air", "weak", a["hex"].upper(), a.get("call") or a.get("reg") or a["hex"].upper(), s["since"],
                           lat=a["lat"], lon=a["lon"], nacp=nacp)
            return "worse" if s["worse"] else "poor"
        return ""

    def ship(self, s: dict, now: float):
        """Laivan paikannuksen tila ja mahdottomat siirtymät. sec = AIS-viestin sekuntikenttä: 62 ja 63 = paikannus ei toimi."""
        mmsi, t = s.get("mmsi"), s.get("ts") or now
        if not mmsi or not 100000000 <= mmsi <= 799999999 or s.get("lat") is None:
            return
        o = self.sea.setdefault(mmsi, {"ts": 0.0, "bad": 0, "ok": False, "lost": False, "lat": None, "lon": None, "jumps": []})
        if t <= o["ts"]:
            return
        who, more = s.get("name") or str(mmsi), {"lat": s["lat"], "lon": s["lon"]}
        if s.get("sec") in (62, 63):
            o["bad"] += 1
            if o["bad"] >= 2 and o["ok"] and not o["lost"]:
                o["lost"] = True
                self.event("sea", "lost", str(mmsi), who, t, **more)
        elif s.get("sec") is not None and s["sec"] < 60:
            o.update(bad=0, ok=True, lost=False)
        if o["lat"] is not None and 0 < t - o["ts"] <= 900:
            d = km_brg((o["lat"], o["lon"]), (s["lat"], s["lon"]))[0]
            if d > 5 and d / (t - o["ts"]) * 3600 > 150:
                o["jumps"] = [x for x in o["jumps"] if t - x < HOUR] + [t]
                if len(o["jumps"]) > 4:                  # kaksi laivaa samalla tunnuksella: paikka vuorottelee koko ajan
                    self.events = deque((e for e in self.events if not (e["key"] == str(mmsi) and e["kind"] == "jump")), maxlen=MAX_EVENTS)
                else:
                    self.event("sea", "jump", str(mmsi), who, t, jump=round(d), **more)
        o.update(ts=t, lat=s["lat"], lon=s["lon"])

    def message(self, m: dict):
        """ACARS- tai VDL2-viesti koneelta."""
        if m.get("up") or not m.get("text"):
            return
        self.msgs += 1
        key = m.get("hex") or m.get("reg")
        if not key:
            return
        who, f = m.get("flight") or m.get("reg") or key, fault(m["text"])
        if f:
            e = self.event("msg", "fault", key, who, m["t"], reg=m.get("reg") or "", far=m.get("kind") == "HFDL")
            if f not in e.setdefault("texts", []) and len(e["texts"]) < 4:          # sama häiriö tuottaa usein monta ilmoitusta
                e["texts"].append(f)
        elif (off := clock_off(m["text"], m["t"])) is not None:
            self.event("msg", "clock", key, who, m["t"], off=round(off), reg=m.get("reg") or "", far=m.get("kind") == "HFDL")

    def place(self, key: str, lat: float, lon: float, t: float):
        """Koneen paikka viestistä: vikailmoituksessa itsessään ei ole paikkaa."""
        self.places.pop(key, None)
        self.places[key] = (t, lat, lon)
        while len(self.places) > 400:
            self.places.pop(next(iter(self.places)))
        for e in self.events:
            if e["src"] == "msg" and e["key"] == key and e.get("lat") is None and abs(e["t"] - t) < 1200:
                e.update(lat=lat, lon=lon)

    def _locate(self, e: dict):
        a = self.mon.adsb.planes.get(e["key"].lower())
        p = (a["ts"], a["lat"], a["lon"]) if a else None
        if p is None:
            d = self.mon.acars.links.air.get(e["key"]) or {}
            p = (d["pt"], d["lat"], d["lon"]) if d.get("pt") and d.get("lat") is not None else self.places.get(e["key"])
        if p and abs(p[0] - e["t"]) < 1200:
            e.update(lat=p[1], lon=p[2])

    def own(self, now: float):
        """Oma GPS kymmenen sekunnin välein: sijainti katosi tai kaikkien satelliittien signaali heikkeni yhtä aikaa."""
        g = self.mon.gps
        f = g.fix
        if not g.cfg.get("enabled") or not f.last_line or now - f.last_line > 15:
            self.hist.clear()                            # vastaanotin irti: ei päätellä mitään
            return
        ok, lvl, moving = f.valid(now), f.level(), (f.speed or 0) > 5
        past = [h for h in self.hist if now - h[0] <= HOUR]
        before = [h for h in past if now - h[0] >= 60]
        last = [h for h in past if now - h[0] < 60] + [(now, lvl, ok, moving)]
        self.hist.append((now, lvl, ok, moving))
        if len(before) < 30 or len(last) < 4 or any(h[3] for h in (*before[-30:], *last)):          # liikkeessä tunneli tai katos riittää syyksi
            return
        if sum(1 for h in before[-30:] if h[2]) >= 27 and not any(h[2] for h in last):
            self.event("own", "lost", "own", "", now, lat=f.lat, lon=f.lon)
        lv, now_l = [h[1] for h in before if h[1]], [h[1] for h in last if h[1]]
        if len(lv) >= 30 and len(now_l) >= 4 and (drop := statistics.median(lv) - statistics.median(now_l)) >= 8:
            self.event("own", "weak", "own", "", now, drop=round(drop), lat=f.lat, lon=f.lon)

    # ---------------- kooste ----------------
    def prune(self, now: float):
        while self.events and now - min(e["t"] for e in self.events) > KEEP:
            self.events.remove(min(self.events, key=lambda e: e["t"]))
        self.air = {k: v for k, v in self.air.items() if now - v["ts"] < 2 * HOUR}
        self.sea = {k: v for k, v in self.sea.items() if now - v["ts"] < 2 * HOUR}

    def summary(self, now: float | None = None) -> dict:
        now = now or time.time()
        air = [v for v in self.air.values() if now - v["ts"] <= HOUR]
        poor = sum(1 for v in air if v["hour"] and now - v["hour"] <= HOUR)
        pct = round(100 * max(0, poor - 1) / len(air), 1) if len(air) >= MIN_AIR else None
        sea = [v for v in self.sea.values() if now - v["ts"] <= HOUR]
        # kello voi olla väärässä vuosia ilman häiriötä, ja HFDL-kone voi olla toisella puolella maapalloa: ne vain näytetään
        hits = {e["key"] for e in self.events if now - e["t"] <= HOUR and e["kind"] != "clock" and not e.get("far")}
        own = self.mon.gps
        lvl = own.fix.level() if own.cfg.get("enabled") else None
        src = {"air": len(air), "poor": poor, "pct": pct, "sea": len(sea), "lost": sum(1 for v in sea if v["lost"]), "msgs": self.msgs,
               "faults": len({e["key"] for e in self.events if e["src"] == "msg" and e["kind"] != "clock"}),
               "own": bool(own.cfg.get("enabled")), "own_ok": own.fix.valid(now) if own.cfg.get("enabled") else None, "own_db": round(lvl) if lvl else None}
        if len(hits) >= 3 or (pct or 0) > RED:
            level = "many"
        elif hits or (pct or 0) >= YELLOW:
            level = "some"
        else:
            level = "ok" if air or sea or self.msgs or src["own"] else "none"
        return {**src, "level": level, "hits": len(hits), "n": len(self.events)}

    def view(self) -> dict:
        home, out = self.mon._home_latlon(), []
        for e in self.events:
            if e["src"] == "msg" and e.get("lat") is None:
                self._locate(e)
            r = {k: v for k, v in e.items() if k != "key"}
            if e.get("lat") is not None and home and e["src"] != "own":
                km, brg = km_brg(home, (e["lat"], e["lon"]))
                r.update(km=round(km, 1), brg=round(brg) % 360)
            out.append(r)
        return {"ok": True, **self.summary(), "events": sorted(out, key=lambda e: -e["t"])}

    def _alert(self, s: dict):
        title = tr("Merkkejä GPS-häiriöstä lähialueella")
        body = tr("{n} havaintoa tunnin sisällä. Katso Valvonta → GPS-häiriöt.", n=s["hits"])
        w = self.mon.watcher
        w.seq += 1
        w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": "gps", "service_title": tr("GPS-häiriöt"),
                             "title": title, "body": body, "level": "bad", "call": "", "tg": None, "via": ""})
        log.warning("%s: %s", title, body)
        self.mon.touch()

    async def run(self):
        while True:
            await asyncio.sleep(10)
            try:
                now = time.time()
                self.own(now)
                self.prune(now)
                if self.cfg.get("alert") and now - self.alerted > ALERT_HOLD:
                    s = self.summary(now)
                    if s["level"] == "many":
                        self.alerted = now
                        self._alert(s)
            except Exception as e:  # noqa: BLE001 – seuranta ei saa pysähtyä yhteen outoon havaintoon
                log.warning("GPS-seuranta: %s", e)

    def _demo(self):
        """Esittelytila: keksittyjä havaintoja."""
        now = time.time()
        for i in range(14):
            self.air[f"demo{i}"] = {"good": 5, "poor": 0, "since": None, "worse": False, "ts": now + KEEP, "was": True, "hour": now if i < 2 else 0.0}
        self.msgs = 214
        self.event("msg", "fault", "DEMO02", "FIN85R", now - 2500, texts=["GPS 1 FAULT"], lat=60.9, lon=25.9)
        self.event("air", "weak", "DEMO01", "NOZ5RT", now - 900, nacp=4, lat=59.9, lon=27.1)
