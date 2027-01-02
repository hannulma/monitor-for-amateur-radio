"""ACARS/VDL2 (ja HFDL): lentokoneiden tekstiviestit omalta vastaanottimelta lähiverkosta (Valvonta-välilehti).

Lähteet (ohjelma ei hae mitään internetistä eikä välitä viestejä eteenpäin; viestit vain muistissa, näytetään paikallisesti):
- UDP: dekooderi lähettää JSON-viestit ohjelmalle, esim. acarsdec `-j kone:5550` (tai `--output json:udp:host=kone,port=5550`),
  dumpvdl2 `--output decoded:json:udp:address=kone,port=5555`, vdlm2dec `-j kone:5555`.
- TCP: acars_router (SDR-Enthusiasts / ACARS Hub -kokonaisuus) jakaa rivikohtaista JSONia porteissa 15550 (ACARS),
  15555 (VDLM2) ja 15556 (HFDL); ohjelma yhdistää niihin ja yhdistää katkon jälkeen uudelleen.
Tuetut JSON-muodot: acarsdec/vdlm2dec (tail, flight, label, text, freq), dumpvdl2 (vdl2.avlc.acars), dumphfdl
(hfdl.lpdu…acars). parse() tekee niistä yhteisen muodon. Pitkän viestin palat näytetään, kunnes koko viesti on koossa.
Lennonjohdon viestit (CPDLC, dumpvdl2:n x25-osa): cpdlc.py. Koneiden paikat ja maa-asemat yhteyskehyksistä: vdl2link.py. Selkokielinen tulkinta tehdään selaimessa (static/js/23-tulkki.js)."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import deque

from . import cpdlc, vdl2link
from .ranges import heard
from .rxwatch import hit

log = logging.getLogger("bmmonitor.acars")

KEEP = 500
LOG_S, LOG_MAX = 24 * 3600, 8000          # luettelosta pudonneet viestit tiedostoon tallennusta varten: vain muistissa, ei levyllä
FRESH_S = 120                # s: näin tuore paikka kelpaa kuuluvuuskuvioon
BIG = 30_000                 # kootun tiedoston enimmäispituus merkkeinä
# viestilajit, joita käyttäjä voi piilottaa (static/js/28-viestilajit.js): luettelossa acars.hide, kartalla adsb.msg_hide
KINDS = ("pos", "time", "tech", "fault", "wx", "atc", "text", "ack", "other")
DEFAULT_ACARS = {"enabled": False, "udp": "5550, 5555", "tcp": "", "text_only": True, "hide": []}
HOSTPORT_RE = re.compile(r"^([A-Za-z0-9.-]{1,253}|\[[0-9A-Fa-f:.]{2,45}\]):(\d{1,5})$")


def _ports(s) -> list[int]:
    out = []
    for p in re.split(r"[\s,;]+", str(s or "")):
        if p.isdigit() and 1024 <= int(p) <= 65535 and int(p) not in out:
            out.append(int(p))
    return out[:4]


def _hosts(s) -> list[str]:
    out = []
    for h in re.split(r"[\s,;]+", str(s or "")):
        if h and HOSTPORT_RE.match(h) and 1 <= int(h.rsplit(":", 1)[1]) <= 65535 and h not in out:
            out.append(h)
    return out[:4]


def kinds(v) -> list[str]:
    """Piilotettavat viestilajit: vain tunnetut, aina samassa järjestyksessä."""
    return [k for k in KINDS if k in v] if isinstance(v, (list, tuple)) else []


def normalize_acars(new: dict | None, old: dict | None = None) -> dict:
    out = {**DEFAULT_ACARS, **(old or {})}
    n = new or {}
    if "enabled" in n:
        out["enabled"] = bool(n["enabled"])
    if "text_only" in n:
        out["text_only"] = bool(n["text_only"])
    if "hide" in n:
        out["hide"] = kinds(n["hide"])
    if "udp" in n:
        out["udp"] = ", ".join(str(p) for p in _ports(n["udp"]))
    if "tcp" in n:
        out["tcp"] = ", ".join(_hosts(n["tcp"]))
    return out


def _hex(v) -> str:
    if isinstance(v, int):
        return f"{v:06X}"
    v = str(v or "").strip().upper()
    return v if re.fullmatch(r"[0-9A-F]{6}", v) else ""


def _find(d, key, depth=0):
    """Etsii sisäkkäisestä rakenteesta ensimmäisen avaimen `key` sanakirjan (dumphfdl)."""
    if depth > 8 or not isinstance(d, dict):
        return None
    if isinstance(d.get(key), dict):
        return d[key]
    for v in d.values():
        if isinstance(v, dict):
            r = _find(v, key, depth + 1)
            if r is not None:
                return r
    return None


def _freq_mhz(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f > 1e6:
        f /= 1e6
    elif f > 1e3:        # kHz (HFDL)
        f /= 1e3
    return round(f, 3) if f > 0 else None


def _part(a: dict) -> bool:
    """Onko tämä vain pala pidemmästä viestistä? libacars kertoo sen: dumpvdl2 "reassembly", acarsdec "assstat". Jos alku jäi
    kuulematta, tila on "skipped", mutta lohkon järjestyskirjain ei ole A tai viesti jatkuu ("more")."""
    st = str(a.get("reassembly") or a.get("assstat") or "").lower()
    seq = str(a.get("msg_num_seq") or "") or str(a.get("msgno") or "")[3:4]
    return st in ("in progress", "out of sequence") or (st in ("skipped", "duplicate") and (a.get("more") is True or seq not in ("", "A")))


def _last(a: dict) -> bool:
    """Onko tämä viestin viimeinen lohko? Kaikki dekooderit eivät kerro sitä."""
    return a.get("more") is False and str(a.get("reassembly") or "").lower() != "in progress"


def _num(m: dict) -> str:
    """Viestin numero ilman lohkon järjestyskirjainta: D55A ja D55B ovat saman viestin palat, samoin 809A ja 809B (A220 aloittaa numeron
    numerolla eikä kirjaimella). Osiin jaetulla tiedostolla sen numero."""
    if m.get("mf") is not None:
        return f"F{m['mf']}"
    return m["msgno"][:3] if re.fullmatch(r"[A-Z\d]\d\d[A-Z]", m["msgno"]) else m["msgno"]


def _join(m: dict, old: dict | None) -> dict:
    """Saman viestin kuullut palat yhdeksi riviksi järjestyksessä; puuttuvan kohdalla on …. Kun kaikki palat on kuultu, viesti on kokonainen,
    vaikka dekooderi ei olisi koonnut sitä (palat tulivat väärässä järjestyksessä)."""
    seq = f"{m['seg']:03d}" if m.get("mf") is not None else m["msgno"][3:4] or m["msgno"]
    first = "001" if m.get("mf") is not None else "A"
    bits = {**((old or {}).get("bits") or {}), seq: m["text"]}
    text, prev, holes = "", None, False
    end = seq if m.get("last") else (old or {}).get("end")
    for s in sorted(bits):
        gap = prev is not None and (int(s) - int(prev) > 1 if first == "001" else len(s) == len(prev) == 1 and ord(s) - ord(prev) > 1)
        text += (" … " if gap else "") + bits[s]
        holes = holes or gap
        prev = s
    k = (old or {}).get("k") or f"{_num(m)}@{m['t']:.0f}"
    if m.get("mf") is None and len(seq) == 1 and not holes and sorted(bits)[0] == first and prev == end:
        return {**m, "text": text[:BIG], "part": False, "k": k}
    if sorted(bits)[0] > first and len(seq) == len(first):
        text = "…" + text
    return {**m, "end": end, "text": text[:3000], "bits": bits, "num": _num(m), "blk": [s.lstrip("0") for s in sorted(bits) if s.strip("0")], "k": k}


def _file(a: dict) -> dict:
    """Useaan viestiin jaettu pakattu tiedosto (MIAM): libacars kokoaa ja avaa sen viimeisen osan kohdalla. Yhteen viestiin mahtuvan
    pakkauksen avaa selaimen tulkki."""
    mi = a.get("miam") if isinstance(a.get("miam"), dict) else {}
    req, seg = mi.get("file_transfer_request"), mi.get("file_segment")
    f = req if isinstance(req, dict) else seg if isinstance(seg, dict) else None
    if f is None or not isinstance(f.get("file_id"), int):
        return {}
    out = {"mf": f["file_id"], "seg": 0 if f is req else int(f.get("segment_id") or 0), "part": True}
    out["text"] = "" if f is req else str(a.get("msg_text") or "")[7:3000]          # ilman osan otsikkoa (S, tiedosto, osa)
    pdu = _find(f, "data") if f is seg and isinstance(f.get("miam_core"), dict) else None
    ac = (pdu or {}).get("acars") if isinstance((pdu or {}).get("acars"), dict) else {}
    msg = ac.get("message") or _find(pdu or {}, "message")
    text = msg.get("text") if isinstance(msg, dict) else None
    if isinstance(text, str) and text.strip():
        out.update(part=False, text=text[:BIG], inner={"l": str(ac.get("label") or "")[:4], "s": str(ac.get("sublabel") or "")[:4]})
    return out


def _parse_adsc(v: dict, avlc: dict) -> dict | None:
    """Koneen sijaintiraportti lennonjohdolle (ADS-C, versio 2). Tekstin tilalla on ohjelman kokoama rivi."""
    d = vdl2link.adsc(avlc["x25"])
    if not d or "lat" not in d:
        return None
    src, dst = avlc.get("src") or {}, avlc.get("dst") or {}
    return {"t": float((v.get("t") or {}).get("sec") or time.time()), "kind": "VDL2", "freq": _freq_mhz(v.get("freq")), "hex": _hex(src.get("addr")), "reg": "", "flight": "",
            "label": "ADS-C", "text": vdl2link.adsc_text(d), "msgno": f"C{d.get('c', '')}", "level": v.get("sig_level"), "up": False, "gs": str(dst.get("addr") or "").upper()[:6], "adsc": d}


def _parse_atc(v: dict, avlc: dict) -> dict | None:
    """Lennonjohdon viesti (CPDLC) VDL2-kehyksestä. Koneen tunnus puuttuu kehyksestä: vain 24-bittinen osoite."""
    m = cpdlc.message(_find(avlc["x25"], "cpdlc", -4) or {})
    if m is None:
        return None
    src, dst = avlc.get("src") or {}, avlc.get("dst") or {}
    ac = dst if m["up"] else src
    return {"t": float((v.get("t") or {}).get("sec") or time.time()), "kind": "VDL2", "freq": _freq_mhz(v.get("freq")), "hex": _hex(ac.get("addr")),
            "reg": "", "flight": "", "label": "CPDLC", "text": m["text"][:3000], "msgno": f"{'U' if m['up'] else 'D'}{m['id']}",
            "level": v.get("sig_level"), "up": m["up"], "atc": [{"l": p["l"], "v": p["v"]} for p in m["parts"]], "ack": m["ack"]}


def parse(obj: dict) -> dict | None:
    """Dekooderin JSON → {t, kind, freq, hex, reg, flight, label, text, msgno, level, up} sekä part (pala) ja atc (CPDLC)."""
    if not isinstance(obj, dict):
        return None
    if isinstance(obj.get("vdl2"), dict):
        v = obj["vdl2"]
        avlc = v.get("avlc") or {}
        a = avlc.get("acars")
        if not isinstance(a, dict):
            return (_parse_atc(v, avlc) or _parse_adsc(v, avlc)) if isinstance(avlc.get("x25"), dict) else None
        src, dst = avlc.get("src") or {}, avlc.get("dst") or {}
        up = str(src.get("type") or "").lower() == "ground station"
        ac = dst if up else src
        t = (v.get("t") or {}).get("sec") or time.time()
        return {"t": float(t), "kind": "VDL2", "freq": _freq_mhz(v.get("freq")), "hex": _hex(ac.get("addr")),
                "reg": str(a.get("reg") or "").lstrip(".").upper()[:10], "flight": str(a.get("flight") or "").upper()[:10],
                "label": str(a.get("label") or "")[:4], "text": str(a.get("msg_text") or "")[:3000],
                "msgno": str(a.get("msg_num") or "") + str(a.get("msg_num_seq") or ""),
                "level": v.get("sig_level"), "up": up, "part": _part(a), "last": _last(a), "gs": str((src if up else dst).get("addr") or "").upper()[:6], **_file(a)}
    if isinstance(obj.get("hfdl"), dict):
        h = obj["hfdl"]
        a = _find(h, "acars")
        if a is None:
            return None
        lp = h.get("lpdu") or {}
        src = lp.get("src") or {}
        up = str(src.get("type") or "").lower() == "ground station"
        ac = (lp.get("dst") if up else src) or {}
        t = (h.get("t") or {}).get("sec") or time.time()
        return {"t": float(t), "kind": "HFDL", "freq": _freq_mhz(h.get("freq")), "hex": _hex((ac.get("ac_info") or {}).get("icao")),
                "reg": str(a.get("reg") or "").lstrip(".").upper()[:10], "flight": str(a.get("flight") or "").upper()[:10],
                "label": str(a.get("label") or "")[:4], "text": str(a.get("msg_text") or "")[:3000],
                "msgno": str(a.get("msg_num") or "") + str(a.get("msg_num_seq") or ""), "level": h.get("sig_level"), "up": up, "part": _part(a), "last": _last(a)}
    if any(k in obj for k in ("label", "tail", "text", "flight")) and ("freq" in obj or "timestamp" in obj):
        kind = "VDL2" if obj.get("toaddr") is not None or str(obj.get("app", {}).get("name", "")).lower().startswith("vdlm2") \
            else "ACARS"
        fr = _freq_mhz(obj.get("freq"))
        if fr and 136.0 <= fr <= 137.0 and kind == "ACARS" and obj.get("channel") is None:
            kind = "VDL2"
        bid = str(obj.get("block_id") or "")
        return {"t": float(obj.get("timestamp") or time.time()), "kind": kind, "freq": fr, "hex": _hex(obj.get("icao")),
                "reg": str(obj.get("tail") or "").lstrip(".").upper()[:10], "flight": str(obj.get("flight") or "").upper()[:10],
                "label": str(obj.get("label") or "")[:4], "text": str(obj.get("text") or "")[:3000],
                "msgno": str(obj.get("msgno") or ""), "level": obj.get("level"), "part": _part(obj),
                "up": bid.isalpha(), **_file({"miam": _find(obj.get("libacars") or {}, "miam"), "msg_text": obj.get("text")})}       # ACARS: maasta koneelle -lohkotunnus on kirjain, koneelta numero
    return None


class _Udp(asyncio.DatagramProtocol):
    def __init__(self, feed: "AcarsFeed"):
        self.feed = feed

    def datagram_received(self, data, addr):
        self.feed.feed_bytes(data, f"udp:{addr[0]}")


def _view(m: dict) -> dict:
    """Viesti selaimelle ilman kokoamisen sisäisiä tietoja."""
    return {k: v for k, v in m.items() if k not in ("bits", "end", "last")}


class AcarsFeed:
    def __init__(self, mon, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.msgs: deque[dict] = deque(maxlen=KEEP)
        self.old: deque[dict] = deque(maxlen=LOG_MAX)          # vanhin ensin
        self.dumpfile = ""
        self.seen: deque[tuple] = deque(maxlen=200)
        self.names: dict[str, tuple] = {}         # osoite → (tunnus, lento, aika)
        self.links = vdl2link.Links()
        self.sources: dict[str, dict] = {}
        self.transports = []
        self.tasks: list[asyncio.Task] = []
        self.count = self.news = 0
        self.derived = 0                          # viimeisin viesti, jonka paikan selain on lukenut (fresh, derive)
        self.wake = asyncio.Event()

    @property
    def cfg(self) -> dict:
        c = self.mon.cfg.get("acars")
        if not isinstance(c, dict):
            c = self.mon.cfg["acars"] = dict(DEFAULT_ACARS)
        return c

    def feed_bytes(self, data: bytes, src: str):
        for line in data.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                o = json.loads(line)
                m = parse(o)
            except (ValueError, TypeError):
                o = m = None
            try:
                if isinstance(o, dict) and isinstance(o.get("vdl2"), dict) and self.links.add(o["vdl2"]):
                    self.news += 1                  # selain hakee uudet paikat, vaikka tekstiviestejä ei tulisi
                    self.mon.dirty = True
                if self.links.pos and isinstance(o.get("vdl2"), dict):          # yhteyskehyksen paikka (0,1°) riittää kuuluvuuskuvioon
                    hx, d = self.links.pos
                    self.links.pos = None
                    if 0 <= d["t"] - d["pt"] <= FRESH_S:
                        self._heard(hx, d["lat"], d["lon"], d["pt"], d.get("alt"))
            except (ValueError, TypeError, KeyError, AttributeError) as e:
                log.debug("VDL2-yhteyskehys: %s", e)
            st = self.sources.setdefault(src, {"n": 0, "last": None, "error": None, "ok": True})
            st["last"] = time.time()
            hit(self.mon, "msg", isinstance(o, dict) and vdl2link.is_beacon(o.get("vdl2")))
            if m is None:
                continue
            st["n"] += 1
            self.add(m)

    def add(self, m: dict):
        key = (m["reg"] or m["hex"], m["label"], m["msgno"], m["text"][:80])
        if key in self.seen:        # sama viesti useammalta dekooderilta / taajuudelta
            return
        self.seen.append(key)
        if m["hex"]:
            if m["reg"]:                    # lennonjohdon viesteissä on vain osoite: tunnus muista saman koneen viesteistä
                self.names[m["hex"]] = (m["reg"], m["flight"], m["t"])
                while len(self.names) > 500:
                    self.names.pop(next(iter(self.names)))
            elif m["hex"] in self.names:
                reg, flight, t = self.names[m["hex"]]
                m = {**m, "reg": reg, "flight": m["flight"] or (flight if m["t"] - t < 3 * 3600 else "")}
        if m.get("part") and m["text"] and m.get("mf") is None and any(
                not x.get("part") and x["hex"] == m["hex"] and x["reg"] == m["reg"] and x["label"] == m["label"] and x["up"] == m["up"] and _num(x) == _num(m)
                and abs(m["t"] - x["t"]) < 900 and m["text"] in x["text"] for x in self.msgs):
            return                          # kone toisti palan, joka on jo kokonaisessa viestissä
        if m["text"] or m.get("mf") is not None:          # saman viestin aiemmat palat: uusi pala liitetään niihin, koko viesti korvaa ne
            old = [x for x in self.msgs if x.get("part") and x["hex"] == m["hex"] and x["reg"] == m["reg"] and x["label"] == m["label"]
                   and x["up"] == m["up"] and abs(m["t"] - x["t"]) < (900 if _num(m) else 60)
                   and (_num(x) == _num(m) or (m.get("mf") is not None and x.get("mf") is None and x["msgno"][:3] == m["msgno"][:3]))]
            for p in old:
                self.msgs.remove(p)
            old = [x for x in old if x.get("mf") == m.get("mf")]
            if m.get("part"):
                m = _join(m, old[0] if old else None)
            elif old:                       # sama rivi jatkuu: auki oleva rivi pysyy auki
                m = {**m, "k": old[0].get("k")}
        if len(self.msgs) == KEEP:
            self.old.append(self.msgs[-1])
            while self.old and self.old[0]["t"] < m["t"] - LOG_S:
                self.old.popleft()
        self.count += 1
        m["id"] = self.count
        self.msgs.appendleft(m)
        self.mon.dirty = True
        w = getattr(self.mon, "gpswatch", None)
        if w and not m.get("part"):
            w.message(m)

    def _heard(self, key: str, lat: float, lon: float, t: float, alt_ft=None):
        heard(self.mon, "msg", key, lat, lon, t, alt_ft * 0.3048 if isinstance(alt_ft, (int, float)) and alt_ft > 0 else None)

    def fresh(self, limit: int = 400) -> dict:
        """Koneiden viestit, joista selain ei ole vielä lukenut paikkaa: viestien tulkki toimii selaimessa."""
        out, old = [], self.derived
        for m in [*self.old, *reversed(self.msgs)]:
            if m.get("id", 0) <= old:
                continue
            upto = m["id"]
            if m.get("up") or m.get("part") or not (m["text"].strip() or m.get("adsc")) or m.get("kind") == "HFDL":
                continue
            out.append(_view(m))
            if len(out) >= limit:
                return {"upto": upto, "msgs": out}
        return {"upto": self.count, "msgs": out}

    def derive(self, body: dict) -> int:
        """Selaimen viesteistä lukemat paikat: {upto, pos: [{id, lat, lon, alt (ft), t}]}. Jokainen viesti lasketaan kerran."""
        upto = int(body.get("upto") or 0)
        if not self.derived < upto <= self.count:
            return 0                                # toinen selain ehti ensin
        ids = {m["id"]: m for m in [*self.old, *self.msgs] if self.derived < m.get("id", 0) <= upto}
        self.derived, n = upto, 0
        for p in (body.get("pos") or [])[:1000]:
            m = ids.pop(p.get("id"), None) if isinstance(p, dict) else None
            try:
                lat, lon, t, alt = float(p["lat"]), float(p["lon"]), float(p["t"]), p.get("alt")
            except (KeyError, TypeError, ValueError):
                continue
            key = m and (m["hex"] or m["reg"])
            if not key or not (abs(lat) <= 90 and abs(lon) <= 180) or not 0 <= m["t"] - t <= 1800:
                continue
            w = getattr(self.mon, "gpswatch", None)
            if w:
                w.place(key, lat, lon, t)
            if m["t"] - t <= FRESH_S:               # vanhempi paikka: kone on ehtinyt muualle
                self._heard(key, lat, lon, t, alt)
                n += 1
        return n

    def reconfigure(self):
        self.wake.set()

    async def _stop(self):
        for t in self.transports:
            t.close()
        self.transports = []
        for t in self.tasks:
            t.cancel()
        self.tasks = []

    async def _tcp(self, hp: str):
        host, port = hp.rsplit(":", 1)
        host = host.strip("[]")
        src = f"tcp:{hp}"
        delay = 5
        while True:
            st = self.sources.setdefault(src, {"n": 0, "last": None, "error": None, "ok": False})
            try:
                reader, writer = await asyncio.wait_for(asyncio.open_connection(host, int(port)), 10)
                st.update(ok=True, error=None)
                self.mon.dirty = True
                delay = 5
                try:
                    while True:
                        line = await asyncio.wait_for(reader.readline(), 900)
                        if not line:
                            break
                        self.feed_bytes(line, src)
                finally:
                    writer.close()
            except asyncio.CancelledError:
                raise
            except (OSError, asyncio.TimeoutError, ValueError) as e:
                st.update(ok=False, error=str(e) or e.__class__.__name__)
                self.mon.dirty = True
            await asyncio.sleep(delay)
            delay = min(delay * 2, 300)

    async def _start(self):
        c = self.cfg
        self.sources = {}
        if not c.get("enabled"):
            return
        if self.demo:
            self.tasks.append(asyncio.create_task(self._demo()))
            return
        loop = asyncio.get_running_loop()
        for p in _ports(c.get("udp")):
            src = f"udp:{p}"
            try:
                tr_, _ = await loop.create_datagram_endpoint(lambda: _Udp(self), local_addr=("0.0.0.0", p))
                self.transports.append(tr_)
                self.sources[src] = {"n": 0, "last": None, "error": None, "ok": True, "port": p}
            except OSError as e:
                self.sources[src] = {"n": 0, "last": None, "error": str(e), "ok": False, "port": p}
        for hp in _hosts(c.get("tcp")):
            self.tasks.append(asyncio.create_task(self._tcp(hp)))
        self.mon.dirty = True

    async def run(self):
        while True:
            await self._start()
            await self.wake.wait()
            self.wake.clear()
            await self._stop()

    async def _demo(self):
        import random
        demo = [("OH-LZA", "AY1331", "461E2A", "12", "/AY1331/OFF01/301226/EFHK/EGLL//2JK0 1012/71/0151/0000/"),
                ("OH-LXK", "AY1431", "461F7A", "H1", "A04/A32004,1,1/CCOH-LXK,DEC30,101235,EFHK,EDDB,1431/C105,62201,4000,45,0110,0,0110,45,X/"
                 "CE0035,01787,156,244,6145,284,C83063/EC000001,01675,06261,00975,D3/EE000002,01675,05027,00975,D3/N101,00,00,00,01,00,00,00,7140/"
                 "N201,00,00,00,01,00,00,00,7050/S10826,0825,0934,7140,3222,3017,0869/S20825,0825,0936,7050,3241,3095,0869/"),
                ("SE-RKA", "SK1710", "4AC9E1", "SA", "0EV120513V/"),
                ("OH-ATN", "AY653", "461F91", "Q0", ""),
                ("OH-ATP", "AY317", "461F92", "B9", "/EFVA.TI2/024EFVAA49BA"),
                ("ES-ACC", "LO751", "511234", "80", "3401/ETA HEL 1315 FOB 0058 GATE 22"),
                ("OH-LZE", "AY1382", "461F93", "38", "/AY1382/301226/E 24.158/N 60.690/15072/-------/      /- 20/21770/ 23/\r\n52/")]
        gs, air = {"addr": "10AB20", "type": "Ground station"}, {"addr": "511234", "type": "Aircraft", "status": "Airborne"}
        for src, dst, par in ((gs, {}, [{"name": "nearest_airport_id", "value": "EFHK"}, {"name": "gs_location", "value": {"lat": 60.3, "lon": 25.0}}]),
                              (air, gs, [{"name": "ac_location", "value": {"loc": {"lat": 59.6, "lon": 25.6}, "alt": 21000}}, {"name": "dst_airport", "value": "EFHK"}])):
            self.links.add({"t": {"sec": time.time()}, "avlc": {"src": src, "dst": dst, "xid": {"vdl_params": par}}})
        i = 0
        while True:
            reg, fl, hx, lab, txt = demo[i % len(demo)]
            i += 1
            self.add({"t": time.time(), "kind": random.choice(["ACARS", "VDL2"]), "freq": random.choice([131.725, 136.975, 136.775]),
                      "hex": hx, "reg": reg, "flight": fl, "label": lab, "text": txt, "msgno": f"M{i:02d}A", "level": -20.5, "up": False})
            src = self.sources.setdefault("udp:5550", {"n": 0, "last": None, "error": None, "ok": True, "port": 5550})
            src["n"] += 1
            src["last"] = time.time()
            await asyncio.sleep(random.uniform(6, 14))

    def snapshot(self) -> dict:
        return {"enabled": bool(self.cfg.get("enabled")), "count": self.count, "news": self.news,
                "sources": [{"src": k, **v} for k, v in self.sources.items()]}

    def dump(self, hours: float) -> list[dict]:
        """Tekstiviestit viime tunneilta, uusin ensin (väliaikainen: viestien tulkin kehittämiseen)."""
        since = time.time() - hours * 3600
        return [_view(m) for m in [*self.msgs, *reversed(self.old)] if m["t"] >= since and m["text"].strip() and not m.get("ack")]

    def messages(self, text_only: bool | None = None, hexes: set | None = None, limit: int = 300) -> list[dict]:
        to = self.cfg.get("text_only", True) if text_only is None else text_only
        out = []
        for m in self.msgs:
            if to and (not m["text"].strip() or m.get("ack")):
                continue
            if hexes is not None and m["hex"] not in hexes:
                continue
            out.append(_view(m))
            if len(out) >= limit:
                break
        if not to and hexes is None:          # yhteysliikenne tekstiviestien lisäksi, ei niiden tilalle
            out = sorted(out + self.links.rows(self.names), key=lambda m: -m["t"])
        return out
