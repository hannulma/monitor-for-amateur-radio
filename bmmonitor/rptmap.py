"""Toistinkartta: seurattujen puheryhmien liikenne toistimien ja hotspottien sijainneissa.

BrandMeister kertoo jokaisesta lähetyksestä laitteen (ContextID), jonka kautta se tuli. Laitteen sijainti haetaan
kerran BrandMeisterin laiterajapinnasta (/v2/device/{id}) ja pidetään levyllä pitkään. Puhujan omaa sijaintia ei
tiedetä: kartalla puhuja on laitteensa kohdalla ja maailmankartalla DMR-ID:n maatunnuksen (MCC) mukaisessa maassa.
Hotspotit (9-numeroinen ID) ovat yleensä ihmisten kotona, joten niiden sijainti karkeistetaan 0,1 asteeseen.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections import deque
from pathlib import Path

log = logging.getLogger("bmmonitor.rptmap")

WINDOW = 1800            # s: kartalla näytettävä jakso
DEV_TTL = 30 * 86400     # s: laitteen sijainti haetaan uudelleen kuukauden välein
MISS_TTL = 7 * 86400     # s: laite ilman sijaintia / ei löytynyt → uusi yritys viikon päästä
FAIL_RETRY = 1800        # s: verkkovirheen jälkeen
LOOKUP_GAP = 1.5         # s: BM:n laiterajapinnan hakujen väli
COARSE = 0.1             # astetta: hotspotin karkeistus (~5–11 km)

# ITU E.212 -maatunnus (MCC) → ISO 3166-1 alpha-2. BrandMeisterin puheryhmät ja DMR-ID:t alkavat MCC:llä.
_MCC = """
202 GR 204 NL 206 BE 208 FR 212 MC 213 AD 214 ES 216 HU 218 BA 219 HR 220 RS 221 XK 222 IT 225 VA 226 RO 228 CH
230 CZ 231 SK 232 AT 234 GB 235 GB 238 DK 240 SE 242 NO 244 FI 246 LT 247 LV 248 EE 250 RU 255 UA 257 BY 259 MD
260 PL 262 DE 266 GI 268 PT 270 LU 272 IE 274 IS 276 AL 278 MT 280 CY 282 GE 283 AM 284 BG 286 TR 288 FO 290 GL
292 SM 293 SI 294 MK 295 LI 297 ME 302 CA 308 PM 310 US 311 US 312 US 313 US 314 US 315 US 316 US 330 PR 334 MX
338 JM 340 GP 342 BB 344 AG 346 KY 348 VG 350 BM 352 GD 354 MS 356 KN 358 LC 360 VC 362 CW 363 AW 364 BS 365 AI
366 DM 368 CU 370 DO 372 HT 374 TT 376 TC 400 AZ 401 KZ 402 BT 404 IN 405 IN 406 IN 410 PK 412 AF 413 LK 414 MM
415 LB 416 JO 417 SY 418 IQ 419 KW 420 SA 421 YE 422 OM 424 AE 425 IL 426 BH 427 QA 428 MN 429 NP 430 AE 431 AE
432 IR 434 UZ 436 TJ 437 KG 438 TM 440 JP 441 JP 450 KR 452 VN 454 HK 455 MO 456 KH 457 LA 460 CN 461 CN 466 TW
467 KP 470 BD 472 MV 502 MY 505 AU 510 ID 514 TL 515 PH 520 TH 525 SG 528 BN 530 NZ 536 NR 537 PG 539 TO 540 SB
541 VU 542 FJ 544 AS 545 KI 546 NC 547 PF 548 CK 549 WS 550 FM 551 MH 552 PW 602 EG 603 DZ 604 MA 605 TN 606 LY
607 GM 608 SN 609 MR 610 ML 611 GN 612 CI 613 BF 614 NE 615 TG 616 BJ 617 MU 618 LR 619 SL 620 GH 621 NG 622 TD
623 CF 624 CM 625 CV 626 ST 627 GQ 628 GA 629 CG 630 CD 631 AO 632 GW 633 SC 634 SD 635 RW 636 ET 637 SO 638 DJ
639 KE 640 TZ 641 UG 642 BI 643 MZ 645 ZM 646 MG 647 RE 648 ZW 649 NA 650 MW 651 LS 652 BW 653 SZ 654 KM 655 ZA
657 ER 659 SS 702 BZ 704 GT 706 SV 708 HN 710 NI 712 CR 714 PA 716 PE 722 AR 724 BR 730 CL 732 CO 734 VE 736 BO
738 GY 740 EC 744 PY 746 SR 748 UY 750 FK
""".split()
MCC = {int(_MCC[i]): _MCC[i + 1] for i in range(0, len(_MCC), 2)}
# BrandMeisterin maanosaryhmät
CONTINENT_TG = {91: "world", 92: "europe", 93: "namerica", 94: "asia", 95: "oceania", 96: "africa", 97: "samerica"}


def mcc_of(n) -> int | None:
    """Puheryhmän, DMR-ID:n tai laite-ID:n alun maatunnus, jos se on tunnettu."""
    s = str(n or "").strip()
    if len(s) < 3 or not s[:3].isdigit():
        return None
    m = int(s[:3])
    return m if m in MCC else None


def country_of(n) -> str:
    m = mcc_of(n)
    return MCC.get(m, "") if m else ""


def is_hotspot(dev_id) -> bool:
    return len(str(dev_id)) >= 9


def region_from_patterns(patterns: list[str]) -> dict:
    """Seuratuista puheryhmistä (esim. "244*", "91", "2620") kartan alue: maat ja maanosat.
    Tunnistamattomat (TG 9, erikoisryhmät) eivät vaikuta; jos mitään ei tunnisteta, alue = liikenteen mukaan."""
    countries, areas, unknown = [], [], 0
    for p in patterns or []:
        p = str(p)
        digits = p.split("*")[0].split("?")[0]
        if p.isdigit() and int(p) in CONTINENT_TG:
            a = CONTINENT_TG[int(p)]
            if a not in areas:
                areas.append(a)
            continue
        c = country_of(digits) if len(digits) >= 3 else ""
        if c:
            if c not in countries:
                countries.append(c)
        else:
            unknown += 1
    return {"countries": countries, "areas": areas, "unknown": unknown}


class RepeaterMap:
    def __init__(self, mon, cache_path: Path, demo: bool = False):
        self.mon = mon
        self.path = cache_path
        self.demo = demo
        self.devices: dict[str, dict] = {}       # id → {lat, lon, call, city, t} tai {none: True, t}
        self.calls: deque = deque(maxlen=3000)   # {dev, call, cc, tg, start, stop}
        self.active: dict[str, dict] = {}        # istunto → käynnissä oleva lähetys
        self.queue: list[str] = []
        self.failed: dict[str, float] = {}
        self.rev = 0
        self.wanted = 0.0                        # kartta näkyvissä jossain selaimessa tähän asti (haut vain silloin)
        self._dirty_cache = False
        self.last_path = cache_path.parent / "rpt_last.json"
        self.dev_last: dict[str, dict] = {}      # laite-ID → viimeisin seuratun puheryhmän liikenne {t, tg, call}
        self._last_dirty = False
        self._last_saved = 0.0
        self._load()

    # ---------- välimuisti ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                self.devices = {str(k): v for k, v in d.items() if isinstance(v, dict)}
        except (OSError, ValueError):
            pass
        try:
            d = json.loads(self.last_path.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                cut = time.time() - 30 * 86400
                self.dev_last = {str(k): v for k, v in d.items() if isinstance(v, dict) and float(v.get("t") or 0) > cut}
        except (OSError, ValueError, TypeError):
            pass

    def save_last(self, force: bool = True):
        if not self._last_dirty or (not force and time.time() - self._last_saved < 120):
            return
        try:
            if len(self.dev_last) > 3000:
                keep = sorted(self.dev_last.items(), key=lambda kv: -float(kv[1].get("t") or 0))[:2000]
                self.dev_last = dict(keep)
            tmp = self.last_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.dev_last, separators=(",", ":")), encoding="utf-8")
            tmp.replace(self.last_path)
            self._last_dirty, self._last_saved = False, time.time()
        except OSError as e:
            log.debug("Toistinliikenteen tallennus epäonnistui: %s", e)

    def last_for(self, dev) -> dict | None:
        """Laitteen viimeisin liikenne seuratuissa puheryhmissä; active = lähetys käynnissä nyt."""
        dev = str(dev)
        act = [r for r in self.active.values() if r["dev"] == dev]
        if act:
            r = max(act, key=lambda x: x["start"])
            return {"t": r["start"], "tg": r["tg"], "call": r["call"], "active": True}
        d = self.dev_last.get(dev)
        return {**d, "active": False} if d else None

    def _save(self):
        if not self._dirty_cache:
            return
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.devices, separators=(",", ":")), encoding="utf-8")
            tmp.replace(self.path)
            self._dirty_cache = False
        except OSError as e:
            log.debug("Toistinkartan välimuistin tallennus epäonnistui: %s", e)

    # ---------- liikenne ----------
    def on_voice(self, info: dict, sid: str, done: bool):
        """Seuratun puheryhmän lähetys (app._handle_voice): alkanut tai päättynyt."""
        dev = info.get("context")
        if not dev:
            return
        dev = str(dev)
        rec = {"dev": dev, "call": info.get("call") or "", "cc": country_of(info.get("id")),
               "tg": info.get("tg"), "start": float(info.get("start") or time.time()),
               "stop": float(info.get("stop") or 0), "via": info.get("via") or ""}
        self.dev_last[dev] = {"t": rec["stop"] or rec["start"], "tg": rec["tg"], "call": rec["call"]}
        self._last_dirty = True
        if done:
            self.active.pop(sid, None)
            self.calls.append(rec)
        else:
            self.active[sid] = rec
        self._want(dev)
        self.rev += 1

    def _want(self, dev: str):
        d = self.devices.get(dev)
        now = time.time()
        if d and now - float(d.get("t") or 0) < (MISS_TTL if d.get("none") else DEV_TTL):
            return
        if now - self.failed.get(dev, 0) < FAIL_RETRY or dev in self.queue:
            return
        self.queue.append(dev)
        if len(self.queue) > 2000:
            del self.queue[:500]

    def _demo_device(self, dev: str) -> dict:
        """Demotila: keksitty sijainti laitteen maassa, ei verkkohakuja."""
        rnd = random.Random(int(dev))
        places = {"FI": [(60.17, 24.94, "Helsinki"), (61.50, 23.76, "Tampere"), (60.45, 22.27, "Turku"),
                         (62.24, 25.75, "Jyväskylä"), (65.01, 25.47, "Oulu"), (66.50, 25.73, "Rovaniemi"),
                         (62.60, 29.76, "Joensuu"), (60.98, 25.66, "Lahti")],
                  "DE": [(52.52, 13.40, "Berlin"), (48.14, 11.58, "München")], "US": [(42.36, -71.06, "Boston")]}
        lat, lon, city = rnd.choice(places.get(country_of(dev), places["FI"]))
        return {"lat": lat + rnd.uniform(-0.05, 0.05), "lon": lon + rnd.uniform(-0.05, 0.05),
                "call": f"OH{rnd.randint(1, 9)}R{chr(65 + rnd.randint(0, 25))}{chr(65 + rnd.randint(0, 25))}",
                "city": city, "t": time.time()}

    async def run(self):
        """Hakee puuttuvat laitesijainnit BrandMeisterista yksi kerrallaan."""
        while True:
            try:
                self.save_last(force=False)
                if not self.queue or time.time() > self.wanted:
                    self._save()
                    await asyncio.sleep(2)
                    continue
                dev = self.queue.pop()                 # uusin ensin
                if self.demo:
                    self.devices[dev] = self._demo_device(dev)
                else:
                    try:
                        d = await self.mon.api.device(int(dev), ttl=0)
                        lat, lon = _num(d, "lat"), _num(d, "lng")
                        if lat is None or lon is None or (abs(lat) < 0.01 and abs(lon) < 0.01):
                            self.devices[dev] = {"none": True, "t": time.time()}
                        else:
                            self.devices[dev] = {"lat": lat, "lon": lon, "call": str(d.get("callsign") or ""),
                                                 "city": str(d.get("city") or "")[:40], "t": time.time()}
                    except Exception as e:  # noqa: BLE001
                        if getattr(e, "status", 0) == 404:
                            self.devices[dev] = {"none": True, "t": time.time()}
                        else:
                            self.failed[dev] = time.time()
                            log.debug("Laitteen %s sijainti: %s", dev, e)
                self._dirty_cache = True
                self.rev += 1
                self.mon.dirty = True
                await asyncio.sleep(LOOKUP_GAP)
            except asyncio.CancelledError:
                self._save()
                raise
            except Exception:  # noqa: BLE001
                log.exception("Toistinkartta")
                await asyncio.sleep(10)

    def housekeeping(self):
        now = time.time()
        for sid, r in list(self.active.items()):
            if now - r["start"] > 900:                 # jumiin jäänyt aloitus
                self.active.pop(sid, None)
        while self.calls and now - (self.calls[0]["stop"] or self.calls[0]["start"]) > WINDOW:
            self.calls.popleft()
        self.failed = {k: t for k, t in self.failed.items() if now - t < FAIL_RETRY}

    # ---------- tila ----------
    def _pos(self, dev: str):
        d = self.devices.get(dev)
        if not d or d.get("none"):
            return None
        lat, lon = float(d["lat"]), float(d["lon"])
        if is_hotspot(dev):
            lat, lon = round(round(lat / COARSE) * COARSE, 2), round(round(lon / COARSE) * COARSE, 2)
        return lat, lon

    def snapshot(self) -> dict:
        now = time.time()
        pts: dict[str, dict] = {}
        cc: dict[str, int] = {}
        nopos = 0

        def add(r, active):
            nonlocal nopos
            if r["cc"]:
                cc[r["cc"]] = cc.get(r["cc"], 0) + 1
            pos = self._pos(r["dev"])
            if not pos:
                nopos += 1
                return
            p = pts.get(r["dev"])
            if not p:
                d = self.devices.get(r["dev"], {})
                hs = is_hotspot(r["dev"])
                p = pts[r["dev"]] = {"id": int(r["dev"]), "lat": pos[0], "lon": pos[1], "hs": hs,
                                     "dev": "" if hs else (d.get("call") or r["via"]), "city": "" if hs else d.get("city", ""),
                                     "n": 0, "last": 0, "act": [], "recent": []}
            p["n"] += 1
            t = r["stop"] or r["start"]
            p["last"] = max(p["last"], now if active else t)
            if active:
                p["act"].append({"call": r["call"], "tg": r["tg"]})
            elif len(p["recent"]) < 6:
                p["recent"].append({"call": r["call"], "tg": r["tg"], "t": t})

        for r in self.active.values():
            add(r, True)
        for r in reversed(self.calls):
            if now - (r["stop"] or r["start"]) <= WINDOW:
                add(r, False)
        return {"window": WINDOW, "pts": sorted(pts.values(), key=lambda p: p["last"]), "cc": cc, "nopos": nopos,
                "pending": len(self.queue), "region": region_from_patterns(self.mon.cfg.get("talkgroups") or [])}


def _num(d, k):
    try:
        v = (d or {}).get(k)
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError, AttributeError):
        return None
