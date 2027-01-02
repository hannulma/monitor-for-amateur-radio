"""Kuuntelu SDR-tikulla (0.54.0b3, FM ja vesiputous 0.57.0b1, koko 2 m 0.60.0b1): puhe selaimeen, FT8 ja FT4 ohjelman omaan listaan sekä ääni ja taajuus WSJT-X:lle.

Ketju: rtl_sdr tai airspyrx (I/Q 1,2 MS/s) → hfdec (ohjelman oma apuohjelma, tools/hfdec) → tämä moduuli. sdr.SdrHub käynnistää ohjelmat.
- Tikku kuuntelee noin megahertsin kaistaa, ja hfdec poimii siitä kanavan. Taajuus ja laji vaihtuvat ohjaustiedostolla heti; tikku viritetään
  uudelleen vain, kun taajuus ei mahdu enää samaan kaistaan (HfRx.center).
- Koko 2 m (käyttö "v2"): näytteitä 2,4 MS/s, ja hfdec ilmaisee samasta kaistasta koko ajan myös APRS-taajuuden ja satelliittien 145,825 MHz:n.
  Niiden ääni menee Direwolfille (sdr.BandFeed). Kaista siirtyy vain, jos kuunneltava taajuus ei muuten mahdu siihen, eikä koskaan niin,
  että paketit jäisivät kaistan ulkopuolelle.
- Ääni, signaalin taso ja vesiputouksen rivit menevät avoinna oleville kuuntelijoille (/ws/hfrx), puretut viestit muistiin ja HF-listaan.
- WSJT-X, JTDX, JS8Call ym. saavat äänen virtuaalisesta äänilaitteesta ja ohjaavat taajuutta Hamlibin verkkoradiona (NetRig,
  vain 127.0.0.1). Tikulla ei voi lähettää, joten lähetyksen avaus vastaa aina virheellä.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import struct
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

from .i18n import tr

log = logging.getLogger("bmmonitor.hfrx")

MODES = {"USB": ("usb", "-"), "LSB": ("lsb", "-"), "CW": ("cw", "-"), "AM": ("am", "-"), "FM": ("fm", "-"), "DIGI": ("digi", "-"), "FT8": ("digi", "ft8"), "FT4": ("digi", "ft4")}      # hfdecin laji ja purku
DIGI = ("DIGI", "FT8", "FT4")
DS = ("auto", "q", "i", "tuner")
HF_MIN, HF_MAX = 100_000, 1_766_000_000
DS_MAX = 24_000_000              # Hz: tätä ylempänä tavallinen viritin toimii, suora näytteenotto ei (näytetaajuus 28,8 MHz)
SPYVERTER = 120.0                # MHz: Airspyn ylösmuuntimen siirto
UP_MAX = 60_000_000              # Hz: ylösmuunnin on lyhytaaltoja (ja 6 metriä) varten, ylempänä se ohitetaan
IQ_RATE = 1_200_000
SPAN = 480_000                   # Hz: kanava saa olla enintään näin kaukana kaistan keskeltä
LISTEN = ("hf", "v2")            # käytöt, joissa kuunnellaan selaimessa
SAT_HZ = 145_825_000             # satelliittien APRS kaikkialla
V2_LO, V2_HI = 144_000_000, 148_000_000
V2_RATE = 2_400_000              # suurin näytenopeus, jolla RTL-tikku ei hukkaa näytteitä; koko 144–146 MHz mahtuu siihen
V2_SPAN = 1_080_000              # kaistan reunat vaimenevat ±1,1 MHz:n jälkeen
V2_MID = 145_006_250             # kanavien välissä: virittimen oma piikki kaistan keskellä ei osu millekään kanavalle
V2_HALF = 6_000                  # pakettikanavan suodattimen puolikas. Simuloituna: heikot paketit paremmin kuin rtl_fm:llä (88/100, rtl_fm 70/100), 5 kHz:n deviaatiokin mahtuu
DEFAULT_V2 = {"hz": 0, "m": "FM", "sq": 3}          # hz 0 = maan FM-kutsutaajuus
SQ_MAX = 9
CW_HZ = 700                      # CW-sävel; sama kuin hfdecin suodattimen keskikohta
NET_PORT = 4542                  # Hamlibin oletus 4532 on usein oikean radion käytössä
SINK, SINK_NAME = "bmmonitor_hf", "Monitor_HF"
DEFAULT_HF = {"hz": 14_074_000, "m": "FT8", "ds": "auto", "up": 0.0, "sq": 3}
DEFAULT_WSJTX = {"on": False, "dev": "", "port": NET_PORT}
_CQ = re.compile(r"^CQ\b")


def normalize_hf(new: dict | None, old: dict | None = None) -> dict:
    out = {**DEFAULT_HF, **{k: v for k, v in (old or {}).items() if k in DEFAULT_HF}}
    n = new if isinstance(new, dict) else {}
    if "hz" in n:
        try:
            hz = int(round(float(n["hz"])))
        except (TypeError, ValueError):
            raise ValueError(tr("Virheellinen taajuus: {x}", x=n["hz"])) from None
        if not HF_MIN <= hz <= HF_MAX:
            raise ValueError(tr("Virheellinen taajuus: {x}", x=f"{hz / 1e6:g} MHz"))
        out["hz"] = hz
    if "m" in n:
        if n["m"] not in MODES:
            raise ValueError(tr("Virheellinen valinta"))
        out["m"] = n["m"]
    if "ds" in n:
        if n["ds"] not in DS:
            raise ValueError(tr("Virheellinen valinta"))
        out["ds"] = n["ds"]
    if "up" in n:
        try:
            up = float(str(n["up"] or 0).replace(",", "."))
        except ValueError:
            up = -1
        if not 0 <= up <= 1000:
            raise ValueError(tr("Virheellinen arvo: {x}", x=n["up"]))
        out["up"] = up
    if "sq" in n:
        if not isinstance(n["sq"], int) or isinstance(n["sq"], bool) or not 0 <= n["sq"] <= SQ_MAX:
            raise ValueError(tr("Virheellinen valinta"))
        out["sq"] = n["sq"]
    return out


def normalize_v2(new: dict | None, old: dict | None = None) -> dict:
    """Koko 2 metrin käytössä kuunneltava taajuus. Oma muistinsa, jotta HF-kuuntelun taajuus säilyy käytön vaihtuessa."""
    o = normalize_hf({k: v for k, v in (new or {}).items() if k in DEFAULT_V2 and not (k == "hz" and not v)}, {**DEFAULT_V2, **(old or {})})
    if o["hz"] and not V2_LO <= o["hz"] <= V2_HI:
        raise ValueError(tr("Virheellinen taajuus: {x}", x=f"{o['hz'] / 1e6:g} MHz"))
    return {k: o[k] for k in DEFAULT_V2}


def v2_range(aprs: int) -> tuple[int, int]:
    """Näytekaistan keskikohdan rajat, joilla sekä APRS-taajuus että satelliitit mahtuvat kaistaan."""
    return max(aprs, SAT_HZ) - V2_SPAN, min(aprs, SAT_HZ) + V2_SPAN


def v2_limits(aprs: int) -> tuple[int, int]:
    """Alin ja ylin taajuus, jota voi kuunnella pakettien rinnalla."""
    a, b = v2_range(aprs)
    return max(V2_LO, a - V2_SPAN), min(V2_HI, b + V2_SPAN)


def v2_window(hz: int, aprs: int, cur: int = 0) -> int:
    """Kaistan keskikohta: pysyy paikallaan niin kauan kuin taajuus mahtuu, koska siirto katkaisee pakettien kuuntelun hetkeksi."""
    lo, hi = v2_range(aprs)
    if cur and lo <= cur <= hi and abs(hz - cur) <= V2_SPAN:
        return cur
    c = min(max(V2_MID, lo), hi)
    if abs(hz - c) > V2_SPAN:
        c = min(max(hz - V2_SPAN if hz > c else hz + V2_SPAN, lo), hi)
    return c + 30_000 if abs(c - SAT_HZ) < 15_000 else c - 30_000 if abs(c - aprs) < 15_000 else c          # piikki ei saa osua pakettikanavalle


def normalize_wsjtx(new: dict | None, old: dict | None = None) -> dict:
    out = {**DEFAULT_WSJTX, **{k: v for k, v in (old or {}).items() if k in DEFAULT_WSJTX}}
    n = new if isinstance(new, dict) else {}
    if "on" in n:
        out["on"] = bool(n["on"])
    if "dev" in n:
        out["dev"] = re.sub(r"[\x00-\x1f]", "", str(n["dev"] or ""))[:200]
    if "port" in n:
        try:
            p = int(n["port"])
        except (TypeError, ValueError):
            p = 0
        if not 1024 <= p <= 65535:
            raise ValueError(tr("Portin pitää olla välillä 1024–65535"))
        out["port"] = p
    return out


def direct(s: dict) -> str:
    """Miten tikku kuulee tämän taajuuden: "q" / "i" = suora näytteenotto, "" = viritin (myös V4 ja muunnin)."""
    h = s.get("hf") or DEFAULT_HF
    if s.get("vendor") == "Airspy" or h["hz"] > DS_MAX:          # myös omalla valinnalla: ylempänä vain viritin kuulee
        return ""
    if h["ds"] in ("q", "i"):
        return h["ds"]
    if h["ds"] == "tuner" or h.get("up") or "Blog V4" in str(s.get("product")):
        return ""                                  # RTL-SDR Blog V4: ajuri kytkee oman HF-muuntimensa itse
    return "q"


def upconverter(s: dict) -> float:
    """Ylösmuuntimen siirto MHz. Airspy R2 ja Mini kuulevat lyhytaallot vain SpyVerterillä, joten sen siirto on niillä oletus."""
    h = s.get("hf") or DEFAULT_HF
    return (h.get("up") if h["hz"] <= UP_MAX else 0) or (SPYVERTER if s.get("vendor") == "Airspy" and h["hz"] < DS_MAX else 0)


def tuned_hz(s: dict) -> int:
    """Kuunneltava taajuus tikun kannalta: ylösmuunnin siirtää kaiken."""
    return int(base_hz(s.get("hf") or DEFAULT_HF) + upconverter(s) * 1e6)


def base_hz(h: dict) -> int:
    """Kanavan nollakohta: CW:n näytössä on kantoaallon taajuus kuten radioissa, ja ääni kuuluu CW_HZ sen yläpuolella."""
    return h["hz"] - (CW_HZ if h["m"] == "CW" else 0)


def window(hz: int) -> int:
    """Näytekaistan keskikohta: kapea bandi kokonaan näkyviin, leveällä bandilla tasainen puoli megahertsiä taajuuden lähellä."""
    from .rigdesk import BAND, band_of
    b = BAND.get(band_of(hz))
    c = (b[1] + b[2]) // 2 if b and b[2] - b[1] <= 2 * SPAN else round(hz / 500_000) * 500_000
    return max(c, IQ_RATE // 2)                    # suoralla näytteenotolla nollan alapuolella on vain peilikuva


def center_hz(s: dict) -> int:
    """Taajuus, jolle tikku viritetään. s["hf"]["c"] on HfRx:n valitsema kaistan keskikohta."""
    h = s.get("hf") or DEFAULT_HF
    return int((h.get("c") or window(base_hz(h))) + upconverter(s) * 1e6)


def iq_args(s: dict, index: int) -> list[str]:
    d, v2 = direct(s), s.get("use") == "v2"
    a = ["-d", str(index), "-f", str(center_hz(s)), "-s", str(V2_RATE if v2 else IQ_RATE), "-b", "65536" if v2 else "32768", "-p", str(int(s.get("ppm") or 0))]          # -b: pieni pala, lyhyt viive
    if d:
        a += ["-D" if d == "q" else "-I"]
    if s.get("gain") is not None:
        a += ["-g", str(s["gain"] or 0.1)]                                                                                         # rtl_sdr: 0 = automaattinen
    return a + (["-T"] if s.get("bias") else []) + ["-"]


# ---------------- äänilaitteet ----------------
def list_devices(exe: str) -> list[dict]:
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    try:
        r = subprocess.run([exe, "--list"], stdin=subprocess.DEVNULL, capture_output=True, timeout=15, **kw)
        rows = json.loads(r.stdout.decode("utf-8", "replace"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    return [{"name": str(x.get("name") or "")[:200], "cable": bool(re.search(r"cable|blackhole|" + SINK_NAME, str(x.get("name")), re.I))} for x in rows if isinstance(x, dict)]


def linux_sink(on: bool) -> bool:
    """Linux: oma virtuaalinen äänilaite (PulseAudio tai PipeWire). True, jos se on olemassa."""
    if not sys.platform.startswith("linux") or not shutil.which("pactl"):
        return False

    def pactl(*a):
        return subprocess.run(["pactl", *a], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    try:
        r = pactl("list", "short", "modules")
        mine = [x.split("\t")[0] for x in r.stdout.splitlines() if f"sink_name={SINK} " in x + " "]
        if on and not mine:
            return pactl("load-module", "module-null-sink", f"sink_name={SINK}", f"sink_properties=device.description={SINK_NAME}").returncode == 0
        if not on:
            for m in mine:
                pactl("unload-module", m)
        return on
    except (OSError, subprocess.SubprocessError):
        return False


# ---------------- vastaanotto ----------------
class Listener:
    """Yksi selain (/ws/hfrx): jono sekä tieto siitä, haluaako se äänen ja vesiputouksen (W = koko kaista, N = kanavan ympäristö)."""

    def __init__(self, audio: bool, spec: str = ""):
        self.q: asyncio.Queue = asyncio.Queue()
        self.audio = audio
        self.spec = spec if spec in ("W", "N") else ""

    def wants(self, x) -> bool:
        return not isinstance(x, bytes) or (self.audio if x[:1] == b"A" else self.spec.encode() == x[:1])


class HfRx:
    def __init__(self, hub):
        self.hub = hub
        self.mon = hub.mon
        self.decodes: deque[dict] = deque(maxlen=400)
        self.lvl: float | None = None
        self.open: bool | None = None                # kohinasalpa auki
        self.c = 0                                   # näytekaistan keskikohta (Hz näytön taajuuksina)
        self.seq = 0
        self.ctl: Path | None = None                 # hfdecin ohjaustiedosto
        self.save_at = None
        self.count = 0
        self.slot: dict | None = None                # viimeisin purettu jakso {"t", "n"}
        self.empty = 0                               # peräkkäisiä jaksoja ilman yhtään viestiä
        self.play = ""                               # äänilaite, johon ääni menee nyt
        self.play_error = ""
        self.load: dict | None = None                # hfdecin oma kuorma: {"load": % yhdestä ytimestä, "lost": puuttuneet sekunnit}
        self.listeners: set[Listener] = set()
        self.rig = NetRig(self)

    # ---- asetukset
    @property
    def wsjtx(self) -> dict:
        return {**DEFAULT_WSJTX, **(self.hub.cfg.get("wsjtx") or {})}

    def stick(self) -> dict | None:
        return next((self.view(s) for s in self.hub.sticks() if s["use"] in LISTEN), None)

    def view(self, s: dict) -> dict:
        """Tikun asetukset kuuntelun kannalta: koko 2 metrin käytössä "hf" on sen oma taajuus ja mukana on APRS-taajuus."""
        if s["use"] != "v2" or "aprs" in s:
            return s
        h, aprs, call = {**DEFAULT_V2, **(s.get("v2") or {})}, self.hub.v2_aprs(s), self.vhf()["fm"]["2m"]
        lo, hi = v2_limits(aprs)
        if not lo <= h["hz"] <= hi:
            h["hz"] = call if lo <= call <= hi else 145_500_000
        return {**s, "hf": {**h, "ds": "tuner", "up": 0.0}, "aprs": aprs}

    def dec_args(self, s: dict) -> list[str]:
        w, dev = self.wsjtx, ""
        if w["on"]:
            dev = w["dev"] or (SINK_NAME if sys.platform.startswith("linux") else "")
        a = ["--rate", str(V2_RATE if s["use"] == "v2" else IQ_RATE), "--fmt", "s16" if s.get("vendor") == "Airspy" else "u8", *(["--play", dev] if dev else [])]
        if s["use"] == "v2":                         # kanavien järjestys: 0 = APRS, 1 = satelliitit (sdr.BandFeed)
            for hz in (s["aprs"], SAT_HZ):
                a += ["--pkt", f"{hz - self.center(s)},{V2_HALF}"]
        return a

    def center(self, s: dict) -> int:
        """Näytekaistan keskikohta. Pysyy samana niin kauan kuin kanava mahtuu kaistaan, jolloin taajuus vaihtuu tikkua virittämättä."""
        hz = base_hz(s.get("hf") or DEFAULT_HF)
        if s["use"] == "v2":
            self.c = v2_window(hz, s["aprs"], self.c)
        elif not self.c or abs(hz - self.c) > SPAN:
            self.c = window(hz)
        return self.c

    def placed(self, s: dict) -> dict:
        """Tikun asetukset, joissa on mukana kaistan keskikohta."""
        s = self.view(s)
        return {**s, "hf": {**(s.get("hf") or DEFAULT_HF), "c": self.center(s)}}

    def control(self, s: dict | None = None):
        """Taajuus, laji, kohinasalpa ja vesiputoukset hfdecille. Rivi on kiinteän mittainen, ja sama numero on alussa ja lopussa."""
        s = s or self.stick()
        if self.ctl is None or s is None:
            return
        h = s.get("hf") or DEFAULT_HF
        m, ft = MODES[h["m"]]
        self.seq += 1
        want = "".join(t for t in "WN" if any(ln.spec == t for ln in self.listeners)) or "-"
        line = f"HR1 {self.seq} {h['hz']} {base_hz(h) - self.center(s)} {m} {ft} {h.get('sq', DEFAULT_HF['sq'])} {want} {self.seq}"
        try:
            with open(self.ctl, "r+b" if self.ctl.exists() else "wb") as f:
                f.write(line.ljust(119).encode() + b"\n")
        except OSError as e:
            log.warning("Kuuntelun ohjaustiedosto: %s", e)

    async def tune(self, hz=None, m=None, sq=None, save: bool = True) -> dict:
        """Vaihtaa taajuutta, lähetelajia tai kohinasalpaa. Tikku käynnistyy uudelleen (noin sekunti) vain, kun kaista vaihtuu."""
        s = self.stick()
        if s is None:
            raise ValueError(tr("Valitse ensin SDR-tikun käytöksi Kuuntelu"))
        new = {k: v for k, v in (("hz", hz), ("m", m), ("sq", sq)) if v is not None}
        real, v2 = self.hub.stick(s["id"]), s["use"] == "v2"
        h = normalize_hf(new, s.get("hf"))
        if v2:
            lo, hi = v2_limits(s["aprs"])
            if not lo <= h["hz"] <= hi:
                raise ValueError(tr("Tikku kuuntelee koko 2 metrin aluetta. Taajuuden pitää olla {a}–{b} MHz. Muille taajuuksille valitse tikun käytöksi Kuuntelu.", a=f"{lo / 1e6:g}", b=f"{hi / 1e6:g}"))
            h = {k: h[k] for k in DEFAULT_V2}
        if real is not None and h != real.get(s["use"]):
            real[s["use"]] = h                       # avain on sama kuin käytön nimi: hf tai v2
            self.empty = 0
            self.control(self.view(real))
            self.hub.wake.set()
            self.mon.dirty = True
            if save and self.save_at is None:        # taajuutta voi vierittää nopeasti: asetukset levylle kerran, ei joka askeleella
                self.save_at = asyncio.get_running_loop().call_later(2, self._save)
        return h

    def _save(self):
        self.save_at = None
        self.mon.save_config()

    # ---- hfdecin tuloste
    async def read(self, proc, s: dict):
        h = dict(s.get("hf") or DEFAULT_HF)
        h_c = h.get("c") or self.center(s)
        self.load = None
        self.lvl, self.open, self.play, self.play_error = None, None, "", ""
        self.control()                               # käynnistyksen aikana tehdyt muutokset
        r = proc.stdout
        try:
            while True:
                head = await r.readexactly(3)
                body = await r.readexactly(head[1] | head[2] << 8)
                if head[:1] == b"A":
                    self.send(b"A\0" + body)
                elif head[:1] == b"P" and body:
                    self.hub.pcm(s["id"], body[0], body[1:])
                elif head[:1] in (b"W", b"N") and len(body) > 8:
                    off, bin_hz = struct.unpack_from("<if", body)
                    self.send(struct.pack("<cxHfd", head[:1], len(body) - 8, bin_hz, h_c + off) + body[8:])          # otsikko 16 tavua
                elif head[:1] == b"J":
                    try:
                        self.event(json.loads(body.decode("utf-8", "replace")), h)
                    except ValueError:
                        continue
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self.lvl = self.open = None

    def event(self, d: dict, h: dict):
        if "lvl" in d:
            self.lvl, self.open = d["lvl"], bool(d.get("sq", 1))
            self.send({"lvl": d["lvl"], "sq": int(self.open)})
        elif "load" in d:
            self.load = {"load": d["load"], "lost": d.get("lost") or 0}
            self.mon.dirty = True
        elif "dec" in d:
            rows = [self.decode(x, float(d["t"]), str(d["m"]), int(d.get("f") or h["hz"])) for x in d["dec"]]
            self.slot = {"t": d["t"], "n": len(rows)}
            self.empty = 0 if rows else self.empty + 1
            self.count += len(rows)
            self.decodes.extend(rows)
            self.send({"dec": rows, "t": d["t"], "m": d["m"]})
            self.mon.dirty = True
        elif "play" in d:
            self.play = d["play"]
            self.mon.dirty = True
        elif "err" in d:
            self.play_error = tr("Äänilaitetta ei löydy tai sitä ei voi avata: {n}", n=self.wsjtx["dev"] or SINK_NAME)
            log.warning("Kuuntelu: %s", self.play_error)
            self.mon.dirty = True

    def decode(self, x: dict, t: float, m: str, dial: int) -> dict:
        """Purettu viesti riviksi; asema HF-listaan ja Radiosään kartalle kuten WSJT-X:n kuulemat."""
        from . import dxcc
        from .wsjtx import sender_of
        text = str(x.get("msg") or "")[:80]
        call, grid = sender_of(text)
        row = {"t": t, "m": m, "snr": round(float(x.get("snr") or 0)), "dt": x.get("dt"), "df": round(float(x.get("hz") or 0)), "hz": dial, "msg": text, "call": call, "grid": grid,
               "cq": bool(_CQ.match(text.upper())), "name": "", "flag": "", "need": ""}
        if not call:
            return row
        code = dxcc.lookup(call)
        e = (dxcc.entity(code) if code else None) or {}
        row.update(name=e.get("name", ""), flag=e.get("flag", ""))
        hf, prop, now = getattr(self.mon, "hf", None), getattr(self.mon, "prop", None), time.time()
        if hf is None:
            return row
        try:
            from .qso import band_for
            row["need"] = hf.needs().need(code, band_for(dial / 1e6) or "", "DG") or ""
            me = (hf.my_call() or "?").upper()
            if call.split("/")[0] == me.split("/")[0]:
                return row                           # oma lähetys toisesta radiosta
            if hf.cfg.get("enabled") and hf.home():
                hf.heard({"sc": call, "f": dial + row["df"], "md": m, "rc": me, "t": now, "src": "sdr", "r": hf.home(), "rp": row["snr"], "sl": grid, "cq": row["cq"]})
            if prop is not None and prop.cfg.get("enabled") and prop.home():
                from .prefixes import call_latlon
                sp = None if grid else call_latlon(call)
                if grid or sp:
                    prop.add_spot({"sq": f"sdr-{call}-{int(dial / 1e5)}-{int(now // 60)}", "f": dial + row["df"], "md": m, "rp": row["snr"], "t": now, "sc": call, "sl": grid,
                                   "rc": me, "rl": "", "_sp": sp, "_rp": prop.home(), "_kind": "heard"}, "sdr")
        except Exception:  # noqa: BLE001
            log.exception("HF-havainto")
        return row

    # ---- kuuntelijat
    def send(self, x):
        for ln in self.listeners:
            if not ln.wants(x):
                continue
            while ln.q.qsize() > 50:                 # hidas yhteys: vanhin pois, ei kasvavaa viivettä
                ln.q.get_nowait()
            ln.q.put_nowait(x)

    def snapshot(self) -> dict | None:
        s = self.stick()
        if s is None:
            return None
        w = self.wsjtx
        h = {**DEFAULT_HF, **(s.get("hf") or {})}
        v2 = {"v2": True, "aprs": s["aprs"], "sat": SAT_HZ, "lim": list(v2_limits(s["aprs"]))} if s["use"] == "v2" else {}
        return {"id": s["id"], **h, "c": self.center(s), "span": V2_SPAN if v2 else SPAN, **v2, "load": self.load, "vhf": self.vhf(), "direct": direct(s), "count": self.count, "slot": self.slot, "empty": self.empty,
                "wsjtx": {**w, "play": self.play, "error": self.play_error or self.rig.error, "clients": len(self.rig.clients), "name": SINK_NAME}}

    def vhf(self) -> dict:
        """2 metrin ja 70 cm:n taajuudet maan mukaan: FM-kutsutaajuudet, SSB, askeleet ja pikavalinnat."""
        from .rigdesk import CALLING, default_mem, region
        cc = self.hub._cc()
        rg = region(cc) or 1
        if self._vhf[0] != cc:
            quick = [{"n": m["n"], "hz": m["hz"]} for use in ("vhf", "uhf") for m in default_mem(use, cc) if m["m"] == "FM"]
            iss = next((i for i, m in enumerate(quick) if m["n"] == "ISS"), None)
            if iss is not None:                      # ISS:n APRS-taajuuden viereen myös aseman puhelähetykset
                quick[iss]["n"] = "ISS APRS"
                quick.insert(iss, {"n": "ISS", "hz": 145_800_000})
            self._vhf = (cc, {"fm": {"2m": CALLING[rg][0], "70cm": CALLING[rg][1], "10m": 29_600_000, **({"6m": 51_510_000} if rg == 1 else {"6m": 52_525_000} if rg == 2 else {})},
                              "ph": {"2m": 144_200_000 if rg == 2 else 144_300_000 if rg == 1 else 144_100_000, "70cm": 432_100_000 if rg == 2 else 432_200_000 if rg == 1 else 432_100_000},
                              "step": [20_000, 5_000] if rg == 2 else [25_000, 12_500], "quick": quick})
        return self._vhf[1]

    _vhf: tuple = (None, {})

    async def sync(self):
        """WSJT-X-kytkimen mukainen äänilaite (Linux) ja verkkoradio."""
        on = self.wsjtx["on"] and self.stick() is not None
        if on and not self.wsjtx["dev"]:
            await asyncio.to_thread(linux_sink, True)
        elif not self.wsjtx["on"] and self._sink:
            await asyncio.to_thread(linux_sink, False)
        self._sink = on and not self.wsjtx["dev"]
        await self.rig.sync(on, self.wsjtx["port"])

    _sink = False


# ---------------- Hamlibin verkkoradio ----------------
DUMP = """1
2
0
100000.000000 1766000000.000000 0x1ff -1 -1 0x1 0x0
0 0 0 0 0 0 0
0 0 0 0 0 0 0
0x1ff 1
0 0
0xc 3000
0 0
0
0
0
0
0
0
0x0
0x0
0x0
0x0
0x0
0x0
vfo_ops=0x0
ptt_type=0x0
targetable_vfo=0x0
has_set_vfo=1
has_get_vfo=1
has_set_freq=1
has_get_freq=1
has_set_conf=0
has_get_conf=0
has_power2mW=0
has_mW2power=0
timeout=0
rig_model=2
done
"""
LONG = {"get_freq": "f", "set_freq": "F", "get_mode": "m", "set_mode": "M", "get_vfo": "v", "set_vfo": "V", "get_ptt": "t", "set_ptt": "T",
        "get_split_vfo": "s", "set_split_vfo": "S", "quit": "q"}


class NetRig:
    """Pieni "Hamlib NET rigctl" -palvelin: taajuuden luku ja vaihto. Vain 127.0.0.1, ei lähetystä."""

    def __init__(self, rx: HfRx):
        self.rx = rx
        self.server = None
        self.port = 0
        self.mode = "PKTUSB"
        self.clients: set = set()
        self.error = ""

    async def sync(self, on: bool, port: int):
        if self.server and (not on or port != self.port):
            self.server.close()
            for w in list(self.clients):
                w.close()
            self.server = None
        if on and self.server is None:
            try:
                self.server = await asyncio.start_server(self._client, "127.0.0.1", port)
                self.port, self.error = port, ""
                log.info("HF-tikun verkkoradio: 127.0.0.1:%d", port)
            except OSError as e:
                self.error = tr("Porttia {p} ei voi avata: {e}", p=port, e=e.strerror or e)
        if not on:
            self.error = ""

    async def _client(self, r, w):
        self.clients.add(w)
        self.rx.mon.dirty = True
        try:
            while True:
                line = await r.readline()
                if not line:
                    break
                out = await self.command(line.decode("ascii", "replace").strip())
                if out is None:
                    break
                if out:
                    w.write(out.encode())
                    await w.drain()
        except (ConnectionError, ValueError, asyncio.LimitOverrunError):
            pass
        finally:
            self.clients.discard(w)
            self.rx.mon.dirty = True
            w.close()

    async def command(self, line: str) -> str | None:
        t = line.split()
        if not t:
            return ""
        c = LONG.get(t[0][1:], t[0]) if t[0].startswith("\\") else t[0]
        s = self.rx.stick()
        h = (s or {}).get("hf") or DEFAULT_HF
        if c == "q":
            return None
        if c == "\\chk_vfo":
            return "0\n"
        if c == "\\dump_state":
            return DUMP
        if c == "f":
            return f"{h['hz']}\n"
        if c == "F":
            try:
                hz = round(float(t[-1]))
                m = None if h["m"] in DIGI else "DIGI"       # digiohjelma tarvitsee koko kaistan, ei puheen suodatinta
                if abs(hz - h["hz"]) > 1 or m:
                    await self.rx.tune(hz=hz, m=m)
                return "RPRT 0\n"
            except ValueError:
                return "RPRT -1\n"
        if c == "m":
            return f"{self.mode}\n3000\n"
        if c == "M":
            if len(t) > 1 and re.fullmatch(r"[A-Z]{2,8}", t[1]):
                self.mode = t[1]
            return "RPRT 0\n"
        if c == "t":
            return "0\n"
        if c == "T":
            return "RPRT 0\n" if t[-1] == "0" else "RPRT -11\n"           # tikulla ei voi lähettää
        if c == "v":
            return "VFOA\n"
        if c == "s":
            return "0\nVFOA\n"
        if c == "S":
            return "RPRT 0\n" if len(t) > 1 and t[1] == "0" else "RPRT -11\n"
        if c == "\\get_vfo_info":
            return f"{h['hz']}\n{self.mode}\n3000\n0\n0\n"
        if c == "\\get_powerstat":
            return "1\n"
        if c == "\\get_lock_mode":
            return "0\n"
        if c in ("V", "\\set_powerstat", "\\set_lock_mode"):
            return "RPRT 0\n"
        return "RPRT -11\n"
