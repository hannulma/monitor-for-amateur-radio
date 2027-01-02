"""Tiedostojen varma tallennus (0.59): vanha tiedosto ei häviä, vaikka kirjoitus katkeaisi (sähkökatko, levy täynnä).

Uusi sisältö kirjoitetaan ensin viereen ja vaihdetaan vanhan tilalle vasta, kun se on kokonaan levyllä. Asetuksista
säilytetään lisäksi edellinen ehjä versio (config.json.bak), josta ohjelma jatkaa, jos itse tiedosto on rikki.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import time
from pathlib import Path

from . import secret_store

log = logging.getLogger("bmmonitor.safefile")

RETRIES = 6                     # Windows: virustorjunta tai varmuuskopiointi voi pitää tiedostoa hetken auki


def write_bytes(path: Path, data: bytes, mode: int | None = None) -> None:
    """Kirjoittaa tiedoston kokonaan tai ei lainkaan. Oikeudet säilyvät ennallaan, ellei mode kerro muuta."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    if mode is None:
        try:
            mode = path.stat().st_mode & 0o777
        except OSError:
            pass
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())                   # ilman tätä sähkökatko voi jättää tyhjän tiedoston
        if mode is not None and os.name != "nt":
            os.chmod(tmp, mode)
        _swap(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _swap(tmp: Path, path: Path) -> None:
    for i in range(RETRIES):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if os.name != "nt" or i == RETRIES - 1:
                raise
            time.sleep(0.05 * (i + 1))


def write_text(path: Path, text: str) -> None:
    write_bytes(path, text.encode("utf-8"))


def write_json(path: Path, obj, **kw) -> None:
    write_text(path, json.dumps(obj, **{"ensure_ascii": False, **kw}))


def bak_path(path: Path) -> Path:
    return Path(path).with_name(Path(path).name + ".bak")


def read_dict(path: Path) -> dict | None:
    """Tiedoston JSON-sanakirja tai None, jos tiedosto puuttuu, on rikki tai sisältää muuta."""
    try:
        d = json.loads(Path(path).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def write_config(path: Path, cfg: dict) -> None:
    """Asetukset levylle; edellinen ehjä tiedosto jää nimelle .bak. Sama sisältö ei kirjoita mitään.
    Poistettu tai salasanavarastoon siirretty salasana ei saa jäädä vanhaan versioon."""
    path = Path(path)
    data = json.dumps(cfg, indent=2, ensure_ascii=False).encode("utf-8")
    try:
        old = path.read_bytes()
    except OSError:
        old = b""
    if old == data:
        return
    prev = read_dict(path) if old else None
    if prev is not None:
        try:
            prev = secret_store.scrub(prev, secret_store.values(cfg))
            write_bytes(bak_path(path), json.dumps(prev, indent=2, ensure_ascii=False).encode("utf-8"), path.stat().st_mode & 0o777)
        except OSError as e:                       # kopio on lisäturva: sen puute ei saa estää tallennusta
            log.warning("Asetusten edellistä versiota ei voitu tallentaa: %s", e)
    write_bytes(path, data)


def set_aside(path: Path, copy: bool = False) -> Path | None:
    """Rikkinäinen tiedosto talteen toiselle nimelle, jotta sitä ei kirjoiteta yli. copy: alkuperäinen jää paikalleen."""
    path = Path(path)
    to = path.with_name(f"{path.stem}.broken-{time.strftime('%Y%m%d-%H%M%S')}{path.suffix}")
    try:
        if copy:
            shutil.copy2(path, to)
        else:
            os.replace(path, to)
        return to
    except OSError as e:
        log.warning("Rikkinäistä tiedostoa %s ei voitu siirtää: %s", path.name, e)
        return None


def load_config(path: Path, more=()) -> tuple[dict | None, str, str]:
    """(asetukset, mistä ne saatiin, rikkinäisen tiedoston uusi nimi). "" = tiedostosta, tai sitä ei ole (ensimmäinen käynnistys),
    "bak" = edellisestä versiosta, "backup" = varmuuskopiosta, "lost" = ehjää ei löytynyt mistään.
    more: funktio, joka antaa varmuuskopioiden asetukset uusimmasta alkaen. Löytynyt versio kirjoitetaan heti tiedostoon."""
    path = Path(path)
    if not path.exists():
        return None, "", ""
    d = read_dict(path)
    if d is not None:
        return d, "", ""
    log.error("Asetustiedosto %s on rikki", path)
    broken = set_aside(path, copy=True) or set_aside(path)          # jos tiedostoa ei voi edes lukea, se siirretään sellaisenaan
    name, found, src = broken.name if broken else "", None, "lost"
    bak = read_dict(bak_path(path))
    if bak:
        found, src = bak, "bak"
    else:
        found = next((c for c in more() if isinstance(c, dict) and c), None) if callable(more) else None
        src = "backup" if found else "lost"
    if found:
        write_json(path, found, indent=2)
    return found, src, name
