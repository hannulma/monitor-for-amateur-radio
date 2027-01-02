"""Automaattiset varmuuskopiot (0.59): asetukset ja yhteysloki kerran vuorokaudessa (Ohjelma → Varmuuskopiot).

Yksi kopio on zip-tiedosto ohjelman tietokansion alikansiossa backups:
- config.json    asetukset ilman avaimia ja salasanoja
- qso_log.sqlite yhteysloki
- log.adi        sama loki ADIF-muodossa, jonka muutkin lokiohjelmat lukevat
- info.json      versio, aika ja yhteyksien määrä
Kopio tehdään vain, kun jokin on muuttunut. Talteen jää seitsemän uusinta ja kuukausittain yksi puolen vuoden ajalta.

Käyttäjä voi lisäksi valita oman kansion (toinen levy, verkkolevy tai pilvikansio). Siihen menevässä ja selaimella ladattavassa
kopiossa asetukset ovat samassa muodossa kuin Tallenna asetukset tiedostoon -toiminnossa (settings.json): ilman tämän koneen omia
osia, kuten lähiverkon asetuksia ja GPS-porttia.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

from . import __version__, safefile, secret_store
from .i18n import tr

log = logging.getLogger("bmmonitor.backups")

DEFAULT_BACKUP = {"on": True, "dir": ""}
NAME = re.compile(r"monitor-\d{8}-\d{6}\.zip")
KEEP_NEW, KEEP_MONTHS = 7, 6
EVERY = 24 * 3600
FIRST = 300                      # s käynnistyksestä: ohjelma ehtii ensin alkuun
MAX_PART = 400 * 1024 * 1024     # purettavan osan yläraja
LOG_NAME = "qso_log.sqlite"


def normalize_backup(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_BACKUP, **{k: v for k, v in (old or {}).items() if k in DEFAULT_BACKUP}}
    if "on" in new:
        out["on"] = bool(new["on"])
    if "dir" in new:
        d = str(new["dir"] or "").strip().strip('"')
        if d and d != out["dir"]:
            p = Path(d).expanduser()
            if not p.is_absolute() or not p.is_dir():
                raise ValueError(tr("Kansiota ei löydy: {p}", p=d))
            try:
                with tempfile.TemporaryFile(dir=p):
                    pass
            except OSError:
                raise ValueError(tr("Kansioon ei voi kirjoittaa: {p}", p=d)) from None
            d = str(p)
        out["dir"] = d
    return out


# ---------------- zip-tiedostot ----------------
def files(folder: Path) -> list[Path]:
    """Kopiot uusimmasta alkaen (nimessä on aika)."""
    try:
        return sorted((p for p in Path(folder).iterdir() if NAME.fullmatch(p.name)), key=lambda p: p.name, reverse=True)
    except OSError:
        return []


def read_part(path: Path, part: str) -> bytes | None:
    try:
        with zipfile.ZipFile(path) as z:
            i = z.getinfo(part)
            return z.read(i) if i.file_size <= MAX_PART else None
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError, EOFError, ValueError, NotImplementedError):
        return None
    except Exception as e:  # noqa: BLE001 – rikkinäinen pakkaus (zlib.error) on sama asia kuin puuttuva osa
        log.debug("Varmuuskopio %s: %s", path, e)
        return None


def read_json(path: Path, *parts: str) -> dict | None:
    for p in parts:
        b = read_part(path, p)
        try:
            d = json.loads(b) if b else None
        except ValueError:
            d = None
        if isinstance(d, dict):
            return d
    return None


def configs(folder: Path):
    """Varmuuskopioiden asetukset uusimmasta alkaen (käynnistys, kun asetustiedosto on rikki)."""
    for p in files(folder):
        c = read_json(p, "config.json")
        if c:
            yield c


def pack(parts: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return out.getvalue()


def prune(folder: Path) -> int:
    """Seitsemän uusinta ja kuukausittain uusin puolen vuoden ajalta jäävät, muut poistetaan."""
    all_, n = files(folder), 0
    months: dict[str, Path] = {}
    for p in all_[KEEP_NEW:]:
        months.setdefault(p.name[8:14], p)
    keep = {*all_[:KEEP_NEW], *list(months.values())[:KEEP_MONTHS]}
    for p in all_:
        if p not in keep:
            try:
                p.unlink()
                n += 1
            except OSError:
                pass
    return n


# ---------------- loki ----------------
def log_error(path: Path) -> str:
    """Tyhjä = lokitietokanta on ehjä tai sitä ei vielä ole."""
    if not path.exists():
        return ""
    db = None
    try:
        db = sqlite3.connect(str(path))
        r = db.execute("PRAGMA quick_check(1)").fetchone()
        return "" if r and r[0] == "ok" else str(r and r[0])
    except sqlite3.OperationalError as e:
        return "" if "locked" in str(e) else str(e)      # toinen ohjelma lukee sitä juuri nyt: ei vika
    except sqlite3.DatabaseError as e:
        return str(e)
    finally:
        if db is not None:
            db.close()


def log_rows(path: Path) -> int | None:
    """Yhteyksien määrä tai None, jos tiedosto ei ole ehjä loki."""
    if log_error(path):
        return None
    db = sqlite3.connect(str(path))
    try:
        return db.execute("SELECT COUNT(*) FROM qsos").fetchone()[0]
    except sqlite3.DatabaseError:
        return None
    finally:
        db.close()


def _log_to(data: bytes, folder: Path) -> Path | None:
    """Kopion loki väliaikaiseen tiedostoon, jos se on ehjä."""
    fd, tmp = tempfile.mkstemp(suffix=".sqlite", dir=folder)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    if log_rows(Path(tmp)) is None:
        os.unlink(tmp)
        return None
    return Path(tmp)


def _db_aside(path: Path) -> Path | None:
    broken = safefile.set_aside(path)
    for ext in ("-wal", "-shm", "-journal"):           # vanhan tiedoston keskeneräiset muutokset eivät kuulu uuteen
        try:
            os.replace(str(path) + ext, str(broken or path) + ext)
        except OSError:
            pass
    return broken


def rescue_rx(path: Path) -> Path | None:
    """Rikkinäinen vastaanottohistoria syrjään; ohjelma aloittaa uuden. Levyä säästetään: vain uusin rikkinäinen jää talteen."""
    for p in path.parent.glob(f"{path.stem}.broken-*"):
        try:
            p.unlink()
        except OSError:
            pass
    return _db_aside(path)


def rescue_log(path: Path, folder: Path) -> dict | None:
    """Käynnistyksessä: rikkinäinen loki syrjään ja uusin ehjä varmuuskopio tilalle. None = loki oli kunnossa."""
    err, empty = log_error(path), path.exists() and path.stat().st_size == 0
    if not err and not (empty and files(folder)):
        return None
    log.error("Yhteysloki %s on rikki: %s", path, err or "tyhjä tiedosto")
    broken = _db_aside(path)
    for p in files(folder):
        tmp = _log_to(read_part(p, LOG_NAME) or b"", path.parent)
        if tmp:
            n = log_rows(tmp)
            os.replace(tmp, path)
            return {"from": p.name, "qsos": n, "broken": broken.name if broken else ""}
    return {"from": "", "qsos": 0, "broken": broken.name if broken else ""}


class Backups:
    def __init__(self, mon, data_dir: Path):
        self.mon = mon
        self.data_dir = Path(data_dir)
        self.dir = self.data_dir / "backups"
        self.state = {"checked": None, "error": "", "dir_error": "", "busy": False}
        self._last()
        self.lock = asyncio.Lock()
        self.wake = asyncio.Event()

    @property
    def cfg(self) -> dict:
        return self.mon.cfg["backup"]

    # ---------------- teko ----------------
    def _make(self, cfg: dict, own_dir: str, force: bool) -> Path | None:
        """Säikeessä. Palauttaa uuden kopion tai None, jos mikään ei ole muuttunut."""
        src = self.data_dir / LOG_NAME
        self.dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.data_dir) as td:
            tmp, rows = Path(td) / LOG_NAME, []
            if src.exists():
                a, b = sqlite3.connect(str(src), timeout=10), sqlite3.connect(str(tmp))
                try:
                    a.backup(b)                         # SQLiten oma kopiointi: ehjä, vaikka lokiin kirjoitetaan samalla
                    b.execute("VACUUM")
                    b.row_factory = sqlite3.Row
                    rows = [dict(r) for r in b.execute("SELECT * FROM qsos ORDER BY start")]
                finally:
                    a.close()
                    b.close()
            conf = json.dumps(secret_store.scrub(cfg), indent=2, ensure_ascii=False).encode("utf-8")
            fp = hashlib.sha256(conf + json.dumps(rows, sort_keys=True, default=str).encode("utf-8")).hexdigest()
            last = next(iter(files(self.dir)), None)
            out = None
            if force or last is None or (read_json(last, "info.json") or {}).get("fp") != fp:
                from .qso import adif_file
                info = {"kind": "full-backup", "format": 1, "version": __version__, "created": int(time.time()), "qsos": len(rows), "fp": fp}
                parts = {"info.json": json.dumps(info).encode(), "config.json": conf, "log.adi": adif_file(rows).encode("utf-8")}
                if tmp.exists():
                    parts[LOG_NAME] = tmp.read_bytes()
                out = self._free_name()
                safefile.write_bytes(out, pack(parts), 0o600)
                prune(self.dir)
        self._copy_out(own_dir)
        return out

    def _free_name(self) -> Path:
        t = time.time()
        while (p := self.dir / time.strftime("monitor-%Y%m%d-%H%M%S.zip", time.localtime(t))).exists():
            t += 1
        return p

    def _copy_out(self, own_dir: str):
        """Uusin kopio käyttäjän kansioon ilman avaimia. Kansio voi olla hetken poissa (irrotettu levy): yritetään seuraavalla kerralla."""
        self.state["dir_error"] = ""
        last = next(iter(files(self.dir)), None)
        if not own_dir or last is None:
            return
        try:
            to = Path(own_dir)
            if not to.is_dir():
                raise OSError(tr("Kansiota ei löydy: {p}", p=own_dir))
            if not (to / last.name).exists():
                safefile.write_bytes(to / last.name, self.public(last))
                prune(to)
        except (OSError, ValueError) as e:
            self.state["dir_error"] = str(e)
            log.warning("Varmuuskopio omaan kansioon: %s", e)

    def public(self, path: Path) -> bytes:
        """Kopio ilman tämän koneen omia asetuksia: muualle vietäväksi."""
        conf = read_json(path, "config.json")
        parts = {n: b for n in ("info.json", "log.adi", LOG_NAME) if (b := read_part(path, n)) is not None}
        s = self.mon.backup(conf) if conf else read_json(path, "settings.json")
        if s:
            parts["settings.json"] = json.dumps(s, indent=2, ensure_ascii=False).encode("utf-8")
        if not parts:
            raise ValueError(tr("Varmuuskopio on rikki."))
        return pack(parts)

    async def make(self, force: bool = False) -> Path | None:
        async with self.lock:
            self.state["busy"] = True
            try:
                self.mon.qso.db.commit()
                p = await asyncio.to_thread(self._make, json.loads(json.dumps(self.mon.cfg)), self.cfg.get("dir") or "", force)
                self.state.update(checked=time.time(), error="")
                self._last()
                return p
            except Exception as e:  # noqa: BLE001
                self.state["error"] = str(e) or e.__class__.__name__
                log.warning("Varmuuskopio epäonnistui: %s", e)
                raise
            finally:
                self.state["busy"] = False
                self.mon.dirty = True

    # ---------------- palautus ----------------
    def path(self, name: str) -> Path:
        p = self.dir / str(name or "")
        if not NAME.fullmatch(str(name or "")) or not p.is_file():
            raise ValueError(tr("Varmuuskopiota ei löydy."))
        return p

    async def restore_log(self, name: str) -> int:
        """Loki varmuuskopiosta nykyisen tilalle. Nykyisestä tehdään ensin oma kopio."""
        p = self.path(name)
        data = await asyncio.to_thread(read_part, p, LOG_NAME)          # ensin muistiin: uusi kopio voi siivota vanhimman pois
        await self.make(force=True)
        tmp = await asyncio.to_thread(_log_to, data or b"", self.data_dir)
        if tmp is None:
            raise ValueError(tr("Varmuuskopion loki on rikki."))
        try:
            return self.mon.qso.replace_with(tmp)
        finally:
            tmp.unlink(missing_ok=True)

    def settings(self, name: str) -> dict:
        """Kopion asetukset Palauta asetukset -toiminnon muodossa."""
        p = self.path(name)
        conf, info = read_json(p, "config.json"), read_json(p, "info.json") or {}
        if conf:
            return {"kind": "settings-backup", "format": 1, "version": info.get("version"), "created": info.get("created"), "config": conf}
        s = read_json(p, "settings.json")
        if not s:
            raise ValueError(tr("Varmuuskopiossa ei ole asetuksia."))
        return s

    def add_file(self, data: bytes) -> str:
        """Muualta tuotu kopio (esim. vanhalta koneelta) listalle. Sisältö tarkistetaan ennen tallennusta."""
        self.dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(suffix=".zip", dir=self.data_dir)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            t, info = Path(tmp), read_json(Path(tmp), "info.json") or {}
            db = read_part(t, LOG_NAME)
            chk = _log_to(db, self.data_dir) if db else None
            if chk:
                chk.unlink()
            if info.get("kind") != "full-backup" or (db and not chk) or not (chk or read_json(t, "settings.json", "config.json")):
                raise ValueError(tr("Tiedosto ei ole tämän ohjelman varmuuskopio."))
            to = self._free_name()
            shutil.move(tmp, to)
            self._last()
            return to.name
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    # ---------------- tila ----------------
    def _last(self):
        """Uusimman kopion aika muistiin: tila lähetetään selaimelle usein, eikä levyä lueta joka kerta."""
        p = next(iter(files(self.dir)), None)
        self.state["last"] = time.mktime(time.strptime(p.name[8:23], "%Y%m%d-%H%M%S")) if p else None

    def items(self) -> list[dict]:
        out = []
        for p in files(self.dir):
            i = read_json(p, "info.json")
            t = time.mktime(time.strptime(p.name[8:23], "%Y%m%d-%H%M%S"))
            out.append({"name": p.name, "t": (i or {}).get("created") or t, "qsos": (i or {}).get("qsos"), "version": (i or {}).get("version"),
                        "size": p.stat().st_size, "ok": i is not None})
        return out

    def snapshot(self) -> dict:
        return {**self.state, "on": bool(self.cfg.get("on"))}

    async def run(self):
        await asyncio.sleep(FIRST)
        while True:
            self.wake.clear()
            s = self.snapshot()
            if s["on"] and time.time() - max(s["checked"] or 0, s["last"] or 0) >= EVERY - 60:
                try:
                    await self.make()
                except Exception:  # noqa: BLE001 – virhe näkyy osion tilassa ja asennuksen tarkistuksessa
                    pass
            try:
                await asyncio.wait_for(self.wake.wait(), 3600)
            except asyncio.TimeoutError:
                pass
