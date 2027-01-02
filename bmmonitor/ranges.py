"""Kuuluvuus suunnittain (0.59): kuinka kaukaa oma vastaanotin kuulee eri suunnista.

Havainnot tulevat asemista, jotka kertovat itse paikkansa: lentokoneet (ADS-B), lentokoneiden viestit (ACARS/VDL2), laivat (AIS)
ja suoraan kuullut APRS-asemat. Tulos on 12 sektoria (30°), joista näytetään pisin etäisyys ja asemien määrä.

Levylle (range.sqlite) tallennetaan vain tunti, suunta, etäisyys ja aseman tunnuksen satunnaistettu tiiviste, jotta sama
asema lasketaan kerran. Tunnuksia tai paikkoja ei tallenneta. APRS lasketaan vastaanottohistoriasta (aprs_rx.sqlite).
Havainnot kuuluvat kotisijaintiin: kun se vaihtuu, kuvio alkaa alusta, ja vanhat palaavat, jos paikka palautetaan.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import random
import secrets
import sqlite3
import time
from pathlib import Path

log = logging.getLogger("bmmonitor.ranges")

SECTORS = 12
SOURCES = ("adsb", "msg", "ais", "aprs")
PERIODS = {"24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400}
KEEP_DAYS = 60
FLUSH = 60
LIMIT_KM = {"adsb": 700, "msg": 700, "ais": 300, "aprs": 600}        # tätä kauempaa ei voi kuulua: paikka on väärä
FAST = {"adsb": 1500, "ais": 120}        # km/h: tätä nopeampi siirtymä tarkoittaa väärää paikkaa
ANT_M = 200                              # antennin korkeus horisontin laskuun: tarkoituksella suuri


def km_brg(a, b) -> tuple[float, float]:
    r = math.pi / 180
    la1, la2, d = a[0] * r, b[0] * r, (b[1] - a[1]) * r
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(d / 2) ** 2
    y, x = math.sin(d) * math.cos(la2), math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(d)
    return 12742 * math.asin(min(1.0, math.sqrt(h))), (math.degrees(math.atan2(y, x)) + 360) % 360


def sector(brg: float) -> int:
    """0 = pohjoinen (345–15°), 3 = itä …"""
    return int(((brg + 360 / SECTORS / 2) % 360) // (360 / SECTORS))


def horizon_km(alt_m: float | None) -> float:
    """Radiohorisontti lentokoneelle, 15 % varalla. Korkeus puuttuu: oletetaan matkalentokorkeus."""
    alt = 13000 if alt_m is None else max(0.0, alt_m)
    return 4.12 * (math.sqrt(alt) + math.sqrt(ANT_M)) * 1.15


class RangeStore:
    def __init__(self, mon, path: Path, demo: bool = False):
        self.mon = mon
        self.path = path
        self.demo = demo
        self.pending: dict[tuple, list] = {}
        self.last: dict[tuple, tuple] = {}
        self.rev = 0
        try:
            self.db = self._open(":memory:" if demo else str(path))
        except sqlite3.DatabaseError as e:
            log.warning("Kuuluvuustiedosto on rikki, aloitetaan uusi: %s", e)
            self.db = None
        if self.db is None:
            for ext in ("", "-wal", "-shm", "-journal"):
                Path(str(path) + ext).unlink(missing_ok=True)
            self.db = self._open(str(path))
        r = self.db.execute("SELECT v FROM meta WHERE k='salt'").fetchone()
        self.salt = r[0] if r else secrets.token_hex(16)
        if not r:
            self.db.execute("INSERT INTO meta VALUES ('salt', ?)", (self.salt,))
            self.db.commit()
        if demo:
            self._demo()

    @staticmethod
    def _open(path: str):
        db = sqlite3.connect(path, check_same_thread=False)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
            db.execute("""CREATE TABLE IF NOT EXISTS obs (home TEXT, hour INTEGER, src TEXT, sec INTEGER, k TEXT, km REAL, t REAL,
                          PRIMARY KEY (home, hour, src, sec, k)) WITHOUT ROWID""")
            db.execute("DELETE FROM obs WHERE hour < ?", (int(time.time() // 3600) - KEEP_DAYS * 24,))
            db.commit()
        except sqlite3.DatabaseError:
            db.close()
            raise
        return db

    def home(self):
        return self.mon._home_latlon()

    @staticmethod
    def home_key(home) -> str:
        return f"{home[0]:.2f},{home[1]:.2f}"            # noin kilometrin tarkkuus: pieni korjaus ei aloita alusta

    def add(self, src: str, key: str, lat, lon, t: float | None = None, alt_m: float | None = None) -> bool:
        """Oman vastaanottimen kuulema asema. ADS-B ja AIS: paikka kelpaa vasta, kun edellinen paikka tukee sitä."""
        home = self.home()
        if not home or not key or lat is None or lon is None:
            return False
        t = t or time.time()
        fast = FAST.get(src)
        if fast:
            old = self.last.get((src, key))
            if old and old[0] >= t:
                return False                              # sama havainto uudelleen
            self.last[(src, key)] = (t, lat, lon)
            if not old or t - old[0] > 900 or km_brg(old[1:], (lat, lon))[0] > fast * (t - old[0]) / 3600 + 3:
                return False
        km, brg = km_brg(home, (lat, lon))
        limit = LIMIT_KM[src] if src in ("ais", "aprs") else min(LIMIT_KM[src], horizon_km(alt_m))
        if km > limit:
            return False
        k = hashlib.blake2s(key.encode(), key=self.salt.encode()[:32], digest_size=6).hexdigest()
        p = self.pending.setdefault((self.home_key(home), int(t // 3600), src, sector(brg), k), [0.0, 0.0])
        p[0], p[1] = max(p[0], km), max(p[1], t)
        return True

    def flush(self):
        if not self.pending:
            return
        rows, self.pending = [(*k, round(v[0], 1), v[1]) for k, v in self.pending.items()], {}
        try:
            self.db.executemany("""INSERT INTO obs VALUES (?,?,?,?,?,?,?) ON CONFLICT(home, hour, src, sec, k)
                                   DO UPDATE SET km = MAX(km, excluded.km), t = MAX(t, excluded.t)""", rows)
            self.db.commit()
            self.rev += 1
        except sqlite3.Error as e:
            log.info("Kuuluvuuden tallennus ei onnistunut: %s", e)
        cut = time.time() - 1800
        self.last = {k: v for k, v in self.last.items() if v[0] > cut}

    async def run(self):
        while True:
            await asyncio.sleep(FLUSH)
            self.flush()

    # ---------------- haku ----------------
    @staticmethod
    def _sum(rows) -> dict:
        """rows: (sektori, tunnus, km) → sektorit ja eri asemien määrä."""
        secs, keys = [{"km": 0.0, "n": set()} for _ in range(SECTORS)], set()
        for sec, k, km in rows:
            secs[sec]["km"] = max(secs[sec]["km"], km)
            secs[sec]["n"].add(k)
            keys.add(k)
        return {"sectors": [{"km": round(s["km"], 1), "n": len(s["n"])} for s in secs], "n": len(keys)}

    def _stored(self, src: str, since: float, home) -> list:
        return self.db.execute("SELECT sec, k, km FROM obs WHERE home=? AND src=? AND hour>=? AND t>=?",
                               (self.home_key(home), src, int(since // 3600), since)).fetchall()

    def _aprs(self, since: float, home, radio: str) -> list:
        """Suoraan kuulluista paketeista; objektien paikka ei ole lähettäjän paikka, ja satelliitit kulkevat digin kautta."""
        from .aprsrx import radio_cond
        rx = self.mon.aprsrx
        cond, args = radio_cond(radio)
        db = rx._reader()
        try:
            rows = db.execute("SELECT DISTINCT src, lat, lon FROM packets WHERE ts >= ? AND direct = 1 AND +lat IS NOT NULL AND obj IS NULL" + cond,
                              (since, *args)).fetchall()
        finally:
            db.close()
        out = []
        for src, lat, lon in rows:
            km, brg = km_brg(home, (lat, lon))
            if km <= LIMIT_KM["aprs"] and not rx._own(src):
                out.append((sector(brg), src, km))
        return out

    def radios(self) -> list[dict]:
        rx = self.mon.cfg["aprsrx"]
        rs = [{"id": r["id"], "name": r.get("name") or r["id"]} for r in rx.get("radios") or [] if r.get("enabled")] if rx.get("enabled") else []
        return rs if len(rs) > 1 else []

    def view(self, src: str = "", period: str = "24h", radio: str = "") -> dict:
        """Säikeestä tai suoraan: valitun lähteen kuvio ja muiden lähteiden asemamäärät (src tyhjä = lähde, jolla on eniten)."""
        home = self.home()
        if not home:
            return {"ok": True, "home": False}
        since = time.time() - PERIODS.get(period, PERIODS["24h"])
        data = {s: self._stored(s, since, home) if s != "aprs" or self.demo else self._aprs(since, home, "") for s in SOURCES}
        counts = {s: len({r[1] for r in v}) for s, v in data.items()}
        if src not in SOURCES:
            src = max(SOURCES, key=lambda s: counts[s])
        rows = data[src]
        if src == "aprs" and radio and not self.demo:
            rows = self._aprs(since, home, radio)
        return {"ok": True, "home": True, "src": src, "period": period, "radio": radio if src == "aprs" else "", "counts": counts,
                "radios": self.radios(), **self._sum(rows)}

    def _demo(self):
        """Esittelytila: keksitty kuvio, ei oikeita havaintoja."""
        rnd, home, now = random.Random(5), self.home() or (60.17, 24.94), time.time()
        shape = {"adsb": (230, 255, 190, 370, 285, 250, 240, 262, 150, 236, 90, 130), "msg": (221, 243, 0, 367, 268, 236, 240, 257, 123, 238, 60, 35),
                 "ais": (0, 0, 21, 54, 62, 58, 47, 55, 39, 12, 0, 0), "aprs": (38, 44, 20, 52, 31, 27, 40, 35, 61, 48, 22, 19)}
        for src, kms in shape.items():
            for i, km in enumerate(kms):
                for n in range(rnd.randint(2, 9) if km else 0):
                    self.pending[(self.home_key(home), int(now // 3600), src, i, f"{src}{n}{i if src in ('ais', 'aprs') else ''}")] = [km * (1 if not n else rnd.uniform(.3, .95)), now]
        self.flush()

    def close(self):
        self.flush()
        try:
            self.db.close()
        except sqlite3.Error:
            pass


def heard(mon, src: str, key: str, lat, lon, t=None, alt_m=None) -> bool:
    """Vastaanottimien koodista: asema kuultiin omalla vastaanottimella."""
    r = getattr(mon, "ranges", None)
    return r.add(src, key, lat, lon, t, alt_m) if r else False
