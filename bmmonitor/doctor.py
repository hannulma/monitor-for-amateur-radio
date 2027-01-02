"""Asennuksen tarkistus: koneen ja ulkoisten ohjelmien tila, jota selain ei itse näe.

Käyttöliittymä yhdistää nämä ohjelman tilasta (snapshot) laskettuihin tarkistuksiin. Jokainen kohta:
  {"id", "area", "ok": True | False | None, "t": teksti, "fix": korjausohje, "go": kohde käyttöliittymässä}
ok: True = kunnossa, False = vika, None = huomio. Kohta jätetään pois, jos ominaisuus ei ole käytössä.
Mitään ei lähetetä eteenpäin; kellon tarkistus kysyy ajan NTP-palvelimelta (pool.ntp.org) tai, jos se on estetty,
lukee kolmen ohjelman muutenkin käyttämän palvelimen vastausten Date-otsakkeet.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
import time
from email.utils import parsedate_to_datetime
from pathlib import Path

import aiohttp

from . import direwolf, secret_store

log = logging.getLogger("bmmonitor.doctor")

CLOCK_TTL = 600
DISK_WARN = 500 * 1024 * 1024
DISK_BAD = 100 * 1024 * 1024
_clock: dict = {}


def _item(id_: str, area: str, ok, t: str, fix: str = "", go: str = "", **p) -> dict:
    """Tekstit suomenkielisinä avaimina ({x}-paikat p:ssä): käyttöliittymä kääntää ne valitulle kielelle."""
    return {"id": id_, "area": area, "ok": ok, "t": t, "fix": fix, "go": go, "p": {k: str(v) for k, v in p.items()}}


def estimate_offset(samples: list[tuple[float, float, float]]) -> float:
    """Kellon ero näytteistä (t0, t1, srv): pyyntö lähti t0, vastaus tuli t1 (koneen aikaa), ja palvelimen Date-otsake
    srv on katkaistu alaspäin sekuntiin, joten palvelimen aika oli välillä [srv, srv+1). Ero (kone − palvelin) on
    siis välillä [t0 − srv − 1, t1 − srv]. Näytteiden välien leikkaus; jos nolla on välissä, ero on 0. Muuten
    palautetaan lähin raja (varovainen arvio: kello on vähintään näin paljon väärässä)."""
    lo = max(t0 - srv - 1 for t0, _, srv in samples)
    hi = min(t1 - srv for _, t1, srv in samples)
    if lo > hi:                                  # ristiriitaiset näytteet: lyhimmän kiertoajan näyte
        t0, t1, srv = min(samples, key=lambda x: x[1] - x[0])
        lo, hi = t0 - srv - 1, t1 - srv
    if lo <= 0 <= hi:
        return 0.0
    return lo if lo > 0 else hi


NTP_HOSTS = ("pool.ntp.org", "time.cloudflare.com")
HTTP_CLOCK_URLS = ("https://api.github.com/", "https://api.brandmeister.network/", "https://api.open-meteo.com/")
NTP_DELTA = 2208988800                           # 1900-01-01 → 1970-01-01


class _NtpProto(asyncio.DatagramProtocol):
    def __init__(self, fut):
        self.fut = fut

    def datagram_received(self, data, addr):
        if not self.fut.done():
            self.fut.set_result((data, time.time()))

    def error_received(self, exc):
        if not self.fut.done():
            self.fut.set_exception(exc)


def ntp_parse(data: bytes, t1: float, t4: float) -> float:
    """SNTP-vastaus → kellon ero (kone − palvelin), RFC 4330: ((T2 − T1) + (T3 − T4)) / 2 palvelimen puolelta."""
    import struct
    if len(data) < 48 or (data[0] & 0x07) not in (4, 5) or data[1] == 0:      # tila server/broadcast, stratum > 0
        raise ValueError("NTP")
    t2 = struct.unpack("!I", data[32:36])[0] - NTP_DELTA + struct.unpack("!I", data[36:40])[0] / 2 ** 32
    t3 = struct.unpack("!I", data[40:44])[0] - NTP_DELTA + struct.unpack("!I", data[44:48])[0] / 2 ** 32
    return -((t2 - t1) + (t3 - t4)) / 2


async def ntp_offset(host: str, timeout: float = 3.0) -> float:
    loop = asyncio.get_running_loop()
    fut = loop.create_future()
    tr, _ = await loop.create_datagram_endpoint(lambda: _NtpProto(fut), remote_addr=(host, 123))
    try:
        t1 = time.time()
        tr.sendto(b"\x1b" + 47 * b"\0")            # LI 0, versio 3, tila 3 (asiakas)
        data, t4 = await asyncio.wait_for(fut, timeout)
        return ntp_parse(data, t1, t4)
    finally:
        tr.close()


async def http_offset(s, url: str) -> float:
    async with s.head(url, allow_redirects=False) as r:      # yhteyden avaus (nimipalvelu, TLS) ei mittaukseen
        await r.read()
    samples = []
    for _ in range(3):
        t0 = time.time()
        async with s.head(url, allow_redirects=False) as r:
            t1 = time.time()
            date = r.headers.get("Date")
            await r.read()
        if not date:
            raise ValueError("Date")
        samples.append((t0, t1, parsedate_to_datetime(date).timestamp()))
    return estimate_offset(samples)


async def clock_offset(force: bool = False) -> dict:
    """Koneen kellon ero. Ensisijaisesti NTP (pool.ntp.org tai time.cloudflare.com, millisekuntien tarkkuus).
    Jos NTP on estetty (UDP 123), HTTP-palvelimien Date-otsakkeista: kolmen palvelimen mediaani, koska yksittäisen
    palvelimen (esim. välimuistin) kello voi itsekin olla sekunteja väärässä. {"offset", "source"} tai {"error"}."""
    if not force and _clock and time.time() - _clock.get("at", 0) < CLOCK_TTL:
        return _clock
    res = None
    for h in NTP_HOSTS:
        try:
            res = {"offset": round(await ntp_offset(h), 2), "source": "ntp", "server": h, "at": time.time()}
            break
        except (OSError, asyncio.TimeoutError, ValueError) as e:
            log.debug("NTP %s: %s", h, e)
    if res is None:
        offs, err = [], ""
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
                for u in HTTP_CLOCK_URLS:
                    try:
                        offs.append(await http_offset(s, u))
                    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, TypeError) as e:
                        err = str(e) or e.__class__.__name__
        except (aiohttp.ClientError, OSError) as e:
            err = str(e) or e.__class__.__name__
        if offs:
            offs.sort()
            res = {"offset": round(offs[len(offs) // 2] if len(offs) % 2 else min(offs, key=abs), 1),
                   "source": "http", "n": len(offs), "at": time.time()}
        else:
            res = {"error": err or "?", "at": time.time()}
    _clock.clear()
    _clock.update(res)
    return res


def _rigs_need_rigctld(wl_cfg: dict) -> bool:
    rigs = ((wl_cfg.get("radio") or {}).get("rigs")) or []
    return any((r or {}).get("kind") == "start" for r in rigs)


def _no_rigctld(rx, winlink: bool) -> list[dict]:
    """Hamlib puuttuu, vaikka ohjelman pitäisi käynnistää rigctld: APRS-radiot, pelkkä radion ohjaus ja Winlink. Yksi kohta, koska
    asennus korjaa kaikki; linkki ensimmäiseen radioon, jota asia koskee."""
    from . import rigctl
    ids = [r["id"] for r in rx._rigs() if r.get("kind") == "start"] if rx is not None else []
    if not (ids or winlink) or rigctl.find_rigctld():
        return []
    r = next((x for x in rx.cfg.get("radios") or [] if x.get("id") == ids[0]), {}) if ids else {}
    return [_item("rigctld", ("dev" if r.get("type") == "rig" else "aprs") if ids else "winlink", False,
                  "rigctld-ohjelmaa (Hamlib) ei löytynyt, joten radion ohjaus ei käynnisty.",
                  ("Asenna Hamlib (Linux: sudo apt install libhamlib-utils, Mac: brew install hamlib, "
                     "Windows: hamlib.github.io)."), f"radio:{ids[0]}" if ids else "wl-radiocfg")]


def system_checks(mon, cfg_dir: Path) -> list[dict]:
    out = []
    # salasanavarasto
    if secret_store.available():
        out.append(_item("secrets", "base", True, "Salasanat ja avaimet tallennetaan käyttöjärjestelmän salasanavarastoon."))
    else:
        fix = ("Asenna ja käynnistä Secret Service -palvelu (esim. GNOME Keyring tai KWallet) ja käynnistä ohjelma uudelleen."
               if sys.platform.startswith("linux") else "Käynnistä ohjelma uudelleen; jos ongelma jatkuu, lähetä tukipaketti.")
        out.append(_item("secrets", "base", None,
                         "Käyttöjärjestelmän salasanavarasto ei ole käytettävissä: salasanat ja avaimet tallentuvat asetustiedostoon.",
                         fix))
    # asetuskansio ja levytila
    if not os.access(cfg_dir, os.W_OK):
        out.append(_item("cfgdir", "base", False, "Asetuskansioon ei voi kirjoittaa: {p}",
                         "Tarkista kansion käyttöoikeudet.", p=str(cfg_dir)))
    try:
        free = shutil.disk_usage(cfg_dir).free
    except OSError:
        free = None
    if free is not None and free < DISK_WARN:
        out.append(_item("disk", "base", False if free < DISK_BAD else None,
                         "Levytilaa on vähän: {n} Mt vapaana.",
                         "Vapauta levytilaa; ohjelman tietokannat ja ladatut kartat tarvitsevat tilaa.", n=int(free / 1024 / 1024)))
    # varmuuskopiot (Ohjelma → Varmuuskopiot)
    bk = getattr(mon, "backups", None)
    if bk is not None and bk.cfg.get("on"):
        e, d = bk.state.get("error"), bk.state.get("dir_error")
        if e:
            out.append(_item("backup", "base", False, "Varmuuskopio epäonnistui: {e}", "Tarkista levytila ja asetuskansion käyttöoikeudet.", "cfg-backup", e=e))
        elif d:
            out.append(_item("backup", "base", None, "Kopio omaan kansioon epäonnistui: {e}", "Tarkista, että levy tai verkkokansio on käytettävissä.", "cfg-backup", e=d))
        elif bk.state.get("last"):
            out.append(_item("backup", "base", True, "Asetuksista ja yhteyslokista on varmuuskopio."))
    # oma Direwolf (äänikorttiradio)
    rx = mon.cfg.get("aprsrx") or {}
    if rx.get("enabled") and any((r or {}).get("type") == "dw_audio" for r in rx.get("radios") or []):
        exe = direwolf.find_binary()
        out.append(_item("direwolf", "aprs", True, "Direwolf löytyi: {p}", p=exe) if exe else
                   _item("direwolf", "aprs", False, "Direwolf-ohjelmaa ei löytynyt.",
                         ("Asenna Direwolf (Linux: sudo apt install direwolf, Mac: brew install direwolf); "
                            "Windowsin asennuspaketissa se on mukana."), "#radioList"))
    # Winlink: Pat ja sen radion ohjaus
    wl, wl_rig = mon.cfg.get("winlink") or {}, False
    W = getattr(mon, "winlink", None)
    if wl.get("enabled") and W is not None and not W.demo:
        if not W.pat_path and not W.running:
            out.append(_item("pat", "winlink", False, "Winlink on päällä, mutta Pat-ohjelmaa ei löytynyt.",
                             "Asenna Pat osoitteesta getpat.io (Debian/Ubuntu: paketti pat-winlink) tai anna sen polku asetuksissa.",
                             "#wlPath"))
        elif not W.running:
            out.append(_item("pat", "winlink", False, "Pat ei vastaa osoitteessa {u}.",
                             "Käynnistä Pat (Winlink-välilehden Käynnistä Pat -painike tai pat http) tai tarkista osoite.",
                             "#wlUrl", u=wl.get("url") or ""))
        else:
            out.append(_item("pat", "winlink", True, "Pat vastaa ({v}).", v=W.version or W.mycall or ""))
        if _rigs_need_rigctld(wl):
            wl_rig = True
            for rid, err in (W.rigprocs.errors or {}).items():
                if err and err != "no-rigctld":
                    out.append(_item(f"rig-{rid}", "winlink", False, "Radion ohjaus {r}: {e}", "", "wl-radiocfg", r=rid, e=err))
    return out + _no_rigctld(getattr(mon, "aprsrx", None), wl_rig)


async def run(mon, cfg_dir: Path, force: bool = False) -> dict:
    items = await asyncio.to_thread(system_checks, mon, cfg_dir)
    ck = await clock_offset(force)
    if "offset" in ck:
        off = abs(ck["offset"])
        if off <= 2:
            items.append(_item("clock", "base", True, "Koneen kello on oikeassa ajassa (ero alle 2 s)."))
        else:
            items.append(_item("clock", "base", False if off > 10 else None,
                               "Koneen kello on {s} s väärässä.",
                               ("Ota käyttöön automaattinen ajan synkronointi (Windows: Asetukset → Aika; Mac: Päivämäärä ja aika; "
                                  "Linux: timedatectl set-ntp true). FT8 ja muut digitilat vaativat alle sekunnin tarkkuuden."), s=f"{ck['offset']:+.0f}"))
        items.append(_item("net", "base", True, "Internet-yhteys toimii."))
    else:
        items.append(_item("net", "base", False, "Internet-yhteyttä ei saatu ({e}).",
                           "Tarkista verkkoyhteys ja palomuuri; ohjelma tarvitsee yhteyden BrandMeisteriin, APRS-IS:ään ja muihin palveluihin.",
                           e=ck.get("error", "")))
    return {"ok": True, "items": items, "checked": time.time()}
