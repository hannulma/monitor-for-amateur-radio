"""Syötteiden seuranta ja viestien lähetys DMR-radioon Brandmeisterin
APRS-yhdyskäytävän kautta.

Brandmeister välittää APRS-viestin DMR-tekstiviestinä radiolle, jonka DMR-ID:hen
kutsu+SSID on liitetty BM SelfCaressa (APRS-asetukset). Viesti lähetetään
APRS-IS-verkkoon omalla kutsulla ja passcodella.
"""
from __future__ import annotations

import asyncio
import html
import inspect
import json
import logging
import re
import ssl
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path

import aiohttp

from . import logquiet
from .aprsquery import Queries, is_query
from .aprswait import Waiting
from .i18n import get_lang, tr

log = logging.getLogger("bmmonitor.msg")

APRS_MSG_MAX = 67
SEND_PARTS = 3              # käsin kirjoitettu viesti jaetaan enintään näin moneen APRS-viestiin
TOCALL = "APZBMM"
RETRY_INTERVAL = 45
MAX_TRIES = 3
GATE_MAX_AGE = 10        # iGate: radiolla kuultua pakettia ei lähetetä APRS-IS:ään myöhemmin kuin tämän jälkeen (s)
RF_RETRY_INTERVAL = 60        # radiolla harvemmin kuin APRS-IS:ssä: kanava on yhteinen
RF_MIN_GAP = 5                # sekuntia peräkkäisten radiolähetysten välillä
RF_MAX_PER_10MIN = 30         # yläraja radiolähetyksille (viestit + kuittaukset)
ACK_HOLD = 20                 # samaa viestiä ei kuitata uudelleen näin pian (sama viesti RF:ltä ja iGaten kautta IS:stä)
ROUTES = ("auto", "is", "rf", "both")      # both = radio ja APRS-IS samalla viestinumerolla

DEFAULT_MESSAGING = {
    "enabled": False,
    "login": "",              # esim. OH2ABC-13 (ei sama kuin iGaten/Graywolfin tunnus)
    "passcode": "",           # tyhjä = lasketaan kutsusta
    "server": "rotate.aprs2.net",
    "port": 14580,
    "recipients": [],         # esim. ["OH2ABC-7"] = radion kutsu+SSID BM SelfCaresta
    "ascii": False,           # muunna ääkköset (ä->a) jos radio näyttää ne väärin
    "no_ack": False,          # True = lähetä kerran ilman viestinumeroa, älä odota kuittausta
    "aprs_watch": [],         # kutsut (ilman SSID:tä), joiden kaikkien SSID:iden APRS-viestit näytetään
    "max_parts": 2,           # pitkä otsikko jaetaan enintään näin moneen viestiin
    "max_per_check": 3,       # enintään näin monta uutta uutista per syöte kerralla
    "feed_interval": 600,     # sekuntia
    "feeds": [
        {"name": "BM", "url": "https://news.brandmeister.network/feed/", "enabled": True, "cmd": "BM"},
    ],
    "queries": True,           # vastaa muiden asemien APRS-kyselyihin (?APRSD, ?APRST …)
    "commands_enabled": True,  # vastaa radiosta lähetettyihin komentoihin (OHJE, TG244, KUKA ...)
    "commands_all": False,     # False = vain vastaanottajat, oma kutsu ja sallittujen lista
    "commands_allow": [],
    "notify_msgs": False,      # työpöytäilmoitus uudesta APRS-viestistä
    "rf_tx": False,            # salli APRS-viestien lähetys radiolla Graywolfin KISS-portin kautta
    "route": "auto",           # oletusreitti: auto (RF, jos vastaanottaja kuultu radiolla äskettäin) / is / rf / both
    "rf_path": "WIDE1-1,WIDE2-1",
    "rf_heard_min": 30,        # automaattireitti: vastaanottaja kuultu radiolla näin monen minuutin sisällä
    "bln": True,               # näytä tiedotteet (BLN)
    "bln_is": True,            # tiedotteet myös APRS-IS:stä (lähialue ja tilatut ryhmät)
    "bln_km": 1000,            # APRS-IS-tiedotteiden lähettäjä enintään näin kaukana (etuliitteen sijainti); 0 = kaikki
    "bln_groups": [],          # tilatut ryhmätiedotteet (tyhjä = kaikki)
    "bln_notify": False,       # ilmoitus uudesta tiedotteesta
    "groups": [],              # ANSRVR-ryhmät, joihin olet liittynyt
    "groups_keep": True,       # jatka jäsenyyttä automaattisesti (K 6 h välein)
}

_SSL_CTX = None


def ssl_context() -> ssl.SSLContext:
    """Varmennetarkistus käyttöjärjestelmän omalla tarkistimella (truststore), kuten selaimessa.
    Windows osaa silloin hakea puuttuvat juuri- ja välivarmenteet. Varalla certifi-paketti."""
    global _SSL_CTX
    if _SSL_CTX is None:
        try:
            import truststore
            _SSL_CTX = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except Exception:  # noqa: BLE001
            try:
                import certifi
                _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
            except Exception:  # noqa: BLE001
                _SSL_CTX = ssl.create_default_context()
    return _SSL_CTX


def ws_options() -> dict:
    """socket.io/websocket-client-asetukset: sama käyttöjärjestelmän varmennetarkistus kuin muissa hauissa.
    Ilman tätä websocket-client lukee varmenteet OpenSSL:n oletuspolusta, joka on tyhjä mm. macOS-sovelluspaketissa."""
    return {"sslopt": {"context": ssl_context()}}


def http_session(timeout: int = 30) -> aiohttp.ClientSession:
    return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout),
                                 connector=aiohttp.TCPConnector(ssl=ssl_context()))
    # Huom: ei omaa User-Agentia – Brandmeisterin API palauttaa silloin 403.


async def read_body(resp, limit: int) -> bytes:
    """Koko vastausrunko enintään limit tavua. (StreamReader.read(n) palauttaa vain sen, mitä on jo saapunut,
    joten isompi vastaus katkeaisi kesken.)"""
    buf = bytearray()
    async for chunk in resp.content.iter_chunked(65536):
        buf += chunk
        if len(buf) > limit:
            raise ValueError(tr("Vastaus on liian suuri"))
    return bytes(buf)


def friendly_error(e: Exception) -> str:
    msg = str(e) or e.__class__.__name__
    if "CERTIFICATE_VERIFY_FAILED" in msg or isinstance(e, aiohttp.ClientConnectorCertificateError):
        host = getattr(e, "host", "") or ""
        return tr("Varmenteen tarkistus epäonnistui ({host}). ", host=host) + tr(
            "Päivitä: pip install --upgrade truststore certifi")
    if isinstance(e, asyncio.TimeoutError):
        return tr("Aikakatkaisu")
    return msg


CALL_RE = re.compile(r"^[A-Z0-9]{3,7}(-[A-Z0-9]{1,2})?$")


def aprs_passcode(call: str) -> int:
    base = call.split("-")[0].upper()
    h = 0x73E2
    for i, ch in enumerate(base):
        h ^= ord(ch) << 8 if i % 2 == 0 else ord(ch)
    return h & 0x7FFF


def clean_text(text: str, ascii_only: bool) -> str:
    text = html.unescape(re.sub(r"<[^<>]*>", " ", text or ""))   # lineaarinen myös monilla <-merkeillä
    text = re.sub(r"\s+", " ", text).strip()
    # APRS-viestissä ei saa olla merkkejä | ~ {
    text = text.replace("|", "/").replace("~", "-").replace("{", "(")
    text = text.replace("–", "-").replace("—", "-").replace("’", "'") \
        .replace("‘", "'").replace("“", '"').replace("”", '"').replace("…", "...")
    if ascii_only:
        if get_lang() in ("sv", "nb", "da"):     # ruotsi, norja ja tanska: å → aa, æ → ae, ø → oe, ruotsin ä/ö → a/o (NFKD)
            for x, y in (("å", "aa"), ("Å", "Aa"), ("æ", "ae"), ("Æ", "Ae"), ("ø", "oe"), ("Ø", "Oe")):
                text = text.replace(x, y)
        if get_lang() == "is":     # islanti: þ → th, ð → d (æ → ae alla, á/é/ö … NFKD)
            for x, y in (("þ", "th"), ("Þ", "Th"), ("ð", "d"), ("Ð", "D"), ("æ", "ae"), ("Æ", "Ae")):
                text = text.replace(x, y)
        if get_lang() == "de":     # saksassa ä → ae, ö → oe, ü → ue, ß → ss
            for x, y in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss")):
                text = text.replace(x, y)
        # ranskan ligatuurit ja kulmalainausmerkit eivät hajoa NFKD:ssä (sitova välilyönti on jo muutettu tavalliseksi)
        for x, y in (("œ", "oe"), ("Œ", "OE"), ("æ", "ae"), ("Æ", "AE"), ("« ", '"'), (" »", '"'), ("«", '"'), ("»", '"')):
            text = text.replace(x, y)
        text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return text


def split_message(text: str, max_parts: int) -> list[str]:
    return split_info(text, max_parts)[0]


def split_info(text: str, max_parts: int) -> tuple[list[str], bool]:
    """Viesti APRS-viesteiksi (≤ 67 merkkiä, jatko " >>"); toinen arvo kertoo, katkaistiinko loppu ("...")."""
    if len(text) <= APRS_MSG_MAX:
        return [text], False
    cut_off = False
    parts: list[str] = []
    rest = text
    while rest and len(parts) < max_parts:
        last = len(parts) == max_parts - 1
        if len(rest) <= APRS_MSG_MAX:
            parts.append(rest)
            rest = ""
            break
        limit = APRS_MSG_MAX - 3
        cut = rest.rfind(" ", 0, limit)
        if cut < limit * 0.6:
            cut = limit
        chunk = rest[:cut].rstrip()
        if last:
            parts.append(chunk + "...")
            rest = ""
            cut_off = True
        else:
            parts.append(chunk + " >>")
            rest = rest[cut:].lstrip()
    return parts, cut_off


def validate_call(c: str) -> str:
    c = c.strip().upper()
    if not CALL_RE.match(c):
        raise ValueError(tr("Virheellinen kutsu: {x} (muoto esim. OH2ABC-7)", x=repr(c)))
    return c


# --------------------------------------------------------------------------
# APRS-IS
# --------------------------------------------------------------------------
class AprsClient:
    def __init__(self, hub: "MessagingHub"):
        self.hub = hub
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.connected = False
        self.since: float | None = None        # yhteys auki tästä lähtien
        self.verified = None          # True/False palvelimen logresp-vastauksesta
        self.server_name = ""
        self.error = None
        self.msgid = int(time.time()) % 900
        self.pending: dict[str, dict] = {}     # msgid -> lokirivi
        self.queue: asyncio.Queue = asyncio.Queue()
        self._config_version = 0
        self._filter_sent = ""
        self._filter_at = 0.0
        self.n_rx = self.n_tx = 0              # paketit käynnistyksestä (Signaalin reitti)
        self.last_rx: float | None = None
        self.last_tx: float | None = None

    @property
    def cfg(self):
        return self.hub.cfg

    def next_id(self) -> str:
        self.msgid = (self.msgid + 1) % 1000
        return str(self.msgid)

    async def run(self):
        while True:
            ver = self.hub.config_version
            if not self.cfg.get("login"):
                self.connected = False
                await asyncio.sleep(2)
                continue
            try:
                await self._session(ver)
            except Exception as e:  # noqa: BLE001
                self.error = str(e) or e.__class__.__name__
                logquiet.fail(log, "APRS-IS", logging.WARNING, "APRS-IS: %s", self.error)
            self.connected = False
            self.hub.touch()
            await self._close()
            if self.hub.config_version == ver:
                # ilman verkkoa odotus kasvaa 15 s → 2 min (palvelimia ei kuormiteta turhaan)
                n = logquiet.failing("APRS-IS")
                await asyncio.sleep(min(120, 15 * 2 ** max(0, n - 1)) if n else 15)

    async def _close(self):
        if self.writer:
            try:
                self.writer.close()
            except Exception:  # noqa: BLE001
                pass
        self.reader = self.writer = None

    _filter_chk = 0.0

    async def _refilter(self):
        """Suodatin vaihdetaan yhteyttä katkaisematta (#filter-komento), kun aktivoijalista tai autonäkymän sijainti
        muuttuu; enintään kerran minuutissa."""
        self._filter_chk = time.time()
        flt = self._filter()
        if flt != self._filter_sent and time.time() - self._filter_at > 60:
            self._filter_sent, self._filter_at = flt, time.time()
            self.writer.write(f"#filter {flt}\r\n".encode())
            await self.writer.drain()
            log.info("APRS-IS-suodatin päivitetty")

    def _filter(self) -> str:
        pats = "/".join(f"{b}*" for b in sorted(self.hub.watch_bases()))
        f = f"g/{pats} b/{pats}"
        if self.hub.cfg.get("bln", True) and self.hub.cfg.get("bln_is", True):
            f += " g/BLN*"                    # tiedotteet (lähialue ja tilatut ryhmät suodatetaan ohjelmassa)
        area = self.hub.rf.is_filter() if self.hub.rf is not None else ""     # APRS-kartan APRS-IS-taso
        act = self.hub.act.is_filter() if self.hub.act is not None else ""    # aktivoijat APRS-kartalle
        st = self.hub.station.is_filter() if self.hub.station is not None else ""   # iGate: viestit radioon
        trip = self.hub.trip.is_filter() if self.hub.trip is not None else ""      # Matkavahti: seurattava asema
        me = self.hub.heardme.is_filter() if self.hub.heardme is not None else ""   # Kuulunko minä?: kuulijoiden sijainnit
        return " ".join(x for x in (f, area, act, st, trip, me, self.hub.waiting.is_filter()) if x)

    async def _session(self, ver: int):
        login = self.cfg["login"].upper()
        passcode = str(self.hub.passcode_secret or self.cfg.get("passcode") or aprs_passcode(login))
        self.reader, self.writer = await asyncio.wait_for(
            asyncio.open_connection(self.cfg.get("server") or "rotate.aprs2.net",
                                    int(self.cfg.get("port") or 14580)), 20)
        from . import __version__
        pats = "/".join(f"{b}*" for b in sorted(self.hub.watch_bases()))
        self._filter_sent = self._filter()
        self.writer.write(f"user {login} pass {passcode} vers BMMonitor {__version__} filter {self._filter_sent}\r\n".encode())
        await self.writer.drain()
        self.connected, self.since = True, time.time()
        logquiet.ok(log, "APRS-IS")
        self.error = None
        self.verified = None
        self.hub.touch()
        log.info("APRS-IS yhdistetty (%s)", login)
        sender = asyncio.create_task(self._sender(login))
        keepalive_at = time.time() + 600
        try:
            while self.hub.config_version == ver:
                try:
                    line = await asyncio.wait_for(self.reader.readline(), 5)
                except asyncio.TimeoutError:
                    await self._refilter()
                    if time.time() > keepalive_at:
                        self.writer.write(b"#keepalive\r\n")
                        await self.writer.drain()
                        keepalive_at = time.time() + 600
                    continue
                if not line:
                    raise ConnectionError(tr("APRS-IS sulki yhteyden"))
                self._handle_line(line.decode("utf-8", "replace").strip(), login, line.rstrip(b"\r\n"))
                if time.time() - self._filter_chk > 15:       # vilkas syöte: aikakatkaisua ei tule
                    await self._refilter()
        finally:
            sender.cancel()

    def _handle_line(self, line: str, login: str, raw: bytes | None = None):
        if line.startswith("#"):
            if "logresp" in line:
                self.verified = " verified" in line and "unverified" not in line
                m = re.search(r"server (\S+)", line)
                self.server_name = m.group(1) if m else ""
                if not self.verified:
                    self.error = tr("Passcode ei kelpaa (unverified) – viestejä ei välitetä")
                self.hub.touch()
            return
        self.n_rx += 1
        self.last_rx = time.time()
        self.hub.waiting.on_is_line(line)                 # viesti, joka odottaa tämän aseman kuulumista
        if self.hub.trip is not None and self.hub.trip.cfg.get("enabled"):
            try:
                self.hub.trip.on_is_line(line)
            except Exception:  # noqa: BLE001
                log.debug("Matkavahti", exc_info=True)
        if self.hub.heardme is not None:
            try:
                self.hub.heardme.on_is_line(line)
            except Exception:  # noqa: BLE001
                log.debug("Kuulunko minä", exc_info=True)
        if self.hub.act is not None and self.hub.act.aprs_watch and ":" in line:
            try:
                self._act_line(line)
            except Exception:  # noqa: BLE001
                log.debug("Aktivoija APRS-IS:ssä", exc_info=True)
        if self.hub.rf is not None and ":" in line and not line.startswith(("#",)):
            try:
                if self.hub.rf.wants_is() or self.hub.rf.follow.wants(line):
                    self.hub.rf.handle_is_line(line)
            except Exception:  # noqa: BLE001
                log.debug("APRS-IS-kartta", exc_info=True)
        if self.hub.station is not None and ":" in line:
            try:
                if "::" in line:
                    self.hub.station.gate_is(line, raw=raw)  # iGate: viesti radiolla kuullulle asemalle (tavut muuttamatta)
                else:
                    self.hub.station.note_is_line(line, time.time())
            except Exception:  # noqa: BLE001
                log.exception("iGate APRS-IS → radio")
        # APRS-viesti:  SRC>DST,PATH::ADDRESSEE:ackNN / rejNN / teksti{NN
        m = re.match(r"^([^>]+)>([^:]*)::([^:]{9}):(.*)$", line)
        if m:
            self.hub.handle_message(m.group(1).upper(), m.group(3).strip().upper(), m.group(4), "is", f"{m.group(1)}>{m.group(2)}")

    def _act_line(self, line: str):
        from .aprsrx import parse_position, parse_symbol, parse_third_party
        m = re.match(r"^([A-Z0-9]{1,6}(?:-[0-9A-Z]{1,2})?)>([A-Z0-9-]{1,9})[^:]*:(.+)$", line)
        if not m:
            return
        src, dest, info = m[1], m[2], m[3].encode("latin-1", "replace")
        if info[:1] == b"}":
            tp = parse_third_party(info)
            if not tp:
                return
            src, dest, info = tp["src"], tp["dest"], tp["info"]
        pos = parse_position(dest, info)
        if pos:
            self.hub.act.handle_aprs(src, pos, parse_symbol(dest, info), "is")

    async def _sender(self, login: str):
        while True:
            item = await self.queue.get()
            if item[0] == "gate":                   # iGate: radiolla kuultu paketti APRS-IS:ään heti (ei 2 s taukoa)
                if len(item) > 2 and time.time() - item[2] > GATE_MAX_AGE:
                    continue                        # ei myöhästyneitä (yhteyskatkon ajalta): asemat hyppisivät kartalla
                data = item[1] if isinstance(item[1], bytes) else item[1].encode("utf-8", errors="replace")
                self.writer.write(data + b"\r\n")
                await self.writer.drain()
                self._note_tx()
                log.debug("iGate > %r", data[:120])
                continue
            if item[0] == "raw":
                line = item[1]
            else:
                _, entry = item
                if entry["status"] not in ("jonossa", "uudelleen"):
                    continue
                if not self.verified and self.verified is not None:
                    entry["status"] = "virhe: passcode"
                    self.hub.touch()
                    continue
                entry["tries"] += 1
                entry["sent_time"] = time.time()
                if entry.get("no_ack"):
                    # Ei viestinumeroa -> vastaanottaja ei kuittaa eikä BM lähetä uudelleen; yksi lähetys.
                    entry["status"] = "lähetetty (ei kuittausta)"
                    line = f"{entry.get('from') or login}>{TOCALL},TCPIP*::{entry['to']:<9}:{entry['text']}"
                else:
                    entry["status"] = "lähetetty"
                    self.pending[entry["msgid"]] = entry
                    line = f"{entry.get('from') or login}>{TOCALL},TCPIP*::{entry['to']:<9}:{entry['text']}{{{entry['msgid']}"
                    # radio + APRS-IS: uudelleenlähetys radion tahdissa (kopio radioon lähtee samalla)
                    asyncio.get_running_loop().call_later(RF_RETRY_INTERVAL if entry.get("route") == "both" else RETRY_INTERVAL,
                                                          self._retry, entry)
                self.hub.touch()
            self.writer.write((line + "\r\n").encode("utf-8"))
            await self.writer.drain()
            self._note_tx()
            log.info("APRS > %s", line)
            await asyncio.sleep(2)      # älä tulvi verkkoa

    def _note_tx(self):
        self.n_tx += 1
        self.last_tx = time.time()

    def _retry(self, entry: dict):
        if entry["status"] != "lähetetty" or entry["msgid"] not in self.pending:
            return
        if entry["tries"] >= MAX_TRIES:
            self.pending.pop(entry["msgid"], None)
            entry["status"] = "ei kuittausta"
            self.hub.touch()
            return
        entry["status"] = "uudelleen"
        self.hub.enqueue(entry)

    def send(self, to: str, text: str, source: str = "", src: str | None = None, route: str | None = None, no_ack: bool | None = None) -> dict:
        no_ack = bool(self.cfg.get("no_ack")) if no_ack is None else no_ack
        no_ack = no_ack or is_query(text)                    # APRS-kyselyssä ei ole viestinumeroa
        frm = (src or self.cfg.get("login") or "").upper()
        entry = {"time": time.time(), "dir": "out", "to": to.upper(), "from": frm, "text": text, "source": source,
                 "msgid": "" if no_ack else self.next_id(), "no_ack": no_ack, "tries": 0, "status": "jonossa",
                 "route": self.hub.pick_route(to.upper(), route)}
        self.hub.add_log(entry)
        bases = self.hub.watch_bases()
        if frm.split("-")[0] in bases or entry["to"].split("-")[0] in bases:
            self.hub.aprs_msgs.appendleft(entry)
        self.hub.enqueue(entry)
        return entry


# --------------------------------------------------------------------------
# Syötteet
# --------------------------------------------------------------------------
def _tag(el) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def parse_feed(data: bytes, content_type: str = "") -> tuple[str, list[dict]]:
    """Palauttaa (syötteen otsikko, [{'id','title','link'}]) uusin ensin."""
    text = data.lstrip()
    if text[:1] in (b"{", b"[") or "json" in content_type:
        j = json.loads(data)
        items = [{"id": str(i.get("id") or i.get("url") or i.get("title")),
                  "title": i.get("title") or i.get("summary") or "",
                  "link": i.get("url") or ""} for i in j.get("items", [])]
        return j.get("title", ""), items
    root = ET.fromstring(data)
    items: list[dict] = []
    title = ""
    for el in root.iter():
        t = _tag(el)
        if t in ("item", "entry"):
            d = {"id": "", "title": "", "link": ""}
            for c in el:
                ct = _tag(c)
                if ct == "title":
                    d["title"] = "".join(c.itertext())
                elif ct in ("guid", "id"):
                    d["id"] = (c.text or "").strip()
                elif ct == "link":
                    d["link"] = c.get("href") or (c.text or "").strip()
            d["id"] = d["id"] or d["link"] or d["title"]
            items.append(d)
        elif t == "title" and not title:
            title = "".join(el.itertext()).strip()
    return title, items


class FeedWatcher:
    def __init__(self, hub: "MessagingHub"):
        self.hub = hub
        self.state_path = hub.state_dir / "feeds_state.json"
        self.seen: dict[str, list[str]] = {}
        self.status: dict[str, dict] = {}
        self.wake = asyncio.Event()
        if self.state_path.exists():
            try:
                self.seen = json.loads(self.state_path.read_text("utf-8"))
            except Exception:  # noqa: BLE001
                self.seen = {}

    def save(self):
        self.state_path.write_text(json.dumps(self.seen), encoding="utf-8")

    async def run(self):
        while True:
            try:
                await self.check_all()
            except Exception as e:  # noqa: BLE001
                log.warning("Syötteiden tarkistus: %s", e)
            interval = max(60, int(self.hub.cfg.get("feed_interval") or 600))
            try:
                await asyncio.wait_for(self.wake.wait(), interval)
            except asyncio.TimeoutError:
                pass
            self.wake.clear()

    async def fetch(self, url: str) -> tuple[str, list[dict]]:
        async with http_session() as s:
            async with s.get(url) as r:
                r.raise_for_status()
                return parse_feed(await r.read(), r.headers.get("Content-Type", ""))

    async def check_all(self):
        feeds = [f for f in self.hub.cfg.get("feeds", []) if f.get("url")]
        for f in feeds:
            url = f["url"]
            st = self.status.setdefault(url, {})
            try:
                title, items = await self.fetch(url)
            except Exception as e:  # noqa: BLE001
                st.update(error=friendly_error(e), checked=time.time())
                self.hub.touch()
                continue
            st.update(error=None, checked=time.time(), title=title, count=len(items),
                      latest=items[0]["title"] if items else "")
            first_time = url not in self.seen
            seen = set(self.seen.get(url, []))
            new = [i for i in items if i["id"] not in seen]
            if first_time:
                # Ensimmäisellä kerralla vain merkitään nykyiset nähdyiksi – ei viestitulvaa.
                new = []
            if f.get("enabled", True) and new:
                for item in reversed(new[: int(self.hub.cfg.get("max_per_check") or 3)]):
                    self.hub.announce(f.get("name") or title, item["title"], source=url)
                st["last_new"] = time.time()
            self.seen[url] = [i["id"] for i in items][:200] + [s for s in self.seen.get(url, []) if s not in
                                                                 {i["id"] for i in items}][:100]
            self.hub.touch()
        self.save()


# --------------------------------------------------------------------------
class MessagingHub:
    def __init__(self, cfg: dict, state_dir: Path, touch):
        self.cfg = cfg
        self.state_dir = state_dir
        self.touch = touch
        self.config_version = 0
        self.log: deque[dict] = deque(maxlen=200)
        self.command_handler = None
        self.quiet_fn = None                 # hiljaiset tunnit (quiet.QuietHours.active), asetetaan sovelluksessa
        self.cmd_route = "is"
        self.aprs_msgs: deque[dict] = deque(maxlen=300)
        self.other_msgs: deque[dict] = deque(maxlen=200)   # kuultu liikenne muille (ei omille kutsuille)
        self.aprs = AprsClient(self)
        self.feeds = FeedWatcher(self)
        self.rf = None                       # AprsRx (radioyhteydet), asetetaan sovelluksessa
        self.trip = None                     # TripWatch (Matkavahti), asetetaan sovelluksessa
        self.heardme = None                  # HeardMe (Kuulunko minä?), asetetaan sovelluksessa
        self.act = None                      # Activations (aktivoijat APRS-kartalle), asetetaan sovelluksessa
        self.station = None                  # Station (iGate APRS-IS → radio), asetetaan sovelluksessa
        self.rf_queue: asyncio.Queue = asyncio.Queue()
        self.rf_sent: deque[float] = deque()
        self.acked: dict[tuple[str, str], float] = {}   # (viestin lähettäjä, msgid) → kuitattu (aika)
        from .bulletins import Bulletins
        self.bln = Bulletins(self, state_dir)            # tiedotteet (BLN) ja ryhmät (ANSRVR)
        self.waiting = Waiting(self, state_dir / "waiting.json" if state_dir else None)      # viestit, jotka lähtevät, kun asema kuuluu
        self.queries = Queries(self)                     # vastaukset APRS-kyselyihin (?APRSD …)

    # ---------------- reitti: APRS-IS vai radio ----------------
    def rf_ready(self) -> bool:
        return bool(self.cfg.get("rf_tx")) and self.rf is not None and self.rf.can_transmit()

    def enqueue(self, entry: dict):
        """Viesti lähtöjonoon reitin mukaan. Radio + APRS-IS: APRS-IS hoitaa tilan ja uudelleenlähetykset,
        radioon lähtee samalla kopio (sama viestinumero; IS-palvelimet hylkäävät iGaten välittämän kaksoiskappaleen)."""
        r = entry.get("route")
        if r == "rf":
            self.rf_queue.put_nowait(("msg", entry))
            return
        self.aprs.queue.put_nowait(("msg", entry))
        if r == "both":
            self.rf_queue.put_nowait(("copy", entry))

    def pick_route(self, to: str, route: str | None = None) -> str:
        r = route if route in ROUTES else self.cfg.get("route", "auto")
        if not self.cfg.get("rf_tx"):
            return "is"
        if r == "both":
            # kumpi tahansa reitti puuttuu → lähetetään sitä, joka toimii
            if not self.rf_ready():
                return "is"
            return "both" if self.aprs.connected else "rf"
        if r in ("is", "rf"):
            return r
        mins = int(self.cfg.get("rf_heard_min") or 30)
        if not self.rf_ready():
            return "is"
        # radiolla, jos vastaanottaja kuuluu radiolla – tai APRS-IS on poikki (Graywolfin iGate vie viestin sinne)
        return "rf" if self.rf.heard_recently(to, mins * 60) or not self.aprs.connected else "is"

    def rf_path(self) -> list[str]:
        return [p for p in str(self.cfg.get("rf_path") or "").replace(" ", "").upper().split(",") if p]

    async def _rf_sender(self):
        while True:
            item = await self.rf_queue.get()
            # kanavan säästö: tauko lähetysten välillä ja yläraja kymmenelle minuutille
            while True:
                now = time.time()
                while self.rf_sent and now - self.rf_sent[0] > 600:
                    self.rf_sent.popleft()
                wait = 0.0
                if self.rf_sent:
                    wait = max(wait, RF_MIN_GAP - (now - self.rf_sent[-1]))
                if len(self.rf_sent) >= RF_MAX_PER_10MIN:
                    wait = max(wait, 600 - (now - self.rf_sent[0]) + 0.1)
                if wait <= 0:
                    break
                await asyncio.sleep(wait)
            if item[0] == "bln":                    # tiedote (ei viestinumeroa, ei kuittausta)
                _, frm, info = item
                if not self.rf_ready():
                    continue
            elif item[0] == "ack":
                _, frm, to, mid = item
                if not self.rf_ready():
                    continue
                info = f":{to:<9}:ack{mid}"
            elif item[0] == "copy":                 # radio + APRS-IS: kopio radioon, tila hoidetaan IS-puolella
                entry = item[1]
                if entry["status"] in ("kuitattu", "hylätty", "ei kuittausta") or not self.rf_ready():
                    continue
                frm = entry.get("from") or (self.cfg.get("login") or "").upper()
                info = f":{entry['to']:<9}:{entry['text']}" + (f"{{{entry['msgid']}" if entry.get("msgid") else "")
            else:
                entry = item[1]
                if entry["status"] not in ("jonossa", "uudelleen"):
                    continue
                if not self.rf_ready():
                    entry["status"] = "virhe: ei radioyhteyttä"
                    self.aprs.pending.pop(entry.get("msgid"), None)
                    self.touch()
                    continue
                frm = entry.get("from") or (self.cfg.get("login") or "").upper()
                entry["tries"] += 1
                entry["sent_time"] = time.time()
                if entry.get("no_ack"):
                    entry["status"] = "lähetetty (ei kuittausta)"
                    info = f":{entry['to']:<9}:{entry['text']}"
                else:
                    entry["status"] = "lähetetty"
                    self.aprs.pending[entry["msgid"]] = entry
                    info = f":{entry['to']:<9}:{entry['text']}{{{entry['msgid']}"
                    asyncio.get_running_loop().call_later(RF_RETRY_INTERVAL, self.aprs._retry, entry)
                self.touch()
            try:
                to = item[2] if item[0] == "ack" else item[1]["to"] if item[0] in ("msg", "copy") else None
                self.rf.transmit(frm, TOCALL, self.rf_path(), info.encode("utf-8"), **({"to": to} if to and hasattr(self.rf, "routes") else {}))
                self.rf_sent.append(time.time())
                if item[0] == "copy" and self.heardme is not None:       # sama viesti lähti myös suoraan verkkoon
                    self.heardme.on_net(frm, TOCALL, info)
                log.info("APRS RF > %s>%s,%s:%s", frm, TOCALL, ",".join(self.rf_path()), info)
            except Exception as e:  # noqa: BLE001
                log.warning("APRS RF -lähetys: %s", e)
                if item[0] == "msg":
                    item[1]["status"] = "virhe: ei radioyhteyttä"
                    self.aprs.pending.pop(item[1].get("msgid"), None)
                    self.touch()

    # ---------------- saapuneet viestit (APRS-IS ja radio) ----------------
    def _own_echo(self, src: str, dst: str, text: str, msgid: str) -> bool:
        """Oma lähetys palasi: digipiitterin toistama paketti radiolta tai iGaten välittämänä APRS-IS:stä."""
        now = time.time()
        for e in self.aprs_msgs:
            if now - e["time"] > 1800:
                break
            if e.get("dir") == "out" and e["from"] == src and e["to"] == dst and \
                    ((msgid and e.get("msgid") == msgid) or (not msgid and e["text"] == text)):
                return True
        return False

    def _send_ack(self, frm: str, to: str, mid: str, route: str):
        now = time.time()
        for k in [k for k, t in self.acked.items() if now - t > 600]:
            self.acked.pop(k, None)
        if now - self.acked.get((to, mid), 0) < ACK_HOLD:
            return                       # sama viesti tuli myös toista reittiä – kuitattu jo
        if route == "rf":
            if not self.rf_ready():
                return                   # ei radiolähetystä: kuitataan, kun sama viesti tulee iGaten kautta APRS-IS:stä
            self.rf_queue.put_nowait(("ack", frm, to, mid))
        else:
            self.aprs.queue.put_nowait(("raw", f"{frm}>{TOCALL},TCPIP*::{to:<9}:ack{mid}"))
        self.acked[(to, mid)] = now

    def handle_message(self, src: str, addressee: str, body: str, route: str, path: str = ""):
        """path = lähettäjä>kohde,polku sellaisena kuin paketti tuli (?APRST-kyselyn vastaukseen)."""
        if addressee.startswith("BLN") and self.bln.receive(src, addressee, body, route):
            return                       # tiedote: taululle, ei kuitata
        login = (self.cfg.get("login") or "").upper()
        bases = self.watch_bases()
        if src.split("-")[0] not in bases and addressee.split("-")[0] not in bases:
            self._add_other(src, addressee, body, route)
            return
        am = re.match(r"^(ack|rej)([A-Za-z0-9}]{1,5})", body)
        if am:
            mid = am.group(2).split("}")[0]
            if (addressee, mid) in self.acked and src == login:
                return                   # oma kuittaus palasi
            entry = self.aprs.pending.get(mid)
            if entry and entry.get("from", login).upper() == addressee and entry["to"].upper() == src:
                self.aprs.pending.pop(mid, None)
                entry["status"] = "kuitattu" if am.group(1) == "ack" else "hylätty"
                entry["ack_time"] = time.time()
                entry["ack_route"] = route
            self.mark_ack(sender=addressee, recipient=src, msgid=mid, ok=am.group(1) == "ack")
            self.touch()
            return
        txt, _, mid = body.partition("{")
        mid = mid.split("}")[0] if mid else ""
        if self._own_echo(src, addressee, txt, mid):
            return
        if txt.startswith("?") and self.queries.handle(src, addressee, txt, mid, route, path):
            if mid:
                self._send_ack(addressee, src, mid, route)
            return
        if mid and login and addressee == login:
            self._send_ack(login, src, mid, route)
        if not self.add_aprs(src, addressee, txt, mid, route):
            return          # uudelleenlähetys tai sama viesti toista reittiä, jo käsitelty
        if login and addressee.split("-")[0] == login.split("-")[0]:
            g = self.bln.group_message(src, txt)
            if g:
                self.aprs_msgs[0]["group"] = g          # ANSRVR-ryhmän viesti
        if login and addressee.split("-")[0] == login.split("-")[0]:
            self.add_log({"time": time.time(), "dir": "in", "to": addressee, "from": src,
                          "text": txt, "status": "vastaanotettu", "route": route})
        if login and addressee == login and self.command_handler:
            self.cmd_route = route          # komento voi lähettää välikuittauksen samaa reittiä (WL HAE)
            try:
                reply = self.command_handler(src, txt)
            except Exception as e:  # noqa: BLE001
                log.warning("Komennon käsittely: %s", e)
                reply = None
            if reply:
                known = getattr(getattr(self.command_handler, "__self__", None), "last_known", True)
                if known and self.aprs_msgs and self.aprs_msgs[0].get("dir") == "in" and self.aprs_msgs[0]["from"] == src:
                    self.aprs_msgs[0]["cmd"] = True     # tunnettu botin komento: ei lasketa uudeksi viestiksi
                if inspect.isawaitable(reply):          # esim. WX: vastaus haetaan verkosta
                    asyncio.get_running_loop().create_task(self._reply_later(src, reply, route))
                else:
                    self._send_reply(src, reply, route)

    async def _reply_later(self, src: str, coro, route: str):
        try:
            reply = await coro
        except Exception as e:  # noqa: BLE001
            log.warning("Komennon käsittely: %s", e)
            return
        if reply:
            self._send_reply(src, reply, route)

    def _send_reply(self, src: str, reply: str, route: str):
        text = clean_text(reply, bool(self.cfg.get("ascii")))
        # vastaus samaa reittiä kuin komento tuli (radiosta → radioon, jos lähetys sallittu)
        r = "rf" if route == "rf" and self.rf_ready() else "is"
        for part in split_message(text, max(2, int(self.cfg.get("max_parts") or 2))):
            self.aprs.send(src.upper(), part, source="komento", route=r)

    def add_log(self, entry: dict):
        self.log.appendleft(entry)
        self.touch()

    def watch_bases(self) -> set[str]:
        bases = {c.upper().split("-")[0] for c in self.cfg.get("aprs_watch") or [] if c}
        if self.cfg.get("login"):
            bases.add(self.cfg["login"].upper().split("-")[0])
        return bases

    def add_aprs(self, src: str, dst: str, text: str, msgid: str, route: str = "is") -> bool:
        """Lisää vastaanotettu viesti näkymään. False = uudelleenlähetys (jo nähty)."""
        now = time.time()
        for e in self.aprs_msgs:
            if now - e["time"] > 1800:
                break
            if e.get("dir") == "in" and e["from"] == src and e["to"] == dst and \
                    ((msgid and e.get("msgid") == msgid) or (not msgid and e["text"] == text)):
                if route not in e.get("route", "").split("+"):
                    e["route"] = "+".join(sorted(set((e.get("route") or route).split("+")) | {route}, reverse=True))
                else:
                    e["copies"] = e.get("copies", 1) + 1
                self.touch()
                return False
        self.aprs_msgs.appendleft({"time": now, "dir": "in", "from": src, "to": dst, "text": text, "route": route,
                                   "msgid": msgid, "status": "vastaanotettu" if msgid else "ei kuittauspyyntöä"})
        self.touch()
        return True

    def _add_other(self, src: str, dst: str, body: str, route: str):
        """Muille osoitettu viesti, tiedote tai kuittaus (näytetään valinnalla Näytä kaikki kuultu liikenne).
        Ei kuitata, ei hälytetä eikä lasketa lukemattomiin. Telemetrian määrittelyt (PARM./UNIT./EQNS./BITS.) ohitetaan."""
        if not src or not dst or body.startswith(("PARM.", "UNIT.", "EQNS.", "BITS.")):
            return
        now = time.time()
        am = re.match(r"^(ack|rej)([A-Za-z0-9}]{1,5})", body)
        if am:
            mid = am.group(2).split("}")[0]
            for e in self.other_msgs:
                if now - e["time"] > 1800:
                    break
                if e.get("msgid") == mid and e["from"] == dst and e["to"] == src:
                    e["status"] = "kuitattu" if am.group(1) == "ack" else "hylätty"
                    self.touch()
                    break
            return
        txt, _, mid = body.partition("{")
        mid = mid.split("}")[0] if mid else ""
        for e in self.other_msgs:
            if now - e["time"] > 1800:
                break
            if e["from"] == src and e["to"] == dst and ((mid and e.get("msgid") == mid) or (not mid and e["text"] == txt)):
                if route not in e.get("route", "").split("+"):
                    e["route"] = "+".join(sorted(set(e["route"].split("+")) | {route}, reverse=True))
                else:
                    e["copies"] = e.get("copies", 1) + 1
                self.touch()
                return
        bln = bool(re.match(r"^(BLN|NWS|SKY|CWA|BOM)", dst))
        if dst.startswith("BLN") and self.cfg.get("bln", True):
            return                       # tiedotteet kuuluvat tiedotetaululle (suodatus siellä), eivät viestilistaan
        self.other_msgs.appendleft({"time": now, "dir": "other", "from": src, "to": dst, "text": txt, "route": route,
                                    "msgid": mid, "status": "tiedote" if bln else "kuultu"})
        self.touch()

    def mark_ack(self, sender: str, recipient: str, msgid: str, ok: bool):
        for e in self.aprs_msgs:
            if e.get("msgid") == msgid and e["from"] == sender and e["to"] == recipient:
                if e.get("dir") == "in":
                    e["status"] = "kuitattu" if ok else "hylätty"
                e["acked"] = ok
                break

    passcode_secret: str = ""          # oma passcode salasanavarastosta (ei asetustiedostossa)

    def reconfigure(self, cfg: dict):
        self.cfg = cfg
        self.config_version += 1
        self.feeds.wake.set()

    def announce(self, prefix: str, title: str, source: str = "", urgent: bool = False, to: str | None = None):
        text = clean_text(f"{prefix}: {title}" if prefix else title, bool(self.cfg.get("ascii")))
        recips = [to] if to else self.cfg.get("recipients") or []
        if self.quiet_fn is not None and not urgent and source != "testi" and self.quiet_fn():
            self.add_log({"time": time.time(), "dir": "out", "to": ", ".join(recips) or "-", "text": text,
                          "source": source, "status": "hiljaiset tunnit"})
            return
        if not recips:
            self.add_log({"time": time.time(), "dir": "out", "to": "-", "text": text, "source": source,
                          "status": "ei vastaanottajia"})
            return
        if not self.cfg.get("enabled"):
            self.add_log({"time": time.time(), "dir": "out", "to": ", ".join(recips), "text": text,
                          "source": source, "status": "lähetys pois päältä"})
            return
        for part in split_message(text, int(self.cfg.get("max_parts") or 2)):
            for r in recips:
                self.aprs.send(r, part, source)

    def status(self) -> dict:
        a = self.aprs
        return {
            "aprs": {"connected": a.connected, "verified": a.verified, "server": a.server_name,
                     "error": a.error, "enabled": bool(self.cfg.get("enabled")),
                     "passcode_auto": aprs_passcode(self.cfg["login"]) if self.cfg.get("login") else None},
            "feeds": self.feeds.status,
            "log": list(self.log)[:100],
            "rf": {"enabled": bool(self.cfg.get("rf_tx")), "ready": self.rf_ready(),
                   "connected": bool(self.rf and self.rf.can_transmit())},
            "aprs_msgs": [{k: e.get(k) for k in ("time", "dir", "from", "to", "text", "msgid", "status", "tries", "copies", "route", "cmd", "group")}
                          for e in list(self.aprs_msgs)[:150]],
            "other_msgs": [{k: e.get(k) for k in ("time", "dir", "from", "to", "text", "msgid", "status", "copies", "route")}
                           for e in list(self.other_msgs)[:150]],
            "watch_bases": sorted(self.watch_bases()),
            "bln": self.bln.snapshot(),
            "waiting": self.waiting.snapshot(),
        }

    async def _bln_loop(self):
        """Omat tiedotteet toistoaikataulun mukaan ja ANSRVR-jäsenyyksien jatko."""
        while True:
            await asyncio.sleep(15)
            try:
                self.waiting.tick()
                self.bln_tick()
            except Exception:  # noqa: BLE001
                log.exception("Tiedotteet")

    def bln_tick(self, now: float | None = None) -> int:
        now = now or time.time()
        login = (self.cfg.get("login") or "").upper()
        sent = 0
        if login:
            for b in self.bln.due(now):
                info = f":{b['addr']:<9}:{b['text']}"
                ok = False
                if b["route"] in ("rf", "both") and self.rf_ready():
                    self.rf_queue.put_nowait(("bln", login, info))
                    ok = True
                if b["route"] in ("is", "both") and self.aprs.connected and self.aprs.verified is not False:
                    self.aprs.queue.put_nowait(("raw", f"{login}>{TOCALL},TCPIP*:{info}"))
                    ok = True
                if ok:
                    self.bln.mark_sent(b, now)
                    sent += 1
        if self.aprs.connected:
            self.bln.keepalive(now)
        return sent

    async def run(self):
        await asyncio.gather(self.aprs.run(), self.feeds.run(), self._rf_sender(), self._bln_loop())


def validate_passcode(value) -> str:
    p = str(value or "").strip()
    if p and not p.lstrip("-").isdigit():
        raise ValueError(tr("Passcoden pitää olla numero"))
    return p


def normalize_messaging(new: dict, old: dict) -> dict:
    """Muut viestiasetukset; passcode käsitellään erikseen (salasanavarasto, ks. app.Monitor)."""
    out = dict(old)
    if "enabled" in new:
        out["enabled"] = bool(new["enabled"])
    if "login" in new:
        out["login"] = validate_call(new["login"]) if str(new["login"]).strip() else ""
    if "server" in new:
        out["server"] = str(new["server"]).strip() or "rotate.aprs2.net"
    if "port" in new:
        out["port"] = int(new["port"] or 14580)
    if "recipients" in new:
        r = new["recipients"]
        if isinstance(r, str):
            r = r.replace(",", " ").split()
        out["recipients"] = [validate_call(x) for x in r if str(x).strip()]
    if "aprs_watch" in new:
        r = new["aprs_watch"]
        r = r.replace(",", " ").split() if isinstance(r, str) else r
        out["aprs_watch"] = list(dict.fromkeys(validate_call(x).split("-")[0] for x in r if str(x).strip()))
    if "commands_allow" in new:
        r = new["commands_allow"]
        if isinstance(r, str):
            r = r.replace(",", " ").split()
        out["commands_allow"] = [validate_call(x) for x in r if str(x).strip()]
    if "route" in new:
        if new["route"] not in ROUTES:
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["route"]))
        out["route"] = new["route"]
    if "rf_path" in new:
        path = [p for p in str(new["rf_path"] or "").replace(" ", "").upper().split(",") if p]
        if len(path) > 8:
            raise ValueError(tr("Polussa voi olla enintään 8 osaa"))
        for p in path:
            if not re.match(r"^[A-Z0-9]{1,6}(-([0-9]|1[0-5]))?$", p) or p in ("TCPIP", "TCPXX"):
                raise ValueError(tr("Virheellinen polku: {x}", x=p))
        out["rf_path"] = ",".join(path)
    if "rf_heard_min" in new:
        out["rf_heard_min"] = min(1440, max(5, int(float(new["rf_heard_min"] or 30))))
    for k in ("ascii", "no_ack", "queries", "commands_enabled", "commands_all", "rf_tx", "notify_msgs"):
        if k in new:
            out[k] = bool(new[k])
    for k, lo, hi in (("max_parts", 1, 5), ("max_per_check", 1, 20), ("feed_interval", 60, 86400)):
        if k in new:
            out[k] = min(hi, max(lo, int(float(new[k] or lo))))
    if "feeds" in new:
        feeds = []
        for f in new["feeds"]:
            url = str(f.get("url", "")).strip()
            if not url:
                continue
            if not url.startswith(("http://", "https://")):
                raise ValueError(tr("Syötteen osoitteen pitää alkaa http:// tai https:// ({url})", url=url))
            cmd = re.sub(r"[^A-Z0-9ÄÖÅ]", "", str(f.get("cmd", "")).upper())[:10]
            feeds.append({"name": str(f.get("name", "")).strip()[:20], "url": url,
                          "enabled": bool(f.get("enabled", True)), "cmd": cmd})
        out["feeds"] = feeds
    from .bulletins import normalize_bln
    out = normalize_bln(new, out)
    if out.get("enabled") and not out.get("login"):
        raise ValueError(tr("Anna oma kutsu (APRS-IS-tunnus) ennen kuin otat lähetyksen käyttöön"))
    return out
