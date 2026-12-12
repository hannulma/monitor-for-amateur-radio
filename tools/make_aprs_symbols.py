"""Kopioi APRS-symbolikuvat (hessu/aprs-symbols) ja kokoaa nimet kuudella kielellä.

Käyttö: python tools/make_aprs_symbols.py <aprs-symbols-kansio> <names.py>
Kuvat: 24 px symbolit @2x-tarkkuudella (48 px / symboli, 16 × 6 ruudukko, merkit 33–126).
"""
import json
import runpy
import shutil
import sys
from pathlib import Path

src, names_py = Path(sys.argv[1]), sys.argv[2]
out = Path(__file__).resolve().parent.parent / "bmmonitor" / "static" / "aprs-symbols"
out.mkdir(parents=True, exist_ok=True)
for t in (0, 1, 2):
    shutil.copy(src / "png" / f"aprs-symbols-24-{t}@2x.png", out / f"symbols-{t}.png")
shutil.copy(src / "COPYRIGHT.md", out / "COPYRIGHT.md")
N = runpy.run_path(names_py)["N"]
langs = ["en", "fi", "de", "es", "fr", "it", "sv", "nb", "da", "is"]
data = {"langs": langs, "names": {k: list(v) for k, v in sorted(N.items())}}
(out / "symbols.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
print(len(N), "symbolia →", out)
