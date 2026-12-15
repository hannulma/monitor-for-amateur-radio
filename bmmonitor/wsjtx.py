"""WSJT-X / JTDX / MSHV -liitäntä: ohjelman UDP-viestit (WSJT-X:n NetworkMessage-protokolla).

WSJT-X lähettää UDP-viestejä (Asetukset → Raportointi → UDP-palvelin, oletus 127.0.0.1:2237). Ohjelma kuuntelee:
- Heartbeat (0) ja Status (1): mikä ohjelma, taajuus, tila, kenen kanssa ollaan yhteydessä
- Decode (2): vastaanotetut viestit → kuultujen asemien raportit Radiosään kartalle (lokaattorista tai etuliitteestä)
- QSO Logged (5) ja Logged ADIF (12): kirjattu yhteys lokiin ja sieltä valittuihin lokipalveluihin
- Close (6)
Ohjelma ei lähetä WSJT-X:lle mitään (ei ohjausta, ei vastauksia).

Jos samaa porttia kuuntelee toinen ohjelma (GridTracker, JTAlert), WSJT-X:n osoitteeksi asetetaan monilähetysosoite
(esim. 224.0.0.1) ja sama osoite tähän: silloin kaikki kuulevat samat viestit.

Viestin muoto (Qt QDataStream, iso tavujärjestys): magic 0xADBCCBDA, skeema, tyyppi, tunniste (utf8), kentät.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
import struct
import sys
import time
from collections import deque

from . import logquiet
from .i18n import tr

log = logging.getLogger("bmmonitor.wsjtx")

MAGIC = 0xADBCCBDA
DEFAULT_WSJTX = {"enabled": False, "port": 2237, "bind": "127.0.0.1", "multicast": "", "log": True, "spots": True}
GRID4_RE = re.compile(r"^[A-R]{2}[0-9]{2}$")
CALL_RE = re.compile(r"^(?:[A-Z0-9]{1,4}/)?[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,4}(?:/[A-Z0-9]{1,4})?$")
QUIET = 120.0           # s ilman viestejä → ohjelma ei ole käynnissä (tila)


def normalize_wsjtx(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_WSJTX, **(old or {})}
    for k in ("enabled", "log", "spots"):
        if k in new:
            out[k] = bool(new[k])
    if "port" in new:
        try:
            p = int(new["port"])
        except (TypeError, ValueError):
            p = 0
        if not 1024 <= p <= 65535:
            raise ValueError(tr("Arvon pitää olla {a}–{b}", a=1024, b=65535))
        out["port"] = p
    if "bind" in new:
        b = str(new["bind"] or "").strip() or "127.0.0.1"
        try:
            ipaddress.ip_address(b)
        except ValueError:
            raise ValueError(tr("Virheellinen osoite: {x}", x=b)) from None
        out["bind"] = b
    if "multicast" in new:
        m = str(new["multicast"] or "").strip()
        if m:
            try:
                ok = ipaddress.ip_address(m).is_multicast and ipaddress.ip_address(m).version == 4
            except ValueError:
                ok = False
            if not ok:
                raise ValueError(tr("Monilähetysosoitteen pitää olla 224.0.0.0–239.255.255.255"))
        out["multicast"] = m
    return out


# ---------------- QDataStream ----------------
class Reader:
    def __init__(self, data: bytes):
        self.d, self.p = data, 0

    def _take(self, n: int) -> bytes:
        if self.p + n > len(self.d):
            raise ValueError("lyhyt viesti")
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def u8(self) -> int:
        return self._take(1)[0]

    def boolean(self) -> bool:
        return self.u8() != 0

    def u32(self) -> int:
        return struct.unpack(">I", self._take(4))[0]

    def i32(self) -> int:
        return struct.unpack(">i", self._take(4))[0]

    def u64(self) -> int:
        return struct.unpack(">Q", self._take(8))[0]

    def i64(self) -> int:
        return struct.unpack(">q", self._take(8))[0]

    def f64(self) -> float:
        return struct.unpack(">d", self._take(8))[0]

    def utf8(self) -> str:
        n = self.u32()
        if n == 0xFFFFFFFF:
            return ""
        return self._take(n).decode("utf-8", "replace")

    def qtime(self) -> int:
        return self.u32()             # ms keskiyöstä

    def qdatetime(self) -> float | None:
        """QDateTime → epoch (UTC). Julian day + ms + aikavyöhykelaji."""
        jd, ms, spec = self.i64(), self.u32(), self.u8()
        off = 0
        if spec == 2:
            off = self.i32()
        elif spec == 3:              # QTimeZone: tunniste (QByteArray) – WSJT-X käyttää UTC:tä, ohitetaan
            self.utf8()
        if jd <= 0 or ms == 0xFFFFFFFF:
            return None
        return (jd - 2440588) * 86400 + ms / 1000.0 - off


def parse(data: bytes) -> dict | None:
    """Yksi UDP-viesti → sanakirja (tyyppi ja kentät); tuntematon tai rikkinäinen → None."""
    r = Reader(data)
    try:
        if r.u32() != MAGIC:
            return None
        schema, typ = r.u32(), r.u32()
        m = {"type": typ, "schema": schema, "id": r.utf8()}
        if typ == 0:
            m.update(max_schema=r.u32(), version=r.utf8(), revision=r.utf8())
        elif typ == 1:
            m.update(dial=r.u64(), mode=r.utf8(), dx_call=r.utf8(), report=r.utf8(), tx_mode=r.utf8(),
                     tx_enabled=r.boolean(), transmitting=r.boolean(), decoding=r.boolean(), rx_df=r.u32(), tx_df=r.u32(),
                     de_call=r.utf8(), de_grid=r.utf8(), dx_grid=r.utf8())
            try:
                m.update(watchdog=r.boolean(), submode=r.utf8(), fast=r.boolean(), special=r.u8())
            except ValueError:
                pass
        elif typ == 2:
            m.update(new=r.boolean(), time=r.qtime(), snr=r.i32(), dt=r.f64(), df=r.u32(), mode=r.utf8(), message=r.utf8())
            try:
                m.update(low_conf=r.boolean(), off_air=r.boolean())
            except ValueError:
                pass
        elif typ == 5:
            m.update(time_off=r.qdatetime(), dx_call=r.utf8(), dx_grid=r.utf8(), tx_freq=r.u64(), mode=r.utf8(),
                     rst_sent=r.utf8(), rst_rcvd=r.utf8(), tx_power=r.utf8(), comments=r.utf8(), name=r.utf8(),
                     time_on=r.qdatetime())
            try:
                m.update(operator=r.utf8(), my_call=r.utf8(), my_grid=r.utf8(), exch_sent=r.utf8(), exch_rcvd=r.utf8(),
                         prop_mode=r.utf8())
            except ValueError:
                pass
        elif typ == 12:
            m.update(adif=r.utf8())
        elif typ in (3, 6):
            pass
        else:
            return {"type": typ, "id": m["id"], "skip": True}
        return m
    except (ValueError, struct.error):
        return None


# ---------------- viestien tulkinta ----------------
def sender_of(message: str) -> tuple[str, str]:
    """FT8/FT4-viestin lähettäjä ja lokaattori: "CQ OH2BEA KP20", "CQ POTA K1ABC FN42", "OH2BEA K1ABC FN42" → (K1ABC, FN42).
    Raportit ja kuittaukset ("K1ABC OH2BEA -12", "… RR73") → lähettäjä ilman lokaattoria. Muuten ("", "")."""
    t = [x for x in (message or "").upper().replace("<", "").replace(">", "").split() if x]
    if len(t) < 2:
        return "", ""
    grid = t[-1] if GRID4_RE.match(t[-1]) and t[-1] != "RR73" else ""
    if t[0] == "CQ":
        call = t[-2] if grid else t[-1]
    elif grid:
        call = t[-2]
    elif len(t) >= 2:
        call = t[1]
    else:
        return "", ""
    call = call.split("/")[0] if call.count("/") and len(call.split("/")[0]) > 3 else call
    if not CALL_RE.match(call) or not re.search(r"[A-Z]", call):
        return "", ""
    return call, grid


def logged_to_adif(m: dict) -> dict:
    """QSO Logged (5) → ADIF-kentät (sama muoto kuin qsl.parse_adif)."""
    def d(ts):
        return time.strftime("%Y%m%d", time.gmtime(ts)) if ts else ""

    def h(ts):
        return time.strftime("%H%M%S", time.gmtime(ts)) if ts else ""
    on, off = m.get("time_on") or m.get("time_off"), m.get("time_off")
    rec = {"CALL": (m.get("dx_call") or "").upper(), "GRIDSQUARE": m.get("dx_grid") or "", "MODE": (m.get("mode") or "").upper(),
           "FREQ": f"{m['tx_freq'] / 1e6:.6f}" if m.get("tx_freq") else "", "RST_SENT": m.get("rst_sent") or "",
           "RST_RCVD": m.get("rst_rcvd") or "", "TX_PWR": m.get("tx_power") or "", "COMMENT": m.get("comments") or "",
           "NAME": m.get("name") or "", "QSO_DATE": d(on), "TIME_ON": h(on), "QSO_DATE_OFF": d(off), "TIME_OFF": h(off),
           "STATION_CALLSIGN": (m.get("my_call") or "").upper(), "MY_GRIDSQUARE": m.get("my_grid") or "",
           "PROP_MODE": (m.get("prop_mode") or "").upper()}
    if rec["MODE"] in ("FT4", "JS8", "Q65", "FST4"):
        rec["SUBMODE"], rec["MODE"] = rec["MODE"], "MFSK"
    return {k: v for k, v in rec.items() if v}


class WsjtxFeed:
    def __init__(self, mon):
        self.mon = mon
        self.transport = None
        self.state = {"listening": False, "error": None, "client": "", "version": "", "last": None, "dial": None,
                      "mode": "", "dx_call": "", "dx_grid": "", "de_call": "", "de_grid": "", "decoding": False,
                      "tx_enabled": False, "transmitting": False, "logged": 0, "last_logged": None, "skipped": 0}
        self.decodes: deque = deque(maxlen=4000)      # aikaleimat (15 min laskuri)
        self._ver = 0
        self.wake = asyncio.Event()

    @property
    def cfg(self) -> dict:
        return self.mon.cfg.get("wsjtx") or DEFAULT_WSJTX

    def reconfigure(self):
        self._ver += 1
        self.wake.set()

    def snapshot(self) -> dict:
        now = time.time()
        while self.decodes and self.decodes[0] < now - 900:
            self.decodes.popleft()
        c = self.cfg
        active = bool(self.state["last"] and now - self.state["last"] < QUIET)
        from .qso import band_for
        return {**self.state, "enabled": bool(c.get("enabled")), "active": active, "decodes15": len(self.decodes),
                "band": band_for(self.state["dial"] / 1e6) if self.state.get("dial") else "",
                "port": c.get("port"), "multicast": c.get("multicast") or ""}

    # ---------------- vastaanotto
    def datagram(self, data: bytes, addr=None):
        m = parse(data)
        if not m or m.get("skip"):
            return
        st = self.state
        st["last"] = time.time()
        if m.get("id"):
            st["client"] = m["id"]
        t = m["type"]
        if t == 0:
            st["version"] = (m.get("version") or "") + (f" {m['revision']}" if m.get("revision") else "")
        elif t == 1:
            for k in ("dial", "mode", "dx_call", "dx_grid", "de_call", "de_grid", "decoding", "tx_enabled", "transmitting"):
                st[k] = m.get(k)
        elif t == 2:
            if not m.get("off_air"):
                self.decodes.append(time.time())
                self._spot(m)
        elif t in (5, 12):
            self._logged(m)
        elif t == 6:
            st.update(decoding=False, transmitting=False, tx_enabled=False)
        self.mon.dirty = True

    def _spot(self, m: dict):
        """Vastaanotettu asema Radiosään kartalle (vain kun Radiosää on päällä)."""
        if not self.cfg.get("spots", True):
            return
        prop = getattr(self.mon, "prop", None)
        if prop is None or not prop.cfg.get("enabled"):
            return
        call, grid = sender_of(m.get("message") or "")
        if not call:
            return
        st = self.state
        my = (st.get("de_call") or prop.my_call() or "").upper()
        my_grid = (st.get("de_grid") or "").upper()[:6]
        if my and call.split("/")[0] == my.split("/")[0]:
            return
        sp = None
        if not grid:
            from .prefixes import call_latlon
            sp = call_latlon(call)
            if not sp:
                return
        rp = prop.home()
        if not my_grid and not rp:
            return
        dial = st.get("dial") or 0
        f = dial + (m.get("df") or 0) if dial else None
        now = time.time()
        prop.wsjtx_last = now
        prop.add_spot({"sq": f"wsjtx-{call}-{int(dial / 1e5) if dial else 0}-{int(now // 60)}", "f": f,
                       "md": (st.get("mode") or "FT8").upper(), "rp": m.get("snr"), "t": now, "sc": call, "sl": grid,
                       "rc": my or "?", "rl": my_grid, "_sp": sp, "_rp": rp, "_kind": "heard"}, "wsjtx")

    def _logged(self, m: dict):
        if not self.cfg.get("log", True):
            return
        if m["type"] == 12:
            from .qsl import parse_adif
            _, recs = parse_adif(m.get("adif") or "")
        else:
            recs = [logged_to_adif(m)]
        for rec in recs:
            try:
                qid = self.mon.qso.add_adif(rec, "wsjtx")
            except Exception as e:  # noqa: BLE001
                log.warning("WSJT-X-yhteyttä ei voitu kirjata: %s (%s)", e, rec.get("CALL"))
                self.state["skipped"] += 1
                continue
            if qid:
                self.state["logged"] += 1
                self.state["last_logged"] = {"call": rec.get("CALL"), "band": rec.get("BAND") or "",
                                             "mode": rec.get("SUBMODE") or rec.get("MODE") or "", "time": time.time()}
                log.info("WSJT-X: yhteys %s lokiin", rec.get("CALL"))

    # ---------------- kuuntelu
    def _open(self, c: dict):
        loop = asyncio.get_running_loop()
        group = c.get("multicast") or None
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if group and hasattr(socket, "SO_REUSEPORT"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        iface = c.get("bind") or "127.0.0.1"
        # Monilähetys: Linux ja Mac sitovat ryhmäosoitteeseen (vain sen paketit), Windows liitännän osoitteeseen
        host = (iface if sys.platform == "win32" else group) if group else iface
        try:
            sock.bind((host, int(c.get("port") or 2237)))
            if group:
                if iface == "0.0.0.0":
                    iface = "127.0.0.1"
                mreq = socket.inet_aton(group) + socket.inet_aton(iface)
                try:
                    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
                except OSError:
                    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(group) + socket.inet_aton("0.0.0.0"))
        except OSError:
            sock.close()
            raise
        sock.setblocking(False)
        feed = self

        class Proto(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                try:
                    feed.datagram(data, addr)
                except Exception:  # noqa: BLE001
                    log.exception("WSJT-X-viesti")
        return loop.create_datagram_endpoint(Proto, sock=sock)

    async def run(self):
        while True:
            c = dict(self.cfg)
            ver = self._ver
            if not c.get("enabled"):
                self.state.update(listening=False, error=None)
                self.wake.clear()
                await self.wake.wait()
                continue
            try:
                self.transport, _ = await self._open(c)
                self.state.update(listening=True, error=None)
                logquiet.ok(log, "WSJT-X")
                log.info("WSJT-X: kuunnellaan UDP %s:%s%s", c.get("bind"), c.get("port"),
                         f" (monilähetys {c['multicast']})" if c.get("multicast") else "")
                while self._ver == ver:
                    self.wake.clear()
                    await self.wake.wait()
            except asyncio.CancelledError:
                raise
            except OSError as e:
                msg = tr("UDP-porttia {p} ei voitu avata: {e}. Jos toinen ohjelma (esim. GridTracker tai JTAlert) kuuntelee "
                         "samaa porttia, käytä monilähetysosoitetta.", p=c.get("port"), e=e.strerror or str(e))
                logquiet.fail(log, "WSJT-X", logging.WARNING, "WSJT-X: %s", msg)
                self.state.update(listening=False, error=msg)
                self.mon.dirty = True
                try:
                    await asyncio.wait_for(self.wake.wait(), 30)
                except asyncio.TimeoutError:
                    pass
                self.wake.clear()
            finally:
                if self.transport is not None:
                    self.transport.close()
                    self.transport = None
                self.state["listening"] = False
