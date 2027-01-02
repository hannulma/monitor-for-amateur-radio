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

from .i18n import tr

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
            db.execute("""CREATE TABLE IF NOT EXISTS marks (id INTEGER PRIMARY KEY, home TEXT, t REAL, src TEXT, name TEXT, prev TEXT)""")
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

    def _aprs(self, since: float, home, radio: str, until: float | None = None) -> list:
        """Suoraan kuulluista paketeista; objektien paikka ei ole lähettäjän paikka, ja satelliitit kulkevat digin kautta."""
        from .aprsrx import radio_cond
        rx = self.mon.aprsrx
        cond, args = radio_cond(radio)
        db = rx._reader()
        try:
            hour = "CAST(ts / 3600 AS INTEGER)" if until else "0"
            rows = db.execute(f"SELECT DISTINCT {hour}, src, lat, lon FROM packets WHERE ts >= ? AND ts < ? AND direct = 1 AND +lat IS NOT NULL"
                              " AND obj IS NULL" + cond, (since, until or time.time() + 60, *args)).fetchall()
        finally:
            db.close()
        out = []
        for h, src, lat, lon in rows:
            km, brg = km_brg(home, (lat, lon))
            if km <= LIMIT_KM["aprs"] and not rx._own(src):
                out.append((h, sector(brg), src, km))
        return out if until else [r[1:] for r in out]

    # ---------------- antennien vertailu ----------------
    def marks(self, src: str = "", radio: str = "") -> list[dict]:
        """Antenninvaihdot vanhimmasta alkaen. src "" merkinnässä = kaikki vastaanottimet, "aprs:<radio>" = vain yksi radio."""
        home = self.home()
        if not home:
            return []
        keys = {"", src, f"{src}:{radio}"} if src else None
        return [dict(zip(("id", "t", "src", "name", "prev"), r))
                for r in self.db.execute("SELECT id, t, src, name, prev FROM marks WHERE home=? ORDER BY t, id", (self.home_key(home),))
                if keys is None or r[2] in keys]

    def last_mark(self, src: str, now: float) -> dict | None:
        src, _, radio = src.partition(":")
        return next((m for m in reversed(self.marks(src, radio)) if m["t"] <= now), None)

    def add_mark(self, name: str, t: float, src: str = "", prev: str = "") -> int:
        home, now = self.home(), time.time()
        name, prev = (" ".join(str(x or "").split())[:40] for x in (name, prev))
        if not home:
            raise ValueError(tr("Kotisijaintia ei ole asetettu"))
        if not name:
            raise ValueError(tr("Anna uuden antennin nimi."))
        if src not in ("", *SOURCES) and not (src.startswith("aprs:") and src[5:] in {r["id"] for r in self.radios()}):
            raise ValueError(tr("Virheellinen valinta"))
        if not now - KEEP_DAYS * 86400 < t <= now + 60:
            raise ValueError(tr("Ajan pitää olla viimeisten {n} päivän sisällä.", n=KEEP_DAYS))
        cur = self.db.execute("INSERT INTO marks (home, t, src, name, prev) VALUES (?,?,?,?,?)", (self.home_key(home), t, src, name, prev))
        self.db.commit()
        return cur.lastrowid

    def del_mark(self, mid: int):
        self.db.execute("DELETE FROM marks WHERE id=?", (int(mid),))
        self.db.commit()

    def _hourly(self, src: str, t0: float, t1: float, home, radio: str) -> list[tuple]:
        """(tunti, sektori, tunnus, km)"""
        if src == "aprs" and not self.demo:
            return self._aprs(t0, home, radio, t1)
        return self.db.execute("SELECT hour, sec, k, km FROM obs WHERE home=? AND src=? AND hour>=? AND hour<?",
                               (self.home_key(home), src, int(t0 // 3600), int(t1 // 3600) + 1)).fetchall()

    def _rates(self, src: str, t0: float, t1: float, radio: str) -> dict[int, tuple[int, int]]:
        """Tunti → (viestit, kuunteluminuutit)."""
        out: dict[int, tuple[int, int]] = {}
        key = f"aprs:{radio}" if src == "aprs" and radio else src
        try:
            rows = self.db.execute("SELECT hour, src, n + fix, mins FROM rate WHERE hour>=? AND hour<=?", (int(t0 // 3600), int(t1 // 3600))).fetchall()
        except sqlite3.Error:                            # vahti ei ole vielä luonut taulua
            return out
        for h, s, n, mins in rows:
            if s == key or (src == "aprs" and not radio and s.startswith("aprs:")):
                a = out.get(h, (0, 0))
                out[h] = (a[0] + n, max(a[1], mins) if src == "aprs" else a[1] + mins)
        return out

    def compare(self, src: str, mid: int, radio: str = "") -> dict | None:
        """Kuvio ennen ja jälkeen antenninvaihdon. Liikenne vaihtelee vuorokauden mittaan, joten kummaltakin puolelta otetaan yhtä monta
        tuntia samoista kellonajoista, lähinnä vaihtoa. Jos yhteisiä tunteja ei ole, näytetään kaikki ja kerrotaan siitä (fair = False)."""
        home, now, ms = self.home(), time.time(), self.marks(src, radio)
        i = next((n for n, m in enumerate(ms) if m["id"] == mid), None)
        if not home or i is None:
            return None
        m, t = ms[i], ms[i]["t"]
        t0 = max(ms[i - 1]["t"] if i else 0, t - 30 * 86400, now - KEEP_DAYS * 86400)
        t1 = min(ms[i + 1]["t"] if i + 1 < len(ms) else now, t + 30 * 86400)
        rows, rates, cut = self._hourly(src, t0, t1, home, radio), self._rates(src, t0, t1, radio), int(t // 3600)
        heard = {r[0] for r in rows}
        lo, hi = int(t0 // 3600), int(t1 // 3600)
        if i:
            lo += 1                                      # edellisen vaihdon tunti on sekoitus kahdesta antennista
        if i + 1 < len(ms):
            hi -= 1
        # tunti kelpaa, jos vastaanotin kuunteli lähes koko sen ajan; ennen 0.60:tä kuunteluaikaa ei tallennettu
        live = {h for h in (*rates, *heard) if lo <= h <= hi and h != cut and (rates[h][1] >= 45 if h in rates else True)}
        before, after = sorted((h for h in live if h < cut), reverse=True), sorted(h for h in live if h > cut)
        a: list[int] = []
        b: list[int] = []
        for hod in range(24):
            x, y = [h for h in before if h % 24 == hod], [h for h in after if h % 24 == hod]
            n = min(len(x), len(y))
            b += x[:n]
            a += y[:n]
        fair = bool(a)
        if not fair:
            b, a = before, after

        def side(hours: list[int], name: str) -> dict:
            hs = set(hours)
            n, mins = (sum(rates[h][k] for h in hs if h in rates) for k in (0, 1))
            return {"name": name, "hours": len(hs), "from": min(hs) * 3600 if hs else None, "to": (max(hs) + 1) * 3600 if hs else None,
                    "rate": round(n * 60 / mins, 1) if mins else None, **self._sum((r[1], r[2], r[3]) for r in rows if r[0] in hs)}
        return {"id": mid, "t": t, "src": m["src"], "fair": fair, "before": side(b, ms[i - 1]["name"] if i else m["prev"]), "after": side(a, m["name"])}

    def radios(self) -> list[dict]:
        rx = self.mon.cfg["aprsrx"]
        rs = [{"id": r["id"], "name": r.get("name") or r["id"]} for r in rx.get("radios") or [] if r.get("enabled")] if rx.get("enabled") else []
        return rs if len(rs) > 1 else []

    def view(self, src: str = "", period: str = "24h", radio: str = "", mark: int = 0) -> dict:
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
        radio = radio if src == "aprs" else ""
        cmp = self.compare(src, mark, radio) if mark else None
        return {"ok": True, "home": True, "src": src, "period": period, "radio": radio, "counts": counts, "radios": self.radios(),
                "marks": self.marks(src, radio), "cmp": cmp, **self._sum(rows)}

    def _demo(self):
        """Esittelytila: keksitty kuvio, ei oikeita havaintoja."""
        rnd, home, now = random.Random(5), self.home() or (60.17, 24.94), time.time()
        shape = {"adsb": (230, 255, 190, 370, 285, 250, 240, 262, 150, 236, 90, 130), "msg": (221, 243, 0, 367, 268, 236, 240, 257, 123, 238, 60, 35),
                 "ais": (0, 0, 21, 54, 62, 58, 47, 55, 39, 12, 0, 0), "aprs": (38, 44, 20, 52, 31, 27, 40, 35, 61, 48, 22, 19)}
        for src, kms in shape.items():
            for i, km in enumerate(kms):
                for n in range(rnd.randint(2, 9) if km else 0):
                    k = f"{src}{n}{i if src in ('ais', 'aprs') else ''}"
                    self.pending[(self.home_key(home), int(now // 3600) - 1, src, i, k)] = [km * (1 if not n else rnd.uniform(.3, .95)), now - 3600]
                    if n % 3 != 1:                       # edellinen antenni kuuli vähemmän ja lyhyemmälle
                        self.pending[(self.home_key(home), int(now // 3600) - 25, src, i, k)] = [km * rnd.uniform(.55, .85), now - 25 * 3600]
        self.flush()
        self.db.execute("INSERT INTO marks (home, t, src, name, prev) VALUES (?,?,'','Diskone','7 cm')", (self.home_key(home), now - 12 * 3600))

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
