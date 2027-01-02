"""Lentoyhtiöiden nimet viestiluetteloon: Virtual Radar Serverin standing-data (CC0 1.0) → bmmonitor/static/vendor/acars/airlines.json.

Aja käsin: python3 tools/make_airlines.py [airlines.csv]. Muoto: {"iata": {"AY": "Finnair"}, "icao": {"FIN": "Finnair"}}. Kaksikirjaiminen tunnus voi olla usealla
yhtiöllä: silloin käytetään luetteloa PICK tai nimeä, joka on muiden nimien alku (Lufthansa, Lufthansa Cargo). Muuten tunnus jää pois, ettei nimi ole väärä."""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

URL = "https://raw.githubusercontent.com/vradarserver/standing-data/main/airlines/schema-01/airlines.csv"
OUT = Path(__file__).resolve().parent.parent / "bmmonitor" / "static" / "vendor" / "acars" / "airlines.json"
# usean yhtiön tunnukset: nykyinen reittiliikenteen yhtiö (ICAO-tunnus)
PICK = {"CA": "CCA", "MU": "CES", "CZ": "CSN", "U2": "EZY", "JL": "JAL", "NO": "NOS", "DP": "PBD", "4Y": "OCN", "BF": "FBU", "5F": "FIA", "2L": "OAW", "VL": "LHX", "H4": "HYS", "NT": "IBB", "N7": "FCM", "JO": "JTF", "JP": "JTD", "VF": "TKJ", "GI": "LHA"}
NAME = {"BTI": "airBaltic", "JTF": "Jettime", "TAP": "TAP Air Portugal", "TVF": "Transavia France", "FDB": "flydubai", "FCM": "Nordic Regional Airlines (Norra)"}
IATA = {"JTD": "JP"}          # puuttuu lähteestä: IATA on antanut lakkautetun Adria Airwaysin tunnuksen Jettimelle


def main() -> None:
    raw = Path(sys.argv[1]).read_text("utf-8-sig") if len(sys.argv) > 1 else urllib.request.urlopen(URL, timeout=60).read().decode("utf-8-sig")
    by: dict[str, list[tuple[str, str]]] = defaultdict(list)
    icao: dict[str, str] = {}
    for r in csv.DictReader(io.StringIO(raw)):
        code, short = (r["ICAO"] or "").strip().upper(), (r["IATA"] or "").strip().upper()
        short = IATA.get(code, short)
        name = NAME.get(code) or re.sub(r"\s+", " ", r["Name"] or "").strip()
        if not name or not re.fullmatch(r"[A-Z0-9]{2}", short):
            continue
        by[short].append((code, name))
        if re.fullmatch(r"[A-Z]{3}", code):
            icao[code] = name
    iata, skipped = {}, 0
    for short, rows in by.items():
        names = sorted({n for _, n in rows}, key=len)
        pick = next((n for c, n in rows if c == PICK.get(short)), None) or (names[0] if all(n == names[0] or n.startswith(names[0] + " ") for n in names) else None)
        if pick:
            iata[short] = pick
        else:
            skipped += 1
    OUT.write_text(json.dumps({"iata": dict(sorted(iata.items())), "icao": dict(sorted(icao.items()))}, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")
    print(len(iata), "IATA (", skipped, "epäselvää pois ),", len(icao), "ICAO,", OUT.stat().st_size, "tavua")


if __name__ == "__main__":
    main()
