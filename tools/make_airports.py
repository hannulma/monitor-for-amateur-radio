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
# Lähteessä on kunta, jossa kenttä sijaitsee. Näistä kaikki käyttävät toista nimeä (Ferno = Milanon Malpensa).
FIX |= dict(x.split("=") for x in """EBBR=Brussels|EBOS=Ostend|EDDF=Frankfurt|EDDG=Münster|EDDK=Cologne|EDDP=Leipzig|EDFH=Frankfurt-Hahn|EDLP=Paderborn|EDSB=Karlsruhe|EDVK=Kassel|EGGW=London Luton|EGSS=London Stansted|EGNX=East Midlands|EGNS=Isle of Man
EGPH=Edinburgh|EGPK=Glasgow Prestwick|EIKN=Knock|ENEV=Harstad-Narvik|EPKK=Kraków|EPMO=Warsaw Modlin|ESKN=Stockholm Skavsta|ESKS=Sälen|GCFV=Fuerteventura|GCLP=Gran Canaria|GCRR=Lanzarote|LATI=Tirana|LCEN=Ercan|LDZA=Zagreb|LEAS=Asturias
LEMH=Menorca|LEMI=Murcia|LFLL=Lyon|LFML=Marseille|LFQQ=Lille|LFSB=Basel|LGAV=Athens|LGKF=Kefalonia|LGKO=Kos|LGKR=Corfu|LGSA=Chania|LGSR=Santorini|LIMC=Milan Malpensa|LIME=Milan Bergamo|LIML=Milan Linate|LIMF=Turin|LIMJ=Genoa|LIPQ=Trieste
LIPX=Verona|LIPZ=Venice|LIRN=Naples|LIRQ=Florence|LJLJ=Ljubljana|LKMT=Ostrava|LMML=Malta|LOWG=Graz|LOWK=Klagenfurt|LQBK=Banja Luka|LQTZ=Tuzla|LRCL=Cluj|LROP=Bucharest|LTBJ=Izmir|LTDB=Çukurova|LTFD=Balıkesir|LTFJ=Istanbul Sabiha Gökçen|LWSK=Skopje
DTTJ=Djerba|GMFO=Oujda|GMMD=Beni Mellal|HTKJ=Kilimanjaro|FIMP=Mauritius|FMEE=Réunion|OEDF=Dammam|OPIS=Islamabad|ORER=Erbil|UGKO=Kutaisi|UHWW=Vladivostok|UUDL=Yaroslavl|RJGG=Nagoya|RJSS=Sendai|RPLC=Clark|VMMC=Macau|VOGA=Goa Mopa|VOGO=Goa Dabolim
VTSM=Koh Samui|WADD=Denpasar|WIMM=Medan|WMKK=Kuala Lumpur|WMSA=Kuala Lumpur Subang|ZLXN=Xining|ZPJH=Xishuangbanna|ZULS=Lhasa|SOCA=Cayenne|SUMU=Montevideo|TAPA=Antigua|TLPL=Saint Lucia
EBLG=Liège|EDAH=Heringsdorf|EGNJ=Humberside|EGNV=Teesside|EKRN=Bornholm|EPSY=Olsztyn|EPZG=Zielona Góra|GCLA=La Palma|LDSB=Brač|LECO=A Coruña|LELN=León|LESO=San Sebastián|LEVT=Vitoria|LFJL=Metz-Nancy|LHSM=Hévíz-Balaton|LIMZ=Cuneo|LIPO=Brescia|LIPY=Ancona|LPPS=Porto Santo|LRBM=Baia Mare|LRTM=Târgu Mureș|LSZA=Lugano|UWLW=Ulyanovsk""".replace("\n", "|").split("|"))


def place(row: dict) -> str:
    """Paikkakunta ilman lisämääreitä: 'Helsinki (Vantaa)' → 'Helsinki', 'Tampere / Pirkkala' → 'Tampere', 'Nice, Alpes-Maritimes' → 'Nice'."""
    return re.sub(r"\s*[(/,].*$", "", (row["municipality"] or row["name"]).strip()).strip(" ,")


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
