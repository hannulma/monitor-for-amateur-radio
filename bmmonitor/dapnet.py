"""DAPNET (hampager.de): hakulaiteviestin lähetys käyttäjän omilla DAPNET-tunnuksilla.

Lähetys vain käyttäjän painaessa Lähetä (Työkalut → openSPOT → POCSAG / DAPNET). Salasana on käyttöjärjestelmän
salasanavarastossa. Pyyntö: POST https://hampager.de/api/calls (Basic-tunnistus), runko
{"text", "callSignNames", "transmitterGroupNames", "emergency": false}. Viestin enimmäispituus 80 merkkiä.
Enintään yksi viesti 10 sekunnissa, ettei verkkoa kuormiteta vahingossa."""
from __future__ import annotations

import re
import time

import aiohttp

from . import __version__, secret_store
from .i18n import tr

API = "https://hampager.de/api/calls"
TEXT_MAX = 80
MIN_GAP = 10.0
CALL_RE = re.compile(r"^[a-z0-9]{3,8}$")
GROUP_RE = re.compile(r"^[a-z0-9-]{2,40}$")
SECRET = "dapnet_password"


def normalize(old: dict | None, new: dict | None = None) -> dict:
    out = {"user": "", "group": "", "password": "", **(old or {})}
    if isinstance(new, dict):
        if "user" in new:
            out["user"] = re.sub(r"[^a-z0-9]", "", str(new["user"] or "").lower())[:8]
        if "group" in new:
            out["group"] = re.sub(r"[^a-z0-9-]", "", str(new["group"] or "").lower())[:40]
    return out


def calls_list(s: str) -> list[str]:
    out = []
    for c in re.split(r"[\s,;]+", str(s or "").lower()):
        if c and CALL_RE.match(c) and c not in out:
            out.append(c)
    return out[:10]


class Dapnet:
    def __init__(self, mon, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.last = 0.0
        self.sent: list[dict] = []

    @property
    def cfg(self) -> dict:
        c = self.mon.cfg.get("dapnet")
        if not isinstance(c, dict):
            c = self.mon.cfg["dapnet"] = normalize(None)
        return c

    def password(self) -> str:
        if self.cfg.get("password_store") == "keyring":
            return secret_store.get(SECRET) or ""
        return self.cfg.get("password") or ""

    def public(self) -> dict:
        c = self.cfg
        return {"user": c.get("user") or "", "group": c.get("group") or "",
                "has_password": bool(c.get("password") or c.get("password_store") == "keyring"), "sent": self.sent[:10]}

    def save(self, body: dict):
        self.mon.cfg["dapnet"] = c = normalize(self.cfg, body)
        pw = str(body.get("password") or "")
        if pw or body.get("clear_password"):
            secret_store.save_field(c, "password", SECRET, pw)
        self.mon.save_config()

    async def send(self, to: str, text: str, group: str = "") -> dict:
        c = self.cfg
        user, pw = c.get("user") or "", self.password()
        if not user or not pw:
            raise ValueError(tr("Anna ensin DAPNET-käyttäjätunnus ja salasana."))
        calls = calls_list(to)
        if not calls:
            raise ValueError(tr("Anna vastaanottajan kutsu (DAPNET-tunnus)."))
        group = re.sub(r"[^a-z0-9-]", "", str(group or c.get("group") or "").lower())
        if not GROUP_RE.match(group):
            raise ValueError(tr("Anna lähetinryhmä, esim. oh-all."))
        text = " ".join(str(text or "").split())
        if not text:
            raise ValueError(tr("Viesti on tyhjä."))
        if len(text) > TEXT_MAX:
            raise ValueError(tr("Viesti on liian pitkä (enintään {n} merkkiä).", n=TEXT_MAX))
        now = time.time()
        if now - self.last < MIN_GAP:
            raise ValueError(tr("Odota hetki ennen seuraavaa viestiä."))
        self.last = now
        rec = {"t": now, "to": ", ".join(calls), "group": group, "text": text}
        if not self.demo:
            body = {"text": text, "callSignNames": calls, "transmitterGroupNames": [group], "emergency": False}
            hdr = {"User-Agent": f"MonitorForAmateurRadio/{__version__}"}
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
                async with s.post(API, json=body, headers=hdr, auth=aiohttp.BasicAuth(user, pw)) as r:
                    if r.status in (401, 403):
                        raise ValueError(tr("DAPNET hylkäsi tunnukset (HTTP {s}).", s=r.status))
                    if r.status >= 400:
                        raise ValueError(tr("DAPNET hylkäsi viestin (HTTP {s}).", s=r.status))
        self.sent.insert(0, rec)
        del self.sent[20:]
        return rec
