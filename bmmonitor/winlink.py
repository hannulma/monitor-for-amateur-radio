"""Winlink Pat-ohjelman kautta.

Winlink-protokollaa (CMS-tunnistautuminen, B2F, pakkaus) ei toteuteta itse: Pat (getpat.io, MIT) hoitaa sen ja
yhteydet (telnet, packet, ARDOP, VARA). Tämä moduuli käyttää Patin web-palvelimen HTTP-rajapintaa
(`pat http`, oletus localhost:8080), jota Patin oma käyttöliittymä käyttää:

  GET  /api/status                          yhteyden tila
  GET  /api/config                          mm. mycall (salasana peitetty)
  GET  /api/mailbox/{in|out|sent|archive}   viestilista (MID, Date, From{Addr}, To, Subject, Files, Unread)
  GET  /api/mailbox/{box}/{mid}             viesti tekstineen (Body)
  POST /api/mailbox/{box}/{mid}/read        {"Read": true}
  DELETE /api/mailbox/{box}/{mid}
  POST /api/mailbox/archive                 siirto, otsake X-Pat-SourcePath: /api/mailbox/in/{mid}
  POST /api/mailbox/out                     uusi viesti (to, cc, subject, body, date RFC3339)
  GET  /api/connect?url=<alias|url>          yhteys: lähettää lähtevät ja hakee saapuneet (palaa kun valmis)
  GET  /api/mailbox/{box}/{mid}/{tiedosto}   liite
  GET  /api/rmslist?prefix=X&force-download=true  gateway-lista (Pat hakee Winlinkin listan omalla avaimellaan ja
                                            tallentaa sen datakansioonsa rmslist.json; siitä luetaan raporttiajat)

Rajapinta on Patin sisäinen eikä virallisesti dokumentoitu; toteutus Pat 1.0:n mukaan. Patin rajapinnassa ei ole
tunnistautumista, joten Pat kuuntelee vain omaa konetta ja lähiverkon laitteet käyttävät sitä BM Monitorin kautta
(BM Monitorin käyttöoikeuksilla).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
from email.utils import parsedate_to_datetime
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

import aiohttp

from . import rigctl
from .i18n import tr

log = logging.getLogger("bmmonitor.winlink")

DEFAULT_WINLINK = {
    "enabled": False,
    "url": "http://localhost:8080",   # Patin web-palvelin
    "pat_path": "",                   # tyhjä = haetaan automaattisesti
    "connect": "telnet",              # Patin yhteysalias tai -osoite haulle
    "auto": False,                    # automaattinen postinhaku
    "interval": 60,                   # min
    "autostart": False,               # käynnistä Pat BM Monitorin mukana
    "notify": True,                   # työpöytäilmoitus uudesta viestistä
    "sms": False,                     # hälytys myös radioon (APRS → DMR)
    "gw_calls": [],                   # valvottavat omat gatewayt (OH2ABC-10 tai peruskutsu OH2ABC)
    "gw_interval": 60,                # min: Winlinkin gateway-listan haku
    "gw_hours": 4,                    # h: hälytys, jos gateway ei ole raportoinut näin pitkään
    "gw_notify": True,
    "gw_sms": False,
    "pos_precision": "loc6",          # sijaintiraportti: exact / loc6 / loc4 (lokaattoriruudun keskipiste)
    "pos_comment": "",
    "pos_auto": False,                # kerran vuorokaudessa lähteviin (lähtee seuraavalla haulla)
    "radio": {},                      # Winlinkin radioyhteydet (kirjoitetaan Pattiin), ks. DEFAULT_RADIO
    "log_qso": True,                  # radioyhteydet gatewayhin lokiin (Patin tapahtumaloki eventlog.json)
}
# Patin radiotyypit: BM Monitorin nimi → (Patin osoitteen alku, Patin asetusosio, gateway-listan moodi)
RADIO_TYPES = {
    "agwpe": ("ax25+agwpe", "agwpe", "packet"),
    "kenwood": ("ax25+serial-tnc", "serial-tnc", "packet"),
    "ardop": ("ardop", "ardop", "ardop"),
    "varahf": ("varahf", "varahf", "varahf"),
    "varafm": ("varafm", "varafm", "varafm"),
    "pactor": ("pactor", "pactor", "pactor"),
}
DEFAULT_MODEMS = {
    "agwpe": {"addr": "localhost:8000", "port": 0, "rig": ""},
    "kenwood": {"path": "", "baud": 9600, "hbaud": 1200, "rig": ""},
    "ardop": {"addr": "localhost:8515", "bw": 500, "rig": ""},
    "varahf": {"addr": "localhost:8300", "bw": 2300, "rig": ""},
    "varafm": {"addr": "localhost:8300", "rig": ""},
    "pactor": {"path": "", "baud": 57600, "rig": ""},
}
DEFAULT_RADIO = {"rigs": [], "modems": DEFAULT_MODEMS, "links": []}
POS_PRECISION = ("exact", "loc6", "loc4")
RIG_MAX, LINK_MAX = 3, 12
ALIAS_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")
TARGET_RE = re.compile(r"^[A-Z0-9]{3,7}(-[0-9]{1,2})?(/[A-Z0-9]{3,7}(-[0-9]{1,2})?){0,3}$")
BW = {"ardop": (200, 500, 1000, 2000), "varahf": (500, 2300, 2750)}
INTERVALS = (30, 60, 120, 240, 720)
GW_INTERVALS = (30, 60, 120, 240)
GW_HOURS = (3, 4, 6, 12, 24)        # gatewayt raportoivat tavallisesti 1–2 h välein
GW_MAX = 5
GW_CALL_RE = re.compile(r"^[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,4}(-[0-9]{1,2})?$")
GW_DOWN = ("late", "missing")
BOXES = ("in", "out", "sent", "archive")
MID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
POLL = 20                     # s: Patin tila ja postilaatikko
LIST_MAX = 100
CONNECT_TIMEOUT = 1800        # s: Patin yhteys palaa vasta istunnon jälkeen (HF: ARDOP/VARA voi kestää pitkään)
PAT_NAMES = ("pat-winlink", "pat")       # Debian/Ubuntu: pat-winlink; muut: pat


def pat_candidates() -> list[str]:
    """Tavalliset asennuspaikat PATH:n lisäksi."""
    if sys.platform == "win32":
        dirs = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")]
        return [os.path.join(d, "Pat", "pat.exe") for d in dirs if d]
    if sys.platform == "darwin":
        return ["/usr/local/bin/pat", "/opt/homebrew/bin/pat", "/Applications/Pat.app/Contents/MacOS/pat"]
    return ["/usr/bin/pat-winlink", "/usr/local/bin/pat", "/usr/bin/pat", os.path.expanduser("~/.local/bin/pat"),
            os.path.expanduser("~/go/bin/pat")]


def find_pat(custom: str = "") -> str:
    """Patin ohjelmatiedosto ("" = ei löydy). Ei aja ohjelmaa (nopea, käytetään myös käynnistyksessä)."""
    if custom:
        return custom if os.path.isfile(custom) else ""
    for n in PAT_NAMES:
        p = shutil.which(n)
        if p:
            return p
    for p in pat_candidates():
        if os.path.isfile(p):
            return p
    return ""


def pat_version(path: str) -> str:
    """'Pat v1.0.1 (…)' → 'v1.0.1'; "" jos ohjelma ei ole Pat (Debianissa toinen 'pat'-niminen ohjelma)."""
    try:
        kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        r = subprocess.run([path, "version"], capture_output=True, text=True, timeout=8, **kw)
        m = re.search(r"\bPat (v?[\w.\-]+)", (r.stdout or "") + (r.stderr or ""))
        return m.group(1) if m else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def is_local_url(url: str) -> bool:
    h = (urlparse(url).hostname or "").lower()
    return h in ("localhost", "127.0.0.1", "::1")


def pat_link(url: str) -> dict:
    """Avaa Pat -linkin osat sivulle: vain oman koneen osoite, portti numerona ja skeema http/https.
    Sivu kokoaa linkin näistä kiinteistä vaihtoehdoista (ei käytä asetusten tekstiä sellaisenaan)."""
    p = urlparse(url or "")
    host = (p.hostname or "").lower()
    try:
        port = int(p.port or (443 if p.scheme == "https" else 80))
    except ValueError:
        port = 0
    if host not in ("localhost", "127.0.0.1", "::1") or p.scheme not in ("http", "https") or not 0 < port < 65536:
        return {"pat_host": "", "pat_port": 0, "pat_https": False}
    return {"pat_host": host, "pat_port": port, "pat_https": p.scheme == "https"}


def normalize_winlink(new: dict, old: dict) -> dict:
    out = {**DEFAULT_WINLINK, **(old or {})}
    for k in ("enabled", "auto", "autostart", "notify", "sms", "gw_notify", "gw_sms", "log_qso"):
        if k in new:
            out[k] = bool(new[k])
    if "url" in new:
        u = str(new["url"] or "").strip().rstrip("/") or DEFAULT_WINLINK["url"]
        p = urlparse(u)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise ValueError(tr("Virheellinen osoite: {x}", x=u))
        out["url"] = u
    if "pat_path" in new:
        out["pat_path"] = str(new["pat_path"] or "").strip()
    if "connect" in new:
        c = str(new["connect"] or "").strip() or "telnet"
        if len(c) > 200 or any(ch in c for ch in "\r\n"):
            raise ValueError(tr("Virheellinen arvo: {x}", x=c[:40]))
        out["connect"] = c
    if "interval" in new:
        try:
            v = int(new["interval"])
        except (TypeError, ValueError):
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["interval"])) from None
        if v not in INTERVALS:
            raise ValueError(tr("Virheellinen valinta"))
        out["interval"] = v
    for k, allowed in (("gw_interval", GW_INTERVALS), ("gw_hours", GW_HOURS)):
        if k in new:
            try:
                v = int(new[k])
            except (TypeError, ValueError):
                raise ValueError(tr("Virheellinen arvo: {x}", x=new[k])) from None
            if v not in allowed:
                raise ValueError(tr("Virheellinen valinta"))
            out[k] = v
    if "gw_calls" in new:
        out["gw_calls"] = normalize_gw_calls(new["gw_calls"])
    if "pos_auto" in new:
        out["pos_auto"] = bool(new["pos_auto"])
    if "pos_precision" in new:
        if new["pos_precision"] not in POS_PRECISION:
            raise ValueError(tr("Virheellinen valinta"))
        out["pos_precision"] = new["pos_precision"]
    if "pos_comment" in new:
        c = re.sub(r"[\r\n]+", " ", str(new["pos_comment"] or "")).strip()
        if len(c) > 80:
            raise ValueError(tr("Kommentti on liian pitkä (enintään {n} merkkiä)", n=80))
        out["pos_comment"] = c
    if "radio" in new:
        out["radio"] = normalize_radio(new["radio"] or {}, out.get("radio") or {})
    elif not out.get("radio"):
        out["radio"] = normalize_radio({}, {})
    return out


def pat_data_dir() -> Path:
    """Patin datakansio (adrg/xdg DataHome + /pat): siellä gateway-listan välimuisti rmslist*.json."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "pat"


def pat_state_dir() -> Path:
    """Patin tilakansio (adrg/xdg StateHome + /pat): tapahtumaloki eventlog.json (Pat 0.16+)."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(base) / "pat"


def eventlog_path() -> Path | None:
    """Patin tapahtumaloki: uudempi tilakansio ensin, sitten vanhempien versioiden datakansio."""
    for d in (pat_state_dir(), pat_data_dir()):
        f = d / "eventlog.json"
        if f.is_file():
            return f
    return None


# Patin yhteyden verkko (net.Addr.Network) / osoitteen alku → ADIF MODE, SUBMODE
RF_NETWORKS = {"ardop": ("ARDOP", ""), "ax.25": ("PKT", ""), "ax25": ("PKT", ""), "pactor": ("PAC", ""),
               "varahf": ("DYNAMIC", "VARA HF"), "varafm": ("DYNAMIC", "VARA FM 1200")}


def _scheme(op: str, aliases: dict) -> str:
    """'connect varahf:///OH2X?freq=…' tai 'connect alias' → osoitteen alku (varahf, ardop, ax25-agwpe …)."""
    target = str(op or "").split(" ", 1)[1].strip() if " " in str(op or "") else ""
    if not target:
        return ""
    return (aliases.get(target) or transport(target) or "").lower()


def _count(v) -> int:
    if isinstance(v, (list, tuple, dict)):
        return len(v)
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def session_mode(network: str, scheme: str, freq_hz: float | None) -> tuple[str, str] | None:
    """Radioyhteyden ADIF-tila; None = internet (telnet) tai tuntematon."""
    sch = scheme.split("+")[0].split("-")[0]
    if sch in RF_NETWORKS:
        return RF_NETWORKS[sch]
    n = (network or "").lower()
    if n == "vara":
        return RF_NETWORKS["varafm" if freq_hz and freq_hz >= 30e6 else "varahf"]
    return RF_NETWORKS.get(n)


def parse_eventlog(lines: list[str], aliases: dict | None = None) -> list[dict]:
    """Patin tapahtumalokin rivit (JSON per rivi) → onnistuneet radioyhteydet gatewayhin.
    'connect'-tapahtuma tuo taajuuden ja osoitteen, sitä seuraava 'exchange' kutsun, ajat ja viestimäärät."""
    out, last_conn = [], {}
    for ln in lines:
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        if e.get("what") == "connect":
            f = e.get("freq")
            hz = f.get("hz") if isinstance(f, dict) else f
            try:
                hz = float(hz) if hz else None
            except (TypeError, ValueError):
                hz = None
            last_conn = {"hz": hz, "scheme": _scheme(e.get("operation"), aliases or {})} if e.get("success") else {}
        elif e.get("what") == "exchange":
            conn, last_conn = last_conn, {}
            if not e.get("success"):
                continue
            mode = session_mode(str(e.get("network") or ""), conn.get("scheme", ""), conn.get("hz"))
            call = base_call(str(e.get("targetcall") or ""))
            try:
                start, end = int(e.get("start") or 0), int(e.get("end") or 0)
            except (TypeError, ValueError):
                continue
            if not mode or not call or not start:
                continue
            out.append({"call": call, "ssid_call": str(e.get("targetcall") or "").upper(), "start": start,
                        "end": max(end, start), "hz": conn.get("hz"), "mode": mode[0], "submode": mode[1],
                        "mycall": base_call(str(e.get("mycall") or "")), "sent": _count(e.get("sent")),
                        "received": _count(e.get("received"))})
    return out


def session_adif(x: dict) -> dict:
    """Radioyhteys ADIF-tietueeksi (QsoLog.add_adif)."""
    t0, t1 = datetime.fromtimestamp(x["start"], timezone.utc), datetime.fromtimestamp(x["end"], timezone.utc)
    rec = {"CALL": x["call"], "QSO_DATE": t0.strftime("%Y%m%d"), "TIME_ON": t0.strftime("%H%M%S"),
           "QSO_DATE_OFF": t1.strftime("%Y%m%d"), "TIME_OFF": t1.strftime("%H%M%S"), "MODE": x["mode"],
           "COMMENT": f"Winlink {x['ssid_call']}: {x['sent']} sent, {x['received']} received"}
    if x.get("submode"):
        rec["SUBMODE"] = x["submode"]
    if x.get("hz"):
        rec["FREQ"] = f"{x['hz'] / 1e6:.6f}"
    if x.get("mycall"):
        rec["STATION_CALLSIGN"] = x["mycall"]
    return rec


def base_call(call: str) -> str:
    return str(call or "").upper().split("-", 1)[0]


def winlink_address(call: str) -> str:
    b = base_call(call)
    return f"{b}@winlink.org" if b else ""


def read_gateway_cache(max_age: float = 900) -> dict:
    """Patin tallentama Winlinkin gateway-lista (raaka API-vastaus) → {kutsu: {"last": epoch, "hours": int}}.
    {} jos tiedostoa ei ole tai se on vanha (Pat toisella koneella tms.)."""
    d = pat_data_dir()
    try:
        files = sorted(d.glob("rmslist*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    except OSError:
        return {}
    if not files or time.time() - files[0].stat().st_mtime > max_age:
        return {}
    try:
        data = json.loads(files[0].read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for g in data.get("Gateways") or []:
        if not isinstance(g, dict):
            continue
        last = None
        try:
            last = parsedate_to_datetime(str(g.get("LastStatus") or "")).timestamp()
        except (TypeError, ValueError, IndexError):
            m = re.search(r"/Date\((\d+)", str(g.get("Timestamp") or ""))
            last = int(m.group(1)) / 1000 if m else None
        out[str(g.get("Callsign") or "").upper()] = {"last": last, "hours": g.get("HoursSinceStatus")}
    return out


def normalize_gw_calls(v) -> list[str]:
    items = v if isinstance(v, list) else re.split(r"[\s,;]+", str(v or ""))
    out = []
    for c in items:
        c = str(c or "").strip().upper()
        if not c:
            continue
        if not GW_CALL_RE.match(c):
            raise ValueError(tr("Virheellinen kutsu: {x}", x=c[:20]))
        if c not in out:
            out.append(c)
    if len(out) > GW_MAX:
        raise ValueError(tr("Enintään {n} gatewayta", n=GW_MAX))
    return out


def _freq(f) -> int:
    if isinstance(f, dict):
        f = f.get("hz")
    try:
        return int(float(f or 0))
    except (TypeError, ValueError):
        return 0


def _bad(x) -> ValueError:
    return ValueError(tr("Virheellinen arvo: {x}", x=str(x)[:40]))


def _int(v, lo: int, hi: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise _bad(v) from None
    if not lo <= n <= hi:
        raise _bad(v)
    return n


def _addr(v) -> str:
    a = str(v or "").strip()
    if not rigctl.valid_addr(a):
        raise ValueError(tr("Virheellinen osoite: {x}", x=a[:40] or "-"))
    return a


def _path(v) -> str:
    p = str(v or "").strip()
    if len(p) > 200 or any(ch in p for ch in "\r\n\0"):
        raise _bad(p)
    return p


def normalize_radio(new: dict, old: dict) -> dict:
    """Winlinkin radioyhteyksien asetukset (radiot, modeemit, yhteydet) – tarkistus ennen tallennusta."""
    old = old or {}
    out = {"rigs": [dict(r) for r in old.get("rigs") or []],
           "modems": {k: {**v, **((old.get("modems") or {}).get(k) or {})} for k, v in DEFAULT_MODEMS.items()},
           "links": [dict(x) for x in old.get("links") or []]}
    if "rigs" in new:
        rigs = []
        for i, r in enumerate((new.get("rigs") or [])[:RIG_MAX + 1]):
            if not isinstance(r, dict):
                raise _bad(r)
            kind = r.get("kind") or "rigctld"
            rid = str(r.get("id") or f"r{i + 1}")
            if not re.fullmatch(r"r[0-9]{1,2}", rid) or any(x["id"] == rid for x in rigs):
                rid = next(f"r{n}" for n in range(1, 99) if not any(x["id"] == f"r{n}" for x in rigs))
            name = str(r.get("name") or "").strip()[:20] or tr("Radio {n}", n=i + 1)
            item = {"id": rid, "name": name, "kind": kind}
            if kind == "rigctld":
                item["addr"] = _addr(r.get("addr"))
            elif kind == "start":
                item["model"] = _int(r.get("model"), 1, 999999)
                item["port"] = _path(r.get("port"))
                if not item["port"]:
                    raise ValueError(tr("CAT-portti puuttuu: {n}", n=name))
                item["speed"] = _int(r.get("speed") or 0, 0, 115200)
                if item["speed"] not in rigctl.SPEEDS:
                    raise _bad(item["speed"])
            else:
                raise _bad(kind)
            rigs.append(item)
        if len(rigs) > RIG_MAX:
            raise ValueError(tr("Enintään {n} radiota", n=RIG_MAX))
        out["rigs"] = rigs
    rig_ids = {r["id"] for r in out["rigs"]}
    if "modems" in new:
        for t, m in (new.get("modems") or {}).items():
            if t not in DEFAULT_MODEMS or not isinstance(m, dict):
                raise _bad(t)
            cur = out["modems"][t]
            if "addr" in m and "addr" in cur:
                cur["addr"] = _addr(m["addr"])
            if "path" in m and "path" in cur:
                cur["path"] = _path(m["path"])
            if "port" in m and t == "agwpe":
                cur["port"] = _int(m["port"], 0, 3)
            if "baud" in m and "baud" in cur:
                cur["baud"] = _int(m["baud"], 1200, 115200)
            if "hbaud" in m and t == "kenwood":
                cur["hbaud"] = _int(m["hbaud"], 1200, 9600)
                if cur["hbaud"] not in (1200, 9600):
                    raise _bad(cur["hbaud"])
            if "bw" in m and t in BW:
                cur["bw"] = _int(m["bw"], 0, 3000)
                if cur["bw"] not in BW[t]:
                    raise _bad(cur["bw"])
            if "rig" in m:
                cur["rig"] = str(m["rig"] or "")
    for m in out["modems"].values():
        if m.get("rig") and m["rig"] not in rig_ids:
            m["rig"] = ""
    if "links" in new:
        links, names = [], set()
        for x in (new.get("links") or [])[:LINK_MAX + 1]:
            if not isinstance(x, dict):
                raise _bad(x)
            name = str(x.get("name") or "").strip().lower()
            if not ALIAS_RE.match(name) or name == "telnet":
                raise ValueError(tr("Virheellinen yhteyden nimi: {x}", x=name[:24] or "-"))
            if name in names:
                raise ValueError(tr("Yhteyden nimi on jo käytössä: {x}", x=name))
            names.add(name)
            t = x.get("type")
            if t not in RADIO_TYPES:
                raise _bad(t)
            target = str(x.get("target") or "").strip().upper().replace(" ", "")
            if not TARGET_RE.match(target):
                raise ValueError(tr("Virheellinen kutsu: {x}", x=target[:20] or "-"))
            khz = x.get("khz")
            if khz in (None, ""):
                khz = None
            else:
                try:
                    khz = round(float(str(khz).replace(",", ".")), 1)
                except ValueError:
                    raise _bad(khz) from None
                if not 1800 <= khz <= 450000:
                    raise _bad(khz)
            links.append({"name": name, "type": t, "target": target, "khz": khz})
        if len(links) > LINK_MAX:
            raise ValueError(tr("Enintään {n} yhteyttä", n=LINK_MAX))
        out["links"] = links
    # tarkistukset, jotka koskevat kokonaisuutta
    used = {x["type"] for x in out["links"]}
    for x in out["links"]:
        if x["khz"] and not out["modems"][x["type"]].get("rig"):
            raise ValueError(tr("Yhteys {n}: taajuus vaatii radion ohjauksen ({t})", n=x["name"], t=x["type"]))
    for t in used & {"kenwood", "pactor"}:
        if not out["modems"][t]["path"]:
            raise ValueError(tr("Sarjaportti puuttuu: {t}", t=t))
    if {"agwpe", "kenwood"} <= used and out["modems"]["agwpe"]["rig"] != out["modems"]["kenwood"]["rig"]:
        raise ValueError(tr("Packet-yhteyksillä (AGWPE ja Kenwood) on Patissa sama radion ohjaus"))
    return out


def link_url(link: dict, modems: dict) -> str:
    """Patin yhteysosoite: ax25+agwpe:///OH2ABC-10?freq=144825"""
    scheme = RADIO_TYPES[link["type"]][0]
    u = f"{scheme}:///{link['target']}"
    params = []
    if link.get("khz"):
        k = link["khz"]
        params.append("freq=" + (str(int(k)) if float(k).is_integer() else f"{k:.1f}"))
    return u + ("?" + "&".join(params) if params else "")


def rig_addr(rig: dict, rigs: list[dict]) -> str:
    if rig.get("kind") == "start":
        idx = next((i for i, r in enumerate(rigs) if r["id"] == rig["id"]), 0)
        return f"localhost:{rigctl.RIG_PORT_BASE + idx}"
    return rig.get("addr") or ""


def pat_config_apply(conf: dict, radio: dict, managed: list[str]) -> tuple[dict, list[str]]:
    """Kirjoittaa BM Monitorin radioyhteydet Patin asetuksiin (GET /api/config -vastaus) → (uusi, hallitut aliakset).
    Käyttäjän omiin aliaksiin ja hamlib-radioihin ei kosketa; BM Monitorin radiot ovat nimellä bmm-<id>."""
    c = json.loads(json.dumps(conf))
    aliases = c.setdefault("connect_aliases", {}) or {}
    c["connect_aliases"] = aliases
    for n in managed:
        aliases.pop(n, None)
    new_names = []
    for x in radio.get("links") or []:
        if x["name"] in aliases:
            raise ValueError(tr("Patissa on jo oma yhteys nimeltä {n} – vaihda nimi", n=x["name"]))
        aliases[x["name"]] = link_url(x, radio["modems"])
        new_names.append(x["name"])
    rigs = c.setdefault("hamlib_rigs", {}) or {}
    c["hamlib_rigs"] = rigs
    for k in [k for k in rigs if k.startswith("bmm-")]:
        del rigs[k]
    by_id = {r["id"]: r for r in radio.get("rigs") or []}
    used = {x["type"] for x in radio.get("links") or []}

    def rigref(t):
        rid = radio["modems"][t].get("rig") or ""
        if rid and rid in by_id:
            rigs["bmm-" + rid] = {"network": "tcp", "address": rig_addr(by_id[rid], radio["rigs"]), "VFO": ""}
            return "bmm-" + rid
        return ""
    m = radio["modems"]
    for t in used:
        r = rigref(t)
        if t == "agwpe":
            c["agwpe"] = {**(c.get("agwpe") or {}), "addr": m[t]["addr"], "radio_port": m[t]["port"]}
            c.setdefault("ax25", {})["rig"] = r
        elif t == "kenwood":
            c["serial-tnc"] = {**(c.get("serial-tnc") or {}), "path": m[t]["path"], "serial_baud": m[t]["baud"],
                               "hbaud": m[t]["hbaud"], "type": "kenwood"}
            c.setdefault("ax25", {})["rig"] = r
        elif t == "ardop":
            c["ardop"] = {**(c.get("ardop") or {}), "addr": m[t]["addr"],
                          "arq_bandwidth": {"Forced": False, "Max": m[t]["bw"]}, "rig": r}
        elif t == "varahf":
            c["varahf"] = {**(c.get("varahf") or {}), "addr": m[t]["addr"], "bandwidth": m[t]["bw"], "rig": r}
        elif t == "varafm":
            c["varafm"] = {**(c.get("varafm") or {}), "addr": m[t]["addr"], "rig": r}
        elif t == "pactor":
            c["pactor"] = {**(c.get("pactor") or {}), "path": m[t]["path"], "baudrate": m[t]["baud"], "rig": r}
    return c, new_names


def pos_coords(lat: float, lon: float, precision: str) -> tuple[float, float]:
    """Sijaintiraportin tarkkuus: tarkka tai lokaattoriruudun keskipiste (6 merkkiä ~ 5 × 4,6 km, 4 merkkiä ~ 110 km)."""
    from .services import latlon_to_locator, locator_to_latlon
    if precision == "exact":
        return round(lat, 4), round(lon, 4)
    loc = latlon_to_locator(lat, lon)[: 4 if precision == "loc4" else 6]
    return locator_to_latlon(loc)


def transport(url: str) -> str:
    """Patin yhteysosoitteen siirtotapa: 'telnet://…' → telnet, 'ax25-agwpe:///…' → ax25-agwpe."""
    u = str(url or "").strip()
    return u.split(":", 1)[0].lower() if "://" in u or u.startswith(("ax25", "ardop", "varahf", "varafm", "pactor")) else ""


def addr(a) -> str:
    """Patin osoite {"Proto": "SMTP", "Addr": "x@y"} → teksti."""
    if isinstance(a, dict):
        return str(a.get("Addr") or "")
    return str(a or "")


def msg_head(m: dict) -> dict:
    """Patin viesti → listan rivi (ei tekstiä)."""
    files = m.get("Files") or []
    return {"mid": str(m.get("MID") or ""), "date": m.get("Date") or "", "from": addr(m.get("From")),
            "to": [addr(a) for a in (m.get("To") or [])], "cc": [addr(a) for a in (m.get("Cc") or [])],
            "subject": str(m.get("Subject") or ""), "unread": bool(m.get("Unread")),
            "files": [{"name": str(f.get("Name") or ""), "size": int(f.get("Size") or 0)} for f in files if isinstance(f, dict)],
            "p2p": bool(m.get("P2POnly"))}


class PatError(Exception):
    pass


class Winlink:
    def __init__(self, mon, state_path: Path, demo: bool = False):
        self.mon = mon
        self.state_path = state_path
        self.demo = demo
        self.pat_path = ""
        self.version = ""
        self.found_checked = 0.0
        self.running = False
        self.mycall = ""
        self.connected = False      # Pat on yhteydessä (istunto käynnissä)
        self.busy = False           # BM Monitorin käynnistämä haku käynnissä
        self.error = ""
        self.last_fetch = 0.0
        self.last_result = ""
        self.boxes: dict[str, list] = {b: [] for b in BOXES}
        self.cfg_at = 0.0
        self.aliases: dict[str, str] = {}      # Patin yhteysaliakset: nimi → siirtotapa (ei osoitteita: voivat sisältää salasanan)
        self.seen: set[str] = set()
        self.primed = False
        self.gw: dict[str, dict] = {}         # gateway-valvonta: kutsu → tila
        self.gw_prev: dict[str, str] = {}     # edellinen tila (säilyy uudelleenkäynnistyksen yli)
        self.gw_checked = 0.0
        self.gw_error = ""
        self.gw_busy = False
        self._gw_cfg: list[str] = []
        self.pat_managed: list[str] = []     # BM Monitorin Pattiin kirjoittamat yhteysaliakset
        self.radio_applied = ""              # viimeksi Pattiin kirjoitetut radioasetukset (JSON)
        self.radio_msg = ""
        self.pos_last = 0.0
        self.pos_msg = ""
        self.rigprocs = rigctl.RigProcesses(state_path.parent)
        self.started_proc: subprocess.Popen | None = None
        self.start_msg = ""
        self._wake = asyncio.Event()
        self.ev_pos: dict[str, int] = {}       # Patin tapahtumalokin luettu kohta (tavua)
        self.logged = 0                        # tällä käynnistyskerralla lokiin kirjatut radioyhteydet
        self.last_logged: dict | None = None
        self._load()
        self._gw_cfg = list(self.cfg.get("gw_calls") or [])
        if demo:
            self._demo_init()

    # ---------------- asetukset ja tila ----------------
    @property
    def cfg(self) -> dict:
        return self.mon.cfg["winlink"]

    def _load(self):
        try:
            d = json.loads(self.state_path.read_text("utf-8"))
            self.seen = set(d.get("seen") or [])
            self.last_fetch = float(d.get("last_fetch") or 0)
            self.last_result = str(d.get("last_result") or "")
            self.primed = bool(d.get("primed"))
            self.gw_prev = {str(k): str(v) for k, v in (d.get("gw_prev") or {}).items()}
            self.pat_managed = [str(x) for x in d.get("pat_managed") or []]
            self.radio_applied = str(d.get("radio_applied") or "")
            self.pos_last = float(d.get("pos_last") or 0)
            self.ev_pos = {str(k): int(v) for k, v in (d.get("ev_pos") or {}).items()}
        except (OSError, ValueError, TypeError):
            pass

    def _save(self):
        try:
            self.state_path.write_text(json.dumps({"seen": sorted(self.seen)[-2000:], "last_fetch": self.last_fetch,
                                                   "last_result": self.last_result, "primed": self.primed,
                                                   "gw_prev": self.gw_prev, "pat_managed": self.pat_managed,
                                                   "radio_applied": self.radio_applied, "pos_last": self.pos_last,
                                                   "ev_pos": self.ev_pos}),
                                       "utf-8")
        except OSError as e:
            log.warning("Winlink-tilan tallennus: %s", e)

    def detect(self, force: bool = False):
        """Pat asennettu? Versio ajetaan harvoin (ohjelma käynnistetään)."""
        if self.demo:
            return
        if not force and time.time() - self.found_checked < 600:
            return
        self.found_checked = time.time()
        p = find_pat(self.cfg.get("pat_path") or "")
        if p != self.pat_path or force:
            self.pat_path = p
            self.version = pat_version(p) if p else ""
            if p and not self.version:     # 'pat'-niminen muu ohjelma
                log.info("Ohjelma %s ei ole Pat", p)
                self.pat_path = ""
        self.mon.touch()

    def reconfigure(self):
        self.found_checked = 0
        self.cfg_at = 0
        calls = list(self.cfg.get("gw_calls") or [])
        if calls != self._gw_cfg:           # valvottavat muuttuivat → tarkistus heti
            self._gw_cfg = calls
            self.gw = {}
            self.gw_checked = 0
        self._wake.set()

    def snapshot(self) -> dict:
        unread = sum(1 for m in self.boxes["in"] if m["unread"])
        nxt = self.last_fetch + int(self.cfg.get("interval") or 60) * 60 if self.cfg.get("auto") and self.last_fetch else None
        return {"found": bool(self.pat_path), "path": self.pat_path, "version": self.version, "running": self.running,
                "mycall": self.mycall, "address": winlink_address(self.mycall), "connected": self.connected, "busy": self.busy, "error": self.error,
                "last_fetch": self.last_fetch or None, "last_result": self.last_result, "next_fetch": nxt,
                "start_msg": self.start_msg, "unread": unread, "local": is_local_url(self.cfg["url"]),
                **pat_link(self.cfg["url"]),
                "aliases": [{"name": k, "via": v} for k, v in sorted(self.aliases.items())],
                "connect_via": self.via(self.cfg.get("connect") or "telnet"),
                "auto_radio": bool(self.cfg.get("auto")) and self.via(self.cfg.get("connect") or "telnet") not in ("telnet", ""),
                "counts": {b: len(self.boxes[b]) for b in BOXES},
                "logged": {"n": self.logged, "last": self.last_logged, "file": bool(eventlog_path()) if not self.demo else True},
                "pos": {"last": self.pos_last or None, "msg": self.pos_msg, "home": bool(self._home())},
                "radio": {"applied": self.radio_applied == self._radio_json(), "msg": self.radio_msg,
                          "rigctld": bool(self._rigctld_path()),
                          "rigs": {r["id"]: {"running": self.rigprocs.running(r["id"]), "error": self.rigprocs.errors.get(r["id"], ""),
                                             "addr": rig_addr(r, self._radio()["rigs"])} for r in self._radio()["rigs"]}},
                "gw": {"items": [self.gw[k] for k in self.gw], "checked": self.gw_checked or None, "error": self.gw_error,
                       "busy": self.gw_busy,
                       "next": (self.gw_checked + int(self.cfg.get("gw_interval") or 60) * 60) if self.gw_checked else None},
                **{b: [{k: v for k, v in m.items() if k != "body"} for m in self.boxes[b][:LIST_MAX]] for b in BOXES},
                "demo": self.demo}

    # ---------------- Patin rajapinta ----------------
    async def _req(self, method: str, path: str, *, timeout: float = 10, data=None, json_body=None,
                   headers=None, raw: bool = False):
        if self.demo:
            raise PatError("demo")
        url = self.cfg["url"].rstrip("/") + path
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as s:
                async with s.request(method, url, data=data, json=json_body, headers=headers) as r:
                    body = await r.read()
                    if r.status >= 400:
                        raise PatError(body.decode("utf-8", "replace").strip()[:200] or f"HTTP {r.status}")
                    if raw:
                        return body, r.headers.get("Content-Type", "application/octet-stream")
                    txt = body.decode("utf-8", "replace")
                    try:
                        return json.loads(txt) if txt.strip() else None
                    except ValueError:
                        return txt
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
            raise PatError(str(e) or e.__class__.__name__) from None

    async def refresh(self):
        """Tila ja postilaatikot Patista; uusien viestien hälytys."""
        if self.demo:
            return
        try:
            st = await self._req("GET", "/api/status", timeout=5)
            self.connected = bool((st or {}).get("connected") or (st or {}).get("dialing"))
            if not self.mycall or time.time() - self.cfg_at > 300:      # Patin asetukset voivat muuttua
                self.cfg_at = time.time()
                c = await self._req("GET", "/api/config", timeout=5)
                self.mycall = str((c or {}).get("mycall") or "").upper()
                try:
                    al = await self._req("GET", "/api/config/connect_aliases", timeout=5)
                    self.aliases = {str(k): transport(v) for k, v in (al or {}).items()} if isinstance(al, dict) else {}
                except PatError:
                    self.aliases = {}
            for b in BOXES:
                lst = await self._req("GET", f"/api/mailbox/{b}", timeout=10)
                self.boxes[b] = [msg_head(m) for m in (lst or []) if isinstance(m, dict)]
            if not self.running:
                log.info("Pat tavoitettavissa (%s)", self.cfg["url"])
            self.running, self.error = True, ""
        except PatError as e:
            if self.running:
                log.info("Pat ei vastaa: %s", e)
            self.running, self.connected, self.mycall, self.aliases = False, False, "", {}
            self.error = str(e)
            self.mon.touch()
            return
        self._check_new()
        self.mon.touch()

    def _check_new(self):
        mids = {m["mid"] for m in self.boxes["in"]}
        if not self.primed:            # ensimmäinen kerta: nykyiset viestit eivät hälytä
            self.seen |= mids
            self.primed = True
            self._save()
            return
        new = [m for m in self.boxes["in"] if m["mid"] not in self.seen]
        if not new:
            return
        self.seen |= {m["mid"] for m in new}
        self._save()
        for m in reversed(new[:5]):
            self._alert(m)

    def _alert(self, m: dict):
        frm, subj = m["from"] or "?", m["subject"] or tr("(ei otsikkoa)")
        w = self.mon.watcher
        if self.cfg.get("notify", True):
            w.seq += 1
            w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": "winlink",
                                 "service_title": "Winlink", "title": tr("Uusi Winlink-viesti: {f}", f=frm),
                                 "body": subj, "level": "info", "call": "", "tg": None, "via": ""})
        if self.cfg.get("sms"):
            self.mon.hub.announce("", f"Winlink: {frm} - {subj}", source="winlink")
        self.mon.touch()

    # ---------------- toiminnot ----------------
    async def message(self, box: str, mid: str) -> dict:
        self._check_ids(box, mid)
        if self.demo:
            m = next((x for x in self.boxes[box] if x["mid"] == mid), None)
            if not m:
                raise PatError(tr("Viestiä ei löydy"))
            m["unread"] = False
            return {**m, "body": m.get("body") or ""}
        m = await self._req("GET", f"/api/mailbox/{box}/{mid}")
        out = {**msg_head(m or {}), "body": str((m or {}).get("Body") or "").replace("\r\n", "\n").rstrip()}
        if box == "in" and out["unread"]:
            out["unread"] = False
            try:
                await self._req("POST", f"/api/mailbox/{box}/{mid}/read", json_body={"Read": True})
                for x in self.boxes["in"]:
                    if x["mid"] == mid:
                        x["unread"] = False
                self.mon.touch()
            except PatError as e:
                log.info("Luetuksi merkintä: %s", e)
        return out

    async def attachment(self, box: str, mid: str, name: str) -> tuple[bytes, str]:
        self._check_ids(box, mid)
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            raise PatError(tr("Virheellinen tiedostonimi"))
        return await self._req("GET", f"/api/mailbox/{box}/{mid}/{quote(name)}", timeout=30, raw=True)

    async def delete(self, box: str, mid: str):
        self._check_ids(box, mid)
        if self.demo:
            self.boxes[box] = [x for x in self.boxes[box] if x["mid"] != mid]
        else:
            await self._req("DELETE", f"/api/mailbox/{box}/{mid}")
            await self.refresh()
        self.mon.touch()

    async def archive(self, mid: str):
        self._check_ids("in", mid)
        if self.demo:
            m = next((x for x in self.boxes["in"] if x["mid"] == mid), None)
            if m:
                self.boxes["in"].remove(m)
                self.boxes["archive"].insert(0, m)
        else:
            await self._req("POST", "/api/mailbox/archive", headers={"X-Pat-SourcePath": f"/api/mailbox/in/{mid}"})
            await self.refresh()
        self.mon.touch()

    async def compose(self, to: str, cc: str, subject: str, body: str) -> str:
        to, cc, subject = to.strip(), (cc or "").strip(), subject.strip()
        if not to:
            raise PatError(tr("Vastaanottaja puuttuu"))
        if not subject:
            raise PatError(tr("Otsikko puuttuu"))
        if len(body) > 120_000:
            raise PatError(tr("Viesti on liian pitkä"))
        if self.demo:
            mid = f"DEMO{int(time.time()) % 100000000:08d}"
            self.boxes["out"].insert(0, {"mid": mid, "date": datetime.now(timezone.utc).isoformat(), "from": "OH2ABC",
                                         "to": re.split(r"[\s,;]+", to), "cc": [], "subject": subject, "unread": False,
                                         "files": [], "p2p": False, "body": body})
            self.mon.touch()
            return mid
        form = {"to": to, "subject": subject, "body": body.replace("\r\n", "\n").replace("\n", "\r\n"),
                "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        if cc:
            form["cc"] = cc
        await self._req("POST", "/api/mailbox/out", data=form)
        await self.refresh()
        return ""

    def via(self, connect: str) -> str:
        """Yhteystavan siirtotapa: alias → Patin aliaksen osoitteen alku, muuten osoitteen alku."""
        return self.aliases.get(connect) or transport(connect) or ("telnet" if connect == "telnet" else "")

    async def fetch(self, connect: str | None = None) -> str:
        """Yhteys Patin kautta (oletus asetusten yhteys, esim. telnet): lähtevät lähtevät ja saapuneet haetaan.
        connect: Patin alias (vain Patin tuntemat aliakset tai asetuksissa oleva yhteys)."""
        target = (connect or "").strip() or self.cfg.get("connect") or "telnet"
        if connect and target != self.cfg.get("connect") and target not in self.aliases and not self.demo:
            raise PatError(tr("Tuntematon yhteys: {x}", x=target[:40]))
        if self.busy:
            raise PatError(tr("Haku on jo käynnissä"))
        self.busy, self.error = True, ""
        self.mon.touch()
        try:
            if self.demo:
                await asyncio.sleep(1.5)
                n = 1
                self.boxes["sent"][:0] = self.boxes["out"]
                self.boxes["out"] = []
                self._demo_new()
            else:
                log.info("Winlink-haku: %s", target)
                r = await self._req("GET", "/api/connect?url=" + quote(target, safe=""), timeout=CONNECT_TIMEOUT)
                n = int((r or {}).get("NumReceived") or 0) if isinstance(r, dict) else 0
            self.last_result = tr("{n} uutta viestiä", n=n) if n != 1 else tr("1 uusi viesti")
            return self.last_result
        except PatError as e:
            msg = str(e)
            if "Session failure" in msg:
                msg = tr("Yhteys epäonnistui (katso Patin loki)")
            self.last_result = tr("virhe: {e}", e=msg)
            raise PatError(msg) from None
        finally:
            self.last_fetch = time.time()
            self.busy = False
            self._save()
            if not self.demo:
                await self.refresh()
            else:
                self._check_new()
            self.mon.touch()

    def _check_ids(self, box: str, mid: str):
        if box not in BOXES or not MID_RE.match(mid or ""):
            raise PatError(tr("Virheellinen viesti"))

    # ---------------- sijaintiraportti ----------------
    def _home(self):
        loc = ((self.mon.cfg.get("services") or {}).get("location")) or {}
        return (loc["lat"], loc["lon"]) if loc.get("lat") is not None and loc.get("lon") is not None else None

    async def posreport(self) -> str:
        """Sijaintiraportti Winlinkiin (Patin /api/posreport → lähteviin; lähtee seuraavalla haulla)."""
        home = self._home()
        if not home:
            raise PatError(tr("Kotisijainti puuttuu (Palvelut → Asetukset → Sijainti)"))
        lat, lon = pos_coords(home[0], home[1], self.cfg.get("pos_precision") or "loc6")
        body = {"lat": lat, "lon": lon, "comment": self.cfg.get("pos_comment") or ""}
        if self.demo:
            self.boxes["out"].insert(0, {"mid": f"POS{int(time.time()) % 100000000:08d}", "date": datetime.now(timezone.utc).isoformat(),
                                         "from": self.mycall, "to": ["QTH"], "cc": [], "subject": "POSITION REPORT",
                                         "unread": False, "files": [], "p2p": False, "body": ""})
        else:
            await self._req("POST", "/api/posreport", json_body=body)
        self.pos_last = time.time()
        self.pos_msg = tr("Sijaintiraportti lähtevissä – lähtee seuraavalla haulla")
        log.info("Winlink-sijaintiraportti: %.4f %.4f (%s)", lat, lon, self.cfg.get("pos_precision"))
        self._save()
        if not self.demo:
            await self.refresh()
        self.mon.touch()
        return self.pos_msg

    # ---------------- radioyhteydet (Patin asetukset) ----------------
    def _radio(self) -> dict:
        return self.cfg.get("radio") or normalize_radio({}, {})

    def _radio_json(self) -> str:
        r = self._radio()
        return json.dumps({"rigs": r["rigs"], "modems": r["modems"], "links": r["links"]}, sort_keys=True)

    def _rigctld_path(self) -> str:
        if not hasattr(self, "_rigctld") or time.time() - self._rigctld[1] > 600:
            self._rigctld = (rigctl.find_rigctld(), time.time())
        return self._rigctld[0]

    def ensure_rigs(self):
        self.rigprocs.ensure(self._radio()["rigs"])

    async def apply_radio(self) -> str:
        """Kirjoittaa radioyhteydet Pattiin: GET /api/config → muutokset → PUT /api/config → POST /api/reload."""
        radio = self._radio()
        if self.demo:
            self.aliases = {**{k: v for k, v in self.aliases.items() if k not in self.pat_managed},
                            **{x["name"]: RADIO_TYPES[x["type"]][0] for x in radio["links"]}}
            self.pat_managed = [x["name"] for x in radio["links"]]
            self.radio_applied = self._radio_json()
            self.radio_msg = tr("Kirjoitettu Pattiin")
            self.mon.touch()
            return self.radio_msg
        before = set(self.rigprocs.procs)
        await asyncio.to_thread(self.ensure_rigs)
        if set(self.rigprocs.procs) - before:
            await asyncio.sleep(1.5)        # rigctld ehtii avata porttinsa ennen kuin Pat yhdistää
        conf = await self._req("GET", "/api/config", timeout=10)
        if not isinstance(conf, dict) or "connect_aliases" not in conf:
            raise PatError(tr("Patin asetuksia ei voitu lukea"))
        try:
            new, names = pat_config_apply(conf, radio, self.pat_managed)
        except ValueError as e:
            raise PatError(str(e)) from None
        await self._req("PUT", "/api/config", json_body=new, timeout=10)
        self.pat_managed = names
        self.radio_applied = self._radio_json()
        try:
            await self._req("POST", "/api/reload", timeout=15)
            await asyncio.sleep(1.5)        # Pat käynnistää web-palvelimensa uudelleen
            self.radio_msg = tr("Kirjoitettu Pattiin ({n} yhteyttä)", n=len(names))
        except PatError as e:
            log.info("Patin uudelleenlataus: %s", e)
            self.radio_msg = tr("Kirjoitettu Pattiin – käynnistä Pat uudelleen, jotta muutokset tulevat voimaan")
        log.info("Winlink-radioyhteydet Pattiin: %s", ", ".join(names) or "-")
        self._save()
        self.cfg_at = 0
        await self.refresh()
        return self.radio_msg

    async def rig_test(self, rid: str) -> dict:
        radio = self._radio()
        rig = next((r for r in radio["rigs"] if r["id"] == rid), None)
        if not rig:
            raise PatError(tr("Radiota ei löydy"))
        if self.demo:
            return {"ok": True, "hz": 144825000, "mode": "FM"}
        if rig["kind"] == "start":
            await asyncio.to_thread(self.ensure_rigs)
            if self.rigprocs.errors.get(rid) == "no-rigctld":
                raise PatError(tr("rigctld-ohjelmaa ei löydy (Hamlib)"))
            await asyncio.sleep(1.5)
        return await rigctl.query(rig_addr(rig, radio["rigs"]))

    async def modem_test(self, t: str) -> str:
        if t not in DEFAULT_MODEMS:
            raise PatError(tr("Virheellinen valinta"))
        m = self._radio()["modems"][t]
        if self.demo:
            return tr("Modeemi vastaa")
        if "addr" in m:
            host, port = m["addr"].rsplit(":", 1)
            try:
                _r, w = await asyncio.wait_for(asyncio.open_connection(host.strip("[]"), int(port)), 4)
                w.close()
                return tr("Modeemi vastaa ({a})", a=m["addr"])
            except (OSError, asyncio.TimeoutError):
                raise PatError(tr("Modeemi ei vastaa osoitteessa {a} – onko ohjelma käynnissä?", a=m["addr"])) from None
        if not m.get("path"):
            raise PatError(tr("Sarjaportti puuttuu: {t}", t=t))
        if not os.path.exists(m["path"]):
            raise PatError(tr("Sarjaporttia {p} ei löydy", p=m["path"]))
        return tr("Sarjaportti löytyy ({p}) – Pat avaa sen yhteyden ajaksi", p=m["path"])

    async def rmslist(self, t: str, force: bool = False) -> list[dict]:
        """Lähimmät gatewayt Patin listalta radiotyypin mukaan (etäisyys Patin lokaattorista)."""
        if t not in RADIO_TYPES:
            raise PatError(tr("Virheellinen valinta"))
        mode = RADIO_TYPES[t][2]
        if self.demo:
            lst = [{"callsign": "OH2ABC-10", "distance": 12.3, "azimuth": 40, "modes": "Packet 1200",
                    "dial": {"hz": 144825000}, "gridsquare": "KP20LE"},
                   {"callsign": "SK0BO-10", "distance": 349.0, "azimuth": 270, "modes": "Packet 1200",
                    "dial": {"hz": 144900000}, "gridsquare": "JO99"}]
        else:
            q = f"/api/rmslist?mode={quote(mode)}" + ("&force-download=true" if force else "")
            lst = await self._req("GET", q, timeout=90 if force else 30)
        out = []
        for r in lst or []:
            if not isinstance(r, dict):
                continue
            hz = _freq(r.get("dial") or r.get("freq"))
            if t == "varafm" and "FM" not in str(r.get("modes") or ""):
                continue
            out.append({"call": str(r.get("callsign") or ""), "khz": round(hz / 1000, 1) if hz else None,
                        "modes": str(r.get("modes") or ""), "grid": str(r.get("gridsquare") or ""),
                        "km": round(float(r.get("distance") or 0)), "az": round(float(r.get("azimuth") or 0))})
        out.sort(key=lambda x: x["km"] or 1e9)
        return out[:60]

    # ---------------- gateway-valvonta ----------------
    async def gw_check(self, manual: bool = False):
        """Winlinkin gateway-lista Patin kautta: onko oma gateway listalla ja milloin se on viimeksi raportoinut."""
        calls = list(self.cfg.get("gw_calls") or [])
        if not calls:
            self.gw, self.gw_error = {}, ""
            return
        if self.gw_busy:
            raise PatError(tr("Tarkistus on jo käynnissä"))
        if manual and time.time() - self.gw_checked < 120 and not self.demo:
            raise PatError(tr("Tarkistettu juuri – yritä hetken päästä"))
        self.gw_busy = True
        self.mon.touch()
        try:
            found: dict[str, dict] = {}
            if self.demo:
                found = self._demo_gw(calls)
                cache = {k: {"last": v.pop("_last"), "hours": None} for k, v in found.items()}
            else:
                first = True
                for b in dict.fromkeys(base_call(c) for c in calls):
                    q = "/api/rmslist?prefix=" + quote(b) + ("&force-download=true" if first else "")
                    lst = await self._req("GET", q, timeout=90)
                    first = False
                    for r in lst or []:
                        if not isinstance(r, dict):
                            continue
                        cs = str(r.get("callsign") or "").upper()
                        g = found.setdefault(cs, {"call": cs, "channels": []})
                        g["channels"].append({"hz": _freq(r.get("freq")), "modes": str(r.get("modes") or ""),
                                              "grid": str(r.get("gridsquare") or "")})
                cache = await asyncio.to_thread(read_gateway_cache) if is_local_url(self.cfg["url"]) else {}
            self.gw_error = ""
        except PatError as e:
            self.gw_error = str(e)
            log.info("Gateway-valvonta: %s", e)
            return
        finally:
            self.gw_checked = time.time()
            self.gw_busy = False
            self.mon.touch()
        limit = int(self.cfg.get("gw_hours") or 4) * 3600
        now = time.time()
        items: dict[str, dict] = {}
        for c in calls:
            match = [k for k in found if k == c or ("-" not in c and base_call(k) == c)]
            if not match:
                items[c] = {"call": c, "state": "missing", "last": None, "channels": []}
                continue
            for k in match:
                last = (cache.get(k) or {}).get("last")
                state = "late" if last and now - last > limit else "ok"
                chans = sorted(found[k]["channels"], key=lambda x: x["hz"])
                items[k] = {"call": k, "state": state, "last": last, "known": bool(last), "channels": chans}
        changed = False
        for k, it in items.items():
            prev = self.gw_prev.get(k)
            if it["state"] in GW_DOWN and prev not in GW_DOWN:
                self._gw_alert(it, down=True)
            elif it["state"] == "ok" and prev in GW_DOWN:
                self._gw_alert(it, down=False)
            if prev != it["state"]:
                self.gw_prev[k] = it["state"]
                changed = True
        for k in [k for k in self.gw_prev if k not in items]:     # poistettu valvonnasta
            del self.gw_prev[k]
            changed = True
        self.gw = items
        if changed:
            self._save()
        self.mon.touch()

    def _gw_alert(self, it: dict, down: bool):
        c = it["call"]
        if down and it["state"] == "missing":
            title = tr("Winlink-gateway {c} ei ole listalla", c=c)
            body = tr("Gateway ei ole raportoinut Winlinkiin 48 tuntiin tai sitä ei ole hyväksytty verkkoon.")
            sms = tr("Winlink-gateway {c} ei ole listalla", c=c)
        elif down:
            h = int((time.time() - (it["last"] or time.time())) // 3600)
            title = tr("Winlink-gateway {c} ei raportoi", c=c)
            body = tr("Viimeisin raportti Winlinkiin {h} tuntia sitten.", h=h)
            sms = tr("Winlink-gateway {c} ei raportoi ({h} h)", c=c, h=h)
        else:
            title = tr("Winlink-gateway {c} toiminnassa taas", c=c)
            body = tr("Gateway raportoi taas Winlinkiin.")
            sms = title
        log.info("%s – %s", title, body)
        w = self.mon.watcher
        if self.cfg.get("gw_notify", True):
            w.seq += 1
            w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": "winlink-gw",
                                 "service_title": "Winlink", "title": title, "body": body,
                                 "level": "bad" if down else "good", "call": "", "tg": None, "via": ""})
        if self.cfg.get("gw_sms"):
            self.mon.hub.announce("", sms, source="winlink")
        self.mon.touch()

    def _demo_gw(self, calls: list[str]) -> dict:
        now = time.time()
        out = {}
        for i, c in enumerate(calls):
            cs = c if "-" in c else f"{c}-10"
            if i == 1:
                continue        # toinen puuttuu listalta
            out[cs] = {"call": cs, "_last": now - 2400, "channels": [
                {"hz": 144825000, "modes": "Packet 1200", "grid": "KP20LE"},
                {"hz": 433625000, "modes": "Packet 1200", "grid": "KP20LE"}]}
        return out

    # ---------------- Patin käynnistys ----------------
    async def start(self) -> str:
        """Linux: systemd-käyttäjäpalvelu pat-http, jos olemassa; muuten Pat taustaprosessina."""
        if self.demo:
            self.running = True
            return tr("Pat käynnistetty")
        if not is_local_url(self.cfg["url"]):
            raise PatError(tr("Pat on toisella koneella – käynnistä se siellä"))
        if self.running:
            return tr("Pat on jo käynnissä")
        self.detect(force=True)
        if not self.pat_path:
            raise PatError(tr("Patia ei löydy tältä koneelta"))
        msg = await asyncio.to_thread(self._start_blocking)
        for _ in range(16):
            await asyncio.sleep(0.5)
            await self.refresh()
            if self.running:
                self.start_msg = msg
                return msg
        if self.started_proc and self.started_proc.poll() is not None:
            raise PatError(tr("Pat sulkeutui heti – katso {f}", f=str(self.state_path.parent / "pat.log")))
        raise PatError(tr("Pat ei vastannut osoitteessa {u}", u=self.cfg["url"]))

    def _start_blocking(self) -> str:
        if sys.platform.startswith("linux") and shutil.which("systemctl"):
            try:
                r = subprocess.run(["systemctl", "--user", "cat", "pat-http.service"], capture_output=True, timeout=8)
                if r.returncode == 0:
                    subprocess.run(["systemctl", "--user", "start", "pat-http.service"], capture_output=True, timeout=20,
                                   check=True)
                    log.info("Pat käynnistetty: systemctl --user start pat-http")
                    return tr("Pat käynnistetty (palvelu pat-http)")
            except (OSError, subprocess.SubprocessError) as e:
                log.info("systemctl: %s", e)
        p = urlparse(self.cfg["url"])
        addr = f"{p.hostname or 'localhost'}:{p.port or 8080}"
        logf = open(self.state_path.parent / "pat.log", "ab")    # noqa: SIM115 – jää prosessin käyttöön
        kw = {"stdout": logf, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL}
        if sys.platform == "win32":
            kw["creationflags"] = 0x08000000 | 0x00000200     # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True
        self.started_proc = subprocess.Popen([self.pat_path, "http", "--addr", addr], **kw)
        log.info("Pat käynnistetty: %s http --addr %s (pid %s)", self.pat_path, addr, self.started_proc.pid)
        return tr("Pat käynnistetty")

    # ---------------- taustasilmukka ----------------
    async def run(self):
        await asyncio.to_thread(self.detect, True)
        autostarted = False
        while True:
            try:
                if self.cfg.get("enabled"):
                    if not self.demo:
                        await asyncio.to_thread(self.ensure_rigs)     # käynnistää / käynnistää uudelleen omat rigctld:t
                    await self.refresh()
                    if not self.running and self.cfg.get("autostart") and not autostarted and self.pat_path:
                        autostarted = True
                        try:
                            await self.start()
                        except PatError as e:
                            self.error = str(e)
                            log.warning("Patin automaattinen käynnistys: %s", e)
                    gw_due = self.gw_checked + int(self.cfg.get("gw_interval") or 60) * 60
                    if self.cfg.get("gw_calls") and (self.running or self.demo) and not self.gw_busy and time.time() >= gw_due:
                        try:
                            await self.gw_check()
                        except PatError as e:
                            log.info("Gateway-valvonta: %s", e)
                    elif not self.cfg.get("gw_calls") and self.gw:
                        self.gw = {}
                    if (self.cfg.get("pos_auto") and self.running and self._home()
                            and time.time() - self.pos_last >= 86400):
                        try:
                            await self.posreport()
                        except PatError as e:
                            self.pos_msg = str(e)
                            log.info("Sijaintiraportti: %s", e)
                    if self.cfg.get("log_qso", True) and not self.demo and is_local_url(self.cfg["url"]):
                        await asyncio.to_thread(self.log_sessions)
                    due = self.last_fetch + int(self.cfg.get("interval") or 60) * 60
                    if self.cfg.get("auto") and self.running and not self.busy and time.time() >= due:
                        try:
                            await self.fetch()
                        except PatError as e:
                            log.info("Winlink-haku: %s", e)
                else:
                    if self.rigprocs.procs:
                        await asyncio.to_thread(self.rigprocs.stop_all)
                await asyncio.to_thread(self.detect)
            except Exception:  # noqa: BLE001
                log.exception("Winlink")
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), POLL)
            except asyncio.TimeoutError:
                pass

    # ---------------- radioyhteydet lokiin ----------------
    def log_sessions(self, path: Path | None = None):
        """Uudet onnistuneet radioyhteydet (packet, ARDOP, VARA, PACTOR) Patin tapahtumalokista QSO-lokiin.
        Telnet-yhteyksiä ei kirjata. Ensimmäisellä kerralla vanhat tapahtumat ohitetaan (luku alkaa lopusta)."""
        f = path or eventlog_path()
        if not f:
            return
        key = str(f)
        try:
            size = f.stat().st_size
        except OSError:
            return
        if key not in self.ev_pos or size < self.ev_pos[key]:       # uusi tiedosto tai Pat aloitti uuden lokin
            self.ev_pos[key] = size if key not in self.ev_pos else 0
            self._save()
            if self.ev_pos[key] == size:
                return
        pos = self.ev_pos[key]
        if size == pos:
            return
        try:
            with open(f, "rb") as fh:
                fh.seek(pos)
                data = fh.read(min(size - pos, 4 * 1024 * 1024))
        except OSError as e:
            log.info("Patin tapahtumaloki: %s", e)
            return
        cut = data.rfind(b"\n")
        if cut < 0:
            return                                  # rivi kesken: luetaan seuraavalla kerralla
        lines = data[:cut].decode("utf-8", "replace").splitlines()
        self.ev_pos[key] = pos + cut + 1
        self._save()
        qso = getattr(self.mon, "qso", None)
        for x in parse_eventlog(lines, self.aliases):
            if qso is None:
                break
            try:
                qid = qso.add_adif(session_adif(x), "winlink")
            except Exception as e:  # noqa: BLE001
                log.warning("Winlink-yhteyttä ei voitu kirjata: %s (%s)", e, x["call"])
                continue
            if qid:
                self.logged += 1
                self.last_logged = {"call": x["call"], "mode": x["submode"] or x["mode"], "time": x["start"]}
                log.info("Winlink: yhteys %s (%s) lokiin", x["call"], x["submode"] or x["mode"])
        self.mon.touch()

    # ---------------- demo ----------------
    def _demo_init(self):
        self.pat_path, self.version, self.running, self.mycall = "/usr/bin/pat-winlink", "v1.0.1 (demo)", True, "OH2ABC"
        self.aliases = {"telnet": "telnet", "rms-2m": "ax25-agwpe", "hf-ardop": "ardop"}
        now = time.time()

        def mk(i, frm, subj, body, age, unread=False, files=()):
            return {"mid": f"DEMO{i:08d}", "date": datetime.fromtimestamp(now - age, timezone.utc).isoformat(), "from": frm,
                    "to": ["OH2ABC"], "cc": [], "subject": subj, "unread": unread, "p2p": False, "body": body,
                    "files": [{"name": n, "size": s} for n, s in files]}
        self.boxes["in"] = [
            mk(1, "OH3XYZ", "Kerhon kokous torstaina", "Hei,\n\nkerhon kokous torstaina klo 18 kerhotalolla.\n\n73 de OH3XYZ", 3600, True),
            mk(2, "SERVICE", "Your New Winlink Account", "Welcome to Winlink.", 86400 * 2),
            mk(3, "oh2abc@example.com", "Testi internetistä", "Tämä tuli tavallisesta sähköpostista.", 86400 * 3,
               files=(("kartta.png", 48211),)),
        ]
        self.boxes["sent"] = [mk(4, "OH2ABC", "Re: Testi internetistä", "Kiitos, tuli perille.", 86400 * 3 - 600)]
        self.seen = {m["mid"] for m in self.boxes["in"]}
        self.primed = True
        self.last_fetch = now - 1800
        self.last_result = tr("1 uusi viesti")

    def _demo_new(self):
        i = 10 + len(self.boxes["in"])
        self.boxes["in"].insert(0, {"mid": f"DEMO{i:08d}", "date": datetime.now(timezone.utc).isoformat(), "from": "OH6DEF",
                                    "to": ["OH2ABC"], "cc": [], "subject": "Harjoitusviesti", "unread": True, "p2p": False,
                                    "body": "Tämä on harjoitusviesti Winlinkin kautta.\n\n73", "files": []})
