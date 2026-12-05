"""PSK Reporter: lokiin kirjattujen suorien radioyhteyksien ilmoitus ja "kuuliko hän minut" -tieto.

Ilmoitus PSK Reporterin kehittäjäohjeen (pskreporter.info/pskdev.html) mukaan: IPFIX-paketit UDP:llä
osoitteeseen report.pskreporter.info:4739 (koe: report.pskreporter.info:14739). Tietueen lähde informationSource = 2
(yhteyslokista), jolloin PSK Reporter merkitsee sen kartalle erikseen. Säännöt: sama kutsu enintään kerran tunnissa,
paketti enintään viiden minuutin välein (satunnaistettu), vastaanottajatietue jokaisessa paketissa, kuvaimet kolmessa
ensimmäisessä paketissa ja sen jälkeen tunnin välein.
"""
from __future__ import annotations

import asyncio
import logging
import random
import socket
import struct
import time

from . import __version__
from .i18n import tr

log = logging.getLogger("bmmonitor.pskr")

HOST, PORT = "report.pskreporter.info", 4739
TEST_HOST, TEST_PORT = "report.pskreporter.info", 14739   # pskreporter.info on nykyään Cloudflaren takana (ei UDP:tä)
SEND_INTERVAL = 300             # s, paketti enintään viiden minuutin välein
SAME_CALL = 3600                # sama kutsu kerran tunnissa
MAX_AGE = 24 * 3600             # vain tuoreet yhteydet
DESC_EVERY = 3600               # kuvaimet uudelleen tunnin välein
MAX_PACKET = 1300
ENT = b"\x00\x00\x76\x8f"       # enterprise 30351 (PSK Reporter)
ASSISTED = {"INTERNET", "RPT", "ECH"}
SOFTWARE = f"Monitor for Amateur Radio {__version__}"
HEARD_WINDOW = 30 * 60          # "kuuli minut": raportti ±30 min yhteydestä samalla bandilla


def _field(fid: int, length: int) -> bytes:
    return struct.pack(">HH", 0x8000 | fid, length) + ENT


# Vastaanottajan kuvain (options template 0x9992): receiverCallsign, receiverLocator, decodingSoftware
RX_DESC = (struct.pack(">HHHHH", 0x0003, 0x0024, 0x9992, 3, 1)
           + _field(2, 0xFFFF) + _field(4, 0xFFFF) + _field(8, 0xFFFF) + b"\x00\x00")
# Lähettäjän kuvaimet: 0x9993 lokaattorin kanssa, 0x9994 ilman (ohjeen mallit 2 ja 1)
TX_LOC = 0x9993
TX_NOLOC = 0x9994
TX_DESC_LOC = (struct.pack(">HHHH", 0x0002, 0x0034, TX_LOC, 6) + _field(1, 0xFFFF) + _field(5, 4)
               + _field(10, 0xFFFF) + _field(11, 1) + _field(3, 0xFFFF) + struct.pack(">HH", 150, 4))
TX_DESC_NOLOC = (struct.pack(">HHHH", 0x0002, 0x002C, TX_NOLOC, 5) + _field(1, 0xFFFF) + _field(5, 4)
                 + _field(10, 0xFFFF) + _field(11, 1) + struct.pack(">HH", 150, 4))


def vstr(s: str) -> bytes:
    b = str(s or "").encode("utf-8")[:254]
    return bytes([len(b)]) + b


def _set(set_id: int, body: bytes) -> bytes:
    body += b"\x00" * (-(len(body) + 4) % 4)
    return struct.pack(">HH", set_id, len(body) + 4) + body


def sender_record(r: dict, test: bool = False) -> bytes:
    src = 2 | (0x80 if test else 0)
    b = vstr(r["call"]) + struct.pack(">I", int(r["hz"])) + vstr(r["mode"]) + bytes([src])
    if r.get("loc"):
        b += vstr(r["loc"])
    return b + struct.pack(">I", int(r["t"]))


def build_packet(seq: int, domain: int, receiver: tuple[str, str, str], senders: list[dict],
                 descriptors: bool, now: float | None = None, test: bool = False) -> bytes:
    """Yksi IPFIX-viesti: otsake, (kuvaimet), vastaanottaja ja lähettäjät (lokaattorilliset ja -ttomat omina joukkoinaan)."""
    now = int(now or time.time())
    body = b""
    if descriptors:
        body += RX_DESC + TX_DESC_LOC + TX_DESC_NOLOC
    body += _set(0x9992, vstr(receiver[0]) + vstr(receiver[1]) + vstr(receiver[2]))
    with_loc = [s for s in senders if s.get("loc")]
    no_loc = [s for s in senders if not s.get("loc")]
    if with_loc:
        body += _set(TX_LOC, b"".join(sender_record(s, test) for s in with_loc))
    if no_loc:
        body += _set(TX_NOLOC, b"".join(sender_record(s, test) for s in no_loc))
    return struct.pack(">HHIII", 0x000A, 16 + len(body), now, seq, domain) + body


def parse_packet(data: bytes) -> dict:
    """Testejä varten: pura otsake ja joukot (set id → raakadata)."""
    ver, length, t, seq, dom = struct.unpack(">HHIII", data[:16])
    sets, i = [], 16
    while i < length:
        sid, sl = struct.unpack(">HH", data[i:i + 4])
        sets.append((sid, data[i + 4:i + sl]))
        i += sl
    return {"version": ver, "length": length, "time": t, "seq": seq, "domain": dom, "sets": sets}


def skip_reason(q: dict, now: float | None = None) -> str | None:
    """Miksi yhteyttä ei ilmoiteta (None = ilmoitetaan)."""
    now = now or time.time()
    if (q.get("prop_mode") or "") in ASSISTED:
        return "inet"
    if not q.get("freq"):
        return "nofreq"
    if now - float(q.get("start") or 0) > MAX_AGE:
        return "old"
    return None


def pskr_mode(q: dict) -> str:
    return str(q.get("submode") or q.get("mode") or "").upper()[:16]


class PskReporter:
    def __init__(self, mon, logbook):
        self.mon = mon
        self.log = logbook
        self.queue: list[dict] = []
        self.last_call: dict[str, float] = {}
        self.seq = 0
        self.packets = 0
        self.last_desc = 0.0
        self.domain = int(logbook.meta_get("pskr_domain", 0, int) or 0)
        if not self.domain:
            self.domain = random.randint(1, 0x7FFFFFFF)
            logbook.meta_set("pskr_domain", str(self.domain))
        self.state = {"ok": None, "error": None, "sent": 0, "last": None, "queued": 0}
        self._wake = asyncio.Event()

    @property
    def cfg(self) -> dict:
        return self.mon.cfg["log"]

    def receiver(self) -> tuple[str, str, str] | None:
        call = self.log.my_call()
        if not call:
            return None
        grid = self.cfg.get("my_grid") or ""
        if not grid:
            loc = self.mon.cfg["services"]["location"]
            if loc.get("lat") is not None:
                from .propagation import latlon_loc6
                grid = latlon_loc6(loc["lat"], loc["lon"])
        n = 6 if int(self.cfg.get("pskr_grid") or 4) == 6 else 4
        g = grid[:n]
        return call, (g[:2].upper() + g[2:4] + g[4:6].lower()), SOFTWARE

    # ---------- jono ----------
    def enqueue(self, q: dict) -> str:
        """Kirjattu yhteys jonoon; palauttaa tilan, joka tallennetaan lokiin (queued / skip-*)."""
        why = skip_reason(q)
        if why:
            return f"skip-{why}"
        call = str(q["call"]).upper()
        loc = str(q.get("grid") or "")[:6]
        self.queue.append({"id": q.get("id"), "call": call, "hz": round(float(q["freq"]) * 1e6),
                           "mode": pskr_mode(q), "loc": loc[:2].upper() + loc[2:4] + loc[4:6].lower(),
                           "t": float(q["start"])})
        self.state["queued"] = len(self.queue)
        return "queued"

    def _take(self, now: float) -> tuple[list[dict], list[dict]]:
        """Lähetettävät (kutsu kerran tunnissa) ja jo tunnin sisällä ilmoitetut (merkitään lähetetyiksi)."""
        send, dup, keep = [], [], []
        seen = set()
        for r in self.queue:
            if now - r["t"] > MAX_AGE:
                dup.append(r)
                continue
            if r["call"] in seen or now - self.last_call.get(r["call"], 0) < SAME_CALL:
                dup.append(r)           # sama kutsu ilmoitettu tunnin sisällä: ei uudelleen
                continue
            seen.add(r["call"])
            send.append(r)
        self.queue = keep
        return send, dup

    def _set_status(self, ids, status: str):
        ids = [i for i in ids if i]
        if ids:
            self.log.set_pskr(ids, status)

    async def flush(self, now: float | None = None) -> int:
        now = now or time.time()
        if not self.queue:
            return 0
        rx = self.receiver()
        if not rx:
            self.state.update(ok=False, error=tr("Oma kutsu puuttuu (Lokit → Asetukset)"))
            return 0
        send, dup = self._take(now)
        self._set_status([r["id"] for r in dup], "sent")
        test = bool(self.cfg.get("pskr_test"))
        host, port = (TEST_HOST, TEST_PORT) if test else (HOST, PORT)
        n = 0
        try:
            addr = (await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_DGRAM))[0][4]
            chunk: list[dict] = []
            batches: list[list[dict]] = []
            for r in send:
                chunk.append(r)
                if len(build_packet(0, 0, rx, chunk, True)) > MAX_PACKET:
                    chunk.pop()
                    batches.append(chunk)
                    chunk = [r]
            if chunk:
                batches.append(chunk)
            with socket.socket(socket.AF_INET6 if len(addr) == 4 else socket.AF_INET, socket.SOCK_DGRAM) as s:
                for b in batches:
                    desc = self.packets < 3 or now - self.last_desc > DESC_EVERY
                    self.seq += 1
                    s.sendto(build_packet(self.seq, self.domain, rx, b, desc, now, test), addr)
                    self.packets += 1
                    if desc:
                        self.last_desc = now
                    for r in b:
                        self.last_call[r["call"]] = now
                    n += len(b)
                    self._set_status([r["id"] for r in b], "test" if test else "sent")
            self.state.update(ok=True, error=None, sent=self.state["sent"] + n, last=now)
            if n:
                log.info("PSK Reporter: %d yhteyttä ilmoitettu%s", n, " (koe)" if test else "")
        except OSError as e:
            self.queue = send + self.queue          # yritetään uudelleen
            self.state.update(ok=False, error=str(e))
            log.info("PSK Reporter: lähetys epäonnistui: %s", e)
        self.last_call = {c: t for c, t in self.last_call.items() if now - t < SAME_CALL}
        self.state["queued"] = len(self.queue)
        return n

    async def run(self):
        await asyncio.sleep(random.uniform(20, 60))
        while True:
            try:
                if self.cfg.get("pskr") and self.queue:
                    await self.flush()
                    self.mon.dirty = True
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.info("PSK Reporter: %s", e)
            try:
                await asyncio.wait_for(self._wake.wait(), SEND_INTERVAL + random.uniform(0, 45))
            except asyncio.TimeoutError:
                pass
            self._wake.clear()

    def snapshot(self) -> dict:
        return {**self.state, "enabled": bool(self.cfg.get("pskr")), "test": bool(self.cfg.get("pskr_test")),
                "software": SOFTWARE, "receiver": list(self.receiver() or [])}


def heard_me(rows: list[dict], spots, my_call: str) -> None:
    """Lisää lokiriveihin tiedon, jos yhteyden toinen asema raportoi kuulleensa minut (PSK Reporter / RBN)
    samalla bandilla ±30 min yhteydestä. spots = Radiosään muistissa olevat raportit (6 h)."""
    from .propagation import base_call, band_of
    if not my_call or not spots:
        return
    mine = [s for s in spots if base_call(s.get("sc") or "") == my_call]
    if not mine:
        return
    by_rx: dict[str, list] = {}
    for s in mine:
        by_rx.setdefault(base_call(s["rc"]), []).append(s)
    for r in rows:
        cand = by_rx.get(base_call(r.get("call") or ""))
        if not cand:
            continue
        b = r.get("band") or band_of(None, (r.get("freq") or 0) * 1e6)
        t0, t1 = float(r.get("start") or 0) - HEARD_WINDOW, float(r.get("end") or r.get("start") or 0) + HEARD_WINDOW
        hit = [s for s in cand if t0 <= s["t"] <= t1 and (not b or s.get("b") == b)]
        if hit:
            best = max(hit, key=lambda s: (s.get("rp") is not None, s.get("rp") or -99))
            r["heard"] = {"src": best["src"], "snr": best.get("rp"), "t": best["t"], "km": best.get("km"), "md": best.get("md")}
