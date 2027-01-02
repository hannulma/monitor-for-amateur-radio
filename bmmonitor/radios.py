"""APRS-radioyhteydet: KISS TCP, KISS sarjaportti (USB/Bluetooth), AGWPE ja simuloitu radio.

Jokainen yhteys välittää vastaanotetut AX.25-kehykset (ilman FCS:ää) kutsujalle ja osaa
tarvittaessa lähettää kehyksen. Yhteydet ovat toisistaan riippumattomia: yksi radio voi olla
poikki muiden toimiessa.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import random
import re
import struct
import time
import uuid
from pathlib import Path
from typing import Callable

from . import logquiet
from .i18n import tr

log = logging.getLogger("bmmonitor.radios")

TYPES = ("dw_audio", "kiss_tcp", "kiss_serial", "kenwood", "kpc3", "tnc2", "yaesu_rx", "agwpe", "sim", "rig")
# lisäksi "sdr": SDR-tikku, jonka asetukset ovat sdr-osassa eivätkä radiolistassa (sdr.SdrHub.radios)
CONTROL_ONLY = ("rig",)              # vain radion ohjaus (esim. HF-radio): ei pakettiyhteyttä, ei lähetystä
SERIAL_TYPES = ("kiss_serial", "kenwood", "kpc3", "tnc2", "yaesu_rx")
# Vain vastaanotto: Yaesu FTM (FTM-100/300/310/400/500) COM PORT → OUTPUT: PACKET tulostaa radion kuulemat
# APRS-paketit tekstinä. Radiolle ei kirjoiteta mitään (ei käskyjä eikä paketteja); RTS ja DTR pidetään alhaalla.
RX_ONLY: tuple = ("yaesu_rx", "sdr")                           # 0.39: TNC-2-tekstitila lähettää UNPROTO/CONV-käskyillä (kokeellinen)
TNC2_TX_DELAY = 0.4                                      # käskyjen väli lähetettäessä tekstitilassa (s)
# TNC-2-tekstitila (Kenwood TH-D7, TM-D700, TS-2000 ym.): monitorointi päälle, otsake ja tieto samalle riville.
# Tuntemattomat käskyt TNC ohittaa virheilmoituksella (?EH), joten mukana on yleisimmät nimet.
TNC2_INIT = [b"\r", b"\x03", b"\r", b"ECHO OFF\r", b"MONITOR ON\r", b"MRPT ON\r", b"HEADERLN OFF\r",
             b"MCOM OFF\r", b"MSTAMP OFF\r", b"MXMIT OFF\r", b"PASSALL OFF\r"]


def tnc2_tx_commands(ax25: bytes) -> list[bytes]:
    """AX.25 UI -kehys TNC-2-tekstitilan käskyiksi: komentotilaan (Ctrl-C), MYCALL, UNPROTO kohde VIA polku, CONV,
    paketin teksti ja takaisin komentotilaan. Polun käytetyt (*) osat jätetään pois. Kokeellinen (TH-D7, TM-D700,
    TS-2000, KPC-3 tekstitilassa)."""
    from .aprsrx import parse_ax25
    p = parse_ax25(ax25)
    if not p:
        raise ValueError(tr("Paketti ei kelpaa lähetettäväksi"))
    info = p["info"].replace(b"\r", b" ").replace(b"\n", b" ")
    if b"\x03" in info or len(info) > 256:
        raise ValueError(tr("Paketti ei kelpaa lähetettäväksi"))
    via = [c for c, used in p["path"] if not used]
    unproto = f"UNPROTO {p['dest']}" + (f" VIA {','.join(via)}" if via else "")
    return [b"\x03", b"\r", f"MYCALL {p['src']}\r".encode(), f"{unproto}\r".encode(), b"CONV\r",
            info + b"\r", b"\x03", b"\r"]
# TNC KISS-tilaan käynnistyksessä ja takaisin suljettaessa (kokeellinen: ei testattu oikeilla laitteilla)
KISS_INIT = {
    "kenwood": [b"\r", b"TC 1\r", b"TN 2,0\r", b"KISS ON\r", b"RESTART\r"],     # TM-D710 / TH-D72: sisäinen TNC
    "kpc3": [b"\r", b"INTFACE KISS\r", b"RESET\r"],                               # Kantronics KPC-3+
}
INIT_DELAY = 0.6                                         # TNC:n käskyjen väli (s)
KISS_EXIT = bytes([0xC0, 0xFF, 0xC0])                    # KISS-tilasta pois (TNC palaa komentotilaan)
DEFAULT_PORTS = {"kiss_tcp": 8001, "agwpe": 8000}
BAUDS = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)
NAME_MAX = 40
HOST_RE = re.compile(r"^[A-Za-z0-9._:-]{1,253}$")
SERIAL_RE = re.compile(r"^[A-Za-z0-9._:/\\-]{1,200}$")

FEND, FESC, TFEND, TFESC = 0xC0, 0xDB, 0xDC, 0xDD


class LinkError(Exception):
    """Yhteysvirhe, jonka teksti näytetään käyttäjälle sellaisenaan."""


# --------------------------------------------------------------------------
# KISS
# --------------------------------------------------------------------------
class KissDecoder:
    """Purkaa KISS-virran kehyksiksi (vain datakehykset, portti 0–15)."""

    def __init__(self):
        self.buf = bytearray()
        self.in_frame = False
        self.esc = False

    def feed(self, data: bytes) -> list[bytes]:
        out = []
        for b in data:
            if b == FEND:
                if self.in_frame and len(self.buf) > 1 and (self.buf[0] & 0x0F) == 0:
                    out.append(bytes(self.buf[1:]))
                self.buf.clear()
                self.in_frame = True
                self.esc = False
                continue
            if not self.in_frame:
                continue
            if self.esc:
                b = FEND if b == TFEND else FESC if b == TFESC else b
                self.esc = False
            elif b == FESC:
                self.esc = True
                continue
            self.buf.append(b)
            if len(self.buf) > 2048:          # roskaa: aloitetaan alusta
                self.buf.clear()
                self.in_frame = False
        return out


# Otsakkeen perässä voi olla <UI …> ja [aika] kummassa järjestyksessä tahansa: TNC-2 "<UI>[aika]",
# Yaesu FTM "[22/12/26 20:46:34] <UI R>" (tieto seuraavalla rivillä).
_TNC2_HEAD = re.compile(r"^([A-Z0-9]{1,6}(?:-\d{1,2})?)>([A-Z0-9]{1,6}(?:-\d{1,2})?)((?:,[A-Z0-9]{1,6}(?:-\d{1,2})?\*?)*)"
                        r"((?:\s*(?:<[^>]*>|\[[^\]]*\]))*):(.*)$")


def tnc2_to_ax25(header: str, info: bytes) -> bytes | None:
    """TNC-2-monitoririvin otsake (SRC>DEST,DIGI1*,WIDE2-1) ja tieto → AX.25 UI -kehys. Tähti merkitsee
    viimeisen välittäneen digin: sitä edeltävät on myös käytetty."""
    from .aprsrx import encode_ax25
    m = _TNC2_HEAD.match(header + ":")
    if not m:
        return None
    path = [p for p in m[3].split(",") if p]
    last = max((i for i, p in enumerate(path) if p.endswith("*")), default=-1)
    path = [p.rstrip("*") + ("*" if i <= last else "") for i, p in enumerate(path)]
    try:
        return encode_ax25(m[1], m[2], path, info)
    except ValueError:
        return None


class Tnc2Decoder:
    """TNC-2-tekstitilan monitoririvit → AX.25-kehykset. Rivi "SRC>DEST,PATH:tieto"; jos TNC tulostaa otsakkeen
    omalle rivilleen (HEADERLN ON), tieto luetaan seuraavalta riviltä."""

    def __init__(self):
        self.buf = b""
        self.header: str | None = None

    def feed(self, data: bytes) -> list[bytes]:
        self.buf += data
        out = []
        *lines, self.buf = re.split(rb"\r\n|\r|\n", self.buf)
        if len(self.buf) > 4096:
            self.buf = b""
        for raw in lines:
            if not raw.strip():
                continue
            if self.header is not None:
                m = _TNC2_HEAD.match(raw.decode("latin-1"))
                if m and m[4].strip() and not m[5].strip():
                    t = raw.decode("latin-1")
                    self.header = t[:len(t) - len(m[5]) - 1]   # edellisellä ei ollut tietoa: uusi otsake
                    continue
                fr = tnc2_to_ax25(self.header, raw)
                self.header = None
                if fr:
                    out.append(fr)
                continue
            text = raw.decode("latin-1")
            m = _TNC2_HEAD.match(text)
            if not m:
                continue                         # komentokehote, käskyjen vastaukset, yhteystilan tekstit
            head = text[:len(text) - len(m[5]) - 1]
            if not m[5].strip():
                self.header = head               # tieto seuraavalla rivillä
                continue
            fr = tnc2_to_ax25(head, raw[len(head) + 1:])
            if fr:
                out.append(fr)
        return out


def kiss_frame(ax25: bytes, port: int = 0) -> bytes:
    body = bytes([(port & 0x0F) << 4]) + ax25
    body = body.replace(bytes([FESC]), bytes([FESC, TFESC])).replace(bytes([FEND]), bytes([FESC, TFEND]))
    return bytes([FEND]) + body + bytes([FEND])


# --------------------------------------------------------------------------
# AGWPE
# --------------------------------------------------------------------------
AGW_HDR = struct.Struct("<B3xcxBx10s10sII")      # portti, tyyppi, PID, lähettäjä, vastaanottaja, pituus, käyttäjä


def agw_frame(kind: bytes, data: bytes = b"", port: int = 0, pid: int = 0) -> bytes:
    return AGW_HDR.pack(port, kind, pid, b"", b"", len(data), 0) + data


class AgwDecoder:
    """Purkaa AGWPE-virran (otsake 36 tavua + data) ja palauttaa raa'at AX.25-kehykset ('K')."""

    def __init__(self):
        self.buf = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        self.buf += data
        out = []
        while len(self.buf) >= AGW_HDR.size:
            _port, kind, _pid, _f, _t, n, _u = AGW_HDR.unpack_from(self.buf)
            if n > 65536:                     # rikkinäinen virta
                self.buf.clear()
                break
            if len(self.buf) < AGW_HDR.size + n:
                break
            payload = bytes(self.buf[AGW_HDR.size:AGW_HDR.size + n])
            del self.buf[:AGW_HDR.size + n]
            if kind == b"K" and len(payload) > 1:
                out.append(payload[1:])       # ensimmäinen tavu on KISS-komentotavu (portti)
        return out


# --------------------------------------------------------------------------
# Asetukset
# --------------------------------------------------------------------------
def new_radio(kind: str = "kiss_tcp", **kw) -> dict:
    r = {"id": uuid.uuid4().hex[:8], "name": "", "type": kind, "enabled": True, "tx": True,
         "host": "127.0.0.1", "port": DEFAULT_PORTS.get(kind, 8001), "serial": "", "baud": 9600}
    r.update(kw)
    return r


def default_radios(old: dict) -> list[dict]:
    """Ennen 0.16:ta oli yksi Graywolf-yhteys (host/port): siitä tulee listan ensimmäinen radio."""
    return [new_radio("kiss_tcp", id="graywolf", name="Graywolf", host=old.get("host") or "127.0.0.1",
                      port=int(old.get("port") or 8001))]


def normalize_radios(items, old: list[dict] | None = None) -> list[dict]:
    if not isinstance(items, list):
        raise ValueError(tr("Virheellinen valinta"))
    if len(items) > 8:
        raise ValueError(tr("Enintään {n} radiota", n=8))
    prev = {r.get("id"): r for r in old or []}
    out, ids = [], set()
    for it in items:
        if not isinstance(it, dict):
            raise ValueError(tr("Virheellinen valinta"))
        kind = it.get("type") or "kiss_tcp"
        if kind not in TYPES:
            raise ValueError(tr("Tuntematon radion tyyppi: {x}", x=kind))
        rid = str(it.get("id") or "").strip()
        if not re.fullmatch(r"[a-z0-9]{1,16}", rid) or rid in ids:
            rid = uuid.uuid4().hex[:8]
        ids.add(rid)
        r = new_radio(kind, **{k: v for k, v in prev.get(rid, {}).items() if k in ("host", "port", "serial", "baud")})
        r["id"] = rid
        r["name"] = str(it.get("name") or "").strip()[:NAME_MAX]
        from .txroute import BANDS
        band = str(it.get("band") or prev.get(rid, {}).get("band") or "vhf")
        if band not in BANDS:
            raise ValueError(tr("Virheellinen valinta"))
        r["band"] = band
        r["enabled"] = bool(it.get("enabled", True))
        r["tx"] = bool(it.get("tx", kind not in ("sim", "tnc2"))) and kind not in RX_ONLY + CONTROL_ONLY
        if kind in ("kiss_tcp", "agwpe"):
            h = str(it.get("host") or "").strip() or "127.0.0.1"
            if not HOST_RE.match(h):
                raise ValueError(tr("Virheellinen palvelin: {x}", x=h))
            try:
                p = int(it.get("port") or DEFAULT_PORTS[kind])
            except (TypeError, ValueError):
                raise ValueError(tr("Virheellinen arvo: {x}", x=it.get("port"))) from None
            if not 1 <= p <= 65535:
                raise ValueError(tr("Arvon pitää olla {a}–{b}", a=1, b=65535))
            r["host"], r["port"] = h, p
        elif kind == "dw_audio":
            from . import direwolf
            r["dw"] = direwolf.normalize(it.get("dw") or {}, prev.get(rid, {}).get("dw"))
            if r["dw"]["modem"] == "ais":
                r["tx"] = False                     # AIS-vastaanotin ei lähetä
        elif kind in SERIAL_TYPES:
            s = str(it.get("serial") or "").strip()
            if s and not SERIAL_RE.match(s):
                raise ValueError(tr("Virheellinen sarjaportti: {x}", x=s))
            try:
                b = int(it.get("baud") or 9600)
            except (TypeError, ValueError):
                raise ValueError(tr("Virheellinen arvo: {x}", x=it.get("baud"))) from None
            if b not in BAUDS:
                raise ValueError(tr("Virheellinen nopeus: {x}", x=b))
            r["serial"], r["baud"] = s, b
        if kind != "sim":
            from .rigctl import rig_spec
            try:
                r["rig"] = rig_spec(it.get("rig") or prev.get(rid, {}).get("rig") or {})
            except ValueError:
                raise ValueError(tr("Radion ohjaus: tarkista osoite tai malli ja CAT-portti ({n})", n=r["name"] or kind)) from None
            own = it.get("bands", prev.get(rid, {}).get("bands"))
            if own:
                from .rigdesk import OWN_BANDS
                if not isinstance(own, list) or any(b not in OWN_BANDS for b in own):
                    raise ValueError(tr("Virheellinen valinta"))
                r["bands"] = [b for b in OWN_BANDS if b in own]
        if isinstance(prev.get(rid, {}).get("mem"), list):
            r["mem"] = prev[rid]["mem"]             # muistipaikat muutetaan vain radiopaneelista
        out.append(r)
    return out


def rts_shared(r: dict) -> bool:
    """CAT ja lähettimen avaus (RTS) samassa sarjaportissa, kuten Digirig Mobilessa: rigctld pitää portin, joten Direwolf ei voi
    avata sitä. Lähetin avataan silloin radion ohjauksen kautta (rigctld -P RTS)."""
    g, d = r.get("rig") or {}, r.get("dw") or {}
    return r.get("type") == "dw_audio" and g.get("kind") == "start" and d.get("ptt") == "rts" and bool(d.get("ptt_dev")) and d["ptt_dev"] == g.get("port")


def describe(r: dict) -> str:
    k = r.get("type")
    if k in CONTROL_ONLY:
        return tr("vain radion ohjaus")
    if k in ("kiss_tcp", "agwpe"):
        return f"{r.get('host')}:{r.get('port')}"
    if k in SERIAL_TYPES:
        return f"{r.get('serial')} {r.get('baud')} bit/s" if r.get("serial") else tr("sarjaportti valitsematta")
    if k == "dw_audio":
        dw = r.get("dw") or {}
        return f"Direwolf {dw.get('modem') or 1200} · {dw.get('adev_in') or tr('äänikortti valitsematta')}"
    if k == "sdr":
        return tr("SDR-tikku")
    return tr("simuloitu")


def serial_ports() -> list[dict]:
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    out = []
    for p in sorted(list_ports.comports(), key=lambda x: x.device):
        out.append({"device": p.device, "desc": (p.description or "").strip() if p.description != "n/a" else ""})
    return out


PROBE_SPEEDS = (9600, 57600, 19200, 38400, 115200, 4800, 1200)
PROBE_LISTEN = 4.0          # s kuuntelua nopeutta kohti


def classify(data: bytes) -> str:
    """Mitä sarjaportista tuli: "kiss" (kelvollisia AX.25-kehyksiä), "text" (tekstirivejä: TNC komento- tai
    monitoritilassa, Yaesu FTM), "noise" (tavuja, ei kumpaakaan: väärä nopeus) tai "" (hiljaa)."""
    if not data:
        return ""
    from .aprsrx import parse_ax25
    if any(parse_ax25(fr) for fr in KissDecoder().feed(data)):
        return "kiss"
    printable = sum(1 for b in data if 32 <= b < 127 or b in (9, 10, 13))
    if printable / len(data) > 0.9 and (b"\r" in data or b"\n" in data or b">" in data):
        if re.search(rb"\] <UI[^>]*>:", data):
            return "yaesu"                       # Yaesu FTM: COM PORT → OUTPUT: PACKET
        return "text"
    return "noise"


def probe_port(device: str, listen: float = PROBE_LISTEN, speeds=PROBE_SPEEDS) -> dict:
    """Kuuntelee sarjaporttia lähettämättä mitään. RTS ja DTR pidetään alhaalla ennen avaamista, koska
    äänikorttiliitäntä voi avata lähettimen RTS-linjalla. Palauttaa {device, result, baud, error}."""
    try:
        import serial
    except ImportError:
        return {"device": device, "result": "error", "error": tr("Sarjaporttituki puuttuu (pyserial)")}
    for baud in speeds:
        ser = serial.Serial()
        ser.port, ser.baudrate, ser.timeout = device, baud, 0.25
        ser.rts = False
        ser.dtr = False
        try:
            ser.open()
        except (serial.SerialException, OSError, ValueError) as e:
            return {"device": device, "result": "error", "error": explain_serial(e, device)}
        try:
            data, t0 = bytearray(), time.time()
            while time.time() - t0 < listen and len(data) < 4096:
                data += ser.read(512)
                kind = classify(bytes(data))
                if kind in ("kiss", "text", "yaesu") and len(data) > 16:
                    break
        except (serial.SerialException, OSError) as e:
            return {"device": device, "result": "error", "error": explain_serial(e, device)}
        finally:
            try:
                ser.close()
            except Exception:  # noqa: BLE001
                pass
        kind = classify(bytes(data))
        if kind in ("kiss", "text", "yaesu"):
            return {"device": device, "result": kind, "baud": baud}
        if kind == "":
            return {"device": device, "result": "silent"}        # hiljaisuus ei riipu nopeudesta

    return {"device": device, "result": "noise"}


def explain_serial(e: Exception, device: str) -> str:
    t = str(e)
    if "Permission denied" in t or "Errno 13" in t or "Access is denied" in t or "PermissionError" in t:
        why = tr("ei käyttöoikeutta – Linuxissa lisää käyttäjä dialout-ryhmään, tai portti on toisen ohjelman käytössä")
    elif "busy" in t.lower() or "Errno 16" in t:
        why = tr("toisen ohjelman käytössä")
    elif "No such file" in t or "Errno 2" in t or "FileNotFoundError" in t or "could not open port" in t and "cannot find" in t.lower():
        why = tr("laitetta ei löydy – onko kaapeli kiinni?")
    else:
        why = t or e.__class__.__name__
    return tr("Sarjaporttia {p} ei voi avata ({e})", p=device, e=why)


def find_radios(skip: set[str]) -> list[dict]:
    """Käy läpi sarjaportit (paitsi muiden radioiden käyttämät) ja kertoo, mistä tulee KISS-kehyksiä tai tekstiä."""
    from concurrent.futures import ThreadPoolExecutor
    ports = serial_ports()

    def one(p):
        if p["device"] in skip:
            return {"device": p["device"], "desc": p["desc"], "result": "inuse"}
        return {**probe_port(p["device"]), "desc": p["desc"]}
    if not ports:
        return []
    with ThreadPoolExecutor(max_workers=min(16, len(ports))) as ex:     # portit rinnakkain: haku kestää yhden portin verran
        return list(ex.map(one, ports))


# --------------------------------------------------------------------------
# Yhteydet
# --------------------------------------------------------------------------
class RadioLink:
    """Yksi radio. run() pitää yhteyden auki ja yrittää uudelleen katkon jälkeen."""
    retry = 15

    def __init__(self, cfg: dict, on_frame: Callable[[bytes, "RadioLink"], None], on_change: Callable[[], None]):
        self.cfg = dict(cfg)
        self.on_frame = on_frame
        self.on_change = on_change
        self.status = {"connected": False, "error": None, "since": None, "last": None, "count": 0, "tx": 0}

    @property
    def id(self) -> str:
        return self.cfg["id"]

    @property
    def name(self) -> str:
        return self.cfg.get("name") or describe(self.cfg)

    def signature(self) -> tuple:
        c = self.cfg
        return (c.get("type"), c.get("host"), c.get("port"), c.get("serial"), c.get("baud"), c.get("enabled"))

    def can_tx(self) -> bool:
        return bool(self.cfg.get("tx")) and bool(self.status["connected"]) and self.cfg.get("type") not in RX_ONLY

    def _set(self, **kw):
        if kw.get("connected"):
            logquiet.ok(log, f"Radio {self.name}")
        if any(self.status.get(k) != v for k, v in kw.items()):
            self.status.update(kw)
            self.on_change()

    def _got(self, frame: bytes):
        self.status["count"] += 1
        self.status["last"] = time.time()
        try:
            self.on_frame(frame, self)
        except Exception:  # noqa: BLE001
            log.exception("Kehyksen käsittely (%s)", self.name)

    def transmit(self, ax25: bytes):
        raise ConnectionError(tr("Radio {n} ei ole yhteydessä", n=self.name))

    async def run(self):
        while True:
            try:
                await self.session()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                self._set(connected=False, since=None, error=self.explain(e))
                logquiet.fail(log, f"Radio {self.name}", logging.WARNING, "Radio %s: %s", self.name, e)
            else:
                self._set(connected=False, since=None)
            await asyncio.sleep(self.retry)

    def explain(self, e: Exception) -> str:
        return str(e) or e.__class__.__name__

    async def session(self):
        raise NotImplementedError

    def close(self):
        pass


class _StreamLink(RadioLink):
    """TCP-yhteys (KISS TCP ja AGWPE)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.writer: asyncio.StreamWriter | None = None

    def decoder(self):
        raise NotImplementedError

    def hello(self) -> bytes:
        return b""

    def wrap(self, ax25: bytes) -> bytes:
        raise NotImplementedError

    def explain(self, e):
        h, p = self.cfg["host"], self.cfg["port"]
        if isinstance(e, ConnectionRefusedError):
            why = tr("yhteys estetty – onko ohjelma käynnissä ja portti oikein?")
        elif isinstance(e, asyncio.TimeoutError):
            why = tr("aikakatkaisu")
        elif isinstance(e, OSError):
            why = e.strerror or str(e) or e.__class__.__name__
        else:
            return super().explain(e)
        return tr("Ei yhteyttä {h}:{p} ({e})", h=h, p=p, e=why)
        return super().explain(e)

    async def session(self):
        reader, writer = await asyncio.wait_for(asyncio.open_connection(self.cfg["host"], int(self.cfg["port"])), 10)
        self.writer = writer
        try:
            if self.hello():
                writer.write(self.hello())
                await writer.drain()
            log.info("Radio %s yhdistetty (%s)", self.name, describe(self.cfg))
            self._set(connected=True, error=None, since=time.time())
            dec = self.decoder()
            while True:
                try:
                    data = await asyncio.wait_for(reader.read(4096), 30)
                except asyncio.TimeoutError:
                    continue
                if not data:
                    raise LinkError(tr("Yhteys suljettiin ({h}:{p})", h=self.cfg["host"], p=self.cfg["port"]))
                for fr in dec.feed(data):
                    self._got(fr)
        finally:
            self.writer = None
            writer.close()

    def transmit(self, ax25: bytes):
        if self.writer is None or not self.status["connected"]:
            super().transmit(ax25)
        self.writer.write(self.wrap(ax25))
        self.status["tx"] += 1
        self.status["tx_at"] = time.time()

    def close(self):
        if self.writer:
            self.writer.close()


class KissTcpLink(_StreamLink):
    def decoder(self):
        return KissDecoder()

    def wrap(self, ax25):
        return kiss_frame(ax25)


class AgwpeLink(_StreamLink):
    def decoder(self):
        return AgwDecoder()

    def hello(self):
        return agw_frame(b"k")                 # raakakehykset päälle

    def wrap(self, ax25):
        return agw_frame(b"K", b"\x00" + ax25)


class KissSerialLink(RadioLink):
    """KISS TNC sarjaportissa: USB-kaapeli tai Bluetooth (SPP näkyy sarjaporttina)."""
    retry = 10

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.ser = None
        self._port = None                        # avoin portti (myös vain vastaanottava), sulkemista varten
        self._tx_q: list[list[bytes]] = []
        self._tx_task = None

    def explain(self, e):
        name = e.__class__.__name__
        if name == "SerialException" or isinstance(e, OSError):
            if self.status.get("connected"):
                return tr("Sarjaportti {p} katkesi ({e})", p=self.cfg.get("serial") or "–", e=str(e) or name)
            return explain_serial(e, self.cfg.get("serial") or "–")
        return super().explain(e)

    async def session(self):
        port = self.cfg.get("serial")
        if not port:
            raise LinkError(tr("Valitse sarjaportti"))
        try:
            import serial
        except ImportError:
            raise LinkError(tr("Sarjaporttituki puuttuu (pyserial)")) from None
        rx_only = self.cfg.get("type") in RX_ONLY
        if rx_only:
            # Yaesu FTM: ei mitään radiolle; RTS ja DTR alhaalla ennen avaamista (kuten porttien haussa)
            def _open():
                s_ = serial.Serial()
                s_.port, s_.baudrate, s_.timeout = port, int(self.cfg.get("baud") or 9600), 0.5
                s_.rts = False
                s_.dtr = False
                s_.open()
                return s_
            ser = await asyncio.to_thread(_open)
        else:
            ser = await asyncio.to_thread(serial.Serial, port, int(self.cfg.get("baud") or 9600), timeout=0.5)
        self.ser = None if rx_only else ser      # transmit() ei pääse kirjoittamaan vain vastaanottavaan porttiin
        self._port = ser
        try:
            text = self.cfg.get("type") in ("tnc2", "yaesu_rx")
            for cmd in [] if rx_only else TNC2_INIT if text else KISS_INIT.get(self.cfg.get("type"), []):   # TNC KISS-tilaan / monitorointi
                await asyncio.to_thread(ser.write, cmd)
                await asyncio.sleep(INIT_DELAY)
            if self.cfg.get("type") in KISS_INIT or text:
                await asyncio.to_thread(ser.reset_input_buffer)
            log.info("Radio %s yhdistetty (%s)", self.name, describe(self.cfg))
            self._set(connected=True, error=None, since=time.time())
            dec = Tnc2Decoder() if text else KissDecoder()
            while True:
                data = await asyncio.to_thread(ser.read, 4096)
                for fr in dec.feed(data or b""):
                    self._got(fr)
        finally:
            self.ser = None
            self._port = None
            if self.cfg.get("type") in KISS_INIT:
                try:
                    await asyncio.to_thread(ser.write, KISS_EXIT)
                except Exception:  # noqa: BLE001
                    pass
            await asyncio.to_thread(ser.close)

    def transmit(self, ax25: bytes):
        if self.cfg.get("type") in RX_ONLY:
            raise ConnectionError(tr("Radio {n} on vain vastaanottoon", n=self.name))
        if self.ser is None or not self.status["connected"]:
            super().transmit(ax25)
        if self.cfg.get("type") in RX_ONLY:
            raise ConnectionError(tr("Radio {n} on vain vastaanottoon", n=self.name))
        if self.cfg.get("type") == "tnc2":
            cmds = tnc2_tx_commands(ax25)          # virhe heti kutsujalle, jos paketti ei kelpaa
            self._tx_q.append(cmds)
            if self._tx_task is None or self._tx_task.done():
                self._tx_task = asyncio.get_running_loop().create_task(self._tnc2_sender())
        else:
            self.ser.write(kiss_frame(ax25))
        self.status["tx"] += 1
        self.status["tx_at"] = time.time()

    async def _tnc2_sender(self):
        """TNC-2-tekstitilan lähetykset jonossa: käskyjen väliin tauko, ettei TNC hukkaa niitä."""
        while self._tx_q and self.ser is not None:
            cmds = self._tx_q.pop(0)
            try:
                for c in cmds:
                    await asyncio.to_thread(self.ser.write, c)
                    await asyncio.sleep(TNC2_TX_DELAY)
            except Exception as e:  # noqa: BLE001
                self._set(error=tr("Lähetys TNC-2-tekstitilassa epäonnistui: {e}", e=str(e) or e.__class__.__name__))
                log.warning("TNC-2-lähetys %s: %s", self.name, e)

    def close(self):
        if self.ser:
            try:
                if self.cfg.get("type") in KISS_INIT:
                    self.ser.write(KISS_EXIT)
                self.ser.close()
            except Exception:  # noqa: BLE001
                pass
        elif self._port:                         # vain vastaanottava portti: suljetaan kirjoittamatta mitään
            try:
                self._port.close()
            except Exception:  # noqa: BLE001
                pass


class SimLink(RadioLink):
    """Simuloitu radio: keksittyjä APRS-asemia ja digipiittereitä kotisijainnin ympärillä (testaukseen)."""
    STATIONS = [("OH0SIM-9", ">", 0.12, 40), ("OH0SIM-7", "[", 0.05, 200), ("OH0SIM", "-", 0.22, 100),
                ("OH0WX", "_", 0.3, 300), ("OH0SIM-5", "k", 0.4, 30)]
    DIGIS = ["OH0DGA", "OH0DGB"]

    def __init__(self, *a, home: Callable[[], tuple[float, float] | None] = None, interval: float = 8.0, **kw):
        super().__init__(*a, **kw)
        self.home = home or (lambda: None)
        self.interval = interval
        self.rand = random.Random(4242)
        self.sent: list[bytes] = []

    def frame(self, n: int) -> bytes:
        from .aprsrx import encode_ax25
        call, sym, dist_deg, bearing = self.STATIONS[n % len(self.STATIONS)]
        lat0, lon0 = self.home() or (60.17, 24.94)
        b = math.radians(bearing + self.rand.uniform(-20, 20))
        d = dist_deg * self.rand.uniform(0.6, 1.4)
        lat = lat0 + d * math.cos(b)
        lon = lon0 + d * math.sin(b) / max(0.2, math.cos(math.radians(lat0)))

        def dm(v, pos, neg, w):
            h = pos if v >= 0 else neg
            v = abs(v)
            return f"{int(v):0{w}d}{(v - int(v)) * 60:05.2f}{h}"
        pos = f"{dm(lat, 'N', 'S', 2)}/{dm(lon, 'E', 'W', 3)}"
        if n % 7 == 6:            # iGaten radioon välittämä paketti
            info = f"}}OH0NET-9>APRS,TCPIP,OH0IGT*:!{pos}>Simuloitu APRS-IS-asema".encode()
            return encode_ax25("OH0IGT", "APRS", ["WIDE1-1"], info)
        if n % 9 == 7:            # objekti
            info = f";SIM-REP  *111111z{pos.replace('/', 'R')}&145.000 Simuloitu toistin".encode()
        elif sym == "_":          # sääasema
            t = int(self.rand.uniform(20, 60))
            info = f"!{pos}_{self.rand.randint(0, 359):03d}/{self.rand.randint(0, 15):03d}g{self.rand.randint(5, 25):03d}t{t:03d}h{self.rand.randint(40, 99):02d}b{self.rand.randint(9900, 10300):05d}".encode()
        else:
            info = f"!{pos}{sym}Simuloitu asema".encode()
        r = self.rand.random()
        if r < 0.4:
            path = []                                           # kuultu suoraan
        elif r < 0.75:
            path = [self.DIGIS[0] + "*", "WIDE2-1"]
        else:
            path = [self.DIGIS[0] + "*", self.DIGIS[1] + "*", "WIDE2"]
        return encode_ax25(call, "APZSIM", path, info)

    async def session(self):
        self._set(connected=True, error=None, since=time.time())
        n = 0
        while True:
            self._got(self.frame(n))
            n += 1
            await asyncio.sleep(self.interval)

    def transmit(self, ax25: bytes):
        if not self.status["connected"]:
            super().transmit(ax25)
        self.sent.append(ax25)
        del self.sent[:-50]
        self.status["tx"] += 1
        self.status["tx_at"] = time.time()


class DirewolfLink(KissTcpLink):
    """Äänikortti Direwolfin kautta: ohjelma käynnistää Direwolfin ja puhuu sille KISS TCP:llä (127.0.0.1)."""
    retry = 20

    def __init__(self, *a, rig_addr: Callable[[], str] = None, workdir: Path | None = None, **kw):
        super().__init__(*a, **kw)
        from .direwolf import DirewolfProcess
        self.rig_addr = rig_addr or (lambda: "")
        self.dwp = DirewolfProcess(workdir or Path("."), self.name)

    def signature(self) -> tuple:
        c = self.cfg
        return (c.get("type"), c.get("enabled"), tuple(sorted((c.get("dw") or {}).items())),
                tuple(sorted((c.get("rig") or {}).items())))

    def explain(self, e):
        if self.dwp.state.get("error"):
            return self.dwp.state["error"]
        if isinstance(e, (ValueError, RuntimeError, LinkError)):
            return str(e)
        return super().explain(e)

    async def session(self):
        from .direwolf import build_conf
        dw = self.cfg.get("dw") or {}
        if rts_shared(self.cfg):
            dw = {**dw, "ptt": "rig", "ptt_dev": ""}
        rig = self.rig_addr() if dw.get("ptt") == "rig" else ""
        build_conf(dw, 1, rig)                      # tarkistus ennen käynnistystä (selkokielinen virhe)
        self.dwp.stop()
        await self.dwp.start(lambda port: build_conf(dw, port, rig))
        try:
            if not await self.dwp.wait_ready():
                raise LinkError(self.dwp.state.get("error") or tr("Direwolf ei käynnistynyt"))
            self.cfg["host"], self.cfg["port"] = "127.0.0.1", self.dwp.port
            await asyncio.sleep(0.3)
            await super().session()
        finally:
            self.dwp.stop()

    def close(self):
        super().close()
        self.dwp.stop()


class SdrLink(DirewolfLink):
    """SDR-tikku APRS-vastaanottimena: rtl_fm kuuntelee taajuutta, Direwolf purkaa paketit putkesta. Ei lähetystä."""
    retry = 10

    def __init__(self, *a, hub=None, **kw):
        super().__init__(*a, **kw)
        self.hub = hub
        self.stick = None                           # sdr.StickProc tai koko 2 metrin käytössä sdr.BandFeed

    def signature(self) -> tuple:
        s = self.cfg.get("sdr") or {}
        if "pkt" in s:                              # tikun ohjelma on hubin: vahvistuksen muutos ei katkaise Direwolfia
            return (self.cfg.get("type"), s["id"], s["pkt"], s["hz"])
        return (self.cfg.get("type"), *(s.get(k) for k in ("id", "hz", "gain", "ppm", "bias", "rate")))

    def explain(self, e):
        return self.stick.error if self.stick is not None and self.stick.error else super().explain(e)

    async def session(self):
        from .direwolf import build_conf, find_binary
        from .sdr import FM_RATE
        s = self.cfg["sdr"]
        if not find_binary():
            raise LinkError(tr("Direwolf puuttuu tästä asennuksesta (lähdekoodista ajettaessa asenna direwolf)"))
        self.dwp.stop()
        band = "pkt" in s
        if band:
            self.stick, fd = await self.hub.feed(s), asyncio.subprocess.PIPE
        else:
            self.stick, fd = await self.hub.open(s, "aprs")
        try:
            try:
                await self.dwp.start(lambda port: build_conf({"adev_in": "stdin", "adev_out": "null", "modem": 1200}, port, rate=FM_RATE), stdin=fd)
                if band:
                    self.stick.w = self.dwp.proc.stdin
            finally:
                if not band:
                    os.close(fd)
            if not await self.dwp.wait_ready():
                raise LinkError(self.stick.error or self.dwp.state.get("error") or tr("Direwolf ei käynnistynyt"))
            self.cfg["host"], self.cfg["port"] = "127.0.0.1", self.dwp.port
            await asyncio.sleep(0.3)
            watch = asyncio.get_running_loop().create_task(self._watch_band() if band else self._watch())
            try:
                await KissTcpLink.session(self)
            except (LinkError, OSError):
                await asyncio.sleep(0.3)             # tikkuohjelman viimeiset rivit kertovat syyn
                raise LinkError(self.stick.error or tr("Tikun kuuntelu keskeytyi")) from None
            finally:
                watch.cancel()
        finally:
            self.dwp.stop()
            self.stick.stop()

    async def _watch(self):
        """Direwolf raportoi äänen näytetaajuuden 30 s välein. Jos ääntä ei tule, tikku on jumissa: käynnistetään uudelleen."""
        while True:
            await asyncio.sleep(20)
            if time.time() - (self.dwp.state.get("audio_at") or self.dwp.state["started"]) > 100:
                self.stick.error = tr("Tikulta ei tule tietoa")
                self.stick.stop()
                return

    async def _watch_band(self):
        """Koko 2 m: hub käynnistää tikun itse uudelleen, ja Direwolf odottaa sen yli. Pitkä tauko näytetään virheenä."""
        while time.time() - self.stick.at < 12:
            await asyncio.sleep(2)
        self.stick.error = (self.hub.state.get(self.stick.sid) or {}).get("error") or tr("Tikulta ei tule tietoa")
        self.dwp.stop()

    def transmit(self, ax25: bytes):
        raise ConnectionError(tr("Radio {n} on vain vastaanottoon", n=self.name))

    def close(self):
        super().close()
        if self.stick is not None:
            self.stick.stop()


LINKS = {"sdr": SdrLink, "dw_audio": DirewolfLink, "kiss_tcp": KissTcpLink, "agwpe": AgwpeLink, "kiss_serial": KissSerialLink, "kenwood": KissSerialLink,
         "kpc3": KissSerialLink, "tnc2": KissSerialLink, "yaesu_rx": KissSerialLink, "sim": SimLink}
