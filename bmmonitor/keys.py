"""Ohjelman omat palveluavaimet (esim. WWFF Spotline).

Avaimet EIVÄT ole lähdekoodissa: julkaisun koonti (release.yml) kirjoittaa ne GitHubin salaisuuksista
tiedostoon _build_keys.py vain valmiisiin ohjelmapaketteihin (Windows, macOS, Linux). Lähdekoodista ja
pip-paketista ajettaessa avainta ei ole – silloin käytetään käyttäjän omaa avainta (salasanavarasto) tai
toimitaan ilman (esim. APSPOT-reitti). Peitto estää vain avaimen löytymisen tekstihaulla.
"""
from __future__ import annotations

import base64

from . import secret_store

_MASK = b"Monitor for Amateur Radio"
WWFF_SECRET = "wwff-api-key"          # käyttäjän oma avain salasanavarastossa


def mask(value: str) -> str:
    raw = value.encode()
    return base64.b64encode(bytes(b ^ _MASK[i % len(_MASK)] for i, b in enumerate(raw))).decode()


def unmask(value: str) -> str:
    try:
        raw = base64.b64decode(value or "")
        return bytes(b ^ _MASK[i % len(_MASK)] for i, b in enumerate(raw)).decode()
    except (ValueError, UnicodeDecodeError):
        return ""


def built_in(name: str) -> str:
    try:
        from . import _build_keys       # syntyy vain julkaisun koonnissa (ei repossa)
    except ImportError:
        return ""
    return unmask(getattr(_build_keys, name, ""))


def trafikverket_key() -> str:
    """Trafikverketin avoimen rajapinnan avain: ohjelman oma (julkaisun koonti) tai kehitystä varten
    ympäristömuuttuja TRAFIKVERKET_API_KEY. Tyhjä = Ruotsin tiedotteet eivät ole käytettävissä."""
    import os
    return built_in("TRAFIKVERKET") or os.environ.get("TRAFIKVERKET_API_KEY", "").strip()


def wwff_key(cfg: dict | None = None) -> tuple[str, str]:
    """(avain, lähde): käyttäjän oma avain (salasanavarasto tai, jos sitä ei ole, asetukset) ohittaa ohjelman
    avaimen. Lähde "own" / "app" / ""."""
    cfg = cfg or {}
    own = (secret_store.get(WWFF_SECRET) if cfg.get("wwff_key_store") == "keyring" else cfg.get("wwff_key")) or ""
    own = str(own).strip()
    if own:
        return own, "own"
    app = built_in("WWFF")
    return (app, "app") if app else ("", "")
