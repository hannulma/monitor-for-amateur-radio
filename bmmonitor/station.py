"""Oma APRS-asema: sijaintimajakka ja iGate (radiolla kuullut paketit APRS-IS:ään).

Majakka lähettää kotisijainnin radiolla (ensimmäinen radio, jolle lähetys on sallittu), APRS-IS:ään tai molempiin.
iGate välittää radiolla kuullut paketit ohjelman omalla APRS-IS-yhteydellä (passcode tarvitaan) muodossa
LÄHETTÄJÄ>KOHDE,POLKU,qAR,IGATE:data. Ei välitetä: NOGATE/RFONLY/TCPIP/TCPXX polussa, kolmannen osapuolen
paketteja (}), omia, kyselyjä (?), rikkinäisiä eikä samaa pakettia uudelleen 30 sekunnin sisällä
(APRS-IS:n iGate-ohjeet, aprs-is.net/IGating.aspx). APRS-IS:stä radioon ei välitetä mitään.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time

from . import hamcall
from .i18n import tr

log = logging.getLogger("bmmonitor.station")

DEFAULT_BEACON = {"enabled": False, "call": "", "symbol": "/-", "comment": "", "interval": 30, "path": "WIDE2-1",
                  "route": "rf", "precision": "exact",
                  # tilaviesti (APRS status '>'): pois / oma teksti / radion taajuus ({freq} {mode} radion ohjauksesta)
                  "status": "off", "status_text": "QRV {freq} {mode}", "status_interval": 30}
STATUS_KINDS = ("off", "text", "freq")
STATUS_INTERVALS = (10, 15, 30, 60, 120)
STATUS_MAX = 62                  # APRS status ilman aikaleimaa: enintään 62 merkkiä
STATUS_CHANGE_GAP = 120          # s: taajuuden vaihtuessa uusi tilaviesti aikaisintaan näin pian edellisestä
DEFAULT_IGATE = {"enabled": False}
PATHS = ("", "WIDE1-1", "WIDE2-1", "WIDE1-1,WIDE2-1")
ROUTES = ("rf", "is", "both")
PRECISION = {"exact": 0, "200m": 2, "2km": 3, "20km": 4}     # APRS:n sijaintiepätarkkuus (numeroita lopusta tyhjiksi)
SYMBOL_RE = re.compile(r"^[/\\A-Z0-9][!-~]$")
CALL_RE = re.compile(r"^[A-Z0-9]{1,6}(-([0-9]|1[0-5]))?$")
NO_GATE = re.compile(r"^(TCPIP|TCPXX|NOGATE|RFONLY)\*?$", re.I)
DUP_SECS = 30
MIN_INTERVAL_RF = 10            # min (RF-majakka ei tiheämmin)


def normalize_beacon(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_BEACON, **(old or {})}
    if "enabled" in new:
        out["enabled"] = bool(new["enabled"])
    if "call" in new:
        c = str(new["call"] or "").strip().upper()
        if c and not CALL_RE.match(c):
            raise ValueError(tr("Virheellinen kutsu: {x}", x=c))
        out["call"] = c
    if "symbol" in new:
        sym = str(new["symbol"] or "/-")
        if not SYMBOL_RE.match(sym):
            raise ValueError(tr("Virheellinen arvo: {x}", x=sym))
        out["symbol"] = sym
    if "comment" in new:
        cm = re.sub(r"[\x00-\x1f|~]", "", str(new["comment"] or "")).strip()
        out["comment"] = cm[:40]
    if "interval" in new:
        try:
            v = int(new["interval"])
        except (TypeError, ValueError):
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["interval"])) from None
        if not MIN_INTERVAL_RF <= v <= 240:
            raise ValueError(tr("Arvon pitää olla {a}–{b}", a=MIN_INTERVAL_RF, b=240))
        out["interval"] = v
    if "status" in new:
        if new["status"] not in STATUS_KINDS:
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["status"]))
        out["status"] = new["status"]
    if "status_text" in new:
        t = re.sub(r"[\x00-\x1f|~]", "", re.sub(r"\s+", " ", str(new["status_text"] or ""))).strip()
        if len(t) > STATUS_MAX:
            raise ValueError(tr("Tilaviesti on liian pitkä (enintään {n} merkkiä)", n=STATUS_MAX))
        out["status_text"] = t
    if "status_interval" in new:
        try:
            v = int(new["status_interval"])
        except (TypeError, ValueError):
            v = 0
        if v not in STATUS_INTERVALS:
            raise ValueError(tr("Sallitut arvot: {v}", v=", ".join(map(str, STATUS_INTERVALS))))
        out["status_interval"] = v
    for k, allowed in (("path", PATHS), ("route", ROUTES), ("precision", tuple(PRECISION))):
        if k in new:
            v = str(new[k] or "")
            if v not in allowed:
                raise ValueError(tr("Virheellinen arvo: {x}", x=v))
            out[k] = v
    return out


def normalize_igate(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_IGATE, **(old or {})}
    if "enabled" in new:
        out["enabled"] = bool(new["enabled"])
    return out


def _dm(v: float, width: int, pos: str, neg: str, ambiguity: int) -> str:
    h = pos if v >= 0 else neg
    v = abs(v)
    deg = int(v)
    mins = round((v - deg) * 60, 2)
    if mins >= 60:
        deg, mins = deg + 1, 0.0
    s = f"{deg:0{width}d}{mins:05.2f}"
    if ambiguity:            # numerot lopusta välilyönneiksi: 1 = 0,01', 2 = 0,1', 3 = 1', 4 = 10'
        digits = [i for i, ch in enumerate(s) if ch.isdigit()][-ambiguity:]
        s = "".join(" " if i in digits else ch for i, ch in enumerate(s))
    return s + h


def position_info(lat: float, lon: float, symbol: str, comment: str = "", precision: str = "exact") -> str:
    """APRS-sijainti ilman aikaleimaa, viestikykyinen asema ('='): =DDMM.mmN/DDDMM.mmE-kommentti."""
    amb = PRECISION.get(precision, 0)
    return f"={_dm(lat, 2, 'N', 'S', amb)}{symbol[0]}{_dm(lon, 3, 'E', 'W', amb)}{symbol[1]}{comment}"


def gate_line(p: dict, login: str) -> str | None:
    """Radiolla kuultu paketti (aprsrx.parse_ax25) → APRS-IS-rivi tai None, jos sitä ei välitetä."""
    src, dest, info = p.get("src") or "", p.get("dest") or "", p.get("info") or b""
    if not src or not dest or not info:
        return None
    if src.upper() == login.upper():
        return None                                     # oma paketti
    if any(NO_GATE.match(c) for c, _ in p.get("path") or []):
        return None
    if info[:1] in (b"}", b"?"):                        # kolmas osapuoli tai yleiskysely
        return None
    info = info.split(b"\r")[0].split(b"\n")[0]
    if not info or b"\x00" in info:
        return None
    try:
        text = info.decode("utf-8")
    except UnicodeDecodeError:
        text = info.decode("latin-1")
    path = ",".join(c + ("*" if h else "") for c, h in p.get("path") or [])
    return f"{src}>{dest}{',' + path if path else ''},qAR,{login}:{text}"


def fmt_freq(hz) -> str:
    """Taajuus tilaviestiin: 144.800MHz (kHz-tarkkuus; HF-taajuuksilla 14.074MHz)."""
    return f"{float(hz) / 1e6:.3f}MHz"


def status_text(template: str, freq_hz=None, mode: str = "", call: str = "") -> str:
    """Tilaviestin teksti mallista: {freq} {mode} {call}. Puuttuva arvo poistetaan, ylimääräiset välit tiivistetään."""
    t = str(template or "")
    t = t.replace("{freq}", fmt_freq(freq_hz) if freq_hz else "").replace("{mode}", (mode or "").strip())
    t = t.replace("{call}", call or "")
    t = re.sub(r"[\x00-\x1f|~]", "", re.sub(r"\s+", " ", t))
    return re.sub(" +", " ", t).strip()[:STATUS_MAX]


class Station:
    def __init__(self, mon):
        self.mon = mon
        self.recent: dict[tuple, float] = {}
        self.status = {"beacon_at": None, "beacon_error": None, "beacon_next": None,
                       "status_at": None, "status_error": None, "status_next": None, "status_sent": "",
                       "gated": 0, "skipped": 0, "rejected": 0, "rejected_calls": [], "gate_at": None, "gate_error": None}
        self.wake = asyncio.Event()

    @property
    def beacon(self) -> dict:
        return self.mon.cfg["aprsrx"].get("beacon") or DEFAULT_BEACON

    @property
    def igate(self) -> dict:
        return self.mon.cfg["aprsrx"].get("igate") or DEFAULT_IGATE

    def login(self) -> str:
        return (self.mon.cfg["messaging"].get("login") or "").upper()

    def beacon_call(self) -> str:
        b = self.beacon
        return (b.get("call") or self.login() or "").upper()

    def reconfigure(self):
        self.wake.set()

    # ---------------- iGate ----------------
    def gate(self, p: dict, now: float | None = None):
        """Kutsutaan jokaisesta radiolla kuullusta paketista (aprsrx.handle_frame)."""
        if not self.igate.get("enabled"):
            return
        now = now or time.time()
        a = self.mon.hub.aprs
        login = self.login()
        if not login or not a.connected or a.verified is not True:
            self.status["gate_error"] = tr("iGate odottaa APRS-IS-yhteyttä (tunnus ja passcode)")
            return
        self.status["gate_error"] = None
        why = hamcall.check(p.get("src") or "")
        if why:                                         # vain radioamatöörikutsut verkkoon (esim. ei Q5VAN-7)
            self._reject(p.get("src") or "?", why, now)
            return
        line = gate_line(p, login)
        if line is None:
            self.status["skipped"] += 1
            return
        key = (p["src"], p["dest"], p["info"])
        if now - self.recent.get(key, 0) < DUP_SECS:
            self.status["skipped"] += 1
            return
        self.recent[key] = now
        if len(self.recent) > 1000:
            self.recent = {k: t for k, t in self.recent.items() if now - t < DUP_SECS}
        try:
            a.queue.put_nowait(("gate", line))
        except Exception as e:  # noqa: BLE001
            self.status["gate_error"] = str(e)
            return
        self.status["gated"] += 1
        self.status["gate_at"] = now

    def _reject(self, call: str, why: str, now: float):
        self.status["rejected"] = self.status.get("rejected", 0) + 1
        lst = self.status.setdefault("rejected_calls", [])
        for r in lst:
            if r["call"] == call:
                r["n"] += 1
                r["last"] = now
                break
        else:
            lst.append({"call": call[:12], "why": tr(why), "n": 1, "last": now})
        lst.sort(key=lambda r: -r["last"])
        del lst[20:]

    # ---------------- majakka ----------------
    def beacon_packet(self) -> tuple[str, str]:
        loc = self.mon.cfg["services"]["location"]
        if loc.get("lat") is None:
            raise ValueError(tr("Aseta kotisijainti (Palvelut → Sijainti) majakkaa varten"))
        call = self.beacon_call()
        if not call or not CALL_RE.match(call):
            raise ValueError(tr("Aseta majakan kutsu tai APRS-IS-tunnus"))
        b = self.beacon
        return call, position_info(float(loc["lat"]), float(loc["lon"]), b.get("symbol") or "/-",
                                   b.get("comment") or "", b.get("precision") or "exact")

    def send_beacon(self) -> str:
        call, info = self.beacon_packet()
        sent, errors = self._send(call, info)
        self.status["beacon_error"] = "; ".join(errors) or None
        if not sent:
            raise ConnectionError(self.status["beacon_error"] or tr("Majakkaa ei lähetetty"))
        self.status["beacon_at"] = time.time()
        log.info("Majakka %s (%s): %s", call, ", ".join(sent), info)
        self.mon.touch()
        return ", ".join(sent)

    # ---------------- tilaviesti ----------------
    def rig_now(self) -> tuple[float | None, str]:
        """Radion taajuus ja moodi radion ohjauksesta (ensimmäinen vastaava radio, lähetysradio ensin)."""
        rx = getattr(self.mon, "aprsrx", None)
        if rx is None:
            return None, ""
        radios = sorted(self.mon.cfg["aprsrx"].get("radios") or [], key=lambda r: not r.get("tx"))
        for r in radios:
            st = (getattr(rx, "rig_state", {}) or {}).get(r.get("id")) or {}
            if st.get("ok") and st.get("hz"):
                return st["hz"], st.get("mode") or ""
        return None, ""

    def status_now(self) -> str:
        b = self.beacon
        kind = b.get("status") or "off"
        if kind == "off":
            raise ValueError(tr("Tilaviesti on pois päältä"))
        hz, mode = self.rig_now()
        if kind == "freq" and not hz:
            raise ValueError(tr("Radion taajuutta ei saatu (radion ohjaus)"))
        text = status_text(b.get("status_text") or "", hz, mode, self.beacon_call())
        if not text:
            raise ValueError(tr("Tilaviestin teksti puuttuu"))
        return text

    def send_status(self) -> str:
        call = self.beacon_call()
        if not call or not CALL_RE.match(call):
            raise ValueError(tr("Aseta majakan kutsu tai APRS-IS-tunnus"))
        text = self.status_now()
        sent, errors = self._send(call, ">" + text)
        self.status["status_error"] = "; ".join(errors) or None
        if not sent:
            raise ConnectionError(self.status["status_error"] or tr("Tilaviestiä ei lähetetty"))
        self.status["status_at"], self.status["status_sent"] = time.time(), text
        log.info("Tilaviesti %s (%s): %s", call, ", ".join(sent), text)
        self.mon.touch()
        return ", ".join(sent)

    def _send(self, call: str, info: str) -> tuple[list[str], list[str]]:
        from .messaging import TOCALL
        b, sent = self.beacon, []
        route = b.get("route") or "rf"
        errors = []
        if route in ("rf", "both"):
            try:
                path = [x for x in (b.get("path") or "").split(",") if x]
                self.mon.aprsrx.transmit(call, TOCALL, path, info.encode("utf-8"))
                sent.append(tr("radiolla"))
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))
        if route in ("is", "both"):
            a = self.mon.hub.aprs
            if a.connected and a.verified is True:
                a.queue.put_nowait(("raw", f"{call}>{TOCALL},TCPIP*:{info}"))
                sent.append("APRS-IS")
            else:
                errors.append(tr("APRS-IS-yhteys ei ole auki (tunnus ja passcode)"))
        return sent, errors

    async def run(self):
        await asyncio.sleep(30)                  # radiot ja APRS-IS ehtivät yhdistää
        while True:
            b = self.beacon
            wait = 60.0
            if b.get("enabled"):
                last = self.status["beacon_at"] or 0
                due = last + int(b.get("interval") or 30) * 60
                if time.time() >= due:
                    try:
                        self.send_beacon()
                        due = time.time() + int(b.get("interval") or 30) * 60
                    except Exception as e:  # noqa: BLE001
                        self.status["beacon_error"] = str(e)
                        due = time.time() + 300            # uusi yritys 5 min päästä
                self.status["beacon_next"] = due
                wait = max(5.0, min(300.0, due - time.time()))
            else:
                self.status["beacon_next"] = None
            wait = min(wait, self._status_tick())
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), wait)
            except asyncio.TimeoutError:
                pass

    def _status_tick(self) -> float:
        """Tilaviesti välin mukaan; radion taajuuden vaihtuessa uusi viesti aikaisintaan STATUS_CHANGE_GAP:n kuluttua."""
        b = self.beacon
        if (b.get("status") or "off") == "off":
            self.status["status_next"] = None
            return 60.0
        now = time.time()
        last = self.status["status_at"] or 0
        due = last + int(b.get("status_interval") or 30) * 60
        try:
            text = self.status_now()
        except ValueError as e:
            self.status["status_error"] = str(e)
            text = None
        if text and last and text != self.status["status_sent"]:
            due = min(due, last + STATUS_CHANGE_GAP)
        if not text:
            self.status["status_next"] = None
            return 60.0
        if now >= due:
            try:
                self.send_status()
                due = time.time() + int(b.get("status_interval") or 30) * 60
            except Exception as e:  # noqa: BLE001
                self.status["status_error"] = str(e)
                due = time.time() + 300
        self.status["status_next"] = due
        return max(5.0, min(60.0, due - time.time()))

    def snapshot(self) -> dict:
        return {**self.status, "beacon_call": self.beacon_call(), "igate_login": self.login()}
