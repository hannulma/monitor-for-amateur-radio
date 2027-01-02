"""Vastaanoton vahti (0.60): kuuleeko oma vastaanotin yhtä hyvin kuin tavallisesti.

Ohjelma laskee tunneittain, montako viestiä kukin vastaanotin kuulee, ja vertaa viimeisintä tuntia aiempien päivien samaan
kellonaikaan. Liikenteen määrä vaihtelee, joten ensisijainen mittari ovat kiinteät lähettimet, jotka lähettävät saman verran yötä
päivää: AIS-tukiasemat ja turvalaitteet sekä VDL2-maa-asemien omat lähetykset. Ilman niitä käytetään kaikkia viestejä.

Tuntimäärät ovat kuuluvuuskuvion tiedostossa (range.sqlite, taulu rate): tunti, vastaanotin, käyttö, viestit, kiinteiden asemien
viestit ja kuunteluminuutit. Lähteet: adsb (yksikkö: kuuluvissa oleva kone minuutissa), msg, ais ja aprs:<radio>.
"""
from __future__ import annotations

import asyncio
import logging
import statistics
import time

from .i18n import tr

log = logging.getLogger("bmmonitor.rxwatch")

DEFAULT_RXWATCH = {"alert": False}
BACK_H = 14 * 24                # vertailtavat tunnit
FRESH_H = 20
NEED_SAME = 4                   # tuntia samaan kellonaikaan …
NEED_DAYS = 2                   # … vähintään kahtena päivänä
NEED_FIX = 12                   # tuntia, kun kiinteät asemat kuuluvat tasaisesti
FIX_MIN = 20                    # kiinteiden asemien viestiä tunnissa: harvemmasta ei voi päätellä
EXPECT = 15                     # näin monta viestiä pitäisi tulla, jotta puute kertoo jotain
LOW, LOW_TRAFFIC, OK_AGAIN = 0.4, 0.35, 0.7          # osuus tavallisesta: kiinteät asemat, kaikki liikenne, palautunut
HOLD_FIX, HOLD_TRAFFIC = 2, 12  # montako 10 min:n välein tehtyä arviota peräkkäin ennen kuin heikennys uskotaan (20 min, 2 h)
NET_H = 3                       # s. verkosta viestejä syöttävä dekooderi on käytössä, jos siltä on tullut jotain näin äskettäin (h)


def normalize_rxwatch(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_RXWATCH, **{k: v for k, v in (old or {}).items() if k in DEFAULT_RXWATCH}}
    if "alert" in new:
        out["alert"] = bool(new["alert"])
    return out


def judge(rows: list[tuple], now_h: int, since_h: int = 0) -> dict:
    """Viimeisimmät kaksi tuntia verrattuna aiempiin. rows: (tunti, viestit, kiinteät, minuutit), samalla käytöllä kuultuja.
    → {"st": learn | few | ok | mid | low | silent, "now", "base" (viestiä tunnissa), "fix" (arvio kiinteistä asemista)}"""
    cur = [r for r in rows if now_h - 1 <= r[0] <= now_h]
    mins = sum(r[3] for r in cur)
    if mins < 60:
        return {"st": "learn"}
    # viime vuorokausi jää pois vertailusta, jottei alkanut heikennys ehdi muuttua tavalliseksi
    old = [r for r in rows if max(since_h + 1, now_h - BACK_H) <= r[0] <= now_h - FRESH_H and r[3] >= 45]
    rate = lambda r, i: r[i] * 60 / r[3]                                            # noqa: E731
    fix = [rate(r, 2) for r in old]
    if len(fix) >= NEED_FIX and (med := statistics.median(fix)) >= FIX_MIN and sorted(fix)[len(fix) // 10] > 0.5 * med:          # kuuluvat tasaisesti
        base, got, seen, i = med, sum(r[2] for r in cur), fix, 2
    else:
        hours = {(now_h + d) % 24 for d in (-2, -1, 0, 1)}
        same = [r for r in old if r[0] % 24 in hours]
        if len(same) < NEED_SAME or len({round((now_h - r[0]) / 24) for r in same}) < NEED_DAYS:
            return {"st": "learn"}
        seen = [rate(r, 1) for r in same]
        base, got, i = statistics.median(seen), sum(r[1] for r in cur), 1
    out = {"now": round(got * 60 / mins, 1), "base": round(base, 1), "fix": i == 2}
    if base * mins / 60 < EXPECT:
        return {**out, "st": "few"}
    if got == 0:
        return {**out, "st": "silent"}
    rare = sorted(seen)[len(seen) // 10]                 # näin vähän on kuulunut aiemminkin joka kymmenes tunti
    return {**out, "st": "low" if out["now"] < (LOW if i == 2 else LOW_TRAFFIC) * base and out["now"] < rare else "mid" if out["now"] < OK_AGAIN * base else "ok"}


class RxWatch:
    def __init__(self, mon, store):
        self.mon = mon
        self.store = store
        self.db = store.db
        self.db.execute("""CREATE TABLE IF NOT EXISTS rate (hour INTEGER, src TEXT, sig TEXT, n INTEGER, fix INTEGER, mins INTEGER,
                           PRIMARY KEY (hour, src, sig)) WITHOUT ROWID""")
        self.db.execute("DELETE FROM rate WHERE hour < ?", (int(time.time() // 3600) - 60 * 24,))
        self.db.commit()
        self.hits: dict[str, list[int]] = {}             # lähde → [viestit, kiinteät] viime minuutin aikana
        self.planes: dict[str, float] = {}               # kone → milloin oma vastaanotin kuuli
        self.state: dict[str, dict] = {}
        self.bad: dict[str, dict] = {}                   # lähde → {"n" kertaa peräkkäin, "since", "sure", "told"}
        if store.demo:                                   # esittelytila: keksitty arvio
            self.state = {"adsb": {"st": "ok", "now": 410.0, "base": 395.0, "fix": False}, "msg": {"st": "learn"},
                          "ais": {"st": "low", "now": 70.0, "base": 240.0, "fix": True, "since": time.time() - 5400}}

    @property
    def cfg(self) -> dict:
        return self.mon.cfg["rxwatch"]

    def hit(self, src: str, fixed: bool = False, n: int = 1):
        h = self.hits.setdefault(src, [0, 0])
        h[1 if fixed else 0] += n

    def plane(self, hx: str, t: float):
        self.planes[hx] = t

    # ---------------- mitkä vastaanottimet kuuntelevat ----------------
    def active(self, now: float) -> dict[str, str]:
        """Lähde → käyttö. Kun käyttö tai tikku vaihtuu, vertailu alkaa alusta: vuorotteleva tikku kuulee vähemmän."""
        from .sdr import AIR_USES, MSG_USES
        out, mon = {}, self.mon
        for s in mon.sdr.sticks():
            if (mon.sdr.state.get(s["id"]) or {}).get("st") != "ok":
                continue
            for uses, src in ((AIR_USES, "adsb"), (MSG_USES, "msg"), (("ais",), "ais")):
                if s["use"] in uses:
                    out[src] = "+".join(x for x in (out.get(src), f"{s['use']}:{s['id']}") if x)
        if mon.adsb.cfg.get("enabled") and mon.adsb.cfg.get("source") in ("radarcape", "local") and mon.adsb.state.get("ok"):
            out["adsb"] = "net"
        if mon.acars.cfg.get("enabled") and "msg" not in out and any(now - (v.get("last") or 0) < NET_H * 3600 for v in mon.acars.sources.values()):
            out["msg"] = "net"
        if "ais" not in out and now - (mon.ais.rf.get("last") or 0) < NET_H * 3600:
            out["ais"] = "radio"
        for rid, ln in mon.aprsrx.links.items():
            if ln.status.get("connected") and ((getattr(ln, "cfg", None) or {}).get("dw") or {}).get("modem") != "ais":
                out[f"aprs:{rid}"] = ""
        return out

    def tick(self, now: float):
        """Kerran minuutissa: laskurit tunnin riville."""
        hits, self.hits = self.hits, {}
        self.planes = {k: t for k, t in self.planes.items() if now - t < 60}
        rows = []
        for src, sig in self.active(now).items():
            n, fix = (len(self.planes), 0) if src == "adsb" else hits.get(src, (0, 0))
            rows.append((int(now // 3600), src, sig, n, fix))
        if rows:
            self.db.executemany("""INSERT INTO rate VALUES (?,?,?,?,?,1) ON CONFLICT(hour, src, sig)
                                   DO UPDATE SET n = n + excluded.n, fix = fix + excluded.fix, mins = mins + 1""", rows)
            self.db.commit()

    # ---------------- arvio ----------------
    def check(self, now: float):
        h, state = int(now // 3600), {}
        for src, sig in self.active(now).items():
            rows = self.db.execute("SELECT hour, n, fix, mins FROM rate WHERE src=? AND sig=? AND hour>=? ORDER BY hour", (src, sig, h - BACK_H)).fetchall()
            m = self.store.last_mark(src, now)           # uusi antenni: vertailu alkaa sen vaihdosta
            s = judge(rows, h, int(m["t"] // 3600) if m else 0)
            b = self.bad.get(src)
            if s["st"] in ("low", "silent"):
                b = self.bad.setdefault(src, {"n": 0, "since": now, "sure": False, "told": False})
                b["n"] += 1
                b["sure"] = b["sure"] or b["n"] >= (HOLD_FIX if s["fix"] or s["st"] == "silent" else HOLD_TRAFFIC)
                if b["sure"] and not b["told"] and self.cfg.get("alert"):
                    b["told"] = True
                    self._alert(src, s)
            elif not (b and b["sure"] and s["st"] == "mid"):          # varma heikennys säilyy, kunnes vastaanotto on selvästi palannut
                self.bad.pop(src, None)
                b = None
            if b and b["sure"]:
                s.update(st="silent" if s["st"] == "silent" else "low", since=b["since"])
            elif s["st"] in ("low", "silent", "mid"):
                s["st"] = "ok" if s["st"] == "mid" else "maybe"          # odotetaan, jatkuuko se
            state[src] = s
        for src in [x for x in self.bad if x not in state]:
            del self.bad[src]
        if state != self.state:
            self.state = state
            self.mon.dirty = True

    def name(self, src: str) -> str:
        if src.startswith("aprs:"):
            ln = self.mon.aprsrx.links.get(src[5:])
            return f"APRS {ln.name}" if ln is not None else "APRS"
        return {"adsb": tr("Lentokoneet (ADS-B)"), "msg": tr("Lentokoneiden viestit"), "ais": tr("Laivat (AIS)")}[src]

    def _alert(self, src: str, s: dict):
        title = tr("Vastaanotto on heikentynyt: {x}", x=self.name(src))
        body = " ".join(x for x in (tr("Mitään ei ole kuulunut yli tuntiin.") if s["st"] == "silent" else tr("Kuuluu noin {n} % tavallisesta.", n=round(100 * s["now"] / s["base"])),
                                    tr("Tarkista antenni, kaapeli ja vastaanotin."), "" if s["fix"] or s["st"] == "silent" else tr("Syynä voi olla myös tavallista hiljaisempi liikenne.")) if x)
        w = self.mon.watcher
        w.seq += 1
        w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": "rx", "service_title": tr("Vastaanotto"),
                             "title": title, "body": body, "level": "bad", "call": "", "tg": None, "via": ""})
        log.warning("%s: %s", title, body)
        self.mon.touch()

    async def run(self):
        k = 0
        while not self.store.demo:
            await asyncio.sleep(60)
            try:
                now = time.time()
                self.tick(now)
                k += 1
                if k % 10 == 1:                          # ensimmäinen arvio heti minuutin päästä käynnistyksestä
                    self.check(now)
            except Exception as e:  # noqa: BLE001 – laskenta ei saa pysähtyä yhteen virheeseen
                log.warning("Vastaanoton vahti: %s", e)


def hit(mon, src: str, fixed: bool = False):
    """Vastaanottimien koodista: viesti kuultiin omalla vastaanottimella."""
    w = getattr(mon, "rxwatch", None)
    if w:
        w.hit(src, fixed)
