"""Asennuksen tarkistus: koneen ja ulkoisten ohjelmien tila, jota selain ei itse näe.

Käyttöliittymä yhdistää nämä ohjelman tilasta (snapshot) laskettuihin tarkistuksiin. Jokainen kohta:
  {"id", "area", "ok": True | False | None, "t": teksti, "fix": korjausohje, "go": kohde käyttöliittymässä}
ok: True = kunnossa, False = vika, None = huomio. Kohta jätetään pois, jos ominaisuus ei ole käytössä.
Mitään ei lähetetä eteenpäin; kellon tarkistus lukee vain GitHubin vastauksen Date-otsakkeen.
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

CLOCK_URL = "https://api.github.com/"     # ohjelma käyttää GitHubia jo päivitysten tarkistukseen
CLOCK_TTL = 600
DISK_WARN = 500 * 1024 * 1024
DISK_BAD = 100 * 1024 * 1024
_clock: dict = {}


def _item(id_: str, area: str, ok, t: str, fix: str = "", go: str = "", **p) -> dict:
    """Tekstit suomenkielisinä avaimina ({x}-paikat p:ssä): käyttöliittymä kääntää ne valitulle kielelle."""
    return {"id": id_, "area": area, "ok": ok, "t": t, "fix": fix, "go": go, "p": {k: str(v) for k, v in p.items()}}


async def clock_offset(force: bool = False) -> dict:
    """Koneen kellon ero GitHubin palvelimen aikaan (sekunnin tarkkuus). {"offset": s} tai {"error": …}."""
    if not force and _clock and time.time() - _clock.get("at", 0) < CLOCK_TTL:
        return _clock
    t0 = time.time()
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=6)) as s:
            async with s.head(CLOCK_URL, allow_redirects=False) as r:
                t1 = time.time()
                date = r.headers.get("Date")
        if not date:
            raise ValueError("Date")
        srv = parsedate_to_datetime(date).timestamp()
        # Date on katkaistu alaspäin kokonaiseen sekuntiin: palvelimen aika on välillä [srv, srv+1)
        mid = (t0 + t1) / 2
        off = 0.0 if srv <= mid < srv + 1 else (mid - (srv + 0.5))
        res = {"offset": round(off, 1), "rtt": round(t1 - t0, 2), "at": time.time()}
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, TypeError) as e:
        res = {"error": str(e) or e.__class__.__name__, "at": time.time()}
    _clock.clear()
    _clock.update(res)
    return res


def _rigs_need_rigctld(wl_cfg: dict) -> bool:
    rigs = ((wl_cfg.get("radio") or {}).get("rigs")) or []
    return any((r or {}).get("kind") == "start" for r in rigs)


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
    # oma Direwolf (äänikorttiradio)
    rx = mon.cfg.get("aprsrx") or {}
    if rx.get("enabled") and any((r or {}).get("type") == "dw_audio" for r in rx.get("radios") or []):
        exe = direwolf.find_binary()
        out.append(_item("direwolf", "aprs", True, "Direwolf löytyi: {p}", p=exe) if exe else
                   _item("direwolf", "aprs", False, "Direwolf-ohjelmaa ei löytynyt.",
                         ("Asenna Direwolf (Linux: sudo apt install direwolf, Mac: brew install direwolf); "
                            "Windowsin asennuspaketissa se on mukana."), "#radioList"))
    # Winlink: Pat ja rigctld
    wl = mon.cfg.get("winlink") or {}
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
            from . import rigctl
            if not rigctl.find_rigctld():
                out.append(_item("rigctld", "winlink", False, "rigctld-ohjelmaa (Hamlib) ei löytynyt, joten radion ohjaus ei käynnisty.",
                                 ("Asenna Hamlib (Linux: sudo apt install libhamlib-utils, Mac: brew install hamlib, "
                                    "Windows: hamlib.github.io)."), "wl-radiocfg"))
            for rid, err in (W.rigprocs.errors or {}).items():
                if err and err != "no-rigctld":
                    out.append(_item(f"rig-{rid}", "winlink", False, "Radion ohjaus {r}: {e}", "", "wl-radiocfg", r=rid, e=err))
    return out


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
