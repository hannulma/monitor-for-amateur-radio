"""Mikä radio lähettää: majakka, viestit, digi ja iGate, kun radioita on useita (0.50.0b3).

Jokaisella radiolla on käyttötarkoitus (kaista): VHF, UHF, LoRa, HF tai satelliitti. Taajuuksia ei kovakoodata, koska APRS-taajuudet
vaihtelevat maittain; saman kaistan radiot kuuntelevat samaa kanavaa. Kaistaa kohti lähettää yksi radio, listan ensimmäinen
yhdistetty. LoRa-APRS (433,775 MHz, joissakin maissa muu) on oma kaistansa: modulaatio on eri kuin 70 cm:n FM-APRS:ssä. Jos radion ohjaus ilmoittaa satelliittien APRS-taajuuden, radio on satelliittiradio niin kauan kuin se on sillä.

Asetus aprsrx.bands[kaista] (puuttuva = oletus):
  beacon   None = vain pääkaista, True/False = käyttäjän valinta (satelliitti: aina pois, ellei valita)
  msg      None = kyllä, satelliitille ei (paitsi jos käyttäjä itse viritti radion satelliittitaajuudelle)
  path     "" = yhteinen polku (satelliitti: ARISS, LoRa: enintään WIDE1-1, koska paketti kestää ilmassa sekunteja), "none" = ei polkua
  digi_to  None = sama kaista (satelliitti ja LoRa: ei mihinkään; LoRa-laite toistaa usein itse); lista kaistoja, joilla täällä kuultu toistetaan. Ei koskaan satelliitille.
aprsrx.main_band: "" = ensimmäisen lähettävän radion kaista.
"""
from __future__ import annotations

import time

from .i18n import tr

BANDS = ("vhf", "uhf", "lora", "hf", "sat")
GROUND = ("vhf", "uhf", "lora", "hf")
NO_DIGI = ("sat", "lora")                         # toistoa vain käyttäjän valinnasta
SAT_HZ, SAT_TOL = 145_825_000, 10_000             # satelliittien APRS on kaikkialla 145,825 MHz
SAT_ALIASES = ("ARISS", "APRSAT", "RS0ISS")
GROUND_PATHS = ("", "none", "WIDE1-1", "WIDE2-1", "WIDE1-1,WIDE2-1")
SAT_PATHS = ("", "ARISS", "APRSAT", "RS0ISS")
HEARD_FRESH = 86400                               # näin tuore kuulohavainto ratkaisee viestin kaistan


def normalize_bands(new, old: dict | None = None) -> dict:
    out = {b: dict(c) for b, c in (old or {}).items() if b in BANDS and isinstance(c, dict)}
    if not isinstance(new, dict):
        raise ValueError(tr("Virheellinen valinta"))
    for band, c in new.items():
        if band not in BANDS or not isinstance(c, dict):
            raise ValueError(tr("Virheellinen valinta"))
        o = out.setdefault(band, {})
        for k in ("beacon", "msg"):
            if k in c:
                o[k] = None if c[k] is None else bool(c[k])
        if "path" in c:
            p = str(c["path"] or "")
            if p not in (SAT_PATHS if band == "sat" else GROUND_PATHS):
                raise ValueError(tr("Virheellinen polku: {x}", x=p))
            o["path"] = p
        if "digi_to" in c:
            if c["digi_to"] is None:
                o["digi_to"] = None
            elif isinstance(c["digi_to"], list) and all(x in GROUND for x in c["digi_to"]):
                o["digi_to"] = [b for b in GROUND if b in c["digi_to"]]
            else:
                raise ValueError(tr("Virheellinen valinta"))
    return out


def band_cfg(cfg: dict, band: str) -> dict:
    """Kaistan asetukset oletuksin täydennettynä (beacon ja msg voivat jäädä arvoon None)."""
    c = (cfg.get("bands") or {}).get(band) or {}
    to = c.get("digi_to")
    return {"beacon": c.get("beacon"), "msg": c.get("msg"), "path": c.get("path") or "",
            "digi_to": list(to) if to is not None else [] if band in NO_DIGI else [band]}


def sat_digi_path(path: list[tuple[str, bool]], mycall: str) -> list[str] | None:
    """Satelliitista kuullun paketin polku maanpäälliselle toistolle tai None.
    - seuraava hyppy on SGATE tai oma kutsu: lähettäjä pyysi toistoa, loput hypyt jäävät voimaan
    - muuten satelliitin toistama tai satelliitin oma paketti: kuulluksi merkityt hypyt + OMAKUTSU*. Käyttämättömät hypyt
      jätetään pois, jotta paketti kuuluu vain tämän aseman alueella eikä leviä digiverkkoon.
    Suoraan kuultu maa-asema (käyttämätön ARISS polussa) ei ole satelliitista kuultu."""
    me = mycall.upper()
    i = next((k for k, (_, h) in enumerate(path) if not h), None)
    used = [c.upper() + "*" for c, h in path if h]
    if me + "*" in used:
        return None
    if i is not None and path[i][0].upper() in ("SGATE", me):
        out = used + [me + "*"] + [c for c, _ in path[i + 1:]]
    elif used or not path:
        out = used + [me + "*"]
    else:
        return None
    return out if len(out) <= 8 else None


class TxRoutes:
    """AprsRx:n radioiden valinta lähetykseen. rx.links = yhdistetyt radiot, rx.cfg = aprsrx-asetukset."""

    def __init__(self, rx):
        self.rx = rx
        self.heard: dict[str, dict[str, list[float]]] = {}     # kutsu → kaista → [viimeksi mitä reittiä tahansa, viimeksi suoraan]

    # ---------------- kaistat ----------------
    def _radio(self, rid: str) -> dict:
        rows = self.rx.all_radios() if hasattr(self.rx, "all_radios") else self.rx.cfg.get("radios") or []
        return next((r for r in rows if r.get("id") == rid), {})

    def set_band(self, rid: str) -> str:
        b = self._radio(rid).get("band")
        return b if b in BANDS else "vhf"

    def tuned_sat(self, rid: str) -> bool:
        """Radion ohjaus kertoo radion olevan nyt satelliittien APRS-taajuudella."""
        st = (getattr(self.rx, "rig_state", None) or {}).get(rid) or {}
        return bool(st.get("ok") and st.get("hz") and abs(st["hz"] - SAT_HZ) <= SAT_TOL)

    def off_aprs(self, rid: str) -> bool:
        """Radion ohjaus kertoo radion olevan muualla kuin APRS-taajuudella (esim. QSO): sillä ei lähetetä paketteja."""
        desk = getattr(self.rx, "desk", None)
        return desk is not None and desk.aprs(rid) is False and not self.tuned_sat(rid)

    def band(self, rid: str) -> str:
        return "sat" if self.tuned_sat(rid) else self.set_band(rid)

    def link(self, band: str):
        """Kaistalla lähettävä radio: ensimmäinen yhdistetty, jolle lähetys on sallittu."""
        for r in self.rx.cfg.get("radios") or []:
            ln = self.rx.links.get(r["id"])
            if ln is not None and ln.can_tx() and self.band(r["id"]) == band and not self.off_aprs(r["id"]):
                return ln
        return None

    def tx_bands(self) -> list[str]:
        """Kaistat, joilla voi nyt lähettää, radiolistan järjestyksessä."""
        out = []
        for r in self.rx.cfg.get("radios") or []:
            ln = self.rx.links.get(r["id"])
            if ln is not None and ln.can_tx() and self.band(r["id"]) not in out and not self.off_aprs(r["id"]):
                out.append(self.band(r["id"]))
        return out

    def msg_ok(self, band: str) -> bool:
        m = band_cfg(self.rx.cfg, band)["msg"]
        if m is not None:
            return m
        if band != "sat":
            return True
        ln = self.link("sat")                     # käyttäjä viritti radion itse: viestit toimivat, polkuna ARISS
        return ln is not None and self.set_band(ln.id) != "sat"

    def main(self, ok=None) -> str | None:
        """Pääkaista: käyttäjän valitsema, muuten ensimmäisen lähettävän radion kaista. ok rajaa sopivat kaistat."""
        bands = [b for b in self.tx_bands() if ok is None or ok(b)]
        m = self.rx.cfg.get("main_band") or ""
        return m if m in bands else bands[0] if bands else None

    def path(self, band: str, path: list[str]) -> list[str]:
        """Lähetyspolku kaistalla: kaistan oma polku tai kutsujan yhteinen polku."""
        own = band_cfg(self.rx.cfg, band)["path"]
        if band == "sat":
            if not own and any(p.split("-")[0].upper() in SAT_ALIASES for p in path):
                return path
            return [own or "ARISS"]
        if band == "lora" and not own:
            return ["WIDE1-1"] if path else []
        return path if not own else [] if own == "none" else own.split(",")

    # ---------------- kuka kuului millä kaistalla ----------------
    def note(self, src: str, via: str, direct: bool, band: str, now: float):
        for c, d in {src: direct, via: True}.items():
            t = self.heard.setdefault(c, {}).setdefault(band, [0.0, 0.0])
            if c == src:
                t[0] = now
            if d:
                t[1] = now
        if len(self.heard) > 5000:
            self.heard = {c: v for c, v in self.heard.items() if any(now - max(t) < 7 * 86400 for t in v.values())}

    def heard_at(self, call: str, direct: bool = False, ok=None) -> float | None:
        """Milloin kutsu kuultiin viimeksi (suoraan) sopivilla kaistoilla; None = kaistaa ei tiedetä."""
        h = self.heard.get(call.upper())
        if h is None:
            return None
        return max((t[1 if direct else 0] for b, t in h.items() if ok is None or ok(b)), default=0.0)

    def _by_heard(self, call: str, ok) -> str | None:
        """Kaista, jolla kutsu kuului viimeksi ja jolla voi lähettää."""
        now = time.time()
        for b, t in sorted((self.heard.get(call.upper()) or {}).items(), key=lambda x: -max(x[1])):
            if now - max(t) < HEARD_FRESH and ok(b) and self.link(b) is not None:
                return b
        return None

    # ---------------- valinnat ----------------
    def for_message(self, to: str | None = None) -> tuple[str, object] | None:
        """Viesti: kaista, jolla vastaanottaja kuului viimeksi, muuten pääkaista."""
        b = (self._by_heard(to, self.msg_ok) if to else None) or self.main(self.msg_ok)
        return (b, self.link(b)) if b else None

    def for_gate(self, to: str | None = None) -> tuple[str, object] | None:
        """iGate verkosta radioon: ei koskaan satelliittitaajuudelle."""
        def ground(b):
            return b != "sat"
        b = (self._by_heard(to, ground) if to else None) or self.main(ground)
        return (b, self.link(b)) if b else None

    def for_beacon(self) -> list[tuple[str, object]]:
        """Majakan radiot: valitut kaistat, tai pääkaista, jos mitään ei ole valittu. Satelliitille vain käyttäjän valinnasta."""
        want = [b for b in BANDS if band_cfg(self.rx.cfg, b)["beacon"]]
        if not want:
            b = self.main(lambda x: x != "sat" and band_cfg(self.rx.cfg, x)["beacon"] is not False)
            want = [b] if b else []
        out = [(b, self.link(b)) for b in want]
        # satelliittitaajuudelle hetkeksi viritetty maanpäällinen radio ei lähetä majakkaa automaattisesti
        return [(b, ln) for b, ln in out if ln is not None and not (b == "sat" and self.set_band(ln.id) != "sat")]

    def for_digi(self, band: str) -> list[tuple[str, object]]:
        """Digi: kaistat, joilla tällä kaistalla kuultu paketti toistetaan."""
        return [(b, ln) for b in band_cfg(self.rx.cfg, band)["digi_to"] if (ln := self.link(b)) is not None]

    def why_silent(self) -> str:
        """Selitys, kun lähettävää radiota ei löydy."""
        for r in self.rx.cfg.get("radios") or []:
            ln = self.rx.links.get(r["id"])
            if ln is not None and ln.can_tx() and self.tuned_sat(r["id"]) and self.set_band(r["id"]) != "sat":
                return tr("Radio on satelliittitaajuudella: automaattiset lähetykset odottavat")
        for r in self.rx.cfg.get("radios") or []:
            ln = self.rx.links.get(r["id"])
            if ln is not None and ln.can_tx() and self.off_aprs(r["id"]):
                return tr("Radio {n} ei ole APRS-taajuudella: lähetykset odottavat", n=ln.name)
        return tr("Ei radiota, jolla voi lähettää")

    def why_no_beacon(self) -> str:
        bands = [b for b in self.tx_bands() if b != "sat"]
        if bands and all(band_cfg(self.rx.cfg, b)["beacon"] is False for b in bands):
            return tr("Majakalle ei ole valittu radiota (Lähetys kaistoittain)")
        return self.why_silent()

    def waiting(self) -> list[dict]:
        """Radiot, joiden takia majakka odottaa nyt: väärällä taajuudella, eikä mikään muu radio lähetä samalla kaistalla.
        [{id, name, sat, hz, to: {n, hz} | None}]; to = APRS-taajuus, jolle ohjelma voi palauttaa radion."""
        now, want = {b for b, _ in self.for_beacon()}, [b for b in BANDS if band_cfg(self.rx.cfg, b)["beacon"]]
        out = {}
        for r in self.rx.cfg.get("radios") or []:
            rid, b, ln = r["id"], self.set_band(r["id"]), self.rx.links.get(r["id"])
            if ln is None or not ln.can_tx() or b in now or b in out:
                continue
            sat = b != "sat" and self.tuned_sat(rid)
            if not sat and not self.off_aprs(rid):
                continue
            if b in want or (not want and not now and b != "sat" and band_cfg(self.rx.cfg, b)["beacon"] is not False):
                st = self.rx.rig_state.get(rid) or {}
                out[b] = {"id": rid, "name": ln.name, "sat": sat, "hz": st.get("hz"), "to": self.rx.desk.back(rid)}
        if not want and len(out) > 1:                    # majakka lähtee vain pääkaistalla
            m = self.rx.cfg.get("main_band") or ""
            return [out[m] if m in out else next(iter(out.values()))]
        return list(out.values())

    def snapshot(self) -> dict:
        b = [x for x, _ in self.for_beacon()]
        return {"tx": self.tx_bands(), "main": self.main(lambda x: x != "sat") or self.main(), "beacon": b,
                "msg": [x for x in self.tx_bands() if self.msg_ok(x)],
                "off": [r["id"] for r in self.rx.cfg.get("radios") or [] if (ln := self.rx.links.get(r["id"])) is not None and ln.can_tx()
                        and self.off_aprs(r["id"])],
                "tuned_sat": [r["id"] for r in self.rx.cfg.get("radios") or [] if r["id"] in self.rx.links and self.tuned_sat(r["id"])
                              and self.set_band(r["id"]) != "sat"]}
