"""HF-välilehti (0.53): "Kuka kuuluu nyt" – DX-klusteri, RBN, PSK Reporter, WSJT-X ja aktivoinnit yhtenä listana.

Yksi rivi = asema + bandi + lajiluokka (PH puhe, CW, DG digi). Rivillä muistetaan kuulijat: "lähialueella kuultu" = jokin
kuulija on enintään near_km:n päässä kotisijainnista. Tarvitsen vielä -tieto lasketaan omasta lokista (vain suorat radioyhteydet).
Mikään ei lähde verkkoon itsestään; spotti klusteriin vain käyttäjän painikkeesta.
"""
from __future__ import annotations

import asyncio
import functools
import logging
import random
import re
import time

from . import dxcc, logquiet
from .contest import mode_class
from .dxcluster import NODE, NODES, RETRY_MAX, RETRY_MIN, Cluster, Refused, default_node, dial_khz, ham_like, mode_of, parse_spot, split_khz
from .i18n import num, tr
from .prefixes import call_latlon
from .propagation import band_of, base_call, dist_bearing, loc_latlon

log = logging.getLogger("bmmonitor.hfspots")

HF_LIST = ("160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m")
CLASSES = ("PH", "CW", "DG")
NEAR_KM = (300, 500, 1000, 2000, 0)       # 0 = kaikki kuulijat
MINUTES = (10, 15, 30, 60)
KEEP_S = 3600
MAX_SPOTS = 6000
MAX_BY = 40
MAX_ROWS = 300
ALERT_AGE = 600                           # vanhemmasta spotista ei hälytetä (sh/dx-lista yhteyden alussa)
ALERT_HOLD = 12 * 3600
ALERT_HOUR = 6                            # hälytyksiä enintään tunnissa: pienellä lokilla melkein kaikki on uutta
SPOT_GAP = 15                             # oma spotti enintään näin usein (s)
HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,120}[A-Za-z0-9])?$")
CALL_RE = re.compile(r"^[A-Z0-9]{1,4}\d[A-Z]{1,5}(?:-\d{1,2})?$")
DEFAULT_HF = {
    "enabled": False,        # lista ja DX-klusteri käytössä
    "node": "",              # NODES-tunnus, "own" = oma osoite, "" = alueen mukaan
    "host": "", "port": 7300,
    "call": "",              # kirjautumiskutsu, jos eri kuin lokin kutsu (esim. OH2ABC-2)
    "near_km": 1000,
    "need_by": "worked",     # tarvitsen vielä: worked = ei pidetty, confirmed = ei vahvistettu
    "alert_dxcc": False,     # hälytys: uusi maa kuuluu lähialueella
    "alert_band": False,     # hälytys: uusi bandi jo pidetylle maalle
    "sms": False,
}


def normalize_hf(new: dict | None, old: dict | None) -> dict:
    out = {**DEFAULT_HF, **(old or {})}
    new = new if isinstance(new, dict) else {}
    for k in ("enabled", "alert_dxcc", "alert_band", "sms"):
        if k in new:
            out[k] = bool(new[k])
    if "node" in new:
        n = str(new["node"] or "")
        if n not in ("", "own") and n not in NODE:
            raise ValueError(tr("Virheellinen valinta"))
        out["node"] = n
    if "host" in new:
        h = str(new["host"] or "").strip()
        if h and not HOST_RE.match(h):
            raise ValueError(tr("Tarkista klusterin osoite"))
        out["host"] = h
    if "port" in new:
        try:
            p = int(7300 if new["port"] in (None, "") else new["port"])
        except (TypeError, ValueError):
            p = 0
        if not 1 <= p <= 65535:
            raise ValueError(tr("Tarkista klusterin portti"))
        out["port"] = p
    if out["node"] == "own" and not out["host"]:
        raise ValueError(tr("Anna klusterin osoite"))
    if "call" in new:
        c = str(new["call"] or "").strip().upper()
        if c and not CALL_RE.match(c):
            raise ValueError(tr("Tarkista kutsu"))
        out["call"] = c
    if "near_km" in new:
        try:
            km = int(new["near_km"])
        except (TypeError, ValueError):
            km = -1
        if km not in NEAR_KM:
            raise ValueError(tr("Virheellinen valinta"))
        out["near_km"] = km
    if "need_by" in new:
        if new["need_by"] not in ("worked", "confirmed"):
            raise ValueError(tr("Virheellinen valinta"))
        out["need_by"] = new["need_by"]
    return out


@functools.lru_cache(maxsize=8192)
def _pos(call: str):
    return call_latlon(call)


class Needs:
    """Omasta lokista: mitkä maat, bandit ja lajit on jo pidetty (tai vahvistettu) ja mitkä asemat on jo pidetty."""

    def __init__(self, db, by: str = "worked"):
        self.dx: dict[int, set] = {}          # maa → {(bandi, laji)}
        self.calls: dict[str, set] = {}
        self.n = 0
        cols = "call, band, mode, submode, dxcc, card_rcvd, qsl_lotw, qsl_eqsl, qsl_qrz"
        for r in db.execute(f"SELECT {cols} FROM qsos WHERE COALESCE(prop_mode,'') NOT IN ('INTERNET','RPT','ECH','SAT')"):
            self.n += 1
            k = (r["band"] or "", mode_class(r["mode"], r["submode"]))
            self.calls.setdefault(base_call(r["call"]), set()).add(k)
            if by == "confirmed" and not (r["card_rcvd"] or r["qsl_lotw"] or r["qsl_eqsl"] or r["qsl_qrz"]):
                continue
            code = r["dxcc"] or dxcc.lookup(r["call"])
            if code:
                self.dx.setdefault(code, set()).add(k)

    def need(self, code, band: str, cls: str) -> str:
        """dxcc = uusi maa, band = uusi bandi, mode = uusi laji (puhe, CW, digi) tai "" = ei uutta."""
        if not self.n or not code:
            return ""
        have = self.dx.get(code)
        if not have:
            return "dxcc"
        return "band" if all(b != band for b, _ in have) else "mode" if all(c != cls for _, c in have) else ""

    def dupe(self, call: str, band: str, cls: str) -> bool:
        return (band, cls) in self.calls.get(base_call(call), ())


class HfSpots:
    def __init__(self, mon, demo: bool = False):
        self.mon, self.demo = mon, demo
        self.spots: dict[tuple, dict] = {}
        self.cluster = Cluster(self._on_line, lambda: setattr(mon, "dirty", True))
        self.rev = 0
        self._pushed = self._sent = 0.0
        self._replies: list[str] | None = None
        self._need: Needs | None = None
        self._need_key = None
        self._alerted: dict = {}
        self._km: dict = {}
        self._km_home = None

    # ---------------- asetukset ----------------
    @property
    def cfg(self) -> dict:
        return self.mon.cfg["hf"]

    def home(self):
        loc = self.mon.cfg["services"]["location"]
        return (loc["lat"], loc["lon"]) if loc.get("lat") is not None else None

    def my_call(self) -> str:
        try:
            return self.mon.qso.my_call() or ""
        except Exception:  # noqa: BLE001
            return ""

    def login_call(self) -> str:
        return self.cfg.get("call") or self.my_call()

    def node(self) -> tuple[str, str, int]:
        c = self.cfg
        if c.get("node") == "own" and c.get("host"):
            return c["host"], c["host"], int(c.get("port") or 7300)
        n = NODE.get(c.get("node") or "") or NODE[default_node(self.home())]
        return n[1], n[2], n[3]

    def reconfigure(self):
        self._need_key = None
        if not self.cfg.get("enabled"):
            self.spots.clear()
        self.cluster.drop()

    # ---------------- lähteet ----------------
    def _dist(self, by: str, pos) -> int | None:
        """Kuulijan etäisyys kotoa (km); klusterin ja RBN:n kuulijalla maan tai kutsualueen tarkkuus."""
        home = self.home()
        if home != self._km_home:
            self._km, self._km_home = {}, home
        if not home:
            return None
        if pos:
            return round(dist_bearing(home, pos)[0])
        if by not in self._km:
            p = _pos(by)
            self._km[by] = round(dist_bearing(home, p)[0]) if p else None
            if len(self._km) > 8000:
                self._km.clear()
        return self._km.get(by)

    def add(self, call: str, khz: float, md: str, cls: str, by: str, t: float, src: str, pos=None, snr=None, cmt: str = "", tx=None,
            grid: str = "", audio: bool = False, ref: dict | None = None) -> dict | None:
        """Yksi havainto listaan. Palauttaa rivin tai None (väärä bandi, oma kutsu, liian vanha)."""
        now = time.time()
        band = band_of(None, khz * 1000)
        if band not in HF_LIST or t < now - KEEP_S or not ham_like(call) or call.endswith("/B") or base_call(call) == self.my_call():
            return None
        k = (call, band, cls)
        s = self.spots.get(k)
        if s is None:
            if len(self.spots) >= MAX_SPOTS:
                self.prune(now, force=True)
            s = self.spots[k] = {"call": call, "band": band, "cls": cls, "t": 0.0, "khz": khz, "md": md, "tune": khz, "tx": None, "cmt": "", "by": {},
                                 "src": set(), "grid": "", "ref": None}
        s["src"].add(src)
        if ref:
            s["ref"] = ref
        if grid and len(grid) >= len(s["grid"]):
            s["grid"] = grid[:6].upper()
        if t >= s["t"]:
            if abs(khz - s["khz"]) > 1:         # asema vaihtoi taajuutta: vanha kommentti ja split eivät enää päde
                s["cmt"], s["tx"] = "", None
            s.update(t=t, khz=khz, md=md if md not in ("SSB", "DATA") or s["md"] in ("SSB", "DATA") else s["md"], tune=dial_khz(khz, md, audio) if cls == "DG" else khz)
            if cmt:
                s["cmt"], s["tx"] = cmt, tx
        old = s["by"].get(by)
        if not old or t >= old[0]:
            s["by"][by] = (t, self._dist(by, pos), snr, src)
            if len(s["by"]) > MAX_BY:
                far = max(s["by"], key=lambda b: (s["by"][b][1] is None, s["by"][b][1] or 0))
                del s["by"][far]
        self._note(s, now)
        return s

    def _note(self, s: dict, now: float):
        self.rev += 1
        if now - self._pushed > 5:
            self._pushed = now
            self.mon.dirty = True
        if (self.cfg.get("alert_dxcc") or self.cfg.get("alert_band")) and now - s["t"] < ALERT_AGE and self._near(s):
            self._alert(s, now)

    def _on_line(self, line: str):
        sp = parse_spot(line)
        if not sp:
            if self._replies is not None and line.strip():
                self._replies.append(line.strip()[:200])
            return
        if self._replies is not None and base_call(sp["by"]) == base_call(self.login_call().split("-")[0]):
            self._replies.append("OK")
        if sp["skimmer"] and self.rbn_direct():
            return                               # samat skimmerit tulevat jo suoraan RBN:stä
        md, cls = mode_of(sp["khz"], sp["cmt"])
        if sp["skimmer"] and cls == "PH":
            return
        self.add(sp["call"], sp["khz"], md, cls, sp["by"], sp["t"], "rbn" if sp["skimmer"] else "dx", cmt="" if sp["skimmer"] else sp["cmt"],
                 tx=split_khz(sp["khz"], sp["cmt"], cls), pos=loc_latlon(sp["grid"]) if sp["grid"] else None)

    def rbn_direct(self) -> bool:
        p = self.mon.cfg.get("propagation") or {}
        return bool(p.get("enabled") and p.get("rbn", True))

    def rbn(self, sp: dict):
        """RBN-rivi Radiosään yhteydestä (propagation.parse_rbn)."""
        if self.cfg.get("enabled"):
            self.add(sp["dx"], sp["khz"], sp["md"], mode_class(sp["md"]), sp["skimmer"], sp["t"], "rbn", snr=sp.get("rp"))

    def heard(self, s: dict):
        """PSK Reporterin tai WSJT-X:n raportti, jossa oma ruutu tai oma asema on kuulija."""
        if self.cfg.get("enabled") and s.get("f"):
            r = self.add(s["sc"], s["f"] / 1000, s["md"], mode_class("SSB" if s["md"] == "FREEDV" else s["md"]), s["rc"], s["t"], s["src"], pos=s["r"], snr=s["rp"],
                     grid=s.get("sl") or "", audio=s["src"] in ("pskr", "wsjtx", "sdr"))
            if r is not None and s["src"] in ("wsjtx", "sdr"):
                r["cq"] = s["t"] if s.get("cq") else 0 if r["t"] == s["t"] else r.get("cq", 0)

    def _merge_act(self):
        """Käynnissä olevat POTA- ja WWFF-aktivoinnit listaan; kohde näkyy samalla rivillä kuin muut havainnot."""
        act = getattr(self.mon, "act", None)
        if not act or not (self.mon.cfg.get("activations") or {}).get("enabled"):
            return
        now = time.time()
        for a in act.spots:
            khz, md = a.get("khz"), str(a.get("mode") or "").upper()
            if not khz or a.get("band") not in HF_LIST or a["time"] < now - KEEP_S:
                continue
            name, cls = mode_of(khz, md)
            by = str(a.get("spotter") or "").upper().split("-")[0]
            ref = {"prog": a["prog"], "ref": a["ref"], "name": (a.get("name") or "")[:60]}
            s = self.spots.get((a["call"], a["band"], cls))
            if s and s["ref"] and s["ref"]["ref"] == a["ref"] and s["t"] >= a["time"]:
                continue
            # oma ilmoitus kertoo paikan ja taajuuden, ei sitä, että asema kuuluu jossakin
            self.add(a["call"], khz, name, cls, by if ham_like(by) and base_call(by) != base_call(a["call"]) else "", a["time"], a["prog"], ref=ref)

    # ---------------- lista ----------------
    def _near(self, s: dict) -> bool:
        lim = self.cfg.get("near_km")
        return any(b and (not lim or (v[1] is not None and v[1] <= lim)) for b, v in s["by"].items())

    def needs(self) -> Needs:
        q = self.mon.qso
        k = (q.rev, self.cfg.get("need_by"))
        if self._need is None or self._need_key != k:
            self._need, self._need_key = Needs(q.db, self.cfg.get("need_by") or "worked"), k
        return self._need

    def prune(self, now: float | None = None, force: bool = False):
        cut = (now or time.time()) - KEEP_S
        for k in [k for k, s in self.spots.items() if s["t"] < cut]:
            del self.spots[k]
        if force and len(self.spots) >= MAX_SPOTS:
            for k, _ in sorted(self.spots.items(), key=lambda kv: kv[1]["t"])[:MAX_SPOTS // 4]:
                del self.spots[k]

    def query(self, minutes: int = 30, cls=(), bands=(), near: bool = True, need: bool = False, text: str = "") -> dict:
        now = time.time()
        self._merge_act()
        cut, nd, home, lim = now - minutes * 60, self.needs(), self.home(), self.cfg.get("near_km")
        watch = {str(x).upper() for x in (self.mon.cfg.get("watch") or {}).get("list") or []}
        text = (text or "").strip().upper()
        rows, matrix, n_need, n_all = [], {}, 0, 0
        for s in self.spots.values():
            if s["t"] < cut:
                continue
            by = [(b, *v) for b, v in s["by"].items() if b and v[0] >= cut]
            close = [x for x in by if not lim or (x[2] is not None and x[2] <= lim)]
            n_all += 1
            if near and not close:
                continue
            code = dxcc.lookup(s["call"])
            nn = nd.need(code, s["band"], s["cls"])
            m = matrix.setdefault(s["band"], {c: 0 for c in CLASSES} | {"need": 0})
            m[s["cls"]] += 1
            if nn:
                m["need"] += 1
                n_need += 1
            info = dxcc.entity(code) if code else None
            if (cls and s["cls"] not in cls) or (bands and s["band"] not in bands) or (need and not nn):
                continue
            if text and text not in s["call"] and text not in ((info or {}).get("name") or "").upper() and text not in ((s["ref"] or {}).get("ref") or ""):
                continue
            rows.append((s, by, close, code, info, nn))
        rows.sort(key=lambda r: -r[0]["t"])
        out, wx = [], getattr(self.mon, "wsjtx", None)
        for s, by, close, _code, info, nn in rows[:MAX_ROWS]:
            best = min(close or by, key=lambda x: (x[2] is None, x[2] or 0), default=None)
            pos = loc_latlon(s["grid"]) if s["grid"] else _pos(s["call"])
            km, az = dist_bearing(home, pos) if home and pos else (None, None)
            split = s["tx"] if s["tx"] and s["cls"] != "DG" else None
            out.append({"call": s["call"], "band": s["band"], "cls": s["cls"], "md": s["md"], "khz": round(s["khz"], 2), "t": s["t"], "cmt": s["cmt"],
                        "name": (info or {}).get("name", ""), "flag": (info or {}).get("flag", ""), "cont": (info or {}).get("cont", ""),
                        "km": round(km) if km is not None else None, "az": round(az) if az is not None else None, "exact": bool(s["grid"]),
                        "by": {"call": best[0], "km": best[2], "snr": best[3], "src": best[4]} if best else None, "n": len(by), "near": len(close),
                        "need": nn, "dupe": nd.dupe(s["call"], s["band"], s["cls"]), "friend": base_call(s["call"]) in watch, "src": sorted(s["src"]),
                        "ref": s["ref"], "split": split, "cq": now - s.get("cq", 0) < 120, "own": bool({"wsjtx", "sdr"} & {x[4] for x in by}),
                        "reply": bool(wx is not None and s["cls"] == "DG" and wx.can_reply(s["call"], s["band"])), "tune": {"hz": round(s["tune"] * 1000), "m": s["md"], **({"tx": round(split * 1000)} if split else {})}})
        return {"rows": out, "total": len(rows), "all": n_all, "matrix": {b: matrix[b] for b in HF_LIST if b in matrix}, "need": n_need, "log": nd.n,
                "home": bool(home), "near_km": lim, "now": now}

    # ---------------- hälytys ----------------
    def _alert(self, s: dict, now: float):
        code = dxcc.lookup(s["call"])
        nn = self.needs().need(code, s["band"], s["cls"])
        if not ((nn == "dxcc" and self.cfg.get("alert_dxcc")) or (nn == "band" and self.cfg.get("alert_band"))):
            return
        key = (code, s["band"] if nn == "band" else "")
        if now - self._alerted.get(key, 0) < ALERT_HOLD or sum(1 for t in self._alerted.values() if now - t < 3600) >= ALERT_HOUR:
            return
        self._alerted[key] = now
        name, mhz = (dxcc.entity(code) or {}).get("name", ""), f"{s['khz'] / 1000:.3f}"
        title = tr("Uusi maa kuuluu: {c} ({n})", c=s["call"], n=name) if nn == "dxcc" else tr("Uusi bandi kuuluu: {c} ({n}) {b}", c=s["call"], n=name, b=s["band"])
        from .tropo import push_alert
        push_alert(self.mon, title, f"{num(s['khz'] / 1000, 3)} MHz {s['md']}", f"{s['call']} {name} {mhz} {s['md']}"[:60] if self.cfg.get("sms") else None, service="hf", service_title="HF")

    # ---------------- oma spotti ----------------
    async def send_spot(self, khz: float, call: str, comment: str = "") -> str:
        """Lähettää spotin klusteriin (vain käyttäjän painikkeesta). Palauttaa solmun vastauksen."""
        call, comment = str(call or "").strip().upper(), " ".join(re.sub(r"[^\x20-\x7e]", "", str(comment or "")).split())[:30]
        if not re.fullmatch(r"[A-Z0-9/]{3,14}", call) or not ham_like(call):
            raise ValueError(tr("Tarkista kutsu"))
        if band_of(None, khz * 1000) not in HF_LIST:
            raise ValueError(tr("Taajuuden pitää olla amatöörialueella 1,8–54 MHz"))
        if base_call(call) == self.my_call():
            raise ValueError(tr("Omaa kutsua ei ilmoiteta klusteriin"))
        if not self.cluster.state["connected"]:
            raise ValueError(tr("DX-klusteriin ei ole yhteyttä"))
        if time.time() - self._sent < SPOT_GAP:
            raise ValueError(tr("Odota hetki ennen seuraavaa ilmoitusta"))
        self._sent = time.time()
        self._replies = []
        try:
            await self.cluster.send(f"DX {khz:.1f} {call} {comment}".strip())
            for _ in range(20):
                await asyncio.sleep(0.25)
                if "OK" in self._replies:
                    return "OK"
            log.info("DX-klusterin vastaus spottiin: %s", self._replies[:3])
            return " ".join(self._replies[:3])[:240]
        finally:
            self._replies = None

    # ---------------- yhteys ----------------
    async def run(self):
        delay = RETRY_MIN
        while True:
            self.cluster.wake.clear()
            wait = 60.0
            st = self.cluster.state
            if self.cfg.get("enabled") and self.demo:
                self._demo_tick()
                st.update(ok=True, error=None, connected=True, node=self.node()[0], since=st["since"] or time.time(), last=time.time())
                wait = 20
            elif self.cfg.get("enabled"):
                call = st["login"] = self.login_call()
                if not call:
                    st.update(ok=False, error=tr("Aseta oma kutsu (Lokit → Asetukset)"), connected=False)
                    self.mon.dirty = True
                else:
                    label, host, port = self.node()
                    st["call"] = call.split("-")[0]
                    t0 = time.time()
                    try:
                        await self.cluster.once(host, port, call, label)
                        delay, wait = RETRY_MIN, 0.5
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:  # noqa: BLE001
                        from .messaging import friendly_error
                        if time.time() - t0 > 600:
                            delay = RETRY_MIN
                        dead = isinstance(e, asyncio.TimeoutError) or (isinstance(e, OSError) and bool(e.errno))
                        st.update(ok=False, error=str(e) if isinstance(e, Refused) else tr("Solmu ei vastaa") if dead else friendly_error(e), connected=False, node=label)
                        self.mon.dirty = True
                        logquiet.fail(log, "DX-klusteri", logging.INFO, "DX-klusteri %s: %s", label, e)
                        wait = RETRY_MAX if isinstance(e, Refused) else delay
                        delay = min(RETRY_MAX, delay * 2)
            elif st["connected"] or st["ok"] is not None:
                st.update(ok=None, error=None, connected=False, since=None, last=None)
                self.mon.dirty = True
            self.prune()
            try:
                await asyncio.wait_for(self.cluster.wake.wait(), wait)
            except asyncio.TimeoutError:
                pass

    def snapshot(self) -> dict:
        st = self.cluster.state
        return {"enabled": bool(self.cfg.get("enabled")), "n": len(self.spots), "rev": self.rev, "ok": st["ok"], "error": st["error"], "connected": st["connected"],
                "node": self.node()[0], "since": st["since"], "last": st["last"], "call": self.login_call()}

    def nodes(self) -> list[dict]:
        return [{"id": n[0], "name": n[1], "host": n[2], "port": n[3], "auto": n[0] == default_node(self.home())} for n in NODES]

    # ---------------- demo ----------------
    def _demo_tick(self):
        rnd, now, first = random.Random(), time.time(), not self.spots
        hum = [("VK9XY", 14195.0, "CQ UP 5"), ("K1ABC", 14205.0, "59 in Helsinki"), ("JA1XYZ", 21295.0, "SSB"), ("PY2GHI", 28495.0, "strong"), ("G4STU", 7130.0, ""),
               ("ZS6JKL", 18145.0, "SSB QRV"), ("EA8PQR", 28510.0, ""), ("DL1VWX", 3730.0, "net"), ("VP8LP", 21260.0, "QSX 21265"), ("ZL2AAA", 14240.0, "LP"),
               ("W1AW", 7047.5, "FT4"), ("TF3ZZ", 14260.0, "IOTA EU-021")]
        bys = ["OH2XX", "OH6BG", "SM5EFG", "ES2HIJ", "K3LR", "DL8LAS", "LA1ZZZ"]
        for call, khz, cmt in hum if first else rnd.sample(hum, 2):
            md, cls = mode_of(khz, cmt)
            self.add(call, khz, md, cls, rnd.choice(bys), now - rnd.uniform(0, 1500 if first else 30), "dx", cmt=cmt, tx=split_khz(khz, cmt, cls))
        for call, khz in (("OK1ABC", 7012.3), ("UA9YZA", 14021.0), ("VE3TUV", 14031.5), ("4X1WXY", 10112.0), ("W6MNO", 21024.0), ("LZ1QQ", 3522.0)):
            if first or rnd.random() < 0.3:
                self.add(call, khz, "CW", "CW", rnd.choice(bys), now - rnd.uniform(0, 900 if first else 30), "rbn", snr=rnd.randint(4, 32))
        for call, khz, grid in (("HL1ZAB", 14075.2, "PM37"), ("LU1BCD", 28075.6, "GF05"), ("EI2CDE", 10137.1, "IO63"), ("SP2QRS", 3574.0, "JO94"), ("5R8UI", 21075.3, "LH31")):
            if first or rnd.random() < 0.4:
                self.add(call, khz, "FT8", "DG", "OH2XA", now - rnd.uniform(0, 600 if first else 30), "pskr", pos=self.home() or (60.2, 24.9), snr=rnd.randint(-21, 5), grid=grid, audio=True)
