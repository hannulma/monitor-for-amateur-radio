"""Radiopaneeli (0.51): radion taajuus, moodi, bandit, muistipaikat ja säädöt Hamlibin rigctld:n kautta.

Mitään radiomallia ei kovakoodata: Hamlib kertoo, mitä radio osaa (dump_caps), ja paneeli näyttää vain ne säädöt.
Muistipaikat, bandien viimeisimmät taajuudet ja A/B ovat ohjelman omia, joten ne toimivat kaikilla ohjattavilla radioilla.

Majakan suojaus: APRS-merkityt muistipaikat ovat radion APRS-taajuudet. Kun radion ohjaus kertoo radion olevan muualla,
majakka, digi, iGate ja viestit eivät lähetä sillä radiolla (txroute.TxRoutes.off_aprs). Ohjelma ei koskaan avaa lähetintä täältä.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path

from . import rigctl
from .i18n import tr

log = logging.getLogger("bmmonitor.rigdesk")

HZ_MIN, HZ_MAX = 100_000, 1_300_000_000
MEM_MAX = 100
MEM_NAME = 20
MODE_RE = re.compile(r"^[A-Z0-9-]{1,10}$")
CAPS_TRIES, CAPS_RETRY = 3, 60    # ominaisuuksien kysely enintään kolmesti, jos ohjaus ei osaa vastata (esim. pelkkä PTT-silta); väli s
LIVE_MIN = 0.7                    # paneelin kyselyjen väli radiota kohti; useampi selain käyttää samaa vastausta
LIVE_WAIT = 0.5                   # paneelin vastaus lähtee viimeistään näin pian tunnetuilla tiedoilla; radio luetaan taustalla loppuun
BAD_TRIES, BAD_RETRY = 2, 600     # radio ei osaa vastata kyselyyn: kahden yrityksen jälkeen kysytään uudelleen vasta näin pitkän ajan päästä (s)
SLOW_EVERY = 5.0                  # hitaasti muuttuvat (teho, kohinasalpa, ääni, toistinväli, split)
LOST_KEEP = 600                   # radio lakkasi vastaamasta: viimeisin taajuus ratkaisee vielä näin kauan
TX_GUARD = 5                      # ohjelman omasta lähetyksestä vähintään näin kauan ennen taajuuden vaihtoa (s)
# Bandit: tunnus, alaraja, yläraja, ensimmäinen taajuus (sen jälkeen bandin viimeisin), moodi
BANDS = (("160m", 1_810_000, 2_000_000, 1_850_000, "LSB"), ("80m", 3_500_000, 4_000_000, 3_700_000, "LSB"),
         ("60m", 5_250_000, 5_450_000, 5_354_000, "USB"), ("40m", 7_000_000, 7_300_000, 7_100_000, "LSB"),
         ("30m", 10_100_000, 10_150_000, 10_120_000, "CW"), ("20m", 14_000_000, 14_350_000, 14_200_000, "USB"),
         ("17m", 18_068_000, 18_168_000, 18_130_000, "USB"), ("15m", 21_000_000, 21_450_000, 21_250_000, "USB"),
         ("12m", 24_890_000, 24_990_000, 24_950_000, "USB"), ("10m", 28_000_000, 29_700_000, 28_500_000, "USB"),
         ("6m", 50_000_000, 54_000_000, 50_150_000, "USB"), ("4m", 70_000_000, 70_500_000, 70_200_000, "USB"),
         ("2m", 144_000_000, 148_000_000, 145_500_000, "FM"), ("70cm", 430_000_000, 450_000_000, 433_500_000, "FM"),
         ("23cm", 1_240_000_000, 1_300_000_000, 1_297_500_000, "FM"))
BAND = {b[0]: b for b in BANDS}
HF_BANDS = tuple(b[0] for b in BANDS if b[1] < 60_000_000)
OWN_BANDS = {"hf": tuple(b[0] for b in BANDS if b[1] < 30_000_000), **{b: (b,) for b in ("6m", "4m", "2m", "70cm", "23cm")}}     # käyttäjän valinta
# APRS-taajuus maittain (sigidwiki.com/wiki/APRS); muualla ITU-alueella 1 on 144,800
APRS_2M = {**dict.fromkeys(("US", "CA", "MX", "CO", "CL", "ID", "MY", "TH"), 144_390_000), "NZ": 144_575_000, "CN": 144_640_000,
           "TW": 144_640_000, "JP": 144_660_000, "AR": 144_930_000, "UY": 144_930_000, "AU": 145_175_000, "BR": 145_570_000}
# ITU-alueet 2 ja 3 niin kuin niillä on merkitystä: FM-kutsutaajuudet ja HF-APRS
R2 = frozenset("US CA MX CO CL AR UY BR PE EC VE BO PY GY SR CU DO HT JM PR PA CR NI HN GT SV BZ TT BS GL".split())
R3 = frozenset("AU NZ JP CN TW KR KP IN PK BD LK NP BT MM TH LA KH VN MY SG ID PH BN TL PG FJ IR AF MN VU SB NC".split())
CALLING = {1: (145_500_000, 433_500_000), 2: (146_520_000, 446_000_000), 3: (145_000_000, 433_000_000)}
SAT_HZ = 145_825_000


def region(cc: str) -> int:
    cc = (cc or "").upper()
    return 0 if not cc else 2 if cc in R2 else 3 if cc in R3 else 1


def band_of(hz: float | None) -> str:
    return next((b[0] for b in BANDS if hz and b[1] <= hz <= b[2]), "")


def rig_mode(label: str, hz: float, modes: list) -> str:
    """Spotin lähetelaji → radion moodi: puhe LSB alle 10 MHz (60 m USB), muuten USB; digi radion datamoodilla, jos sellainen on."""
    m, lsb = label.upper(), hz < 10_000_000 and band_of(hz) != "60m"
    if m in ("USB", "LSB", "AM", "FM"):
        return m
    if m in ("CW", "RTTY"):
        return m if not modes or m in modes else "LSB" if m == "RTTY" else "CW"
    if m in ("SSB", "PHONE", "", "FREEDV"):
        return "LSB" if lsb else "USB"
    return "PKTUSB" if "PKTUSB" in modes else "USB"


def entry(n: str, hz: int, m: str, aprs: bool = False, **kw) -> dict:
    return {"n": n, "hz": int(hz), "m": m, "aprs": aprs, "tone": 0, "sh": "", "of": 0, **kw}


def default_mem(use: str, cc: str) -> list[dict]:
    """Valmiit muistipaikat radion käytön ja maan mukaan. HF-APRS: 300 bd, äänet 1600/1800 Hz (SA7SKY 1.3.2022)."""
    rg, iss = region(cc), entry("ISS", SAT_HZ, "FM")
    if use == "sat":
        return [{**iss, "aprs": True}]
    if use == "lora":             # LoRa-laitteen taajuus asetetaan laitteessa
        return []
    if use == "hf":
        out = [entry("APRS 30 m", 10_147_600, "USB", True)]
        if rg in (0, 1):
            out = [entry("APRS 40 m", 7_047_600, "USB", True), *out, entry("APRS 20 m", 14_103_000, "LSB", True)]
        elif rg == 3:
            out.append(entry("APRS 20 m", 14_096_600, "USB", True))
        return out
    call = CALLING.get(rg or 1)
    if use == "uhf":
        return ([entry("APRS 70 cm", 432_500_000, "FM", True)] if rg in (0, 1) else []) + ([entry("FM 70 cm", call[1], "FM")] if rg else [])
    if not rg:                    # sijaintia ei tiedetä: molemmat yleisimmät, eikä suojaus rajoita ennen kuin käyttäjä muokkaa listaa
        return [entry("APRS EU", 144_800_000, "FM", True), entry("APRS US", 144_390_000, "FM", True), iss]
    hz = APRS_2M.get((cc or "").upper()) or (144_390_000 if rg == 2 else 144_800_000 if rg == 1 else 0)
    return ([entry("APRS", hz, "FM", True)] if hz else []) + [iss, entry("FM 2 m", call[0], "FM")]


def normalize_mem(items) -> list[dict]:
    if not isinstance(items, list) or len(items) > MEM_MAX:
        raise ValueError(tr("Enintään {n} muistipaikkaa", n=MEM_MAX))
    out = []
    for it in items:
        try:
            hz, tone, of = int(it.get("hz") or 0), int(it.get("tone") or 0), int(it.get("of") or 0)
            m, sh = str(it.get("m") or "").upper(), str(it.get("sh") or "")
        except (TypeError, ValueError, AttributeError):
            raise ValueError(tr("Virheellinen valinta")) from None
        if not HZ_MIN <= hz <= HZ_MAX:
            raise ValueError(tr("Virheellinen taajuus: {x}", x=hz / 1e6))
        if (m and not MODE_RE.match(m)) or sh not in ("", "+", "-") or not (tone == 0 or 600 <= tone <= 2600) or not 0 <= of <= 50_000_000:
            raise ValueError(tr("Virheellinen valinta"))
        n = re.sub(r"[\x00-\x1f]", "", str(it.get("n") or "")).strip()[:MEM_NAME]
        out.append(entry(n or f"{hz / 1e6:.4f}", hz, m, bool(it.get("aprs")), tone=tone, sh=sh, of=of))
    return out


def centre(hz: float, mode: str) -> float:
    """Pakettiäänten (1600/1800 Hz) keskitaajuus: esimerkiksi 10,1476 USB ja 10,151 LSB ovat sama kanava."""
    m = (mode or "").upper()
    return hz + 1700 if m.endswith("USB") else hz - 1700 if m.endswith("LSB") else hz


def same_channel(hz: float, mode: str, e: dict) -> bool:
    if e["hz"] >= 60_000_000:
        return abs(hz - e["hz"]) <= 5000
    return abs(centre(hz, mode) - centre(e["hz"], e["m"])) <= 1000


class RigDesk:
    """AprsRx:n radioiden ohjauspaneeli. rx.rig_state = 2 s välein luettu taajuus ja moodi (radio on totuus)."""

    def __init__(self, rx, path: Path | None = None):
        self.rx, self.path = rx, path
        self.caps: dict[str, dict] = {}          # radio-id → parse_caps + "spec", "at"
        self.vals: dict[str, dict] = {}          # radio-id → {"s", "pwr", "sql", "tone", "sh", "of", "split", "tx_hz", "t", "slow"}
        self.locks: dict[str, asyncio.Lock] = {}
        self.bad: dict[str, dict] = {}           # radio-id → {komento: [epäonnistumisia peräkkäin, seuraava yritys]}
        self.reads: dict[str, asyncio.Task] = {}
        self.last: dict[str, dict] = {}          # radio-id → {"bands": {bandi: [hz, moodi]}, "ab": {...}, "vm", "mi"}
        self._save_task = None
        try:
            d = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
            self.last = {k: v for k, v in d.items() if isinstance(v, dict)}
        except (OSError, ValueError):
            log.warning("rigdesk.json ei kelpaa, aloitetaan tyhjästä")

    # ---------------- asetukset ----------------
    def radio(self, rid: str) -> dict:
        return next((r for r in self.rx.cfg.get("radios") or [] if r.get("id") == rid), {})

    def cc(self) -> str:
        act = getattr(self.rx.mon, "act", None)
        try:
            return (act.home_cc() if act else "") or ""
        except Exception:  # noqa: BLE001
            return ""

    def use(self, r: dict) -> str:
        return r.get("band") or "vhf"

    def mem(self, r: dict) -> list[dict]:
        return r["mem"] if isinstance(r.get("mem"), list) else default_mem(self.use(r), self.cc())

    def mem_of(self, rid: str) -> dict:
        return self.last.setdefault(rid, {})

    # ---------------- majakan suojaus ----------------
    def aprs(self, rid: str) -> bool | None:
        """Onko radio APRS-taajuudella: True / False / None = ei tiedetä (ei ohjausta, ei vastaa tai APRS-taajuuksia ei ole)."""
        st = (getattr(self.rx, "rig_state", None) or {}).get(rid) or {}
        r = self.radio(rid)
        if not r or not st.get("hz") or not (st.get("ok") or time.time() - (st.get("at") or 0) < LOST_KEEP):
            return None
        chans = [e for e in self.mem(r) if e.get("aprs")]
        if not chans or (not isinstance(r.get("mem"), list) and not self.cc() and self.use(r) != "sat"):
            return None
        return any(same_channel(st["hz"], st.get("mode") or "", e) for e in chans)

    def home(self, r: dict) -> int | None:
        """Muistipaikka, jolle radio palautetaan: viimeksi käytetty APRS-taajuus, muuten saman bandin tai listan ensimmäinen."""
        mem, st = self.mem(r), self.rx.rig_state.get(r["id"]) or {}
        idx = [i for i, e in enumerate(mem) if e.get("aprs")]
        last, b = self.mem_of(r["id"]).get("aprs"), band_of(st.get("hz"))
        return next((i for i in idx if [mem[i]["hz"], mem[i]["m"]] == last),
                    next((i for i in idx if b and band_of(mem[i]["hz"]) == b), idx[0] if idx else None))

    def back(self, rid: str) -> dict | None:
        """APRS-taajuus, jolle ohjelma voi radion nyt palauttaa ({n, hz}), tai None, jos sen voi vaihtaa vain radiosta."""
        r, st = self.radio(rid), self.rx.rig_state.get(rid) or {}
        i = self.home(r) if r and st.get("ok") and not st.get("no_set") and (self.caps.get(rid) or {}).get("freq") else None
        return None if i is None else {k: self.mem(r)[i][k] for k in ("n", "hz")}

    # ---------------- ominaisuudet ----------------
    async def load_caps(self, rid: str, addr: str, spec: str):
        """Kysytään kerran, kun radio on vastannut (ja uudelleen, kun ohjauksen asetukset muuttuvat)."""
        c = self.caps.get(rid)
        n = c["n"] if c and c["spec"] == spec else 0
        if n and (c.get("known") or n >= CAPS_TRIES or time.time() - c["at"] < CAPS_RETRY):
            return
        res = (await rigctl.ext(addr, ["\\dump_caps"], 3.0))[0]
        c = rigctl.parse_caps(res[1]) if res[0] == 0 else rigctl.parse_caps([])
        if not c["known"]:        # muu rigctld-palvelin: taajuutta ja moodia voi yrittää, muita säätöjä ei näytetä
            c.update(freq=True, mode=True, modes=["LSB", "USB", "CW", "AM", "FM"])
        self.caps[rid] = {**c, "spec": spec, "at": time.time(), "n": n + 1}
        self.bad.pop(rid, None)
        log.info("Radion %s ohjaus: %s", rid, c["model"] or "ei ominaisuuslistaa")
        self.rx.mon.touch()

    def _bad(self, rid: str, *cmds: str) -> bool:
        b = self.bad.get(rid) or {}
        return any(b.get(x, (0,))[0] >= BAD_TRIES for x in cmds)

    def can(self, rid: str, k: str) -> bool:
        """Osaako radio säädön: Hamlibin luettelon mukaan ja niin, ettei radio ole hylännyt sitä koskevia kyselyjä.
        Teho vain merkeiltä, joiden tehon voi lukea sitä muuttamatta (rigctl.SAFE_POWER_READ)."""
        c = self.caps.get(rid) or {}
        have = {"s": "STRENGTH" in (c.get("get") or []), "pwr": "RFPOWER" in (c.get("set") or []) and bool(c.get("pwr_read")), "sql": "SQL" in (c.get("set") or [])}.get(k, bool(c.get(k)))
        return have and not self._bad(rid, *{"tone": ("u TONE", "c"), "shift": ("r",), "split": ("s",), "sql": ("l SQL",)}.get(k, ()))

    def bands(self, r: dict) -> list[str]:
        """Bandit, jotka radio kattaa: käyttäjän valinta, muuten radion ilmoitus ja viimeiseksi radion käyttö. Valinta on tarpeen, kun radio
        esittäytyy toisena mallina (esim. FM-radion ohjaussilta HF-radiona)."""
        own = [x for g in r.get("bands") or [] for x in OWN_BANDS.get(g, ())]
        if own:
            return [b[0] for b in BANDS if b[0] in own]
        rng = (self.caps.get(r["id"]) or {}).get("ranges") or []
        if rng:
            return [b[0] for b in BANDS if any(lo <= b[3] <= hi for lo, hi in rng)]
        return list(HF_BANDS) if self.use(r) == "hf" else ["2m", "70cm"]

    # ---------------- tila ----------------
    def note(self, rid: str):
        """Radion taajuus luettu: bandin viimeisin taajuus muistiin; käsin käännetty radio poistuu muistipaikalta."""
        st, u = self.rx.rig_state.get(rid) or {}, self.mem_of(rid)
        if not st.get("ok") or not st.get("hz"):
            return
        hz, mode = int(st["hz"]), st.get("mode") or ""
        mem = self.mem(self.radio(rid))
        at = next(([e["hz"], e["m"]] for e in mem if e.get("aprs") and same_channel(hz, mode, e)), None)
        if at and u.get("aprs") != at:
            u["aprs"] = at
            self.save_soon()
        if u.get("vm") == "M":
            i = u.get("mi") or 0
            if not 0 <= i < len(mem) or abs(mem[i]["hz"] - hz) > 10:
                u["vm"] = "V"
        b = band_of(hz)
        if b and u.get("vm") != "M" and u.setdefault("bands", {}).get(b) != [hz, mode]:
            u["bands"][b] = [hz, mode]
            self.save_soon()

    def state(self, r: dict) -> dict:
        """Yhden radion tila räkkiin ja paneeliin."""
        rid = r["id"]
        ln = self.rx.links.get(rid)
        lst = ln.status if ln else {}
        from .radios import describe
        o = {"id": rid, "name": r.get("name") or describe(r), "type": r["type"], "use": self.use(r), "tx": bool(ln is not None and ln.can_tx()) or bool(r.get("tx")),
             "active": ln is not None, "connected": bool(lst.get("connected")), "error": lst.get("error"), "count": lst.get("count", 0),
             "last": lst.get("last"), "tx_at": lst.get("tx_at"), "rig": None}
        if (r.get("rig") or {}).get("kind", "none") == "none":
            return o
        st, c, v, u = self.rx.rig_state.get(rid) or {}, self.caps.get(rid) or {}, self.vals.get(rid) or {}, self.mem_of(rid)
        mem = self.mem(r)
        ab = u.get("ab") or {}
        o["rig"] = {"ok": bool(st.get("ok")), "error": st.get("error") or "", "hz": st.get("hz"), "mode": st.get("mode") or "", "no_set": bool(st.get("no_set")),
                    "model": c.get("model", ""), "band": band_of(st.get("hz")), "bands": self.bands(r), "modes": c.get("modes") or [],
                    "can": {k: self.can(rid, k) for k in ("freq", "mode", "tone", "shift", "split", "s", "pwr", "sql")},
                    "min": c.get("steps") or {}, "tones": c.get("tones") or [], **{k: v.get(k) for k in ("s", "pwr", "sql", "tone", "sh", "of", "split", "tx_hz")},
                    "vm": u.get("vm") or "V", "mi": u.get("mi") or 0, "mem": mem, "mem_own": isinstance(r.get("mem"), list),
                    "act": ab.get("act") or "A", "other": self.other(r), "aprs": self.aprs(rid), "sat": self.rx.routes.tuned_sat(rid)}
        return o

    def other(self, r: dict) -> list:
        """A/B: toisen taajuuden muisti. Ensimmäisellä kerralla APRS-taajuus tai ensimmäinen muistipaikka."""
        x = (self.mem_of(r["id"]).get("ab") or {}).get("other")
        if x:
            return x
        mem = self.mem(r)
        e = next((e for e in mem if e["aprs"]), mem[0] if mem else None)
        return [e["hz"], e["m"]] if e else [BAND[self.bands(r)[0]][3], BAND[self.bands(r)[0]][4]]

    def all(self) -> list[dict]:
        on = bool(self.rx.cfg.get("enabled"))
        rows = self.rx.all_radios() if hasattr(self.rx, "all_radios") else self.rx.cfg.get("radios") or []      # myös SDR-tikut
        return [self.state(r) for r in rows if r.get("enabled") and (on or r["type"] == "rig")]

    # ---------------- lukeminen ----------------
    def lock(self, rid: str) -> asyncio.Lock:
        return self.locks.setdefault(rid, asyncio.Lock())

    async def live(self, only: str = ""):
        """Avoimen paneelin kysely: taajuus, moodi ja signaali; hitaasti muuttuvat harvemmin. Hidas tai vastaamaton radio ei
        viivytä paneelia: lukeminen jatkuu taustalla ja näkyy seuraavassa kyselyssä."""
        ids = [r["id"] for r in self.rx._rigs() if not only or r["id"] == only]
        for rid in ids:
            if not (rid in self.reads and not self.reads[rid].done()):
                self.reads[rid] = asyncio.get_running_loop().create_task(self._read_safe(rid))
        if ids:
            await asyncio.wait([self.reads[rid] for rid in ids], timeout=LIVE_WAIT)

    async def _read_safe(self, rid: str):
        try:
            await self._read(rid)
        except Exception:  # noqa: BLE001
            log.exception("Radion %s lukeminen", rid)

    async def _read(self, rid: str, force: bool = False):
        lk, v, c = self.lock(rid), self.vals.setdefault(rid, {}), self.caps.get(rid)
        if not c or (not force and (lk.locked() or time.time() - v.get("t", 0) < LIVE_MIN)):
            return
        async with lk:
            await self._read_locked(rid, force)

    async def _read_locked(self, rid: str, force: bool = False):
        v, c, addr, now = self.vals.setdefault(rid, {}), self.caps.get(rid) or {}, self.rx.rig_addr(rid), time.time()
        if not addr or not c.get("known"):
            q = await rigctl.query(addr, 2.5) if addr else {"ok": False}
            self._freq(rid, q.get("hz") if q.get("ok") else None, q.get("mode") or "")
            v["t"] = time.time()
            return
        cmds = ["f", "m"] + (["l STRENGTH"] if "STRENGTH" in c["get"] else [])
        slow = force or now - v.get("slow", 0) > SLOW_EVERY
        if slow:
            cmds += [f"l {k}" for k in ("RFPOWER", "SQL") if k in c["set"] and k in c["get"] and (k != "RFPOWER" or c.get("pwr_read"))]
            cmds += (["u TONE", "c"] if c["tone"] else []) + (["r"] if c["shift"] else []) + (["o"] if c["shift"] and c["offs"] else []) + (["s"] if c["split"] else [])
        bad = self.bad.setdefault(rid, {})
        cmds = cmds[:2] + [x for x in cmds[2:] if not self._bad(rid, x) or now > bad[x][1]]
        res = dict(zip(cmds, await rigctl.ext(addr, cmds, 2.5)))
        for x in cmds[2:] if res["f"][0] == 0 else []:
            if res[x][0] == 0:
                bad.pop(x, None)
                continue
            bad[x] = [bad.get(x, (0,))[0] + 1, now + BAD_RETRY]
            if bad[x][0] == BAD_TRIES:
                log.info("Radio %s ei vastaa kyselyyn %s (%s): sitä ei kysytä jatkuvasti", rid, x, res[x][0])
            if res[x][0] is None:                 # yhteys katkesi tähän kyselyyn: loput jäivät kysymättä
                break
        hz = _num(rigctl.ext_value(res["f"], "Frequency"))
        self._freq(rid, hz, rigctl.ext_value(res["m"], "Mode") or "")
        val = lambda k, lab="": rigctl.ext_value(res[k], lab) if k in res else None     # noqa: E731
        if "l STRENGTH" in res:
            v["s"] = _num(val("l STRENGTH"))
        if slow:
            for k, cmd in (("pwr", "l RFPOWER"), ("sql", "l SQL")):
                if cmd in res:
                    v[k] = _num(val(cmd))
            if "u TONE" in res:
                v["tone"] = int(_num(val("c", "CTCSS Tone")) or 0) if val("u TONE") == "1" else 0
            if "r" in res:
                x = val("r", "Rptr Shift") or ""
                v["sh"] = x if x in ("+", "-") else ""
            if "o" in res:
                v["of"] = int(_num(val("o", "Rptr Offset")) or 0)
            if "s" in res:
                v["split"] = val("s", "Split") == "1"
                # lähetystaajuus vain splitillä: osa radioista käy kyselyn ajaksi toisella VFO:lla
                v["tx_hz"] = _num(rigctl.ext_value((await rigctl.ext(addr, ["i"], 2.5))[0], "TX Frequency")) if v["split"] else None
            v["slow"] = now
        v["t"] = time.time()

    def _freq(self, rid: str, hz: float | None, mode: str):
        if hz:
            old = self.rx.rig_state.get(rid) or {}
            self.rx.rig_state[rid] = {**old, "ok": True, "hz": int(hz), "mode": mode or old.get("mode", ""), "at": time.time(), "error": ""}
            if (old.get("hz"), old.get("mode")) != (int(hz), mode):
                self.rx.mon.touch()
            self.note(rid)

    # ---------------- asettaminen ----------------
    async def set(self, rid: str, op: str, val=None) -> dict:
        """Yksi säätö. Radio on totuus: palauttaa radiosta luetun tilan."""
        r, addr = self.radio(rid), self.rx.rig_addr(rid)
        if not addr:
            raise ValueError(tr("Radiolla ei ole radion ohjausta"))
        async with self.lock(rid):
            self.rx.rig_busy.add(rid)
            try:
                if op in ("level", "tone", "shift"):
                    await self._adjust(rid, addr, op, val)
                else:
                    await self._qsy_guard(rid, addr)
                    await self._tune(r, addr, op, val)
                await self._read_locked(rid, True)
            finally:
                self.rx.rig_busy.discard(rid)
        self.save_soon()
        self.rx.mon.touch()
        return self.state(r)

    async def _qsy_guard(self, rid: str, addr: str):
        """Taajuutta ei vaihdeta lähetyksen aikana: ei ohjelman omassa eikä muun ohjelman (radio kertoo lähettävänsä)."""
        ln, c = self.rx.links.get(rid), self.caps.get(rid) or {}
        if ln is not None and time.time() - (ln.status.get("tx_at") or 0) < TX_GUARD:
            raise ValueError(tr("Radio lähettää – yritä hetken päästä"))
        if c.get("known") and c.get("ptt") and rigctl.ext_value((await rigctl.ext(addr, ["t"], 2.5))[0], "PTT") not in (None, "0"):
            raise ValueError(tr("Radio lähettää – yritä hetken päästä"))

    async def _do(self, rid: str, addr: str, cmds: list[str], optional: int = 0):
        """Komennot järjestyksessä; viimeiset `optional` saavat epäonnistua (esim. radio ei tue toistinväliä tällä bandilla)."""
        c = self.caps.get(rid) or {}
        must, rest = cmds[:len(cmds) - optional], cmds[len(cmds) - optional:]
        if not c.get("known"):                     # muu rigctld-palvelin: vain perusmuotoiset F- ja M-komennot
            for x in cmds:
                ok = await rigctl.plain(addr, x.replace(" -1", " 0"))
                if not ok and x in must:
                    if x.startswith("F "):
                        self.no_set(rid)
                    raise ValueError(tr("Radio ei hyväksynyt säätöä"))
            return
        for x, (code, _) in zip(must, await rigctl.ext(addr, must, 6.0)):
            if code != 0:
                log.info("Radio %s: %s → %s", rid, x, code)
                if x.startswith("F ") and code is not None:
                    self.no_set(rid)
                raise ValueError(tr("Radio ei vastannut") if code is None else tr("Radio ei hyväksynyt säätöä"))
        for x, (code, _) in zip(rest, await rigctl.ext(addr, rest, 6.0) if rest else []):
            if code != 0:
                log.info("Radio %s: %s → %s (ohitettiin)", rid, x, code)

    def no_set(self, rid: str):
        """Ohjaus hylkäsi vaihdon (esim. pelkkä lähettimen avaus -silta, joka ilmoittaa kiinteän taajuuden): paneeli näyttää jatkossa
        vain taajuuden ja syyn, kunnes radion ohjauksen asetuksia muutetaan."""
        self.rx.rig_state[rid] = {**(self.rx.rig_state.get(rid) or {}), "no_set": True}
        self.rx.mon.touch()
        raise ValueError(tr("Radion ohjaus ei salli taajuuden vaihtoa (esim. pelkkä lähettimen avaus -silta)"))

    async def _adjust(self, rid: str, addr: str, op: str, val):
        c = self.caps.get(rid) or {}
        if op == "level":
            k, x = str((val or {}).get("k") or ""), float((val or {}).get("v") or 0)
            name = {"pwr": "RFPOWER", "sql": "SQL"}.get(k)
            if name not in (c.get("set") or []) or not self.can(rid, k):
                raise ValueError(tr("Radio ei tue tätä säätöä"))
            x = max((c.get("steps") or {}).get(name) or 0, min(1.0, x))
            await self._do(rid, addr, [f"L {name} {x:.3f}"])
        elif op == "tone":
            t = int(val or 0)
            if not self.can(rid, "tone") or (t and t not in c["tones"]):
                raise ValueError(tr("Radio ei tue tätä säätöä"))
            await self._do(rid, addr, [f"C {t}", "U TONE 1"] if t else ["U TONE 0"])
        else:
            if not self.can(rid, "shift") or val not in ("", "+", "-"):
                raise ValueError(tr("Radio ei tue tätä säätöä"))
            if val and self.aprs(rid):            # majakka lähtisi toistinvälin verran sivuun
                raise ValueError(tr("APRS-taajuudella lähetetään samalla taajuudella: toistinväli ja split eivät ole käytössä"))
            await self._do(rid, addr, [f"R {val or 'None'}"])

    async def _tune(self, r: dict, addr: str, op: str, val):
        rid, u, st = r["id"], self.mem_of(r["id"]), self.rx.rig_state.get(r["id"]) or {}
        cur, mem = [int(st.get("hz") or 0), st.get("mode") or ""], self.mem(r)
        if op == "aprs":                          # takaisin APRS-taajuudelle (majakan odotusilmoitus)
            i = self.home(r)
            op, val = "mem", -1 if i is None else i
        if op == "freq":
            await self._goto(rid, addr, int(float(val or 0)), "")
            u["vm"] = "V"
        elif op == "chan":                        # aseman ilmoittama kuuntelutaajuus (asemakortti): FM, toistinväli ja CTCSS mukana
            v = val if isinstance(val, dict) else {}
            e = {**normalize_mem([{"hz": v.get("hz"), "m": "FM", "tone": v.get("tone"), "sh": v.get("sh"), "of": v.get("of"), "n": "QSY"}])[0], "aprs": False}
            await self._goto(rid, addr, e["hz"], "FM", e)
            u["vm"] = "V"
        elif op == "spot":                        # HF-lista ja aktivoinnit: {hz, m: lähetelaji, tx: oma lähetystaajuus (split)}
            await self._spot(rid, addr, val if isinstance(val, dict) else {})
            u["vm"] = "V"
        elif op == "mode":
            m = str(val or "").upper()
            if m not in ((self.caps.get(rid) or {}).get("modes") or []):
                raise ValueError(tr("Radio ei tue tätä säätöä"))
            await self._do(rid, addr, [f"M {m} -1"])
        elif op == "band":
            if val not in self.bands(r):
                raise ValueError(tr("Radio ei tue tätä säätöä"))
            hz, m = (u.get("bands") or {}).get(val) or BAND[val][3:5]
            u["vm"] = "V"
            await self._goto(rid, addr, hz, m)
        elif op == "mem":
            i = int(val or 0)
            if not 0 <= i < len(mem):
                raise ValueError(tr("Muistipaikkaa ei ole"))
            e = mem[i]
            await self._goto(rid, addr, e["hz"], e["m"], e)
            u.update(vm="M", mi=i)
        elif op == "vfo":                         # V/M: muistipaikalta takaisin taajuudelle (radio pysyy paikallaan)
            u["vm"] = "V"
        elif op == "ab":
            hz, m = self.other(r)
            act = (u.get("ab") or {}).get("act") or "A"
            await self._goto(rid, addr, hz, m)
            u.update(vm="V", ab={"act": "B" if act == "A" else "A", "other": cur})
        elif op == "aeqb":
            u["ab"] = {"act": (u.get("ab") or {}).get("act") or "A", "other": cur}
        elif op == "split":
            if not self.can(rid, "split"):
                raise ValueError(tr("Radio ei tue tätä säätöä"))
            if val and self.aprs(rid):
                raise ValueError(tr("APRS-taajuudella lähetetään samalla taajuudella: toistinväli ja split eivät ole käytössä"))
            hz, m = self.other(r)
            await self._do(rid, addr, ["S 1 VFOB", f"I {int(hz)}", f"X {m or 'USB'} -1"] if val else ["S 0 VFOA"], 1 if val else 0)
        else:
            raise ValueError(tr("Virheellinen valinta"))

    async def _spot(self, rid: str, addr: str, v: dict):
        """Radio kuuntelemaan spotattua asemaa. Split päälle, jos asema kuuntelee muualla ja radio osaa sen; muuten edellinen split pois."""
        hz, tx = int(float(v.get("hz") or 0)), int(float(v.get("tx") or 0))
        mode = rig_mode(str(v.get("m") or ""), hz, (self.caps.get(rid) or {}).get("modes") or [])
        await self._goto(rid, addr, hz, mode)
        if not self.can(rid, "split"):
            return
        try:
            if tx and abs(tx - hz) <= 100_000 and band_of(tx) == band_of(hz) and not self.aprs(rid):
                await self._do(rid, addr, ["S 1 VFOB", f"I {tx}", f"X {mode or 'USB'} -1"], 1)
            elif rigctl.ext_value((await rigctl.ext(addr, ["s"], 2.5))[0], "Split") == "1":      # myös radiosta käsin kytketty: muuten vastaus lähtisi sivuun
                await self._do(rid, addr, ["S 0 VFOA"])
        except ValueError as e:                   # taajuus on jo vaihdettu: käyttöliittymä kertoo, että split jäi asettamatta
            log.info("Radion %s split: %s", rid, e)

    async def _goto(self, rid: str, addr: str, hz: int, mode: str, e: dict | None = None):
        c = self.caps.get(rid) or {}
        rng = c.get("ranges") or []
        if not HZ_MIN <= hz <= HZ_MAX or (rng and not any(lo <= hz <= hi for lo, hi in rng)):
            raise ValueError(tr("Radio ei kata taajuutta {x} MHz", x=f"{hz / 1e6:.4f}"))
        e = e or next(({**x, "tone": 0, "sh": ""} for x in self.mem(self.radio(rid)) if x["aprs"] and same_channel(hz, mode or x["m"], x)), None)
        modes, cmds, opt = c.get("modes") or [], [f"F {int(hz)}"], 0      # APRS-taajuudelle aina ilman toistinväliä ja ääntä
        if e and e["aprs"] and (self.vals.get(rid) or {}).get("split"):
            cmds.insert(0, "S 0 VFOA")
        if e and e.get("aprs") and f"PKT{mode}" in modes:
            mode = f"PKT{mode}"                   # APRS äänikortilla: radion datamoodi, jos sellainen on
        if mode and (not modes or mode in modes):
            cmds.append(f"M {mode} -1")
            opt += 1
        if e and hz >= 28_000_000 and (mode or e["m"]).startswith(("FM", "PKTFM")):    # toistinväli ja ääni vain FM:llä
            if self.can(rid, "shift"):
                cmds.append(f"R {e['sh'] or 'None'}")
                opt += 1
                if e["sh"] and e["of"] and c.get("offs"):
                    cmds.append(f"O {e['of']}")
                    opt += 1
            if self.can(rid, "tone"):
                x = [f"C {e['tone']}", "U TONE 1"] if e["tone"] in c["tones"] else ["U TONE 0"]
                cmds += x
                opt += len(x)
        await self._do(rid, addr, cmds, opt)

    # ---------------- muistipaikat ----------------
    def set_mem(self, rid: str, items) -> dict:
        """Muistipaikkojen lista (None = takaisin valmiisiin). Tallentuu radion asetuksiin."""
        r = self.radio(rid)
        if not r:
            raise ValueError(tr("Radiota ei löydy"))
        u, old = self.mem_of(rid), self.mem(r)
        cur = old[u["mi"]] if u.get("vm") == "M" and 0 <= (u.get("mi") or 0) < len(old) else None
        if items is None:
            r.pop("mem", None)
        else:
            r["mem"] = normalize_mem(items)
        i = next((i for i, e in enumerate(self.mem(r)) if cur and e["hz"] == cur["hz"] and e["m"] == cur["m"]), -1)
        u.update(vm="M" if i >= 0 else "V", mi=max(0, i))
        self.rx.mon.touch()
        return self.state(r)

    # ---------------- tallennus ----------------
    def save_soon(self):
        if self.path is None or (self._save_task and not self._save_task.done()):
            return
        try:
            self._save_task = asyncio.get_running_loop().create_task(self._later())
        except RuntimeError:
            pass

    async def _later(self):
        await asyncio.sleep(10)
        self.save()

    def save(self):
        if self.path is None:
            return
        ids = {r["id"] for r in self.rx.cfg.get("radios") or []}
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({k: v for k, v in self.last.items() if k in ids}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as e:
            log.warning("rigdesk.json: %s", e)


_num = rigctl.number
