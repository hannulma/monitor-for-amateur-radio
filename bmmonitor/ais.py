"""Laivat (AIS) APRS-kartalle.

Lähteet:
- Fintraffic Digitraffic (meri.digitraffic.fi): Suomi ja Itämeri, ei avainta. Sijainnit pisteen ympäriltä
  (/api/ais/v1/locations?latitude=&longitude=&radius= km) minuutin välein ja alusten tiedot (/api/ais/v1/vessels)
  kuuden tunnin välein. Pyynnöissä Digitraffic-User-otsake (ilman sitä rajoitetaan, HTTP 429).
  Lisenssi CC 4.0 BY: "Lähde: Fintraffic / digitraffic.fi, lisenssi CC 4.0 BY".
- aisstream.io: koko maailma, käyttäjän oma ilmainen API-avain (salasanavarastossa). WebSocket-virta,
  tilausviesti 3 s sisällä yhteyden avaamisesta. Avain vain ohjelman taustaosassa, ei koskaan selaimessa.

Laivoja vain näytetään kartalla; mitään ei lähetetä eteenpäin. Kotisijainti pyöristetään pyynnöissä 0,1 asteeseen.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import random
import time

from . import __version__, secret_store
from .i18n import tr
from .ranges import heard
from .rxwatch import hit

log = logging.getLogger("bmmonitor.ais")

DIGITRAFFIC = "https://meri.digitraffic.fi/api/ais/v1"
MERI = "https://meri.digitraffic.fi/api"
PORT_INTERVAL = 15 * 60    # s: satamakäynnit (port-call/v2/visits)
ICE_INTERVAL = 10 * 60     # s: talvimerenkulku (winter-navigation/v2: jäänmurtajat ja avustusreitit)
ASSIST = ("LED", "TOW", "ESC", "ASSIST")   # avustustoiminnot (johtaa, hinaa, saattaa)
AISSTREAM = "wss://stream.aisstream.io/v0/stream"
SOURCES = ("digitraffic", "aisstream", "none")   # none = vain oma vastaanotin (radio)
RADII = (50, 100, 200, 450)
GROUPS = ("cargo", "tanker", "passenger", "special", "fishing", "pleasure", "other")
DEFAULT_TYPES = ["cargo", "tanker", "passenger", "special", "fishing"]
LOC_INTERVAL = 60          # s: Digitraffic-sijaintien haku
META_INTERVAL = 6 * 3600   # s: Digitraffic-alustietojen haku
TRAIL_MAX = 6 * 3600                 # jäljen enimmäispituus (s)
TRAIL_POINTS = 720
MAX_AGE = 3600             # s: tätä vanhempi sijainti ei näy
DEFAULT_AIS = {
    "enabled": False,       # laivataso päällä (kartan tasovalinta)
    "source": "digitraffic",
    "km": 100,
    "types": list(DEFAULT_TYPES),
    "hide_moored": False,   # piilota laiturissa (navStat 5) ja ankkurissa (1) olevat
    "atons": True,          # oman vastaanottimen kuulemat turvalaitteet kartalla
    "own_only": False,      # kartalla vain omalla vastaanottimella kuullut laivat
    # "key": aisstream.io-avain salasanavarastossa (aisstream-api-key)
}


RF_KEEP = 6 * 3600         # s: turvalaitteet ja muut viestit näkyvät tämän ajan viimeisestä kuulemisesta
OTHER_MAX = 200            # muiden viestien rivejä enintään
OTHER_ORDER = ("met", "shipwx", "area", "signal", "berth", "clearance", "fairway", "tide", "route", "cargo", "persons", "shipinfo", "vts",
               "inland", "atonmon", "binary", "base", "dgnss", "channel", "assign", "query", "time_q", "time_a", "ack", "slots")
TEXT_REPEAT = 30 * 60      # s: saman lähettäjän sama teksti on toisto, ei uusi viesti


def mmsi_kind(mmsi: int) -> str:
    """Lähettäjän laji MMSI-numerosta (ITU-R M.585): rannikkoasema 00…, pelastusilma-alus 111…, hätälähetin 970/972/974, turvalaite 99…"""
    s = f"{mmsi:09d}"
    return ("coast" if s.startswith("00") else "sar" if s.startswith("111") else "sart" if s[:3] in ("970", "972", "974")
            else "aton" if s.startswith("99") else "ship")


def aton_bad(a: dict) -> bool:
    """Turvalaite ilmoittaa viasta tai siitä, että se on pois paikaltaan."""
    return bool(a.get("off") or a.get("alarm") or a.get("light") == 3 or a.get("racon") == 3)


def ship_group(t) -> str:
    """AIS-alustyyppi (0–99) → ryhmä."""
    try:
        t = int(t or 0)
    except (TypeError, ValueError):
        return "other"
    if 70 <= t <= 79:
        return "cargo"
    if 80 <= t <= 89:
        return "tanker"
    if 60 <= t <= 69 or 40 <= t <= 49:     # matkustaja-alukset ja nopeat alukset (pikalautat)
        return "passenger"
    if t == 30:
        return "fishing"
    if t in (36, 37):
        return "pleasure"
    if t in (31, 32, 33, 34, 35) or 50 <= t <= 59:   # hinaajat, luotsit, SAR, viranomaiset, jäänmurtajat ym.
        return "special"
    return "other"


def _group(s: dict) -> str:
    """Pelastusilma-alukset ja hätälähettimet tunnistetaan numerosta, muut alustyypistä."""
    k = mmsi_kind(s.get("mmsi") or 0)
    return k if k in ("sar", "sart") else ship_group(s.get("type"))


def normalize_ais(new: dict, old: dict) -> dict:
    out = {**DEFAULT_AIS, **(old or {})}
    out.pop("key", None)
    if "enabled" in new:
        out["enabled"] = bool(new["enabled"])
    if "hide_moored" in new:
        out["hide_moored"] = bool(new["hide_moored"])
    for k in ("atons", "own_only"):
        if k in new:
            out[k] = bool(new[k])
    if "source" in new:
        if new["source"] not in SOURCES:
            raise ValueError(tr("Virheellinen valinta"))
        out["source"] = new["source"]
    if "km" in new:
        try:
            km = int(new["km"])
        except (TypeError, ValueError):
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["km"])) from None
        if km not in RADII:
            raise ValueError(tr("Sallitut arvot: {v}", v=", ".join(map(str, RADII))))
        out["km"] = km
    if "types" in new:
        t = new["types"] or []
        if not isinstance(t, list) or any(x not in GROUPS for x in t):
            raise ValueError(tr("Virheellinen valinta"))
        out["types"] = [g for g in GROUPS if g in t]
    return out


def _iso(v) -> float | None:
    if not v:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _dist_km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


def _num(v, scale=1.0, bad=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if bad is not None and v >= bad:
        return None
    return round(v * scale, 2)


class AisFeed:
    """Laivojen sijainnit valitulta säteeltä kotisijainnista."""

    def __init__(self, mon, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.ships: dict[int, dict] = {}
        self.trails: dict[int, list[tuple[float, float, float]]] = {}      # MMSI → [(ts, lat, lon)] jälkeä varten
        self.meta: dict[int, dict] = {}
        self.meta_time = 0.0
        self.state = {"ok": None, "error": None, "updated": None}
        self._wake = asyncio.Event()
        # oma vastaanotin (Direwolf MODEM AIS tai muu NMEA): erillään verkkolähteestä, yhdistetään listassa
        self.rf_ships: dict[int, dict] = {}
        self.rf_texts: list[dict] = []           # turvallisuusviestit (tyypit 12 ja 14), uusin ensin
        self.rf = {"msgs": 0, "last": None, "radio": "", "kinds": {}, "kinds_at": {}}      # kinds: pos, sar, static, text, base, aton, other
        self.rf_atons: dict[int, dict] = {}      # MMSI → turvalaite (viesti 21)
        self.rf_other: dict[tuple, dict] = {}    # (MMSI, laji, asema) → viimeisin tieto ja kertojen määrä
        self._asm = None
        # Fintraffic-lisätiedot laivatasolle: satamakäynnit ja talvimerenkulku (ei avainta)
        self.ports: dict[str, dict] = {}         # "imo:N" / "mmsi:N" → seuraava tai nykyinen satamakäynti
        self.port_at = 0.0
        self.ice: dict[int, dict] = {}           # MMSI → jäänmurtajan tila tai avustettavana olo
        self.dirways: list[dict] = []            # avustusreitit (GeoJSON-viivat)
        self.ice_at = 0.0
        self.key, moved = secret_store.load_field(self.cfg, "key", "aisstream-api-key")
        if moved:
            mon.save_config()

    @property
    def cfg(self) -> dict:
        return self.mon.cfg["ais"]

    def home(self):
        car = self.mon.car_center("ships") if hasattr(self.mon, "car_center") else None
        if car:
            return car              # autonäkymä: haetaan auton ympäriltä
        loc = self.mon.cfg["services"]["location"]
        return (loc["lat"], loc["lon"]) if loc.get("lat") is not None else None

    def wanted(self) -> bool:
        """Haku päällä: kartan taso päällä tai autonäkymä pyytää tätä tasoa."""
        return bool(self.cfg.get("enabled")) or bool(hasattr(self.mon, "car_center") and self.mon.car_center("ships"))

    def set_key(self, key: str):
        self.key = (key or "").strip()
        secret_store.save_field(self.cfg, "key", "aisstream-api-key", self.key)
        self.reconfigure()

    def reconfigure(self):
        self.ships.clear()
        self.state = {"ok": None, "error": None, "updated": None}
        self._wake.set()

    def _ua(self) -> str:
        return f"MonitorForAmateurRadio/{__version__}"

    # ---------------- Digitraffic ----------------
    @staticmethod
    def parse_locations(data: dict) -> list[dict]:
        out = []
        for f in (data or {}).get("features") or []:
            p = f.get("properties") or {}
            g = (f.get("geometry") or {}).get("coordinates") or []
            mmsi = p.get("mmsi") or f.get("mmsi")
            if not mmsi or len(g) < 2:
                continue
            ts = p.get("timestampExternal") or p.get("timestamp")
            out.append({"mmsi": int(mmsi), "lat": float(g[1]), "lon": float(g[0]),
                        "sog": _num(p.get("sog"), bad=102.3), "cog": _num(p.get("cog"), bad=360),
                        "heading": _num(p.get("heading"), bad=360), "nav": p.get("navStat"),
                        "sec": p["timestamp"] if isinstance(p.get("timestamp"), int) and 0 <= p["timestamp"] < 64 else None,
                        "ts": (ts / 1000.0) if ts and ts > 1e11 else ts})
        return out

    @staticmethod
    def parse_vessel(v: dict) -> dict:
        a, b = v.get("referencePointA") or 0, v.get("referencePointB") or 0
        c, d = v.get("referencePointC") or 0, v.get("referencePointD") or 0
        return {"name": (v.get("name") or "").strip(), "call": (v.get("callSign") or "").strip(),
                "type": v.get("shipType"), "dest": (v.get("destination") or "").strip(),
                "draught": round(v["draught"] / 10.0, 1) if v.get("draught") else None,
                "length": (a + b) or None, "width": (c + d) or None, "imo": v.get("imo") or None}

    async def _get(self, sess, path: str, params: dict | None = None):
        h = {"Digitraffic-User": self._ua(), "Accept-Encoding": "gzip", "Accept": "application/json"}
        async with sess.get(DIGITRAFFIC + path, params=params, headers=h) as r:
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}")
            return await r.json(content_type=None)

    async def _digitraffic_once(self, home):
        from .messaging import http_session
        lat, lon = round(home[0], 1), round(home[1], 1)
        async with http_session(60) as sess:
            if time.time() - self.meta_time > META_INTERVAL:
                vessels = await self._get(sess, "/vessels")
                self.meta = {int(v["mmsi"]): self.parse_vessel(v) for v in vessels or [] if v.get("mmsi")}
                self.meta_time = time.time()
            data = await self._get(sess, "/locations", {"latitude": lat, "longitude": lon, "radius": self.cfg["km"]})
        now = time.time()
        fresh = {}
        for s in self.parse_locations(data):
            if s["ts"] and now - s["ts"] > MAX_AGE:
                continue
            fresh[s["mmsi"]] = {**self.meta.get(s["mmsi"], {}), **s}
            self._trail_add(fresh[s["mmsi"]])
            if (w := getattr(self.mon, "gpswatch", None)):
                w.ship(fresh[s["mmsi"]], now)
        self.ships = fresh
        self.state = {"ok": True, "error": None, "updated": now}
        self.mon.dirty = True

    # ---------------- Fintraffic: satamakäynnit ja talvimerenkulku ----------------
    @staticmethod
    def parse_visits(visits: list, now: float | None = None) -> dict[str, dict]:
        """Satamakäynnit (port-call/v2/visits) → laivakohtainen nykyinen (satamassa) tai seuraava (odotetaan) käynti."""
        now = now or time.time()
        best: dict[str, tuple] = {}
        for v in visits or []:
            if not isinstance(v, dict):
                continue
            st = v.get("status") or ""
            ata, atd, eta, etd = (_iso(v.get(k)) for k in ("ata", "atd", "eta", "etd"))
            if st == "Arrived" and not atd and ata and now - ata < 14 * 86400 and not (etd and etd < now - 86400):
                rank = (0, -ata)
            elif st == "Expected to Arrive" and eta and now - 6 * 3600 < eta < now + 14 * 86400:
                rank = (1, eta)
            else:
                continue
            item = {"status": "in" if rank[0] == 0 else "exp", "port": (v.get("portName") or v.get("portOfCall") or "").strip(),
                    "locode": v.get("portOfCall") or "",
                    "berth": "" if (v.get("berthName") or "").strip().lower() in ("ei tiedossa", "unknown") else (v.get("berthName") or "").strip(),
                    "eta": eta, "etd": etd, "ata": ata, "next": (v.get("nextPortName") or v.get("nextPortOfCall") or "").strip()}
            keys = []
            vid = str(v.get("vesselId") or "")
            if vid.isdigit() and len(vid) == 7:
                keys.append("imo:" + vid)
            if v.get("mmsi"):
                keys.append(f"mmsi:{int(v['mmsi'])}")
            for k in keys:
                if k not in best or rank < best[k][0]:
                    best[k] = (rank, item)
        return {k: it for k, (_, it) in best.items()}

    @staticmethod
    def parse_ice(data: dict) -> dict[int, dict]:
        """Talvimerenkulun alukset (winter-navigation/v2/vessels) → MMSI → tila.
        Jäänmurtaja: {"icebreaker": True, "act": nykyinen toiminto, "assist": avustettava}; avustettava: {"by": murtaja}."""
        out: dict[int, dict] = {}
        for v in (data or {}).get("vessels") or []:
            acts = [a for a in v.get("activities") or [] if isinstance(a, dict)]
            cur = [a for a in acts if not a.get("endTime")]
            cur.sort(key=lambda a: a.get("startTime") or "", reverse=True)
            a = cur[0] if cur else None
            mmsi = v.get("mmsi")
            ib = "icebreaker" in str(v.get("type") or "").lower()
            if ib and mmsi:
                out[int(mmsi)] = {**out.get(int(mmsi), {}), "icebreaker": True, "act": (a or {}).get("type") or "",
                                  "assist": ((a or {}).get("assistedVessel") or {}).get("name") or "",
                                  "comment": ((a or {}).get("publicComment") or "")[:120]}
            if a and str(a.get("type") or "").upper() in ASSIST:
                av = a.get("assistedVessel") or {}
                if av.get("mmsi") and ib:
                    out[int(av["mmsi"])] = {**out.get(int(av["mmsi"]), {}), "by": v.get("name") or ""}
        return out

    async def _extras(self):
        """Satamakäynnit 15 min ja talvimerenkulku 10 min välein (vain kun laivataso on käytössä)."""
        if self.demo:
            return
        from .messaging import http_session
        now = time.time()
        if now - self.port_at < PORT_INTERVAL and now - self.ice_at < ICE_INTERVAL:
            return
        h = {"Digitraffic-User": self._ua(), "Accept-Encoding": "gzip"}
        async with http_session(60) as sess:
            if now - self.port_at >= PORT_INTERVAL:
                self.port_at = now
                try:
                    async with sess.get(MERI + "/port-call/v2/visits", headers=h) as r:
                        r.raise_for_status()
                        self.ports = self.parse_visits(await r.json(content_type=None))
                except Exception as e:  # noqa: BLE001
                    log.info("Satamakäynnit: %s", e)
            if now - self.ice_at >= ICE_INTERVAL:
                self.ice_at = now
                try:
                    async with sess.get(MERI + "/winter-navigation/v2/vessels", headers=h) as r:
                        r.raise_for_status()
                        self.ice = self.parse_ice(await r.json(content_type=None))
                    async with sess.get(MERI + "/winter-navigation/v2/dirways", headers=h) as r:
                        r.raise_for_status()
                        d = await r.json(content_type=None)
                        self.dirways = [f for f in (d or {}).get("features") or []
                                        if isinstance(f, dict) and (f.get("geometry") or {}).get("type") in ("LineString", "MultiLineString")][:200]
                except Exception as e:  # noqa: BLE001
                    log.info("Talvimerenkulku: %s", e)
        self.mon.dirty = True

    def extras_for(self, s: dict) -> dict:
        out = {}
        ports, ice = getattr(self, "ports", {}), getattr(self, "ice", {})
        p = (ports.get(f"imo:{s['imo']}") if s.get("imo") else None) or ports.get(f"mmsi:{s.get('mmsi')}")
        if p:
            out["port"] = p
        i = ice.get(s.get("mmsi"))
        if i:
            out["ice"] = i
        return out

    # ---------------- aisstream.io ----------------
    def bbox(self, home) -> list:
        km = self.cfg["km"]
        dlat = km / 111.0
        dlon = km / (111.0 * max(0.1, math.cos(math.radians(home[0]))))
        la, lo = round(home[0], 1), round(home[1], 1)
        return [[[la - dlat, lo - dlon], [la + dlat, lo + dlon]]]

    def handle_stream(self, msg: dict, home):
        """aisstream.io-viesti → alustaulukko. Palauttaa True, jos jotain muuttui."""
        meta = msg.get("MetaData") or {}
        mmsi = meta.get("MMSI")
        if not mmsi:
            return False
        mmsi = int(mmsi)
        kind = msg.get("MessageType")
        body = (msg.get("Message") or {}).get(kind) or {}
        s = self.ships.get(mmsi) or {"mmsi": mmsi}
        if kind in ("PositionReport", "StandardClassBPositionReport", "ExtendedClassBPositionReport"):
            lat, lon = body.get("Latitude", meta.get("latitude")), body.get("Longitude", meta.get("longitude"))
            if lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180:
                return False
            if _dist_km(home, (lat, lon)) > self.cfg["km"]:
                return False
            s.update(lat=float(lat), lon=float(lon), sog=_num(body.get("Sog"), bad=102.3), cog=_num(body.get("Cog"), bad=360),
                     heading=_num(body.get("TrueHeading"), bad=360), ts=time.time())
            self._trail_add(s)
            if "NavigationalStatus" in body:
                s["nav"] = body["NavigationalStatus"]
            if kind == "ExtendedClassBPositionReport" and body.get("Type"):
                s["type"] = body["Type"]
        elif kind in ("ShipStaticData", "StaticDataReport"):
            if kind == "StaticDataReport":       # luokka B: osat A (nimi) ja B (tyyppi, kutsu, mitat)
                body = {**(body.get("ReportA") or {}), **(body.get("ReportB") or {})}
                body.setdefault("Type", body.get("ShipType"))
            dim = body.get("Dimension") or {}
            s.update(name=(body.get("Name") or s.get("name") or "").strip(),
                     call=(body.get("CallSign") or s.get("call") or "").strip(),
                     type=body.get("Type") or s.get("type"), dest=(body.get("Destination") or s.get("dest") or "").strip(),
                     draught=body.get("MaximumStaticDraught") or s.get("draught"),
                     length=((dim.get("A") or 0) + (dim.get("B") or 0)) or s.get("length"),
                     imo=body.get("ImoNumber") or s.get("imo"))
        else:
            return False
        if not s.get("name") and meta.get("ShipName"):
            s["name"] = meta["ShipName"].strip()
        self.ships[mmsi] = s
        return True

    async def _aisstream(self, home):
        import aiohttp
        from .messaging import http_session
        async with http_session(None) as sess:
            async with sess.ws_connect(AISSTREAM, heartbeat=30, headers={"User-Agent": self._ua()}) as ws:
                await ws.send_str(json.dumps({"APIKey": self.key, "BoundingBoxes": self.bbox(home),
                                              "FilterMessageTypes": ["PositionReport", "StandardClassBPositionReport",
                                                                     "ExtendedClassBPositionReport", "ShipStaticData",
                                                                     "StaticDataReport"]}))
                self.state = {"ok": True, "error": None, "updated": time.time()}
                self.mon.dirty = True
                last_push = 0.0
                async for m in ws:
                    if self._wake.is_set():
                        return
                    if m.type in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                        try:
                            d = json.loads(m.data)
                        except ValueError:
                            continue
                        if isinstance(d, dict) and d.get("error"):
                            raise RuntimeError(str(d["error"]))
                        if self.handle_stream(d, home) and time.time() - last_push > 5:
                            last_push = time.time()
                            self.state["updated"] = last_push
                            self.prune()
                            self.mon.dirty = True
                    elif m.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
        raise RuntimeError(tr("Yhteys suljettu"))

    # ---------------- demo ----------------
    def _demo_once(self, home):
        """Keksityt laivat kodin ympärillä (demotila ja testaus)."""
        rnd = random.Random(42)
        now = time.time()
        if not self.ships:
            names = [("FINNLADY", 70), ("VIKING GRACE", 60), ("BALTIC TANKER", 80), ("LUOTSI 7", 50), ("URHO", 52),
                     ("KALAPOIKA", 30), ("NEITI SININEN", 37), ("MEGASTAR", 60), ("POLARIS", 71), ("SVEA", 36)]
            for i, (n, t) in enumerate(names):
                ang, dist = rnd.uniform(0, 2 * math.pi), rnd.uniform(0.15, 0.9) * min(self.cfg["km"], 120)
                lat = home[0] - abs(math.cos(ang)) * dist / 111.0 * 0.6
                lon = home[1] + math.sin(ang) * dist / (111.0 * math.cos(math.radians(home[0])))
                self.ships[230000000 + i] = {"mmsi": 230000000 + i, "lat": lat, "lon": lon, "name": n, "type": t,
                                             "call": f"OJ{i:03d}", "sog": rnd.choice([0, 0, 8.5, 12.1, 17.3, 21.0]),
                                             "cog": rnd.uniform(0, 359), "heading": None, "nav": 0,
                                             "dest": rnd.choice(["FIHEL", "SESTO", "EETLL", "DEHAM"]),
                                             "draught": round(rnd.uniform(2, 11), 1), "length": rnd.choice([12, 40, 120, 190, 212])}
                if self.ships[230000000 + i]["sog"] == 0:
                    self.ships[230000000 + i]["nav"] = 5
        if not self.ports:
            ids = sorted(self.ships)
            self.ports = {f"mmsi:{ids[0]}": {"status": "exp", "port": "Helsinki", "locode": "FIHEL", "berth": "Länsisatama",
                                             "eta": now + 5400, "etd": now + 5400 + 3 * 3600, "ata": None, "next": "Tallinn"},
                          f"mmsi:{ids[1]}": {"status": "in", "port": "Turku", "locode": "FITKU", "berth": "", "eta": None,
                                             "etd": now + 7200, "ata": now - 3600, "next": "Stockholm"}}
            self.ice = {ids[4]: {"icebreaker": True, "act": "LED", "assist": "BALTIC TANKER", "comment": ""},
                        ids[2]: {"by": "URHO"}}
        for s in self.ships.values():
            if s.get("sog"):
                d = s["sog"] * 1.852 / 3600 * LOC_INTERVAL
                s["lat"] += math.cos(math.radians(s["cog"])) * d / 111.0
                s["lon"] += math.sin(math.radians(s["cog"])) * d / (111.0 * math.cos(math.radians(s["lat"])))
            s["ts"] = now
            self._trail_add(s)
        self.state = {"ok": True, "error": None, "updated": now}
        self.mon.dirty = True

    def _trail_add(self, s: dict):
        if s.get("lat") is None or s.get("lon") is None:
            return
        ts = s.get("ts") or time.time()
        tr = self.trails.setdefault(s["mmsi"], [])
        if tr and (tr[-1][1], tr[-1][2]) == (s["lat"], s["lon"]):
            return                                   # paikallaan: ei uutta pistettä
        tr.append((ts, s["lat"], s["lon"]))
        cut = time.time() - TRAIL_MAX
        while tr and tr[0][0] < cut:
            tr.pop(0)
        del tr[:-TRAIL_POINTS]

    def trail_for(self, mmsi: int, minutes: int) -> list[list[float]]:
        cut = time.time() - minutes * 60
        return [[la, lo] for t, la, lo in self.trails.get(mmsi, []) if t >= cut]

    def feed_nmea(self, sentence: str, radio: str = "", now: float | None = None) -> bool:
        """Omalta vastaanottimelta tullut !AIVDM-lause. Palauttaa True, jos jokin muuttui."""
        from .aisdec import Assembler
        if self._asm is None:
            self._asm = Assembler()
        now = now or time.time()
        m = self._asm.feed(sentence, now)
        if not m:
            return False
        kinds = self.rf["kinds"]
        kinds[m["kind"]] = kinds.get(m["kind"], 0) + 1
        hit(self.mon, "ais", m["kind"] in ("base", "aton"))          # tukiasemat ja turvalaitteet lähettävät yhtä usein yötä päivää
        self.rf["kinds_at"][m["kind"]] = now         # milloin lajia on viimeksi kuultu: hiljentynyt lähetin näkyy heti
        self.rf.update(msgs=self.rf["msgs"] + 1, last=now, radio=radio or self.rf["radio"])
        self.mon.dirty = True
        mmsi = m["mmsi"]
        if mmsi in self.rf_ships:
            self.rf_ships[mmsi]["seen"] = now        # viimeisin viesti lajista riippumatta (myös teksti ja muut)
        if m["kind"] == "text":
            self._text(m, now)
            return True
        if m["kind"] == "aton":
            self._aton(m, now)
            return True
        if m["kind"] in ("base", "other"):
            for x in (m, *m.pop("more", ())):
                self._other({**x, "mmsi": mmsi}, now)
            return True
        s = self.rf_ships.get(mmsi) or {"mmsi": mmsi}
        s["seen"] = now
        if m["kind"] in ("pos", "sar"):
            if m.get("lat") is None:
                return False
            s.update({k: m[k] for k in ("lat", "lon", "sog", "cog", "heading", "nav", "alt") if k in m and m[k] is not None})
            s["ts"] = now
            s["sec"] = m.get("sec")
            self._trail_add(s)
            if m["kind"] == "pos":
                heard(self.mon, "ais", str(mmsi), m["lat"], m["lon"], now)
                if (w := getattr(self.mon, "gpswatch", None)):
                    w.ship(s, now)
        if m.get("name"):
            s["name"] = m["name"]
        for k in ("call", "dest", "draught", "length", "imo"):
            if m.get(k):
                s[k] = m[k]
        if m.get("ship_type"):
            s["type"] = m["ship_type"]
        s["rf"] = True
        self.rf_ships[mmsi] = s
        self.mon.dirty = True
        return True

    def _name(self, mmsi) -> str:
        return next((n for d in (self.rf_ships, self.ships, self.meta, self.rf_atons) if (n := (d.get(mmsi) or {}).get("name"))), "") if mmsi else ""

    def _aton(self, m: dict, now: float):
        old = self.rf_atons.get(m["mmsi"]) or {}
        new = {k: m[k] for k in ("mmsi", "name", "aid", "lat", "lon", "virtual", "off", "racon", "light", "alarm")}
        if new["lat"] is None:                       # sijainti puuttuu: edellinen jää voimaan
            new.update(lat=old.get("lat"), lon=old.get("lon"))
        self.rf_atons[m["mmsi"]] = {**new, "name": new["name"] or old.get("name", ""), "time": now, "n": old.get("n", 0) + 1}

    def _other(self, m: dict, now: float):
        """Muu viesti: yksi rivi lähettäjää ja lajia kohti; ympäristöviestin tiedot täydentävät toisiaan."""
        key = (m["mmsi"], m["what"], m.get("site"), m.get("station") if m["what"] in ("signal", "berth") else None, m.get("dac"), m.get("fi"))
        old = self.rf_other.get(key)
        data = {k: v for k, v in m.items() if k not in ("type", "kind", "mmsi", "what", "dest_mmsi", "lat", "lon", "site") and v not in (None, "")}
        if old and "site" in m:
            data = {**old["data"], **data}
        self.rf_other[key] = {"mmsi": m["mmsi"], "what": m["what"], "to": m.get("dest_mmsi"), "time": now, "n": (old or {}).get("n", 0) + 1, "data": data,
                              **{k: m[k] if m.get(k) is not None else (old or {}).get(k) for k in ("lat", "lon")}}
        if len(self.rf_other) > OTHER_MAX:
            del self.rf_other[min(self.rf_other, key=lambda k: self.rf_other[k]["time"])]

    def aton_list(self) -> list[dict]:
        return [{**a, "bad": aton_bad(a)} for a in self.rf_atons.values()]

    def other_list(self) -> list[dict]:
        rank = {w: i for i, w in enumerate(OTHER_ORDER)}
        rows = sorted(self.rf_other.values(), key=lambda x: (rank.get(x["what"], len(rank)), x["mmsi"], str(x["data"].get("station") or "")))
        return [{**x, "name": self._name(x["mmsi"]), "to_name": self._name(x["to"]), "kind": mmsi_kind(x["mmsi"])} for x in rows]

    def _text(self, m: dict, now: float):
        """Tekstiviesti uusimmaksi. Sama teksti samalta lähettäjältä (molemmat kanavat, toistot) pysyy yhtenä rivinä."""
        key = (m["mmsi"], m.get("dest_mmsi"), m["text"])
        old = next((x for x in self.rf_texts if (x["mmsi"], x["to"], x["text"]) == key and now - x["time"] < TEXT_REPEAT), None)
        if old:
            self.rf_texts.remove(old)
        self.rf_texts.insert(0, {"time": now, "mmsi": key[0], "to": key[1], "text": key[2], "n": old["n"] + 1 if old else 1, "kind": mmsi_kind(key[0])})
        del self.rf_texts[50:]

    def prune(self):
        now = time.time()
        for k in [k for k, s in self.rf_ships.items() if now - (s.get("seen") or 0) > MAX_AGE]:
            del self.rf_ships[k]
        self.rf_atons = {k: a for k, a in self.rf_atons.items() if now - a["time"] < RF_KEEP}
        self.rf_other = {k: x for k, x in self.rf_other.items() if now - x["time"] < RF_KEEP}
        self.trails = {k: v for k, v in self.trails.items() if v and now - v[-1][0] < TRAIL_MAX}
        for k in [k for k, s in self.ships.items() if now - (s.get("ts") or 0) > MAX_AGE]:
            del self.ships[k]

    async def run(self):
        while True:
            self._wake.clear()
            if self.rf_ships or self.rf_atons or self.rf_other:
                self.prune()
            home = self.home()
            wait = LOC_INTERVAL
            if self.wanted() and home:
                try:
                    if self.demo:
                        self._demo_once(home)
                    elif self.cfg.get("source") == "none":
                        self.ships.clear()
                        self.state = {"ok": True, "error": None, "updated": time.time()}
                        wait = 60
                    elif self.cfg.get("source") == "aisstream":
                        if not self.key:
                            raise ValueError(tr("Aseta aisstream.io-avain"))
                        await self._aisstream(home)
                        wait = 1 if self._wake.is_set() else 30
                    else:
                        await self._digitraffic_once(home)
                    if self.cfg.get("source") != "none":
                        await self._extras()
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001
                    from .messaging import friendly_error
                    self.state = {"ok": False, "error": friendly_error(e), "updated": self.state.get("updated")}
                    self.mon.dirty = True
                    log.info("AIS: %s", e)
                    wait = 120
            elif self.ships:
                self.ships.clear()
                self.mon.dirty = True
            try:
                await asyncio.wait_for(self._wake.wait(), wait)
            except asyncio.TimeoutError:
                pass

    def snapshot(self) -> dict:
        rf_pos = sum(1 for s in self.rf_ships.values() if s.get("lat") is not None)
        return {**self.state, "enabled": bool(self.cfg.get("enabled")), "source": self.cfg.get("source"),
                "key": bool(self.key), "count": len(self.merged()), "home": bool(self.home()),
                "rf": {**self.rf, "ships": rf_pos, "texts": len(self.rf_texts), "atons": len(self.rf_atons),
                       "aton_bad": sum(map(aton_bad, self.rf_atons.values()))},
                "rf_texts": [{**x, "name": self._name(x["mmsi"]), "to_name": self._name(x["to"])} for x in self.rf_texts]}

    def merged(self) -> dict[int, dict]:
        """Verkkolähteen ja oman vastaanottimen laivat yhdessä; tuoreempi sijainti voittaa."""
        out = {k: dict(v) for k, v in self.ships.items()}
        for k, r in self.rf_ships.items():
            if r.get("lat") is None and k not in out:
                continue
            base = out.get(k, {})
            newer = (r.get("ts") or 0) >= (base.get("ts") or 0)
            merged = {**base, **{kk: vv for kk, vv in r.items() if vv not in (None, "")}} if newer else \
                {**r, **base, "rf": True}
            out[k] = merged
        return out

    def ship_list(self, trail_min: int = 0) -> list[dict]:
        out = []
        for s in self.merged().values():
            if s.get("lat") is None:
                continue
            item = {**s, **self.extras_for(s), "group": _group(s)}
            if trail_min:
                item["trail"] = self.trail_for(s["mmsi"], trail_min)
            out.append(item)
        return out
