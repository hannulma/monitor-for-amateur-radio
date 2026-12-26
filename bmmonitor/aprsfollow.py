"""APRS-asemakortti, asemien seuranta ja hätäpakettien hälytys (0.52).

Asemakortti: mitä oma radio on kuullut asemasta (30 vrk:n paketit), sen reitti, kommentti ja viestit.
Seuranta: ilmoitus, kun asema alkaa taas kuulua, lähtee liikkeelle, saapuu alueelle tai poistuu sieltä tai hiljenee.
Sijainnit ovat asemien itse lähettämiä. Seurattavan aseman paketit tulevat omalta radiolta ja APRS-IS:stä (b/-suodatin).
Hätäpaketti: Mic-E:n sijaintikommentti Emergency tai teksti !EMERGENCY! (aprs.org/aprs12/EmergencyCode.txt).
Ohjelma vain ilmoittaa siitä käyttäjälle: mitään ei lähetetä eteenpäin.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path

from .aprsdevice import identify, mice_split, name as device_name
from .aprsfreq import parse_freq
from .aprsrx import PERIODS, _pos_sym, km, parse_position, parse_symbol, symbol_kind, valid_source
from .hamcall import is_ham_call
from .i18n import dist, tr
from .rigdesk import APRS_2M

log = logging.getLogger("bmmonitor.aprsfollow")

ON = ("heard", "move", "area", "silent")        # mistä ilmoitetaan
MAX_FOLLOW = 50
DEFAULT_EMERGENCY = {"enabled": True, "quiet": True, "sms": False}     # quiet = pääsee läpi hiljaisina tunteina
MOVE_KM, REST_KM, REST_S = 0.5, 0.3, 1800       # lähtö: yli 500 m lepopaikasta; lepoon: 30 min alle 300 m:n alueella
MOVE_GAP = 3600                                  # sama asema lähtee liikkeelle enintään kerran tunnissa
MAX_KMH = 1500                                   # nopeampi siirtymä on virheellinen sijainti
EMG_KM = 300                                     # APRS-IS:n hätäpaketit tältä säteeltä; oma radio ja seuratut aina
EMG_AGAIN, EMG_KEEP = 3600, 6 * 3600             # sama hätä ilmoitetaan uudelleen tunnin päästä; ilman paketteja unohtuu
TRACK_DAYS = 30


# --------------------------------------------------------------------------
# Paketin teksti ja hätätila
# --------------------------------------------------------------------------
def _clean(s: str) -> str:
    s = re.sub(r"!w..!|!W..!", "", s)                       # DAO-lisätarkkuus
    s = re.sub(r"\|[!-{]{4,14}\|", "", s)                   # telemetria kommentissa
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s)
    return re.sub(r"\s+", " ", s).strip()[:160]


def station_text(dest: str, info: bytes) -> dict:
    """Aseman oma teksti ja liike: {"comment", "status", "course" (°), "speed" (km/h), "alt" (m)}; vain löytyneet."""
    out: dict = {}
    if not info:
        return out
    t, s = chr(info[0]), info.decode("utf-8", "replace")
    if t == ">":
        out["status"] = _clean(re.sub(r"^\d{6}z", "", s[1:]))
        return out
    if t in "`'\x1c\x1d" and len(info) >= 9:
        sp, dc, se = info[4] - 28, info[5] - 28, info[6] - 28
        speed, course = sp * 10 + dc // 10, (dc % 10) * 100 + se
        speed, course = speed - 800 if speed >= 800 else speed, course - 400 if course >= 400 else course
        if 0 <= speed < 800 and 0 <= course <= 360:
            out["speed"] = round(speed * 1.852)
            if speed:
                out["course"] = course % 360
        typ, rest, dev = mice_split(info)                       # laitteen tunniste ei ole kommenttia
        m = re.search(r"([!-{]{3})\}", rest[:5])
        if m:
            v = 0
            for ch in m[1]:
                v = v * 91 + ord(ch) - 33
            out["alt"] = v - 10000
            rest = rest[:m.start()] + rest[m.end():]
        if not dev and typ in ("`", "'") and re.search(r"[_\"(|^*)/][!-~]$", rest):       # tunniste, jota luettelossa ei ole
            rest = rest[:-2]
        out["comment"] = _clean(rest)
    elif t in "!=/@":
        body = info.decode("latin-1")
        body = body[8:] if t in "/@" else body[1:]
        ps = _pos_sym(body)
        if not ps or ps[2][1:] == "_":
            return out
        rest = ps[3].encode("latin-1").decode("utf-8", "replace")
        if not body[:1].isdigit() and len(body) >= 13 and body[10] != " ":      # pakattu: suunta ja nopeus tai korkeus
            c, v, typ = ord(body[10]) - 33, ord(body[11]) - 33, ord(body[12]) - 33
            if typ & 0x18 == 0x10:
                out["alt"] = round(1.002 ** (c * 91 + v) * 0.3048)
            elif 0 <= c <= 89:
                out["speed"] = round((1.08 ** v - 1) * 1.852)
                if out["speed"]:
                    out["course"] = c * 4
        m = re.match(r"(\d{3})/(\d{3})", rest)
        if m and int(m[1]) <= 360:
            out["speed"] = round(int(m[2]) * 1.852)
            if out["speed"]:
                out["course"] = int(m[1]) % 360
            rest = rest[7:]
        m = re.search(r"/A=(-?\d{5,6})", rest)
        if m:
            out["alt"] = round(int(m[1]) * 0.3048)
            rest = rest[:m.start()] + rest[m.end():]
        out["comment"] = _clean(re.sub(r"^PHG\d{4}\S?/?", "", rest).lstrip("/"))
    return {k: v for k, v in out.items() if v not in ("", None)}


def emergency(dest: str, info: bytes) -> str:
    """"mice" = radion sijaintikommentti Emergency, "text" = !EMERGENCY! kommentissa, "" = ei hätää. !TESTALARM! on harjoitus."""
    if not info:
        return ""
    t, d = chr(info[0]), dest.split("-")[0]
    if t in "`'\x1c\x1d" and len(d) == 6 and all(c.isdigit() or c == "L" for c in d[:3]) and parse_position(dest, info):
        return "mice"
    return "text" if t in "!=/@>`'\x1c\x1d" and b"!EMERGENCY!" in info.upper() else ""


# --------------------------------------------------------------------------
# Asetukset
# --------------------------------------------------------------------------
def normalize_follow(items) -> list[dict]:
    out, seen = [], set()
    for it in items or []:
        if not isinstance(it, dict):
            raise ValueError(tr("Virheellinen valinta"))
        call = str(it.get("call") or "").strip().upper()
        if not re.match(r"^[A-Z0-9]{3,6}(-[0-9A-Z]{1,2})?$", call) or not is_ham_call(call):
            raise ValueError(tr("Virheellinen kutsu: {x}", x=call or "?"))
        if call in seen:
            continue
        seen.add(call)
        o = {"call": call, "on": [k for k in ON if k in (it.get("on") or [])]}
        try:
            o["silent_min"] = max(10, min(7 * 1440, int(it.get("silent_min") or 60)))
            a = it.get("area") or {}
            lat, lon = a.get("lat"), a.get("lon")
            o["area"] = {"km": max(0.2, min(500.0, round(float(a.get("km") or 5), 1))), "name": _clean(str(a.get("name") or ""))[:30],
                         "lat": round(float(lat), 5) if lat is not None else None, "lon": round(float(lon), 5) if lon is not None else None}
        except (TypeError, ValueError):
            raise ValueError(tr("Virheellinen valinta")) from None
        if (lat is None) != (lon is None) or (lat is not None and not (-90 <= o["area"]["lat"] <= 90 and -180 <= o["area"]["lon"] <= 180)):
            raise ValueError(tr("Virheellinen valinta"))
        out.append(o)
    if len(out) > MAX_FOLLOW:
        raise ValueError(tr("Enintään {n} seurattavaa asemaa", n=MAX_FOLLOW))
    return out


def normalize_emergency(new: dict, old: dict | None) -> dict:
    out = {**DEFAULT_EMERGENCY, **(old or {})}
    for k in DEFAULT_EMERGENCY:
        if k in (new or {}):
            out[k] = bool(new[k])
    return out


def dist_text(a, b) -> str:
    """"12 km KO" kohdasta a kohtaan b käyttäjän yksiköillä."""
    from .services import bearing_name
    d = km(a[0], a[1], b[0], b[1])
    return f"{dist(d, 1 if d < 10 else 0)} {bearing_name(a[0], a[1], b[0], b[1])}"


# --------------------------------------------------------------------------
class AprsFollow:
    """AprsRx.follow: saa kaikki kuullut paketit (on_packet) ja säilyttää seurannan tilan tiedostossa follow.json."""

    def __init__(self, rx, path: Path | None = None):
        self.rx, self.path = rx, path
        self.state: dict[str, dict] = {}         # kutsu → {"last", "src", "lat", "lon", "pt", "ax", "ay", "at", "moving", "moved_at", "inside", "silent"}
        self.emg: dict[str, dict] = {}           # kutsu → {"kind", "since", "last", "alerted", "source", "lat", "lon"}
        self.saved = 0.0
        self.dirty = False
        rx.db.execute("CREATE TABLE IF NOT EXISTS track (call TEXT, ts REAL, lat REAL, lon REAL)")        # seurattujen sijainnit APRS-IS:stä
        rx.db.execute("CREATE INDEX IF NOT EXISTS track_call ON track(call, ts)")
        rx.db.execute("""CREATE TABLE IF NOT EXISTS sta_info (call TEXT PRIMARY KEY, ts REAL, comment TEXT, status TEXT, course INTEGER,
                         speed INTEGER, alt INTEGER, dev TEXT)""")
        if "dev" not in {r[1] for r in rx.db.execute("PRAGMA table_info(sta_info)")}:                    # 0.52.0b1–b2:n taulu
            rx.db.execute("ALTER TABLE sta_info ADD COLUMN dev TEXT")
        try:
            d = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
            self.state = {k: v for k, v in (d.get("state") or {}).items() if isinstance(v, dict)}
            self.emg = {k: v for k, v in (d.get("emg") or {}).items() if isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            log.warning("follow.json ei kelpaa, aloitetaan tyhjästä")

    # ---------------- asetukset ----------------
    def items(self) -> dict[str, dict]:
        return {f["call"]: f for f in self.rx.cfg.get("follow") or []}

    @property
    def emg_cfg(self) -> dict:
        return {**DEFAULT_EMERGENCY, **(self.rx.cfg.get("emergency") or {})}

    def is_filter(self) -> str:
        calls = sorted(self.items())
        return "b/" + "/".join(calls) if calls else ""

    def wants(self, line: str) -> bool:
        return line.partition(">")[0].upper() in self.items()

    def _state(self, call: str, now: float) -> dict:
        """Aseman tila; juuri seurantaan otetulle haetaan tallesta, milloin ja missä se on viimeksi kuultu."""
        s = self.state.get(call)
        if s is None:
            s = self.state[call] = {}
            db = self.rx.db
            r = db.execute("SELECT ts, lat, lon, sym FROM packets WHERE src = ? AND lat IS NOT NULL AND ts < ? ORDER BY ts DESC LIMIT 1", (call, now)).fetchone()
            r = (*r, "rf") if r else None
            for x in db.execute("SELECT ts, lat, lon, sym, source FROM extra WHERE name = ? AND kind IN ('sta', 'wx') AND ts < ?", (call, now)):
                if not r or x[0] > r[0]:
                    r = x
            if r:
                s.update(last=r[0], src="is" if r[4] == "is" else "rf", **({"sym": r[3]} if r[3] else {}))
                if r[1] is not None:
                    s.update(lat=r[1], lon=r[2], pt=r[0], ax=r[1], ay=r[2], at=r[0], moving=False)
            self.dirty = True
        return s

    def area(self, f: dict):
        """(lat, lon, km) – ilman omaa pistettä kotisijainnin ympärillä."""
        a, home = f.get("area") or {}, self.rx._home()
        if a.get("lat") is not None:
            return a["lat"], a["lon"], a["km"]
        return (home[0], home[1], a.get("km") or 5) if home else None

    # ---------------- paketit ----------------
    def on_packet(self, src: str, dest: str, info: bytes, source: str, now: float, via: str = "", direct: bool = False):
        """source: rf = oma radio kuuli aseman, gate = iGate välitti sen radioon, is = APRS-IS."""
        if not info or not valid_source(src):
            return
        pos = parse_position(dest, info)
        tx, dev = station_text(dest, info), identify(dest, info)
        if tx or dev:
            self.rx.db.execute("""INSERT INTO sta_info (call, ts, comment, status, course, speed, alt, dev) VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(call) DO UPDATE SET ts = excluded.ts, comment = COALESCE(excluded.comment, comment),
                status = COALESCE(excluded.status, status), course = CASE WHEN ? THEN excluded.course ELSE course END,
                speed = CASE WHEN ? THEN excluded.speed ELSE speed END, alt = COALESCE(excluded.alt, alt),
                dev = COALESCE(excluded.dev, dev)""",
                               (src, now, tx.get("comment"), tx.get("status"), tx.get("course"), tx.get("speed"), tx.get("alt"),
                                json.dumps(dev, ensure_ascii=False) if dev else None, bool(pos), bool(pos)))
            self.rx.pending += 1
        f = self.items().get(src)
        if f:
            self._follow(f, pos, parse_symbol(dest, info) if pos else None, source, now)
        self._emergency(src, dest, info, pos, source, now, f)

    def _follow(self, f: dict, pos, sym: str | None, source: str, now: float):
        call, on = f["call"], f["on"]
        s = self._state(call, now)
        prev = s.get("last")
        gap = f.get("silent_min", 60) * 60
        where = tr("Kuultu radiolla") if source == "rf" else tr("Tieto verkosta (APRS-IS)")
        if "heard" in on and (not prev or now - prev > gap):
            self._event(call, tr("{call} kuuluu taas", call=call) if prev else tr("{call} kuuluu", call=call), self._place(pos or self._pos(s), where), "ok")
        s.update(last=now, src=source, silent=False, **({"sym": sym} if sym else {}))
        self.dirty = True
        if not pos:
            return
        old = self._pos(s)
        if old:
            d = km(old[0], old[1], *pos)
            if d > 1 and d / max(1.0, now - (s.get("pt") or 0)) * 3600 > MAX_KMH:
                return                                    # mahdoton siirtymä: yksittäinen virheellinen sijainti
        if source != "rf" and (not old or old != pos or now - (s.get("tt") or 0) > 3600):
            self.rx.db.execute("INSERT INTO track (call, ts, lat, lon) VALUES (?,?,?,?)", (call, now, *pos))
            self.rx.pending += 1
            s["tt"] = now
        self._move(f, s, pos, where, now)
        self._area(f, s, pos, now)
        s.update(lat=pos[0], lon=pos[1], pt=now)

    def _move(self, f: dict, s: dict, pos, where: str, now: float):
        """Lepopaikka (ax, ay) vaihtuu vasta, kun asema on ollut paikallaan; ryömivä GPS-virhe ei siirrä sitä."""
        if s.get("ax") is None:
            s.update(ax=pos[0], ay=pos[1], at=now, moving=False)
            return
        if s.get("moving") and now - (s.get("pt") or 0) > REST_S:
            s["moving"] = False
        d = km(s["ax"], s["ay"], *pos)
        if s.get("moving"):
            if d > REST_KM:
                s.update(ax=pos[0], ay=pos[1], at=now)
            elif now - s["at"] > REST_S:
                s["moving"] = False
        elif d > MOVE_KM:
            s.update(ax=pos[0], ay=pos[1], at=now, moving=True)
            if "move" in f["on"] and now - (s.get("moved_at") or 0) > MOVE_GAP:
                s["moved_at"] = now
                self._event(f["call"], tr("{call} lähti liikkeelle", call=f["call"]), self._place(pos, where), "info")

    def _area(self, f: dict, s: dict, pos, now: float):
        a = self.area(f)
        if not a:
            return
        key, d = f"{a[0]:.4f},{a[1]:.4f},{a[2]}", km(a[0], a[1], *pos)
        old = self._pos(s)
        was = s.get("inside") if s.get("akey") == key else (km(a[0], a[1], *old) <= a[2] if old else None)       # alue muuttui: verrataan edelliseen paikkaan
        inside = d <= a[2] if was is None else d <= a[2] + max(0.1, a[2] * 0.1) if was else d <= a[2]      # reunalla ei sahata
        s.update(inside=inside, akey=key)
        if was is None or was == inside or "area" not in f["on"]:
            return
        name = (f.get("area") or {}).get("name") or (tr("kotialue") if (f.get("area") or {}).get("lat") is None else tr("valittu alue"))
        self._event(f["call"], tr("{call} saapui: {a}", call=f["call"], a=name) if inside else tr("{call} poistui: {a}", call=f["call"], a=name),
                    self._place(pos, ""), "ok" if inside else "info")

    def _emergency(self, src: str, dest: str, info: bytes, pos, source: str, now: float, f: dict | None):
        kind = emergency(dest, info)
        e = self.emg.get(src)
        if not kind:
            if e and (pos or info[:1] == b">") and now - e["last"] < EMG_KEEP:        # uusi paketti ilman hätätilaa: ohi
                del self.emg[src]
                self.dirty = True
                if e.get("alerted"):
                    self._event(src, tr("{call}: hätätila päättyi", call=src), tr("Asema lähettää taas tavallisia paketteja."), "ok", service="aprsemg")
            return
        home = self.rx._home()
        at = pos or (e and self._pos(e)) or None
        if source == "is" and not f and not (is_ham_call(src) and home and at and km(*home, *at) <= EMG_KM):
            return
        if not e:
            e = self.emg[src] = {"since": now, "alerted": 0}
        e.update(kind=kind, last=now, source=source, sym=parse_symbol(dest, info) or e.get("sym"), **({"lat": pos[0], "lon": pos[1]} if pos else {}))
        self.dirty = True
        if self.emg_cfg["enabled"] and now - e["alerted"] > EMG_AGAIN:
            e["alerted"] = now
            body = " ".join(x for x in (self._place(at, tr("Kuultu radiolla") if source == "rf" else tr("Tieto verkosta (APRS-IS)")) + ".",
                                        tr("Voi olla myös vahinko: ota asemaan ensin yhteyttä. Jos hätä on todellinen, soita hätänumeroon.")) if x)
            self._event(src, tr("APRS-HÄTÄVIESTI: {call}", call=src), body, "bad", service="aprsemg", urgent=self.emg_cfg["quiet"],
                        sms=self.emg_cfg["sms"], sms_text=tr("APRS-HÄTÄ {call} {p}", call=src, p=self._place(at, "")).strip())
        self.rx.mon.touch()

    # ---------------- ilmoitukset ----------------
    @staticmethod
    def _pos(s: dict):
        return (s["lat"], s["lon"]) if s.get("lat") is not None else None

    def _place(self, pos, how: str) -> str:
        home = self.rx._home()
        where = dist_text(home, pos) if pos and home else ""
        return " · ".join(x for x in (where, how) if x)

    def _event(self, call: str, title: str, body: str, level: str, service: str = "aprsfollow", urgent: bool = False, sms: bool | None = None,
               sms_text: str = ""):
        w = self.rx.mon.watcher
        w.seq += 1
        w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": service,
                             "service_title": tr("APRS-hätäviestit") if service == "aprsemg" else tr("Seurattavat asemat"), "title": title, "body": body,
                             "level": level, "call": call, "tg": None, "via": "", **({"urgent": True} if urgent else {})})
        if self.rx.cfg.get("follow_sms") if sms is None else sms:
            self.rx.mon.hub.announce("", sms_text or f"{title} {body}"[:67], source=service)
        self.rx.mon.touch()

    def tick(self, now: float | None = None):
        """Minuutin välein: hiljenneet asemat, vanhentuneet hätätilat ja tilan tallennus."""
        now = now or time.time()
        items = self.items()
        for call, f in items.items():
            s = self.state.get(call) or {}
            lim = f.get("silent_min", 60) * 60
            if not s.get("last") or s.get("silent") or now - s["last"] <= lim or not self._receiving(s.get("src"), lim, now):
                continue
            s["silent"], s["moving"], self.dirty = True, False, True
            if "silent" in f["on"]:
                self._event(call, tr("{call} hiljentyi", call=call), " · ".join(x for x in (
                    tr("Ei paketteja {m} minuuttiin", m=int((now - s["last"]) // 60)), self._place(self._pos(s), "")) if x), "info")
        for call in [c for c, e in self.emg.items() if now - e["last"] > EMG_KEEP]:
            del self.emg[call]
            self.dirty = True
        for call in [c for c in self.state if c not in items]:
            del self.state[call]
            self.dirty = True
        if self.dirty and now - self.saved > 50:
            self.save(now)

    def _receiving(self, src: str | None, lim: float, now: float) -> bool:
        """Hiljaisuus tarkoittaa jotain vain, jos se lähde, josta asema viimeksi kuultiin, on toiminut koko ajan."""
        if src == "is":
            c = getattr(self.rx.mon, "hub", None)
            c = getattr(c, "aprs", None)
            return bool(c and c.connected and now - (getattr(c, "since", None) or now) >= lim)
        st = self.rx.status
        return bool(st.get("connected") and st.get("since") and now - st["since"] >= lim and st.get("last") and now - st["last"] < lim)

    def save(self, now: float | None = None):
        self.saved, self.dirty = now or time.time(), False
        if self.path is None:
            return
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"state": self.state, "emg": self.emg}), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as e:
            log.warning("follow.json: %s", e)

    def prune(self, now: float):
        self.rx.db.execute("DELETE FROM track WHERE ts < ?", (now - TRACK_DAYS * 86400,))
        self.rx.db.execute("DELETE FROM sta_info WHERE ts < ?", (now - TRACK_DAYS * 86400,))

    # ---------------- sivulle ----------------
    def snapshot(self) -> dict:
        home = self.rx._home()

        def one(call, s):
            p = self._pos(s)
            return {"call": call, "last": s.get("last"), "src": s.get("src"), "lat": s.get("lat"), "lon": s.get("lon"), "sym": s.get("sym"),
                    "km": round(km(*home, *p), 1) if p and home else None}
        now = time.time()
        states = [(f, self._state(c, now + 1)) for c, f in self.items().items()]

        def inside(f, s):
            a, p = self.area(f) if "area" in f["on"] else None, self._pos(s)
            return bool(a and p and km(a[0], a[1], *p) <= a[2])
        return {"follow": [{**one(f["call"], s), "moving": bool(s.get("moving")), "inside": inside(f, s), "silent": bool(s.get("silent"))} for f, s in states],
                "emg": [{**one(c, e), "kind": e["kind"], "since": e["since"], "src": e["source"]} for c, e in self.emg.items()]
                if self.emg_cfg["enabled"] else []}

    def card(self, call: str, period: str, home) -> dict:
        """Asemakortin tiedot omalla lukuyhteydellä (taustasäie)."""
        since = time.time() - PERIODS.get(period, PERIODS["24h"])
        db = self.rx._reader()
        try:
            rows = db.execute("SELECT ts, via, direct, path, lat, lon, sym, radios FROM packets WHERE src = ? AND ts > ? ORDER BY ts DESC LIMIT 20000",
                              (call, since)).fetchall()
            net = db.execute("SELECT ts, lat, lon FROM track WHERE call = ? AND ts > ? ORDER BY ts DESC LIMIT 5000", (call, since)).fetchall()
            ex = db.execute("SELECT kind, source, ts, lat, lon, sym, reporter, data FROM extra WHERE name = ? AND kind IN ('sta', 'wx') ORDER BY ts DESC",
                            (call,)).fetchall()
            inf = db.execute("SELECT ts, comment, status, course, speed, alt, dev FROM sta_info WHERE call = ?", (call,)).fetchone()
            pos = self.rx.positions(db, [call]).get(call)
        finally:
            db.close()
        pts = [(ts, la, lo, "rf") for ts, _, _, _, la, lo, _, _ in rows if la is not None] + [(ts, la, lo, "is") for ts, la, lo in net]
        pts += [(e[2], e[3], e[4], "is") for e in ex if e[0] == "sta" and e[1] == "is" and e[3] is not None and e[2] > since and not net]
        pts.sort()
        track: list[list] = []
        for ts, la, lo, s in pts:
            if track and [la, lo] == track[-1][1:3]:
                track[-1][4] = ts                          # sama paikka: vain viimeisin aika
            else:
                track.append([ts, la, lo, s, ts])
        if len(track) > 600:                               # pitkä reitti harvennetaan, päätepisteet säilyvät
            k = len(track) / 600
            track = [track[int(i * k)] for i in range(600)] + [track[-1]]
        if not track and pos:
            track = [[None, pos[0], pos[1], "rf", None]]
        names = {r["id"]: r.get("name") or r["id"] for r in self.rx.cfg.get("radios") or []}
        how = Counter("" if d else v for _, v, d, *_ in rows)
        base = call.split("-")[0]
        sym = next((r[6] for r in rows if r[6]), None) or next((e[5] for e in ex if e[5]), None)
        wx = next((json.loads(e[7]) for e in ex if e[0] == "wx" and e[7]), None)
        last = track[-1] if track else None
        dists = [km(track[i][1], track[i][2], track[i + 1][1], track[i + 1][2]) for i in range(len(track) - 1)]
        hub = getattr(self.rx.mon, "hub", None)
        info = dict(zip(("ts", "comment", "status", "course", "speed", "alt"), inf)) if inf else {}
        dev = json.loads(inf[6]) if inf and inf[6] else None
        local = (APRS_2M.get(self.rx.desk.cc().upper()),)                   # maan oma APRS-taajuus ei ole kuuntelutaajuus
        freq = parse_freq(info.get("comment"), local) or parse_freq(info.get("status"), local)
        msgs = [{k: m.get(k) for k in ("time", "from", "to", "text", "dir", "status")} for m in list(getattr(hub, "aprs_msgs", None) or [])
                if call in (m.get("from"), m.get("to"))][:10]
        return {"ok": True, "call": call, "sym": sym, "kind": symbol_kind(sym), "period": period,
                "packets": len(rows), "direct": sum(1 for r in rows if r[2]), "first": rows[-1][0] if rows else None, "last_rf": rows[0][0] if rows else None,
                "last_is": max([e[2] for e in ex if e[1] == "is"] + [n[0] for n in net[:1]], default=None),
                "gate": next((e[6] for e in ex if e[1] == "is" and e[6]), ""),
                "how": [{"via": v, "n": n} for v, n in how.most_common(6)],
                "heard": [{"ts": ts, "via": v, "direct": bool(d), "path": p or "", "km": round(km(*home, la, lo), 1) if home and la is not None else None,
                           "radios": [names[x] for x in (rd or "").split(",") if x in names]} for ts, v, d, p, la, lo, _, rd in rows[:25]],
                "track": track, "track_km": round(sum(dists), 1), "lat": last[1] if last else None, "lon": last[2] if last else None,
                "info": info, "wx": wx, "freq": freq, "dev": {"name": device_name(dev), "cls": dev[2]} if dev else None,
                "msgs": msgs, "others": sorted(c for c in self.rx.heard_src if c != call and c.split("-")[0] == base),
                "follow": self.items().get(call), "emg": self.emg.get(call), "own": self.rx._own(call)}

