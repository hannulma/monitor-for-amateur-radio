"""Äänikortin tulo- ja lähtötaso äänikorttiradiolle (Direwolf ei säädä tasoja itse).

Linux: ALSA-mikseri komennoilla `amixer -c <kortti> scontents` ja `amixer -c <kortti> sset`. Windows ja macOS:
taso säädetään järjestelmän ääniasetuksista (open_system_settings avaa ne).
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys

from .i18n import tr

CARD_RE = re.compile(r"CARD=([A-Za-z0-9_\-]+)")
NAME_RE = re.compile(r"^[A-Za-z0-9 _\-\.]{1,60}$")


def card_of(adev: str) -> str:
    """plughw:CARD=Device,DEV=0 → Device ("" jos ei ALSA-korttia, esim. default)."""
    m = CARD_RE.search(adev or "")
    return m.group(1) if m else ""


def parse_scontents(text: str) -> list[dict]:
    """`amixer scontents` → [{name, capture: %|None, playback: %|None}] säätimistä, joilla on äänenvoimakkuus."""
    out = []
    for block in re.split(r"^Simple mixer control ", text, flags=re.M)[1:]:
        head = re.match(r"'(.+?)',(\d+)", block)
        if not head:
            continue
        caps = re.search(r"Capabilities:(.*)", block)
        caps = caps.group(1).split() if caps else []
        cap = re.search(r"Capture \d+ \[(\d+)%\]", block)
        play = re.search(r"Playback \d+ \[(\d+)%\]", block)
        item = {"name": head.group(1) if head.group(2) == "0" else f"{head.group(1)},{head.group(2)}",
                "capture": int(cap.group(1)) if cap and ("cvolume" in caps) else None,
                "playback": int(play.group(1)) if play and ("pvolume" in caps) else None}
        if item["capture"] is not None or item["playback"] is not None:
            out.append(item)
    return out


def levels(card: str) -> dict:
    """Kortin tulo- ja lähtösäätimet. Tulo = säätimet, joilla on tallennustaso (esim. Mic, Capture); lähtö =
    toistosäätimet, joilla ei ole tallennustasoa (esim. Speaker, PCM) – Mic-säätimen toisto on vain kuuntelua."""
    if not sys.platform.startswith("linux"):
        return {"supported": False, "system": True}
    exe = shutil.which("amixer")
    if not exe or not card:
        return {"supported": False, "system": False,
                "reason": tr("Säätö vaatii amixer-ohjelman (alsa-utils)") if not exe else tr("Valitse äänikortti")}
    try:
        r = subprocess.run([exe, "-c", card, "scontents"], capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.SubprocessError) as e:
        return {"supported": False, "system": False, "reason": str(e)}
    if r.returncode != 0:
        return {"supported": False, "system": False, "reason": (r.stderr or r.stdout).strip()[:200]}
    ctl = parse_scontents(r.stdout)
    return {"supported": True, "card": card,
            "input": [{"name": c["name"], "pct": c["capture"]} for c in ctl if c["capture"] is not None],
            "output": [{"name": c["name"], "pct": c["playback"]} for c in ctl if c["playback"] is not None and c["capture"] is None]}


def set_level(card: str, name: str, direction: str, pct: int) -> dict:
    if not sys.platform.startswith("linux"):
        raise ValueError(tr("Tason säätö ohjelmasta toimii vain Linuxissa"))
    if not card or not re.fullmatch(r"[A-Za-z0-9_\-]{1,40}", card) or not NAME_RE.match(name or ""):
        raise ValueError(tr("Virheellinen valinta"))
    if direction not in ("capture", "playback"):
        raise ValueError(tr("Virheellinen valinta"))
    pct = max(0, min(100, int(pct)))
    exe = shutil.which("amixer")
    if not exe:
        raise ValueError(tr("Säätö vaatii amixer-ohjelman (alsa-utils)"))
    r = subprocess.run([exe, "-c", card, "sset", name, direction, f"{pct}%"], capture_output=True, text=True, timeout=8)
    if r.returncode != 0:
        raise ValueError((r.stderr or r.stdout).strip()[:200] or tr("Säätö epäonnistui"))
    return levels(card)


def open_system_settings() -> bool:
    """Windows: Ääni-ikkuna (Tallennus/Toisto); macOS: Ääni-asetukset. Vain omalla koneella."""
    try:
        if sys.platform == "win32":
            subprocess.Popen(["control", "mmsys.cpl,,1"], creationflags=0x08000000)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.sound"])
        else:
            return False
        return True
    except OSError:
        return False
