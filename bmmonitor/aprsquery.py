"""Vastaukset muiden asemien APRS-kyselyihin (0.52.0b3; APRS 1.0.1 luku 15).

Kysely on viesti omalle kutsulle ilman viestinumeroa: ?APRSD (suoraan kuullut), ?APRSH KUTSU (kuuluuko tämä asema), ?APRSM (odottavat
viestit), ?APRSO (omat objektit), ?APRSP (sijainti), ?APRSS (tilaviesti), ?APRST tai ?PING? (mitä reittiä kysely tuli), ?VER? (ohjelma).
Vastaus lähtee kerran, ilman kuittauspyyntöä, samaa reittiä kuin kysely tuli. Vain radioamatöörikutsuille ja rajoitetusti, jottei
kukaan voi varata kanavaa kyselyillä. Vastaukset ovat englanniksi, koska kysyjän kieltä ei tiedetä.
"""
from __future__ import annotations

import logging
import re
import time
from collections import deque

from .hamcall import is_ham_call

log = logging.getLogger("bmmonitor.aprsquery")

QUERY_RE = re.compile(r"^\?(APRS([A-Z?])|PING\?|VER\??)[ ]*([A-Z0-9-]{0,9})\s*$", re.I)
SAME_S = 30                      # sama kysely toista reittiä tai digin toistamana
PER_SRC = (6, 600)               # kyselyjä / aika asemalta
TOTAL = (15, 600)                # vastauksia / aika kaikille
BEACON_GAP, OBJECT_GAP = 120, 600
HEARD_S, HISTORY_S = 3600, 8 * 3600
LIST = "?APRSD ?APRSH ?APRSM ?APRSO ?APRSP ?APRSS ?APRST ?VER?"


def is_query(text: str) -> bool:
    return bool(QUERY_RE.match(text or ""))


class Queries:
    """MessagingHub.queries"""

    def __init__(self, hub):
        self.hub = hub
        self.seen: dict[tuple, float] = {}
        self.by_src: dict[str, deque] = {}
        self.total: deque[float] = deque()
        self.objects_at = 0.0

    def mine(self, addressee: str) -> bool:
        """Vain ohjelman omat tunnukset: viestitunnus ja majakan kutsu. Radioiden puolesta ei vastata."""
        st = self.hub.station
        return bool(addressee) and addressee in {(self.hub.cfg.get("login") or "").upper(), (st.beacon_call() if st is not None else "") or ""}

    def handle(self, src: str, addressee: str, text: str, mid: str, route: str, path: str = "") -> bool:
        """True = kysely, johon vastattiin tai joka ohitettiin; False = tavallinen viesti."""
        m = QUERY_RE.match(text or "")
        if not m or not self.hub.cfg.get("queries", True) or not self.mine(addressee) or src == addressee or not is_ham_call(src):
            return False
        now, q, arg = time.time(), m[1].upper(), m[3].upper()
        if now - self.seen.get((src, q, arg), 0) < SAME_S:
            return True
        self.seen = {k: t for k, t in self.seen.items() if now - t < SAME_S}
        self.seen[(src, q, arg)] = now
        self.hub.aprs_msgs.appendleft({"time": now, "dir": "in", "from": src, "to": addressee, "text": text, "route": route, "msgid": mid,
                                       "status": "kysely", "cmd": True})
        self.hub.touch()
        d = self.by_src.setdefault(src, deque())
        for x, (n, s) in ((d, PER_SRC), (self.total, TOTAL)):
            while x and now - x[0] > s:
                x.popleft()
            if len(x) >= n:
                log.info("APRS-kysely %s asemalta %s: liikaa kyselyjä, ei vastata", q, src)
                return True
        d.append(now)
        self.total.append(now)
        if len(self.by_src) > 500:
            self.by_src = {k: v for k, v in self.by_src.items() if v and now - v[-1] < PER_SRC[1]}
        try:
            reply = self.answer(src, "PING" if q == "PING?" else "VER" if q.startswith("VER") else m[2].upper(), arg, path, now)
        except Exception:  # noqa: BLE001
            log.exception("APRS-kysely")
            return True
        log.info("APRS-kysely %s asemalta %s (%s): %s", q, src, route, reply or "-")
        if reply:
            r = "rf" if route == "rf" and self.hub.rf_ready() else "is"
            if r == "is" and (not self.hub.aprs.connected or self.hub.aprs.verified is False):
                return True                          # vastaus ei saa jäädä jonoon ja lähteä myöhässä
            self.hub.aprs.send(src, reply[:67], source="kysely", src=addressee, route=r, no_ack=True)
        return True

    # ---------------- vastaukset ----------------
    def answer(self, src: str, q: str, arg: str, path: str, now: float) -> str:
        st, rx = self.hub.station, self.hub.rf
        if q == "D":
            return self._directs(rx, now)
        if q == "H":
            return self._heard(rx, arg or src, now)
        if q in ("T", "PING"):
            return f"PATH= {path}" if path else "PATH= unknown"
        if q == "M":
            self.hub.waiting.heard(src, "rf", now)              # kyselypaketti itse on voinut jo vapauttaa viestin
            n = sum(o["to"] == src and o["state"] != "wait" for o in self.hub.waiting.items)
            for e in list(self.hub.aprs.pending.values()):
                if e["to"] == src and e["status"] == "lähetetty" and now - (e.get("sent_time") or 0) > 15:
                    e["status"] = "uudelleen"
                    self.hub.enqueue(e)
                    n += 1
            return "" if n else f"No messages for {src}"
        if q == "O":
            obs = st.objects if st is not None else None
            live = [o for o in obs.items if o.get("kill") is None] if obs else []
            if not live:
                return "No objects"
            if now - self.objects_at >= OBJECT_GAP:
                self.objects_at = now
                for o in live:
                    o["next"] = now
                st.wake.set()
            return ""
        if q == "P":
            if st is None or not st.beacon.get("enabled"):
                return "No position beacon"
            if now - (st.status.get("beacon_at") or 0) >= BEACON_GAP:
                st.send_beacon()
            return ""
        if q == "S" and st is not None and (st.beacon.get("status") or "off") != "off":
            if now - (st.status.get("status_at") or 0) >= BEACON_GAP:
                st.send_status()
            return ""
        if q == "?":
            return LIST
        if q in ("S", "VER"):
            from . import __version__
            return f"Monitor for Amateur Radio {__version__}"
        return ""

    def _directs(self, rx, now: float) -> str:
        """Suoraan kuullut viimeisen tunnin ajalta, uusin ensin; niin monta kuin yhteen viestiin mahtuu."""
        rows = rx.db.execute("SELECT src, MAX(ts) FROM packets WHERE direct = 1 AND ts > ? GROUP BY src ORDER BY 2 DESC LIMIT 40", (now - HEARD_S,)).fetchall() \
            if rx is not None else []
        out = "Directs="
        for call, _ in rows:
            if is_ham_call(call) and not self.mine(call) and len(out) + 1 + len(call) <= 67:
                out += " " + call
        return out if out != "Directs=" else "Directs= none in 60 min"

    @staticmethod
    def _heard(rx, call: str, now: float) -> str:
        rows = rx.db.execute("SELECT ts, direct, via FROM packets WHERE src = ? AND ts > ? ORDER BY ts DESC LIMIT 500", (call, now - HISTORY_S)).fetchall() \
            if rx is not None else []
        if not rows:
            return f"{call} not heard in 8 h"
        ts, direct, via = rows[0]
        return f"{call} heard {int((now - ts) // 60)} min ago {'direct' if direct else 'via ' + (via or 'digi')}, {len(rows)} pkts in 8 h"
