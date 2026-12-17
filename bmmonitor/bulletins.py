"""APRS-tiedotteet (BLN) ja ryhmäviestit (ANSRVR).

Tiedotteet (APRS 1.0.1, luku 14): viesti ilman viestinumeroa ja kuittausta, vastaanottaja
- BLN0…BLN9: yleinen tiedote (rivi 0–9)
- BLNA…BLNZ: ilmoitus (announcement)
- BLN#RYHMÄ: ryhmätiedote (rivi 0–9 + ryhmän nimi enintään 5 merkkiä, esim. BLN1WX)
Tiedotetta toistetaan harvenevin välein muutaman tunnin ajan. Uusi sama tunnus samalta lähettäjältä korvaa vanhan.

Vastaanotto: radiolta aina; APRS-IS:stä (suodatin g/BLN*) vain lähialueen lähettäjät (kutsun etuliitteen
sijainti enintään bln_km kotisijainnista) sekä tilattujen ryhmien tiedotteet. Säätiedotteet (NWS, SKY, CWA, BOM)
ohitetaan APRS-IS:stä.

Ryhmäviestit (ANSRVR, aprs-is.net): viesti ANSRVR:lle "CQ RYHMÄ teksti" menee kaikille jäsenille (enintään kerran 30 min),
"J RYHMÄ" liittyy, "U RYHMÄ" eroaa, "K RYHMÄ …" jatkaa jäsenyyttä (vanhenee 12 h:ssa). Jäsenet saavat viestin
lähettäjän omalla kutsulla, teksti alkaa "CQ RYHMÄ"; vastaus lähetetään suoraan lähettäjälle.
"""
from __future__ import annotations

import json
import logging
import math
import re
import time
from collections import deque
from pathlib import Path

from .i18n import tr

log = logging.getLogger("bmmonitor.bulletins")

BLN_RE = re.compile(r"^BLN([0-9A-Z])([A-Z0-9]{0,5})$")
GROUP_RE = re.compile(r"^[A-Z0-9]{1,9}$")
WX_PREFIX = ("NWS", "SKY", "CWA", "BOM")
KEEP_S = 24 * 3600          # vastaanotettu tiedote näkyy viimeisestä kuulemisesta
MAX_RX = 300
MAX_OWN = 10
HOURS = (1, 2, 4, 8, 12, 24)
KMS = (0, 300, 1000, 3000)  # 0 = kaikki
# omien tiedotteiden toistot: heti, 2 min, 10 min, sitten tasavälein (radio 20 min, APRS-IS 30 min)
FIRST = (0, 120, 600)
EVERY = {"rf": 1200, "is": 1800, "both": 1200}
ANSRVR = "ANSRVR"
CQ_LIMIT = 1800             # ANSRVR: CQ samaan ryhmään enintään kerran 30 min
KEEP_EVERY = 6 * 3600       # jäsenyyden jatko (K) – ANSRVR poistaa 12 h:n hiljaisuuden jälkeen
ROUTES = ("rf", "is", "both")


def parse_addressee(addr: str) -> tuple[str, str] | None:
    """BLN-vastaanottaja → (tunnus, ryhmä) tai None."""
    m = BLN_RE.match((addr or "").strip().upper())
    if not m:
        return None
    line, group = m.group(1), m.group(2)
    if group and not line.isdigit():
        return None              # ryhmätiedote: rivi on numero
    return line, group


def parse_lenient(addr: str) -> tuple[str, str] | None:
    """Standardista poikkeava BLN-vastaanottaja (esim. BLNALUX, BLND-RPT4, BLNK5NWZ): ensimmäinen merkki
    tunnukseksi; numerotunnuksen perässä oleva osa (ilman väliviivoja) on ryhmä, kirjaintunnuksen perässä se on osa
    ilmoituksen nimeä (ryhmätiedotteessa tunnus on aina numero). Näin nekin menevät tiedotetaululle ja sen suodatukseen."""
    a = (addr or "").strip().upper()
    if not a.startswith("BLN"):
        return None
    rest = re.sub(r"[^A-Z0-9]", "", a[3:])
    if not rest:
        return None
    return rest[0], rest[1:6] if rest[0].isdigit() else ""


def addressee(line: str, group: str = "") -> str:
    return f"BLN{line}{group}"


def _km(a, b) -> float:
    r = math.pi / 180
    h = math.sin((b[0] - a[0]) * r / 2) ** 2 + math.cos(a[0] * r) * math.cos(b[0] * r) * math.sin((b[1] - a[1]) * r / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def normalize_bln(new: dict, old: dict) -> dict:
    """messaging-asetusten tiedote- ja ryhmäkentät."""
    out = dict(old)
    for k in ("bln", "bln_is", "bln_notify", "groups_keep"):
        if k in new:
            out[k] = bool(new[k])
    if "bln_km" in new:
        try:
            v = int(new["bln_km"])
        except (TypeError, ValueError):
            v = -1
        if v not in KMS:
            raise ValueError(tr("Sallitut arvot: {v}", v=", ".join(map(str, KMS))))
        out["bln_km"] = v
    for k, rx, mx in (("bln_groups", re.compile(r"^[A-Z0-9]{1,5}$"), 20), ("groups", GROUP_RE, 10)):
        if k in new:
            r = new[k]
            r = r.replace(",", " ").split() if isinstance(r, str) else (r or [])
            vals = []
            for x in r:
                x = str(x).strip().upper()
                if not x:
                    continue
                if not rx.match(x):
                    raise ValueError(tr("Virheellinen ryhmän nimi: {x}", x=x))
                if x not in vals:
                    vals.append(x)
            out[k] = vals[:mx]
    return out


class Bulletins:
    def __init__(self, hub, state_dir: Path):
        self.hub = hub
        self.path = Path(state_dir) / "bulletins.json"
        self.rx: deque[dict] = deque(maxlen=MAX_RX)     # vastaanotetut (uusin ensin)
        self.own: list[dict] = []                       # omat lähetettävät
        self.group_state: dict[str, dict] = {}          # ANSRVR: ryhmä → {joined, last_cq, last_keep, last_msg}
        self.new_count = 0
        self.home_fn = lambda: None                     # () → (lat, lon) kotisijainti, asetetaan sovelluksessa
        self._load()

    @property
    def cfg(self) -> dict:
        return self.hub.cfg

    # ---------------- tallennus
    def _load(self):
        try:
            d = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return
        now = time.time()
        self.own = [b for b in d.get("own") or [] if b.get("until", 0) > now][:MAX_OWN]
        self.group_state = {k: v for k, v in (d.get("groups") or {}).items() if GROUP_RE.match(k)}

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"own": self.own, "groups": self.group_state}, ensure_ascii=False), "utf-8")
            tmp.replace(self.path)
        except OSError as e:
            log.warning("Tiedotteiden tallennus: %s", e)

    # ---------------- vastaanotto
    def wanted(self, src: str, line: str, group: str, route: str) -> bool:
        if not self.cfg.get("bln", True):
            return False
        subs = self.cfg.get("bln_groups") or []
        if group and subs and group not in subs:
            return False                 # ryhmät valittu: muut ryhmätiedotteet pois (yleiset näkyvät)
        if route == "rf":
            return True
        if not self.cfg.get("bln_is", True):
            return False
        if group and group in subs:
            return True                  # tilattu ryhmä: mistä tahansa
        if group.startswith(WX_PREFIX) or any(src.startswith(p) for p in WX_PREFIX):
            return False
        km = int(self.cfg.get("bln_km", 1000) or 0)
        if not km:
            return True
        home = self.home_fn()
        if not home:
            return False
        from .prefixes import call_latlon
        pos = call_latlon(src)
        return bool(pos) and _km(home, pos) <= km

    def receive(self, src: str, addr: str, text: str, route: str) -> bool:
        """Saapunut BLN-viesti. True = käsitelty tiedotteena (myös jos suodatettu pois)."""
        if not self.cfg.get("bln", True):
            return False                 # tiedotteet pois: näkyvät muun kuullun liikenteen joukossa kuten ennen
        p = parse_addressee(addr) or parse_lenient(addr)
        if not p:
            return False
        line, group = p
        src = src.upper()
        own_calls = {c.split("-")[0] for c in self.hub.watch_bases()}
        if src.split("-")[0] in own_calls and any(b["addr"] == addr.upper() for b in self.own):
            return True                  # oma tiedote palasi (digi / iGate)
        if not self.wanted(src, line, group, route):
            return True
        text = (text or "").split("{")[0].strip()
        now = time.time()
        for b in self.rx:
            if b["from"] == src and b["addr"] == addr.upper():
                if b["text"] != text:
                    b.update(text=text, first=now, changed=True)
                    self.new_count += 1
                b["last"] = now
                b["count"] = b.get("count", 1) + 1
                if route not in b["route"].split("+"):
                    b["route"] = "+".join(sorted(set(b["route"].split("+")) | {route}, reverse=True))
                self.hub.touch()
                return True
        self.rx.appendleft({"from": src, "addr": addr.upper(), "line": line, "group": group, "text": text,
                            "first": now, "last": now, "count": 1, "route": route,
                            "kind": "ann" if not line.isdigit() else ("group" if group else "bln")})
        self.new_count += 1
        self.hub.touch()
        return True

    def group_message(self, src: str, text: str) -> str | None:
        """Saapunut viesti omaan kutsuun: onko se ANSRVR-ryhmän viesti (CQ RYHMÄ …)? Palauttaa ryhmän nimen."""
        m = re.match(r"^CQ\s+([A-Za-z0-9]{1,9})\b", text or "")
        if not m:
            return None
        g = m.group(1).upper()
        if g not in (self.cfg.get("groups") or []) and g not in self.group_state:
            return None
        st = self.group_state.setdefault(g, {})
        st["last_msg"] = time.time()
        return g

    # ---------------- omat tiedotteet
    def add_own(self, line: str, group: str, text: str, route: str, hours: int) -> dict:
        from .messaging import clean_text
        line, group = str(line or "").strip().upper(), str(group or "").strip().upper()
        if not re.match(r"^[0-9A-Z]$", line):
            raise ValueError(tr("Tiedotteen tunnus on 0–9 (tiedote) tai A–Z (ilmoitus)"))
        if group and (not re.match(r"^[A-Z0-9]{1,5}$", group) or not line.isdigit()):
            raise ValueError(tr("Ryhmätiedotteen tunnus on 0–9 ja ryhmän nimi enintään 5 kirjainta tai numeroa"))
        text = clean_text(text, True)[:67]
        if not text:
            raise ValueError(tr("Tiedotteen teksti puuttuu"))
        if route not in ROUTES:
            raise ValueError(tr("Virheellinen arvo: {x}", x=route))
        if int(hours) not in HOURS:
            raise ValueError(tr("Sallitut arvot: {v}", v=", ".join(map(str, HOURS))))
        if not self.cfg.get("login"):
            raise ValueError(tr("Aseta oma APRS-IS-tunnus ensin"))
        addr = addressee(line, group)
        now = time.time()
        self.own = [b for b in self.own if b["addr"] != addr]
        if len(self.own) >= MAX_OWN:
            raise ValueError(tr("Enintään {n} omaa tiedotetta kerrallaan", n=MAX_OWN))
        b = {"addr": addr, "line": line, "group": group, "text": text, "route": route, "created": now,
             "until": now + int(hours) * 3600, "next": now, "sent": 0, "last": None}
        self.own.append(b)
        self.save()
        self.hub.touch()
        return b

    def stop_own(self, addr: str):
        self.own = [b for b in self.own if b["addr"] != (addr or "").upper()]
        self.save()
        self.hub.touch()

    def _next_after(self, b: dict, now: float) -> float:
        n = b["sent"]
        if n < len(FIRST):
            return b["created"] + FIRST[n]
        return now + EVERY.get(b["route"], 1200)

    def due(self, now: float | None = None) -> list[dict]:
        """Lähetettävät omat tiedotteet nyt; vanhentuneet poistetaan."""
        now = now or time.time()
        before = len(self.own)
        self.own = [b for b in self.own if b["until"] > now]
        if len(self.own) != before:
            self.save()
            self.hub.touch()
        return [b for b in self.own if b["next"] <= now]

    def mark_sent(self, b: dict, now: float | None = None):
        now = now or time.time()
        b["sent"] += 1
        b["last"] = now
        b["next"] = max(now + 60, self._next_after(b, now))
        self.save()
        self.hub.touch()

    # ---------------- ANSRVR
    def group_cmd(self, action: str, group: str, text: str = "") -> dict:
        """Liity (J), eroa (U), viesti (CQ) tai jäsenyyden jatko (K). Lähetetään ANSRVR:lle tavallisena viestinä."""
        group = str(group or "").strip().upper()
        if not GROUP_RE.match(group):
            raise ValueError(tr("Virheellinen ryhmän nimi: {x}", x=group or "–"))
        if not self.cfg.get("login"):
            raise ValueError(tr("Aseta oma APRS-IS-tunnus ensin"))
        now = time.time()
        st = self.group_state.setdefault(group, {})
        if action == "cq":
            from .messaging import clean_text
            text = clean_text(text, bool(self.cfg.get("ascii")))
            if not text:
                raise ValueError(tr("Viestin teksti puuttuu"))
            wait = CQ_LIMIT - (now - float(st.get("last_cq") or 0))
            if wait > 0:
                raise ValueError(tr("ANSRVR sallii ryhmään yhden viestin 30 minuutissa: odota vielä {m} min",
                                    m=int(math.ceil(wait / 60))))
            body = f"CQ {group} {text}"[:67]
            st.update(last_cq=now, joined=now)
        elif action == "join":
            body = f"J {group}"
            st["joined"] = now
        elif action == "leave":
            body = f"U {group}"
            st["joined"] = None
        elif action == "keep":
            body = f"K {group}"
        else:
            raise ValueError(tr("Tuntematon toiminto"))
        st["last_keep"] = now
        groups = list(self.cfg.get("groups") or [])
        if action in ("join", "cq") and group not in groups:
            groups.append(group)
        if action == "leave" and group in groups:
            groups.remove(group)
        self.cfg["groups"] = groups[:10]
        self.save()
        entry = self.hub.aprs.send(ANSRVR, body, source="ryhmä")
        return {"group": group, "body": body, "status": entry.get("status")}

    def keepalive(self, now: float | None = None) -> str | None:
        """Jäsenyyksien jatko: yksi K-viesti kaikille ryhmille, kun edellisestä on yli 6 h."""
        now = now or time.time()
        groups = self.cfg.get("groups") or []
        if not groups or not self.cfg.get("groups_keep", True) or not self.cfg.get("enabled") or not self.cfg.get("login"):
            return None
        last = min(float(self.group_state.get(g, {}).get("last_keep") or 0) for g in groups)
        if now - last < KEEP_EVERY:
            return None
        body = ("K " + " ".join(groups))[:67]
        for g in groups:
            self.group_state.setdefault(g, {})["last_keep"] = now
        self.save()
        self.hub.aprs.send(ANSRVR, body, source="ryhmä")
        return body

    # ---------------- tila
    def snapshot(self) -> dict:
        now = time.time()
        while self.rx and now - self.rx[-1]["last"] > KEEP_S:
            self.rx.pop()
        groups = self.cfg.get("groups") or []
        return {"rx": [dict(b) for b in self.rx if now - b["last"] <= KEEP_S][:150],
                "own": [dict(b) for b in self.own],
                "groups": [{"name": g, **{k: v for k, v in self.group_state.get(g, {}).items()},
                            "cq_wait": max(0, int(CQ_LIMIT - (now - float(self.group_state.get(g, {}).get("last_cq") or 0))))}
                           for g in groups],
                "new": self.new_count}
