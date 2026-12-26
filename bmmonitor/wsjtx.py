"""WSJT-X / JTDX / MSHV / JS8Call / FreeDV -liitäntä: ohjelman UDP-viestit (WSJT-X:n NetworkMessage-protokolla).

WSJT-X lähettää UDP-viestejä (Asetukset → Raportointi → UDP-palvelin, oletus 127.0.0.1:2237). Ohjelma kuuntelee:
- Heartbeat (0) ja Status (1): mikä ohjelma, taajuus, tila, kenen kanssa ollaan yhteydessä
- Decode (2): vastaanotetut viestit → kuultujen asemien raportit Radiosään kartalle (lokaattorista tai etuliitteestä)
- QSO Logged (5) ja Logged ADIF (12): kirjattu yhteys lokiin ja sieltä valittuihin lokipalveluihin
- Close (6)
Useampi ohjelma voi lähettää samaan porttiin: jokaisen tila (taajuus, tila, sijainti) pidetään erikseen tunnisteen mukaan.
JS8Call (2.5, asetus "WSJT-X server"): Status-viestin taajuus on radion näyttö + siirtymä, ja kutsu on viestin alussa ("OH2ABC: …").
FreeDV (2.2, "Enable QSO Logging"): vain kirjatut yhteydet, tila DIGITALVOICE / FREEDV.

Ohjelma ei lähetä näille ohjelmille mitään itsestään. Kaksi asetusta, molemmat oletuksena pois:
- highlight: Highlight Callsign (13). Asemat, joiden maata, bandia tai lajia lokista vielä puuttuu, saavat värin Band Activity -ikkunaan.
- reply: Reply (4) ja Halt Tx (8). Käyttäjän painallus ja vahvistus HF-listassa vastaa yhteen juuri kuultuun CQ-kutsuun, kuten kaksoisnapsautus
  WSJT-X:ssä; lähetyksen voi myös pysäyttää. WSJT-X hyväksyy vain viestin, joka on täsmälleen sama kuin sen oma CQ- tai QRZ-dekoodaus.
WSJT-X ottaa viestit vastaan vain, kun siinä on valittuna Accept UDP requests.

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
DEFAULT_WSJTX = {"enabled": False, "port": 2237, "bind": "127.0.0.1", "multicast": "", "log": True, "spots": True, "highlight": False, "reply": False}
GRID4_RE = re.compile(r"^[A-R]{2}[0-9]{2}$")
CALL_RE = re.compile(r"^(?:[A-Z0-9]{1,4}/)?[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,4}(?:/[A-Z0-9]{1,4})?$")
QUIET = 120.0           # s ilman viestejä → ohjelma ei ole käynnissä (tila)
ADIF_WAIT = 2.0         # QSO Logged -viestin jälkeen odotetaan näin kauan saman yhteyden ADIF-tietuetta, jossa on tarkemmat tiedot
HL_MAX = 80             # korostuksia yhtä aikaa (WSJT-X:n ohje: enintään noin 100)
HL_KEEP = 900           # korostus poistetaan, kun asemaa ei ole kuultu näin pitkään aikaan (s)
HL_COLOR = {"dxcc": ((255, 160, 40), (0, 0, 0)), "band": ((255, 225, 120), (0, 0, 0)), "mode": ((190, 225, 255), (0, 0, 0))}      # tausta, teksti


def normalize_wsjtx(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_WSJTX, **(old or {})}
    for k in ("enabled", "log", "spots", "highlight", "reply"):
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


def _qcolor(rgb: tuple | None) -> bytes:
    """Qt:n QColor QDataStreamissa: määritys (1 = RGB, 0 = ei väriä), sitten 16-bittiset alfa, R, G, B ja täyte."""
    if not rgb:
        return struct.pack(">bHHHHH", 0, 0xFFFF, 0, 0, 0, 0)
    return struct.pack(">bHHHHH", 1, 0xFFFF, *(v * 257 for v in rgb), 0)


def highlight_packet(client: str, schema: int, call: str, kind: str) -> bytes:
    """Highlight Callsign (13): kutsun väri Band Activity -ikkunaan; tyhjä kind poistaa korostuksen."""
    def s(v: str) -> bytes:
        e = v.encode("utf-8")
        return struct.pack(">I", len(e)) + e
    bg, fg = HL_COLOR.get(kind) or (None, None)
    return struct.pack(">III", MAGIC, schema if schema in (2, 3) else 2, 13) + s(client) + s(call) + _qcolor(bg) + _qcolor(fg) + b"\x00"


CQ_FRESH = 90           # CQ:hun voi vastata näin kauan sen kuulemisesta (s)
REPLY_GAP = 5           # vastausten väli vähintään (s)
_CQ_RE = re.compile(r"^(?:CQ |CQDX |QRZ )")


def _head(client: str, schema: int, typ: int) -> bytes:
    e = client.encode("utf-8")
    return struct.pack(">IIII", MAGIC, schema if schema in (2, 3) else 2, typ, len(e)) + e


def reply_packet(client: str, schema: int, m: dict) -> bytes:
    """Reply (4): sama dekoodaus kentittäin takaisin, ilman näppäinmääreitä."""
    mode, text = m["mode"].encode("utf-8"), m["message"].encode("utf-8")
    return (_head(client, schema, 4) + struct.pack(">IidI", m["time"], m["snr"], m["dt"], m["df"]) + struct.pack(">I", len(mode)) + mode
            + struct.pack(">I", len(text)) + text + bytes([1 if m.get("low_conf") else 0, 0]))


def halt_packet(client: str, schema: int) -> bytes:
    """Halt Tx (8): lähetys poikki heti."""
    return _head(client, schema, 8) + b"\x00"


# ---------------- viestien tulkinta ----------------
def sender_of(message: str) -> tuple[str, str]:
    """FT8/FT4-viestin lähettäjä ja lokaattori: "CQ OH2BEA KP20", "CQ POTA K1ABC FN42", "OH2BEA K1ABC FN42" → (K1ABC, FN42).
    Raportit ja kuittaukset ("K1ABC OH2BEA -12", "… RR73") → lähettäjä ilman lokaattoria. Muuten ("", "")."""
    t = [x for x in (message or "").upper().replace("<", "").replace(">", "").split() if x]
    if t and t[0].endswith(":"):                 # JS8Call: "OH2ABC: HEARTBEAT KP20"
        call = t[0][:-1]
        return (call, t[-1] if GRID4_RE.match(t[-1]) else "") if CALL_RE.match(call) and re.search(r"[A-Z]", call) else ("", "")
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
        self.clients: dict[str, dict] = {}            # tunniste → oma tila, osoite ja korostukset
        self._pend: dict[tuple, tuple] = {}           # (tunniste, kutsu) → (QSO Logged -tietue, ajastin)
        self.cqs: dict[tuple, dict] = {}              # (tunniste, kutsu) → viimeisin CQ-dekoodaus sellaisenaan
        self._replied = 0.0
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
                "port": c.get("port"), "multicast": c.get("multicast") or "", "marked": sum(len(x["hl"]) for x in self.clients.values()),
                "clients": [{"id": k, "mode": x.get("mode") or "", "dial": x.get("dial"), "last": x["last"], "version": x.get("version") or ""}
                            for k, x in self.clients.items() if now - x["last"] < QUIET]}

    # ---------------- vastaanotto
    def datagram(self, data: bytes, addr=None):
        m = parse(data)
        if not m or m.get("skip"):
            return
        st, now = self.state, time.time()
        st["last"] = now
        cid = m.get("id") or "?"
        if cid not in self.clients and len(self.clients) >= 8:              # vanhin pois: tunnisteita voi tulla mielivaltaisesti
            del self.clients[min(self.clients, key=lambda k: self.clients[k]["last"])]
        c = self.clients.setdefault(cid, {"hl": {}})
        c.update(last=now, addr=addr, schema=m.get("schema") or 2)
        t = m["type"]
        if t == 0:
            c["version"] = (m.get("version") or "") + (f" {m['revision']}" if m.get("revision") else "")
        elif t == 1:
            old = c.get("dial")
            for k in ("dial", "mode", "dx_call", "dx_grid", "de_call", "de_grid", "decoding", "tx_enabled", "transmitting"):
                c[k] = m.get(k)
            c["st_at"] = now
            if (m.get("mode") or "").upper() == "JS8" and m.get("dial") and 0 < (m.get("rx_df") or 0) < 10000:
                c["dial"] = m["dial"] - m["rx_df"]            # JS8Call ilmoittaa näytön ja siirtymän summan
            if old and c.get("dial") and self._band(old) != self._band(c["dial"]):
                self.unmark(cid)                              # bandi vaihtui: edellisen bandin tarpeet ja CQ:t eivät enää päde
                self.cqs = {k: v for k, v in self.cqs.items() if k[0] != cid}
        elif t == 2:
            if not m.get("off_air") and m.get("message"):
                self.decodes.append(now)
                self._spot(m, c, cid)
        elif t in (5, 12):
            self._logged(m, cid)
        elif t == 6:
            c.update(decoding=False, transmitting=False, tx_enabled=False, hl={})
        if t != 12 or not st["client"]:                       # tilariville se ohjelma, joka viimeksi kertoi jotakin tilastaan
            st["client"] = cid
            st.update({k: c.get(k) if k not in ("decoding", "tx_enabled", "transmitting") else bool(c.get(k)) for k in
                       ("version", "dial", "mode", "dx_call", "dx_grid", "de_call", "de_grid", "decoding", "tx_enabled", "transmitting")})
            for k in ("version", "mode", "dx_call", "dx_grid", "de_call", "de_grid"):
                st[k] = st[k] or ""
        self.mon.dirty = True

    @staticmethod
    def _band(hz) -> str:
        from .qso import band_for
        return band_for(hz / 1e6) or "" if hz else ""

    def _spot(self, m: dict, st: dict, cid: str):
        """Vastaanotettu asema HF-listaan, Radiosään kartalle (kun Radiosää on päällä) ja korostettavaksi."""
        prop, hf = getattr(self.mon, "prop", None), getattr(self.mon, "hf", None)
        call, grid = sender_of(m.get("message") or "")
        if not call:
            return
        md, text = (st.get("mode") or "FT8").upper(), (m.get("message") or "").upper()
        if _CQ_RE.match(text) and st.get("dial"):
            self.cqs[(cid, call)] = {**m, "at": time.time(), "dial": st["dial"]}
            if len(self.cqs) > 400:
                self.cqs = {k: v for k, v in self.cqs.items() if time.time() - v["at"] < CQ_FRESH}
        else:
            self.cqs.pop((cid, call), None)            # asema on jo yhteydessä johonkuhun
        if self.cfg.get("highlight") and hf is not None and md != "JS8":       # JS8Call ei tue korostusta
            self._mark(cid, st, call, hf)
        if hf is not None and hf.cfg.get("enabled") and st.get("dial") and hf.home():
            hf.heard({"sc": call, "f": st["dial"] + (m.get("df") or 0), "md": md, "rc": (st.get("de_call") or hf.my_call() or "?").upper(), "t": time.time(), "src": "wsjtx",
                      "r": hf.home(), "rp": m.get("snr"), "sl": grid, "cq": bool(_CQ_RE.match(text)) or ": CQ" in text})
        if not self.cfg.get("spots", True) or prop is None or not prop.cfg.get("enabled"):
            return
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
                       "md": md, "rp": m.get("snr"), "t": now, "sc": call, "sl": grid,
                       "rc": my or "?", "rl": my_grid, "_sp": sp, "_rp": rp, "_kind": "heard"}, "wsjtx")

    # ---------------- korostus WSJT-X:ään
    def _tell(self, cid: str, call: str, kind: str):
        c = self.clients.get(cid)
        if c and c.get("addr") and self.transport is not None:
            try:
                self.transport.sendto(highlight_packet(cid, c.get("schema") or 2, call, kind), c["addr"])
            except OSError as e:
                log.debug("Korostus %s: %s", call, e)

    def _mark(self, cid: str, c: dict, call: str, hf):
        """Kutsun väri sen mukaan, mitä lokista puuttuu; muuttunut tai turha korostus poistetaan."""
        band, now, hl = self._band(c.get("dial")), time.time(), c["hl"]
        if not band:
            return
        from . import dxcc
        kind = hf.needs().need(dxcc.lookup(call), band, "DG") if call.split("/")[0] != (c.get("de_call") or "").upper().split("/")[0] else ""
        if kind and hl.get(call, ("",))[0] != kind:
            for x in [x for x, v in hl.items() if now - v[1] > HL_KEEP]:
                self._tell(cid, x, "")
                del hl[x]
            if len(hl) >= HL_MAX:
                return
            self._tell(cid, call, kind)
        elif not kind and call in hl:
            self._tell(cid, call, "")
            del hl[call]
        if kind:
            hl[call] = (kind, now)

    def unmark(self, cid: str | None = None):
        """Korostukset pois (asetus pois, bandi vaihtui tai ohjelma sulkeutuu)."""
        for k, c in self.clients.items():
            if cid in (None, k):
                for call in list(c["hl"]):
                    self._tell(k, call, "")
                c["hl"] = {}

    def _remark(self):
        """Yhteys kirjattiin: saman maan muut asemat eivät ehkä ole enää uusia."""
        hf = getattr(self.mon, "hf", None)
        if self.cfg.get("highlight") and hf is not None:
            for k, c in self.clients.items():
                for call in list(c["hl"]):
                    self._mark(k, c, call, hf)

    # ---------------- vastaaminen WSJT-X:n kautta (käyttäjän painallus ja vahvistus)
    def _cq(self, call: str, band: str = "") -> tuple[str, dict] | None:
        """Tuorein CQ, johon voi vastata: ohjelma on käynnissä, samalla taajuudella eikä lähetä."""
        now, best = time.time(), None
        for (cid, k), m in self.cqs.items():
            c = self.clients.get(cid) or {}
            if k == call and now - m["at"] < CQ_FRESH and now - c.get("last", 0) < QUIET and c.get("dial") == m["dial"] and (not band or self._band(m["dial"]) == band) \
                    and (not best or m["at"] > best[1]["at"]):
                best = (cid, m)
        return best

    def can_reply(self, call: str, band: str) -> bool:
        return bool(self.cfg.get("enabled") and self.cfg.get("reply") and self.transport is not None and self._cq(call, band))

    def _send(self, cid: str, data: bytes):
        c = self.clients.get(cid) or {}
        if self.transport is None or not c.get("addr"):
            raise ValueError(tr("WSJT-X:ään ei ole yhteyttä"))
        self.transport.sendto(data, c["addr"])

    async def reply(self, call: str) -> dict:
        """Pyytää WSJT-X:ää vastaamaan asemalle. accepted = WSJT-X valitsi aseman (kertoo sen tilaviestissään)."""
        call = str(call or "").strip().upper()
        if not self.cfg.get("reply"):
            raise ValueError(tr("Vastaaminen ei ole päällä. Kytke se kohdasta Lokit → Asetukset → WSJT-X, JS8Call ja FreeDV."))
        hit = self._cq(call)
        if not hit:
            raise ValueError(tr("{c} ei enää kutsu CQ:ta. Odota seuraavaa kutsua.", c=call or "?"))
        cid, m = hit
        c = self.clients[cid]
        if c.get("transmitting"):
            raise ValueError(tr("WSJT-X lähettää juuri. Yritä uudelleen, kun lähetys päättyy."))
        if time.time() - self._replied < REPLY_GAP:
            raise ValueError(tr("Odota hetki ennen seuraavaa vastausta"))
        self._replied = t0 = time.time()
        self._send(cid, reply_packet(cid, c.get("schema") or 2, m))
        log.info("WSJT-X: vastauspyyntö asemalle %s", call)
        same = lambda: (c.get("dx_call") or "").upper().strip("<>").split("/")[0] == call.split("/")[0]      # noqa: E731
        had, ok = same(), False
        for _ in range(30):
            await asyncio.sleep(0.1)
            if same() and (had or c.get("st_at", 0) >= t0):
                ok = True
                break
        return {"accepted": ok, "tx": bool(c.get("tx_enabled") or c.get("transmitting"))}

    def halt(self) -> int:
        """Pysäyttää lähetyksen kaikissa käynnissä olevissa WSJT-X-ohjelmissa; toimii myös, kun vastaaminen on kytketty pois."""
        n = 0
        for cid, c in list(self.clients.items()):
            if time.time() - c["last"] < QUIET and (c.get("mode") or "").upper() not in ("JS8", "DIGITALVOICE"):
                self._send(cid, halt_packet(cid, c.get("schema") or 2))
                n += 1
        if not n:
            raise ValueError(tr("WSJT-X:ään ei ole yhteyttä"))
        return n

    # ---------------- kirjaus
    def _logged(self, m: dict, cid: str):
        """QSO Logged (5) ja Logged ADIF (12) kertovat saman yhteyden. ADIF on tarkempi (FreeDV: alatila, JS8Call: oikea alkuaika), joten
        sitä odotetaan hetki; jos sitä ei tule, kirjataan ensimmäinen."""
        if not self.cfg.get("log", True):
            return
        if m["type"] == 5:
            rec = logged_to_adif(m)
            if cid.upper().startswith("FREEDV") and rec.get("MODE") == "DIGITALVOICE":
                rec["SUBMODE"] = "FREEDV"
            key = (cid, rec.get("CALL") or "")
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                self._store([rec])
                return
            if key in self._pend:
                self._flush(key)
            self._pend[key] = (rec, loop.call_later(ADIF_WAIT, self._flush, key))
            return
        from .qsl import parse_adif
        _, recs = parse_adif(m.get("adif") or "")
        out = []
        for r in recs:
            first = self._pend.pop((cid, (r.get("CALL") or "").upper()), None)
            if first:
                first[1].cancel()
                base = {k: v for k, v in first[0].items() if k != "SUBMODE" or not r.get("MODE")}
                r = {**base, **{k: v for k, v in r.items() if v}}
            out.append(r)
        self._store(out)

    def _flush(self, key: tuple):
        rec = self._pend.pop(key, None)
        if rec:
            rec[1].cancel()
            self._store([rec[0]])

    def _store(self, recs: list[dict]):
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
                self._remark()
        self.mon.dirty = True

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
                self.unmark()                     # asetukset muuttuivat: korostukset uudelleen, jos ne ovat yhä päällä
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
                for key in list(self._pend):
                    self._flush(key)
                if self.transport is not None:
                    self.unmark()
                    self.transport.close()
                    self.transport = None
                self.state["listening"] = False
