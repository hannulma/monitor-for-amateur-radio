"""Direwolf ohjelman sisäisenä äänikorttimodeemina (radiotyyppi "Packet, äänikortti").

Direwolf (wb2osz/direwolf, GPL) on erillinen ohjelma, joka kulkee asennuspaketin mukana. Tämä moduuli:
- löytää Direwolfin (paketin oma kopio, ympäristömuuttuja BMM_DIREWOLF tai PATH),
- listaa äänikortit (Linux: /proc/asound/cards; Windows ja macOS: Direwolfin oma laitelista),
- kirjoittaa asetustiedoston (äänikortti, modeemi, lähettimen avaus, KISS-portti; ei salasanoja),
- käynnistää Direwolfin taustalle, lukee sen tulosteen tilaksi ja lokiin ja käynnistää sen uudelleen tarvittaessa.

Ohjelma puhuu Direwolfille tavallisella KISS TCP -yhteydellä (vain 127.0.0.1), joten viestit radiolla, APRS-kartta,
kuuluvuus ja hälytykset toimivat kuten muillakin radioilla. Direwolfin koodia ei ole kopioitu tähän ohjelmaan.
"""
from __future__ import annotations

import asyncio
import collections
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from .i18n import tr

log = logging.getLogger("bmmonitor.direwolf")

MODEMS = (1200, 300, "ais")       # AIS: 9600 bps GMSK, vain vastaanotto (laivat; radion 9600-datalähtö)
PTT_KINDS = ("rig", "rts", "dtr", "cm108", "none")       # radion ohjauksella / sarjaportin RTS / DTR / CM108-GPIO / VOX
DEV_RE = re.compile(r"^[^\"\r\n\0]{1,120}$")
SERIAL_RE = re.compile(r"^[A-Za-z0-9._:/\\-]{1,200}$")
EXE = "direwolf.exe" if sys.platform == "win32" else "direwolf"
NO_WINDOW = 0x08000000                                     # Windows: CREATE_NO_WINDOW


def bundled_dir() -> Path | None:
    """Asennuspaketin Direwolf-kansio (PyInstaller) tai lähdekoodin vieressä oleva build/direwolf."""
    base = getattr(sys, "_MEIPASS", None)
    cands = [Path(base) / "direwolf"] if base else []
    cands.append(Path(__file__).resolve().parent.parent / "build" / "direwolf")
    return next((d for d in cands if (d / EXE).is_file()), None)


def find_binary() -> str:
    env = os.environ.get("BMM_DIREWOLF", "").strip()
    if env and os.path.isfile(env):
        return env
    d = bundled_dir()
    if d:
        exe = d / EXE
        if sys.platform != "win32" and not os.access(exe, os.X_OK):
            try:                                   # paketin purku voi hukata suoritusoikeuden
                exe.chmod(0o755)
            except OSError:
                pass
        return str(exe)
    p = shutil.which("direwolf")
    if p:
        return p
    cands = {"win32": [r"C:\Program Files\direwolf\direwolf.exe", r"C:\direwolf\direwolf.exe"],
             "darwin": ["/opt/homebrew/bin/direwolf", "/usr/local/bin/direwolf"]}.get(sys.platform,
                                                                                   ["/usr/bin/direwolf", "/usr/local/bin/direwolf"])
    return next((c for c in cands if os.path.isfile(c)), "")


def defaults() -> dict:
    return {"adev_in": "", "adev_out": "", "modem": 1200, "ptt": "none", "ptt_dev": "", "txdelay": 300, "level": 0}


def normalize(it: dict, old: dict | None = None) -> dict:
    """Radion Direwolf-asetukset tarkistettuina (asetustiedostoon ei päädy mitään tarkistamatonta)."""
    d = {**defaults(), **{k: v for k, v in (old or {}).items() if k in defaults()}}
    for k in ("adev_in", "adev_out"):
        v = str(it.get(k, d[k]) or "").strip()
        if v and not DEV_RE.match(v):
            raise ValueError(tr("Virheellinen äänikortti: {x}", x=v[:40]))
        d[k] = v
    raw = it.get("modem", d["modem"]) or 1200
    try:
        modem = "ais" if str(raw).lower() == "ais" else int(raw)
    except (TypeError, ValueError):
        modem = 0
    if modem not in MODEMS:
        raise ValueError(tr("Virheellinen arvo: {x}", x=it.get("modem")))
    d["modem"] = modem
    ptt = str(it.get("ptt", d["ptt"]) or "none")
    if ptt not in PTT_KINDS:
        raise ValueError(tr("Virheellinen arvo: {x}", x=ptt))
    d["ptt"] = ptt
    dev = str(it.get("ptt_dev", d["ptt_dev"]) or "").strip()
    if dev and not SERIAL_RE.match(dev):
        raise ValueError(tr("Virheellinen sarjaportti: {x}", x=dev[:40]))
    d["ptt_dev"] = dev
    try:
        txd = int(it.get("txdelay", d["txdelay"]) or 300)
    except (TypeError, ValueError):
        txd = 300
    d["txdelay"] = max(50, min(1000, txd))
    return d


def _q(s: str) -> str:
    return '"' + s.replace('"', '""') + '"'


def build_conf(dw: dict, kiss_port: int, rig_addr: str = "", rate: int = 0) -> str:
    """Direwolfin asetustiedosto. Vain KISS-portti paikallisesti; ei AGW-porttia, ei iGatea, ei majakoita.
    rate = näytetaajuus, kun ääni ei tule äänikortilta vaan putkesta (SDR-tikku: adev_in "stdin", adev_out "null")."""
    din, dout = dw.get("adev_in") or "", dw.get("adev_out") or ""
    if not din:
        raise ValueError(tr("Valitse äänikortti"))
    lines = ["# Monitor for Amateur Radio kirjoittaa tämän tiedoston itse – muutokset ohjelman asetuksissa.",
             f"ADEVICE {_q(din)} {_q(dout or din)}", "ACHANNELS 1", "CHANNEL 0", "MYCALL N0CALL",
             "MODEM AIS" if dw.get("modem") == "ais" else
             # HF 300 bd: 1600/1800 Hz ja 7 rinnakkaista demodulaattoria 30 Hz:n välein (sietää SSB:n virhevirityksen)
             "MODEM 300 1600:1800 7@30" if int(dw.get("modem") or 1200) == 300 else f"MODEM {int(dw.get('modem') or 1200)}"]
    if dw.get("modem") == "ais":
        lines.insert(2, "ARATE 48000")      # 9600 bps vaatii suuren näytetaajuuden
    elif rate:
        lines.insert(2, f"ARATE {int(rate)}")
    ptt, dev = ("none", "") if dw.get("modem") == "ais" else (dw.get("ptt") or "none", dw.get("ptt_dev") or "")
    if ptt == "rig":
        if not rig_addr:
            raise ValueError(tr("Lähettimen avaus radion ohjauksella vaatii radion ohjauksen (rigctld)"))
        lines.append(f"PTT RIG 2 {rig_addr}")
    elif ptt in ("rts", "dtr"):
        if not dev:
            raise ValueError(tr("Valitse sarjaportti lähettimen avaukseen"))
        lines.append(f"PTT {dev} {ptt.upper()}")
    elif ptt == "cm108":
        lines.append(f"PTT CM108 {dev}".rstrip())
    txd = max(5, min(100, round(int(dw.get("txdelay") or 300) / 10)))
    lines += [f"TXDELAY {txd}", "TXTAIL 10", "AGWPORT 0", "KISSPORT 0", f"KISSPORT {int(kiss_port)} 0", ""]
    return "\n".join(lines)


def free_port() -> int:
    """Vapaa paikallinen portti Direwolfin hyväksymältä väliltä (1024–49151; käyttöjärjestelmän satunnaisportit ovat
    usein tämän yläpuolella)."""
    import random
    for _ in range(100):
        port = random.randint(20000, 49151)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError(tr("KISS-portti on varattu"))


# ---------------- äänikortit ----------------
def linux_cards(text: str) -> list[dict]:
    """/proc/asound/cards → ALSA-laitteet (plughw:CARD=<id>,DEV=0 muuntaa näytetaajuuden tarvittaessa)."""
    out = []
    for m in re.finditer(r"^\s*(\d+)\s+\[(\S+)\s*\]:\s*(.+?)\n\s+(.+)$", text, re.M):
        cid, desc = m.group(2), m.group(4).strip()
        out.append({"id": f"plughw:CARD={cid},DEV=0", "name": desc or m.group(3).strip(), "in": True, "out": True})
    return out


def parse_devices(text: str) -> list[dict]:
    """Direwolfin oma laitelista: Windows (waveIn/waveOut) tai macOS (PortAudio)."""
    devs: dict[str, dict] = {}
    if "Available audio input devices" in text or "Available audio output devices" in text:
        mode = ""
        for line in text.splitlines():
            if "Available audio input devices" in line:
                mode = "in"
                continue
            if "Available audio output devices" in line:
                mode = "out"
                continue
            m = re.match(r"^\s*[ *]*\s*(\d+):\s+(.+?)(\s+\(channels? [\d &]+\))?\s*$", line)
            if mode and m and not m.group(2).startswith(("UDP", "stdin")):
                name = m.group(2).strip()
                d = devs.setdefault(name, {"id": name, "name": name, "in": False, "out": False})
                d[mode] = True
            elif mode and line.strip() and not m:
                mode = ""
        return list(devs.values())
    for block in re.split(r"-{10,} device #\d+", text)[1:]:
        name = re.search(r'Name\s*=\s*"(.*)"', block)
        if not name:
            continue
        ins = re.search(r"Max inputs\s*=\s*(\d+)", block)
        outs = re.search(r"Max outputs\s*=\s*(\d+)", block)
        n = name.group(1)
        d = devs.setdefault(n, {"id": n, "name": n, "in": False, "out": False})
        d["in"] = d["in"] or bool(ins and int(ins.group(1)))
        d["out"] = d["out"] or bool(outs and int(outs.group(1)))
    return list(devs.values())


_dev_cache: tuple[float, list[dict]] = (0.0, [])


def list_devices(force: bool = False) -> dict:
    """Äänikortit valintalistaan. Windowsissa ja macOS:ssä Direwolf käynnistetään hetkeksi, jolloin se tulostaa
    laitteensa (tarkalleen samat nimet, joilla se ne myöhemmin avaa)."""
    global _dev_cache
    if not force and time.time() - _dev_cache[0] < 60:
        return {"devices": _dev_cache[1], "binary": bool(find_binary())}
    devs: list[dict] = []
    if sys.platform.startswith("linux"):
        try:
            devs = linux_cards(Path("/proc/asound/cards").read_text("utf-8", errors="replace"))
        except OSError:
            devs = []
        devs.append({"id": "default", "name": tr("Järjestelmän oletus"), "in": True, "out": True})
    else:
        exe = find_binary()
        if exe:
            devs = probe_devices(exe)
    _dev_cache = (time.time(), devs)
    return {"devices": devs, "binary": bool(find_binary())}


def probe_devices(exe: str, seconds: float = 4.0) -> list[dict]:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        conf = Path(tmp) / "probe.conf"
        conf.write_text('ADEVICE "bmm-probe-ei-laitetta"\nAGWPORT 0\nKISSPORT 0\n', "utf-8")
        kw = {"creationflags": NO_WINDOW} if sys.platform == "win32" else {}
        try:
            p = subprocess.Popen([exe, "-c", str(conf), "-t", "0"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, cwd=str(Path(exe).parent), **kw)
        except OSError as e:
            log.info("Direwolfin laitelista: %s", e)
            return []
        try:
            out, _ = p.communicate(timeout=seconds)
        except subprocess.TimeoutExpired:
            p.kill()
            out, _ = p.communicate()
        return parse_devices(out.decode("utf-8", errors="replace"))


# ---------------- tulosteen tulkinta ----------------
ERRORS = [
    (re.compile(r"Could not open audio device|Couldn't open audio|audio_open.*fail|Pa_OpenStream|"
                r"doesn't match any of the (input|output) devices|Invalid (input|output).*audio device", re.I),
     "Äänikorttia ei voitu avata – onko se kytketty ja muiden ohjelmien käytöstä vapaa?"),
    (re.compile(r"Device or resource busy", re.I), "Äänikortti on toisen ohjelman käytössä (esim. NeoAPRS tai Graywolf)"),
    (re.compile(r"Can't open .*(serial|tty|COM)|Could not open serial port|ERROR - Could not open", re.I),
     "Lähettimen avauksen sarjaporttia ei voitu avata"),
    (re.compile(r"rig_open.*fail|Hamlib.*error|Rig open error", re.I), "Lähettimen avaus: radion ohjaus (rigctld) ei vastaa"),
    (re.compile(r"CM108.*(not found|Could not|failed)|Could not find.*CM108", re.I), "CM108-äänikorttia lähettimen avaukseen ei löydy"),
    (re.compile(r"Address already in use|Unable to bind", re.I), "KISS-portti on varattu"),
]
PKT_LEVEL_RE = re.compile(r"audio level = (\d+)\(")             # kuullun paketin taso (Direwolfin ohje: noin 50)
AVG_LEVEL_RE = re.compile(r"receive audio level CH\d+ (\d+)")    # jakson keskiarvo (sisältää hiljaisuuden)
HEARD_RE = re.compile(r"^\[\d+(?:\.\d)?\]\s")


def interpret(line: str) -> dict:
    """Yksi tulosterivi → {"level": n} (kuullun paketin taso) / {"avg": n} / {"error": teksti} / {"ready": True} / {}."""
    m = PKT_LEVEL_RE.search(line)
    if m:
        return {"level": int(m.group(1))}
    m = AVG_LEVEL_RE.search(line)
    if m:
        return {"avg": int(m.group(1))}
    if "Ready to accept KISS TCP client" in line:
        return {"ready": True}
    for rx, msg in ERRORS:
        if rx.search(line):
            return {"error": tr(msg)}
    return {}


def _cmdline(pid: int) -> str:
    """Prosessin komentorivi (tyhjä, jos prosessia ei ole) – oma vanha Direwolf tunnistetaan asetustiedostosta."""
    try:
        if sys.platform.startswith("linux"):
            return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        if sys.platform == "win32":
            r = subprocess.run(["wmic", "process", "where", f"ProcessId={int(pid)}", "get", "CommandLine", "/value"],
                               capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW)
            if "CommandLine=" in r.stdout:
                return r.stdout
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"],
                               capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW)
            return r.stdout
        r = subprocess.run(["ps", "-p", str(int(pid)), "-o", "command="], capture_output=True, text=True, timeout=5)
        return r.stdout
    except (OSError, subprocess.SubprocessError, ValueError):
        return ""


def kill_stale(workdir: Path) -> bool:
    """Lopettaa edellisen kerran käynnistetyn Direwolfin, jos se on yhä käynnissä (esim. ohjelma kaatui):
    pid-tiedosto ja tarkistus, että prosessin komentorivillä on tämän radion asetustiedosto."""
    pidf = workdir / "direwolf.pid"
    try:
        pid = int(pidf.read_text().strip())
    except (OSError, ValueError):
        return False
    conf = str(workdir / "direwolf.conf")
    cmd = _cmdline(pid)
    killed = False
    if pid > 1 and "direwolf" in cmd.lower() and conf in cmd:
        log.info("Lopetetaan aiempi Direwolf (pid %d)", pid)
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=10, creationflags=NO_WINDOW)
            else:
                import signal
                os.kill(pid, signal.SIGTERM)
                for _ in range(20):
                    time.sleep(0.1)
                    if not _cmdline(pid):
                        break
                else:
                    os.kill(pid, signal.SIGKILL)
            killed = True
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        pidf.unlink()
    except OSError:
        pass
    return killed


def _die_with_parent():
    """Linux: Direwolf saa SIGTERMin, jos ohjelma kaatuu tai suljetaan (ei orpoja, jotka varaavat äänikortin)."""
    try:
        import ctypes
        import signal
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)     # PR_SET_PDEATHSIG
    except Exception:  # noqa: BLE001
        pass


class DirewolfProcess:
    """Yksi Direwolf-prosessi radiota kohti. start() kirjoittaa asetukset ja käynnistää; tulosteen tila status-kenttiin."""

    def __init__(self, workdir: Path, name: str):
        self.workdir = workdir
        self.name = name
        self.proc: asyncio.subprocess.Process | None = None
        self.port = 0
        self.lines: collections.deque[str] = collections.deque(maxlen=200)
        self.state = {"running": False, "ready": False, "level": None, "error": None, "started": None}
        self.levels: collections.deque[int] = collections.deque(maxlen=10)

    async def start(self, conf_text_for_port, exe: str = "", stdin: int = asyncio.subprocess.DEVNULL):
        exe = exe or find_binary()
        if not exe:
            raise RuntimeError(tr("Direwolf puuttuu tästä asennuksesta (lähdekoodista ajettaessa asenna direwolf)"))
        self.port = free_port()
        text = conf_text_for_port(self.port)
        self.workdir.mkdir(parents=True, exist_ok=True)
        await asyncio.get_running_loop().run_in_executor(None, kill_stale, self.workdir)
        conf = self.workdir / "direwolf.conf"
        conf.write_text(text, "utf-8")
        kw = {"creationflags": NO_WINDOW} if sys.platform == "win32" else {}
        if sys.platform.startswith("linux"):
            kw["preexec_fn"] = _die_with_parent
        self.state.update(running=True, ready=False, error=None, level=None, audio_at=None, started=time.time())
        self.proc = await asyncio.create_subprocess_exec(
            exe, "-c", str(conf), "-t", "0", "-a", "30", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            stdin=stdin, cwd=str(Path(exe).parent), **kw)
        try:
            (self.workdir / "direwolf.pid").write_text(str(self.proc.pid))
        except OSError:
            pass
        log.info("Direwolf käynnistetty (%s, KISS 127.0.0.1:%d)", self.name, self.port)
        asyncio.get_running_loop().create_task(self._read(self.proc))

    async def _read(self, proc):
        assert proc.stdout
        while True:
            raw = await proc.stdout.readline()
            if not raw:
                break
            line = raw.decode("utf-8", errors="replace").rstrip()
            if not line or "root user" in line or "privileges available" in line or "security risk" in line:
                continue
            self.lines.append(line)
            info = interpret(line)
            if "error" in info:
                self.state["error"] = info["error"]
                log.warning("Direwolf (%s): %s", self.name, line)
            elif "level" in info:
                self.levels.append(info["level"])
                self.state["level"] = info["level"]
            elif info.get("ready"):
                self.state["ready"] = True
            elif "avg" in info:
                self.state["audio_at"] = time.time()        # ääntä tulee
            elif not HEARD_RE.match(line):
                log.debug("Direwolf (%s): %s", self.name, line)
        code = await proc.wait()
        self.state.update(running=False, ready=False)
        if code not in (0, None) and not self.state.get("error"):
            tail = " / ".join(list(self.lines)[-3:])
            self.state["error"] = tr("Direwolf pysähtyi (koodi {c}): {t}", c=code, t=tail[:200])
        log.info("Direwolf (%s) pysähtyi, koodi %s", self.name, code)

    async def wait_ready(self, timeout: float = 15.0) -> bool:
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.state["ready"]:
                return True
            if self.proc is None or self.proc.returncode is not None:
                return False
            await asyncio.sleep(0.2)
        return self.state["ready"]

    def level_info(self) -> dict | None:
        """Kuultujen pakettien tasot: viimeisin, keskiarvo ja määrä (enintään 10 viimeisintä)."""
        if not self.levels:
            return None
        return {"last": self.levels[-1], "avg": round(sum(self.levels) / len(self.levels)), "n": len(self.levels)}

    def stop(self):
        p, self.proc = self.proc, None
        if p and p.returncode is None:
            try:
                p.terminate()
            except ProcessLookupError:
                pass
            else:
                loop = asyncio.get_event_loop()
                loop.call_later(3, lambda: p.returncode is None and p.kill())
        self.state.update(running=False, ready=False)
