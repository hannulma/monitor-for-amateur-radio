"""Lentokenttien nimet viestien tulkille: OurAirports (public domain) → bmmonitor/static/vendor/acars/airports.json.

Aja käsin: python3 tools/make_airports.py [airports.csv]. Mukaan otetaan reittiliikenteen kentät, suuret kentät ja Pohjolan ja Baltian
keskikokoiset kentät. Muoto: {"icao": {"EFHK": "Helsinki"}, "iata": {"HEL": "EFHK"}}."""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/davidmegginson/ourairports-data/main/airports.csv"
OUT = Path(__file__).resolve().parent.parent / "bmmonitor" / "static" / "vendor" / "acars" / "airports.json"
NEAR = {"FI", "SE", "NO", "DK", "IS", "EE", "LV", "LT", "AX", "FO"}
FIX = {"EFJY": "Jyväskylä", "EFET": "Enontekiö", "EFKS": "Kuusamo", "EFTU": "Turku"}


def place(row: dict) -> str:
    """Paikkakunta ilman lisämääreitä: 'Helsinki (Vantaa)' → 'Helsinki', 'Tampere / Pirkkala' → 'Tampere'."""
    return re.sub(r"\s*[(/].*$", "", (row["municipality"] or row["name"]).strip()).strip(" ,")


def main() -> None:
    raw = Path(sys.argv[1]).read_text("utf-8") if len(sys.argv) > 1 else urllib.request.urlopen(URL, timeout=60).read().decode("utf-8")
    icao: dict[str, str] = {}
    iata: dict[str, str] = {}
    for r in csv.DictReader(io.StringIO(raw)):
        if r["type"] not in ("large_airport", "medium_airport", "small_airport"):
            continue
        if not (r["scheduled_service"] == "yes" or r["type"] == "large_airport" or (r["type"] == "medium_airport" and r["iso_country"] in NEAR)):
            continue
        code = (r["icao_code"] or r["ident"]).strip().upper()
        if not re.fullmatch(r"[A-Z]{4}", code) or not place(r):
            continue
        icao[code] = FIX.get(code) or place(r)
        if re.fullmatch(r"[A-Z]{3}", r["iata_code"] or ""):
            iata.setdefault(r["iata_code"], code)
    OUT.write_text(json.dumps({"icao": dict(sorted(icao.items())), "iata": dict(sorted(iata.items()))}, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")
    print(len(icao), "ICAO,", len(iata), "IATA,", OUT.stat().st_size, "tavua")


if __name__ == "__main__":
    main()
