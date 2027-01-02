"""GPS-vastaanotin oman sijainnin lähteeksi (NMEA 0183 -standardi, ei laitekohtaisia protokollia).

Lähteet:
- "serial": GPS-tikku tai Bluetooth-GPS sarjaporttina (Windows COMx, Linux /dev/ttyACM0 tai ttyUSB0,
  Mac /dev/cu.usbmodem…). Nopeus tunnistetaan automaattisesti, ellei sitä ole asetettu.
- "gpsd": gpsd:n JSON-rajapinta (Linux ja Mac; oletus 127.0.0.1:2947), jolloin muutkin ohjelmat voivat käyttää samaa GPS:ää.
- "tcp": NMEA-rivit TCP:n yli (esim. puhelimen GPS-jakosovellus tai toinen ohjelma).

Jäsennetään RMC (sijainti, nopeus, suunta), GGA (fix, satelliitit, HDOP, korkeus), GSA (2D/3D) ja GSV (näkyvät
satelliitit) mistä tahansa satelliittijärjestelmästä (GP, GN, GL, GA, BD …). Sijainti vanhenee 10 sekunnissa.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import threading
import time

from . import logquiet
from .i18n import tr

log = logging.getLogger("bmmonitor.gps")

DEFAULT_GPS = {"enabled": False, "source": "serial", "port": "", "baud": 0, "host": "127.0.0.1", "tcp_port": 2947,
               "update_home": False, "home_km": 2}
SOURCES = ("serial", "gpsd", "tcp")
BAUDS = (0, 4800, 9600, 19200, 38400, 57600, 115200)          # 0 = automaattinen
AUTO_BAUDS = (9600, 4800, 38400, 115200, 19200, 57600)
HOME_KMS = (1, 2, 5, 10, 25)
PROBE_SECS = 2.5             # s kuuntelua nopeutta kohti
STALE = 10.0                 # s: tätä vanhempi sijainti ei kelpaa
NO_DATA = 15.0               # s ilman yhtään NMEA-riviä → virhe ja uusi yhteys
HOME_EVERY = 300.0           # s: kotisijainti päivitetään GPS:stä enintään näin usein
KN_KMH = 1.852


def normalize_gps(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_GPS, **(old or {})}
    for k in ("enabled", "update_home"):
        if k in new:
            out[k] = bool(new[k])
    if "source" in new:
        if new["source"] not in SOURCES:
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["source"]))
        out["source"] = new["source"]
    if "port" in new:
        out["port"] = str(new["port"] or "").strip()[:200]
    if "host" in new:
        h = str(new["host"] or "").strip()
        if not h or any(c.isspace() for c in h) or len(h) > 253:
            raise ValueError(tr("Virheellinen osoite: {x}", x=h))
        out["host"] = h
    for k, allowed in (("baud", BAUDS), ("home_km", HOME_KMS)):
        if k in new:
            try:
                v = int(new[k])
            except (TypeError, ValueError):
                v = -1
            if v not in allowed:
                raise ValueError(tr("Sallitut arvot: {v}", v=", ".join(map(str, allowed))))
            out[k] = v
    if "tcp_port" in new:
        try:
            p = int(new["tcp_port"])
        except (TypeError, ValueError):
            p = 0
        if not 1 <= p <= 65535:
            raise ValueError(tr("Arvon pitää olla {a}–{b}", a=1, b=65535))
        out["tcp_port"] = p
    return out


# ---------------- NMEA 0183 ----------------
def nmea_fields(line: str) -> list[str] | None:
    """Kelvollisen NMEA-lauseen kentät (tarkistussumma pakollinen), muuten None."""
    line = (line or "").strip()
    if not line.startswith("$") or "*" not in line:
        return None
    body, _, cs = line[1:].rpartition("*")
    if len(cs) < 2:
        return None
    x = 0
    for ch in body:
        x ^= ord(ch)
    try:
        if x != int(cs[:2], 16):
            return None
    except ValueError:
        return None
    f = body.split(",")
    return f if len(f[0]) >= 5 and f[0].isalnum() else None


def _coord(v: str, hemi: str) -> float | None:
    """ddmm.mmmm (leveys) tai dddmm.mmmm (pituus) → asteet."""
    if not v or "." not in v or hemi not in ("N", "S", "E", "W"):
        return None
    try:
        dot = v.index(".")
        deg = int(v[:dot - 2] or 0)
        mins = float(v[dot - 2:])
    except ValueError:
        return None
    d = deg + mins / 60.0
    return -d if hemi in ("S", "W") else d


def _f(v: str) -> float | None:
    try:
        return float(v) if v not in ("", None) else None
    except ValueError:
        return None


def latlon_to_locator(lat: float, lon: float) -> str:
    lon, lat = lon + 180, lat + 90
    s = chr(65 + int(lon // 20)) + chr(65 + int(lat // 10))
    s += str(int((lon % 20) // 2)) + str(int(lat % 10))
    s += chr(97 + int((lon % 2) * 12)) + chr(97 + int((lat % 1) * 24))
    return s[:4] + s[4:].upper()


def km_between(lat1, lon1, lat2, lon2) -> float:
    r = math.pi / 180
    h = math.sin((lat2 - lat1) * r / 2) ** 2 + math.cos(lat1 * r) * math.cos(lat2 * r) * math.sin((lon2 - lon1) * r / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


class Fix:
    """Vastaanottimen tila NMEA-lauseista tai gpsd:n JSON-viesteistä."""

    def __init__(self):
        self.lat = self.lon = self.alt = self.speed = self.course = self.hdop = None
        self.fix = 0              # 0 ei sijaintia, 2 = 2D, 3 = 3D
        self.sats = None          # käytössä olevat
        self.view: dict[str, int] = {}   # näkyvät satelliitit järjestelmittäin (GSV)
        self.utc = ""
        self.at = 0.0             # milloin viimeksi kelvollinen sijainti (time.time)
        self.lines = 0
        self.last_line = 0.0
        self.talkers: set[str] = set()
        self._gsa = 0
        self.snr: dict[str, tuple[float, list[float]]] = {}      # järjestelmä → (aika, signaalien voimakkuudet dB-Hz)
        self._gsv: list[float] = []

    def level(self) -> float | None:
        """Neljän voimakkaimman satelliitin keskiarvo (dB-Hz): kertoo häiriöstä ennen kuin sijainti katoaa."""
        v = sorted((x for t, l in self.snr.values() if self.last_line - t < 30 for x in l), reverse=True)[:4]
        return sum(v) / len(v) if len(v) == 4 else None

    def feed(self, line: str, now: float | None = None) -> bool:
        f = nmea_fields(line)
        if not f:
            return False
        now = time.time() if now is None else now
        self.lines += 1
        self.last_line = now
        talker, kind = f[0][:2], f[0][2:]
        self.talkers.add(talker)
        try:
            if kind == "RMC" and len(f) >= 10:
                if f[1]:
                    self.utc = f"{f[1][0:2]}:{f[1][2:4]}:{f[1][4:6]}"
                if f[2] == "A":
                    lat, lon = _coord(f[3], f[4]), _coord(f[5], f[6])
                    if lat is not None and lon is not None:
                        self.lat, self.lon = lat, lon
                        kn = _f(f[7])
                        self.speed = kn * KN_KMH if kn is not None else None
                        self.course = _f(f[8])
                        self.fix = max(self.fix, self._gsa or 2)
                        self.at = now
                else:
                    self.fix = 0
            elif kind == "GGA" and len(f) >= 10:
                q = int(f[6] or 0)
                self.sats = int(f[7]) if f[7].isdigit() else self.sats
                self.hdop = _f(f[8])
                self.alt = _f(f[9])
                if q > 0:
                    lat, lon = _coord(f[2], f[3]), _coord(f[4], f[5])
                    if lat is not None and lon is not None:
                        self.lat, self.lon = lat, lon
                        self.fix = self._gsa or (3 if self.alt is not None else 2)
                        self.at = now
                else:
                    self.fix = 0
            elif kind == "GSA" and len(f) >= 3:
                t = int(f[2] or 1)
                self._gsa = t if t in (2, 3) else 0
                if self._gsa:
                    self.fix = self._gsa
            elif kind == "GSV" and len(f) >= 4 and f[3].isdigit():
                self.view[talker] = int(f[3])
                if f[2] == "1":
                    self._gsv = []
                self._gsv += [v for i in range(7, len(f), 4) if (v := _f(f[i])) and v > 0]
                if f[2] == f[1]:                          # kierros valmis; lopussa voi olla signaalin numero (NMEA 4.1)
                    self.snr[talker + (f[-1] if len(f) % 4 == 1 else "")] = (now, self._gsv)
            elif kind == "VTG" and len(f) >= 8:
                c, s = _f(f[1]), _f(f[7])
                if s is not None:
                    self.speed = s
                if c is not None:
                    self.course = c
        except (ValueError, IndexError):
            pass
        return True

    def feed_gpsd(self, msg: dict, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        cls = msg.get("class")
        if cls == "TPV":
            self.lines += 1
            self.last_line = now
            self.talkers.add("gpsd")
            mode = int(msg.get("mode") or 0)
            if msg.get("time"):
                self.utc = str(msg["time"])[11:19]
            if mode >= 2 and msg.get("lat") is not None and msg.get("lon") is not None:
                self.lat, self.lon = float(msg["lat"]), float(msg["lon"])
                self.fix = mode
                alt = msg.get("altMSL", msg.get("alt"))
                self.alt = float(alt) if alt is not None and mode == 3 else self.alt
                self.speed = float(msg["speed"]) * 3.6 if msg.get("speed") is not None else None
                self.course = float(msg["track"]) if msg.get("track") is not None else None
                self.at = now
            else:
                self.fix = 0
            return True
        if cls == "SKY":
            self.last_line = now
            sats = msg.get("satellites") or []
            if sats:
                self.view = {"gpsd": len(sats)}
                self.sats = sum(1 for s in sats if s.get("used"))
                self.snr = {"gpsd": (now, [float(s["ss"]) for s in sats if isinstance(s.get("ss"), (int, float)) and s["ss"] > 0])}
            if msg.get("hdop") is not None:
                self.hdop = float(msg["hdop"])
            return True
        return cls in ("VERSION", "DEVICES", "DEVICE", "WATCH")

    def valid(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        return self.fix >= 2 and self.lat is not None and now - self.at <= STALE

    def position(self, now: float | None = None) -> dict | None:
        if not self.valid(now):
            return None
        return {"lat": self.lat, "lon": self.lon, "alt": self.alt, "speed": self.speed, "course": self.course,
                "fix": self.fix, "at": self.at}

    def snapshot(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        ok = self.valid(now)
        return {"fix": self.fix if ok else 0, "lat": round(self.lat, 6) if ok else None, "lon": round(self.lon, 6) if ok else None,
                "alt": round(self.alt, 1) if ok and self.alt is not None else None,
                "speed": round(self.speed, 1) if ok and self.speed is not None else None,
                "course": round(self.course) % 360 if ok and self.course is not None else None,
                "sats": self.sats, "view": sum(self.view.values()) if self.view else None,
                "db": round(lv) if (lv := self.level()) else None,
                "hdop": self.hdop, "utc": self.utc, "age": round(now - self.at, 1) if self.at else None,
                "locator": latlon_to_locator(self.lat, self.lon) if ok else "",
                "lines": self.lines, "data": bool(self.last_line and now - self.last_line <= NO_DATA)}


# ---------------- vastaanotin ----------------
def _open_serial(port: str, baud: int):
    import serial            # pyserial
    return serial.Serial(port, baud, timeout=0.5)


def probe_baud(ser, bauds=AUTO_BAUDS, secs: float = PROBE_SECS) -> int:
    """Kokeillaan nopeuksia, kunnes portista tulee kelvollisia NMEA-lauseita. 0 = ei löytynyt."""
    for b in bauds:
        try:
            ser.baudrate = b
            ser.reset_input_buffer()
        except Exception:  # noqa: BLE001
            pass
        end = time.monotonic() + secs
        while time.monotonic() < end:
            raw = ser.readline()
            if raw and nmea_fields(raw.decode("ascii", "replace")):
                return b
    return 0


class Gps:
    def __init__(self, mon):
        self.mon = mon
        self.fix = Fix()
        self.status = {"connected": False, "error": None, "baud": None, "since": None}
        self.wake = asyncio.Event()
        self._ver = 0
        self._home_at = 0.0

    @property
    def cfg(self) -> dict:
        return self.mon.cfg.get("gps") or DEFAULT_GPS

    def reconfigure(self):
        self._ver += 1
        self.fix = Fix()
        self.wake.set()

    def position(self) -> dict | None:
        return self.fix.position() if self.cfg.get("enabled") else None

    def snapshot(self) -> dict:
        c = self.cfg
        return {"enabled": bool(c.get("enabled")), "source": c.get("source"), **self.status, **self.fix.snapshot()}

    def _set(self, **kw):
        self.status.update(kw)
        self.mon.touch() if hasattr(self.mon, "touch") else None

    def _key(self) -> str:
        c = self.cfg
        return {"serial": f"GPS {c.get('port')}", "gpsd": "GPS gpsd", "tcp": "GPS TCP"}.get(c.get("source"), "GPS")

    async def run(self):
        while True:
            c = dict(self.cfg)
            ver = self._ver
            if not c.get("enabled"):
                self._set(connected=False, error=None, baud=None)
                self.wake.clear()
                await self.wake.wait()
                continue
            try:
                err = self._conflict(c)
                if err:
                    raise RuntimeError(err)
                if c["source"] == "serial":
                    await self._serial(c, ver)
                else:
                    await self._tcp(c, ver)
                fails = 0
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                msg = str(e) or e.__class__.__name__
                logquiet.fail(log, self._key(), logging.WARNING, "GPS: %s", msg)
                self._set(connected=False, error=msg)
                fails = logquiet.failing(self._key())
            if self._ver != ver:
                continue
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), min(30.0, 5.0 * max(1, fails)))
            except asyncio.TimeoutError:
                pass

    def _conflict(self, c: dict) -> str | None:
        if c["source"] != "serial":
            return None
        if not c.get("port"):
            return tr("Valitse GPS:n sarjaportti")
        for r in (self.mon.cfg.get("aprsrx") or {}).get("radios") or []:
            if r.get("serial") and r.get("serial") == c["port"]:
                return tr("Sarjaportti {p} on jo radion {r} käytössä", p=c["port"], r=r.get("name") or r.get("id") or "")
        return None

    def _got_line(self, line: str):
        if self.fix.feed(line):
            self._after()

    def _after(self):
        if not self.status["connected"]:
            self._set(connected=True, error=None, since=time.time())
            logquiet.ok(log, self._key())
            log.info("GPS: vastaanotin yhdistetty (%s)", self.cfg.get("source"))
        self._maybe_home()

    def _maybe_home(self):
        c = self.cfg
        if not c.get("update_home"):
            return
        pos = self.fix.position()
        now = time.time()
        if not pos or now - self._home_at < HOME_EVERY:
            return
        loc = self.mon.cfg["services"]["location"]
        far = loc.get("lat") is None or km_between(loc["lat"], loc["lon"], pos["lat"], pos["lon"]) >= float(c.get("home_km") or 2)
        if not far:
            return
        self._home_at = now
        label = "GPS " + latlon_to_locator(pos["lat"], pos["lon"])
        try:
            self.mon.update_config({"services": {"location": {"lat": pos["lat"], "lon": pos["lon"], "label": label}}})
            log.info("Kotisijainti päivitetty GPS:stä: %s", label)
        except Exception as e:  # noqa: BLE001
            log.warning("Kotisijainnin päivitys GPS:stä: %s", e)

    async def _serial(self, c: dict, ver: int):
        try:
            import serial  # noqa: F401
        except ImportError:
            raise RuntimeError(tr("Sarjaporttituki puuttuu (pyserial)")) from None
        loop = asyncio.get_running_loop()
        stop = threading.Event()

        def worker():
            from .radios import explain_serial
            try:
                ser = _open_serial(c["port"], int(c.get("baud") or AUTO_BAUDS[0]))
            except Exception as e:  # noqa: BLE001
                raise RuntimeError(explain_serial(e, c["port"])) from None
            try:
                baud = int(c.get("baud") or 0) or probe_baud(ser)
                if not baud:
                    raise RuntimeError(tr("Portista {p} ei tule NMEA-dataa: tarkista portti (GPS-vastaanotin?)", p=c["port"]))
                ser.baudrate = baud
                loop.call_soon_threadsafe(lambda: self._set(baud=baud))
                last = time.monotonic()
                while not stop.is_set():
                    raw = ser.readline()
                    if raw:
                        last = time.monotonic()
                        loop.call_soon_threadsafe(self._got_line, raw.decode("ascii", "replace"))
                    elif time.monotonic() - last > NO_DATA:
                        raise RuntimeError(tr("GPS-vastaanotin lakkasi lähettämästä"))
            finally:
                ser.close()

        task = asyncio.ensure_future(asyncio.to_thread(worker))
        try:
            while not task.done():
                if self._ver != ver:
                    stop.set()
                await asyncio.wait([task], timeout=1.0)
            task.result()
        finally:
            stop.set()

    async def _tcp(self, c: dict, ver: int):
        host, port = c.get("host") or "127.0.0.1", int(c.get("tcp_port") or 2947)
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 10)
        except (OSError, asyncio.TimeoutError) as e:
            raise RuntimeError(tr("Ei yhteyttä {h}:{p} ({e})", h=host, p=port, e=str(e) or e.__class__.__name__)) from None
        gpsd = c["source"] == "gpsd"
        try:
            if gpsd:
                writer.write(b'?WATCH={"enable":true,"json":true};\n')
                await writer.drain()
            self._set(baud=None)
            while self._ver == ver:
                try:
                    raw = await asyncio.wait_for(reader.readline(), NO_DATA)
                except asyncio.TimeoutError:
                    raise RuntimeError(tr("GPS-vastaanotin lakkasi lähettämästä")) from None
                if not raw:
                    raise RuntimeError(tr("Yhteys katkesi"))
                text = raw.decode("utf-8", "replace").strip()
                if gpsd and text.startswith("{"):
                    try:
                        if self.fix.feed_gpsd(json.loads(text)):
                            self._after()
                    except (ValueError, TypeError):
                        pass
                else:
                    self._got_line(text)
        finally:
            writer.close()
