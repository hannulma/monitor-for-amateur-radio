"""Radion ohjaus Hamlibin rigctld:n kautta (Winlinkin radioyhteydet, Pat).

Pat ohjaa radiota vain rigctld:n TCP-yhteydellä (hamlib_rigs: network "tcp"). Tämä moduuli:
- löytää rigctld-ohjelman ja sen mallilistan (`rigctld -l`),
- käynnistää rigctld:n valitulle mallille ja CAT-portille (jos käyttäjä ei aja omaansa),
- kysyy radion taajuuden ja moodin (Testaa-painike): rigctld:n tekstiprotokolla `f` / `m`.

Ei koskaan aseta taajuutta itse: Pat tekee QSY:n yhteyden ajaksi ja palauttaa taajuuden.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger("bmmonitor.rigctl")

RIG_PORT_BASE = 4541          # BM Monitorin käynnistämät rigctld:t (4532 jätetään käyttäjän omalle)
SPEEDS = (0, 1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)
_models: list[dict] | None = None
_models_at = 0.0
ADDR_RE = re.compile(r"^(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.\-]+):(\d{1,5})$")


def find_rigctld() -> str:
    p = shutil.which("rigctld")
    if p:
        return p
    cands = []
    if sys.platform == "win32":
        for d in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
            if d:
                cands += [str(x) for x in Path(d).glob("hamlib*/bin/rigctld.exe")]
    elif sys.platform == "darwin":
        cands = ["/opt/homebrew/bin/rigctld", "/usr/local/bin/rigctld"]
    else:
        cands = ["/usr/bin/rigctld", "/usr/local/bin/rigctld"]
    return next((c for c in cands if os.path.isfile(c)), "")


def parse_models(text: str) -> list[dict]:
    """`rigctld -l` → [{id, mfg, model, status}]. Sarakkeet erotetaan vähintään kahdella välilyönnillä."""
    out = []
    for line in text.splitlines():
        m = re.match(r"^\s*(\d+)\s{2,}(.+?)\s{2,}(.+?)\s{2,}\S+\s{2,}(\S+)", line)
        if not m:
            continue
        mid, mfg, model, status = int(m.group(1)), m.group(2).strip(), m.group(3).strip(), m.group(4)
        if mid in (2,):           # NET rigctl: ketjutus, ei tarvita
            continue
        out.append({"id": mid, "mfg": mfg, "model": model, "status": status})
    out.sort(key=lambda r: (r["mfg"].lower() != "hamlib", r["mfg"].lower(), r["model"].lower()))
    return out


def list_models(path: str = "") -> list[dict]:
    global _models, _models_at
    if _models is not None and time.time() - _models_at < 3600:
        return _models
    path = path or find_rigctld()
    if not path:
        return []
    try:
        kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        r = subprocess.run([path, "-l"], capture_output=True, text=True, timeout=15, **kw)
        _models, _models_at = parse_models(r.stdout), time.time()
    except (OSError, subprocess.SubprocessError) as e:
        log.info("rigctld -l: %s", e)
        _models, _models_at = [], time.time()
    return _models


def valid_addr(a: str) -> bool:
    m = ADDR_RE.match(a or "")
    return bool(m) and 0 < int(m.group(2)) < 65536


async def query(addr: str, timeout: float = 4.0) -> dict:
    """Radion taajuus ja moodi rigctld:ltä: {"ok", "hz", "mode", "error"}."""
    m = ADDR_RE.match(addr or "")
    if not m:
        return {"ok": False, "error": "address"}
    host = m.group(1).strip("[]")
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection(host, int(m.group(2))), timeout)
    except (OSError, asyncio.TimeoutError):
        return {"ok": False, "error": "connect"}
    try:
        w.write(b"f\nm\n")
        await w.drain()
        lines: list[str] = []
        while len(lines) < 3:
            ln = await asyncio.wait_for(r.readline(), timeout)
            if not ln:
                break
            lines.append(ln.decode("ascii", "replace").strip())
        if not lines or lines[0].startswith("RPRT"):
            return {"ok": False, "error": "rig"}
        hz = int(float(lines[0]))
        mode = lines[1] if len(lines) > 1 and not lines[1].startswith("RPRT") else ""
        return {"ok": hz > 0, "hz": hz, "mode": mode, "error": "" if hz > 0 else "rig"}
    except (OSError, asyncio.TimeoutError, ValueError):
        return {"ok": False, "error": "rig"}
    finally:
        w.close()


class RigProcesses:
    """BM Monitorin käynnistämät rigctld:t (kind "start"): yksi kutakin radiota kohti, portti RIG_PORT_BASE + n."""

    def __init__(self, log_dir: Path):
        self.log_dir = log_dir
        self.procs: dict[str, tuple[subprocess.Popen, tuple]] = {}
        self.errors: dict[str, str] = {}

    def ensure(self, rigs: list[dict]):
        want = {}
        for i, r in enumerate(rigs):
            if r.get("kind") == "start" and r.get("model") and r.get("port"):
                want[r["id"]] = (int(r["model"]), str(r["port"]), int(r.get("speed") or 0), RIG_PORT_BASE + i)
        for rid in list(self.procs):
            p, spec = self.procs[rid]
            if want.get(rid) != spec or p.poll() is not None:
                self._stop(rid)
        for rid, spec in want.items():
            if rid not in self.procs:
                self._start(rid, spec)

    def port_of(self, rigs: list[dict], rid: str) -> int:
        idx = next((i for i, r in enumerate(rigs) if r["id"] == rid), 0)
        return RIG_PORT_BASE + idx

    def _start(self, rid: str, spec: tuple):
        model, port, speed, tcp = spec
        exe = find_rigctld()
        if not exe:
            self.errors[rid] = "no-rigctld"
            return
        cmd = [exe, "-m", str(model), "-r", port, "-T", "127.0.0.1", "-t", str(tcp)]
        if speed:
            cmd += ["-s", str(speed)]
        try:
            logf = open(self.log_dir / f"rigctld-{rid}.log", "ab")    # noqa: SIM115
            kw = {"stdout": logf, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL}
            if sys.platform == "win32":
                kw["creationflags"] = 0x08000000
            p = subprocess.Popen(cmd, **kw)
            self.procs[rid] = (p, spec)
            self.errors.pop(rid, None)
            log.info("rigctld käynnistetty: %s (pid %s)", " ".join(cmd), p.pid)
        except OSError as e:
            self.errors[rid] = str(e)
            log.warning("rigctld: %s", e)

    def _stop(self, rid: str):
        p, _ = self.procs.pop(rid)
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
        log.info("rigctld pysäytetty (%s)", rid)

    def running(self, rid: str) -> bool:
        p = self.procs.get(rid)
        return bool(p and p[0].poll() is None)

    def stop_all(self):
        for rid in list(self.procs):
            self._stop(rid)
