"""Tekee bmmonitor/static/aprs-devices.json:n APRS-laitteiden tunnistusluettelosta (aprsorg/aprs-deviceid, CC BY-SA 2.0).

Käyttö: python tools/make_aprs_devices.py [tocalls.yaml]
Ilman tiedostoa haetaan uusin luettelo GitHubista. Mukaan otetaan vain tunniste, valmistaja, malli ja laiteluokka, ei yhteystietoja.
Tarvitsee PyYAMLin (pip install pyyaml); ohjelma itse lukee vain valmiin JSON-tiedoston.
"""
import datetime
import json
import sys
import urllib.request
from pathlib import Path

import yaml

URL = "https://raw.githubusercontent.com/aprsorg/aprs-deviceid/main/tocalls.yaml"
OUT = Path(__file__).resolve().parent.parent / "bmmonitor" / "static" / "aprs-devices.json"


def dev(d):
    return [str(d.get("vendor") or "").strip(), str(d.get("model") or "").strip(), str(d.get("class") or "").strip()]


def main():
    raw = Path(sys.argv[1]).read_text("utf-8") if len(sys.argv) > 1 else urllib.request.urlopen(URL, timeout=30).read().decode("utf-8")
    d = yaml.safe_load(raw)
    out = {"source": "https://github.com/aprsorg/aprs-deviceid", "license": "CC BY-SA 2.0, http://creativecommons.org/licenses/by-sa/2.0/",
           "by": "Hessu, OH7LZB, and the aprs-deviceid contributors", "date": datetime.date.today().isoformat(),
           "mice": {x["suffix"]: dev(x) for x in d["mice"]},
           "legacy": [[x["prefix"], x.get("suffix") or "", *dev(x)] for x in d["micelegacy"]],
           "tocalls": {x["tocall"]: dev(x) for x in d["tocalls"]}}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")).replace('],"', '],\n"') + "\n", "utf-8", newline="\n")
    print(OUT, len(out["tocalls"]), "tocallia,", len(out["mice"]) + len(out["legacy"]), "Mic-E-tunnistetta")


if __name__ == "__main__":
    main()
