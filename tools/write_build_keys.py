"""Julkaisun koonti: kirjoittaa ohjelman palveluavaimet ympäristömuuttujista tiedostoon bmmonitor/_build_keys.py.

Ajetaan vain ohjelmapakettien (PyInstaller) koonnissa, ei pip-paketin. Avainta ei tulosteta. Puuttuva avain
(esim. fork tai salaisuutta ei ole asetettu) = tyhjä, jolloin ohjelma toimii ilman (APSPOT-reitti).
"""
import base64
import os
from pathlib import Path

_MASK = b"Monitor for Amateur Radio"     # sama kuin bmmonitor/keys.py (testi varmistaa)


def mask(value: str) -> str:
    raw = value.encode()
    return base64.b64encode(bytes(b ^ _MASK[i % len(_MASK)] for i, b in enumerate(raw))).decode()


KEYS = {"WWFF": "WWFF_API_KEY", "CLUBLOG": "CLUBLOG_API_KEY", "TRAFIKVERKET": "TRAFIKVERKET_API_KEY"}
out = Path(os.environ.get("BUILD_KEYS_OUT", "")) if os.environ.get("BUILD_KEYS_OUT") else Path(__file__).resolve().parent.parent / "bmmonitor" / "_build_keys.py"
lines = ['"""Julkaisun koonnissa luotu – ei repoon."""']
for name, env in KEYS.items():
    v = os.environ.get(env, "").strip()
    lines.append(f"{name} = {mask(v)!r}")
    print(f"{name}: {'asetettu' if v else 'ei asetettu'}")
out.write_text("\n".join(lines) + "\n", "utf-8")
