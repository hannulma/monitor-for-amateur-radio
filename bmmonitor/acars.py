"""ACARS/VDL2 (ja HFDL): lentokoneiden tekstiviestit omalta vastaanottimelta lähiverkosta (Valvonta-välilehti).

Lähteet (ohjelma ei hae mitään internetistä eikä välitä viestejä eteenpäin; viestit vain muistissa, näytetään paikallisesti):
- UDP: dekooderi lähettää JSON-viestit ohjelmalle, esim. acarsdec `-j kone:5550` (tai `--output json:udp:host=kone,port=5550`),
  dumpvdl2 `--output decoded:json:udp:address=kone,port=5555`, vdlm2dec `-j kone:5555`.
- TCP: acars_router (SDR-Enthusiasts / ACARS Hub -kokonaisuus) jakaa rivikohtaista JSONia porteissa 15550 (ACARS),
  15555 (VDLM2) ja 15556 (HFDL); ohjelma yhdistää niihin ja yhdistää katkon jälkeen uudelleen.
Tuetut JSON-muodot: acarsdec/vdlm2dec (tail, flight, label, text, freq), dumpvdl2 (vdl2.avlc.acars), dumphfdl
(hfdl.lpdu…acars). parse() tekee niistä yhteisen muodon."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import deque

log = logging.getLogger("bmmonitor.acars")

KEEP = 500
DEFAULT_ACARS = {"enabled": False, "udp": "5550, 5555", "tcp": "", "text_only": True}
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


def normalize_acars(new: dict | None, old: dict | None = None) -> dict:
    out = {**DEFAULT_ACARS, **(old or {})}
    n = new or {}
    if "enabled" in n:
        out["enabled"] = bool(n["enabled"])
    if "text_only" in n:
        out["text_only"] = bool(n["text_only"])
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


def parse(obj: dict) -> dict | None:
    """Dekooderin JSON → {t, kind, freq, hex, reg, flight, label, text, msgno, level, up}."""
    if not isinstance(obj, dict):
        return None
    if isinstance(obj.get("vdl2"), dict):
        v = obj["vdl2"]
        avlc = v.get("avlc") or {}
        a = avlc.get("acars")
        if not isinstance(a, dict):
            return None
        src, dst = avlc.get("src") or {}, avlc.get("dst") or {}
        up = str(src.get("type") or "").lower() == "ground station"
        ac = dst if up else src
        t = (v.get("t") or {}).get("sec") or time.time()
        return {"t": float(t), "kind": "VDL2", "freq": _freq_mhz(v.get("freq")), "hex": _hex(ac.get("addr")),
                "reg": str(a.get("reg") or "").lstrip(".").upper()[:10], "flight": str(a.get("flight") or "").upper()[:10],
                "label": str(a.get("label") or "")[:4], "text": str(a.get("msg_text") or "")[:3000],
                "msgno": str(a.get("msg_num") or "") + str(a.get("msg_num_seq") or ""),
                "level": v.get("sig_level"), "up": up}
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
                "msgno": str(a.get("msg_num") or ""), "level": h.get("sig_level"), "up": up}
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
                "msgno": str(obj.get("msgno") or ""), "level": obj.get("level"),
                "up": bid.isalpha()}       # ACARS: maasta koneelle -lohkotunnus on kirjain, koneelta numero
    return None


class _Udp(asyncio.DatagramProtocol):
    def __init__(self, feed: "AcarsFeed"):
        self.feed = feed

    def datagram_received(self, data, addr):
        self.feed.feed_bytes(data, f"udp:{addr[0]}")


class AcarsFeed:
    def __init__(self, mon, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.msgs: deque[dict] = deque(maxlen=KEEP)
        self.seen: deque[tuple] = deque(maxlen=200)
        self.sources: dict[str, dict] = {}
        self.transports = []
        self.tasks: list[asyncio.Task] = []
        self.count = 0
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
                m = parse(json.loads(line))
            except (ValueError, TypeError):
                m = None
            st = self.sources.setdefault(src, {"n": 0, "last": None, "error": None, "ok": True})
            st["last"] = time.time()
            if m is None:
                continue
            st["n"] += 1
            self.add(m)

    def add(self, m: dict):
        key = (m["reg"] or m["hex"], m["label"], m["msgno"], m["text"][:80])
        if key in self.seen:        # sama viesti useammalta dekooderilta / taajuudelta
            return
        self.seen.append(key)
        self.msgs.appendleft(m)
        self.count += 1
        self.mon.dirty = True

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
        demo = [("OH-LZA", "AY1331", "461E2A", "H1", "#DFB/PERF 0.38/FL350 TOC 12:42"),
                ("SE-RKA", "SK1710", "4AC9E1", "SA", "0EV120513V/"),
                ("OH-ATN", "AY653", "461F91", "Q0", ""),
                ("ES-ACC", "LO751", "511234", "80", "3401/ETA HEL 1315 FOB 0058 GATE 22")]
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
        return {"enabled": bool(self.cfg.get("enabled")), "count": self.count,
                "sources": [{"src": k, **v} for k, v in self.sources.items()]}

    def messages(self, text_only: bool | None = None, hexes: set | None = None, limit: int = 300) -> list[dict]:
        to = self.cfg.get("text_only", True) if text_only is None else text_only
        out = []
        for m in self.msgs:
            if to and not m["text"].strip():
                continue
            if hexes is not None and m["hex"] not in hexes:
                continue
            out.append(m)
            if len(out) >= limit:
                break
        return out
