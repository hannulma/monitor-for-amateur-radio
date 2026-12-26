"""Oma APRS-asema: sijaintimajakka ja iGate (radiolla kuullut paketit APRS-IS:ään).

Majakka lähettää kotisijainnin radiolla (ensimmäinen radio, jolle lähetys on sallittu), APRS-IS:ään tai molempiin.
iGate välittää radiolla kuullut paketit ohjelman omalla APRS-IS-yhteydellä (passcode tarvitaan) muodossa
LÄHETTÄJÄ>KOHDE,POLKU,qAR,IGATE:data. Ei välitetä: NOGATE/RFONLY/TCPIP/TCPXX polussa, kolmannen osapuolen
paketteja (}), omia, kyselyjä (?), rikkinäisiä eikä samaa pakettia uudelleen 30 sekunnin sisällä
(APRS-IS:n iGate-ohjeet, aprs-is.net/IGating.aspx). APRS-IS:stä radioon ei välitetä mitään.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path

from . import hamcall
from .aprsfreq import APRS_HZ, CTCSS, freq_text, ham_freq
from .aprsobj import OwnObjects
from .i18n import tr

log = logging.getLogger("bmmonitor.station")

DEFAULT_BEACON = {"enabled": False, "call": "", "symbol": "/-", "comment": "", "interval": 30, "path": "WIDE2-1",
                  "route": "rf", "precision": "exact",
                  # 0.34: sijainti kotisijainnista tai GPS:stä; GPS:llä halutessa SmartBeaconing (nopeus ja käännökset)
                  "pos_source": "home", "smart": False, "sb_fast_rate": 120, "sb_fast_speed": 90, "sb_slow_speed": 5,
                  # 0.52: kuuntelutaajuus kommentin alussa (145.500MHz): pois / kiinteä / radion taajuus
                  "freq": "off", "freq_mhz": "", "freq_tone": 0, "freq_rig": "",
                  # tilaviesti (APRS status '>'): pois / oma teksti / radion taajuus ({freq} {mode} radion ohjauksesta)
                  "status": "off", "status_text": "QRV {freq} {mode}", "status_interval": 30}
STATUS_KINDS = ("off", "text", "freq")
FREQ_KINDS = ("off", "fixed", "rig")
FREQ_FRESH = 300                 # s: radion taajuus kerrotaan vain, jos se on luettu näin äskettäin
COMMENT_MAX = 43                 # APRS 1.0.1: sijaintipaketin kommentti taajuus mukaan lukien
STATUS_INTERVALS = (10, 15, 30, 60, 120)
STATUS_MAX = 62                  # APRS status ilman aikaleimaa: enintään 62 merkkiä
STATUS_CHANGE_GAP = 120          # s: taajuuden vaihtuessa uusi tilaviesti aikaisintaan näin pian edellisestä
DEFAULT_IGATE = {"enabled": False,
                 # 0.31: APRS-IS → radio (vain viestit asemille, jotka on kuultu radiolla; oletus pois)
                 "is_rf": False, "sender_pos": True, "heard_min": 30, "heard_via": "direct", "rf_path": "", "max_per_min": 6,
                 # omat rajaukset kumpaankin suuntaan: estolista ja halutessa vain sallitut
                 "block": [], "allow": [], "allow_rf_is": False, "allow_is_rf": False}
HEARD_MINS = (10, 30, 60)
HEARD_VIA = ("direct", "digi")          # suoraan / myös yhden digin kautta
IS_RF_PATHS = ("", "WIDE1-1")
IS_RF_MAX = (2, 4, 6, 10)
IS_RF_PER_DEST = 3                      # samalle vastaanottajalle enintään näin monta / min
IS_RF_DELAY = 3.0                       # s: odotetaan, kuuluuko sama viesti myös radiolla (silloin ei välitetä)
POS_EVERY = 1800                        # s: lähettäjän sijainti radioon enintään kerran 30 min (viestin jälkeen)
POS_FRESH = 3600                        # s: vain tuore sijainti (lähettäjän oma paketti APRS-IS:stä)
POS_TYPES = "!=/@`'"                    # sijaintipaketit (ei objekteja, säätä tai tilaa)
IS_FILTER_MAX = 30                      # APRS-IS-suodattimeen enintään näin monta radiolla kuultua asemaa
PATTERN_RE = re.compile(r"^[A-Z0-9]{1,6}(-([0-9]{1,2}|\*))?\*?$")
PATHS = ("", "WIDE1-1", "WIDE2-1", "WIDE1-1,WIDE2-1")
ROUTES = ("rf", "is", "both")
PRECISION = {"exact": 0, "200m": 2, "2km": 3, "20km": 4}     # APRS:n sijaintiepätarkkuus (numeroita lopusta tyhjiksi)
SYMBOL_RE = re.compile(r"^[/\\A-Z0-9][!-~]$")
CALL_RE = re.compile(r"^[A-Z0-9]{1,6}(-([0-9]|1[0-5]))?$")
NO_GATE = re.compile(r"^(TCPIP|TCPXX|NOGATE|RFONLY)\*?$", re.I)

# Täydentävä toisto (fill-in-digipiitteri, 0.36): vain WIDE1-1 ensimmäisenä hyppynä (eli suoraan kuultu) ja oma kutsu
DEFAULT_DIGI = {"enabled": False, "delay": 5, "max_per_min": 20}
DIGI_DELAYS = (0, 2, 5, 10)             # s: viskoosi viive – jos toinen digi ehtii, ei toisteta
DIGI_MAX = (10, 20, 40)
DIGI_DUP = 30                           # s: samaa pakettia ei toisteta uudelleen
OWN_GATE_WAIT = 8                       # s: oman paketin iGate-välitys odottaa, viekö toinen iGate sen verkkoon
DIGI_MAX_PATH = 8                       # AX.25: enintään 8 digiä polussa


def normalize_digi(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_DIGI, **(old or {})}
    if "enabled" in new:
        out["enabled"] = bool(new["enabled"])
    for k, allowed in (("delay", DIGI_DELAYS), ("max_per_min", DIGI_MAX)):
        if k in new:
            try:
                v = int(new[k])
            except (TypeError, ValueError):
                raise ValueError(tr("Virheellinen arvo: {x}", x=new[k])) from None
            if v not in allowed:
                raise ValueError(tr("Virheellinen arvo: {x}", x=v))
            out[k] = v
    return out


def digi_path(path: list[tuple[str, bool]], mycall: str) -> list[str] | None:
    """Toistettavan paketin uusi polku tai None. Toistetaan, kun ensimmäinen käyttämätön hyppy on
    - WIDE1-1 polun ensimmäisenä (paketti kuultiin suoraan lähettäjältä): WIDE1-1 → OMAKUTSU*,WIDE1*
    - oma kutsu (suora reititys digin kautta): OMAKUTSU → OMAKUTSU*"""
    me = mycall.upper()
    i = next((k for k, (_, used) in enumerate(path) if not used), None)
    if i is None:
        return None
    hop = path[i][0].upper()
    rest = [c + ("*" if h else "") for c, h in path]
    if hop == me:
        out = rest[:i] + [me + "*"] + rest[i + 1:]
    elif hop == "WIDE1-1" and i == 0:
        out = [me + "*", "WIDE1*"] + rest[1:]
    else:
        return None
    return out if len(out) <= DIGI_MAX_PATH else None
MIN_INTERVAL_RF = 10            # min (RF-majakka ei tiheämmin; SmartBeaconing liikkeessä tiheämmin)
POS_SOURCES = ("home", "gps")
SB_FAST_RATES = (60, 90, 120, 180, 300)     # s: majakan väli suurella nopeudella
SB_FAST_SPEEDS = (30, 50, 70, 90, 110, 130)  # km/h: tästä nopeudesta ylöspäin nopein väli
SB_SLOW_SPEEDS = (2, 3, 5, 8, 10, 15)        # km/h: tätä hitaammin = paikallaan (väli = majakan väli)
SB_TURN_ANGLE = 28              # °: pienin käännös, joka laukaisee majakan (HamHUD/TinyTrak-oletukset)
SB_TURN_SLOPE = 26              # ° · mph: hitaammin ajaessa käännöksen pitää olla jyrkempi
SB_TURN_TIME = 30               # s: käännösmajakoiden väli vähintään
BACK_WAIT = 10                  # s: radion palattua APRS-taajuudelle odottanut majakka lähtee aikaisintaan näin pian


def smart_rate(speed_kmh: float | None, b: dict, slow_secs: float) -> float:
    """SmartBeaconing: majakan väli nopeuden mukaan (paikallaan = majakan oma väli, nopeasti = sb_fast_rate)."""
    v = float(speed_kmh or 0)
    slow, fast = float(b.get("sb_slow_speed") or 5), float(b.get("sb_fast_speed") or 90)
    fast_rate = float(b.get("sb_fast_rate") or 120)
    if v < slow:
        return slow_secs
    if v >= fast:
        return fast_rate
    return min(slow_secs, fast_rate * fast / v)


def smart_turn(last_course: float | None, course: float | None, speed_kmh: float | None, b: dict) -> bool:
    """Käännös: suunnan muutos yli kynnyksen (kynnys kasvaa hitaammilla nopeuksilla), vain liikkeessä."""
    v = float(speed_kmh or 0)
    if last_course is None or course is None or v < float(b.get("sb_slow_speed") or 5):
        return False
    d = abs((course - last_course + 180) % 360 - 180)
    return d > SB_TURN_ANGLE + SB_TURN_SLOPE / (v / 1.609344)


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
    if "freq" in new:
        if new["freq"] not in FREQ_KINDS:
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["freq"]))
        out["freq"] = new["freq"]
    if "freq_mhz" in new:
        s = str(new["freq_mhz"] or "").strip().replace(",", ".")
        if s:
            try:
                hz = round(float(s) * 1e6)
            except ValueError:
                hz = 0
            if not ham_freq(hz):
                raise ValueError(tr("Kuuntelutaajuuden pitää olla amatöörialueella 28 MHz:stä ylöspäin"))
            s = f"{hz / 1e6:.4f}".rstrip("0")
            s += "0" * max(0, 3 - len(s.split(".")[1]))
        out["freq_mhz"] = s
    if "freq_tone" in new:
        try:
            t = int(new["freq_tone"] or 0)
        except (TypeError, ValueError):
            t = -1
        if t and t not in CTCSS:
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["freq_tone"]))
        out["freq_tone"] = t
    if "freq_rig" in new:
        out["freq_rig"] = re.sub(r"[^A-Za-z0-9_-]", "", str(new["freq_rig"] or ""))[:20]
    if out.get("freq") == "fixed" and not out.get("freq_mhz"):
        raise ValueError(tr("Anna kuuntelutaajuus (MHz)"))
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
    if "smart" in new:
        out["smart"] = bool(new["smart"])
    for k, allowed in (("sb_fast_rate", SB_FAST_RATES), ("sb_fast_speed", SB_FAST_SPEEDS), ("sb_slow_speed", SB_SLOW_SPEEDS)):
        if k in new:
            try:
                v = int(new[k])
            except (TypeError, ValueError):
                v = -1
            if v not in allowed:
                raise ValueError(tr("Sallitut arvot: {v}", v=", ".join(map(str, allowed))))
            out[k] = v
    for k, allowed in (("path", PATHS), ("route", ROUTES), ("precision", tuple(PRECISION)), ("pos_source", POS_SOURCES)):
        if k in new:
            v = str(new[k] or "")
            if v not in allowed:
                raise ValueError(tr("Virheellinen arvo: {x}", x=v))
            out[k] = v
    return out


def _patterns(v) -> list[str]:
    items = v if isinstance(v, list) else re.split(r"[\s,;]+", str(v or ""))
    out = []
    for x in items:
        x = str(x or "").strip().upper()
        if not x:
            continue
        if not PATTERN_RE.match(x):
            raise ValueError(tr("Virheellinen kutsu: {x}", x=x))
        if x not in out:
            out.append(x)
    return out[:100]


def call_matches(call: str, patterns: list[str]) -> bool:
    """OH2ABC = vain tämä tunnus (ilman SSID:tä tai -0), OH2ABC-7 = tarkka, OH2ABC-* tai OH2ABC* = kaikki SSID:t."""
    c = call.upper()
    base, _, ssid = c.partition("-")
    for p in patterns:
        if p.endswith("-*") or (p.endswith("*") and "-" not in p):
            if base == p.rstrip("*").rstrip("-"):
                return True
        elif "-" in p:
            if c == p:
                return True
        elif base == p and ssid in ("", "0"):
            return True
    return False


def normalize_igate(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_IGATE, **(old or {})}
    for k in ("enabled", "is_rf", "sender_pos", "allow_rf_is", "allow_is_rf"):
        if k in new:
            out[k] = bool(new[k])
    if "heard_min" in new:
        v = int(new["heard_min"] or 30)
        if v not in HEARD_MINS:
            raise ValueError(tr("Virheellinen arvo: {x}", x=v))
        out["heard_min"] = v
    if "heard_via" in new:
        if new["heard_via"] not in HEARD_VIA:
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["heard_via"]))
        out["heard_via"] = new["heard_via"]
    if "rf_path" in new:
        v = str(new["rf_path"] or "").upper()
        if v not in IS_RF_PATHS:
            raise ValueError(tr("Virheellinen arvo: {x}", x=v))
        out["rf_path"] = v
    if "max_per_min" in new:
        v = int(new["max_per_min"] or 6)
        if v not in IS_RF_MAX:
            raise ValueError(tr("Virheellinen arvo: {x}", x=v))
        out["max_per_min"] = v
    for k in ("block", "allow"):
        if k in new:
            out[k] = _patterns(new[k])
    return out


MSG_RE = re.compile(r"^([A-Z0-9]{1,6}(?:-[0-9A-Z]{1,2})?)>([^:,]+)((?:,[^:]*)?)::([^:]{9}):(.*)$")


def is_rf_packet(line: str, login: str, raw: bytes | None = None) -> tuple[str, str, str, bytes] | None:
    """APRS-IS-viestirivi → (lähettäjä, vastaanottaja, viesti, radioon lähtevä kolmannen osapuolen info) tai None.
    Muoto radiolla: }LÄHETTÄJÄ>KOHDE,TCPIP,IGATE*::VASTAANOTT:teksti{nn. raw = rivi tavuina: viesti välitetään
    radioon muuttamattomana (ei UTF-8-purkua ja uudelleenkoodausta)."""
    m = MSG_RE.match(line)
    if not m:
        return None
    src, dest, path, addressee, body = m[1].upper(), m[2], m[3], m[4], m[5]
    if any(NO_GATE.match(c) and c.upper().startswith(("NOGATE", "RFONLY", "TCPXX")) for c in path.split(",") if c):
        return None                                     # IGateDetails: lähettäjän otsikossa TCPXX, NOGATE tai RFONLY
    if "\r" in body or "\n" in body or "\x00" in body:
        return None
    head = f"}}{src}>{dest},TCPIP,{login}*::"
    if raw is not None and b"::" in raw:
        tail = raw.split(b"::", 1)[1].split(b"\r")[0].split(b"\n")[0]
        if b"\x00" in tail:
            return None
        return src, addressee.strip().upper(), body, head.encode("ascii") + tail
    return src, addressee.strip().upper(), body, (head + f"{addressee}:{body}").encode("utf-8", "replace")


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


def position_info(lat: float, lon: float, symbol: str, comment: str = "", precision: str = "exact",
                  course: float | None = None, speed_kmh: float | None = None, alt_m: float | None = None, freq: str = "") -> str:
    """APRS-sijainti ilman aikaleimaa, viestikykyinen asema ('='): =DDMM.mmN/DDDMM.mmE-kommentti.
    GPS:ltä halutessa suunta ja nopeus (CSE/SPD, solmuina) sekä korkeus kommentissa (/A=jalkoina)."""
    amb = PRECISION.get(precision, 0)
    ext = ""
    if course is not None and speed_kmh is not None and amb == 0:
        cse = int(round(course)) % 360 or 360
        ext = f"{cse:03d}/{min(999, int(round(speed_kmh / 1.852))):03d}"
    if freq:                                     # heti sijainnin (ja suunnan) jälkeen, jotta radiot löytävät sen
        ext += freq
        comment = comment[:COMMENT_MAX - len(freq)].rstrip()
    if alt_m is not None and amb == 0:
        ext += f"/A={max(-99999, min(999999, int(round(alt_m / 0.3048)))):06d}"
    return f"={_dm(lat, 2, 'N', 'S', amb)}{symbol[0]}{_dm(lon, 3, 'E', 'W', amb)}{symbol[1]}{ext}{comment}"


THIRD_RE = re.compile(rb"^\}([A-Z0-9]{1,6}(?:-[0-9A-Z]{1,2})?)>([A-Z0-9-]{1,9})((?:,[A-Za-z0-9*-]{1,10})*):")


def gate_packet(p: dict, login: str, q: str = "qAR") -> tuple[str, bytes] | None:
    """Radiolla kuultu paketti (aprsrx.parse_ax25) → (lähettäjä, APRS-IS-rivi tavuina) tai None, jos ei välitetä.
    aprsc:n IGATE-HINTS ja aprs-is.net/IGateDetails: sisältö välitetään muuttamattomana tavuina ensimmäiseen CR/LF:ään
    asti (ei merkistömuunnosta, ei välilyöntien tai NUL-tavujen poistoa). Kolmannen osapuolen paketista (}) välitetään
    sisempi paketti, ellei sen otsikossa ole TCPIP tai TCPXX (silloin se tuli APRS-IS:stä).
    q = qAR (kaksisuuntainen iGate) tai qAO (vain vastaanottava iGate, ei lähetä verkosta radioon)."""
    src, dest, info = p.get("src") or "", p.get("dest") or "", p.get("info") or b""
    if not src or not dest or not info:
        return None
    if src.upper() == login.upper():
        return None                                     # oma paketti
    if any(NO_GATE.match(c) for c, _ in p.get("path") or []):
        return None
    path = ",".join(c + ("*" if h else "") for c, h in p.get("path") or [])
    if info[:1] == b"}":
        m = THIRD_RE.match(info)
        if not m:
            return None
        ipath = [c.decode() for c in m[3].split(b",") if c]
        if any(NO_GATE.match(c) for c in ipath):          # TCPIP/TCPXX: tuli verkosta → ei takaisin; NOGATE/RFONLY
            return None
        src, dest, path, info = m[1].decode(), m[2].decode(), ",".join(ipath), info[m.end():]
        if src.upper() == login.upper():
            return None
    if info[:1] == b"?":                                # yleiskysely
        return None
    info = info.split(b"\r")[0].split(b"\n")[0]
    if not info:
        return None
    return src, f"{src}>{dest}{',' + path if path else ''},{q},{login}:".encode("ascii") + info


def gate_line(p: dict, login: str) -> str | None:
    """Yhteensopivuus ja testit: gate_packet tekstinä (latin-1, tavut säilyvät)."""
    g = gate_packet(p, login)
    return g[1].decode("latin-1") if g else None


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


class Counts24:
    """iGate- ja toistolaskurit tunneittain viimeisen vuorokauden ajalta (yläpalkki). Tallennetaan tiedostoon, jottei
    uudelleenkäynnistys nollaa lukuja."""
    KEYS = ("rf_is", "is_rf", "digi")

    def __init__(self, path: Path | None):
        self.path = path
        self.hours: dict[int, list[int]] = {}
        self.last: dict[str, float | None] = {k: None for k in self.KEYS}
        self.dirty = False
        self.saved = 0.0
        try:
            d = json.loads(path.read_text("utf-8")) if path and path.exists() else {}
            self.hours = {int(h): [int(x) for x in v][:3] + [0] * (3 - len(v)) for h, v in (d.get("h") or {}).items()}
            self.last.update({k: v for k, v in (d.get("last") or {}).items() if k in self.KEYS})
        except (OSError, ValueError, TypeError, AttributeError):
            self.hours = {}

    def add(self, key: str, now: float):
        h = int(now // 3600)
        b = self.hours.setdefault(h, [0, 0, 0])
        b[self.KEYS.index(key)] += 1
        self.last[key] = now
        for old in [x for x in self.hours if x < h - 24]:
            del self.hours[old]
        self.dirty = True

    def totals(self, now: float) -> dict:
        """Viimeiset 24 h (kuluva tunti + 23 edellistä täyttä tuntia)."""
        h0 = int(now // 3600) - 23
        out = {k: 0 for k in self.KEYS}
        for h, v in self.hours.items():
            if h >= h0:
                for i, k in enumerate(self.KEYS):
                    out[k] += v[i]
        return {**out, "last": dict(self.last)}

    def save(self, force: bool = False):
        if not self.dirty or not self.path or (not force and time.time() - self.saved < 60):
            return
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"h": {str(h): v for h, v in self.hours.items()}, "last": self.last}), "utf-8")
            tmp.replace(self.path)
            self.dirty, self.saved = False, time.time()
        except OSError as e:
            log.debug("Laskurien tallennus epäonnistui: %s", e)


class Station:
    def __init__(self, mon):
        self.mon = mon
        cp = getattr(mon, "cfg_path", None)
        self.counts = Counts24(Path(cp).parent / "station_counts.json" if cp else None)
        self.objects = OwnObjects(self, Path(cp).parent / "objects.json" if cp else None)       # omat objektit kartalle
        self.recent: dict[tuple, float] = {}
        self.status = {"beacon_at": None, "beacon_error": None, "beacon_next": None, "beacon_retry": 0, "smart_rate": None,
                       "status_at": None, "status_error": None, "status_next": None, "status_sent": "",
                       "gated": 0, "skipped": 0, "rejected": 0, "rejected_calls": [], "gate_at": None, "gate_error": None,
                       "is_rf": 0, "is_rf_pos": 0, "is_rf_skipped": 0, "is_rf_at": None, "is_rf_error": None, "is_rf_log": []}
        self.wake = asyncio.Event()
        self.rf_msgs: dict[tuple, float] = {}            # radiolla kuullut viestit (ei välitetä samaa takaisin radioon)
        self.is_local: dict[str, float] = {}             # asemat, jotka ovat itse APRS-IS:ssä (TCPIP*/TCPXX*, qAC/qAX/qAU)
        self.is_rf_sent: list[tuple[float, str]] = []     # (aika, vastaanottaja) rajoitusta varten
        self.is_pos: dict[str, tuple[float, str, bytes]] = {}   # APRS-IS:stä nähty viimeisin oma sijainti (aika, kohde, info)
        self.pos_want: dict[str, float] = {}             # viestin lähettäjä → milloin asti sijaintia odotetaan
        self.pos_to: dict[str, str] = {}                 # viestin lähettäjä → vastaanottaja (sijainti samalle radiolle)
        self.pos_sent: dict[str, float] = {}             # lähettäjän sijainti radioon viimeksi
        self.sb_course: float | None = None              # SmartBeaconing: suunta edellisessä majakassa
        self.held = False                                # majakka odottaa radion paluuta APRS-taajuudelle
        self.digi_seen: dict[tuple, float] = {}          # täydentävä toisto: toistetut / toistossa olevat paketit
        self.digi_wait: dict[tuple, object] = {}         # viskoosin viiveen ajastimet
        self.digi_sent: dict[str, list[float]] = {}      # kaista → lähetysajat (raja kaistaa kohti)
        self.own_wait: dict[tuple, object] = {}          # omat paketit, jotka odottavat, viekö toinen iGate ne verkkoon
        self.own_done: dict[tuple, float] = {}
        self.digi_status = {"digied": 0, "cancelled": 0, "skipped": 0, "rejected": 0, "at": None, "error": None, "log": []}

    @property
    def beacon(self) -> dict:
        return self.mon.cfg["aprsrx"].get("beacon") or DEFAULT_BEACON

    @property
    def igate(self) -> dict:
        return self.mon.cfg["aprsrx"].get("igate") or DEFAULT_IGATE

    def login(self) -> str:
        return (self.mon.cfg["messaging"].get("login") or "").upper()

    def own_activity(self, call: str) -> float | None:
        """Ohjelman oman aseman viimeisin lähetys kutsulla call (majakka, tilaviesti, täydentävä toisto, iGate).
        Omaa lähetystä ei kuulla omalla radiolla, joten hiljaisuusseuranta käyttää tätä."""
        call = (call or "").upper()
        ts = []
        if call and call == self.beacon_call():
            ts += [self.status.get("beacon_at"), self.status.get("status_at"), self.digi_status.get("at")]
        if call and call == self.login():
            ts += [self.status.get("gate_at"), self.status.get("is_rf_at")]
            if self.beacon_call() == call:
                ts.append(self.status.get("beacon_at"))
        ts = [t for t in ts if t]
        return max(ts) if ts else None

    def is_own(self, call: str) -> bool:
        call = (call or "").upper()
        return bool(call) and call in (self.beacon_call(), self.login())

    def beacon_call(self) -> str:
        b = self.beacon
        return (b.get("call") or self.login() or "").upper()

    def reconfigure(self):
        self.wake.set()

    # ---------------- iGate ----------------
    def gate(self, p: dict, now: float | None = None):
        """Kutsutaan jokaisesta radiolla kuullusta paketista (aprsrx.handle_frame)."""
        now = now or time.time()
        if (p.get("info") or b"")[:1] == b"}":
            self.note_rf_third_party(p["info"], now)
        if not self.igate.get("enabled"):
            return
        a = self.mon.hub.aprs
        login = self.login()
        if not login or not a.connected or a.verified is not True:
            self.status["gate_error"] = tr("iGate odottaa APRS-IS-yhteyttä (tunnus ja passcode)")
            return
        self.status["gate_error"] = None
        src = p.get("src") or ""
        why = hamcall.check(src)
        if why:                                         # vain radioamatöörikutsut verkkoon (esim. ei Q5VAN-7)
            self._reject(src or "?", why, now)
            return
        why = self.user_block(src, self.igate.get("allow_rf_is"))
        if why:
            self._reject(src, why, now)
            return
        rx = getattr(self.mon, "aprsrx", None)
        routes = getattr(rx, "routes", None)
        bidir = bool(self.igate.get("is_rf")) and p.get("band") != "sat" and (routes.for_gate() is not None if routes else
                                                                             callable(getattr(rx, "can_transmit", None)) and rx.can_transmit())
        g = gate_packet(p, login, "qAR" if bidir else "qAO")
        if g is None:
            self.status["skipped"] += 1
            return
        if g[0] != src:                                   # kolmannen osapuolen sisempi lähettäjä
            why = hamcall.check(g[0]) or self.user_block(g[0], self.igate.get("allow_rf_is"))
            if why:
                self._reject(g[0], why, now)
                return
        # Kaksoiskappaleita ei suodateta: APRS-IS-palvelimet hoitavat sen (aprsc IGATE-HINTS: RX-iGate ei suodata)
        if self._hold_own(p, g[1], now):
            return
        self._gate_out(p, g[1], now)

    def _hold_own(self, p: dict, line: bytes, now: float) -> bool:
        """Oma sijainti- tai tilapaketti odottaa OWN_GATE_WAIT sekuntia: jos toinen iGate vie sen verkkoon, omaa ei lähetetä.
        APRS-IS välittää vain ensimmäisen kopion, joten näin nähdään, ketkä muut kuulivat (Kuulunko minä?). Viestejä ei viivytetä."""
        me = getattr(self.mon, "heardme", None)
        if me is None or not me.is_own(p["src"]) or p["info"][:1] in (b":", b"}"):
            return False
        key = (p["src"].upper(), p["dest"], p["info"].rstrip())
        if key in self.own_wait:
            return True                                   # toinen kopio samasta lähetyksestä
        if me.in_network(p):
            self.status["skipped"] += 1
            return True
        if now - self.own_done.get(key, 0) < 60:
            return False
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False
        self.own_wait[key] = loop.call_later(OWN_GATE_WAIT, self._release_own, key, p, line)
        return True

    def _release_own(self, key: tuple, p: dict, line: bytes):
        self.own_wait.pop(key, None)
        now = time.time()
        self.own_done = {k: t for k, t in self.own_done.items() if now - t < 60} | {key: now}
        if self.mon.heardme.in_network(p):
            self.status["skipped"] += 1
            log.debug("iGate: %s vietiin jo verkkoon", p["src"])
            return
        self._gate_out(p, line, now)

    def _gate_out(self, p: dict, line: bytes, now: float):
        """Paketti APRS-IS-jonoon."""
        a = self.mon.hub.aprs
        try:
            a.queue.put_nowait(("gate", line, now))
        except Exception as e:  # noqa: BLE001
            self.status["gate_error"] = str(e)
            return
        self.status["gated"] += 1
        me = getattr(self.mon, "heardme", None)
        if me is not None:                                # oma paketti: palvelin ei palauta oman iGaten viemää
            me.on_own_gate(p, now)
        self.counts.add("rf_is", now)
        self.status["gate_at"] = now

    # ---------------- täydentävä toisto (fill-in-digipiitteri) ----------------
    @property
    def digi_cfg(self) -> dict:
        return self.mon.cfg["aprsrx"].get("digi") or DEFAULT_DIGI

    def digi(self, p: dict, now: float | None = None):
        """Kutsutaan jokaisesta radiolla kuullusta paketista (p["band"] = kaista). Toistaa suoraan kuullut WIDE1-1-paketit viiveellä
        valituilla kaistoilla, ellei toinen digi ehdi ensin samalla kaistalla. Satelliitista kuultu toistetaan vain, jos käyttäjä on
        valinnut sille kaistan. Vain radioamatöörikutsut (kuten iGate)."""
        c = self.digi_cfg
        if not c.get("enabled"):
            return
        now, band = now or time.time(), p.get("band") or "vhf"
        info = p.get("info") or b""
        pkt = (p.get("src") or "", p.get("dest") or "", info.rstrip(b"\r\n"))    # tekstinä tulostavalta radiolta puuttuu lopun CR
        path = p.get("path") or []
        if any(h for _, h in path):                      # joku digi toisti tällä kaistalla → ei odotella omaa toistoa sille
            t = self.digi_wait.pop((pkt, band), None)
            if t is not None:
                t.cancel()
                self.digi_status["cancelled"] += 1
            if band != "sat":
                return
        me = self.beacon_call()
        st = self.digi_status
        if not me or pkt[0].upper() == me:
            return
        from .txroute import sat_digi_path
        new = sat_digi_path(path, me) if band == "sat" else digi_path(path, me)
        if new is None:
            return
        rx = getattr(self.mon, "aprsrx", None)
        routes = getattr(rx, "routes", None)
        if routes is not None:
            targets = routes.for_digi(band)
            if not targets:
                if not routes.tx_bands():
                    st["error"] = tr("Ei radiota, jolla voi lähettää")
                return
        else:
            targets = [(band, None)] if rx is not None and rx.can_transmit() else []
            if not targets:
                st["error"] = tr("Ei radiota, jolla voi lähettää")
                return
        todo = []
        for to, _ in targets:
            if now - self.digi_seen.get((pkt, to), 0) < DIGI_DUP or (pkt, to) in self.digi_wait:
                st["skipped"] += 1
            else:
                todo.append(to)
        if not todo:
            return
        why = hamcall.check(pkt[0]) or self.user_block(pkt[0], False)
        if why:
            st["rejected"] += 1
            self._reject(pkt[0], why, now, way="digi")
            return
        if len(self.digi_seen) > 1000:
            self.digi_seen = {k: t for k, t in self.digi_seen.items() if now - t < DIGI_DUP}
        delay = int(c.get("delay", 5))
        loop = None
        if delay > 0:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
        for to in todo:
            if loop is None:
                self._digi_send((pkt, to), info, new, now)
            else:
                self.digi_wait[(pkt, to)] = loop.call_later(delay, self._digi_send, (pkt, to), info, new)

    def _digi_send(self, key: tuple, info: bytes, path: list[str], now: float | None = None):
        self.digi_wait.pop(key, None)
        (src, dest, _), band = key
        now = now or time.time()
        st = self.digi_status
        self.digi_seen[key] = now
        sent = self.digi_sent[band] = [t for t in self.digi_sent.get(band, []) if now - t < 60]
        if len(sent) >= int(self.digi_cfg.get("max_per_min", 20)):
            st["skipped"] += 1
            st["error"] = tr("Toistoraja täynnä ({n} / min)", n=self.digi_cfg.get("max_per_min", 20))
            return
        rx = self.mon.aprsrx
        routes, name = getattr(rx, "routes", None), ""
        try:
            if routes is None:
                rx.transmit(src, dest, path, info)
            else:
                ln = routes.link(band)                   # radio on voinut vaihtua tai siirtyä taajuudelta odotuksen aikana
                if ln is None:
                    raise ConnectionError(routes.why_silent())
                rx.transmit_on(ln, src, dest, path, info)
                name = ln.name if len(routes.tx_bands()) > 1 else ""
        except (ValueError, ConnectionError, OSError) as e:
            st["error"] = str(e)
            return
        sent.append(now)
        st.update(digied=st["digied"] + 1, at=now, error=None)
        self.counts.add("digi", now)
        st["log"] = ([{"t": now, "src": src, "path": ",".join(path), "radio": name}] + st["log"])[:10]
        log.info("Digi%s: %s>%s,%s", f" ({name})" if name else "", src, dest, ",".join(path))

    def user_block(self, call: str, allow_only: bool) -> str | None:
        g = self.igate
        if call_matches(call, g.get("block") or []):
            return "estolistalla"
        if allow_only and not call_matches(call, g.get("allow") or []):
            return "ei sallittujen listalla"
        return None

    # ---------------- APRS-IS → radio (0.31) ----------------
    def heard_rf(self, call: str, now: float) -> bool:
        """Vastaanottaja kuultu radiolla asetetun ajan sisällä (suoraan tai myös digin kautta)."""
        rx = getattr(self.mon, "aprsrx", None)
        if rx is None:
            return False
        secs = int(self.igate.get("heard_min") or 30) * 60
        return now - self._rf_time(call, self.igate.get("heard_via", "direct") == "direct") < secs

    def _rf_time(self, call: str, direct: bool) -> float:
        """Milloin asema kuultiin viimeksi maanpäällisellä radiolla (satelliitin kautta kuultu ei ole lähellä)."""
        rx = self.mon.aprsrx
        routes = getattr(rx, "routes", None)
        t = routes.heard_at(call, direct, lambda b: b != "sat") if routes else None
        return (rx.last_heard if direct else rx.heard_src).get(call.upper(), 0) if t is None else t

    def heard_rf_src(self, call: str, now: float) -> bool:
        """Asema kuultu itse radiolla (mitä reittiä tahansa, ei iGatejen kolmannen osapuolen paketeissa)."""
        rx = getattr(self.mon, "aprsrx", None)
        if rx is None:
            return False
        return now - self._rf_time(call, False) < int(self.igate.get("heard_min") or 30) * 60

    def note_rf_third_party(self, info: bytes, now: float):
        """Radiolla kuultu toisen iGaten verkosta välittämä paketti (}…,TCPIP,…): sisempi lähettäjä on APRS-IS:ssä."""
        m = THIRD_RE.match(info)
        if m and any(re.match(rb"^TCP(IP|XX)\*?$", c, re.I) for c in m[3].split(b",") if c):
            self.is_local[m[1].decode().upper()] = now

    def is_filter(self, now: float | None = None) -> str:
        """APRS-IS-suodatin: viestit radiolla kuulluille radioamatööreille (g/) ja niiden omat paketit (b/)."""
        g = self.igate
        rx = getattr(self.mon, "aprsrx", None)
        if not g.get("is_rf") or rx is None:
            return ""
        now = now or time.time()
        secs = int(g.get("heard_min") or 30) * 60
        direct = g.get("heard_via", "direct") == "direct"
        src = rx.last_heard if direct else rx.heard_src
        calls = sorted((c for c, t in src.items() if now - t < secs and now - self._rf_time(c, direct) < secs and hamcall.is_ham_call(c)
                        and c != self.login()), key=lambda c: -src[c])[:IS_FILTER_MAX]
        calls.sort()
        want = sorted(c for c, t in self.pos_want.items() if t > now and c not in calls)[:10]   # lähettäjien sijainnit
        parts = []
        if calls:
            parts.append(f"g/{'/'.join(calls)}")
        if calls or want:
            parts.append(f"b/{'/'.join(calls + want)}")
        return " ".join(parts)

    def note_rf_message(self, src: str, addressee: str, body: str, now: float):
        """Radiolla kuultu viesti: sama viesti APRS-IS:stä ei lähde radioon uudelleen."""
        self.rf_msgs[(src.upper(), addressee.upper(), body)] = now
        if len(self.rf_msgs) > 500:
            self.rf_msgs = {k: t for k, t in self.rf_msgs.items() if now - t < 600}

    def note_is_line(self, line: str, now: float):
        """APRS-IS:n rivi: asema, joka on itse kytketty APRS-IS:ään, saa viestinsä sieltä (ei radioon)."""
        # IGateDetails: TCPIP* tai TCPXX* otsikossa (aprsc lisää perään qAC/qAX/qAU). qAO/qAo/qAR/qAS = radioasema.
        m = re.match(r"^([A-Z0-9]{1,6}(?:-[0-9A-Z]{1,2})?)>[^:]*?(,qA[CXU],|,TCPIP\*|,TCPXX\*)", line)
        if m:
            self.is_local[m[1].upper()] = now
            if len(self.is_local) > 1000:
                self.is_local = {k: t for k, t in self.is_local.items() if now - t < 3600}
        if not self.igate.get("is_rf") or not self.igate.get("sender_pos", True):
            return
        m = re.match(r"^([A-Z0-9]{1,6}(?:-[0-9A-Z]{1,2})?)>([A-Z0-9-]{1,9})((?:,[^:]*)?):(.+)$", line)
        if not m or m[4][:1] not in POS_TYPES or re.search(r",(NOGATE|RFONLY)(,|$)", m[3]):
            return
        src = m[1].upper()
        if src not in self.pos_want and len(self.is_pos) > 500:
            return
        self.is_pos[src] = (now, m[2], m[4].encode("utf-8", "replace")[:256])
        if self.pos_want.get(src, 0) > now:
            self._send_pos(src, now)

    def gate_is(self, line: str, now: float | None = None, raw: bytes | None = None) -> str | None:
        """APRS-IS:n viesti radioon, jos ehdot täyttyvät. Palauttaa syyn, jos ei välitetä (None = jonossa)."""
        g = self.igate
        if not g.get("is_rf"):
            return "pois"
        now = now or time.time()
        self.note_is_line(line, now)
        login = self.login()
        r = is_rf_packet(line, login, raw) if login else None
        if r is None:
            return "ei viesti"
        src, to, body, info = r
        if src == login or to == login:
            return "oma"                                  # ohjelma itse hoitaa omat viestinsä
        if not self.heard_rf(to, now):
            return "ei kuultu radiolla"                   # ei ehdokas: ei lasketa ohitetuksi eikä hylätyksi
        for c in (src, to):
            why = hamcall.check(c)
            if why:
                self._reject(c, why, now, "is_rf")
                self.status["is_rf_skipped"] += 1
                return why
        if now - self.is_local.get(to, 0) < 3600:
            return "vastaanottaja on APRS-IS:ssä"
        if self.heard_rf_src(src, now):
            return "lähettäjä kuultu radiolla"            # IGateDetails 2: vastaanottaja kuulee lähettäjän suoraan
        for c in (src, to):
            why = self.user_block(c, g.get("allow_is_rf"))
            if why:
                self._reject(c, why, now, "is_rf")
                self.status["is_rf_skipped"] += 1
                return why
        key = (src, to, body)
        if now - self.rf_msgs.get(key, 0) < 600:
            return "kuultu jo radiolla"
        self.rf_msgs[key] = now                            # sama viesti uudelleen IS:stä (kahdesta lähteestä) → kerran
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is None:
            return self._send_is_rf(src, to, body, info, now)
        loop.call_later(IS_RF_DELAY, lambda: self._send_is_rf(src, to, body, info, time.time(), now))
        return None

    def _send_is_rf(self, src, to, body, info, now, queued_at=None) -> str | None:
        key = (src, to, body)
        if queued_at is not None and self.rf_msgs.get(key, 0) > queued_at:
            return "kuultu jo radiolla"                    # sama viesti kuului odottaessa radiolla
        g = self.igate
        self.is_rf_sent = [x for x in self.is_rf_sent if now - x[0] < 60]
        if len(self.is_rf_sent) >= int(g.get("max_per_min") or 6) or \
                sum(1 for _, d in self.is_rf_sent if d == to) >= IS_RF_PER_DEST:
            self.status["is_rf_skipped"] += 1
            self.status["is_rf_error"] = tr("Raja ylittyi: enintään {n} viestiä minuutissa", n=g.get("max_per_min") or 6)
            return "raja"
        rx = getattr(self.mon, "aprsrx", None)
        try:
            if rx is None:
                raise ConnectionError(tr("Ei radiota, jolla voi lähettää"))
            self._gate_tx(rx, to, info)
        except Exception as e:  # noqa: BLE001
            self.status["is_rf_error"] = str(e)
            self.status["is_rf_skipped"] += 1
            return "virhe"
        self.is_rf_sent.append((now, to))
        self.status["is_rf"] += 1
        self.counts.add("is_rf", now)
        self.status["is_rf_at"] = now
        self.status["is_rf_error"] = None
        lg = self.status["is_rf_log"]
        lg.insert(0, {"t": now, "from": src, "to": to, "text": body[:67]})
        del lg[20:]
        log.info("iGate IS→RF: %s → %s", src, to)
        if g.get("sender_pos", True) and now - self.pos_sent.get(src, 0) >= POS_EVERY:
            self.pos_to[src] = to
            self.pos_want[src] = now + POS_EVERY          # lähettäjän sijainti perään, jos tuore tai tulee 30 min sisällä
            if now - self.is_pos.get(src, (0,))[0] < POS_FRESH:
                self._send_pos(src, now)
            if len(self.pos_want) > 200:
                self.pos_want = {k: t for k, t in self.pos_want.items() if t > now}
                self.pos_to = {k: v for k, v in self.pos_to.items() if k in self.pos_want}
        return None

    def _gate_tx(self, rx, to: str | None, info: bytes):
        """iGate verkosta radioon: radiolla, joka kuuli vastaanottajan viimeksi; ei koskaan satelliittitaajuudelle."""
        from .messaging import TOCALL
        path = [x for x in str(self.igate.get("rf_path") or "").split(",") if x]
        routes = getattr(rx, "routes", None)
        if routes is None:
            rx.transmit(self.login(), TOCALL, path, info)
            return
        x = routes.for_gate(to)
        if x is None:
            raise ConnectionError(routes.why_silent())
        rx.transmit_on(x[1], self.login(), TOCALL, routes.path(x[0], path), info)

    def _send_pos(self, src: str, now: float) -> str | None:
        """Viestin lähettäjän sijainti radioon kerran (iGate-ohjeen suositus): kolmannen osapuolen muodossa, sama raja."""
        g = self.igate
        pos = self.is_pos.get(src)
        if not pos or now - pos[0] >= POS_FRESH or now - self.pos_sent.get(src, 0) < POS_EVERY:
            return "ei sijaintia"
        if self.user_block(src, g.get("allow_is_rf")) or hamcall.check(src):
            return "rajattu"
        self.is_rf_sent = [x for x in self.is_rf_sent if now - x[0] < 60]
        if len(self.is_rf_sent) >= int(g.get("max_per_min") or 6):
            return "raja"                                  # yritetään uudelleen seuraavasta sijaintipaketista
        login = self.login()
        info = f"}}{src}>{pos[1]},TCPIP,{login}*:".encode() + pos[2]
        rx = getattr(self.mon, "aprsrx", None)
        try:
            if rx is None:
                raise ConnectionError(tr("Ei radiota, jolla voi lähettää"))
            self._gate_tx(rx, self.pos_to.get(src), info)
        except Exception as e:  # noqa: BLE001
            self.status["is_rf_error"] = str(e)
            return "virhe"
        self.is_rf_sent.append((now, "@" + src))
        self.pos_sent[src] = now
        self.pos_want.pop(src, None)
        self.status["is_rf_pos"] += 1
        self.counts.add("is_rf", now)
        lg = self.status["is_rf_log"]
        lg.insert(0, {"t": now, "from": src, "to": "", "pos": True, "text": ""})
        del lg[20:]
        log.info("iGate IS→RF: %s sijainti", src)
        return None

    def _reject(self, call: str, why: str, now: float, way: str = "rf_is"):
        self.status["rejected"] = self.status.get("rejected", 0) + 1
        lst = self.status.setdefault("rejected_calls", [])
        for r in lst:
            if r["call"] == call and r.get("way", "rf_is") == way:
                r["n"] += 1
                r["last"] = now
                break
        else:
            lst.append({"call": call[:12], "why": tr(why), "n": 1, "last": now, "way": way})
        lst.sort(key=lambda r: -r["last"])
        del lst[20:]

    # ---------------- majakka ----------------
    def gps_pos(self) -> dict | None:
        g = getattr(self.mon, "gps", None)
        return g.position() if g else None

    def own_freq(self) -> str:
        """Oma kuuntelutaajuus majakkaan; tyhjä, jos sitä ei kerrota tai radion taajuus ei ole tuore tai on APRS-taajuus."""
        b = self.beacon
        if b.get("freq") == "fixed" and b.get("freq_mhz"):
            return freq_text(round(float(b["freq_mhz"]) * 1e6), int(b.get("freq_tone") or 0))
        if b.get("freq") == "rig":
            rx = self.mon.aprsrx
            st = (getattr(rx, "rig_state", {}) or {}).get(b.get("freq_rig") or "") or {}
            hz = int(st.get("hz") or 0)
            if st.get("ok") and time.time() - (st.get("at") or 0) < FREQ_FRESH and ham_freq(hz) and hz not in APRS_HZ \
                    and not (getattr(rx, "desk", None) and rx.desk.aprs(b["freq_rig"])):
                return freq_text(hz)
        return ""

    def beacon_packet(self) -> tuple[str, str]:
        b = self.beacon
        call = self.beacon_call()
        if b.get("pos_source") == "gps":
            pos = self.gps_pos()
            if not pos:
                raise ValueError(tr("GPS-sijainti puuttuu: majakkaa ei lähetetä ennen kuin GPS:llä on sijainti"))
            if not call or not CALL_RE.match(call):
                raise ValueError(tr("Aseta majakan kutsu tai APRS-IS-tunnus"))
            moving = (pos.get("speed") or 0) >= float(b.get("sb_slow_speed") or 5)
            return call, position_info(pos["lat"], pos["lon"], b.get("symbol") or "/-", b.get("comment") or "",
                                       b.get("precision") or "exact",
                                       freq=self.own_freq(), course=pos.get("course") if moving else None,
                                       speed_kmh=pos.get("speed") if moving else None, alt_m=pos.get("alt"))
        loc = self.mon.cfg["services"]["location"]
        if loc.get("lat") is None:
            raise ValueError(tr("Aseta kotisijainti (Palvelut → Sijainti) majakkaa varten"))
        if not call or not CALL_RE.match(call):
            raise ValueError(tr("Aseta majakan kutsu tai APRS-IS-tunnus"))
        return call, position_info(float(loc["lat"]), float(loc["lon"]), b.get("symbol") or "/-",
                                   b.get("comment") or "", b.get("precision") or "exact", freq=self.own_freq())

    def beacon_wait(self) -> list[dict]:
        """Radiot, joiden takia majakka odottaa (ei APRS-taajuudella); tyhjä, jos majakka ei käytä radiota."""
        routes = getattr(getattr(self.mon, "aprsrx", None), "routes", None)
        if routes is None or not self.beacon.get("enabled") or (self.beacon.get("route") or "rf") == "is":
            return []
        return routes.waiting()

    def send_beacon(self) -> str:
        call, info = self.beacon_packet()
        sent, errors = self._send(call, info)
        # radio muulla taajuudella ei ole vika: se kerrotaan erikseen (beacon_wait)
        why = self.mon.aprsrx.routes.why_no_beacon() if errors and self.beacon_wait() else None
        self.status["beacon_error"] = "; ".join(e for e in errors if e != why) or None
        if not sent:
            raise ConnectionError("; ".join(errors) or tr("Majakkaa ei lähetetty"))
        self.status["beacon_at"] = time.time()
        pos = self.gps_pos() if self.beacon.get("pos_source") == "gps" else None
        self.sb_course = pos.get("course") if pos else None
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

    def _send(self, call: str, info: str, route: str = "") -> tuple[list[str], list[str]]:
        from .messaging import TOCALL
        b, sent = self.beacon, []
        route = route or b.get("route") or "rf"
        errors = []
        if route in ("rf", "both"):
            path = [x for x in (b.get("path") or "").split(",") if x]
            rx = self.mon.aprsrx
            routes = getattr(rx, "routes", None)
            if routes is None:
                jobs = [("", lambda: rx.transmit(call, TOCALL, path, info.encode("utf-8")))]
            else:
                jobs = [(ln.name, lambda b_=b_, ln=ln: rx.transmit_on(ln, call, TOCALL, routes.path(b_, path), info.encode("utf-8")))
                        for b_, ln in routes.for_beacon()]
                if not jobs:
                    errors.append(routes.why_no_beacon())
            names = []
            for name, job in jobs:                        # valitut radiot; yhden vika ei estä muita
                try:
                    job()
                    names.append(name)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{name}: {e}" if len(jobs) > 1 else str(e))
            if names:
                sent.append(tr("radiolla") + (f" ({', '.join(names)})" if len(names) > 1 else ""))
        if route in ("is", "both"):
            a = self.mon.hub.aprs
            if a.connected and a.verified is True:
                a.queue.put_nowait(("raw", f"{call}>{TOCALL},TCPIP*:{info}"))
                me = getattr(self.mon, "heardme", None)
                if me is not None:
                    me.on_net(call, TOCALL, info)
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
                hold = bool(self.beacon_wait())
                if self.held and not hold:                    # radio palasi APRS-taajuudelle: lähetys jatkuu hetken päästä
                    self.status["beacon_error"] = None
                    self.status["beacon_retry"] = time.time() + BACK_WAIT
                self.held = hold
                due, tick = self.beacon_due(time.time())
                if hold:
                    tick = min(tick, 5.0)
                if hold and (b.get("route") or "rf") == "rf" and due is not None and time.time() >= due \
                        and not self.mon.aprsrx.routes.for_beacon():
                    due = None                                # odotetaan, ei yritetä turhaan
                if due is not None and time.time() >= due:
                    try:
                        self.send_beacon()
                        due, tick = self.beacon_due(time.time())
                    except Exception as e:  # noqa: BLE001
                        self.status["beacon_error"] = str(e)
                        self.status["beacon_retry"] = time.time() + 300   # uusi yritys 5 min päästä
                        due = self.status["beacon_retry"]
                self.status["beacon_next"] = due
                wait = tick if due is None else max(1.0, min(tick, due - time.time()))
            else:
                self.status["beacon_next"], self.held = None, False
            wait = min(wait, self._status_tick(), self.objects.tick())
            self.counts.save()
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), wait)
            except asyncio.TimeoutError:
                pass

    def beacon_due(self, now: float) -> tuple[float | None, float]:
        """Seuraavan majakan aika ja tarkistusväli. GPS + SmartBeaconing: väli nopeuden mukaan, käännöksessä heti."""
        b = self.beacon
        last = self.status["beacon_at"] or 0
        interval = int(b.get("interval") or 30) * 60
        retry = self.status.get("beacon_retry") or 0
        if b.get("pos_source") != "gps":
            return max(last + interval, retry), 300.0
        pos = self.gps_pos()
        self.status["smart_rate"] = None
        if not pos:
            self.status["beacon_error"] = tr("GPS-sijainti puuttuu: majakkaa ei lähetetä ennen kuin GPS:llä on sijainti")
            return None, 5.0
        if self.status.get("beacon_error") and "GPS" in self.status["beacon_error"]:
            self.status["beacon_error"] = None
            retry = self.status["beacon_retry"] = 0
        if not b.get("smart"):
            return max(last + interval, retry), 5.0
        rate = smart_rate(pos.get("speed"), b, interval)
        self.status["smart_rate"] = round(rate)
        due = last + rate
        if last and now - last >= SB_TURN_TIME and smart_turn(self.sb_course, pos.get("course"), pos.get("speed"), b):
            due = now
        return max(due, retry), 1.0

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
        return {**self.status, "beacon_wait": self.beacon_wait(), "beacon_call": self.beacon_call(), "igate_login": self.login(), "digi": self.digi_status, "objects": self.objects.snapshot(),
                "c24": self.counts.totals(time.time())}
