"""DX-klusteri (0.53): yhteys yhteen klusterisolmuun (telnet), rivien jäsennys, lähetelajin päättely ja oman spotin lähetys.

Kirjautuminen omalla kutsulla. Ohjelma vain lukee; spotti lähtee ainoastaan käyttäjän painikkeesta (HfSpots.send_spot).
Rivimuodot: "DX de OH2XX:  14205.0  K1ABC  kommentti  1534Z" ja sh/dx-listan
"14205.0  K1ABC  26-Dec-2026 1534Z  kommentti  <OH2XX>" (DXSpider, CC Cluster, AR-Cluster).
"""
from __future__ import annotations

import asyncio
import calendar
import logging
import re
import time

from .i18n import tr

log = logging.getLogger("bmmonitor.dxcluster")

# Yleisesti käytettyjä solmuja (ng3k.com/Misc/cluster.html, 23.11.2026). Käyttäjä voi antaa myös oman.
NODES = (
    ("g6nhu", "G6NHU-2 (GB)", "dxspider.co.uk", 7300, "eu"),
    ("g1fef", "G1FEF-2 (GB)", "dxc.hamserve.uk", 7300, "eu"),
    ("da0bcc", "DA0BCC-7 (DE)", "dx.da0bcc.de", 7300, "eu"),
    ("ea4ure", "EA4URE-2 (ES)", "ea4ure.com", 7300, "eu"),
    ("lz7a", "LZ7A (BG)", "cluster.lz7aa.com", 7300, "eu"),
    ("w3lpl", "W3LPL (US, MD)", "w3lpl.net", 7373, "na"),
    ("k1ttt", "K1TTT (US, MA)", "k1ttt.net", 7373, "na"),
    ("nc7j", "NC7J (US, UT)", "dxc.nc7j.com", 7373, "na"),
    ("ve7cc", "VE7CC-1 (CA, BC)", "ve7cc.net", 23, "na"),
    ("9m2pju", "9M2PJU-1 (MY)", "9m2pju.hamradio.my", 7300, "as"),
    ("zl2arn", "ZL2ARN-10 (NZ)", "zl2arn.ddns.net", 7300, "oc"),
)
NODE = {n[0]: n for n in NODES}
LOGIN_WAIT = 30
IDLE_MAX = 900              # näin pitkä hiljaisuus = yhteys katkennut (maailmalla spotteja tulee koko ajan)
RETRY_MIN, RETRY_MAX = 30, 900


def default_node(home) -> str:
    """Lähin alue kotisijainnista: Eurooppa ja Afrikka, Amerikka, Aasia tai Oseania."""
    if not home:
        return "g6nhu"
    lat, lon = home
    return "w3lpl" if lon < -30 else "zl2arn" if lon > 110 and lat < -10 else "9m2pju" if lon > 65 else "g6nhu"


# ---------------------------------------------------------------- rivit
# välit on tiivistetty yhteen ennen jäsennystä (parse_spot)
_RT = re.compile(r"DX de ([A-Z0-9/]{3,14})(-\d{1,2})?(-#)?(?: ?: ?| )(\d{4,8}(?:\.\d{1,3})?) ([A-Z0-9/]{3,14}) (.*)", re.I)
_RT_END = re.compile(r"(?:^| )(\d{4})Z(?: ([A-R]{2}\d{2}))?", re.I)
_SH = re.compile(r"(\d{4,8}\.\d{1,3}) ([A-Z0-9/]{3,14}) (\d{1,2})-([A-Z]{3})-(\d{4}) (\d{4})Z ?([^<]*)<([A-Z0-9/]{3,14})(-\d{1,2})?(-#)?>", re.I)
_MON = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def ham_like(call: str) -> bool:
    return bool(re.search(r"[A-Z]", call) and re.search(r"\d", call)) and 3 <= len(call) <= 14


def parse_spot(line: str, now: float | None = None) -> dict | None:
    """Klusteririvi → {by, skimmer, khz, call, cmt, t, grid, old} tai None (muu teksti)."""
    now = now or time.time()
    s = " ".join(_CTRL.sub("", (line or "")[:240]).split())
    m = _RT.match(s)
    if m:
        end = _RT_END.search(m.group(6))
        if not end:
            return None
        t0 = time.gmtime(now)
        hh, mm = int(end.group(1)[:2]), int(end.group(1)[2:])
        if hh > 23 or mm > 59:
            return None
        t = calendar.timegm((t0.tm_year, t0.tm_mon, t0.tm_mday, hh, mm, 0, 0, 0, 0))
        if t > now + 600:                      # puolenyön yli: eilinen
            t -= 86400
        by, skim, khz, call, cmt, grid, old = m.group(1), m.group(3), m.group(4), m.group(5), m.group(6)[:end.start()], end.group(2), False
    else:
        m = _SH.match(s)
        if not m or m.group(4).upper() not in _MON:
            return None
        try:
            t = calendar.timegm((int(m.group(5)), _MON[m.group(4).upper()], int(m.group(3)), int(m.group(6)[:2]), int(m.group(6)[2:]), 0, 0, 0, 0))
        except (ValueError, OverflowError):
            return None
        khz, call, cmt, by, skim, grid, old = m.group(1), m.group(2), m.group(7), m.group(8), m.group(10), None, True
    call = call.upper()
    if not ham_like(call) or not ham_like(by.upper()):
        return None
    return {"by": by.upper(), "skimmer": bool(skim), "khz": float(khz), "call": call, "cmt": cmt.strip()[:60],
            "t": min(t, now), "grid": (grid or "").upper(), "old": old}


# ---------------------------------------------------------------- lähetelaji
# Vakiintuneet FT8- ja FT4-taajuudet (radion näyttö, kHz) ja bandien osat: (yläraja kHz, laji). IARU:n alueen 1 jaon mukaan;
# käytetään vain, jos spotin kommentti ei kerro lajia.
FT8_KHZ = (1840, 3573, 5357, 7074, 10136, 14074, 18100, 21074, 24915, 28074, 50313)
FT4_KHZ = (3575, 7047.5, 10140, 14080, 18104, 21140, 24919, 28180, 50318)
_PLAN = ((1838, "CW"), (1843, "DG"), (2000, "PH"), (3570, "CW"), (3600, "DG"), (4000, "PH"), (5354, "CW"), (5450, "PH"), (7040, "CW"), (7060, "DG"),
         (7300, "PH"), (10130, "CW"), (10150, "DG"), (14070, "CW"), (14101, "DG"), (14350, "PH"), (18095, "CW"), (18111, "DG"), (18168, "PH"),
         (21070, "CW"), (21151, "DG"), (21450, "PH"), (24915, "CW"), (24931, "DG"), (24990, "PH"), (28070, "CW"), (28190, "DG"), (28225, "CW"),
         (29700, "PH"), (50100, "CW"), (50300, "PH"), (50400, "DG"), (54000, "PH"))
_WORDS = ((re.compile(r"\b(FT8|FT4|FT2|JS8|JT65|JT9|Q65|MSK144|RTTY|PSK\d*|BPSK\d*|OLIVIA|MFSK\d*|SSTV|WSPR|VARA|VARAC|HELL|THOR|FST4)\b", re.I), "DG"),
          (re.compile(r"\b(FREEDV|RADE)\b", re.I), "PH"), (re.compile(r"\bCW\b", re.I), "CW"), (re.compile(r"\b(SSB|USB|LSB|PHONE)\b", re.I), "PH"),
          (re.compile(r"\b(DIGI|DATA)\b", re.I), "DG"))


def mode_of(khz: float, text: str = "") -> tuple[str, str]:
    """Spotin lähetelaji kommentista tai taajuudesta → (laji näytettäväksi, luokka PH / CW / DG)."""
    for rx, cls in _WORDS:
        m = rx.search(text or "")
        if m:
            w = m.group(1).upper() if m.groups() else "CW"
            return {"USB": "SSB", "LSB": "SSB", "PHONE": "SSB", "DIGI": "DATA", "RADE": "FREEDV"}.get(w, w), cls
    if khz >= 29510 and khz < 29700:
        return "FM", "PH"
    for lst, name, w in ((FT4_KHZ, "FT4", 2.99), (FT8_KHZ, "FT8", 2.99)):
        if any(f <= khz <= f + w for f in lst):
            return name, "DG"
    cls = next((c for top, c in _PLAN if khz < top), "PH")
    return {"CW": "CW", "PH": "SSB", "DG": "DATA"}[cls], cls


_UP = re.compile(r"\b(?:(UP|U|DOWN|DWN|DN) ?(\d{1,2}(?:[.,]\d)?)(?![\d.])|(\d{1,2}(?:[.,]\d)?) ?(?:KHZ )?(UP|DOWN|DWN|DN)\b)", re.I)
_QSX = re.compile(r"\bQSX ?:? ?(\d{1,5}(?:[.,]\d{1,3})?)", re.I)


def split_khz(khz: float, text: str, cls: str = "PH") -> float | None:
    """Kommentin split (UP 5, 5 UP, DN 2, QSX 14205, QSX 205) → oma lähetystaajuus kHz tai None."""
    t = " ".join((text or "").split())
    m = _QSX.search(t)
    if m:
        v = float(m.group(1).replace(",", "."))
        v = v * 1000 if v < 60 and "." in m.group(1).replace(",", ".") else v
        if 100 <= v < 1000 and "." not in m.group(1):
            v += int(khz // 1000) * 1000
        return round(v, 2) if 0.2 < abs(v - khz) <= 60 else None
    m = _UP.search(t)
    if m:
        n, d = float((m.group(2) or m.group(3)).replace(",", ".")), (m.group(1) or m.group(4)).upper()
        return round(khz + (n if d.startswith("U") else -n), 2) if 0.3 <= n <= 30 else None
    if re.fullmatch(r"(?:CW |SSB |SPLIT )?UP|SPLIT", t, re.I):
        return khz + (1 if cls == "CW" else 5)
    return None


def dial_khz(khz: float, md: str, audio: bool = False) -> float:
    """Digispotti → radion näytön taajuus. audio = taajuus on signaalin oma (PSK Reporter, WSJT-X), ei radion näyttö."""
    for f in (*FT4_KHZ, *FT8_KHZ) if md == "FT4" else (*FT8_KHZ, *FT4_KHZ) if md == "FT8" else ():
        if f <= khz <= f + 3.2:
            return f
    return round(khz - 1.5, 1) if audio else khz


# ---------------------------------------------------------------- yhteys
def _strip_iac(b: bytes) -> bytes:
    """Telnetin neuvottelutavut (IAC …) pois."""
    out, i = bytearray(), 0
    while i < len(b):
        if b[i] != 0xFF:
            out.append(b[i])
            i += 1
        elif i + 1 < len(b) and b[i + 1] == 0xFA:              # alineuvottelu päättyy IAC SE:hen
            e = b.find(b"\xff\xf0", i)
            i = e + 2 if e >= 0 else len(b)
        else:
            i += 3 if i + 1 < len(b) and 0xFB <= b[i + 1] <= 0xFE else 2
    return bytes(out)


def _prompt(buf: bytes, words: tuple) -> bool:
    """Onko viimeisin ei-tyhjä rivi kehote, jossa on jokin sanoista."""
    last = buf.rstrip().rsplit(b"\n", 1)[-1].lower()
    return any(w in last for w in words)


class Refused(ConnectionError):
    """Solmu ei ota yhteyttä vastaan: uusi yritys vasta pitkän ajan päästä."""


class Cluster:
    """Yksi telnet-yhteys. on_line(str) saa jokaisen rivin; tila on state-sanakirjassa."""

    def __init__(self, on_line, touch=lambda: None):
        self.on_line, self.touch = on_line, touch
        self.state = {"ok": None, "error": None, "connected": False, "since": None, "last": None, "node": ""}
        self.writer = None
        self.wake = asyncio.Event()

    def drop(self):
        self.wake.set()

    async def once(self, host: str, port: int, call: str, node: str = ""):
        """Yhdistää ja lukee, kunnes yhteys katkeaa tai asetukset muuttuvat."""
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 20)
        try:
            buf = b""
            while not _prompt(buf, (b"login", b"call", b"user")):
                chunk = await asyncio.wait_for(reader.read(1024), LOGIN_WAIT)
                if not chunk:
                    raise ConnectionError(tr("Yhteys suljettu"))
                buf = (buf + _strip_iac(chunk))[-4000:]
            writer.write(call.encode("ascii", "ignore") + b"\r\n")
            await writer.drain()
            buf, asked, t0 = b"", False, time.monotonic()
            while not self.wake.is_set():
                if not asked and time.monotonic() - t0 > 3:       # solmun tervehdyksen jälkeen: viimeisimmät spotit, jotta lista ei ala tyhjästä
                    asked = True
                    writer.write(b"sh/dx/30\r\n")
                    await writer.drain()
                    self.writer = writer
                    self.state.update(ok=True, error=None, connected=True, since=time.time(), node=node or host)
                    self.touch()
                rd = asyncio.ensure_future(reader.read(4096))
                wk = asyncio.ensure_future(self.wake.wait())
                try:
                    done, _ = await asyncio.wait({rd, wk}, timeout=1.0 if not asked else IDLE_MAX, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    wk.cancel()
                    if not rd.done():
                        rd.cancel()
                if rd not in done:
                    if asked and not self.wake.is_set():
                        raise ConnectionError(tr("Yhteys suljettu"))
                    continue
                chunk = rd.result()
                if not chunk:
                    raise ConnectionError(tr("Yhteys suljettu"))
                buf += _strip_iac(chunk)
                *lines, buf = buf.split(b"\n")
                for ln in lines:
                    self._line(ln.decode("utf-8", "replace").strip("\r"))
                if buf[-40:].lower().rstrip().endswith((b"password", b"password:")):
                    raise Refused(tr("Solmu vaatii salasanan. Valitse toinen solmu."))
                buf = buf[-4000:]
        finally:
            self.writer = None
            self.state.update(connected=False)
            writer.close()

    def _line(self, s: str):
        self.state["last"] = time.time()
        low = s.lower()
        if "dx de" not in low and re.search(r"already connected|reconnected (?:as|from)|another (?:port|connection)", low):
            raise Refused(tr("Kutsullasi on jo yhteys tähän solmuun. Anna kirjautumiskutsulle numero, esim. {c}-2.", c=self.state.get("call") or "OH2ABC"))
        if re.search(r"(sorry|invalid|not a valid).{0,40}call", low):
            raise Refused(tr("Solmu ei hyväksynyt kutsua"))
        self.on_line(s)

    async def send(self, line: str):
        if not self.writer:
            raise ValueError(tr("DX-klusteriin ei ole yhteyttä"))
        self.writer.write(re.sub(r"[^\x20-\x7e]", "", line).encode() + b"\r\n")
        await self.writer.drain()
