"""APRS-kuuluvuusanalyysi: radioiden (Graywolf / Dire Wolf KISS TCP, KISS-TNC sarjaportissa, AGWPE,
simuloitu radio – ks. radios.py) vastaanottamat paketit.

Ohjelma kuuntelee radioita; radiolla lähetetään vain, jos käyttäjä on sallinut APRS-viestien lähetyksen
radiolla (messaging.rf_tx) – silloin viestit ja kuittaukset lähetetään radiolla, jolle lähetys on sallittu. Jokaisesta paketista tallennetaan, keneltä se
kuultiin radiotiellä (lähettäjä itse = suoraan, tai viimeinen digipiitteri, jonka H-bitti on asetettu),
koko polku ja lähettäjän sijainti, jos paketissa on sellainen. Näistä lasketaan lämpökartta,
digipiitterien osuudet, yleisimmät polut ja hälytys, kun tuttu digi tai iGate hiljenee.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import sqlite3
import time
from pathlib import Path

from .i18n import tr
from .rxwatch import hit
from .radios import (CONTROL_ONLY, FEND, FESC, TFEND, TFESC, LINKS, KissDecoder, default_radios, describe, kiss_frame, normalize_radios,  # noqa: F401
                     rts_shared)

log = logging.getLogger("bmmonitor.aprsrx")

DEFAULT_APRSRX = {
    "enabled": False,
    "host": "127.0.0.1",
    "port": 8001,              # Graywolfin / Dire Wolfin KISS TCP -oletusportti
    "alerts": True,            # hälytä, kun seurattu digi tai iGate hiljenee
    "silence_min": 60,         # kuinka pitkä hiljaisuus hälyttää
    "auto_digis": True,        # seuraa automaattisesti digejä, joiden kautta paketteja on kuultu
    "min_heard": 5,            # digin pitää olla välittänyt vähintään näin monta pakettia (7 vrk) ennen seurantaa
    "watch": [],               # lisäksi seurattavat kutsut (esim. iGatet, majakat)
    "sms": False,
    "follow": [],              # seurattavat asemat (aprsfollow.normalize_follow)
    "follow_sms": False,
    # "emergency": hätäpakettien hälytys (aprsfollow.DEFAULT_EMERGENCY)
    "is_km": 0,                # APRS-IS-asemat kartalle tältä säteeltä kotisijainnista (km); 0 = pois
    # "radios": radiolista (radios.normalize_radios); puuttuessa tehdään host/port-asetuksesta (ennen 0.16)
}
DEFAULT_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
DEFAULT_TILES_ATTR = "© OpenStreetMap contributors"
PERIODS = {"1h": 3600, "24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400}
KEEP_DAYS = 31
# Digipiitterien yleisnimet: jos vain tällainen on merkitty käytetyksi, välittäjän kutsu ei ole tiedossa.
ALIASES = re.compile(r"^(WIDE\d?|TRACE\d?|RELAY|ECHO|GATE|TEMP\d?|NCA|NOGATE|RFONLY|TCPIP|TCPXX|qA.|[A-Z]{2}\d?)$")
CALL_RE = re.compile(r"^[A-Z0-9]{1,6}(-\d{1,2})?$")


# --------------------------------------------------------------------------
# KISS ja AX.25
# --------------------------------------------------------------------------
# KISS-kehystys on radios-moduulissa (yhteinen kaikille radioyhteyksille)


AX25_CALL = re.compile(r"^[A-Z0-9]{1,6}(-([0-9]|1[0-5]))?$")


def _addr(b: bytes) -> tuple[str, bool, bool]:
    call = "".join(chr(c >> 1) for c in b[:6]).strip()
    ssid = (b[6] >> 1) & 0x0F
    return (f"{call}-{ssid}" if ssid else call), bool(b[6] & 0x80), bool(b[6] & 0x01)


CAR_IS_KM = 30            # autonäkymän APRS-IS-asemat tältä säteeltä auton ympäriltä


def encode_ax25(src: str, dest: str, path: list[str], info: bytes) -> bytes:
    """Rakentaa AX.25 UI -kehyksen. Polun alkio, jonka lopussa on *, merkitään käytetyksi."""
    for c in [src, dest, *[p.rstrip("*") for p in path]]:
        if not AX25_CALL.match(c):
            raise ValueError(tr("Kutsu ei kelpaa radiolähetykseen: {x}", x=c))
    def enc(call: str, last: bool, h: bool = False) -> bytes:
        c, _, s = call.partition("-")
        b = bytes((ord(ch) << 1) for ch in c.ljust(6)[:6])
        return b + bytes([0x60 | (int(s or 0) << 1) | (0x80 if h else 0) | (1 if last else 0)])
    out = enc(dest, False) + enc(src, not path)
    for i, p in enumerate(path):
        out += enc(p.rstrip("*"), i == len(path) - 1, p.endswith("*"))
    return out + b"\x03\xf0" + info


def parse_ax25(frame: bytes) -> dict | None:
    """AX.25 UI -kehys → {src, dest, path: [(kutsu, käytetty)], info}."""
    if len(frame) < 16:
        return None
    addrs, i = [], 0
    while i + 7 <= len(frame):
        addrs.append(_addr(frame[i:i + 7]))
        i += 7
        if addrs[-1][2]:                 # osoitekentän viimeinen
            break
        if len(addrs) > 10:
            return None
    if len(addrs) < 2 or i + 2 > len(frame) or frame[i] != 0x03 or frame[i + 1] != 0xF0:
        return None                      # vain UI-kehykset (APRS)
    return {"dest": addrs[0][0], "src": addrs[1][0], "path": [(a[0], a[1]) for a in addrs[2:]],
            "info": frame[i + 2:]}


SAT_DIGIS = ("RS0ISS", "NA1SS", "DP0ISS")     # avaruusaseman digin kutsuja: ei hiljaisuushälytystä ylilentojen välillä
DUP_S = 10                # sama paketti toiselta radiolta näin monen sekunnin sisällä = sama lähetys


def dup_key(frame: bytes):
    """Tunniste samalle paketille eri radioista. Tavut eivät kelpaa: Direwolfin kehyksessä osoitteiden C-bitit ja lopun CR ovat
    kuten ilmassa, tekstinä tulostavan radion (Yaesu, TNC-2) riveistä ne puuttuvat. Polku on mukana, joten eri digien toistot
    säilyvät omina paketteinaan."""
    p = parse_ax25(frame)
    if not p:
        return frame
    last = max((i for i, (_, h) in enumerate(p["path"]) if h), default=-1)
    line = re.split(rb"[\r\n]", p["info"], maxsplit=1)[0]
    return p["src"], p["dest"], tuple((c, i <= last) for i, (c, _) in enumerate(p["path"])), re.sub(rb"[^\x20-\x7e]", b"", line).rstrip()


def radio_cond(radio: str | None) -> tuple[str, list]:
    """SQL-ehto: vain tämän radion kuulemat paketit (packets.radios = ",id1,id2,")."""
    return (" AND instr(radios, ?) > 0", [f",{radio},"]) if radio else ("", [])


def heard_cond(mode: str, via: str | None, radio: str | None) -> tuple[str, list]:
    """Kartan suodatin packets-taululle: suoraan / digin kautta, yksi digi, yksi radio. Tyhjä = kaikki paketit."""
    cond, args = {"direct": " AND direct = 1", "digi": " AND direct = 0"}.get(mode, ""), []
    if via:
        cond += " AND via = ?"
        args.append(via)
    rc, ra = radio_cond(radio)
    return cond + rc, args + ra


def heard_via(src: str, path: list[tuple[str, bool]]) -> tuple[str, bool]:
    """Keneltä paketti kuultiin radiotiellä: (kutsu, suoraan). Viimeinen käytetyksi merkitty digi välitti sen.
    Jäljittävä digi lisää kutsunsa loppuun kuluttamansa yleisnimen eteen: "OH2RDK-7*,WIDE2*" (WIDE2-1 → WIDE2) –
    silloin välittäjä on OH2RDK-7, ei WIDE2. Pelkkä "WIDE2*" tai "WIDE1*" ilman kutsua edessä = digi ei lisännyt
    kutsuaan, välittäjä ei ole tiedossa."""
    used = [c for c, h in path if h]
    if not used:
        return src, True
    last = used[-1]
    if len(used) >= 2 and is_alias(last) and "-" not in last and not is_alias(used[-2]):
        return used[-2], False
    return last, False


def is_alias(call: str) -> bool:
    """WIDE2-1, RELAY, TCPIP … ovat polun yleisnimiä, eivät asemia."""
    return bool(ALIASES.match(call.split("-")[0]))


# APRS-IS:n tunnus on enintään 9 merkkiä SSID:n kanssa (aprs-is.net/Connecting): mukana ovat myös radiolle liian pitkät kutsut, kuten
# DMR-toistin OH2DMRH, ja pienellä kirjoitettu SSID (-i). Radiolla ne kulkevat iGaten välittämän paketin sisällä.
IS_CALL = r"(?![A-Za-z0-9-]{10})[A-Z0-9]{1,9}(?:-[0-9A-Za-z]{1,2})?"
IS_CALL_RE = re.compile(f"^{IS_CALL}$")


def valid_source(call: str) -> bool:
    """Kelpaako paketin lähettäjäksi: ei polun yleisnimi (WIDE2-1, TCPIP …) ja kutsussa on numero.
    Rikkinäinen iGate voi välittää APRS-IS:ään paketin, jonka lähettäjäksi on jäänyt polun osa."""
    c = str(call or "")
    return bool(IS_CALL_RE.match(c)) and not is_alias(c) and any(ch.isdigit() for ch in c.split("-")[0])


# --------------------------------------------------------------------------
# APRS-sijainnit
# --------------------------------------------------------------------------
def _b91(s: str) -> int:
    v = 0
    for ch in s:
        v = v * 91 + (ord(ch) - 33)
    return v


def _pos_body(info: bytes) -> str | None:
    """Sijaintikentästä alkava teksti paketista, jossa on lähettäjän oma sijainti. Sijainti voi alkaa huutomerkillä myös 40 ensimmäisen
    merkin sisällä tekstin perässä (APRS 1.0.1, luku 5: vanhat digit, esim. "TheNet X-1J4 (OH2X)!6012.00N/…")."""
    s, t = info.decode("latin-1"), chr(info[0])
    if t in "/@":
        return s[8:]
    if t in "!=":
        return s[1:]
    i = s.find("!", 1, 40) if t.isalnum() and not s.startswith("T#") else -1
    return s[i + 1:] if i > 0 and _uncompressed(s[i + 1:]) else None


def _uncompressed(s: str):
    m = re.match(r"^(\d{2})([\d ]{2})\.([\d ]{2})([NSns])(.)(\d{3})([\d ]{2})\.([\d ]{2})([EWew])", s)
    if not m:
        return None
    f = lambda x: x.replace(" ", "0")  # noqa: E731  sijainnin epätarkkuus (välilyönnit)
    lat = int(m[1]) + float(f(m[2]) + "." + f(m[3])) / 60
    lon = int(m[6]) + float(f(m[7]) + "." + f(m[8])) / 60
    return (-lat if m[4] in "Ss" else lat), (-lon if m[9] in "Ww" else lon)


def _compressed(s: str):
    if len(s) < 10 or not (s[0] in "/\\" or "A" <= s[0] <= "Z" or "a" <= s[0] <= "j"):
        return None
    try:
        lat = 90 - _b91(s[1:5]) / 380926
        lon = -180 + _b91(s[5:9]) / 190463
    except Exception:  # noqa: BLE001
        return None
    return lat, lon


def _mic_e(dest: str, info: bytes):
    d = dest.split("-")[0]
    if len(d) != 6 or len(info) < 9:
        return None
    digits = []
    for ch in d:
        if ch.isdigit():
            digits.append(ord(ch) - 48)
        elif "A" <= ch <= "J":
            digits.append(ord(ch) - 65)
        elif "P" <= ch <= "Y":
            digits.append(ord(ch) - 80)
        elif ch in "KLZ":
            digits.append(0)
        else:
            return None
    lat = digits[0] * 10 + digits[1] + (digits[2] * 10 + digits[3] + (digits[4] * 10 + digits[5]) / 100) / 60
    north = "P" <= d[3] <= "Z"
    lon_off = 100 if "P" <= d[4] <= "Z" else 0
    west = "P" <= d[5] <= "Z"
    deg = info[1] - 28 + lon_off
    if 180 <= deg <= 189:
        deg -= 80
    elif 190 <= deg <= 199:
        deg -= 190
    mins = info[2] - 28
    if mins >= 60:
        mins -= 60
    hund = info[3] - 28
    lon = deg + (mins + hund / 100) / 60
    return (lat if north else -lat), (-lon if west else lon)


def parse_position(dest: str, info: bytes):
    """Lähettäjän oma sijainti (lat, lon) tai None. Objektit ja kolmannen osapuolen paketit ohitetaan."""
    if not info:
        return None
    t = chr(info[0])
    try:
        if t in "`'\x1c\x1d":
            pos = _mic_e(dest, info)
        elif t == "$":
            pos = parse_nmea(info)
        else:
            body = _pos_body(info)
            pos = body and (_uncompressed(body) or _compressed(body))
    except Exception:  # noqa: BLE001
        return None
    if not pos:
        return None
    lat, lon = pos
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (abs(lat) < 0.01 and abs(lon) < 0.01):
        return None
    return round(lat, 5), round(lon, 5)


def parse_symbol(dest: str, info: bytes) -> str | None:
    """APRS-symboli kahtena merkkinä (taulu + koodi), esim. "/>" auto, "/#" digi, "I&" iGate, "/_" sää."""
    if not info:
        return None
    t = chr(info[0])
    try:
        if t in "`'\x1c\x1d":
            return info[8:9].decode("latin-1") + info[7:8].decode("latin-1") if len(info) >= 9 else None
        body = _pos_body(info) if t != "$" else None
        if body:
            if _uncompressed(body) and len(body) >= 19:
                return body[8] + body[18]
            if _compressed(body):
                return body[0] + body[9]
    except Exception:  # noqa: BLE001
        return None
    return None


# --------------------------------------------------------------------------
# Sää, objektit, itemit, kolmannen osapuolen paketit ja NMEA (0.16.0b2)
# --------------------------------------------------------------------------
def _pos_sym(body: str):
    """Sijaintikenttä (tavallinen tai pakattu) → (lat, lon, symboli, loppuosa) tai None."""
    p = _uncompressed(body)
    if p and len(body) >= 19:
        return p[0], p[1], body[8] + body[18], body[19:]
    p = _compressed(body)
    if p and len(body) >= 13:
        return p[0], p[1], body[0] + body[9], body[13:]
    return None


def _valid(lat, lon) -> bool:
    return -90 <= lat <= 90 and -180 <= lon <= 180 and not (abs(lat) < 0.01 and abs(lon) < 0.01)


WX_LEN = {"c": 3, "s": 3, "g": 3, "t": 3, "r": 3, "p": 3, "P": 3, "h": 2, "b": 5, "L": 3, "l": 3}


def parse_weather(text: str) -> dict | None:
    """APRS-säätiedot (esim. "220/004g005t041r000p000P000h85b10115") → metriset arvot.

    Palauttaa avaimet: wind_dir (°), wind (m/s), gust (m/s), temp (°C), rain_1h / rain_24h / rain_mid (mm),
    humidity (%), pressure (hPa), lum (W/m²). Puuttuvat arvot jätetään pois.
    """
    out: dict = {}
    m = re.match(r"^(\d{3}|\.{3}| {3})/(\d{3}|\.{3}| {3})", text)
    if m:
        if m[1].strip(". "):
            out["wind_dir"] = int(m[1]) % 360
        if m[2].strip(". "):
            out["wind"] = round(int(m[2]) * 0.44704, 1)
        text = text[7:]
    i = 0
    while i < len(text):
        ch = text[i]
        n = WX_LEN.get(ch)
        if not n:
            break
        val = text[i + 1:i + 1 + n]
        i += 1 + n
        if not val.strip(". ") or not re.fullmatch(r"-?\d+", val.strip()):
            continue
        v = int(val)
        if ch == "c":
            out["wind_dir"] = v % 360
        elif ch == "s":
            out["wind"] = round(v * 0.44704, 1)
        elif ch == "g":
            out["gust"] = round(v * 0.44704, 1)
        elif ch == "t":
            out["temp"] = round((v - 32) * 5 / 9, 1)
        elif ch == "r":
            out["rain_1h"] = round(v * 0.254, 1)
        elif ch == "p":
            out["rain_24h"] = round(v * 0.254, 1)
        elif ch == "P":
            out["rain_mid"] = round(v * 0.254, 1)
        elif ch == "h":
            out["humidity"] = 100 if v == 0 else v
        elif ch == "b":
            out["pressure"] = round(v / 10, 1)
        elif ch == "L":
            out["lum"] = v
        elif ch == "l":
            out["lum"] = v + 1000
    if not ({"temp", "wind", "pressure", "humidity", "rain_1h"} & out.keys()):
        return None
    return out


def _nmea_deg(v: str, h: str, w: int) -> float:
    d = int(v[:w]) + float(v[w:]) / 60
    return -d if h in "SW" else d


def parse_nmea(info: bytes):
    """$GPRMC / $GPGGA (myös $GN…) → (lat, lon) tai None."""
    try:
        s = info.decode("ascii", "replace").split("*")[0]
        f = s.split(",")
        if f[0][3:] == "RMC" and len(f) > 6 and f[2] == "A":
            lat, lon = _nmea_deg(f[3], f[4], 2), _nmea_deg(f[5], f[6], 3)
        elif f[0][3:] == "GGA" and len(f) > 6 and f[6] not in ("", "0"):
            lat, lon = _nmea_deg(f[2], f[3], 2), _nmea_deg(f[4], f[5], 3)
        else:
            return None
    except (ValueError, IndexError):
        return None
    return (round(lat, 5), round(lon, 5)) if _valid(lat, lon) else None


def parse_object(info: bytes) -> dict | None:
    """Objekti (;NIMI_____*111111z…) tai item ()NIMI!…) → {name, kind, alive, lat, lon, sym, comment, wx}."""
    s = info.decode("latin-1")
    if s[:1] == ";" and len(s) >= 18 and s[10] in "*_":
        name, alive, body, kind = s[1:10].strip(), s[10] == "*", s[18:], "obj"
    elif s[:1] == ")":
        m = re.match(r"^\)([^!_]{3,9})([!_])", s)
        if not m:
            return None
        name, alive, body, kind = m[1].strip(), m[2] == "!", s[m.end():], "item"
    else:
        return None
    ps = _pos_sym(body)
    if not ps or not name:
        return None
    lat, lon, sym, rest = ps
    if not _valid(lat, lon):
        return None
    wx = parse_weather(rest) if sym[1:] == "_" else None
    return {"name": name, "kind": kind, "alive": alive, "lat": round(lat, 5), "lon": round(lon, 5), "sym": sym,
            "comment": rest.strip()[:120] if not wx else "", "wx": wx}


def parse_third_party(info: bytes) -> dict | None:
    """}LÄHETTÄJÄ>KOHDE,POLKU:SISÄLTÖ → {src, dest, path, info} (iGaten radioon välittämä paketti)."""
    if info[:1] != b"}":
        return None
    try:
        head, _, payload = info[1:].partition(b":")
        h = head.decode("ascii")
    except UnicodeDecodeError:
        return None
    m = re.match(f"^({IS_CALL})>([A-Z0-9-]{{1,9}})((?:,[A-Za-z0-9*-]{{1,10}})*)$", h)
    if not m or not payload:
        return None
    return {"src": m[1], "dest": m[2], "path": [p for p in m[3].split(",") if p], "info": payload}


def station_weather(dest: str, info: bytes) -> dict | None:
    """Aseman oma sääpaketti: sijainniton (_MMDDhhmm…) tai sijainti, jossa sääsymboli."""
    if not info:
        return None
    t = chr(info[0])
    s = info.decode("latin-1")
    if t == "_" and len(s) > 9:
        return parse_weather(s[9:])
    if t in "!=/@":
        ps = _pos_sym(s[8:] if t in "/@" else s[1:])
        if ps and ps[2][1:] == "_":
            return parse_weather(ps[3])
    return None


MOBILE = set(">kvjbR<sY'^uUfaO[")


def symbol_kind(sym: str | None) -> str:
    """Karkea luokka kartan merkkiä varten: digi / igate / wx / mobile / fixed."""
    if not sym or len(sym) != 2:
        return "fixed"
    table, code = sym
    if code == "#":
        return "digi"
    if code == "&":
        return "igate"
    if code in "_W" and table in "/\\":
        return "wx"
    if code in MOBILE:
        return "mobile"
    return "fixed"


def km(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


def normalize_aprsrx(new: dict, old: dict) -> dict:
    out = {**DEFAULT_APRSRX, **(old or {})}
    for k in ("enabled", "alerts", "auto_digis", "sms", "follow_sms"):
        if k in new:
            out[k] = bool(new[k])
    if "host" in new:
        h = str(new["host"] or "").strip()
        if not re.match(r"^[A-Za-z0-9._:-]{1,253}$", h):
            raise ValueError(tr("Virheellinen palvelin: {x}", x=h))
        out["host"] = h
    for k, lo, hi in (("port", 1, 65535), ("silence_min", 5, 7 * 24 * 60), ("min_heard", 1, 1000), ("is_km", 0, 500)):
        if k in new:
            try:
                v = int(new[k])
            except (TypeError, ValueError):
                raise ValueError(tr("Virheellinen arvo: {x}", x=new[k])) from None
            if not lo <= v <= hi:
                raise ValueError(tr("Arvon pitää olla {a}–{b}", a=lo, b=hi))
            out[k] = v
    from .kissserver import normalize_kiss_server
    from .station import normalize_beacon, normalize_digi, normalize_igate
    out["kiss_server"] = normalize_kiss_server(new.get("kiss_server") or {}, out.get("kiss_server"))
    out["beacon"] = normalize_beacon(new.get("beacon") or {}, out.get("beacon"))
    out["igate"] = normalize_igate(new.get("igate") or {}, out.get("igate"))
    out["digi"] = normalize_digi(new.get("digi") or {}, out.get("digi"))
    if "radios" in new:
        out["radios"] = normalize_radios(new["radios"], out.get("radios"))
    elif not isinstance(out.get("radios"), list):
        out["radios"] = default_radios(out)
    from .txroute import BANDS, normalize_bands
    if "bands" in new:
        out["bands"] = normalize_bands(new["bands"], out.get("bands"))
    if "main_band" in new:
        if new["main_band"] not in ("", *BANDS):
            raise ValueError(tr("Virheellinen valinta"))
        out["main_band"] = new["main_band"]
    from .aprsfollow import normalize_emergency, normalize_follow
    if "follow" in new:
        out["follow"] = normalize_follow(new["follow"])
    out["emergency"] = normalize_emergency(new.get("emergency") or {}, out.get("emergency"))
    if "watch" in new:
        w = new["watch"]
        items = w.split() if isinstance(w, str) else list(w or [])
        calls = []
        for c in items:
            c = str(c).strip().upper()
            if not c:
                continue
            if not CALL_RE.match(c):
                raise ValueError(tr("Virheellinen kutsu: {x}", x=c))
            if c not in calls:
                calls.append(c)
        out["watch"] = calls
    return out


# --------------------------------------------------------------------------
# Tallennus, tilastot ja hälytykset
# --------------------------------------------------------------------------
class AprsRx:
    def __init__(self, mon, db_path: Path):
        self.mon = mon
        self.db_path = db_path
        self.db = sqlite3.connect(str(db_path), check_same_thread=False)
        try:
            self._schema()
        except sqlite3.Error:
            self.db.close()                       # avoinna olevaa rikkinäistä tiedostoa ei voi siirtää syrjään (Windows)
            raise
        self.status = {"connected": False, "error": None, "since": None, "last": None, "count": 0}
        self.wake = asyncio.Event()
        self.pending = 0
        self.last_heard: dict[str, float] = {}     # kutsu → viimeksi kuultu radiotiellä (suoraan tai välittäjänä)
        self.heard_src: dict[str, float] = {}      # kutsu → viimeksi kuultu sen oma paketti (mitä reittiä tahansa)
        self.links: dict = {}                     # radio-id → RadioLink
        self.tasks: dict[str, asyncio.Task] = {}
        self.recent: dict = {}                     # dup_key → {"t", "radios", "row"}: sama paketti toiselta radiolta
        self.silent: set[str] = set()              # hälytetty hiljaisuudesta, odottaa paluuta
        from .rigctl import APRS_RIG_PORT_BASE, RigProcesses
        self.rigprocs = RigProcesses(db_path.parent, APRS_RIG_PORT_BASE)
        from .kissserver import KissServer
        self.kiss = KissServer(self)          # KISS TCP -palvelin muille ohjelmille (esim. NeoAPRS)
        self.rig_state: dict[str, dict] = {}       # radio-id → {"hz", "mode", "ok", "at"} (radion ohjaus)
        self.rig_busy: set[str] = set()
        from .rigdesk import RigDesk
        self.desk = RigDesk(self, db_path.parent / "rigdesk.json")      # radiopaneeli: bandit, muistipaikat ja säädöt
        from .txroute import TxRoutes
        from .aprsfollow import AprsFollow
        self.follow = AprsFollow(self, db_path.parent / "follow.json")      # asemakortti, seurattavat asemat ja hätäpaketit
        self.routes = TxRoutes(self)               # mikä radio lähettää: kaistat, majakka, viestit ja digi
        self._load_last_heard()

    @property
    def cfg(self) -> dict:
        return self.mon.cfg["aprsrx"]

    def _load_last_heard(self):
        since = time.time() - 7 * 86400
        for call, t in self.db.execute("SELECT via, MAX(ts) FROM packets WHERE ts > ? GROUP BY via", (since,)):
            self.last_heard[call] = t
        for call, t in self.db.execute("SELECT src, MAX(ts) FROM packets WHERE ts > ? AND direct = 1 GROUP BY src", (since,)):
            self.last_heard[call] = max(t, self.last_heard.get(call, 0))
        for call, t in self.db.execute("SELECT src, MAX(ts) FROM packets WHERE ts > ? GROUP BY src", (since,)):
            self.heard_src[call] = t
        now = time.time()
        for src, via, direct, radios, t in self.db.execute("SELECT src, via, direct, radios, MAX(ts) FROM packets WHERE ts > ? AND radios IS NOT NULL "
                                                           "GROUP BY src, via, direct, radios ORDER BY 5", (since,)):
            for rid in [x for x in radios.split(",") if x]:
                self.routes.note(src, via, bool(direct), self.routes.set_band(rid), min(t, now))

    def heard_recently(self, call: str, secs: float) -> bool:
        """Kuultu radiolla, jolla viestejä myös lähetetään (satelliitin kautta kuultu ei riitä, ellei se ole valittuna)."""
        t = self.routes.heard_at(call, False, self.routes.msg_ok)
        return time.time() - (self.heard_src.get(call.upper(), 0) if t is None else t) < secs

    def tx_link(self):
        """Pääradio: viestit, kun vastaanottajaa ei ole kuultu, ja muiden ohjelmien (KISS) lähetykset."""
        x = self.routes.for_message()
        return x[1] if x else None

    def can_transmit(self) -> bool:
        return self.tx_link() is not None

    def transmit(self, src: str, dest: str, path: list[str], info: bytes, to: str | None = None):
        """Lähettää viestin radiolla, joka kuuli vastaanottajan viimeksi, muuten pääradiolla (ks. messaging)."""
        x = self.routes.for_message(to)
        if x is None:
            raise ConnectionError(self.routes.why_silent())
        self.transmit_on(x[1], src, dest, self.routes.path(x[0], path), info)

    def transmit_on(self, ln, src: str, dest: str, path: list[str], info: bytes):
        """Lähettää paketin valitulla radiolla polkua muuttamatta."""
        frame = encode_ax25(src.upper(), dest, path, info)
        ln.transmit(frame)
        self.note_tx(frame)
        self.kiss.feed(frame)

    def note_tx(self, frame: bytes):
        """Kuulunko minä?: oman kutsun lähetys muistiin (myös KISS-asiakkaan lähettämä)."""
        me = getattr(self.mon, "heardme", None)
        p = parse_ax25(frame) if me is not None else None
        if p and not any(h for _, h in p["path"]):          # täydentävä toisto ei ole oma lähetys
            try:
                me.on_tx(p["src"], p["dest"], p["info"])
            except Exception:  # noqa: BLE001
                log.exception("Kuulunko minä")

    def reconfigure(self):
        self.wake.set()

    # ---------------- vastaanotto ----------------
    def _make_link(self, rcfg: dict):
        cls = LINKS[rcfg["type"]]
        kw = {"home": self._home} if rcfg["type"] == "sim" else {}
        if rcfg["type"] == "dw_audio":
            rid = rcfg["id"]
            kw = {"rig_addr": lambda: self.rig_addr(rid), "workdir": self.db_path.parent / "direwolf" / rid}
        elif rcfg["type"] == "sdr":
            kw = {"hub": self.mon.sdr, "workdir": self.db_path.parent / "direwolf" / rcfg["id"]}
        return cls(rcfg, self._on_frame, self._update_status, **kw)

    def all_radios(self) -> list[dict]:
        """Radiolistan radiot ja APRS:ää kuuntelevat SDR-tikut."""
        sdr = getattr(self.mon, "sdr", None)
        return [*(self.cfg.get("radios") or []), *(sdr.radios() if sdr is not None else [])]

    def _home(self):
        try:
            loc = self.mon.cfg["services"]["location"]
            return (loc["lat"], loc["lon"]) if loc.get("lat") is not None else None
        except Exception:  # noqa: BLE001
            return None

    def _sync_links(self):
        """Käynnistää, pysäyttää ja päivittää radioyhteydet asetusten mukaan."""
        want = {}
        if self.cfg.get("enabled"):
            want = {r["id"]: r for r in self.all_radios() if r.get("enabled") and r["type"] not in CONTROL_ONLY}
        for rid in list(self.links):
            ln = self.links[rid]
            r = want.get(rid)
            if r is None or ln.signature() != self._make_link(r).signature():
                t = self.tasks.pop(rid, None)
                if t:
                    t.cancel()
                ln.close()
                del self.links[rid]
            else:
                ln.cfg = dict(r)            # nimi ja lähetysvalinta päivittyvät katkaisematta
        for rid, r in want.items():
            if rid not in self.links:
                ln = self._make_link(r)
                self.links[rid] = ln
                self.tasks[rid] = asyncio.create_task(ln.run())
        self._update_status()

    def _update_status(self):
        on = [ln for ln in self.links.values() if ln.status["connected"]]
        errs = [f"{ln.name}: {ln.status['error']}" for ln in self.links.values() if ln.status.get("error")]
        since = min((ln.status["since"] for ln in on if ln.status.get("since")), default=None)
        if not self.cfg.get("enabled"):
            errs = []
        elif not self.links:
            errs = [tr("Yhtään radiota ei ole käytössä")]
        self._set_status(connected=bool(on), since=since if on else None, error="; ".join(errs) or None)

    def _on_frame(self, frame: bytes, link):
        now, rid, seen = time.time(), str(getattr(link, "id", "") or ""), None
        hit(self.mon, f"aprs:{rid}")                    # vastaanoton vahti: jokainen radio erikseen
        if len(self.links) > 1:
            k = dup_key(frame)
            seen = self.recent.get(k)
            if seen and now - seen["t"] < DUP_S and rid not in seen["radios"]:
                seen["radios"].add(rid)     # sama paketti kuultiin jo toisella radiolla: merkitään vain kuulija
                self._heard_also(frame, rid, seen["bands"], now)
                if seen["row"] is not None:
                    self.db.execute("UPDATE packets SET radios = COALESCE(radios, ',') || ? WHERE rowid = ?", (rid + ",", seen["row"]))
                    self.pending += 1
                return
            if len(self.recent) > 500:
                self.recent = {x: v for x, v in self.recent.items() if now - v["t"] < DUP_S}
            seen = self.recent[k] = {"t": now, "radios": {rid}, "bands": {self.routes.band(rid)}, "row": None}
        self.kiss.feed(frame)
        if b"{DA!AIVD" in frame:               # Direwolf MODEM AIS: AIS>APDWxx,NOGATE:{DA!AIVDM,… → laivat
            p = parse_ax25(frame)
            ais = getattr(self.mon, "ais", None)
            if p and p["src"] == "AIS" and ais is not None:
                try:
                    ais.feed_nmea(p["info"][3:].decode("ascii", "replace"), getattr(link, "name", ""), now)
                except Exception:  # noqa: BLE001
                    log.exception("AIS-lause")
                return
        row = self.handle_frame(frame, now, rid)
        if seen:
            seen["row"] = row

    def _heard_also(self, frame: bytes, rid: str, bands: set, now: float):
        """Toisen radion kuulema kopio: kuulohavainto kaistalle, ja jos kaista on eri, digi käsittelee sen omana kuulonaan
        (sama asema lähetti molemmilla, tai kaistojen välinen digi toisti saman paketin)."""
        band, p = self.routes.band(rid), parse_ax25(frame)
        if not p:
            return
        via, direct = heard_via(p["src"], p["path"])
        self.routes.note(p["src"], via, direct, band, now)
        if band in bands:
            return
        bands.add(band)
        st = getattr(self.mon, "station", None)
        if st is not None:
            try:
                st.digi({**p, "band": band}, now)
            except Exception:  # noqa: BLE001
                log.exception("Digi")

    async def run(self):
        dec_tasks = [asyncio.create_task(self._watchdog()), asyncio.create_task(self._housekeeping()),
                     asyncio.create_task(self._rig_loop())]
        try:
            while True:
                self._sync_links()
                try:
                    await self.kiss.sync()
                except Exception:  # noqa: BLE001
                    log.exception("KISS-palvelin")
                await self._sleep(5)
        finally:
            if self.kiss.server:
                self.kiss.server.close()
            for t in [*dec_tasks, *self.tasks.values()]:
                t.cancel()
            for ln in self.links.values():
                ln.close()
            self._commit()

    async def _sleep(self, s):
        try:
            await asyncio.wait_for(self.wake.wait(), s)
        except asyncio.TimeoutError:
            pass
        self.wake.clear()

    def _set_status(self, **kw):
        if any(self.status.get(k) != v for k, v in kw.items()):
            self.status.update(kw)
            self.mon.touch()

    def _schema(self):
        self.db.execute("PRAGMA journal_mode=WAL")      # raportit lukevat omalla yhteydellään kirjoituksen aikana
        self.db.execute("""CREATE TABLE IF NOT EXISTS packets (ts REAL, src TEXT, via TEXT, direct INTEGER,
                           path TEXT, lat REAL, lon REAL)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS packets_ts ON packets(ts)")
        if self.db.execute("PRAGMA user_version").fetchone()[0] < 1:
            self._fix_alias_via()                 # 0.45: jäljittävän digin kutsu yleisnimen sijaan (kerran)
            self.db.execute("PRAGMA user_version = 1")
        # muut kartan kohteet (0.16.0b2): sääasemat, objektit/itemit, iGaten välittämät ja APRS-IS:n asemat
        self.db.execute("""CREATE TABLE IF NOT EXISTS extra (kind TEXT, name TEXT, source TEXT, ts REAL, lat REAL,
                           lon REAL, sym TEXT, reporter TEXT, via TEXT, direct INTEGER, data TEXT, alive INTEGER,
                           PRIMARY KEY (kind, name, source))""")
        if "sym" not in {r[1] for r in self.db.execute("PRAGMA table_info(packets)")}:
            self.db.execute("ALTER TABLE packets ADD COLUMN sym TEXT")     # APRS-symboli (0.14.0b14 alkaen)
        if "radios" not in {r[1] for r in self.db.execute("PRAGMA table_info(packets)")}:
            self.db.execute("ALTER TABLE packets ADD COLUMN radios TEXT")  # paketin kuulleet radiot ",id1,id2," (0.50; vanhoissa NULL)
        if "obj" not in {r[1] for r in self.db.execute("PRAGMA table_info(packets)")}:
            self.db.execute("ALTER TABLE packets ADD COLUMN obj TEXT")     # paketin objekti tai item: suodatin myös objekteille (0.51)
        self.db.execute("CREATE INDEX IF NOT EXISTS packets_pos ON packets(src, ts) WHERE lat IS NOT NULL")      # aseman viimeisin sijainti
        # 0.45: rikkinäisen iGaten paketeista syntyneet "asemat", joiden kutsu on polun yleisnimi (esim. WIDE2-1)
        bad = [(k, n) for k, n in self.db.execute("SELECT DISTINCT kind, name FROM extra WHERE kind IN ('sta', 'wx')")
               if not valid_source(n)]
        for k, n in bad:
            self.db.execute("DELETE FROM extra WHERE kind=? AND name=?", (k, n))
        if bad:
            log.info("Poistettu %d virheellistä asemaa (polun yleisnimi kutsuna)", len(bad))
        self.db.commit()

    def _fix_alias_via(self):
        """Vanhat paketit, joiden välittäjäksi tallentui kulutettu yleisnimi (WIDE2 …), vaikka polussa on sitä ennen
        jäljittävän digin kutsu: välittäjä lasketaan uudelleen tallennetusta polusta."""
        n = 0
        aliases = [v for (v,) in self.db.execute("SELECT DISTINCT via FROM packets WHERE direct = 0")
                   if v and is_alias(v) and "-" not in v]
        rows = [r for v in aliases for r in self.db.execute(
            "SELECT rowid, src, path FROM packets WHERE direct = 0 AND via = ?", (v,)).fetchall()]
        for rowid, src, path in rows:
            pl = [(c.rstrip("*"), c.endswith("*")) for c in (path or "").split(",") if c]
            # tallennettu teksti merkitsee vain todella käytetyt; aiemmat ovat käytettyjä, jos myöhempi on
            last = max((i for i, (_, h) in enumerate(pl) if h), default=-1)
            pl = [(c, i <= last) for i, (c, _) in enumerate(pl)]
            via, _ = heard_via(src, pl)
            if not is_alias(via):
                self.db.execute("UPDATE packets SET via = ? WHERE rowid = ?", (via, rowid))
                n += 1
        if n:
            log.info("APRS: %d paketin välittäjä korjattu (jäljittävän digin kutsu yleisnimen sijaan)", n)

    def _extra(self, kind, name, source, ts, lat=None, lon=None, sym=None, reporter="", via="", direct=False,
               data=None, alive=True):
        """Päivittää kohteen viimeisimmän tiedon (sijainti säilyy, jos uudessa paketissa ei ole sitä)."""
        self.db.execute("""INSERT INTO extra (kind, name, source, ts, lat, lon, sym, reporter, via, direct, data, alive)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(kind, name, source) DO UPDATE SET ts=excluded.ts,
                             lat=COALESCE(excluded.lat, lat), lon=COALESCE(excluded.lon, lon), sym=COALESCE(excluded.sym, sym),
                             reporter=excluded.reporter, via=excluded.via, direct=excluded.direct,
                             data=COALESCE(excluded.data, data), alive=excluded.alive""",
                        (kind, name, source, ts, lat, lon, sym, reporter, via, 1 if direct else 0,
                         json.dumps(data) if data is not None else None, 1 if alive else 0))
        self.pending += 1

    def _extras(self, src: str, dest: str, info: bytes, source: str, now: float, via="", direct=False, reporter="") -> str | None:
        """Objektit, sääasemat ja (iGaten / APRS-IS:n) asemat yhdestä APRS-sisällöstä. Palauttaa objektin nimen."""
        if not valid_source(src):
            return None                          # esim. "WIDE2-1" rikkinäisen iGaten paketissa
        ob = parse_object(info)
        if ob:
            self._extra("obj", ob["name"], source, now, ob["lat"], ob["lon"], ob["sym"], reporter or src, via, direct,
                        {"comment": ob["comment"], "type": ob["kind"], "src": src}, ob["alive"])
            if ob["wx"]:
                self._extra("wx", ob["name"], source, now, ob["lat"], ob["lon"], ob["sym"], reporter or src, via, direct, ob["wx"])
            return ob["name"]
        wx = station_weather(dest, info)
        pos = parse_position(dest, info)
        if wx:
            self._extra("wx", src, source, now, pos[0] if pos else None, pos[1] if pos else None,
                        parse_symbol(dest, info) if pos else None, reporter, via, direct, wx)
        if source != "rf" and pos:
            self._extra("sta", src, source, now, pos[0], pos[1], parse_symbol(dest, info), reporter, via, direct)
        return None

    def is_filter(self) -> str:
        """APRS-IS-aluesuodatin (r/lat/lon/km) kartan APRS-IS-tasolle, jos käytössä, ja autonäkymän sijainnin ympärille.
        Auton keskipiste pyöristetään 0,1 asteeseen (~10 km), ettei suodatin vaihdu jatkuvasti ajon aikana."""
        k = int(self.cfg.get("is_km") or 0)
        home = self._home()
        out = [f"r/{home[0]:.3f}/{home[1]:.3f}/{k}"] if k and home else []
        fol = getattr(self, "follow", None)
        if fol is not None and fol.is_filter():
            out.append(fol.is_filter())
        car = self.car_is()
        if car:
            out.append(f"r/{car[0]:.1f}/{car[1]:.1f}/{CAR_IS_KM}")
        return " ".join(out)

    def car_is(self):
        """Autonäkymän sijainti, jos se on tuore ja APRS-IS-asemat auton ympäriltä on valittu."""
        f = getattr(self.mon, "car_center", None)
        return f("is") if f else None

    def wants_is(self) -> bool:
        return bool(self.cfg.get("is_km")) or self.car_is() is not None

    def handle_is_line(self, line: str):
        """APRS-IS:n paketti (aluesuodattimen asemat kartalle; ei vaikuta RF-tilastoihin)."""
        m = re.match(f"^({IS_CALL})>([A-Z0-9-]{{1,9}})([^:]*):(.+)$", line)
        if not m:
            return
        src, dest, path, info = m[1], m[2], m[3], m[4].encode("latin-1", "replace")
        if info[:1] == b"}":
            tp = parse_third_party(info)
            if not tp:
                return
            src, dest, info = tp["src"], tp["dest"], tp["info"]
        if not valid_source(src):
            log.debug("APRS-IS: ohitettu paketti, lähettäjä %s ei ole kutsu (%s)", src, line[:120])
            return
        gate = re.search(r",qA.,([A-Z0-9-]+)", path)
        try:
            self.follow.on_packet(src, dest, info, "is", time.time())
            self._extras(src, dest, info, "is", time.time(), reporter=gate[1] if gate else "")
        except sqlite3.Error as e:
            log.debug("APRS-IS-tallennus: %s", e)

    def handle_frame(self, frame: bytes, now: float | None = None, radio: str = "") -> int | None:
        """Radiolla kuultu paketti. Palauttaa rivin packets-taulussa."""
        p = parse_ax25(frame)
        if not p:
            return None
        now = now or time.time()
        if p["info"][:1] == b"}":               # kolmannen osapuolen paketti: iGate lähetti, sijainti ei ole sen
            pos = None
        else:
            pos = parse_position(p["dest"], p["info"])
        via, direct = heard_via(p["src"], p["path"])
        path = ",".join(c + ("*" if h else "") for c, h in p["path"])
        sym = parse_symbol(p["dest"], p["info"]) if pos else None
        row = self.db.execute("INSERT INTO packets (ts, src, via, direct, path, lat, lon, sym, radios) VALUES (?,?,?,?,?,?,?,?,?)",
                              (now, p["src"], via, 1 if direct else 0, path, pos[0] if pos else None, pos[1] if pos else None, sym,
                               f",{radio}," if radio else None)).lastrowid
        self.pending += 1
        act = getattr(self.mon, "act", None)
        if pos and act is not None and act.aprs_watch:
            try:
                act.handle_aprs(p["src"], pos, sym, "rf", now)
            except Exception:  # noqa: BLE001
                log.exception("Aktivoija APRS:ssä")
        trip = getattr(self.mon, "trip", None)
        if pos and trip is not None:                 # Matkavahti: oman aseman sijainti radiolta
            trip.on_aprs(p["src"], pos, now)
        me = getattr(self.mon, "heardme", None)
        if me is not None:                           # Kuulunko minä?: digin toistama oma paketti
            try:
                me.on_rf(p, pos, now)
            except Exception:  # noqa: BLE001
                log.exception("Kuulunko minä")
        try:                                         # asemakortti, seurattavat asemat ja hätäpaketit
            if p["info"][:1] == b"}":
                tp = parse_third_party(p["info"])
                if tp:
                    self.follow.on_packet(tp["src"], tp["dest"], tp["info"], "gate", now)
            else:
                self.follow.on_packet(p["src"], p["dest"], p["info"], "rf", now, via, direct)
        except Exception:  # noqa: BLE001
            log.exception("Aseman seuranta")
        self.last_heard[via] = now
        if direct:
            self.last_heard[p["src"]] = now
        self.heard_src[p["src"]] = now
        p["band"] = self.routes.band(radio) if radio else "vhf"
        self.routes.note(p["src"], via, direct, p["band"], now)
        st = getattr(self.mon, "station", None)
        if st is not None:
            try:
                st.gate(p, now)
            except Exception:  # noqa: BLE001
                log.exception("iGate")
            try:
                st.digi(p, now)
            except Exception:  # noqa: BLE001
                log.exception("Digi")
        info = p["info"]
        tp = None
        try:
            tp = parse_third_party(info)
            if tp:          # iGaten radioon välittämä: alkuperäinen asema ei kuulunut radiotiellä
                self._extras(tp["src"], tp["dest"], tp["info"], "gate", now, via, direct, reporter=p["src"])
            else:
                name = self._extras(p["src"], p["dest"], info, "rf", now, via, direct)
                if name:
                    self.db.execute("UPDATE packets SET obj = ? WHERE rowid = ?", (name, row))
        except Exception:  # noqa: BLE001
            log.exception("APRS-kohteen jäsennys")
        if st is not None:          # viesti radiolla (myös toisen iGaten radioon välittämä) → ei välitetä samaa uudelleen
            src_m, inf_m = (tp["src"], tp["info"]) if tp else (p["src"], info)
            if inf_m[:1] == b":" and len(inf_m) >= 11 and inf_m[10:11] == b":":
                try:
                    st.note_rf_message(src_m, inf_m[1:10].decode("ascii", "replace").strip(),
                                       inf_m[11:].decode("utf-8", "replace").rstrip("\r\n"), now)
                except Exception:  # noqa: BLE001
                    log.debug("iGate: radioviesti", exc_info=True)
        hub = getattr(self.mon, "hub", None)
        if getattr(hub, "waiting", None) is not None:                       # viesti, joka odottaa tämän aseman kuulumista
            hub.waiting.heard(p["src"].upper(), "rf", now)
        if info[:1] == b":" and len(info) >= 11 and info[10:11] == b":":    # APRS-viesti tai kuittaus
            if hub is not None:
                try:
                    hub.handle_message(p["src"].upper(), info[1:10].decode("ascii", "replace").strip().upper(),
                                       info[11:].decode("utf-8", "replace").rstrip("\r\n"), "rf", f"{p['src']}>{p['dest']}" + (f",{path}" if path else ""))
                except Exception:  # noqa: BLE001
                    log.exception("APRS-viesti radiolta")
        self.status["count"] += 1
        self.status["last"] = now
        if via in self.silent:
            self.silent.discard(via)
            self._alert(tr("{call} kuuluu taas", call=via), tr("APRS-asema kuultiin uudelleen radiotiellä."), "ok")
        self.mon.touch()
        return row

    def _commit(self):
        if self.pending:
            try:
                self.db.commit()
            except sqlite3.Error as e:
                log.warning("APRS-tallennus: %s", e)
            self.pending = 0

    async def _housekeeping(self):
        last_prune = 0.0
        while True:
            await asyncio.sleep(5)
            self._commit()
            if time.time() - last_prune > 6 * 3600:
                last_prune = time.time()
                self.db.execute("DELETE FROM packets WHERE ts < ?", (time.time() - KEEP_DAYS * 86400,))
                self.db.execute("DELETE FROM extra WHERE ts < ?", (time.time() - KEEP_DAYS * 86400,))
                self.follow.prune(time.time())
                self.db.commit()

    # ---------------- hiljaisuushälytykset ----------------
    def watched(self, db=None) -> dict[str, str]:
        """Seurattavat asemat: kutsu → syy ('digi' tai 'oma')."""
        db = db or self.db
        out = {c: "oma" for c in self.cfg.get("watch") or []}
        if self.cfg.get("auto_digis"):
            since = time.time() - 7 * 86400
            sat = [r["id"] for r in self.cfg.get("radios") or [] if r.get("band") == "sat"]     # satelliitti kuuluu vain ylilennoilla
            not_sat = "".join(" AND (radios IS NULL OR radios != ?)" for _ in sat)
            for (call,) in db.execute(f"SELECT via FROM packets WHERE ts > ? AND direct = 0{not_sat} GROUP BY via "
                                      f"HAVING COUNT(*) >= ?", (since, *[f",{x}," for x in sat], int(self.cfg.get("min_heard", 5)))):
                if not is_alias(call) and call not in SAT_DIGIS:
                    out.setdefault(call, "digi")
        return out

    def _own(self, call: str) -> bool:
        st = getattr(self.mon, "station", None)
        return bool(st and st.is_own(call))

    def _last_activity(self, call: str):
        """Viimeksi kuultu radiolla; oman aseman kutsuille (majakka, iGate, täydentävä toisto) myös omat lähetykset."""
        t = self.last_heard.get(call)
        st = getattr(self.mon, "station", None)
        own = st.own_activity(call) if st else None
        return max(x for x in (t, own) if x) if (t or own) else None

    def check_silence(self, now: float | None = None) -> list[str]:
        now = now or time.time()
        cfg = self.cfg
        lim = int(cfg.get("silence_min", 60)) * 60
        st = self.status
        # Hälytetään vain, kun oma vastaanotto toimii: yhteys on ollut auki koko jakson ja jotain on kuultu.
        if not (cfg.get("enabled") and cfg.get("alerts") and st.get("connected") and st.get("since")):
            return []
        if now - st["since"] < lim or not st.get("last") or now - st["last"] > lim:
            return []
        fired = []
        for call in list(self.silent):          # oma asema lähettää taas → pois hiljaisista
            t = self._last_activity(call)
            if self._own(call) and t and now - t <= lim:
                self.silent.discard(call)
        for call in self.watched():
            t = self._last_activity(call)
            if t is None or call in self.silent:
                continue
            if now - t > lim:
                self.silent.add(call)
                fired.append(call)
                mins = int((now - t) // 60)
                self._alert(tr("{call} hiljentynyt", call=call),
                            tr("APRS-asemaa ei ole kuultu radiotiellä {m} minuuttiin.", m=mins), "bad",
                            sms=tr("{call} ei kuulu APRS:ssä ({m} min)", call=call, m=mins))
        return fired

    async def _watchdog(self):
        while True:
            await asyncio.sleep(60)
            try:
                self.check_silence()
                self.follow.tick()
            except Exception:  # noqa: BLE001
                log.exception("APRS-hiljaisuustarkistus")

    def _alert(self, title: str, body: str, level: str, sms: str | None = None):
        w = self.mon.watcher
        w.seq += 1
        w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": "aprsrx",
                             "service_title": tr("APRS-kuuluvuus"), "title": title, "body": body,
                             "level": level, "call": "", "tg": None, "via": ""})
        if sms and self.cfg.get("sms"):
            self.mon.hub.announce("", sms, source="aprsrx")
        self.mon.touch()

    # ---------------- raportit ----------------
    # ---------------- radion ohjaus (Hamlib rigctld) ----------------
    def _rigs(self) -> list[dict]:
        """Ohjattavat radiot: käytössä olevat radiot, joilla on radion ohjaus. Pelkkä ohjattava radio ei vaadi APRS-vastaanottoa."""
        on = bool(self.cfg.get("enabled"))
        return [{"id": r["id"], **r["rig"], **({"rts": True} if rts_shared(r) else {})} for r in self.cfg.get("radios") or []
                if r.get("enabled") and (on or r["type"] in CONTROL_ONLY) and (r.get("rig") or {}).get("kind", "none") != "none"]

    def rig_addr(self, rid: str) -> str:
        rigs = self._rigs()
        rig = next((r for r in rigs if r["id"] == rid), None)
        if not rig:
            return ""
        return rig["addr"] if rig["kind"] == "rigctld" else f"localhost:{self.rigprocs.port_of(rigs, rid)}"

    async def _rig_loop(self):
        from . import rigctl
        n = 0
        while True:
            try:
                rigs = self._rigs()
                if n % 5 == 0 or not rigs:
                    await asyncio.to_thread(self.rigprocs.ensure, rigs)
                n += 1
                changed = False
                for r in rigs:
                    if r["id"] in self.rig_busy:
                        continue
                    old, t0 = self.rig_state.get(r["id"]) or {}, time.time()
                    spec = json.dumps({k: v for k, v in r.items() if k != "id"}, sort_keys=True)
                    if old.get("spec") == spec and old.get("ok") and t0 - (old.get("at") or 0) < 1.5:
                        continue                         # avoin radiopaneeli luki juuri
                    q = await rigctl.query(self.rig_addr(r["id"]), timeout=2.5)
                    old = self.rig_state.get(r["id"]) or {}
                    if r["id"] in self.rig_busy or (old.get("at") or 0) > t0:
                        continue                         # taajuutta vaihdettiin kyselyn aikana: vanhaa tulosta ei kirjata
                    if old.get("spec") != spec:          # asetukset muuttuivat: vaihtokielto unohdetaan
                        old = {"spec": spec}
                    st = {**old, "ok": bool(q.get("ok")), "at": time.time() if q.get("ok") else old.get("at")}
                    if q.get("ok"):
                        st["hz"], st["mode"] = q["hz"], q.get("mode", "")
                    st["error"] = "" if q.get("ok") else (self.rigprocs.errors.get(r["id"]) or q.get("error") or "")
                    if {k: st.get(k) for k in ("ok", "hz", "mode", "error", "spec")} != {k: (self.rig_state.get(r["id"]) or {}).get(k) for k in ("ok", "hz", "mode", "error", "spec")}:
                        changed = True
                    self.rig_state[r["id"]] = st
                    if st["ok"]:
                        self.desk.note(r["id"])
                        await self.desk.load_caps(r["id"], self.rig_addr(r["id"]), spec)
                for rid in [k for k in self.rig_state if k not in {r["id"] for r in rigs}]:
                    del self.rig_state[rid]
                    changed = True
                if changed:
                    self.mon.touch()
            except Exception:  # noqa: BLE001
                log.exception("Radion ohjaus")
            await asyncio.sleep(2)

    async def set_freq(self, rid: str, mhz: float) -> dict:
        """Vaihtaa radion taajuuden (ks. rigdesk). Radio on totuus: palauttaa radion ilmoittaman taajuuden."""
        if self.rig_addr(rid) and not 0.1 <= mhz <= 1300:
            raise ValueError(tr("Virheellinen taajuus: {x}", x=mhz))
        await self.desk.set(rid, "freq", round(mhz * 1e6))
        log.info("Radion %s taajuus: %.4f MHz", rid, ((self.rig_state.get(rid) or {}).get("hz") or 0) / 1e6)
        return self.rig_state.get(rid) or {}

    def snapshot(self) -> dict:
        s = self.status
        radios = []
        for r in self.all_radios():
            ln = self.links.get(r["id"])
            st = ln.status if ln else {}
            radios.append({"id": r["id"], "name": r.get("name") or describe(r), "type": r["type"],
                           "connected": bool(st.get("connected")), "error": st.get("error"),
                           "count": st.get("count", 0), "last": st.get("last"), "tx": st.get("tx", 0),
                           "active": ln is not None, "band": self.routes.band(r["id"]), "aprs": self.desk.aprs(r["id"]), "covers": self.desk.bands(r) if r.get("rig", {}).get("kind", "none") != "none" else [], "level": (ln.dwp.level_info() if ln and hasattr(ln, "dwp") and r["type"] != "sdr" else None), "rig": self.rig_state.get(r["id"]) if r.get("rig", {}).get("kind", "none") != "none" else None})
        return {"enabled": bool(self.cfg.get("enabled")), "connected": s["connected"], "error": s["error"],
                "last": s["last"], "count": s["count"], "silent": sorted(self.silent), "radios": radios,
                **self.follow.snapshot(), "can_tx": self.can_transmit(), "routes": self.routes.snapshot(), "kiss": self.kiss.snapshot()}

    def _since(self, period: str) -> float:
        return time.time() - PERIODS.get(period, PERIODS["24h"])

    def _reader(self):
        """Raportit lasketaan taustasäikeessä omalla lukuyhteydellä. Jaksoa koskevissa kyselyissä on "+lat": plus estää
        aseman mukaan järjestetyn hakemiston (packets_pos), joka olisi niissä aikahakemistoa hitaampi."""
        return sqlite3.connect(str(self.db_path))

    def positions(self, db, calls) -> dict[str, tuple[float, float]]:
        """Annettujen asemien viimeisin oma sijainti (30 vrk). Hakemisto packets_pos: ei lueta koko taulua."""
        since, out = time.time() - KEEP_DAYS * 86400, {}
        for call in calls:
            r = db.execute("SELECT lat, lon FROM packets WHERE src = ? AND lat IS NOT NULL AND ts > ? ORDER BY ts DESC LIMIT 1",
                           (call, since)).fetchone()
            if r:
                out[call] = (r[0], r[1])
        return out

    def tropo_meter(self, home) -> dict:
        """Kauimmainen suoraan kuultu asema viimeisen tunnin aikana verrattuna edellisten 14 vrk:n päivittäisten
        maksimien mediaaniin (VHF-tropokelin mittari)."""
        if not home:
            return {}
        db = self._reader()
        try:
            now = time.time()
            other = [f",{r['id']}," for r in self.all_radios() if r.get("band") in ("hf", "sat", "lora")]     # kantama ei kerro VHF-kelistä
            rows = db.execute("SELECT ts, src, lat, lon FROM packets WHERE direct = 1 AND +lat IS NOT NULL AND ts > ?"
                              + "".join(" AND (radios IS NULL OR radios != ?)" for _ in other), (now - 15 * 86400, *other)).fetchall()
        finally:
            db.close()
        cur, cur_call, days = 0.0, "", {}
        today = time.strftime("%Y%m%d", time.localtime(now))
        for ts, src, lat, lon in rows:
            d = km(home[0], home[1], lat, lon)
            if d > 1000:                  # virheellinen sijainti
                continue
            if ts > now - 3600 and d > cur:
                cur, cur_call = d, src
            day = time.strftime("%Y%m%d", time.localtime(ts))
            if day != today:
                days[day] = max(days.get(day, 0.0), d)
        vals = sorted(days.values())
        typical = vals[len(vals) // 2] if len(vals) >= 3 else None
        return {"now_km": round(cur) if cur else None, "now_call": cur_call, "typical_km": round(typical) if typical else None,
                "days": len(vals)}

    def heard_calls(self, days: int = 30) -> dict:
        """Digikattavuutta varten: kutsukohtaisesti viimeksi kuultu digin toistamana (via) ja suoraan (src)."""
        db = self._reader()
        try:
            since = time.time() - max(1, min(KEEP_DAYS, days)) * 86400
            via = {c: {"n": n, "last": t} for c, n, t in db.execute(
                "SELECT via, COUNT(*), MAX(ts) FROM packets WHERE ts > ? AND direct = 0 AND via IS NOT NULL GROUP BY via", (since,))}
            direct = {c: {"n": n, "last": t} for c, n, t in db.execute(
                "SELECT src, COUNT(*), MAX(ts) FROM packets WHERE ts > ? AND direct = 1 GROUP BY src", (since,))}
            return {"via": via, "direct": direct}
        finally:
            db.close()

    def summary(self, period: str, home: tuple[float, float] | None, radio: str | None = None) -> dict:
        db = self._reader()
        try:
            return {**self._summary(db, period, home, radio), "radios": self._compare(db, period, home)}
        finally:
            db.close()

    def _compare(self, db, period: str, home) -> dict | None:
        """Radioiden vertailu: mitä kukin radio kuuli ja mitä kuuli vain se. Vertailu alkaa hetkestä, jolloin viimeisinkin radio
        kuuli ensimmäisen pakettinsa (30 vrk:n tiedoista), jotta myöhemmin lisätty radio ei näytä huonommalta."""
        conf = [(r["id"], r.get("name") or describe(r)) for r in self.all_radios()
                if r.get("enabled") and r["type"] not in CONTROL_ONLY]
        if len(conf) < 2:
            return None
        since, first = self._since(period), {}
        for rid, _ in conf:
            r = db.execute("SELECT ts FROM packets WHERE instr(radios, ?) > 0 ORDER BY ts LIMIT 1", (f",{rid},",)).fetchone()
            first[rid] = r[0] if r else None
        start = max([since, *(t for t in first.values() if t)])
        out = {rid: {"id": rid, "name": nm, "packets": 0, "direct": 0, "only": 0, "calls": set(), "far": None, "heard": first[rid] is not None}
               for rid, nm in conf}
        by_src: dict[str, set] = {}
        total = 0
        for src, radios, n, d in db.execute("SELECT src, radios, COUNT(*), SUM(direct) FROM packets WHERE ts >= ? AND radios IS NOT NULL "
                                            "GROUP BY src, radios", (start,)):
            ids = {x for x in radios.split(",") if x in out}
            if not ids:
                continue
            total += n
            by_src.setdefault(src, set()).update(ids)
            for rid in ids:
                o = out[rid]
                o["packets"] += n
                o["direct"] += d or 0
                o["calls"].add(src)
                if len(ids) == 1:
                    o["only"] += n
        if home:
            for src, la, lo, radios in db.execute("SELECT src, lat, lon, radios FROM packets WHERE ts >= ? AND radios IS NOT NULL AND direct = 1 "
                                                  "AND +lat IS NOT NULL GROUP BY src, radios, lat, lon", (start,)):
                k = km(home[0], home[1], la, lo)
                for rid in {x for x in radios.split(",") if x in out}:
                    if k < 1000 and (not out[rid]["far"] or k > out[rid]["far"]["km"]):         # yli 1000 km = virheellinen sijainti
                        out[rid]["far"] = {"call": src, "km": round(k, 1)}
        rows = []
        for o in out.values():
            mine = sorted(c for c in o.pop("calls") if by_src[c] == {o["id"]})
            rows.append({**o, "stations": sum(1 for ids in by_src.values() if o["id"] in ids), "only_calls": mine[:30], "only_n": len(mine)})
        return {"since": start if start > since + 60 else None, "packets": total, "rows": rows}

    def _summary(self, db, period: str, home, radio: str | None = None) -> dict:
        since = self._since(period)
        q = db.execute
        rc, ra = radio_cond(radio)
        total, direct, stations, with_pos = q(
            f"SELECT COUNT(*), SUM(direct), COUNT(DISTINCT src), SUM(lat IS NOT NULL) FROM packets WHERE ts > ?{rc}",
            (since, *ra)).fetchone()
        watched = self.watched(db)
        now = time.time()
        lim = int(self.cfg.get("silence_min", 60)) * 60

        def where(call):
            p = pos.get(call)
            if not p:
                return None, None, None
            return p[0], p[1], (round(km(home[0], home[1], p[0], p[1]), 1) if home else None)
        digis = []
        heard = q(f"SELECT via, COUNT(*), COUNT(DISTINCT src), MAX(ts) FROM packets "
                  f"WHERE ts > ? AND direct = 0{rc} GROUP BY via ORDER BY COUNT(*) DESC LIMIT 60", (since, *ra)).fetchall()
        pos = self.positions(db, {r[0] for r in heard} | set(watched))
        for call, n, st, last in heard:
            lat, lon, d = where(call)
            lh = last if radio else max(self.last_heard.get(call, last) or 0, self._last_activity(call) or 0) or None
            digis.append({"call": call, "packets": n, "stations": st, "last": lh, "lat": lat, "lon": lon, "km": d,
                          "alias": is_alias(call), "watched": call in watched, "self": self._own(call),
                          "silent": call in self.silent or (not radio and call in watched and now - lh > lim)})
        listed = {d["call"] for d in digis}
        for call, why in watched.items():          # seuratut, joita ei kuultu tällä jaksolla
            if call in listed:
                continue
            lat, lon, d = where(call)
            lh = self._last_activity(call)
            silent = lh is None or now - lh > lim          # hiljaisuus koskee kaikkia radioita, "viimeksi" valittua radiota
            if radio:
                lh = q(f"SELECT MAX(ts) FROM packets WHERE (via = ? OR src = ? AND direct = 1){rc}", (call, call, *ra)).fetchone()[0]
            digis.append({"call": call, "packets": 0, "stations": 0, "last": lh, "lat": lat, "lon": lon, "km": d,
                          "alias": False, "watched": True, "own": why == "oma", "self": self._own(call), "silent": silent})
        paths = [{"path": p or "", "count": n} for p, n in
                 q(f"SELECT path, COUNT(*) FROM packets WHERE ts > ?{rc} GROUP BY path ORDER BY COUNT(*) DESC LIMIT 25",
                   (since, *ra))]
        far = []
        if home:
            seen = {}
            for src, lat, lon, ts in q(f"SELECT src, lat, lon, MAX(ts) FROM packets WHERE ts > ? AND direct = 1 "
                                       f"AND +lat IS NOT NULL{rc} GROUP BY src", (since, *ra)):
                seen[src] = (round(km(home[0], home[1], lat, lon), 1), lat, lon, ts)
            far = [{"call": c, "km": v[0], "lat": v[1], "lon": v[2], "last": v[3]}
                   for c, v in sorted(seen.items(), key=lambda kv: -kv[1][0])[:10]]
        return {"period": period, "status": self.snapshot(), "home": list(home) if home else None,
                "totals": {"packets": total or 0, "direct": direct or 0, "via_digi": (total or 0) - (direct or 0),
                           "stations": stations or 0, "with_pos": with_pos or 0},
                "digis": digis, "paths": paths, "far": far}

    def cells(self, period: str, mode: str, via: str | None, res_km: float, home, radio: str | None = None) -> dict:
        since = self._since(period)
        lat0 = home[0] if home else 60.0
        dlat = res_km / 111.0
        dlon = res_km / (111.0 * max(0.2, math.cos(math.radians(lat0))))
        sql = "SELECT CAST(lat / ? AS INTEGER) - (lat < 0), CAST(lon / ? AS INTEGER) - (lon < 0), COUNT(*), " \
              "COUNT(DISTINCT src), SUM(direct) FROM packets WHERE ts > ? AND +lat IS NOT NULL"
        args: list = [dlat, dlon, since]
        hc, ha = heard_cond(mode, via, radio)
        sql += hc + " GROUP BY 1, 2"
        args += ha
        cells = [[round(i * dlat, 5), round(j * dlon, 5), n, st, d or 0]
                 for i, j, n, st, d in self._query(sql, args)]
        return {"dlat": dlat, "dlon": dlon, "cells": cells}

    def lora_radios(self) -> list[str]:
        return [r["id"] for r in self.cfg.get("radios") or [] if r.get("band") == "lora"]

    def stations(self, period: str, mode: str, via: str | None, home, trail_min: int = 0, radio: str | None = None) -> dict:
        """APRS-asemat-taso: radiolla kuultujen asemien viimeisin oma sijainti jaksolla."""
        since = self._since(period)
        hc, ha = heard_cond(mode, via, radio)
        cond, args = "ts > ?" + hc, [since, *ha]
        db = self._reader()
        try:
            stats = {src: (n, d or 0, last) for src, n, d, last in db.execute(
                f"SELECT src, COUNT(*), SUM(direct), MAX(ts) FROM packets WHERE {cond} GROUP BY src", args)}
            rows = db.execute(f"SELECT src, lat, lon, sym, via, direct, path, radios, MAX(ts) FROM packets "
                              f"WHERE {cond} AND +lat IS NOT NULL GROUP BY src", args).fetchall()
            # symboli voi puuttua uusimmasta paketista (vanhat rivit): viimeisin tunnettu symboli
            syms = {src: sym for src, sym, _ in db.execute(
                "SELECT src, sym, MAX(ts) FROM packets WHERE ts > ? AND sym IS NOT NULL GROUP BY src", (since,))} \
                if any(not r[3] for r in rows) else {}
            trails: dict[str, list] = {}
            if trail_min:                       # jälki: aseman omat sijainnit valitulta ajalta (aikajärjestyksessä)
                for src, lat, lon in db.execute(f"SELECT src, lat, lon FROM packets WHERE ts > ? AND +lat IS NOT NULL{hc} "
                                                f"ORDER BY ts LIMIT 100000", (time.time() - trail_min * 60, *ha)):
                    t = trails.setdefault(src, [])
                    if not t or t[-1] != [lat, lon]:
                        t.append([lat, lon])
        finally:
            db.close()
        out = []
        lora = self.lora_radios()
        for src, lat, lon, sym, v, direct, path, radios, ts in rows:
            n, nd, last = stats.get(src, (0, 0, ts))
            sym = sym or syms.get(src)
            out.append({"call": src, "lat": lat, "lon": lon, "sym": sym, "kind": symbol_kind(sym), "pos_time": ts,
                        "last": last, "packets": n, "direct": nd, "via": v, "via_direct": bool(direct), "path": path or "",
                        "km": round(km(home[0], home[1], lat, lon), 1) if home else None,
                        **({"lora": True} if lora and any(f",{i}," in (radios or "") for i in lora) else {}),
                        **({"trail": trails[src][-500:]} if trail_min and len(trails.get(src, [])) > 1 else {})})
        out.sort(key=lambda x: -x["last"])
        return {"stations": out[:2000]}

    def extra(self, layer: str, period: str, home, mode: str = "all", via: str | None = None, radio: str | None = None) -> dict:
        """Kartan lisätasot: wx (sääasemat), obj (objektit ja itemit), gate (iGaten välittämät), is (APRS-IS:n asemat ja objektit).
        Kun kartta on rajattu (suoraan / digin kautta / yksi digi / yksi radio), mukana on vain se, minkä oma radio on kuullut niin."""
        since = self._since(period)
        hc, ha = heard_cond(mode, via, radio)
        if hc and layer in ("gate", "is"):
            return {"items": []}
        kinds, sources = {"wx": (("wx",), None), "obj": (("obj",), ("rf", "gate")), "gate": (("sta",), ("gate",)),
                          "is": (("sta", "obj"), ("is",))}.get(layer, (None, None))
        if not kinds:
            return {"items": []}
        db = self._reader()
        try:
            cond, args = f"kind IN ({','.join('?' * len(kinds))}) AND ts > ?", [*kinds, since]
            if sources:
                cond += f" AND source IN ({','.join('?' * len(sources))})"
                args += list(sources)
            rows = db.execute(f"SELECT name, source, ts, lat, lon, sym, reporter, via, direct, data, alive, kind FROM extra "
                              f"WHERE {cond} ORDER BY ts DESC LIMIT 3000", args).fetchall()
            pos = self.positions(db, {r[0] for r in rows if r[3] is None}) if layer == "wx" else {}
            if hc:                                # kuullut asemat ja objektit suodattimen mukaan
                heard = {c for (c,) in db.execute(f"SELECT DISTINCT src FROM packets WHERE ts > ?{hc}", (since, *ha))}
                objs = {c for (c,) in db.execute(f"SELECT DISTINCT obj FROM packets WHERE ts > ? AND obj IS NOT NULL{hc}", (since, *ha))}
                known = {c for (c,) in db.execute("SELECT DISTINCT obj FROM packets WHERE ts > ? AND obj IS NOT NULL", (since,))}
        finally:
            db.close()
        if hc:
            def passes(name, source, reporter, v, direct):
                if source != "rf":
                    return False
                if layer == "wx" and not reporter:                  # sääasema itse; muuten sääobjekti
                    return name in heard
                if name in known:
                    return name in objs
                # ennen 0.51:tä kuultu objekti: viimeisimmän kuulemisen tapa
                return reporter in heard and not (mode == "direct" and not direct or mode == "digi" and direct or via and v != via)
            rows = [r for r in rows if passes(r[0], r[1], r[6], r[7], r[8])]
        rf = {r[0]: {"time": r[2], "via": r[7] or "", "direct": bool(r[8])} for r in rows if r[1] == "rf"}
        out, seen = [], set()
        for name, source, ts, lat, lon, sym, rep_, via, direct, data, alive, kind in rows:
            if kind == "obj" and not alive:
                if layer == "obj":                          # poistettu objekti ei peitä samannimistä asemaa
                    seen.add(name)
                continue
            if name in seen:
                continue
            seen.add(name)
            if lat is None and name in pos:
                lat, lon = pos[name]
            if lat is None:
                continue
            out.append({"name": name, "source": source, "time": ts, "lat": lat, "lon": lon, "sym": sym,
                        "kind": symbol_kind(sym), "reporter": rep_ or "", "via": via or "", "direct": bool(direct),
                        "data": json.loads(data) if data else None,
                        "km": round(km(home[0], home[1], lat, lon), 1) if home else None, **({"obj": True} if kind == "obj" else {}),
                        **({"rf": rf[name]} if source != "rf" and name in rf else {})})      # uusin tieto verkosta, mutta kuultu myös radiolla
        return {"items": out}

    def _query(self, sql, args):
        db = self._reader()
        try:
            return db.execute(sql, args).fetchall()
        finally:
            db.close()

    def close(self):
        self.desk.save()
        self.follow.save()
        self.rigprocs.stop_all()
        self._commit()
        try:
            self.db.close()
        except sqlite3.Error:
            pass
