#!/usr/bin/env python3
"""Offline-karttojen koonti GitHub-julkaisuun (työnkulku .github/workflows/maps.yml).

Poimii Protomapsin päivittäisestä OpenStreetMap-pohjakartasta (build.protomaps.com, ODbL)
maakohtaiset tiedostot tasolle 14 asti ja koko maailman tasolle 6 asti, laskee SHA-256-
tarkistussummat ja kirjoittaa manifestin maps.json. Ohjelma (bmmonitor/offlinemap.py) lataa
tiedostot julkaisusta "maps".

Maan alue = Natural Earth -maaraja (bmmonitor/static/countries.json) laajennettuna merelle
(BUFFER_DEG), jotta rannikon ja saariston asemat näkyvät.

Käyttö: maps_build.py --pmtiles go-pmtiles --out dist [--build 20261212] [--regions FI SE …]
"""
from __future__ import annotations

import argparse
import hashlib
import json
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
DEFAULT_REGIONS = ["FI", "SE", "NO", "DK", "IS", "EE", "LV", "LT"]
INCLUDE = {"FI": ["AX"], "DK": ["FO"]}     # Ahvenanmaa Suomen ja Färsaaret Tanskan tiedostoon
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


def region_geojson(code: str, path: Path) -> list[float]:
    from shapely.geometry import Polygon, mapping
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
    geom = unary_union(polys).buffer(BUFFER_DEG, quad_segs=4).simplify(0.02)
    path.write_text(json.dumps(mapping(geom)), "utf-8")
    return [round(v, 3) for v in geom.bounds]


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
    ap.add_argument("--regions", nargs="*", default=DEFAULT_REGIONS)
    ap.add_argument("--maxzoom", type=int, default=MAXZOOM)
    ap.add_argument("--upload", help="julkaisun tagi: jokainen tiedosto ladataan heti ja poistetaan levyltä")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    b = latest_build(a.build)
    print("Protomaps", b, flush=True)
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

    world = out / f"world-z{WORLD_MAXZOOM}.pmtiles"
    extract(a.pmtiles, b["url"], world, f"--maxzoom={WORLD_MAXZOOM}")
    done({"id": "world", "maxzoom": WORLD_MAXZOOM, "bbox": [-180, -85, 180, 85]}, world)
    for code in a.regions:
        code = code.upper()
        gj = out / f"{code}.geojson"
        bbox = region_geojson(code, gj)
        path = out / f"{code}-z{a.maxzoom}.pmtiles"
        extract(a.pmtiles, b["url"], path, f"--region={gj}", f"--maxzoom={a.maxzoom}")
        gj.unlink()
        done({"id": code, "maxzoom": a.maxzoom, "bbox": bbox}, path)
    manifest = {"format": 1, "source": "Protomaps basemap (OpenStreetMap, ODbL)", "build": b["build"],
                "basemap_version": b["version"], "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "files": files}
    (out / "maps.json").write_text(json.dumps(manifest, indent=1), "utf-8")
    if a.upload:
        subprocess.run(["gh", "release", "upload", a.upload, str(out / "maps.json"), "--clobber"], check=True)
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
