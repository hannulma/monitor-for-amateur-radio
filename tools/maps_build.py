#!/usr/bin/env python3
"""Offline-karttojen koonti GitHub-julkaisuun (työnkulku .github/workflows/maps.yml).

Poimii Protomapsin päivittäisestä OpenStreetMap-pohjakartasta (build.protomaps.com, ODbL)
maakohtaiset tiedostot tasolle 14 asti ja koko maailman tasolle 6 asti, laskee SHA-256-
tarkistussummat ja kirjoittaa manifestin maps.json. Ohjelma (bmmonitor/offlinemap.py) lataa
tiedostot julkaisusta "maps".

Maan alue = Natural Earth -maaraja (bmmonitor/static/countries.json) laajennettuna merelle
(BUFFER_DEG), jotta rannikon ja saariston asemat näkyvät.

Liian suuret maat (yli GitHubin 2 GiB:n tiedostorajan) jaetaan osiin puolittamalla aluetta pidemmän
akselin suuntaan, kunnes jokainen osa mahtuu (koko mitataan pmtiles extract --dry-run -ajolla).
Osat nimetään US-1, US-2 …; ohjelma näyttää kunkin osan rajauksen kartalla.

Työnkulku ajaa maanosat rinnakkain (--continent EU …); kukin kirjoittaa osamanifestin maps-<maanosa>.json,
ja lopuksi --merge kokoaa julkaisun osamanifesteista maps.json-tiedoston.

Käyttö: maps_build.py --pmtiles go-pmtiles --out dist [--build 20261212] [--continent EU] [--regions FI SE …] [--world]
        maps_build.py --merge --upload maps
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILDS = "https://build-metadata.protomaps.dev/builds.json"
BASE = "https://build.protomaps.com/"
MAXZOOM = 14
WORLD_MAXZOOM = 6
BUFFER_DEG = 0.15            # n. 10–17 km merelle ja rajan yli
MAX_ASSET = 1_950_000_000    # GitHubin julkaisutiedoston raja on 2 GiB
SPLIT_AT = 1_800_000_000     # tätä suurempi maa jaetaan osiin
INCLUDE = {"FI": ["AX"], "DK": ["FO"]}     # Ahvenanmaa Suomen ja Färsaaret Tanskan tiedostoon
SKIP = {"AX", "FO"}
CONTINENTS = {
    "EU": "AD AL AT BA BE BG BY CH CY CZ DE DK EE ES FI FR GB GG GR HR HU IE IM IS IT JE LI LT LU LV MD ME MK MT NL NO PL PT RO RS RU SE SI SK SM TR UA VA XK",
    "AS": "AE AF AM AZ BD BH BN BT CN GE HK ID IL IN IO IQ IR JO JP KG KH KP KR KW KZ LA LB LK MM MN MY NP OM PH PK PS QA SA SG SY TH TJ TL TM TW UZ VN YE",
    "AF": "AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG EH ER ET GA GH GM GN GQ GW KE KM LR LS LY MA MG ML MR MU MW MZ NA NE NG RW SC SD SH SL SN SO SS ST SZ TD TG TN TZ UG ZA ZM ZW",
    "NA": "AG AI AW BB BL BM BS BZ CA CR CU CW DM DO GD GL GT HN HT JM KN KY LC MF MS MX NI PA PM PR SV SX TC TT US VC VG VI",
    "SA": "AR BO BR CL CO EC FK GY PE PY SR UY VE",
    "OC": "AS AU CK FJ FM GU KI MH MP NC NF NR NU NZ PF PG PW SB TO VU WF WS",
    "AN": "AQ GS HM TF",
}
CONTINENT = {c: k for k, v in CONTINENTS.items() for c in v.split()}
UA = {"User-Agent": "MonitorForAmateurRadio-maps (+https://github.com/hannulma/monitor-for-amateur-radio)"}


def latest_build(want: str | None) -> dict:
    with urllib.request.urlopen(urllib.request.Request(BUILDS, headers=UA), timeout=60) as r:
        builds = json.load(r)
    builds = [b for b in builds if str(b.get("key", "")).endswith(".pmtiles")]
    if want:
        builds = [b for b in builds if b["key"] == f"{want}.pmtiles"]
        if not builds:
            sys.exit(f"Protomaps-versiota {want} ei löydy")
    b = max(builds, key=lambda b: b["key"])
    return {"build": b["key"].removesuffix(".pmtiles"), "version": b.get("version", ""), "url": BASE + b["key"]}


def region_geom(code: str):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    data = json.loads((ROOT / "bmmonitor" / "static" / "countries.json").read_text("utf-8"))
    polys = []
    for c in data["countries"]:
        if c["c"] != code and c["c"] not in INCLUDE.get(code, []):
            continue
        for ring in c["r"]:
            pts = list(zip(ring[0::2], ring[1::2]))
            if len(pts) >= 3:
                polys.append(Polygon(pts).buffer(0))
    if not polys:
        sys.exit(f"Maata {code} ei löydy countries.jsonista")
    return unary_union(polys).buffer(BUFFER_DEG, quad_segs=4).simplify(0.02)


def write_geojson(geom, path: Path) -> list[float]:
    from shapely.geometry import mapping
    path.write_text(json.dumps(mapping(geom)), "utf-8")
    return [round(v, 3) for v in geom.bounds]


def region_geojson(code: str, path: Path) -> list[float]:
    return write_geojson(region_geom(code), path)


def all_codes() -> list[str]:
    data = json.loads((ROOT / "bmmonitor" / "static" / "countries.json").read_text("utf-8"))
    return sorted({c["c"] for c in data["countries"]} - SKIP)


def measure(tool: str, src: str, geom, tmp: Path, maxzoom: int) -> int:
    """Poiminnan koko tavuina (--dry-run, lataa vain hakemistot)."""
    import re as _re
    write_geojson(geom, tmp)
    r = subprocess.run([tool, "extract", src, str(tmp.with_suffix(".x.pmtiles")), f"--region={tmp}",
                        f"--maxzoom={maxzoom}", "--dry-run"], capture_output=True, text=True)
    m = _re.search(r"archive size of ([\d.]+) (B|kB|MB|GB)", r.stdout + r.stderr)
    if not m:
        sys.exit(f"Koon mittaus epäonnistui: {r.stderr[-400:]}")
    return int(float(m.group(1)) * {"B": 1, "kB": 1e3, "MB": 1e6, "GB": 1e9}[m.group(2)])


def split(tool: str, src: str, geom, tmp: Path, maxzoom: int, depth: int = 0) -> list:
    """Jaetaan pidemmän akselin suuntaan puoliksi, kunnes jokainen osa alittaa SPLIT_AT."""
    import math

    from shapely.geometry import box
    size = measure(tool, src, geom, tmp, maxzoom)
    if size <= SPLIT_AT or depth >= 6:
        return [(geom, size)]
    w, s, e, n = geom.bounds
    if (e - w) * math.cos(math.radians((s + n) / 2)) >= (n - s):
        mid = (w + e) / 2
        halves = [box(w - 1, s - 1, mid, n + 1), box(mid, s - 1, e + 1, n + 1)]
    else:
        mid = (s + n) / 2
        halves = [box(w - 1, s - 1, e + 1, mid), box(w - 1, mid, e + 1, n + 1)]
    out = []
    for h in halves:
        g = geom.intersection(h)
        if not g.is_empty:
            out += split(tool, src, g, tmp, maxzoom, depth + 1)
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def extract(tool: str, src: str, out: Path, *args: str) -> None:
    for attempt in range(3):
        r = subprocess.run([tool, "extract", src, str(out), *args, "--download-threads=4"])
        if r.returncode == 0 and out.exists():
            return
        time.sleep(30 * (attempt + 1))
    sys.exit(f"Poiminta epäonnistui: {out.name}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pmtiles", default="pmtiles")
    ap.add_argument("--out", default="dist-maps")
    ap.add_argument("--build")
    ap.add_argument("--continent", help="vain tämän maanosan maat (EU, AS, AF, NA, SA, OC, AN)")
    ap.add_argument("--regions", nargs="*", help="maat (oletus: kaikki tai --continent)")
    ap.add_argument("--world", action="store_true", help="tee myös koko maailman karkea kartta")
    ap.add_argument("--maxzoom", type=int, default=MAXZOOM)
    ap.add_argument("--upload", help="julkaisun tagi: jokainen tiedosto ladataan heti ja poistetaan levyltä")
    ap.add_argument("--merge", action="store_true", help="kokoa maps.json julkaisun osamanifesteista")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.merge:
        return merge(a, out)
    b = latest_build(a.build)
    print("Protomaps", b, flush=True)
    regions = [r.upper() for r in (a.regions or all_codes())]
    if a.continent:
        regions = [r for r in regions if CONTINENT.get(r) == a.continent]
    files = []

    def done(entry: dict, path: Path) -> None:
        size = path.stat().st_size
        if size > MAX_ASSET:
            sys.exit(f"{path.name} on liian suuri GitHubin julkaisuun ({size} t)")
        entry.update(file=path.name, size=size, sha256=sha256(path))
        files.append(entry)
        print(f"{path.name}: {size / 1e6:.0f} Mt", flush=True)
        if a.upload:
            subprocess.run(["gh", "release", "upload", a.upload, str(path), "--clobber"], check=True)
            path.unlink()

    if a.world:
        world = out / f"world-z{WORLD_MAXZOOM}.pmtiles"
        extract(a.pmtiles, b["url"], world, f"--maxzoom={WORLD_MAXZOOM}")
        done({"id": "world", "country": "", "continent": "", "maxzoom": WORLD_MAXZOOM, "bbox": [-180, -85, 180, 85]}, world)
    for code in regions:
        geom = region_geom(code)
        gj = out / f"{code}.geojson"
        parts = split(a.pmtiles, b["url"], geom, gj, a.maxzoom)
        for k, (g, est) in enumerate(parts, 1):
            pid = code if len(parts) == 1 else f"{code}-{k}"
            bbox = write_geojson(g, gj)
            path = out / f"{pid}-z{a.maxzoom}.pmtiles"
            extract(a.pmtiles, b["url"], path, f"--region={gj}", f"--maxzoom={a.maxzoom}")
            cont = CONTINENT.get(code, "")
            if code == "RU" and (bbox[0] + bbox[2]) / 2 > 60:
                cont = "AS"                    # Venäjän itäiset osat Aasian alle
            entry = {"id": pid, "country": code, "continent": cont, "maxzoom": a.maxzoom, "bbox": bbox}
            if len(parts) > 1:
                entry["part"] = {"n": k, "of": len(parts)}
            done(entry, path)
        gj.unlink(missing_ok=True)
        for x in out.glob("*.x.pmtiles"):
            x.unlink()
    manifest = {"format": 2, "source": "Protomaps basemap (OpenStreetMap, ODbL)", "build": b["build"],
                "basemap_version": b["version"], "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "files": files}
    name = f"maps-{a.continent}.json" if a.continent else "maps.json"
    (out / name).write_text(json.dumps(manifest, indent=1), "utf-8")
    if a.upload:
        subprocess.run(["gh", "release", "upload", a.upload, str(out / name), "--clobber"], check=True)
    print(json.dumps(manifest, indent=1))


def merge(a, out: Path) -> None:
    """maps.json = kaikki osamanifestit (maps-EU.json …) yhteen; uusin versio voittaa saman tunnisteen kohdalla."""
    if not a.upload:
        sys.exit("--merge vaatii --upload <tagi>")
    names = json.loads(subprocess.run(["gh", "release", "view", a.upload, "--json", "assets"], check=True,
                                      capture_output=True, text=True).stdout)["assets"]
    parts = sorted(x["name"] for x in names if re.fullmatch(r"maps-[A-Z]{2}\.json", x["name"]))
    if not parts:
        sys.exit("Osamanifesteja ei löytynyt")
    subprocess.run(["gh", "release", "download", a.upload, "-D", str(out), "--clobber",
                    *sum((["-p", n] for n in parts), [])], check=True)
    files, builds = {}, []
    for n in parts:
        m = json.loads((out / n).read_text("utf-8"))
        builds.append(m.get("build", ""))
        for f in m.get("files", []):
            files[f["id"]] = f
    ids = sorted(files, key=lambda i: (i != "world", i))
    manifest = {"format": 2, "source": "Protomaps basemap (OpenStreetMap, ODbL)", "build": max(builds),
                "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "files": [files[i] for i in ids]}
    (out / "maps.json").write_text(json.dumps(manifest, indent=1), "utf-8")
    subprocess.run(["gh", "release", "upload", a.upload, str(out / "maps.json"), "--clobber"], check=True)
    print(f"maps.json: {len(ids)} tiedostoa, versio {manifest['build']}")


if __name__ == "__main__":
    main()
