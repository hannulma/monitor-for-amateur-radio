"""Kuulunko minä?: kuka on kuullut oman aseman lähetykset (Ohjelma → Kuulunko minä?).

Kootaan tiedoista, jotka kulkevat jo ohjelman läpi. Mitään ei lähetetä eikä uusia palveluita käytetä:
- APRS: digin toistama oma paketti omassa radiossa ja iGaten verkkoon viemä oma paketti APRS-IS:ssä (qAR, qAO …).
  Yksi lähetys on yksi rivi: samat tavut MERGE sekunnin sisällä ovat saman lähetyksen kopioita.
- DMR: omat puheenvuorot, viestit ja sijainnit BrandMeisterissä; RSSI ja BER, jos toistin tai hotspot ilmoittaa ne
  (puuttuvat täydennetään omalta openSPOTilta).
- HF: PSK Reporterin ja RBN:n raportit omasta kutsusta (Radiosään muistissa, 6 h).

Rajoitus, joka kerrotaan käyttäjälle: APRS-IS välittää samasta paketista vain ensimmäisen kopion, joten kaikkia
kuulleita iGateja ei näe. Palvelin ei myöskään palauta paketteja, jotka oma iGate vei verkkoon (kirjataan itse).
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import sqlite3
import time
from collections import deque
from pathlib import Path

from .propagation import dist_bearing
from .qso import base_call

log = logging.getLogger("bmmonitor.heardme")

MERGE = 120                    # sekuntia: saman paketin kopiot (digit, iGate) ovat samaa lähetystä
PENDING = 60                   # näin tuoreesta lähetyksestä ei vielä sanota, ettei kukaan kuullut
KEEP = 7 * 86400
PERIODS = {"24h": 86400, "7d": KEEP}
WANT_MAX = 8                   # iGatet ja digit, joiden sijaintia pyydetään APRS-IS:stä
MAX_KM = 3000                  # pidempi matka = väärä sijainti (tai satelliitti)
Q_RADIO = ("qAR", "qAr", "qAO", "qAo", "qAS")            # radiolta verkkoon; perässä iGaten kutsu
DV_TOKENS = ("DMR", "DSTAR")                              # digitaalipuheverkon merkintä polussa, ei digi
IS_RE = re.compile(r"^([A-Z0-9]{1,6}(?:-[0-9A-Z]{1,2})?)>([^,:]{1,9})((?:,[^:]*)?):(.+)$", re.S)
KINDS = {":": "msg", ">": "status", ";": "obj", ")": "obj", "}": "gate", "T": "telem", "_": "wx"}
POS_CHARS = "!=/@`'"


def kind_of(info: str) -> str:
    c = info[:1]
    return "pos" if c and c in POS_CHARS else KINDS.get(c, "other")


def packet_key(dest: str, info: str) -> str:
    """Saman paketin tunnistus radiosta ja verkosta: vain tulostuvat ASCII-merkit (iGatet ja merkistöt muuttavat loput)."""
    return dest.upper().split("-")[0] + "|" + re.sub(r"[^\x21-\x7e]", "", info)[:120]


def digis_of(path: list[tuple[str, bool]]) -> list[str]:
    """Paketin toistaneet digit järjestyksessä. Jäljittävä digi lisää kutsunsa kuluttamansa yleisnimen eteen
    (OH2RDK*,WIDE1*). "?" ensimmäisenä = ensimmäinen toistaja ei lisännyt kutsuaan (WIDE1*,WIDE2-1)."""
    from .aprsrx import is_alias
    last = max((i for i, (_, h) in enumerate(path) if h), default=-1)
    used = [c.upper() for c, _ in path[:last + 1] if c.upper() not in DV_TOKENS]
    out = [c for c in used if not is_alias(c)]
    if used and is_alias(used[0]):
        out.insert(0, "?")
    return list(dict.fromkeys(out))


def quality(r: dict) -> str:
    """DMR-signaalin arvio: good / fair / poor, tai "" jos toistin ei ilmoita mitään."""
    ber, loss = r.get("ber"), r.get("loss") or 0
    if ber is None and r.get("rssi") is None and not loss:
        return ""
    ber = ber or 0
    return "poor" if ber > 5 or loss > 10 else "fair" if ber > 2 or loss > 3 else "good"


class HeardMe:
    def __init__(self, mon, path: Path | None, demo: bool = False):
        self.mon, self.path, self.demo = mon, path, demo
        self.tx: deque[dict] = deque(maxlen=600)          # omat APRS-lähetykset, vanhin ensin
        self.dmr: deque[dict] = deque(maxlen=300)
        self.pos: dict[str, list] = {}                    # digin tai iGaten kutsu → [lat, lon, aika]
        self.ids: set[int] = set()                        # omat DMR ID:t (BrandMeisterin tapahtumista)
        self.dirty, self.saved, self._bases, self._bases_at = False, 0.0, frozenset(), 0.0
        self._care: frozenset = frozenset()               # kutsut, joiden sijainti kiinnostaa
        self._looked: dict[str, float] = {}               # sijaintihaku omasta tietokannasta viimeksi
        self._load()

    # ---------------- tallennus ----------------
    def _load(self):
        if not self.path or self.demo:
            return
        try:
            d = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}
            cut = time.time() - KEEP
            self.tx.extend(e for e in d.get("aprs") or [] if e["t"] > cut and e["src"] and isinstance(e["digis"], list))
            self.dmr.extend(r for r in d.get("dmr") or [] if r["t"] > cut)
            self.pos = {str(k): [float(v[0]), float(v[1]), float(v[2])] for k, v in (d.get("pos") or {}).items()}
            self.ids = {int(x) for x in d.get("ids") or []}
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            log.warning("Kuulunko minä: tallennettuja tietoja ei voitu lukea")
            self.tx.clear()
            self.dmr.clear()
            self.pos, self.ids = {}, set()
        self._recare()

    def save(self, force: bool = False):
        if not self.dirty or not self.path or self.demo or (not force and time.time() - self.saved < 60):
            return
        cut = time.time() - KEEP
        while self.tx and self.tx[0]["t"] < cut:
            self.tx.popleft()
        while self.dmr and self.dmr[0]["t"] < cut:
            self.dmr.popleft()
        self.saved = time.time()
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"aprs": list(self.tx), "dmr": list(self.dmr), "pos": self.pos, "ids": sorted(self.ids)},
                                      ensure_ascii=False), "utf-8")
            tmp.replace(self.path)
            self.dirty = False
        except OSError as e:
            log.debug("Kuulunko minä: tallennus epäonnistui: %s", e)

    # ---------------- omat kutsut ----------------
    def bases(self) -> frozenset:
        """Omat kutsut ilman tunnistetta (-7): lokin, APRS-IS-tunnuksen ja majakan kutsu."""
        now = time.monotonic()
        if now - self._bases_at > 5 or not self._bases:
            st = getattr(self.mon, "station", None)
            cs = [self.mon.qso.my_call(), (self.mon.cfg.get("messaging") or {}).get("login"), st.beacon_call() if st else ""]
            self._bases, self._bases_at = frozenset(b for b in (base_call(c or "") for c in cs) if b), now
        return self._bases

    def is_own(self, call: str) -> bool:
        return base_call(call) in self.bases()

    # ---------------- APRS ----------------
    def _find(self, src: str, key: str, now: float) -> dict | None:
        for e in reversed(self.tx):
            if now - e["t"] > MERGE:
                return None
            if e["src"] == src and e["key"] == key:
                return e
        return None

    def _new(self, src: str, key: str, info: str, now: float, **kw) -> dict:
        e = {"t": now, "src": src, "key": key, "k": kind_of(info), "app": False, "net": False, "self": False, "own_gate": False,
             "digis": [], "first": [], "gate": None, "gd": False, "pos": None, **kw}
        self.tx.append(e)
        return e

    def _changed(self):
        self.dirty = True
        self._recare()

    def _digis(self, e: dict, ds: list[str]):
        if ds and ds[0] not in e["first"]:
            e["first"].append(ds[0])
        e["digis"] += [d for d in ds if d != "?" and d not in e["digis"]]

    def on_tx(self, src: str, dest: str, info: bytes, now: float | None = None):
        """Ohjelman radiolla lähettämä paketti (majakka, tilaviesti, viesti, KISS-asiakkaan lähetys)."""
        if not self.is_own(src):
            return
        now, text = now or time.time(), info.decode("latin-1")
        key = packet_key(dest, text)
        e = self._find(src.upper(), key, now)
        if e and e["app"] and now - e["t"] < 2:
            return                                        # sama majakka toisella radiolla (VHF ja UHF) on sama lähetys
        self._new(src.upper(), key, text, now, app=True, pos=self._pos_of(dest, info))
        self._changed()

    def in_network(self, p: dict, now: float | None = None) -> bool:
        """Onko oma paketti jo verkossa: toinen iGate vei sen, tai se lähti myös suoraan verkkoon."""
        e = self._find(p["src"].upper(), packet_key(p["dest"], p["info"].decode("latin-1")), now or time.time())
        return bool(e and (e["gate"] or e["net"]))

    def on_net(self, src: str, dest: str, info: str, now: float | None = None):
        """Sama paketti lähti myös suoraan APRS-IS:ään: verkossa ei silloin näy, kuka kuuli radiolähetyksen."""
        e = self._find(src.upper(), packet_key(dest, info), now or time.time()) if self.is_own(src) else None
        if e:
            e["net"] = True
            self._changed()

    def on_rf(self, p: dict, pos=None, now: float | None = None):
        """Jokainen omalla radiolla kuultu paketti (aprsrx.handle_frame)."""
        now, src = now or time.time(), p["src"].upper()
        if pos and src in self._care:
            self._set_pos(src, pos, now)
        if not self.is_own(src):
            return
        text = p["info"].decode("latin-1")
        key, ds = packet_key(p["dest"], text), digis_of(p["path"])
        direct = not any(h for _, h in p["path"])
        e = self._find(src, key, now)
        if e is None or (direct and e["self"] and now - e["t"] > 5):       # sama sisältö uudelleen suoraan = uusi lähetys
            e = self._new(src, key, text, now, pos=self._round(pos))
        if direct:
            e["self"] = True
        self._digis(e, ds)
        self._changed()

    def on_own_gate(self, p: dict, now: float | None = None):
        """Oma iGate vei oman paketin verkkoon: palvelin ei palauta sitä, joten se kirjataan tässä."""
        if not self.is_own(p["src"]):
            return
        e = self._find(p["src"].upper(), packet_key(p["dest"], p["info"].decode("latin-1")), now or time.time())
        if e and not e["own_gate"]:
            e["own_gate"] = True
            self._changed()

    def on_is_line(self, line: str, now: float | None = None):
        """APRS-IS:n rivi: oma paketti iGaten kautta, tai digin/iGaten sijainti."""
        i = line.find(">")
        if not 1 < i <= 9:
            return
        src = line[:i].upper()
        own = self.is_own(src)
        if not own and src not in self._care:
            return
        m = IS_RE.match(line)
        if not m:
            return
        now, dest, info = now or time.time(), m[2], m[4]
        raw = info.encode("latin-1", "replace")
        if not own:
            self._set_pos(src, self._pos_of(dest, raw), now)
            return
        toks = [t for t in m[3].split(",") if t]
        key = packet_key(dest, info)
        if any(t.upper().startswith(("TCPIP", "TCPXX")) for t in toks):
            e = self._find(src, key, now)                 # ei radiolta; mutta lähtikö sama myös radiolla
            if e and not e["net"]:
                e["net"] = True
                self._changed()
            return
        qi = next((n for n, t in enumerate(toks) if t in Q_RADIO), None)
        gate = toks[qi + 1].upper() if qi is not None and len(toks) > qi + 1 else ""
        if not gate or gate == src:
            return
        if dest.upper().startswith("APBM") or any(t.rstrip("*").upper() == "DMR" for t in toks[:qi]):
            self._dmr_pos(src, gate, now)                 # BrandMeister: DMR-radion sijainti
            return
        path = [(t.rstrip("*"), t.endswith("*")) for t in toks[:qi]]
        ds = digis_of(path)
        e = self._find(src, key, now) or self._new(src, key, info, now, pos=self._pos_of(dest, raw))
        self._digis(e, ds)
        if self.is_own(gate):
            e["own_gate"] = True
        else:
            e["gate"], e["gd"] = gate, not ds
        self._changed()

    # ---------------- digien ja iGatejen sijainnit ----------------
    @staticmethod
    def _round(pos):
        return [round(pos[0], 4), round(pos[1], 4)] if pos else None

    def _pos_of(self, dest: str, info: bytes):
        from .aprsrx import parse_position
        try:
            return self._round(parse_position(dest, info))
        except Exception:  # noqa: BLE001
            return None

    def _set_pos(self, call: str, pos, now: float):
        if pos:
            if len(self.pos) > 300:
                for k in sorted(self.pos, key=lambda k: self.pos[k][2])[:100]:
                    self.pos.pop(k)
            self.pos[call] = [round(pos[0], 4), round(pos[1], 4), now]
            self.dirty = True

    def _recare(self):
        self._care = frozenset(c for e in self.tx for c in [*e["digis"], e["gate"]] if c)

    def missing(self, now: float) -> list[str]:
        """Viime vuorokauden kuulijat, joiden sijainti ei ole tiedossa (uusin ensin)."""
        out: list[str] = []
        for e in reversed(self.tx):
            if now - e["t"] > 86400:
                break
            out += [c for c in [*e["digis"], e["gate"]] if c and c not in self.pos and c not in out and not self.is_own(c)]
        return out

    def is_filter(self, now: float | None = None) -> str:
        """APRS-IS-suodatin: oman kutsun paketit (jos kutsu ei ole suodattimessa jo) ja kuulijoiden sijaintipaketit."""
        parts = [b + "*" for b in sorted(self.bases() - self.mon.hub.watch_bases())]
        parts += sorted(self.missing(now or time.time())[:WANT_MAX])
        return "b/" + "/".join(parts) if parts else ""

    def lookup_positions(self, calls: list[str]) -> dict[str, tuple]:
        """Sijainnit ohjelman omista APRS-tiedoista (taustasäikeessä, oma lukuyhteys)."""
        out: dict[str, tuple] = {}
        try:
            db = sqlite3.connect(str(self.mon.aprsrx.db_path))
            try:
                qs = ",".join("?" * len(calls))
                for sql in (f"SELECT name, lat, lon, MAX(ts) FROM extra WHERE kind = 'sta' AND lat IS NOT NULL AND name IN ({qs}) GROUP BY name",
                            f"SELECT src, lat, lon, MAX(ts) FROM packets WHERE lat IS NOT NULL AND src IN ({qs}) GROUP BY src"):
                    out.update({c: (la, lo) for c, la, lo, _ in db.execute(sql, calls)})
            finally:
                db.close()
        except sqlite3.Error as e:
            log.debug("Kuulunko minä: sijainnit: %s", e)
        return out

    async def fill_positions(self, now: float | None = None):
        from .app import in_thread
        now = now or time.time()
        want = [c for c in self.missing(now) if now - self._looked.get(c, 0) > 600][:50]
        if not want:
            return
        self._looked = {k: t for k, t in self._looked.items() if now - t < 3600} | {c: now for c in want}
        for c, p in (await in_thread(self.lookup_positions, want)).items():
            self._set_pos(c, p, now)

    async def run(self):
        """Kuulijoiden sijainnit ensin omista tiedoista; vain puuttuvia pyydetään APRS-IS:stä."""
        while True:
            try:
                await self.fill_positions()
            except Exception:  # noqa: BLE001
                log.debug("Kuulunko minä: sijainnit", exc_info=True)
            await asyncio.sleep(60)

    # ---------------- DMR ----------------
    def on_dmr(self, p: dict, data: bool = False):
        """BrandMeisterin tapahtuma: oma puheenvuoro tai dataviesti (jokaisesta tapahtumasta, siksi kevyt alku)."""
        call = p.get("SourceCall") or ""
        if not call or not self.is_own(call):
            return
        from .features import signal_info
        did, dst = p.get("SourceID"), p.get("DestinationID")
        start = float(p.get("Start") or 0) or time.time()
        sid = str(p.get("SessionID") or f"{did}-{dst}-{int(start)}")
        r = next((x for x in reversed(self.dmr) if x.get("sid") == sid), None)
        if r is None:
            if data and any(x["k"] == "data" and abs(x["t"] - start) < 10 for x in list(self.dmr)[-5:]):
                return                                    # yksi viesti = monta datatapahtumaa
            ct = [str(x).lower() for x in (p.get("CallTypes") or [])]
            group = "group" in ct or not ct
            r = {"sid": sid, "t": start, "k": "data" if data else "voice", "id": did, "group": group, "tg": dst if group else None,
                 "tg_name": self.mon.tg_name(dst) if group else "", "to": "" if group else str(p.get("DestinationCall") or dst or ""),
                 "via": "", "dur": None, "rssi": None, "ber": None, "loss": None}
            self.dmr.append(r)
        if isinstance(did, int) and did >= 1_000_000:
            self.ids.add(did)
        r["via"] = p.get("LinkCall") or p.get("LinkName") or r["via"]
        r.update(signal_info(p))
        stop = float(p.get("Stop") or 0)
        if stop or p.get("Event") == "Session-Stop":
            r["dur"] = round(max(0.0, (stop or time.time()) - r["t"]), 1)
        self.dirty = True

    def _dmr_pos(self, src: str, via: str, now: float):
        last = next((x for x in reversed(self.dmr) if x["k"] == "pos"), None)
        if last and now - last["t"] < 30 and last["via"] == via:
            return
        self.dmr.append({"sid": "", "t": now, "k": "pos", "id": None, "group": False, "tg": None, "tg_name": "", "to": "", "src": src,
                         "via": via, "dur": None, "rssi": None, "ber": None, "loss": None})
        self.dirty = True

    def _openspot(self, rows: list[dict], cut: float):
        """RSSI ja BER omalta openSPOTilta, jos BrandMeister ei saanut niitä."""
        osp = getattr(self.mon, "openspot", None)
        for d in osp.snapshot()["devices"] if osp else []:
            for c in d.get("calls") or []:
                if not c.get("from_modem") or c.get("data") or c["t"] < cut or \
                        not (self.is_own(c.get("call") or "") or str(c.get("src") or "") in {str(i) for i in self.ids}):
                    continue
                r = next((x for x in rows if x["k"] == "voice" and abs(x["t"] - c["t"]) < 10), None)
                if r is not None and r["rssi"] is None and r["ber"] is None:
                    r.update(rssi=c.get("rssi"), ber=c.get("ber"), loss=r["loss"] if r["loss"] is not None else c.get("loss"), osp=True)

    # ---------------- yhteenveto ----------------
    def ext(self, e: dict) -> bool:
        """Kuuliko joku muu kuin oma asema: digi, tuntematon digi tai toisen iGate."""
        return bool(e["gate"]) or "?" in e["first"] or any(not self.is_own(d) for d in e["digis"])

    def _aprs(self, now: float, cut: float) -> dict:
        cfg, rx = self.mon.cfg, self.mon.aprsrx
        acfg, a = cfg.get("aprsrx") or {}, self.mon.hub.aprs
        radio = bool(acfg.get("enabled")) and any(r.get("active") for r in rx.snapshot().get("radios") or [])
        net = bool((cfg.get("messaging") or {}).get("login"))
        ev = [e for e in self.tx if e["t"] >= cut]
        loc = cfg["services"]["location"]
        home = (loc["lat"], loc["lon"]) if loc.get("lat") is not None else None
        who: dict[str, dict] = {}

        def note(call, e, role, direct):
            w = who.setdefault(call, {"call": call, "digi": False, "gate": False, "n": 0, "direct": 0, "last": 0, "km": None, "az": None,
                                      "own": self.is_own(call)})
            w[role] = True
            w["last"] = max(w["last"], e["t"])
            if e["t"] not in w.setdefault("_ts", set()):           # sama asema sekä digi että iGate = yksi kuulo
                w["_ts"].add(e["t"])
                w["n"] += 1
            if direct and e["t"] not in w.setdefault("_td", set()):
                w["_td"].add(e["t"])
                w["direct"] += 1
            p, o = self.pos.get(call), e["pos"] or home
            if p and o:
                km, az = dist_bearing(o, p[:2])
                if km < MAX_KM:
                    w["km"], w["az"] = round(km, 1), round(az)
                    if direct and km > w.get("far", 0):
                        w["far"] = round(km, 1)
        for e in ev:
            for d in e["digis"]:
                note(d, e, "digi", d in e["first"])
            if e["gate"]:
                note(e["gate"], e, "gate", e["gd"])
        stations = []
        for src in dict.fromkeys(e["src"] for e in reversed(ev)):
            mine = [e for e in ev if e["src"] == src]
            known = [e for e in mine if self.ext(e) or now - e["t"] > PENDING]      # aivan tuore odottaa vielä tietoa
            heard = [e for e in known if self.ext(e)]
            recent = known[-3:]
            code = "wait" if not known else "none" if not heard else "ok" if any(self.ext(e) for e in recent) else "lately"
            if code == "none" and any(e["self"] or e["own_gate"] or e["digis"] for e in known):
                code = "self"
            stations.append({"call": src, "code": code, "st": {"ok": "ok", "wait": "wait"}.get(code, "warn"), "n": len(known),
                             "heard": len(heard), "last": self._row(heard[-1]) if heard else None, "last_tx": mine[-1]["t"]})
        quiet = [e for e in ev if not self.ext(e) and now - e["t"] > PENDING]
        no_gate = [e for e in ev if not e["gate"]]
        bc = acfg.get("beacon") or {}
        hints = []
        if ev and net and any(e["net"] for e in no_gate):
            hints.append("both")
        if ev and any(e["own_gate"] for e in no_gate):
            hints.append("owngate")
        if quiet and any(e["app"] for e in quiet) and bc.get("enabled") and (bc.get("route") or "rf") in ("rf", "both") and not bc.get("path"):
            hints.append("nopath")
        if not (net and a.connected) and not self.demo:
            hints.append("nois")
        if not radio:
            hints.append("noradio")
        if any("?" in e["first"] for e in ev):
            hints.append("anon")
        lst = sorted(who.values(), key=lambda w: (w["own"], -w["direct"], -w["n"], -w["last"]))
        far = max((w for w in lst if w.get("far") and not w["own"]), key=lambda w: w["far"], default=None)
        st = "off" if not ev and not (radio or net) else "none" if not ev else \
            "ok" if any(s["st"] == "ok" for s in stations) else "wait" if all(s["st"] == "wait" for s in stations) else "warn"
        return {"st": st, "stations": stations, "hints": hints, "far": {"call": far["call"], "km": far["far"]} if far else None,
                "who": [{k: v for k, v in w.items() if k[0] != "_"} for w in lst[:30]], "more": max(0, len(lst) - 30),
                "rows": [self._row(e) for e in reversed(ev)][:25], "n": len(ev)}

    def _row(self, e: dict) -> dict:
        return {"t": e["t"], "src": e["src"], "k": e["k"], "digis": e["digis"], "anon": "?" in e["first"], "gate": e["gate"], "self": e["self"],
                "own_gate": e["own_gate"], "ext": self.ext(e), "fresh": time.time() - e["t"] < PENDING}

    def _dmr(self, cut: float) -> dict:
        rows = [dict(r) for r in self.dmr if r["t"] >= cut]
        self._openspot(rows, cut)
        rows.sort(key=lambda r: -r["t"])
        for r in rows:
            r["q"] = quality(r)
            r.pop("sid", None)
        voice = [r for r in rows if r["k"] == "voice"]
        last_q = next((r["q"] for r in voice if r["q"]), "")
        bm = bool(self.mon.status.get("connected"))
        st = ("none" if bm else "off") if not rows else "warn" if last_q == "poor" else "ok"
        return {"st": st, "bm": bm, "rows": rows[:25], "n": len(rows), "voice": len(voice), "last": (voice or rows or [None])[0],
                "sig": any(r["q"] for r in voice), "q": last_q}

    def _hf(self, now: float) -> dict:
        prop, cfg = self.mon.prop, self.mon.cfg.get("propagation") or {}
        if not cfg.get("enabled") or not cfg.get("mine", True):
            return {"st": "off", "bands": [], "n": 0, "far": None, "last": None}
        from .propagation import base_call as pb, KEEP_S
        me, bands, calls, far, last = prop.my_call(), {}, set(), None, None
        for s in list(prop.spots):
            if s["t"] < now - KEEP_S or not me or pb(s["sc"]) != me:
                continue
            b = bands.setdefault(s["b"], {"b": s["b"], "rx": set(), "modes": set(), "last": 0, "best": None, "km": 0, "call": ""})
            b["rx"].add(s["rc"])
            calls.add(s["rc"])
            b["modes"].add(s["md"])
            b["last"] = max(b["last"], s["t"])
            if s.get("rp") is not None and (b["best"] is None or s["rp"] > b["best"]):
                b["best"] = s["rp"]
            if s["km"] > b["km"]:
                b["km"], b["call"] = s["km"], s["rc"]
            if not far or s["km"] > far["km"]:
                far = {"call": s["rc"], "km": s["km"], "b": s["b"]}
            if not last or s["t"] > last["t"]:
                last = {"t": s["t"], "call": s["rc"], "b": s["b"], "rp": s.get("rp")}
        lst = [{**b, "rx": len(b["rx"]), "modes": sorted(m for m in b["modes"] if m)} for b in bands.values()]
        return {"st": "ok" if calls else "none", "bands": sorted(lst, key=lambda b: -b["last"]), "n": len(calls), "far": far, "last": last}

    def build(self, period: str = "24h") -> dict:
        now = time.time()
        cut = now - PERIODS.get(period, PERIODS["24h"])
        calls = sorted(self.bases())
        out = {"now": now, "calls": calls, "aprs": self._aprs(now, cut), "dmr": self._dmr(cut), "hf": self._hf(now)}
        sts = [out[k]["st"] for k in ("aprs", "dmr", "hf")]
        out["st"] = "nocall" if not calls else next((s for s in ("ok", "warn", "wait") if s in sts), "none")
        return out

    # ---------------- demotila ----------------
    def demo_seed(self, now: float | None = None):
        """Demotilan esimerkit: samat käsittelijät kuin oikeilla paketeilla."""
        now, me = now or time.time(), next(iter(sorted(self.bases())), "")
        if not me:
            return
        loc = self.mon.cfg["services"]["location"]
        la, lo = (loc["lat"], loc["lon"]) if loc.get("lat") is not None else (60.17, 24.94)
        self.pos.update({"OH0DGA": [la + 0.12, lo + 0.2, now], "OH0DGB": [la - 0.2, lo - 0.5, now], "OH0IGT-10": [la + 0.35, lo - 0.1, now]})
        for n in range(16, 0, -1):
            self._demo_tx(me, n, now - n * 1500)
        for n, (tg, dur, rssi, ber) in enumerate([(244, 14, -71, 0.004), (2441, 6, -88, 0.012), (244, 31, -104, 0.061), (91, 9, -69, 0.002)]):
            t = int(now - 900 - (3 - n) * 2700)
            self.on_dmr({"SessionID": f"hm{n}", "SourceCall": me, "SourceID": 2440999, "DestinationID": tg, "CallTypes": ["Voice", "Group"],
                         "LinkCall": "OH2RUC", "Start": t, "Stop": t + dur, "RSSI": rssi, "BER": ber, "TotalCount": 200, "LossCount": n % 3,
                         "Event": "Session-Stop"})

    def _demo_tx(self, me: str, n: int, t: float):
        home = n % 3 != 0
        src, info = (me, f"!6010.00N/02456.00E-Demo {n}") if home else (me + "-7", f"!6009.50N/02455.00E[Demo {n}")
        p = {"src": src, "dest": "APZMFA", "info": info.encode(), "path": [("WIDE1-1", False), ("WIDE2-1", False)]}
        if home:
            self.on_tx(src, p["dest"], p["info"], t)
        else:
            self.on_rf(p, None, t)
        if n % 8 == 4:
            return                                        # tätä ei kuullut kukaan
        self.on_rf({**p, "path": [("OH0DGA", True), ("WIDE2-1", False)]}, None, t + 1)
        if n % 2:
            self.on_rf({**p, "path": [("OH0DGA", True), ("OH0DGB", True), ("WIDE2", True)]}, None, t + 2)
        self.on_is_line(f"{src}>APZMFA,{'OH0DGA*,WIDE2-1' if n % 3 else 'WIDE1-1,WIDE2-1'},qAR,OH0IGT-10:{info}", t + 3)

    def demo_tick(self):
        me = next(iter(sorted(self.bases())), "")
        if me and random.random() < 0.02:                 # noin kerran minuutissa, kun kutsutaan sekunnin välein
            self._demo_tx(me, random.randint(100, 999), time.time())
