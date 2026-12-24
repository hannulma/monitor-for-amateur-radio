"""Hiljaiset tunnit: valittuna aikana hälytyksistä ei tule ilmoituksia, ääntä eikä radioviestejä.

Hälytys kirjautuu silti hälytyslistaan (merkintä quiet), ja jakson päätyttyä tulee yksi yhteenvetoilmoitus.
Läpi pääsevät punaiset säävaroitukset (merkintä urgent) ja käyttäjän omat testit. Käyttäjälle osoitettuihin
APRS-viesteihin hiljaiset tunnit eivät vaikuta. Aika on koneen paikallista aikaa.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque

from .i18n import tr

log = logging.getLogger("bmmonitor.quiet")

DEFAULT_QUIET = {"enabled": False, "from": "22:00", "to": "07:00"}


def parse_hm(s) -> int | None:
    """'22:00', '22.00' tai '7' → minuutit vuorokauden alusta."""
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:.](\d{2}))?\s*", str(s if s is not None else ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    return h * 60 + mi if h < 24 and mi < 60 else None


def normalize_quiet(new: dict, old: dict) -> dict:
    out = {**DEFAULT_QUIET, **(old or {})}
    if "enabled" in new:
        out["enabled"] = bool(new["enabled"])
    for k in ("from", "to"):
        if k in new:
            v = parse_hm(new[k])
            if v is None:
                raise ValueError(tr("Anna kellonaika muodossa 22:00"))
            out[k] = f"{v // 60:02d}:{v % 60:02d}"
    if out["enabled"] and out["from"] == out["to"]:
        raise ValueError(tr("Hiljaisten tuntien alku ja loppu eivät voi olla samat"))
    return out


def is_quiet(cfg: dict, ts: float | None = None) -> bool:
    if not (cfg or {}).get("enabled"):
        return False
    a, b = parse_hm(cfg.get("from")), parse_hm(cfg.get("to"))
    if a is None or b is None or a == b:
        return False
    t = time.localtime(ts if ts is not None else time.time())
    now = t.tm_hour * 60 + t.tm_min
    return a <= now < b if a < b else now >= a or now < b


class QuietHours:
    def __init__(self, mon):
        self.mon = mon
        self.held: list[dict] = []        # jakson aikana ilman ilmoitusta jääneet hälytykset
        self.was = False

    @property
    def cfg(self) -> dict:
        return self.mon.cfg.get("quiet") or {}

    def active(self) -> bool:
        return is_quiet(self.cfg)

    def tick(self):
        """Jakso päättyi → yksi yhteenveto. Jos käyttäjä kytki hiljaiset tunnit pois, yhteenvetoa ei tarvita."""
        now = self.active()
        if now != self.was:
            self.was = now
            self.mon.touch()
        if now or not self.held:
            return
        held, self.held = self.held, []
        if not self.cfg.get("enabled"):
            return
        text_of = getattr(self.mon, "alert_text", None)
        titles = [text_of(a)[0] if text_of else str(a.get("title") or "") for a in held]
        body = " · ".join(t for t in titles[-3:] if t) + (" …" if len(titles) > 3 else "")
        w = self.mon.watcher
        w.seq += 1
        w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": "quiet",
                             "service_title": tr("Hiljaiset tunnit"),
                             "title": tr("Hälytyksiä hiljaisten tuntien aikana: {n}", n=len(held)), "body": body,
                             "level": "info", "call": "", "tg": None, "via": ""})
        self.mon.touch()

    async def run(self):
        while True:
            await asyncio.sleep(15)
            try:
                self.tick()
            except Exception:  # noqa: BLE001
                log.exception("Hiljaiset tunnit")


class AlertLog(deque):
    """Hälytyslista. Hiljaisten tuntien aikana lisätty hälytys saa merkinnän quiet, jolloin siitä ei ilmoiteta."""

    def __init__(self, mon, maxlen: int = 200):
        super().__init__(maxlen=maxlen)
        self.mon = mon

    def appendleft(self, a: dict):
        q = getattr(self.mon, "quiet", None)
        if q is not None and not a.get("urgent") and a.get("kind") != "testi" and a.get("service") != "quiet" and q.active():
            a["quiet"] = True
            q.held = [*q.held, a][-200:]
        super().appendleft(a)
