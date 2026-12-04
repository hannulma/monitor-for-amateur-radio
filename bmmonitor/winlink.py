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
}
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


def normalize_winlink(new: dict, old: dict) -> dict:
    out = {**DEFAULT_WINLINK, **(old or {})}
    for k in ("enabled", "auto", "autostart", "notify", "sms", "gw_notify", "gw_sms"):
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
        self.started_proc: subprocess.Popen | None = None
        self.start_msg = ""
        self._wake = asyncio.Event()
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
        except (OSError, ValueError, TypeError):
            pass

    def _save(self):
        try:
            self.state_path.write_text(json.dumps({"seen": sorted(self.seen)[-2000:], "last_fetch": self.last_fetch,
                                                   "last_result": self.last_result, "primed": self.primed,
                                                   "gw_prev": self.gw_prev}), "utf-8")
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
                "aliases": [{"name": k, "via": v} for k, v in sorted(self.aliases.items())],
                "connect_via": self.via(self.cfg.get("connect") or "telnet"),
                "auto_radio": bool(self.cfg.get("auto")) and self.via(self.cfg.get("connect") or "telnet") not in ("telnet", ""),
                "counts": {b: len(self.boxes[b]) for b in BOXES},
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
                    due = self.last_fetch + int(self.cfg.get("interval") or 60) * 60
                    if self.cfg.get("auto") and self.running and not self.busy and time.time() >= due:
                        try:
                            await self.fetch()
                        except PatError as e:
                            log.info("Winlink-haku: %s", e)
                await asyncio.to_thread(self.detect)
            except Exception:  # noqa: BLE001
                log.exception("Winlink")
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), POLL)
            except asyncio.TimeoutError:
                pass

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
