"""HF-kuuntelu SDR-tikulla (0.54.0b3): puhe selaimeen, FT8 ja FT4 ohjelman omaan listaan sekä ääni ja taajuus WSJT-X:lle.

Ketju: rtl_fm (raaka I/Q 48 kS/s) → hfdec (ohjelman oma apuohjelma, tools/hfdec) → tämä moduuli. sdr.SdrHub käynnistää ohjelmat.
- Ääni ja signaalin taso menevät avoinna oleville kuuntelijoille (/ws/hfrx), puretut viestit muistiin ja HF-listaan.
- WSJT-X, JTDX, JS8Call ym. saavat äänen virtuaalisesta äänilaitteesta ja ohjaavat taajuutta Hamlibin verkkoradiona (NetRig,
  vain 127.0.0.1). Tikulla ei voi lähettää, joten lähetyksen avaus vastaa aina virheellä.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import subprocess
import sys
import time
from collections import deque

from .i18n import tr

log = logging.getLogger("bmmonitor.hfrx")

MODES = {"USB": ["--mode", "usb"], "LSB": ["--mode", "lsb"], "CW": ["--mode", "cw"], "AM": ["--mode", "am"], "DIGI": ["--mode", "digi"],
         "FT8": ["--mode", "digi", "--ft8"], "FT4": ["--mode", "digi", "--ft4"]}
DIGI = ("DIGI", "FT8", "FT4")
DS = ("auto", "q", "i", "tuner")
HF_MIN, HF_MAX = 100_000, 1_766_000_000
DS_MAX = 24_000_000              # Hz: tätä ylempänä tavallinen viritin toimii, suora näytteenotto ei (näytetaajuus 28,8 MHz)
SPYVERTER = 120.0                # MHz: Airspyn ylösmuuntimen siirto
IQ_RATE = 48_000
CW_HZ = 700                      # CW-sävel; sama kuin hfdecin suodattimen keskikohta
NET_PORT = 4542                  # Hamlibin oletus 4532 on usein oikean radion käytössä
SINK, SINK_NAME = "bmmonitor_hf", "Monitor_HF"
DEFAULT_HF = {"hz": 14_074_000, "m": "FT8", "ds": "auto", "up": 0.0}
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
    return out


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
    if s.get("vendor") == "Airspy":
        return ""
    if h["ds"] in ("q", "i"):
        return h["ds"]
    if h["ds"] == "tuner" or h.get("up") or h["hz"] > DS_MAX or "Blog V4" in str(s.get("product")):
        return ""                                  # RTL-SDR Blog V4: ajuri kytkee oman HF-muuntimensa itse
    return "q"


def upconverter(s: dict) -> float:
    """Ylösmuuntimen siirto MHz. Airspy R2 ja Mini kuulevat lyhytaallot vain SpyVerterillä, joten sen siirto on niillä oletus."""
    h = s.get("hf") or DEFAULT_HF
    return h.get("up") or (SPYVERTER if s.get("vendor") == "Airspy" and h["hz"] < DS_MAX else 0)


def tuned_hz(s: dict) -> int:
    """Taajuus, jolle tikku viritetään: CW:n näytössä on kantoaallon taajuus kuten radioissa, ja ylösmuunnin siirtää kaiken."""
    h = s.get("hf") or DEFAULT_HF
    return int(h["hz"] - (CW_HZ if h["m"] == "CW" else 0) + upconverter(s) * 1e6)


def iq_args(s: dict, index: int) -> list[str]:
    d = direct(s)
    a = ["-d", str(index), "-f", str(tuned_hz(s)), "-M", "raw", "-s", str(IQ_RATE), "-F", "9", "-p", str(int(s.get("ppm") or 0))]
    if d:
        a += ["-E", "direct2" if d == "q" else "direct"]
    if s.get("gain") is not None:
        a += ["-g", str(s["gain"])]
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
    """Yksi selain (/ws/hfrx): jono ja tieto siitä, haluaako se äänen vai vain tason ja viestit."""

    def __init__(self, audio: bool):
        self.q: asyncio.Queue = asyncio.Queue()
        self.audio = audio


class HfRx:
    def __init__(self, hub):
        self.hub = hub
        self.mon = hub.mon
        self.decodes: deque[dict] = deque(maxlen=400)
        self.lvl: float | None = None
        self.count = 0
        self.slot: dict | None = None                # viimeisin purettu jakso {"t", "n"}
        self.empty = 0                               # peräkkäisiä jaksoja ilman yhtään viestiä
        self.play = ""                               # äänilaite, johon ääni menee nyt
        self.play_error = ""
        self.listeners: set[Listener] = set()
        self.rig = NetRig(self)

    # ---- asetukset
    @property
    def wsjtx(self) -> dict:
        return {**DEFAULT_WSJTX, **(self.hub.cfg.get("wsjtx") or {})}

    def stick(self) -> dict | None:
        return next((s for s in self.hub.sticks() if s["use"] == "hf"), None)

    def dec_args(self, s: dict) -> list[str]:
        w, dev = self.wsjtx, ""
        if w["on"]:
            dev = w["dev"] or (SINK_NAME if sys.platform.startswith("linux") else "")
        return [*MODES[(s.get("hf") or DEFAULT_HF)["m"]], "--pcm", *(["--play", dev] if dev else [])]

    async def tune(self, hz=None, m=None, save: bool = True) -> dict:
        """Vaihtaa taajuutta tai lähetelajia. Tikkuohjelma käynnistyy uudelleen, mikä kestää noin sekunnin."""
        s = self.stick()
        if s is None:
            raise ValueError(tr("Valitse ensin SDR-tikun käytöksi HF-kuuntelu"))
        new = {k: v for k, v in (("hz", hz), ("m", m)) if v is not None}
        h = normalize_hf(new, s.get("hf"))
        if h != s.get("hf"):
            s["hf"] = h
            self.empty = 0
            self.hub.wake.set()
            self.mon.dirty = True
            if save:
                self.mon.save_config()
        return h

    # ---- hfdecin tuloste
    async def read(self, proc, s: dict):
        h = dict(s.get("hf") or DEFAULT_HF)
        self.lvl, self.play, self.play_error = None, "", ""
        r = proc.stdout
        try:
            while True:
                head = await r.readexactly(3)
                body = await r.readexactly(head[1] | head[2] << 8)
                if head[:1] == b"A":
                    self.send(body)
                elif head[:1] == b"J":
                    try:
                        self.event(json.loads(body.decode("utf-8", "replace")), h)
                    except ValueError:
                        continue
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self.lvl = None

    def event(self, d: dict, h: dict):
        if "lvl" in d:
            self.lvl = d["lvl"]
            self.send({"lvl": d["lvl"]})
        elif "dec" in d:
            rows = [self.decode(x, float(d["t"]), str(d["m"]), h["hz"]) for x in d["dec"]]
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
            log.warning("HF-kuuntelu: %s", self.play_error)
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
            if isinstance(x, bytes) and not ln.audio:
                continue
            while ln.q.qsize() > 50:                 # hidas yhteys: vanhin pois, ei kasvavaa viivettä
                ln.q.get_nowait()
            ln.q.put_nowait(x)

    def snapshot(self) -> dict | None:
        s = self.stick()
        if s is None:
            return None
        w = self.wsjtx
        return {"id": s["id"], **(s.get("hf") or DEFAULT_HF), "direct": direct(s), "count": self.count, "slot": self.slot, "empty": self.empty,
                "wsjtx": {**w, "play": self.play, "error": self.play_error or self.rig.error, "clients": len(self.rig.clients), "name": SINK_NAME}}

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
