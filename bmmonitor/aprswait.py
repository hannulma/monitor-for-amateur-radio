"""Viestit, jotka lähtevät vasta, kun vastaanottaja kuuluu (0.52.0b3).

Viesti odottaa tiedostossa waiting.json. Kun vastaanottajan mikä tahansa paketti kuullaan (oma radio tai APRS-IS), viesti lähtee
muutaman sekunnin päästä tavallisena APRS-viestinä. Jos asema ei kuittaa sitä, viesti jää odottamaan seuraavaa kuulemista samalla
viestinumerolla, jolloin vastaanottajan radio ei näytä sitä kahdesti. Käyttäjä saa ilmoituksen, kun viesti on perillä tai vanhenee.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

from .hamcall import is_ham_call
from .i18n import tr

log = logging.getLogger("bmmonitor.aprswait")

MAX_WAITING = 20
HOURS = (6, 24, 72, 168)
DELAY = 4.0                      # s: digien toistot ehtivät ohi ennen omaa lähetystä
AGAIN = 120                      # s: kuittaamaton viesti lähtee uudelleen aikaisintaan näin pian
MAX_ROUNDS = 10                  # kuulemiskertoja, joilla viestiä yritetään
OPEN = ("jonossa", "uudelleen", "lähetetty")


class Waiting:
    """MessagingHub.waiting"""

    def __init__(self, hub, path: Path | None):
        self.hub, self.path = hub, path
        self.items: list[dict] = []      # {id, to, from, route, created, until, rounds, state: wait|due|sent, after, parts: [{text, done, entry}]}
        self.seq = 0
        try:
            d = json.loads(path.read_text("utf-8")) if path and path.exists() else {}
            for o in d.get("waiting") or []:
                if isinstance(o, dict) and o.get("to") and o.get("parts"):
                    self.seq = max(self.seq, int(o.get("id") or 0))
                    self.items.append({**o, "state": "wait", "after": 0})
        except (OSError, ValueError, AttributeError, TypeError):
            log.warning("waiting.json ei kelpaa, aloitetaan tyhjästä")

    def save(self):
        if self.path is None:
            return
        try:
            out = [{**{k: o.get(k) for k in ("id", "to", "from", "route", "created", "until", "rounds")},
                    "parts": [{"text": p["text"], "done": bool(p.get("done"))} for p in o["parts"]]} for o in self.items]
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"waiting": out}, ensure_ascii=False), "utf-8")
            tmp.replace(self.path)
        except OSError as e:
            log.warning("waiting.json: %s", e)

    # ---------------- käyttäjän toiminnot ----------------
    def add(self, to: str, parts: list[str], frm: str, route: str | None, hours: int) -> dict:
        from .messaging import ROUTES
        to = to.upper()
        if not is_ham_call(to):
            raise ValueError(tr("Odottavan viestin vastaanottajan pitää olla radioamatöörikutsu"))
        if hours not in HOURS:
            raise ValueError(tr("Virheellinen valinta"))
        if len(self.items) >= MAX_WAITING:
            raise ValueError(tr("Enintään {n} odottavaa viestiä", n=MAX_WAITING))
        self.seq += 1
        now = time.time()
        o = {"id": self.seq, "to": to, "from": frm.upper(), "route": route if route in ROUTES else None, "created": now, "until": now + hours * 3600,
             "rounds": 0, "state": "wait", "after": 0, "parts": [{"text": t, "done": False} for t in parts]}
        self.items.append(o)
        self.save()
        self.hub.touch()
        return o

    def get(self, wid) -> dict:
        o = next((x for x in self.items if x["id"] == wid), None)
        if o is None:
            raise ValueError(tr("Viesti ei enää odota"))
        return o

    def remove(self, wid):
        o = self.get(wid)
        self.items.remove(o)
        for p in o["parts"]:                          # jo jonossa oleva osa ei lähde uudelleen
            e = p.get("entry")
            if e and e["status"] in OPEN:
                self.hub.aprs.pending.pop(e.get("msgid"), None)
                e["status"] = "peruttu"
        self.save()
        self.hub.touch()

    def send_now(self, wid):
        o = self.get(wid)
        if o["state"] == "sent":
            raise ValueError(tr("Viesti on jo lähetetty, odotetaan kuittausta"))
        self._send(o, time.time())

    # ---------------- kuuleminen ----------------
    def calls(self) -> set[str]:
        return {o["to"] for o in self.items}

    def is_filter(self) -> str:
        c = sorted(self.calls())
        return "b/" + "/".join(c) if c else ""

    def on_is_line(self, line: str, now: float | None = None):
        if self.items:
            self.heard(line.partition(">")[0].upper(), "is", now)

    def heard(self, call: str, source: str, now: float | None = None) -> int:
        """Asema kuultiin (source: rf | is). Palauttaa lähtevien viestien määrän."""
        now, n = now or time.time(), 0
        for o in self.items:
            if o["to"] != call or o["state"] != "wait" or now < o["after"] or (o["route"] == "rf" and source != "rf"):
                continue
            o["state"], n = "due", n + 1
            try:
                asyncio.get_running_loop().call_later(DELAY, self._due, o)
            except RuntimeError:                      # ei tapahtumasilmukkaa (testit)
                self._due(o)
        return n

    def _due(self, o: dict):
        if o in self.items and o["state"] == "due":
            self._send(o, time.time())

    # ---------------- lähetys ja tila ----------------
    def _send(self, o: dict, now: float):
        hub = self.hub
        route = hub.pick_route(o["to"], o["route"])
        if (route == "rf" and not hub.rf_ready()) or (route == "is" and (not hub.aprs.connected or hub.aprs.verified is False)):
            o.update(state="wait", after=now + AGAIN)            # yhteys poikki: odotetaan seuraavaa kuulemista
            hub.touch()
            return
        o.update(state="sent", sent=now, rounds=o["rounds"] + 1)
        for p in o["parts"]:
            if p["done"]:
                continue
            e = p.get("entry")
            if e is None:
                p["entry"] = hub.aprs.send(o["to"], p["text"], source="odotus", src=o["from"], route=route)
                continue
            e.update(status="jonossa", tries=0, route=route, time=now)       # sama viestinumero
            if e in hub.aprs_msgs:
                hub.aprs_msgs.remove(e)
            hub.aprs_msgs.appendleft(e)
            hub.enqueue(e)
        self.save()
        hub.touch()

    def tick(self, now: float | None = None):
        now = now or time.time()
        for o in list(self.items):
            for p in o["parts"]:
                e = p.get("entry")
                if e and (e["status"] in ("kuitattu", "lähetetty (ei kuittausta)") or e.get("acked")):
                    p["done"] = True
            es = [p["entry"] for p in o["parts"] if p.get("entry") and not p["done"]]
            if all(p["done"] for p in o["parts"]):
                self.items.remove(o)
                acked = all((p.get("entry") or {}).get("status") != "lähetetty (ei kuittausta)" for p in o["parts"])
                self._event(o, tr("Viesti perillä: {call}", call=o["to"]) if acked else tr("Viesti lähetetty: {call}", call=o["to"]), "ok")
            elif any(e["status"] == "hylätty" for e in es):
                self.items.remove(o)
                self._event(o, tr("{call} hylkäsi viestin", call=o["to"]), "warn")
            elif o["state"] == "sent" and not any(e["status"] in OPEN for e in es):
                o.update(state="wait", after=(o.get("sent") or now) + AGAIN)
            elif o["state"] == "wait" and (now > o["until"] or o["rounds"] >= MAX_ROUNDS):
                self.items.remove(o)
                self._event(o, tr("Viesti ei mennyt perille: {call}", call=o["to"]), "warn")
            else:
                continue
            self.save()
            self.hub.touch()

    def _event(self, o: dict, title: str, level: str):
        mon = getattr(self.hub.station, "mon", None)
        w = getattr(mon, "watcher", None)
        if w is None:
            return
        w.seq += 1
        w.alerts.appendleft({"seq": w.seq, "time": time.time(), "kind": "palvelu", "service": "aprswait", "service_title": tr("Odottavat viestit"),
                             "title": title, "body": " ".join(p["text"] for p in o["parts"])[:160], "level": level, "call": o["to"], "tg": None, "via": ""})

    def snapshot(self) -> list[dict]:
        rx = self.hub.rf
        seen = getattr(rx, "heard_src", None) or {}
        return [{"id": o["id"], "to": o["to"], "from": o["from"], "text": " ".join(p["text"] for p in o["parts"]), "until": o["until"], "created": o["created"],
                 "state": o["state"], "rounds": o["rounds"], "route": o["route"], "last": seen.get(o["to"])} for o in self.items]
