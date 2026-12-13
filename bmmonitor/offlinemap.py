"""Offline-karttapohja APRS-kartalle (vektorikartta, PMTiles).

Kartat koostetaan Protomapsin OpenStreetMap-pohjakartasta (ODbL) maakohtaisiksi tiedostoiksi
tasolle 14 asti ja koko maailmaksi tasolle 6 asti (tools/maps_build.py, työnkulku maps.yml), ja ne
jaetaan projektin GitHub-julkaisusta "maps". Ohjelma lataa käyttäjän valitsemat maat
asetuskansion alikansioon maps/ (jatkuu katkoksen jälkeen, SHA-256 tarkistetaan) ja tarjoaa
ruudut selaimelle omasta palvelimestaan:

    /vtiles/world/{z}/{x}/{y}.mvt   koko maailma, tasot 0–6
    /vtiles/detail/{z}/{x}/{y}.mvt  ladatut maat, tasot 7–14 (selain suurentaa itse tätä tarkemmaksi)

Näin kartta toimii ilman verkkoa myös lähiverkon laitteilla. OpenStreetMapin omalta
tiilipalvelimelta ei koskaan ladata alueita etukäteen (käyttöehdot kieltävät sen).
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import logging
import os
import re
import shutil
import time
from collections import OrderedDict
from pathlib import Path

from . import __version__
from .i18n import tr

log = logging.getLogger("bmmonitor.offlinemap")

REPO = "hannulma/monitor-for-amateur-radio"
MAPS_URL = os.environ.get("BMM_MAPS_URL") or f"https://github.com/{REPO}/releases/download/maps/"
WORLD_MAXZOOM = 6
DETAIL_MINZOOM = WORLD_MAXZOOM + 1
ID_RE = re.compile(r"^(world|[A-Z]{2}(-\d{1,2})?)$")          # FI, US-3 (suuret maat osina)
FILE_RE = re.compile(r"^(world|[A-Z]{2}(-\d{1,2})?)-z\d{1,2}\.pmtiles$")
CONTINENTS = ("EU", "AS", "AF", "NA", "SA", "OC", "AN")
UA = {"User-Agent": f"MonitorForAmateurRadio/{__version__} (+https://github.com/{REPO})"}


class PMTiles:
    """PMTiles v3 -lukija (mmap), välimuistilla hakemistoille. Vain luku, säieturvallinen lukujen osalta."""

    def __init__(self, path: Path):
        import mmap

        from pmtiles.tile import Compression, deserialize_header
        self.path = path
        self._f = path.open("rb")
        self._m = mmap.mmap(self._f.fileno(), 0, access=mmap.ACCESS_READ)
        self.h = deserialize_header(self._m[0:127])
        self.gzip = self.h["tile_compression"] == Compression.GZIP
        self._dirs: OrderedDict = OrderedDict()

    def close(self):
        try:
            self._m.close()
            self._f.close()
        except Exception:  # noqa: BLE001
            pass

    def _dir(self, off: int, length: int):
        from pmtiles.tile import deserialize_directory
        key = (off, length)
        d = self._dirs.get(key)
        if d is None:
            raw = self._m[off:off + length]
            d = deserialize_directory(raw)          # purkaa itse gzip-pakatun hakemiston
            self._dirs[key] = d
            if len(self._dirs) > 256:
                self._dirs.popitem(last=False)
        else:
            self._dirs.move_to_end(key)
        return d

    def get(self, z: int, x: int, y: int) -> bytes | None:
        try:
            return self._get(z, x, y)
        except (ValueError, OSError):          # tiedosto suljettiin kesken (poisto tai päivitys)
            return None

    def _get(self, z: int, x: int, y: int) -> bytes | None:
        from pmtiles.tile import find_tile, zxy_to_tileid
        if not (self.h["min_zoom"] <= z <= self.h["max_zoom"]):
            return None
        tid = zxy_to_tileid(z, x, y)
        off, length = self.h["root_offset"], self.h["root_length"]
        for _ in range(4):
            e = find_tile(self._dir(off, length), tid)
            if e is None:
                return None
            if e.run_length == 0:
                off, length = self.h["leaf_directory_offset"] + e.offset, e.length
                continue
            start = self.h["tile_data_offset"] + e.offset
            return self._m[start:start + e.length]
        return None


def tile_bbox(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    import math
    n = 2 ** z
    lon0, lon1 = x / n * 360 - 180, (x + 1) / n * 360 - 180
    lat = lambda t: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * t / n))))  # noqa: E731
    return lon0, lat(y + 1), lon1, lat(y)


class OfflineMaps:
    def __init__(self, mon, folder: Path, demo: bool = False):
        self.mon = mon
        self.dir = folder
        self.demo = demo
        self.dir.mkdir(parents=True, exist_ok=True)
        self.readers: dict[str, PMTiles] = {}
        self.manifest: dict | None = None
        self.manifest_error: str | None = None
        self.manifest_time = 0.0
        self.job: dict | None = None             # käynnissä oleva lataus
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self.installed: dict[str, dict] = {}
        self._load_state()
        try:
            self.manifest = json.loads((self.dir / "maps.json").read_text("utf-8"))
        except Exception:  # noqa: BLE001
            self.manifest = None

    # ---------- tila ----------
    def _load_state(self):
        try:
            data = json.loads((self.dir / "installed.json").read_text("utf-8"))
        except Exception:  # noqa: BLE001
            data = {}
        self.installed = {}
        for k, v in (data or {}).items():
            if ID_RE.match(k) and isinstance(v, dict) and FILE_RE.match(str(v.get("file", ""))) \
                    and (self.dir / v["file"]).exists():
                self.installed[k] = v
        self._open_readers()

    def _save_state(self):
        tmp = self.dir / "installed.json.tmp"
        tmp.write_text(json.dumps(self.installed, indent=1), "utf-8")
        tmp.replace(self.dir / "installed.json")

    def _open_readers(self):
        for r in self.readers.values():
            r.close()
        self.readers = {}
        for k, v in self.installed.items():
            try:
                self.readers[k] = PMTiles(self.dir / v["file"])
            except Exception as e:  # noqa: BLE001
                log.warning("Offline-kartta %s ei aukea: %s", v.get("file"), e)

    @property
    def mode(self) -> str:
        return "offline" if self.mon.cfg.get("map_base") == "offline" else "online"

    def ready(self) -> bool:
        return "world" in self.readers

    def snapshot(self, full: bool = True) -> dict:
        """full=False: tiivis tila pääsnapshotiin (ilman koko luetteloa, joka haetaan erikseen /api/maps)."""
        avail = []
        man = self.manifest or {}
        for f in man.get("files") or []:
            fid = f.get("id")
            if not isinstance(fid, str) or not ID_RE.match(fid):
                continue
            inst = self.installed.get(fid)
            upd = bool(inst and inst.get("sha256") != f.get("sha256"))
            if not full:
                if upd:
                    avail.append({"id": fid, "update": True})
                continue
            part = f.get("part") if isinstance(f.get("part"), dict) else None
            avail.append({"id": fid, "size": int(f.get("size") or 0), "maxzoom": f.get("maxzoom"),
                          "bbox": f.get("bbox"), "installed": bool(inst), "update": upd,
                          "country": str(f.get("country") or ("" if fid == "world" else fid[:2]))[:2],
                          "continent": f.get("continent") if f.get("continent") in CONTINENTS else "",
                          "part": {"n": int(part.get("n") or 0), "of": int(part.get("of") or 0)} if part else None})
        return {
            "mode": self.mode, "ready": self.ready(),
            "installed": [{"id": k, "size": v.get("size", 0), "build": v.get("build", ""), "maxzoom": v.get("maxzoom"),
                           "bbox": v.get("bbox")}
                          for k, v in sorted(self.installed.items(), key=lambda kv: (kv[0] != "world", kv[0]))],
            "available": avail, "build": man.get("build", ""), "checked": self.manifest_time,
            "error": self.manifest_error, "job": dict(self.job) if self.job else None,
            "free": self._free(),
        }

    def _free(self) -> int | None:
        try:
            return shutil.disk_usage(self.dir).free
        except Exception:  # noqa: BLE001
            return None

    # ---------- luettelo ----------
    async def refresh(self) -> dict:
        from .messaging import http_session, read_body
        try:
            async with http_session(30) as s, s.get(MAPS_URL + "maps.json", headers=UA) as r:
                if r.status != 200:
                    raise RuntimeError(tr("Palvelin vastasi HTTP {s}", s=r.status))
                data = json.loads(await read_body(r, 1_000_000))
            if not isinstance(data, dict) or not isinstance(data.get("files"), list):
                raise RuntimeError(tr("Karttaluettelo ei kelpaa"))
            self.manifest = data
            self.manifest_error = None
            (self.dir / "maps.json").write_text(json.dumps(data), "utf-8")
        except Exception as e:  # noqa: BLE001
            self.manifest_error = str(e) or e.__class__.__name__
            log.info("Offline-karttojen luettelo: %s", self.manifest_error)
        self.manifest_time = time.time()
        self.mon.touch()
        return self.snapshot()

    def _entry(self, fid: str) -> dict | None:
        for f in (self.manifest or {}).get("files") or []:
            if f.get("id") == fid and FILE_RE.match(str(f.get("file", ""))) \
                    and re.fullmatch(r"[0-9a-f]{64}", str(f.get("sha256", ""))):
                return f
        return None

    # ---------- lataus ----------
    def start(self, ids: list[str]) -> None:
        ids = [i for i in dict.fromkeys(ids) if isinstance(i, str) and ID_RE.match(i)]
        if not self.manifest:
            raise ValueError(tr("Hae ensin karttaluettelo"))
        if self.job and not self.job.get("finished"):
            raise ValueError(tr("Lataus on jo käynnissä"))
        if "world" not in self.installed and "world" not in ids:
            ids.insert(0, "world")              # maailmankartta tarvitaan aina pohjaksi
        todo = [self._entry(i) for i in ids]
        if not ids or any(e is None for e in todo):
            raise ValueError(tr("Tuntematon kartta"))
        need = sum(int(e["size"]) for e in todo)
        free = self._free()
        if free is not None and free < need + 200_000_000:
            raise ValueError(tr("Levytilaa ei ole tarpeeksi: tarvitaan {n}", n=f"{(need + 200e6) / 1e9:.1f} GB"))
        self.job = {"ids": [e["id"] for e in todo], "current": None, "done": 0, "total": need, "error": None,
                    "finished": False, "started": time.time()}
        self._task = asyncio.create_task(self._run(todo))
        self.mon.touch()

    def cancel(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()

    async def _run(self, todo: list[dict]):
        base_done = 0
        try:
            for e in todo:
                self.job["current"] = e["id"]
                try:
                    await self._download(e, base_done)
                except _Changed:
                    # Tiedosto vaihtui palvelimella (karttojen päivitys) → uusi luettelo ja uusi yritys kerran.
                    await self.refresh()
                    ne = self._entry(e["id"])
                    if not ne or ne["sha256"] == e["sha256"]:
                        raise RuntimeError(tr("Karttoja päivitetään parhaillaan palvelimella – yritä myöhemmin "
                                              "uudelleen: {f}", f=e["file"])) from None
                    self.job["total"] += int(ne["size"]) - int(e["size"])
                    e = ne
                    await self._download(e, base_done)
                base_done += int(e["size"])
                self.job["done"] = base_done
            log.info("Offline-kartat ladattu: %s", ", ".join(self.job["ids"]))
        except asyncio.CancelledError:
            self.job["error"] = tr("Lataus keskeytettiin")
        except Exception as e:  # noqa: BLE001
            self.job["error"] = str(e) or e.__class__.__name__
            log.warning("Offline-kartan lataus: %s", self.job["error"])
        finally:
            self.job["finished"] = True
            self.job["current"] = None
            self.mon.touch()

    async def _download(self, e: dict, base_done: int):
        from .messaging import http_session
        name, size, want = e["file"], int(e["size"]), e["sha256"]
        part = self.dir / (name + ".part")
        if part.exists() and part.stat().st_size > size:
            part.unlink()
        for attempt in range(5):
            have = part.stat().st_size if part.exists() else 0
            if have >= size:
                break
            hdr = dict(UA)
            if have:
                hdr["Range"] = f"bytes={have}-"
            try:
                async with http_session(None) as s, s.get(MAPS_URL + name, headers=hdr,
                                                         timeout=_timeout()) as r:
                    if r.status == 200 and have:
                        have = 0                  # palvelin ei tue jatkamista → alusta
                    elif r.status not in (200, 206):
                        raise RuntimeError(tr("Palvelin vastasi HTTP {s}", s=r.status))
                    with part.open("r+b" if have else "wb") as f:
                        f.seek(have)
                        f.truncate()
                        last = 0.0
                        async for chunk in r.content.iter_chunked(1 << 18):
                            f.write(chunk)
                            have += len(chunk)
                            if have > size:
                                f.close()
                                part.unlink(missing_ok=True)
                                raise _Changed
                            self.job["done"] = base_done + have
                            if time.time() - last > 0.5:
                                last = time.time()
                                self.mon.touch()
            except (asyncio.CancelledError, RuntimeError, _Changed):
                raise
            except Exception as ex:  # noqa: BLE001
                log.info("Offline-kartta %s: %s – yritetään uudelleen", name, ex)
                await asyncio.sleep(min(30, 3 * (attempt + 1)))
        if not part.exists() or part.stat().st_size != size:
            raise RuntimeError(tr("Lataus ei valmistunut: {f}", f=name))
        got = await asyncio.to_thread(_sha256, part)
        if got != want:
            part.unlink(missing_ok=True)
            raise _Changed
        async with self._lock:
            old = self.installed.get(e["id"])
            r = self.readers.pop(e["id"], None)
            if r:
                r.close()
            final = self.dir / name
            await asyncio.to_thread(os.replace, part, final)
            if old and old.get("file") != name:
                (self.dir / old["file"]).unlink(missing_ok=True)
            self.installed[e["id"]] = {"file": name, "size": size, "sha256": want, "maxzoom": e.get("maxzoom"),
                                       "country": e.get("country", ""), "part": e.get("part"),
                                       "bbox": e.get("bbox"), "build": (self.manifest or {}).get("build", ""),
                                       "time": time.time()}
            self._save_state()
            self._open_readers()

    def delete(self, fid: str) -> None:
        if not ID_RE.match(fid or "") or fid not in self.installed:
            raise ValueError(tr("Tuntematon kartta"))
        if self.job and not self.job.get("finished"):
            raise ValueError(tr("Lataus on jo käynnissä"))
        if fid == "world" and len(self.installed) > 1:
            raise ValueError(tr("Maailmankartta poistetaan viimeisenä"))
        r = self.readers.pop(fid, None)
        if r:
            r.close()
        v = self.installed.pop(fid)
        (self.dir / v["file"]).unlink(missing_ok=True)
        self._save_state()
        self.mon.touch()

    # ---------- ruudut ----------
    def tile(self, layer: str, z: int, x: int, y: int) -> tuple[bytes | None, bool]:
        """(data, gzip) tai (None, False) = tyhjä ruutu."""
        if layer == "world":
            r = self.readers.get("world")
            if r and z <= WORLD_MAXZOOM:
                return r.get(z, x, y), r.gzip
            return None, False
        if z < DETAIL_MINZOOM:
            return None, False
        w, s, e, n = tile_bbox(z, x, y)
        for k, r in self.readers.items():
            if k == "world":
                continue
            bb = self.installed.get(k, {}).get("bbox")
            if bb and (e < bb[0] or w > bb[2] or n < bb[1] or s > bb[3]):
                continue
            d = r.get(z, x, y)
            if d:
                return d, r.gzip
        return None, False


def _timeout():
    import aiohttp
    return aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=60)


class _Changed(Exception):
    """Ladattu tiedosto ei vastaa luetteloa (koko tai SHA-256): .part on poistettu."""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def empty_tile() -> bytes:
    return gzip.compress(b"")
