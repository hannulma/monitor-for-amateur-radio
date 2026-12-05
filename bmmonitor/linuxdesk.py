"""Linux: käynnistin (.desktop) ja kuvake sovellusvalikkoon ja telakkaan.

Linux-julkaisu on pelkkä ohjelmatiedosto ilman asennusohjelmaa. Ilman käynnistintä työpöytä näyttää
yleiskuvakkeen (esim. Ubuntun telakassa ratas). Ohjelma kirjoittaa käynnistyksessä käyttäjän omaan kansioon
(~/.local/share) kuvakkeen ja käynnistimen, joka osoittaa tähän ohjelmatiedostoon. Jos käyttäjällä on jo oma
käynnistin, joka käynnistää saman ohjelman, sen kuvake ja nimi päivitetään paikallaan (telakkaan kiinnitys säilyy).
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import sys
from pathlib import Path

log = logging.getLogger("bmmonitor.linuxdesk")

APP_FILE = "monitor-for-amateur-radio"          # käynnistimen ja kuvakkeen tiedostonimi
NAME = "Monitor for Amateur Radio"
ICONS = Path(__file__).parent / "static" / "icons"
OLD_BIN = "monitor-for-brandmeister"             # ohjelmatiedoston nimi (sisäinen tunniste, ei muuteta)


def data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def program_path() -> Path | None:
    """Ohjelmatiedosto, jota käynnistin käyttää: PyInstaller-paketti tai pipin asentama komento."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    arg = Path(sys.argv[0]) if sys.argv and sys.argv[0] else None
    if arg and arg.name == OLD_BIN and arg.exists():
        return arg.resolve()
    found = shutil.which(OLD_BIN)
    return Path(found).resolve() if found else None


def _quote(p: Path) -> str:
    s = str(p)
    return f'"{s}"' if re.search(r'[\s"\'\\$`]', s) else s


def entry_text(exe: Path, icon: Path, comment: str) -> str:
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        f"Name={NAME}",
        "GenericName=Amateur radio monitor",
        f"Comment={comment}",
        f"Exec={_quote(exe)}",
        f"Icon={icon}",
        "Terminal=false",
        "Categories=HamRadio;Network;Utility;",
        "Keywords=BrandMeister;DMR;APRS;POTA;WWFF;ham;radio;",
        "StartupNotify=false",
        "",
    ])


def _set_key(text: str, key: str, value: str) -> str:
    """Aseta [Desktop Entry] -osion avain (ensimmäinen esiintymä), lisää puuttuessa osion loppuun."""
    lines = text.splitlines()
    section, first_other = None, None
    for i, line in enumerate(lines):
        if line.startswith("["):
            if section == "[Desktop Entry]" and first_other is None:
                first_other = i
            section = line.strip()
            continue
        if section == "[Desktop Entry]" and line.split("=", 1)[0].strip() == key:
            lines[i] = f"{key}={value}"
            return "\n".join(lines) + "\n"
    at = first_other if first_other is not None else len(lines)
    lines.insert(at, f"{key}={value}")
    return "\n".join(lines) + "\n"


def _points_to(text: str, exe: Path) -> bool:
    for line in text.splitlines():
        if line.startswith("Exec="):
            cmd = line[5:].strip().strip('"').split()[0] if line[5:].strip() else ""
            cmd = cmd.strip('"')
            return cmd == str(exe) or Path(cmd).name == OLD_BIN
    return False


def ensure(exe: Path | None = None, home: Path | None = None, comment: str = "") -> list[Path]:
    """Kirjoita kuvake ja käynnistin; palauttaa muutetut tiedostot. Ei kaada ohjelmaa virheisiin."""
    exe = exe or program_path()
    if not exe:
        return []
    base = home or data_home()
    changed: list[Path] = []
    try:
        icon_dir = base / "icons" / "hicolor" / "256x256" / "apps"
        icon = icon_dir / f"{APP_FILE}.png"
        src = ICONS / "icon-256.png"
        if not icon.exists() or icon.read_bytes() != src.read_bytes():
            icon_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, icon)
            changed.append(icon)
        apps = base / "applications"
        apps.mkdir(parents=True, exist_ok=True)
        comment = comment or "BrandMeister, APRS, POTA/WWFF"
        # käyttäjän oma käynnistin samalle ohjelmalle: päivitetään kuvake ja nimi paikallaan
        own = apps / f"{APP_FILE}.desktop"
        others = []
        for f in sorted(apps.glob("*.desktop")):
            if f == own:
                continue
            try:
                t = f.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if "[Desktop Entry]" in t and _points_to(t, exe):
                others.append((f, t))
        if others:
            for f, t in others:
                new = _set_key(_set_key(t, "Icon", str(icon)), "Name", NAME)
                if new != t:
                    f.write_text(new, encoding="utf-8")
                    changed.append(f)
            if own.exists():            # ei kahta samaa sovellusta valikkoon
                own.unlink()
                changed.append(own)
        else:
            text = entry_text(exe, icon, comment)
            if not own.exists() or own.read_text(encoding="utf-8") != text:
                own.write_text(text, encoding="utf-8")
                own.chmod(0o755)
                changed.append(own)
        if changed:
            log.info("Linux-käynnistin ja kuvake päivitetty: %s", ", ".join(str(p) for p in changed))
    except Exception as e:  # noqa: BLE001
        log.info("Linux-käynnistintä ei voitu kirjoittaa: %s", e)
    return changed
