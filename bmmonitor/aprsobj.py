"""Omat APRS-objektit kartalle (0.52): tapahtuma, kokoontuminen, este tai muu paikka, jonka muut näkevät APRS:ssä.

Objekti (APRS 1.0.1, luku 11): ";NIMI     *DDHHMMzDDMM.mmN/DDDMM.mmE$kommentti", nimi tasan 9 merkkiä. "*" = voimassa, "_" = poistettu.
Objekti lähetetään heti, radiolle toisen kerran 2 minuutin kuluttua ja sen jälkeen valituin välein. Kun objekti poistetaan tai sen
voimassaolo päättyy, lähetetään poistoviesti kolme kertaa, jotta se häviää myös niiltä, jotka eivät kuulleet ensimmäistä.
Lähetys kulkee samoilla radioilla ja samalla polulla kuin oma majakka (Station._send). Objektit ovat aina käyttäjän itse tekemiä:
muista tietolähteistä (esim. toistinluettelot) niitä ei muodosteta.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

from .hamcall import is_ham_call
from .i18n import tr

log = logging.getLogger("bmmonitor.aprsobj")

MAX_OBJECTS = 20
COMMENT_MAX = 43
HOURS = (0, 1, 4, 12, 24, 72, 168)               # 0 = kunnes käyttäjä poistaa
EVERY = (10, 20, 30, 60)                         # min
ROUTES = ("rf", "is", "both")
SECOND = 120                                     # radiolla toinen lähetys pian ensimmäisen jälkeen
KILL_GAPS = (0, 60, 300)                         # poistoviestit
RETRY = 60
GIVE_UP = 86400                                  # poistoviestiä ei saatu matkaan vuorokauteen: unohdetaan
SPACING = 4.0                                    # objektien väli, etteivät ne varaa kanavaa peräkkäin
NAME_RE = re.compile(r"^[!-{}](?:[ -{}]{0,7}[!-{}])?$")     # tulostuva ASCII ilman | ja ~
SYM_RE = re.compile(r"^[/\\0-9A-Z][!-~]$")


def object_info(o: dict, alive: bool = True, now: float | None = None) -> str:
    from .station import _dm
    ts = time.strftime("%d%H%M", time.gmtime(now or time.time()))
    return (f";{o['name']:<9}{'*' if alive else '_'}{ts}z{_dm(o['lat'], 2, 'N', 'S', 0)}{o['sym'][0]}"
            f"{_dm(o['lon'], 3, 'E', 'W', 0)}{o['sym'][1]}{o.get('comment') or ''}")


def clean_object(d: dict) -> dict:
    """Lomakkeen tiedot tarkistettuina."""
    from .messaging import clean_text
    name = str(d.get("name") or "").strip()
    if not NAME_RE.match(name):
        raise ValueError(tr("Objektin nimi: 1–9 merkkiä, vain kirjaimia A–Z, numeroita ja tavallisia välimerkkejä"))
    sym = str(d.get("sym") or "/.")
    if not SYM_RE.match(sym):
        raise ValueError(tr("Virheellinen valinta"))
    try:
        lat, lon = round(float(d["lat"]), 5), round(float(d["lon"]), 5)
        hours, every = int(d.get("hours", 4)), int(d.get("every", 30))
    except (KeyError, TypeError, ValueError):
        raise ValueError(tr("Valitse objektin paikka kartalta")) from None
    if not (-90 < lat < 90 and -180 <= lon <= 180):
        raise ValueError(tr("Valitse objektin paikka kartalta"))
    route = d.get("route") or "rf"
    if hours not in HOURS or every not in EVERY or route not in ROUTES:
        raise ValueError(tr("Virheellinen valinta"))
    return {"name": name, "sym": sym, "lat": lat, "lon": lon, "hours": hours, "every": every, "route": route,
            "comment": clean_text(str(d.get("comment") or ""), True)[:COMMENT_MAX].strip()}


class OwnObjects:
    """Station.objects"""

    def __init__(self, station, path: Path | None):
        self.station, self.path = station, path
        self.items: list[dict] = []
        self.last_tx = 0.0
        try:
            d = json.loads(path.read_text("utf-8")) if path and path.exists() else {}
            self.items = [o for o in d.get("objects") or [] if isinstance(o, dict) and o.get("name") and "lat" in o][:MAX_OBJECTS * 2]
        except (OSError, ValueError, AttributeError):
            log.warning("objects.json ei kelpaa, aloitetaan tyhjästä")

    def save(self):
        if self.path is None:
            return
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"objects": self.items}, ensure_ascii=False), "utf-8")
            tmp.replace(self.path)
        except OSError as e:
            log.warning("objects.json: %s", e)

    def get(self, name: str) -> dict | None:
        return next((o for o in self.items if o["name"] == name and o.get("kill") is None), None)

    def _taken(self, name: str) -> str | None:
        """Kuka muu on lähettänyt samannimisen voimassa olevan objektin vuorokauden sisällä (objektin saisi muuten vahingossa haltuunsa)."""
        rx = getattr(self.station.mon, "aprsrx", None)
        if rx is None:
            return None
        rows = rx.db.execute("SELECT reporter FROM extra WHERE kind = 'obj' AND name = ? AND alive = 1 AND ts > ?", (name, time.time() - 86400))
        return next((r for (r,) in rows if r and not self.station.is_own(r)), None)

    # ---------------- käyttäjän toiminnot ----------------
    def put(self, d: dict, old: str = "") -> dict:
        """Uusi objekti tai muutos (old = muokattavan objektin nimi). Lähtee matkaan heti."""
        call = self.station.beacon_call()
        if not call or not is_ham_call(call):
            raise ValueError(tr("Aseta majakan kutsu tai APRS-IS-tunnus"))
        new, prev, now = clean_object(d), self.get(old) if old else None, time.time()
        if new["name"] != old:
            if self.get(new["name"]):
                raise ValueError(tr("Sinulla on jo objekti nimellä {n}", n=new["name"]))
            who = self._taken(new["name"])
            if who:
                raise ValueError(tr("Objektin {n} on jo lähettänyt {call}. Valitse toinen nimi.", n=new["name"], call=who))
        if prev is None and sum(o.get("kill") is None for o in self.items) >= MAX_OBJECTS:
            raise ValueError(tr("Enintään {n} omaa objektia", n=MAX_OBJECTS))
        if prev is not None and new["name"] != old:
            self.remove(old)                                     # vanha nimi poistetaan muiden kartoilta
            prev = None
        self.items = [o for o in self.items if o["name"] != new["name"] or o is prev]        # samanniminen poistumassa oleva
        o = prev if prev is not None else {"created": now}
        if prev is None:
            self.items.append(o)
        o.update(new, until=now + new["hours"] * 3600 if new["hours"] else None, next=now, sent=0, kill=None, error=None)
        o.setdefault("last", None)
        self._send(o, now)
        self.save()
        return o

    def send_now(self, name: str) -> dict:
        o = self.get(name)
        if o is None:
            raise ValueError(tr("Objektia ei löydy"))
        self._send(o, time.time())
        self.save()
        if o["error"] and not o["ok"]:
            raise ValueError(o["error"])
        return o

    def remove(self, name: str):
        o = self.get(name)
        if o is None:
            return
        if not o.get("last"):
            self.items.remove(o)                                 # ei ehtinyt kenellekään
        else:
            o.update(kill=0, next=time.time(), kill_at=time.time())
            self._send(o, time.time())
        self.save()

    # ---------------- lähetys ----------------
    def _send(self, o: dict, now: float):
        kill = o.get("kill")
        try:
            sent, errors = self.station._send(self.station.beacon_call(), object_info(o, kill is None, now), o["route"])
        except Exception as e:  # noqa: BLE001
            sent, errors = [], [str(e)]
        o["ok"], o["error"] = bool(sent), "; ".join(errors) or None
        self.last_tx = now
        if not sent:
            o["next"] = now + RETRY
        elif kill is None:
            o.update(last=now, sent=o.get("sent", 0) + 1)
            o["next"] = now + (SECOND if o["sent"] == 1 and o["route"] != "is" else o["every"] * 60)
            log.info("Objekti %s (%s)", o["name"], ", ".join(sent))
        else:
            o["kill"] = kill + 1
            o["next"] = now + KILL_GAPS[min(kill + 1, len(KILL_GAPS) - 1)]
        self.items = [x for x in self.items if x.get("kill") is None or
                      (x["kill"] < len(KILL_GAPS) and now - x.get("kill_at", now) < GIVE_UP)]
        self.station.mon.touch()

    def tick(self, now: float | None = None) -> float:
        """Lähettää enintään yhden objektin; palauttaa sekunnit seuraavaan tarkistukseen."""
        now = now or time.time()
        if not self.items:
            return 60.0
        for o in self.items:
            if o.get("kill") is None and o.get("until") and now >= o["until"]:
                if o.get("last"):
                    o.update(kill=0, next=now, kill_at=now)
                else:
                    o["drop"] = True
        if any(o.get("drop") for o in self.items):
            self.items = [o for o in self.items if not o.get("drop")]
            self.save()
        due = min(self.items, key=lambda o: o.get("next") or 0, default=None)
        if due is None:
            return 60.0
        if (due.get("next") or 0) <= now and now - self.last_tx >= SPACING:
            self._send(due, now)
            self.save()
        ts = [o.get("next") or 0 for o in self.items] + [o["until"] for o in self.items if o.get("until") and o.get("kill") is None]
        return max(SPACING, min(60.0, min(ts, default=now + 60) - now))

    def snapshot(self) -> list[dict]:
        return [{k: o.get(k) for k in ("name", "sym", "lat", "lon", "comment", "route", "every", "hours", "until", "last", "sent", "next", "kill", "error")}
                for o in self.items]
