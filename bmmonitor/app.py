"""Monitor for Amateur Radio (sisäinen nimi Monitor for BrandMeister) – BrandMeister-, APRS-, loki- ja palveluseuranta.

Kuuntelee Brandmeisterin julkista Last Heard -virtaa (socket.io,
https://api.brandmeister.network/lh/socket.io) ja näyttää valittujen
puheryhmien tiedot paikallisessa selainkäyttöliittymässä.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import fnmatch
import hashlib
import json
import logging
import os
import random
import re
import secrets
import socket
import sqlite3
import ssl
import sys
import time
import webbrowser
from collections import deque
from pathlib import Path

import aiohttp
import socketio
from aiohttp import web

from .i18n import LANGS, get_lang, set_lang, set_units, tr
from .updater import Updater
from .checkin import CheckIn
from .sheetsync import SheetError
from . import APP_ID, APP_NAME, __date__, __version__, desktop, feedback, secret_store
from .nets import DEFAULT_NETS, NetCalendar, normalize_nets
from .rptmap import RepeaterMap
from .qso import CALL_RE, DEFAULT_LOG, SECRETS as QSO_SECRETS, QsoLog, adif_file, csv_file, normalize_log
from .acars import DEFAULT_ACARS, AcarsFeed, normalize_acars
from .hfrx import Listener
from .sdr import AIR_USES, APRS_USES, DEFAULT_SDR, MSG_USES, SdrHub, normalize_sdr
from .adsb import DEFAULT_ADSB, NET_URL, AdsbFeed, normalize_adsb
from .ais import DEFAULT_AIS, AisFeed, normalize_ais
from .gps import DEFAULT_GPS, Gps, normalize_gps
from .wsjtx import DEFAULT_WSJTX, WsjtxFeed, normalize_wsjtx
from . import rigctl
from .winlink import DEFAULT_WINLINK, PatError, Winlink, find_pat, normalize_winlink, normalize_radio
from .activations import DEFAULT_ACT, Activations, in_jota, normalize_act
from .hfspots import CLASSES as HF_CLASSES, DEFAULT_HF, HF_LIST, MINUTES as HF_MINUTES, HfSpots, normalize_hf
from .propagation import DEFAULT_PROP, WINDOWS as PROP_WINDOWS, PropFeed, normalize_prop
from .tropo import TropoFeed
from . import lan as lanmod
from .lan import DEFAULT_LAN, LanAccess, normalize_lan
from .aprsrx import DEFAULT_APRSRX, DEFAULT_TILES, DEFAULT_TILES_ATTR, IS_CALL_RE, AprsRx, normalize_aprsrx
from .webpush import PushHub, device_name
from .messaging import (ssl_context as client_ssl_context, DEFAULT_MESSAGING, MessagingHub, friendly_error, http_session, normalize_messaging, split_message,
                        validate_passcode, ws_options)
from .bmapi import BMApi, BMApiError
from . import safefile
from .backups import DEFAULT_BACKUP, LOG_NAME, Backups, configs, normalize_backup, rescue_log, rescue_rx
from .quiet import DEFAULT_QUIET, QuietHours, normalize_quiet
from .tripwatch import DEFAULT_TRIP, TripWatch, normalize_trip
from .services import (DEFAULT_SERVICES, MA_COUNTRIES, MA_FEED, ServiceHub, apply_sources, distance_km, fetch_text, ma_areas,
                       normalize_services, parse_meteoalarm)
from .features import (CALL_OR_ID, DEFAULT_DEVICES, DEFAULT_WATCH, Commands, DeviceMonitor, Heard, Stats,
                       Watcher, bm_user_history)

BM_URL = "https://api.brandmeister.network"
LH_PATH = "/lh"
HISTORY_ROWS = 500   # BM palauttaa enintään n. 500 viimeisintä tapahtumaa
TG_NAMES_URL = "https://api.brandmeister.network/v2/talkgroup"

STATIC_DIR = Path(__file__).resolve().parent / "static"
# Windowsissa mimetypes lukee tyypit rekisteristä, jossa .js voi olla esim. text/plain → varmistetaan oikeat tyypit
import mimetypes  # noqa: E402
for _ext, _type in ((".js", "text/javascript"), (".css", "text/css"), (".svg", "image/svg+xml"), (".png", "image/png"),
                     (".webmanifest", "application/manifest+json")):
    mimetypes.add_type(_type, _ext)
MAX_CALLS = 500
MAX_DATA = 500
STALE_ACTIVE_SEC = 300          # aktiivinen sessio ilman Stopia -> unohdetaan
RAW_LOG_MAX_BYTES = 5_000_000

TRAIL_CHOICES = (5, 15, 30, 60, 180, 360)      # karttajälkien pituudet (min)
log = logging.getLogger("bmmonitor")


# Sivun pyyntöjen raskas työ omissa säikeissään ja aikakatkaisulla: jumiutunut laskenta tai ikkunakutsu
# ei saa pitää selaimen (rajallisia) yhteyksiä paikalliseen palvelimeen varattuina.
from concurrent.futures import ThreadPoolExecutor as _TPE
_PAGE_POOL = _TPE(max_workers=6, thread_name_prefix="bmm-page")


async def in_thread(fn, *args, timeout: float = 30):
    fut = asyncio.get_running_loop().run_in_executor(_PAGE_POOL, fn, *args)
    try:
        return await asyncio.wait_for(asyncio.shield(fut), timeout)
    except asyncio.TimeoutError:
        log.warning("Pyyntö %s kesti yli %d s – keskeytetään", getattr(fn, "__qualname__", fn), timeout)
        raise web.HTTPGatewayTimeout(text=tr("Toiminto kesti liian kauan – yritä uudelleen"))

DEFAULT_CONFIG = {
    "talkgroups": ["244*", "91"],
    "data_filter": "all",       # "all" = koko verkon dataliikenne, "matched" = vain seuratut TG:t
    "min_duration": 0,          # sekuntia; lyhyemmät avaukset ohitetaan
    "port": 8765,
    "log_csv": True,
    "calls_limit": 10,          # Viimeisimmät puhelut -listan pituus (10/25/50/100)
    "bm_api_key": "",           # BM SelfCare API-avain (vain laitteen hallintaan)
    "language": "",             # "fi" / "en" / "de" / "es" / "fr" / "it" / "sv" / "nb"; tyhjä = valitaan selaimen kielen mukaan
    "units": "metric",          # "metric" (km) / "imperial" (mailit); asetukset tallennetaan aina kilometreinä
    "car": {"replies": [], "speak_msgs": True, "speak_talkers": False,     # autonäkymä (/car): pikavastaukset, puhe
            "planes": False, "ships": False, "traffic": True,              # tasot autonäkymän kartalla
            "cq": False,                # näytä myös kaikille osoitetut APRS-viestit (CQ, QST, ALL)
            "repeaters": False,         # lähimmät toistimet (SRAL) autonäkymässä
            "size": "m",                # tekstien ja osioiden koko: xs erittäin pieni, s pieni, m normaali, l suuri
            "aprs_is": False,           # APRS-IS-asemat auton ympäriltä (APRS-IS-suodatin auton sijainnin mukaan)
            "trains": False, "roadwx": False, "cams": False,    # junat, ajokeli ja kelikamerat (Digitraffic, Suomi)
            "hotspot": True},           # openSPOT-hotspotin tila autonäkymässä (jos laitteita on lisätty)
    "update_check": True,       # tarkista uudet versiot GitHubista kerran päivässä
    # "update_beta": asennetaanko myös testiversiot; puuttuessa päätetään käynnistyksessä (beta-asennus → True)
    "theme": "dark",            # "dark" / "light" / "auto" (käyttöjärjestelmän mukaan)
    "ui": "window",             # "window" = oma ikkuna (Windows/macOS), "browser" = oletusselain
    "onboarded": False,         # ohjattu käyttöönotto käyty läpi tai ohitettu (vanhat asennukset: True)
    "hidden_tabs": [],          # piilotetut välilehdet (data-tab); Ohjelma-välilehteä ei voi piilottaa
    "use_profiles": [],         # ohjatun käyttöönoton käyttötavat (USE_PROFILES)
    "map_tiles": DEFAULT_TILES,           # karttatiilten osoite (haetaan paikallisen palvelimen kautta)
    "map_tiles_attr": DEFAULT_TILES_ATTR,
    "map_base": "online",       # APRS-kartan pohja: "online" (karttatiilet verkosta) / "offline" (ladatut vektorikartat)
}
CALLS_LIMITS = (10, 25, 50, 100)      # 0.17: 150 poistettu (tallennettu 150 → 100)
# välilehdet, jotka käyttäjä voi piilottaa (Ohjelma = "asetukset" on aina näkyvissä)
USE_PROFILES = ("dmr", "aprs", "aprsrf", "car", "log", "watch", "winlink")
HIDEABLE_TABS = ("seuranta", "tilastot", "checkin", "aprs", "viestit", "winlink", "hf", "lokit", "palvelut",
                 "satelliitit", "valvonta", "radiosaa", "aktivoinnit", "tyokalut")
GONE_TABS = ("kaverit", "laitteet")       # 0.29 ja 0.51: osiot siirtyivät muille välilehdille (vanhat asetukset ja varmuuskopiot)


def nearest_calls_limit(n) -> int:
    """Vanhat arvot lähimpään sallittuun: 15 -> 10, 20 -> 25, 150 -> 100."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return CALLS_LIMITS[0]
    return min(CALLS_LIMITS, key=lambda v: (abs(v - n), v))


# --------------------------------------------------------------------------
# Apufunktiot
# --------------------------------------------------------------------------
def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    d = base / "BMMonitor"
    d.mkdir(parents=True, exist_ok=True)
    return d


def parse_patterns(items) -> list[str]:
    """Hyväksyy listan tai merkkijonon. Sallitut: 244, 244*, 24?1 ."""
    if isinstance(items, str):
        items = items.replace(",", " ").replace(";", " ").split()
    out: list[str] = []
    for raw in items:
        p = str(raw).strip()
        if not p:
            continue
        if not all(c.isdigit() or c in "*?" for c in p):
            raise ValueError(tr("Virheellinen puheryhmä: {p} (sallitut: numerot, * ja ?)", p=repr(p)))
        if p not in out:
            out.append(p)
    return out


class Matcher:
    def __init__(self, patterns: list[str]):
        self.patterns = patterns
        self.exact = {int(p) for p in patterns if p.isdigit()}
        self.wild = [p for p in patterns if not p.isdigit()]

    def match(self, tg) -> str | None:
        if tg is None:
            return None
        try:
            tg = int(tg)
        except (TypeError, ValueError):
            return None
        if tg in self.exact:
            return str(tg)
        s = str(tg)
        for p in self.wild:
            if fnmatch.fnmatchcase(s, p):
                return p
        return None


def _lower_list(v) -> list[str]:
    if isinstance(v, list):
        return [str(x).lower() for x in v]
    if isinstance(v, str):
        return [v.lower()]
    return []


def is_data_session(p: dict) -> bool:
    ct = _lower_list(p.get("CallTypes"))
    if any(k in t for t in ct for k in ("data", "text", "sms", "message")):
        return True
    if "voice" not in ct and (p.get("DataCount") or 0) > 0:
        return True
    return False


def is_group_call(p: dict) -> bool:
    ct = _lower_list(p.get("CallTypes"))
    if not ct:
        return True
    return "group" in ct


TEXT_FIELDS = ("Text", "Message", "TextMessage", "SMS", "Payload", "Data")


# --------------------------------------------------------------------------
# Sovelluksen tila
# --------------------------------------------------------------------------
class Monitor:
    CAR_FRESH = 180      # s: autonäkymän sijainti vanhenee (ohjelma palaa kotisijaintiin)

    def car_center(self, what: str):
        """Autonäkymän sijainti (lat, lon), jos laite on lähettänyt sen äskettäin ja haluaa tämän tason (planes/ships/traffic)."""
        c = self.car
        if c and c.get(what) and time.time() - c.get("t", 0) < self.CAR_FRESH:
            return (c["lat"], c["lon"])
        return None

    def set_car(self, lat: float, lon: float, planes: bool, ships: bool, traffic: bool, is_: bool = False):
        prev = dict(self.car)
        self.car = {"lat": lat, "lon": lon, "t": time.time(), "planes": planes, "ships": ships, "traffic": traffic,
                    "is": is_}
        moved = not prev or distance_km(prev["lat"], prev["lon"], lat, lon) > 5 \
            or time.time() - prev.get("t", 0) >= self.CAR_FRESH
        if moved or prev.get("planes") != planes:
            self.adsb._wake.set()
        if moved or prev.get("ships") != ships:
            self.ais._wake.set()

    def _move_tabs(self):
        """0.51: Laitteet-välilehti poistui. Laitteet ja kaverit ovat BrandMeister-välilehdellä, gateway-valvonta Winlink-välilehdellä.
        Jos kohdevälilehti oli piilossa, mutta käyttäjä näki tietonsa Laitteet-välilehdellä, se tuodaan kerran näkyviin."""
        ht = list(self.cfg.get("hidden_tabs") or [])
        if not self.cfg.get("devices_moved"):
            if "laitteet" not in ht:
                show = {"seuranta"} if self.cfg["devices"].get("list") or self.cfg["watch"].get("list") else set()
                if (self.cfg.get("winlink") or {}).get("gw_calls"):
                    show.add("winlink")
                ht = [t for t in ht if t not in show]
            self.cfg["devices_moved"] = True
        self.cfg["hidden_tabs"] = [t for t in ht if t not in GONE_TABS]

    def __init__(self, cfg_path: Path, demo: bool = False):
        self.cfg_path = cfg_path
        self.demo = demo
        self.ui = None                  # desktop.Desktop, kun käyttöliittymä on omassa ikkunassa
        self.cfg = dict(DEFAULT_CONFIG)
        # rikkinäinen asetustiedosto ei palauta oletuksia, jos edellinen versio tai varmuuskopio on tallella
        saved, src, broken = safefile.load_config(cfg_path, lambda: configs(cfg_path.parent / "backups"))
        if saved is not None:
            self.cfg.update(saved)
            if "onboarded" not in saved:
                self.cfg["onboarded"] = True        # 0.30.0b2: aiemmin käyttöön otettu asennus, ei ohjattua aloitusta
        rescued = {k: v for k, v in (("cfg", {"from": src, "broken": broken} if src else None),
                                     ("log", rescue_log(cfg_path.parent / LOG_NAME, cfg_path.parent / "backups"))) if v}
        self.cfg["backup"] = {**DEFAULT_BACKUP, **(self.cfg.get("backup") or {})}
        self.cfg["talkgroups"] = parse_patterns(self.cfg.get("talkgroups", []))
        self.cfg["messaging"] = {**DEFAULT_MESSAGING, **(self.cfg.get("messaging") or {})}
        self.cfg["watch"] = {**DEFAULT_WATCH, **(self.cfg.get("watch") or {})}
        self.cfg["devices"] = {**DEFAULT_DEVICES, **(self.cfg.get("devices") or {})}
        svc = self.cfg.get("services") or {}
        self.cfg["services"] = {k: {**v, **(svc.get(k) or {})} for k, v in DEFAULT_SERVICES.items()}
        self.cfg["calls_limit"] = nearest_calls_limit(self.cfg.get("calls_limit"))
        self.cfg["aprsrx"] = normalize_aprsrx({}, {**DEFAULT_APRSRX, **(self.cfg.get("aprsrx") or {})})   # myös radiolista
        self.cfg["nets"] = {**DEFAULT_NETS, **(self.cfg.get("nets") or {})}
        self.cfg["log"] = {**DEFAULT_LOG, **(self.cfg.get("log") or {})}
        from .contest import normalize_contest          # oma kopio (oletusarvo ei saa muuttua)
        self.cfg["log"]["contest"] = normalize_contest({}, self.cfg["log"].get("contest") or {})
        self.cfg["ais"] = {**DEFAULT_AIS, **(self.cfg.get("ais") or {})}
        self.cfg["gps"] = {**DEFAULT_GPS, **(self.cfg.get("gps") or {})}
        self.cfg["wsjtx"] = {**DEFAULT_WSJTX, **(self.cfg.get("wsjtx") or {})}
        self.cfg["adsb"] = {**DEFAULT_ADSB, **(self.cfg.get("adsb") or {})}
        self.cfg["acars"] = normalize_acars(None, self.cfg.get("acars") or {})
        self._move_tabs()
        if "winlink" not in self.cfg and not find_pat() and "winlink" not in (self.cfg.get("hidden_tabs") or []):
            # 0.21: uusi Winlink-välilehti piilossa niillä, joilla Patia ei ole (näkyviin Ohjelma → Ulkoasu)
            self.cfg["hidden_tabs"] = [*(self.cfg.get("hidden_tabs") or []), "winlink"]
        self.cfg["winlink"] = {**DEFAULT_WINLINK, **(self.cfg.get("winlink") or {})}
        try:
            self.cfg["winlink"]["radio"] = normalize_radio({}, self.cfg["winlink"].get("radio") or {})
        except ValueError:
            self.cfg["winlink"]["radio"] = normalize_radio({}, {})
        self.cfg["propagation"] = {**DEFAULT_PROP, **(self.cfg.get("propagation") or {})}
        self.cfg["hf"] = {**DEFAULT_HF, **(self.cfg.get("hf") or {})}
        try:
            self.cfg["sdr"] = normalize_sdr(self.cfg.get("sdr") or {})
        except ValueError:                         # käsin muutettu tai uudemman version asetus
            self.cfg["sdr"] = dict(DEFAULT_SDR)
        self.cfg["activations"] = {**DEFAULT_ACT, **(self.cfg.get("activations") or {})}
        if "update_beta" not in self.cfg:
            # beta-asennuksen käyttäjä pysyy testiversioissa myös vakaan version jälkeen; uusi vakaa asennus ei
            from .updater import is_prerelease
            self.cfg["update_beta"] = is_prerelease(__version__)
        self.matcher = Matcher(self.cfg["talkgroups"])
        set_lang(self.cfg.get("language") or "fi")
        set_units(self.cfg.get("units"))

        self.tg_names: dict[int, str] = {}
        self.tg_stats: dict[int, dict] = {}
        self.sessions: dict[str, dict] = {}        # aktiiviset puhesessiot
        self.calls: deque[dict] = deque(maxlen=MAX_CALLS)
        self.data: deque[dict] = deque(maxlen=MAX_DATA)
        self.data_index: dict[str, dict] = {}
        self.dedup: dict[tuple, float] = {}

        self.status = {"connected": False, "since": None, "events": 0,
                       "last_event": None, "error": None, "demo": demo}
        self.started = time.time()
        self.shutdown_event = asyncio.Event()
        self.clients: set[web.WebSocketResponse] = set()
        self.ws_sent: dict = {}          # WebSocket → viimeksi lähetetyt tilan osat (JSON) muutosviestejä varten
        self.dirty = True

        d = config_dir()
        self.calls_csv = d / "calls.csv"
        self.data_csv = d / "sms_data.csv"
        self.raw_log = d / "raw_data_events.jsonl"
        self.names_cache = d / "tg_names.json"
        self.hub = MessagingHub(self.cfg["messaging"], d, self.touch)
        self.hub.bln.home_fn = self._home_latlon          # tiedotteiden lähialue
        self.heard = Heard()
        self.cfg["quiet"] = {**DEFAULT_QUIET, **(self.cfg.get("quiet") or {})}
        self.quiet = QuietHours(self)                     # hiljaiset tunnit hälytyksille
        self.hub.quiet_fn = self.quiet.active
        self.watcher = Watcher(self)
        self.push = PushHub(self, self.cfg_path.parent)
        # Salaisuudet käyttöjärjestelmän salasanavarastoon (vanhat asetustiedoston arvot siirretään sinne)
        self.bm_key, moved_key = secret_store.load_field(self.cfg, "bm_api_key", "bm-api-key")
        self.hub.passcode_secret, moved_pass = secret_store.load_field(self.cfg["messaging"], "passcode", "aprs-passcode")
        self.cfg["lan"] = {**DEFAULT_LAN, **(self.cfg.get("lan") or {})}
        self.lan_hash, moved_lan = secret_store.load_field(self.cfg["lan"], "pw", "lan-password")
        new_gen = not self.cfg["lan"].get("gen")
        if new_gen:                                  # istuntoevästeiden sukupolvi (ks. lan.LanAccess)
            self.cfg["lan"]["gen"] = secrets.token_hex(8)
        self.lan = LanAccess(lambda: f'{self.lan_hash}|{self.cfg["lan"].get("gen", "")}' if self.lan_hash else "")
        self.lan_pair = lanmod.PairRequests()
        self.lan_site = self.lan_site6 = None
        self.lan_state = {"running": False, "error": None, "port": None}
        self.lan_tls_site = self.lan_tls_site6 = None
        self.lan_tls_state = {"running": False, "error": None, "port": None}
        self.runner = None
        self.local_port = None
        if moved_key or moved_pass or moved_lan or new_gen:
            self.save_config()
        self.api = BMApi(lambda: self.bm_key)
        self.devmon = DeviceMonitor(self, self.api)
        self.stats = Stats(self)
        self.stats.load_csv(self.calls_csv)
        self.commands = Commands(self)
        self.services = ServiceHub(self)
        self.hub.command_handler = self.commands.handle
        self.updater = Updater(self)
        self.checkin = CheckIn(self, self.api)
        rx_db = cfg_path.parent / "aprs_rx.sqlite"
        try:
            self.aprsrx = AprsRx(self, rx_db)
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError as e:               # rikkinäinen historia ei saa estää käynnistystä
            log.error("Vastaanottohistoria %s on rikki: %s", rx_db, e)
            self.aprsrx = None
        if self.aprsrx is None:                          # vasta täällä: poikkeus piti rikkinäistä tiedostoa auki (Windows)
            rescued["rx"] = {"broken": getattr(rescue_rx(rx_db), "name", "")}
            self.aprsrx = AprsRx(self, rx_db)
        if rescued:                                      # kerrotaan käyttäjälle, kunnes hän kuittaa ilmoituksen
            self.cfg["rescued"] = {**(self.cfg.get("rescued") or {}), **rescued, "t": int(time.time())}
            self.save_config()
        self.hub.rf = self.aprsrx              # APRS-viestit myös radiolla (jos sallittu)
        from .station import Station
        self.station = Station(self)           # oma majakka ja iGate
        self.hub.station = self.station
        self.nets = NetCalendar(self, cfg_path.parent / "nets_cache")
        self.qso = QsoLog(self, cfg_path.parent / LOG_NAME)
        self.backups = Backups(self, cfg_path.parent)          # asetukset ja loki talteen kerran vuorokaudessa
        from .pskr import PskReporter
        self.pskr = PskReporter(self, self.qso)
        self.rptmap = RepeaterMap(self, cfg_path.parent / "rptmap_devices.json", demo=demo)
        from .gpswatch import DEFAULT_GPSWATCH, GpsWatch
        from .ranges import RangeStore
        from .rxwatch import DEFAULT_RXWATCH, RxWatch
        self.cfg["gpswatch"] = {**DEFAULT_GPSWATCH, **(self.cfg.get("gpswatch") or {})}
        self.ranges = RangeStore(self, cfg_path.parent / "range.sqlite", demo=demo)      # kuuluvuus suunnittain
        self.gpswatch = GpsWatch(self, demo=demo)              # merkit GPS-häiriöistä
        self.cfg["rxwatch"] = {**DEFAULT_RXWATCH, **(self.cfg.get("rxwatch") or {})}
        self.rxwatch = RxWatch(self, self.ranges)              # kuuleeko vastaanotin yhtä hyvin kuin tavallisesti
        self.ais = AisFeed(self, demo=demo)
        self.adsb = AdsbFeed(self, demo=demo)
        from .sral import SralStations
        self.sral = SralStations(cfg_path.parent, demo=demo)   # toistimet ja majakat (Työkalut), haetaan pyynnöstä
        from .openspot import OpenSpot
        self.openspot = OpenSpot(self, demo=demo)              # openSPOT-hotspotit (Työkalut)
        from .repeaterbook import RepeaterBook
        self.repeaterbook = RepeaterBook(self, demo=demo)      # RepeaterBook-haku CHIRP-tiedostoa varten (vain käsin)
        from .dapnet import Dapnet
        self.dapnet = Dapnet(self, demo=demo)                  # DAPNET-hakulaiteviestit omilla tunnuksilla (vain pyynnöstä)
        self.sdr = SdrHub(self, cfg_path.parent / "sdr", demo=demo)      # SDR-tikut: APRS ja lentokoneet ilman radiota
        self.acars = AcarsFeed(self, demo=demo)                # ACARS/VDL2/HFDL omalta vastaanottimelta (lähiverkko)
        from .roadinfo import RoadInfo
        self.roadinfo = RoadInfo(self, demo=demo)              # junat, ajokeli ja kelikamerat (Digitraffic, pyynnöstä)
        from .warnareas import WarnAreas
        self.warnareas = WarnAreas(self, cfg_path.parent, demo=demo)   # säävaroitusten alueet kartalle (pyynnöstä)
        self.cfg["trip"] = {**DEFAULT_TRIP, **(self.cfg.get("trip") or {})}
        self.trip = TripWatch(self, demo=demo)                 # Matkavahti: mitä edessä on, kun asema liikkuu
        self.hub.trip = self.trip
        from .heardme import HeardMe
        self.heardme = HeardMe(self, cfg_path.parent / "heardme.json", demo=demo)   # Kuulunko minä?: kuka kuuli omat lähetykset
        self.hub.heardme = self.heardme
        self.car: dict = {}          # autonäkymän laitteen sijainti {lat, lon, t, planes, ships} – vain muistissa
        self.winlink = Winlink(self, cfg_path.parent / "winlink_state.json", demo=demo)
        self.prop = PropFeed(self, demo=demo)
        self.hf = HfSpots(self, demo=demo)
        self.act = Activations(self, STATIC_DIR / "countries.json", cfg_path.parent / "activations_state.json", demo=demo)
        self.hub.act = self.act
        self.tropo = TropoFeed(self, demo=demo)
        from .offlinemap import OfflineMaps
        self.maps = OfflineMaps(self, cfg_path.parent / "maps", demo=demo)
        self.gps = Gps(self)                   # GPS-vastaanotin (NMEA: sarjaportti, gpsd tai TCP)
        self.wsjtx = WsjtxFeed(self)           # WSJT-X / JTDX: UDP-viestit (lokiin ja Radiosäähän)
        self.tile_sem = asyncio.Semaphore(4)
        self.tile_fail, self.tile_down_until = 0, 0.0

    def touch(self):
        self.dirty = True

    # ---------------- asetukset ----------------
    def _home_latlon(self):
        loc = self.cfg["services"]["location"]
        return (loc["lat"], loc["lon"]) if loc.get("lat") is not None else None

    def public_config(self) -> dict:
        """Asetukset sivulle: salaisuudet vain peitettyinä."""
        return {**self.cfg, "bm_api_key": "********" if self.bm_key else "",
                "messaging": {**self.cfg["messaging"], "passcode": "********" if self.hub.passcode_secret else ""},
                "log": {**self.cfg["log"], **{f: "********" if self.qso.secrets.get(svc) else ""
                                               for svc, (f, _) in QSO_SECRETS.items()}},
                "ais": {**self.cfg["ais"], "key": "********" if self.ais.key else ""},
                "activations": {**self.cfg["activations"], "wwff_key": "********" if self.act.wwff_key()[1] == "own" else ""},
                "lan": {**{k: v for k, v in self.cfg["lan"].items() if k != "gen"}, "pw": "********" if self.lan_hash else ""},
                "checkin": {**(self.cfg.get("checkin") or {}),
                            "sheet": {**((self.cfg.get("checkin") or {}).get("sheet") or {}), "key": "********"}},
                "openspot": self.openspot.public(), "dapnet": self.dapnet.public()}

    async def lan_apply(self):
        """Käynnistää / pysäyttää / vaihtaa lähiverkkokuuntelijan asetusten mukaan."""
        c = self.cfg["lan"]
        want = c.get("enabled") and self.lan_hash and self.runner is not None
        if self.lan_site is not None and (not want or self.lan_state.get("port") != c["port"]):
            for st in (self.lan_site, self.lan_site6):
                try:
                    if st is not None:
                        await st.stop()
                except Exception:  # noqa: BLE001
                    pass
            self.lan_site = self.lan_site6 = None
            self.lan_state = {"running": False, "error": None, "port": None}
        if want and self.lan_site is None:
            try:
                site = web.TCPSite(self.runner, "0.0.0.0", c["port"])
                await site.start()
                self.lan_site = site
                self.lan_state = {"running": True, "error": None, "port": c["port"]}
                log.info("Lähiverkkokäyttö: portti %s", c["port"])
                self.lan_site6 = await self._ipv6_site(c["port"])
            except OSError as e:
                self.lan_state = {"running": False, "error": tr("Porttia {p} ei voi avata ({e})", p=c["port"], e=e.strerror or e),
                                  "port": None}
                log.warning("Lähiverkkokäyttö: %s", e)
        elif c.get("enabled") and not self.lan_hash:
            self.lan_state = {"running": False, "error": tr("Aseta salasana"), "port": None}
        await self.lan_tls_apply()
        self.dirty = True

    async def _ipv6_site(self, port: int, ssl_context=None):
        """Sama portti myös IPv6:lla (asyncio asettaa IPV6_V6ONLY:n, joten ei törmää IPv4-kuuntelijaan).
        Jos koneella ei ole IPv6:ta, jatketaan pelkällä IPv4:llä."""
        if not socket.has_ipv6:
            return None
        try:
            site = web.TCPSite(self.runner, "::", port, ssl_context=ssl_context)
            await site.start()
            return site
        except OSError as e:
            log.info("Lähiverkkokäyttö: IPv6-porttia %s ei avattu (%s)", port, e.strerror or e)
            return None

    @property
    def tls_dir(self) -> Path:
        return self.cfg_path.parent / "tls"

    async def lan_tls_apply(self, force: bool = False):
        """Salattu lähiverkkoportti (portti + 1) omalla varmentajalla. force: uusi varmenne (osoitteet muuttuivat)."""
        c = self.cfg["lan"]
        want = bool(self.lan_site is not None and c.get("https"))
        port = c["port"] + 1
        if self.lan_tls_site is not None and (not want or force or self.lan_tls_state.get("port") != port):
            for st in (self.lan_tls_site, self.lan_tls_site6):
                try:
                    if st is not None:
                        await st.stop()
                except Exception:  # noqa: BLE001
                    pass
            self.lan_tls_site = self.lan_tls_site6 = None
            self.lan_tls_state = {"running": False, "error": None, "port": None}
        if not want or self.lan_tls_site is not None:
            return
        try:
            from . import tlsca
            ifs = await asyncio.to_thread(lanmod.interfaces)
            host = await asyncio.to_thread(lanmod.local_hostname)
            ts = await asyncio.to_thread(lanmod.tailscale_info)
            await asyncio.to_thread(tlsca.ensure_server_cert, self.tls_dir, [i["ip"] for i in ifs], host or socket.gethostname(),
                                    [ts.get("name", "")])
            ctx = tlsca.ssl_context(self.tls_dir)
            site = web.TCPSite(self.runner, "0.0.0.0", port, ssl_context=ctx)
            await site.start()
            self.lan_tls_site = site
            self.lan_tls_site6 = await self._ipv6_site(port, ctx)
            self.lan_tls_state = {"running": True, "error": None, "port": port}
            log.info("Lähiverkkokäyttö: HTTPS portti %s", port)
        except ImportError:
            self.lan_tls_state = {"running": False, "error": tr("HTTPS vaatii cryptography-kirjaston"), "port": None}
        except (OSError, ValueError, ssl.SSLError) as e:
            self.lan_tls_state = {"running": False, "error": tr("Porttia {p} ei voi avata ({e})", p=port, e=getattr(e, "strerror", None) or e),
                                  "port": None}
            log.warning("Lähiverkkokäyttö, HTTPS: %s", e)

    async def lan_tls_watch(self):
        """Koneen osoitteet voivat vaihtua (DHCP, VPN): varmenne uusitaan ja HTTPS-portti käynnistetään uudelleen."""
        from . import tlsca
        while True:
            await asyncio.sleep(600)
            if self.lan_tls_site is None:
                continue
            try:
                ifs = await asyncio.to_thread(lanmod.interfaces, 0)
                host = await asyncio.to_thread(lanmod.local_hostname)
                ts = await asyncio.to_thread(lanmod.tailscale_info, 0)
                if await asyncio.to_thread(tlsca.ensure_server_cert, self.tls_dir, [i["ip"] for i in ifs],
                                           host or socket.gethostname(), [ts.get("name", "")]):
                    await self.lan_tls_apply(force=True)
            except Exception:  # noqa: BLE001
                log.exception("Lähiverkon varmenne")

    def lan_logout_all(self, save: bool = True):
        """Uusi evästesukupolvi: kaikki etälaitteiden kirjautumiset mitätöityvät (myös uudelleenkäynnistyksen yli)."""
        self.cfg["lan"]["gen"] = secrets.token_hex(8)
        self.lan.logout_all()
        if save:
            self.save_config()

    async def lan_public(self) -> dict:
        port = self.cfg["lan"]["port"]
        links = []
        ts = await asyncio.to_thread(lanmod.tailscale_info)
        if self.lan_state.get("running"):
            ifs = await asyncio.to_thread(lanmod.interfaces)
            links = [{"url": f"http://{lanmod.host_url(i['ip'])}:{port}/", "name": i["name"], "virtual": i["virtual"],
                      "primary": i["primary"], "tailscale": i.get("tailscale", False), "ipv6": i.get("ipv6", False)} for i in ifs]
            if ts.get("name") and any(x["tailscale"] for x in links):
                links.append({"url": f"http://{ts['name']}:{port}/", "name": "Tailscale", "virtual": True, "primary": False,
                              "tailscale": True, "tsname": True})
            host = await asyncio.to_thread(lanmod.local_hostname)
            if host:
                links.append({"url": f"http://{host}:{port}/", "name": "mDNS", "virtual": False, "primary": False,
                              "mdns": True})
        tls = dict(self.lan_tls_state)
        if self.lan_tls_state.get("running"):
            from . import tlsca
            tp = self.lan_tls_state["port"]
            tls["links"] = [{**x, "url": x["url"].replace("http://", "https://", 1).replace(f":{port}/", f":{tp}/")} for x in links]
            tls["ca"] = await asyncio.to_thread(tlsca.ca_info, self.tls_dir)
            tls["ca_urls"] = [x["url"].rstrip("/") + lanmod.CA_PATH for x in links]
        return {**self.lan_state, "https": tls, "https_on": bool(self.cfg["lan"].get("https")),
                "addresses": [x["url"] for x in links] + [x["url"] for x in tls.get("links", [])] + tls.get("ca_urls", []),
                "links": links, "tailscale": {"found": bool(ts), "running": bool(ts.get("running")), "name": ts.get("name", ""),
                                              "ips": ts.get("ips", [])},
                "has_password": bool(self.lan_hash), "sessions": len(self.lan.sessions), "mode": self.cfg["lan"]["mode"],
                "platform": sys.platform}

    # ---------------- asetusten varmuuskopio ----------------
    BACKUP_SKIP = ("lan", "ui", "feedback_url", "map_base", "gps", "openspot", "repeaterbook", "backup", "rescued")   # koneen omat (lähiverkon salasana, käyttöliittymä, ladatut kartat, GPS-portti)

    def backup(self, cfg: dict | None = None) -> dict:
        """Asetukset yhteen tiedostoon ilman salasanoja ja avaimia (cfg: varmuuskopiosta luetut, muuten nykyiset)."""
        import copy
        c = copy.deepcopy(self.cfg if cfg is None else cfg)
        for k in self.BACKUP_SKIP:
            c.pop(k, None)
        secret_store.scrub(c)
        for f, _ in QSO_SECRETS.values():
            (c.get("log") or {}).pop(f, None)
        return {"app": APP_NAME, "kind": "settings-backup", "format": 1, "version": __version__,
                "created": int(time.time()), "config": c}

    def restore(self, data: dict) -> dict:
        """Palautus: osio kerrallaan tavallisen tallennuksen tarkistusten kautta. Salaisuudet ja koneen omat ohitetaan."""
        if not isinstance(data, dict) or data.get("kind") != "settings-backup" or not isinstance(data.get("config"), dict):
            raise ValueError(tr("Tiedosto ei ole tämän ohjelman asetusten varmuuskopio."))
        c = dict(data["config"])
        for k in self.BACKUP_SKIP:
            c.pop(k, None)
        for path in lanmod.SECRET_FIELDS + (("checkin", "sheet", "key"),):
            d = c if len(path) == 1 else None
            if len(path) > 1 and isinstance(c.get(path[0]), dict):
                c[path[0]] = d = dict(c[path[0]])
                for k in path[1:-1]:
                    if not isinstance(d.get(k), dict):
                        d = None
                        break
                    d[k] = dict(d[k])
                    d = d[k]
            if isinstance(d, dict):
                d.pop(path[-1], None)
        if isinstance(c.get("log"), dict):
            c["log"] = {k: v for k, v in c["log"].items() if k not in [f for f, _ in QSO_SECRETS.values()]}
        if not c.get("language"):
            c.pop("language", None)            # tyhjä = kieli valitaan selaimen mukaan, pidetään nykyinen
        ok, failed = [], []
        for k, v in c.items():
            if k not in self.cfg and k not in DEFAULT_CONFIG:
                continue                        # tuntematon (uudempi tai vanha) asetus ohitetaan
            try:
                self.update_config({k: v})
                ok.append(k)
            except Exception as e:  # noqa: BLE001
                failed.append({"key": k, "error": str(e)})
        log.info("Asetukset palautettu varmuuskopiosta (%s): %d osiota, %d virhettä", data.get("version"), len(ok), len(failed))
        return {"ok": ok, "failed": failed}

    def save_config(self):
        safefile.write_config(self.cfg_path, self.cfg)

    def _update_sdr(self, new: dict):
        """SDR-tikkujen asetukset. Kun tikulle valitaan käyttö, sen tarvitsema osa menee samalla päälle: APRS-vastaanotto tai
        lentokonetaso lähteenä tikku, lentokoneiden viestit tai laivataso. Kun tikku poistuu käytöstä, muutos perutaan."""
        def use(*ks):
            return {s["id"] for s in self.cfg["sdr"].get("sticks") or [] if s["use"] in ks}
        aprs, adsb, msgs, sea = use(*APRS_USES), use(*AIR_USES), use(*MSG_USES), use("ais")
        self.cfg["sdr"] = normalize_sdr(new, self.cfg["sdr"])
        if use(*APRS_USES) - aprs and not self.cfg["aprsrx"].get("enabled"):
            rx = self.cfg["aprsrx"]
            rx["enabled"] = True
            r = (rx.get("radios") or [None])[0]
            if r and len(rx["radios"]) == 1 and r.get("id") == "graywolf" and (r.get("host"), r.get("port")) == ("127.0.0.1", 8001):
                r["enabled"] = False               # oletusrivi, jota ei ole otettu käyttöön: ei turhaa yhteysvirhettä
        elif aprs and not use(*APRS_USES) and not any(r.get("enabled") for r in self.cfg["aprsrx"].get("radios") or []):
            self.cfg["aprsrx"]["enabled"] = False      # ei enää yhtään radiota: vastaanotto pois, ei jäävää virhettä
        a = self.cfg["adsb"]
        if use(*AIR_USES) - adsb:
            # verkon koneet olivat jo kartalla: ne jäävät, ja tikun kuulemat merkitään niiden joukkoon
            if a.get("source") in NET_URL:
                a.update(own_only=not a.get("enabled"), net=a["source"])
            a.update(source="sdr", enabled=True)
            self.adsb.reconfigure()
        elif adsb and not use(*AIR_USES) and a.get("source") == "sdr":
            a["source"] = a.get("net") or "adsbfi"
            self.adsb.reconfigure()
        a = self.cfg["ais"]
        if use("ais") - sea and not a.get("enabled"):
            a.update(enabled=True, source="none")      # verkkohaku ei ollut käytössä: näytetään vain tikun kuulemat laivat
            self.ais.reconfigure()
        elif sea and not use("ais") and a.get("source") == "none" and not any(
                r.get("enabled") and (r.get("dw") or {}).get("modem") == "ais" for r in self.cfg["aprsrx"].get("radios") or []):
            a.update(enabled=False, source=DEFAULT_AIS["source"])
            self.ais.reconfigure()
        c = self.cfg["acars"]
        if use(*MSG_USES) - msgs and not c.get("enabled"):
            # tikun viestit tulevat suoraan ohjelmaan: UDP-porttia ei avata turhaan (Windowsin palomuuri kysyisi siitä)
            c.update(enabled=True, **({"udp": ""} if c.get("udp") == DEFAULT_ACARS["udp"] else {}))
            self.acars.reconfigure()
        elif msgs and not use(*MSG_USES) and c.get("enabled") and not c.get("udp") and not c.get("tcp"):
            c["enabled"] = False                   # muita lähteitä ei ole
            self.acars.reconfigure()
        self.sdr.reconfigure()
        self.aprsrx.reconfigure()
        self.dirty = True

    def update_config(self, new: dict):
        if "talkgroups" in new:
            pats = parse_patterns(new["talkgroups"])
            self.cfg["talkgroups"] = pats
            self.matcher = Matcher(pats)
            # poista tilastot, jotka eivät enää kuulu seurattaviin
            self.tg_stats = {tg: s for tg, s in self.tg_stats.items() if self.matcher.match(tg)}
            for s in self.tg_stats.values():
                s["pattern"] = self.matcher.match(s["tg"])
        if "data_filter" in new and new["data_filter"] in ("all", "matched"):
            self.cfg["data_filter"] = new["data_filter"]
        if "min_duration" in new:
            self.cfg["min_duration"] = max(0, float(new["min_duration"] or 0))
        if "backup" in new:
            self.cfg["backup"] = normalize_backup(new["backup"] or {}, self.cfg.get("backup") or {})
            self.backups.wake.set()
        if "gpswatch" in new:
            from .gpswatch import normalize_gpswatch
            self.cfg["gpswatch"] = normalize_gpswatch(new["gpswatch"] or {}, self.cfg.get("gpswatch") or {})
        if "rxwatch" in new:
            from .rxwatch import normalize_rxwatch
            self.cfg["rxwatch"] = normalize_rxwatch(new["rxwatch"] or {}, self.cfg.get("rxwatch") or {})
        if "log_csv" in new:
            self.cfg["log_csv"] = bool(new["log_csv"])
        if "calls_limit" in new:
            n = int(new["calls_limit"])
            if n not in CALLS_LIMITS:
                raise ValueError(tr("Sallitut arvot: {v}", v=", ".join(map(str, CALLS_LIMITS))))
            self.cfg["calls_limit"] = n
        if "watch" in new:
            w = new["watch"]
            out = dict(self.cfg["watch"])
            if "list" in w:
                items = w["list"].replace(",", " ").split() if isinstance(w["list"], str) else w["list"]
                lst = []
                for x in items:
                    x = str(x).strip().upper().split("-")[0]
                    if not x:
                        continue
                    if not CALL_OR_ID.fullmatch(x):
                        raise ValueError(tr("Virheellinen kutsu tai DMR-ID: {x}", x=x))
                    if x not in lst:
                        lst.append(x)
                out["list"] = lst
            if "quiet_min" in w:
                out["quiet_min"] = max(0, min(1440, float(w["quiet_min"] or 0)))
            if w.get("scope") in ("all", "matched"):
                out["scope"] = w["scope"]
            for k in ("desktop", "sound", "sms"):
                if k in w:
                    out[k] = bool(w[k])
            self.cfg["watch"] = out
        if "devices" in new:
            dv = new["devices"]
            out = dict(self.cfg["devices"])
            if "list" in dv:
                lst, seen = [], set()
                for d in dv["list"]:
                    did = str(d.get("id") if isinstance(d, dict) else d).strip()
                    if not did:
                        continue
                    if not did.isdigit() or not 4 <= len(did) <= 10:
                        raise ValueError(tr("Virheellinen laitteen ID: {x}", x=did))
                    if int(did) in seen:
                        continue
                    seen.add(int(did))
                    own = d.get("own") if isinstance(d, dict) else None
                    lst.append({"id": int(did), "note": str(d.get("note", "") if isinstance(d, dict) else "")[:40],
                                "own": own if own in (True, False) else None})
                out["list"] = lst
            if "offline_min" in dv:
                out["offline_min"] = max(2, min(1440, float(dv["offline_min"] or 15)))
            if "sms" in dv:
                out["sms"] = bool(dv["sms"])
            if "my_call" in dv:
                mc = str(dv["my_call"] or "").strip().upper().split("-")[0]
                if mc and not re.fullmatch(r"[A-Z0-9]{3,8}", mc):
                    raise ValueError(tr("Virheellinen kutsu: {x}", x=mc))
                out["my_call"] = mc
            self.cfg["devices"] = out
            self.devmon._ids_cache = self.devmon.ids()
            self.devmon.wake.set()
        if "quiet" in new:
            self.cfg["quiet"] = normalize_quiet(new["quiet"] or {}, self.cfg.get("quiet") or {})
            self.quiet.tick()
        if "trip" in new:
            self.cfg["trip"] = normalize_trip(new["trip"] or {}, self.cfg.get("trip") or {})
        if "services" in new:
            out, changed = normalize_services(new["services"], self.cfg["services"])
            if new["services"].get("auto_sources"):      # ohjattu käyttöönotto: lähteet kotisijainnin maan mukaan
                loc = out["location"]
                changed |= apply_sources(out, self.act.countries.at(loc.get("lat"), loc.get("lon")))
            self.cfg["services"] = out
            self.services.reconfigure(changed)
        if "language" in new:
            lang = str(new["language"] or "")
            if lang not in LANGS:
                raise ValueError(tr("Virheellinen kieli"))
            self.cfg["language"] = lang
            set_lang(lang)
            for n in ("warnings", "traffic"):                  # tekstit uudella kielellä heti
                self.services.services[n].wake.set()
            self.trip.retext()
        if "car" in new:
            self.cfg["car"] = normalize_car(new["car"] or {}, self.cfg.get("car") or {})
        if "units" in new:
            if new["units"] not in ("metric", "imperial"):
                raise ValueError(tr("Virheellinen yksikkö"))
            self.cfg["units"] = new["units"]
            set_units(new["units"])
        if "log" in new:
            lg = dict(new["log"] or {})
            keys = {svc: lg.pop(f, None) for svc, (f, _) in QSO_SECRETS.items()}
            self.cfg["log"] = normalize_log(lg, self.cfg["log"])
            for svc, key in keys.items():
                if key is not None and key != "********":
                    self.qso.set_secret(svc, str(key))
            self.qso._changed()
        if "nets" in new:
            self.cfg["nets"] = normalize_nets(new["nets"] or {}, self.cfg["nets"])
            self.nets.reconfigure()
        if "winlink" in new:
            self.cfg["winlink"] = normalize_winlink(new["winlink"] or {}, self.cfg["winlink"])
            self.winlink.reconfigure()
            self.dirty = True
        if "ais" in new:
            a = dict(new["ais"] or {})
            key = a.pop("key", None)
            old = {k: self.cfg["ais"].get(k) for k in ("enabled", "source", "km")}
            self.cfg["ais"] = normalize_ais(a, self.cfg["ais"])
            if key is not None and key != "********":
                self.ais.set_key(str(key))
            elif old != {k: self.cfg["ais"].get(k) for k in ("enabled", "source", "km")}:
                self.ais.reconfigure()
            self.dirty = True
        if "adsb" in new:
            keys = ("enabled", "source", "km", "url", "own_only", "net")
            old = {k: self.cfg["adsb"].get(k) for k in keys}
            a = normalize_adsb(dict(new["adsb"] or {}), self.cfg["adsb"])
            if "source" in (new["adsb"] or {}) and a["source"] in ("local", "radarcape") and not a["url"]:
                raise ValueError(tr("Aseta vastaanottimen osoite"))      # ei tallenneta lähdettä, josta ei voi tulla mitään
            self.cfg["adsb"] = a
            if old != {k: self.cfg["adsb"].get(k) for k in keys}:
                self.adsb.reconfigure()
            self.dirty = True
        if "sdr" in new:
            self._update_sdr(new["sdr"] or {})
        if "acars" in new:
            old = dict(self.cfg["acars"])
            self.cfg["acars"] = normalize_acars(dict(new["acars"] or {}), self.cfg["acars"])
            if any(old.get(k) != self.cfg["acars"].get(k) for k in ("enabled", "udp", "tcp")):
                self.acars.reconfigure()
            self.dirty = True
        if "activations" in new:
            a = dict(new["activations"] or {})
            wk = a.pop("wwff_key", None)
            if wk is not None and wk != "********":
                from .keys import WWFF_SECRET
                wk = re.sub(r"\s+", "", str(wk))[:80]
                secret_store.save_field(self.cfg["activations"], "wwff_key", WWFF_SECRET, wk)
            self.cfg["activations"] = normalize_act(a, self.cfg["activations"])
            self.act.reconfigure()
            self.dirty = True
        elif "services" in new:
            self.act.reconfigure()             # kotisijainti voi vaihtua → alue
        if "wsjtx" in new:
            self.cfg["wsjtx"] = normalize_wsjtx(dict(new["wsjtx"] or {}), self.cfg["wsjtx"])
            self.wsjtx.reconfigure()
            self.dirty = True
        if "gps" in new:
            self.cfg["gps"] = normalize_gps(dict(new["gps"] or {}), self.cfg["gps"])
            self.gps.reconfigure()
            self.station.reconfigure()
            self.dirty = True
        if "propagation" in new:
            self.cfg["propagation"] = normalize_prop(new["propagation"] or {}, self.cfg["propagation"])
            self.prop.reconfigure()
            self.tropo.reconfigure()
            self.dirty = True
        if "hf" in new:
            self.cfg["hf"] = normalize_hf(new["hf"], self.cfg["hf"])
            self.hf.reconfigure()
            self.dirty = True
        elif "log" in new and self.hf.login_call() != self.hf.cluster.state.get("login"):
            self.hf.reconfigure()          # oma kutsu vaihtui
        if "propagation" not in new and any(k in new for k in ("services", "log", "devices", "messaging")) and self.cfg["propagation"].get("enabled"):
            self.prop.reconfigure()        # oma kutsu tai sijainti voi vaihtua → uudet tilaukset
            self.tropo.reconfigure()
        if "aprsrx" in new:
            old_km = self.cfg["aprsrx"].get("is_km")
            self.cfg["aprsrx"] = normalize_aprsrx(new["aprsrx"] or {}, self.cfg["aprsrx"])
            self.aprsrx.reconfigure()
            self.station.reconfigure()
            if self.cfg["aprsrx"].get("is_km") != old_km:
                self.hub.reconfigure(self.cfg["messaging"])      # APRS-IS-suodatin muuttuu → uusi yhteys
        if "map_tiles" in new:
            t = str(new["map_tiles"] or "").strip() or DEFAULT_TILES
            if not re.match(r"^https?://[^\s]+$", t) or not all(k in t for k in ("{z}", "{x}", "{y}")):
                raise ValueError(tr("Karttatiilten osoitteessa pitää olla {z}, {x} ja {y}"))
            self.cfg["map_tiles"] = t
            self.cfg["map_tiles_attr"] = str(new.get("map_tiles_attr") or "").strip()[:200] or (
                DEFAULT_TILES_ATTR if t == DEFAULT_TILES else "")
        if "map_base" in new:
            if new["map_base"] not in ("online", "offline"):
                raise ValueError(tr("Virheellinen valinta"))
            self.cfg["map_base"] = new["map_base"]
        if "theme" in new:
            if new["theme"] not in ("dark", "light", "auto"):
                raise ValueError(tr("Virheellinen valinta"))
            self.cfg["theme"] = new["theme"]
        if "ui" in new:
            if new["ui"] not in ("window", "browser"):
                raise ValueError(tr("Virheellinen valinta"))
            self.cfg["ui"] = new["ui"]
        if "hidden_tabs" in new:
            ht = new["hidden_tabs"] or []
            if not isinstance(ht, list) or any(t not in HIDEABLE_TABS + GONE_TABS for t in ht):
                raise ValueError(tr("Virheellinen valinta"))
            self.cfg["hidden_tabs"] = [t for t in HIDEABLE_TABS if t in ht]
        if "use_profiles" in new:
            up = new["use_profiles"] or []
            if not isinstance(up, list) or any(t not in USE_PROFILES for t in up):
                raise ValueError(tr("Virheellinen valinta"))
            self.cfg["use_profiles"] = [t for t in USE_PROFILES if t in up]
        if "onboarded" in new:
            self.cfg["onboarded"] = bool(new["onboarded"])
        if "update_check" in new:
            self.cfg["update_check"] = bool(new["update_check"])
        if "update_beta" in new:
            self.cfg["update_beta"] = bool(new["update_beta"])
            self.updater.wake.set()
        if "bm_api_key" in new:
            key = str(new["bm_api_key"] or "").strip()
            if key != "********":
                secret_store.save_field(self.cfg, "bm_api_key", "bm-api-key", key)
                self.bm_key = key
        if "messaging" in new:
            msg = dict(new["messaging"])
            pc = msg.pop("passcode", "********")
            self.cfg["messaging"] = normalize_messaging(msg, self.cfg["messaging"])
            if pc != "********":
                pc = validate_passcode(pc)
                secret_store.save_field(self.cfg["messaging"], "passcode", "aprs-passcode", pc)
                self.hub.passcode_secret = pc
            self.hub.reconfigure(self.cfg["messaging"])
        self.save_config()
        self.dirty = True

    # ---------------- puheryhmien nimet ----------------
    async def load_tg_names(self):
        if self.names_cache.exists():
            try:
                self.tg_names = {int(k): v for k, v in json.loads(self.names_cache.read_text("utf-8")).items()}
            except Exception:  # noqa: BLE001
                pass
            if time.time() - self.names_cache.stat().st_mtime < 86400 and self.tg_names:
                return
        if self.demo:
            return
        try:
            async with http_session(20) as s:
                async with s.get(TG_NAMES_URL) as r:
                    r.raise_for_status()
                    data = await r.json(content_type=None)
            if isinstance(data, dict):
                self.tg_names = {int(k): str(v) for k, v in data.items() if str(k).isdigit()}
            elif isinstance(data, list):
                self.tg_names = {int(x["ID"]): str(x.get("Name", "")) for x in data if "ID" in x}
            safefile.write_json(self.names_cache, self.tg_names)
            log.info("Ladattu %d puheryhmän nimeä", len(self.tg_names))
            self.dirty = True
        except Exception as e:  # noqa: BLE001
            log.warning("Puheryhmien nimien haku epäonnistui: %s", e)

    def tg_name(self, tg) -> str:
        try:
            return self.tg_names.get(int(tg), "")
        except (TypeError, ValueError):
            return ""

    # ---------------- tapahtumien käsittely ----------------
    def handle_payload(self, p: dict, history: bool = False):
        try:
            self._handle_payload(p, history)
        except Exception:  # noqa: BLE001
            n = self.status.get("handler_errors", 0) + 1
            self.status["handler_errors"] = n
            if n <= 5:
                log.exception("Virhe tapahtuman käsittelyssä: %s", str(p)[:300])

    def _handle_payload(self, p: dict, history: bool = False):
        for k in ("Start", "Stop", "DestinationID", "SourceID"):
            v = p.get(k)
            if isinstance(v, str) and v.strip().lstrip("-").isdigit():
                p[k] = int(v)
        for k in ("SourceCall", "LinkCall", "TalkerAlias", "SourceName", "DestinationName", "DestinationCall"):
            if isinstance(p.get(k), str):
                p[k] = p[k].strip()
        if not p.get("SourceCall") and p.get("TalkerAlias"):
            p["SourceCall"] = p["TalkerAlias"].split()[0]
        if p.get("DestinationName") and p.get("DestinationID") is not None:
            try:
                self.tg_names.setdefault(int(p["DestinationID"]), p["DestinationName"])
            except (TypeError, ValueError):
                pass
        self.status["events"] += 1
        self.status["last_event"] = time.time()
        data = is_data_session(p)
        self.heardme.on_dmr(p, data)
        if data:
            self._handle_data(p)
            return
        self.heard.update(p, self.tg_name)
        self.watcher.on_event(p, history)
        self.devmon.on_event(p)
        if is_group_call(p):
            self.checkin.on_event(p, history)
        self.qso.on_event(p)
        tg = p.get("DestinationID")
        pattern = self.matcher.match(tg)
        if not pattern or not is_group_call(p):
            return
        self._handle_voice(p, int(tg), pattern)

    def _stats(self, tg: int, pattern: str) -> dict:
        s = self.tg_stats.get(tg)
        if s is None:
            s = {"tg": tg, "pattern": pattern, "count": 0, "airtime": 0.0,
                 "last": None, "active": None}
            self.tg_stats[tg] = s
        return s

    def _handle_voice(self, p: dict, tg: int, pattern: str):
        ev = p.get("Event", "")
        sid = p.get("SessionID") or f"{p.get('SourceID')}-{tg}-{p.get('Start')}"
        start = p.get("Start") or time.time()
        stop = p.get("Stop") or 0
        info = {
            "tg": tg,
            "tg_name": self.tg_name(tg),
            "call": p.get("SourceCall") or "",
            "name": p.get("SourceName") or "",
            "id": p.get("SourceID"),
            "alias": p.get("TalkerAlias") or "",
            "via": p.get("LinkCall") or p.get("LinkName") or "",
            "context": p.get("ContextID"),
            "master": p.get("Master"),
            "slot": p.get("Slot"),
            "start": start,
            "stop": stop,
        }
        s = self._stats(tg, pattern)

        if stop and stop > 0 or ev == "Session-Stop":
            self.sessions.pop(sid, None)
            if s["active"] and s["active"].get("sid") == sid:
                s["active"] = None
            if not stop:
                stop = time.time()
            dur = max(0.0, float(stop) - float(start))
            info["stop"] = stop
            info["duration"] = round(dur, 1)
            key = (info["id"], tg, int(float(start) // 3))
            if key in self.dedup:
                return
            self.dedup[key] = time.time()
            try:
                min_dur = float(self.cfg.get("min_duration") or 0)
            except (TypeError, ValueError):
                min_dur = 0.0
            if dur < min_dur:
                self.status["skipped_short"] = self.status.get("skipped_short", 0) + 1
                self.dirty = True
                return
            s["count"] += 1
            s["airtime"] += dur
            self.rptmap.on_voice(info, sid, True)
            s["last"] = info
            keep = True
            if len(self.calls) == self.calls.maxlen:
                oldest = min(self.calls, key=lambda c: float(c.get("start") or 0))
                if float(info["start"]) < float(oldest.get("start") or 0):
                    keep = False          # vanhempi kuin kaikki listassa olevat
                else:
                    self.calls.remove(oldest)
            if keep:
                self.calls.appendleft(info)
            self.stats.add(info)
            self._csv(self.calls_csv,
                      ["aika", "tg", "tg_nimi", "kutsu", "nimi", "dmr_id", "kesto_s", "kautta"],
                      [_iso(start), tg, info["tg_name"], info["call"], info["name"],
                       info["id"], info["duration"], info["via"]])
        else:
            info["sid"] = sid
            self.sessions[sid] = info
            self.rptmap.on_voice(info, sid, False)
            if s["active"] is None or s["active"].get("sid") == sid or \
                    float(start) >= float(s["active"].get("start", 0)):
                s["active"] = info
        self.dirty = True

    def _handle_data(self, p: dict):
        dst = p.get("DestinationID")
        if self.cfg.get("data_filter") == "matched" and not self.matcher.match(dst) \
                and not self.matcher.match(p.get("SourceID")):
            return
        sid = p.get("SessionID") or f"{p.get('SourceID')}-{dst}-{p.get('Start')}"
        text = ""
        for f in TEXT_FIELDS:
            v = p.get(f)
            if isinstance(v, str) and v.strip():
                text = v.strip()
                break
        ct = p.get("CallTypes") or []
        entry = self.data_index.get(sid)
        if entry is None:
            entry = {
                "sid": sid,
                "start": p.get("Start") or time.time(),
                "from_call": p.get("SourceCall") or "",
                "from_name": p.get("SourceName") or "",
                "from_id": p.get("SourceID"),
                "to_call": p.get("DestinationCall") or "",
                "to_id": dst,
                "to_name": self.tg_name(dst) if "Group" in ct else (p.get("DestinationName") or ""),
                "kind": "ryhmä" if "Group" in ct else ("yksityinen" if "Private" in ct else ""),
                "via": p.get("LinkCall") or p.get("LinkName") or "",
                "types": ", ".join(map(str, ct)) if isinstance(ct, list) else str(ct),
                "count": p.get("DataCount") or 0,
                "text": text,
                "done": False,
            }
            self.data_index[sid] = entry
            self.data.appendleft(entry)
            # siivoa indeksi
            if len(self.data_index) > MAX_DATA * 2:
                keep = {e["sid"] for e in self.data}
                self.data_index = {k: v for k, v in self.data_index.items() if k in keep}
        else:
            entry["count"] = p.get("DataCount") or entry["count"]
            if text:
                entry["text"] = text
        if (p.get("Stop") or 0) > 0 or p.get("Event") == "Session-Stop":
            if not entry["done"]:
                entry["done"] = True
                self._csv(self.data_csv,
                          ["aika", "lahettaja", "lahettaja_id", "vastaanottaja", "vastaanottaja_id",
                           "tyyppi", "kautta", "datablokit", "teksti"],
                          [_iso(entry["start"]), entry["from_call"], entry["from_id"], entry["to_call"],
                           entry["to_id"], entry["kind"], entry["via"], entry["count"], entry["text"]])
        self._raw(p)
        self.dirty = True

    def _csv(self, path: Path, header: list, row: list):
        if not self.cfg.get("log_csv", True):
            return
        try:
            new = not path.exists()
            with path.open("a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(header)
                w.writerow(row)
        except Exception as e:  # noqa: BLE001
            log.warning("CSV-kirjoitus epäonnistui: %s", e)

    def _raw(self, p: dict):
        """Tallentaa dataliikenteen raakatapahtumat, jotta kenttiä voi tutkia."""
        try:
            if self.raw_log.exists() and self.raw_log.stat().st_size > RAW_LOG_MAX_BYTES:
                self.raw_log.replace(self.raw_log.with_suffix(".old.jsonl"))
            with self.raw_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
        except Exception:  # noqa: BLE001
            pass

    def housekeeping(self):
        self.qso.housekeeping()
        self.rptmap.housekeeping()
        self.heardme.save()
        now = time.time()
        for sid, info in list(self.sessions.items()):
            if now - float(info.get("start", now)) > STALE_ACTIVE_SEC:
                self.sessions.pop(sid, None)
                s = self.tg_stats.get(info["tg"])
                if s and s["active"] and s["active"].get("sid") == sid:
                    s["active"] = None
                    self.dirty = True
        self.dedup = {k: t for k, t in self.dedup.items() if now - t < 600}

    def watch_status(self) -> list[dict]:
        out = []
        for k in self.cfg["watch"].get("list", []):
            hits = self.heard.lookup(dmr_id=k) if k.isdigit() else self.heard.lookup(call=k)
            e = hits[0] if hits else {}
            out.append({"key": k, "call": e.get("call") or ("" if k.isdigit() else k), "id": e.get("id"),
                        "name": e.get("name", ""), "tg": e.get("tg"), "tg_name": e.get("tg_name", ""),
                        "to": e.get("to_call"), "via": e.get("via", ""), "start": e.get("start"),
                        "active": bool(e.get("active")) and time.time() - float(e.get("start") or 0) < 300,
                        "last_activity": self.watcher.last_activity.get(k)})
        return out

    # ---------------- tila käyttöliittymälle ----------------
    def snapshot(self) -> dict:
        rows = []
        seen = set()
        for tg, s in self.tg_stats.items():
            seen.add(tg)
            rows.append({**s, "name": self.tg_name(tg)})
        for p in self.cfg["talkgroups"]:
            if p.isdigit() and int(p) not in seen:
                rows.append({"tg": int(p), "pattern": p, "name": self.tg_name(p), "count": 0,
                             "airtime": 0, "last": None, "active": None})
        return {
            "type": "snapshot",
            "now": time.time(),
            "lan_pair": self.lan_pair.pending(),       # yhdistämispyynnöt (näytetään vain ohjelman omalla koneella)
            "version": __version__, "date": __date__,
            "ui": {"window": self.ui is not None, "available": desktop.available()},
            "aprsrx": self.aprsrx.snapshot(),
            "station": self.station.snapshot(),
            "ais": self.ais.snapshot(),
            "maps": self.maps.snapshot(full=False),
            "gps": self.gps.snapshot(),
            "backup": self.backups.snapshot(),
            "gpswatch": self.gpswatch.summary(),
            "rxwatch": self.rxwatch.state,
            "wsjtx": self.wsjtx.snapshot(),
            "adsb": self.adsb.snapshot(),
            "acars": self.acars.snapshot(),
            "sdr": self.sdr.snapshot(),
            "winlink": self.winlink.snapshot(),
            "prop": self.prop.snapshot(),
            "hf": self.hf.snapshot(),
            "act": self.act.snapshot(),
            "log": {**self.qso.snapshot(), "pskr": self.pskr.snapshot()},
            "rpt": self.rptmap.snapshot(),
            "openspot": self.openspot.snapshot(),
            "config": self.public_config(),
            "status": self.status,
            "started": self.started,
            "talkgroups": rows,
            "messaging": self.hub.status(),
            "alerts": list(self.watcher.alerts)[:50],
            "quiet": self.quiet.active(),
            "watch_status": self.watch_status(),
            "devices": self.devmon.snapshot(),
            "services": self.services.snapshot(),
            "update": self.updater.snapshot(),
            "checkin": self.checkin.snapshot(),
            "calls": sorted(self.calls, key=lambda c: float(c.get("start") or 0), reverse=True)[:200],
            "data": sorted(self.data, key=lambda c: float(c.get("start") or 0), reverse=True)[:200],
            "paths": {"config": str(self.cfg_path), "calls_csv": str(self.calls_csv),
                      "data_csv": str(self.data_csv), "raw": str(self.raw_log)},
        }

    async def broadcast_loop(self):
        while True:
            await asyncio.sleep(0.5)
            self.housekeeping()
            if not self.dirty or not self.clients:
                continue
            self.dirty = False
            parts = snapshot_parts(self.snapshot())
            for ws in list(self.clients):
                msg, self.ws_sent[ws] = snapshot_message(parts, self.ws_sent.get(ws))
                if msg is None:
                    continue
                try:
                    await send_ws(ws, msg)
                except Exception:  # noqa: BLE001
                    self.clients.discard(ws)
                    self.ws_sent.pop(ws, None)


def normalize_car(new: dict, old: dict) -> dict:
    """Autonäkymän asetukset: enintään 6 pikavastausta (APRS-viestin pituus 67 merkkiä), puheen valinnat."""
    out = {"replies": [], "speak_msgs": True, "speak_talkers": False, "planes": False, "ships": False, "traffic": True, "cq": False,
           "repeaters": False, "size": "m", "aprs_is": False, "trains": False, "roadwx": False, "cams": False, "hotspot": True,
           **(old or {})}
    if "replies" in new:
        reps = new["replies"] if isinstance(new["replies"], list) else []
        out["replies"] = [t for t in (" ".join(str(r or "").split())[:67] for r in reps[:6]) if t]
    for k in ("speak_msgs", "speak_talkers", "planes", "ships", "traffic", "cq", "repeaters", "aprs_is", "trains", "roadwx", "cams",
              "hotspot"):
        if k in new:
            out[k] = bool(new[k])
    if new.get("size") in ("xs", "s", "m", "l"):
        out["size"] = new["size"]
    if out.get("size") not in ("xs", "s", "m", "l"):
        out["size"] = "m"
    return out


WS_CHUNK = int(os.environ.get("BMM_WS_CHUNK", 256 * 1024))     # ympäristömuuttuja vain testaukseen
ALWAYS_SEND = ("type", "now")     # muutosviestissä aina mukana


def snapshot_parts(snap: dict) -> dict[str, str]:
    """Tila osiin: avain → JSON. Osat lasketaan kerran ja jaetaan kaikille selaimille."""
    return {k: json.dumps(v, ensure_ascii=False, default=str) for k, v in snap.items()}


def snapshot_message(parts: dict[str, str], prev: dict[str, str] | None) -> tuple[str | None, dict[str, str]]:
    """Selaimelle lähetettävä viesti: ensimmäisellä kerralla koko tila, sen jälkeen vain muuttuneet osat
    ({"type": "delta", "now": …, muuttuneet}). Selain yhdistää ne edelliseen tilaan. None = ei muutoksia."""
    if prev is None:
        return "{" + ",".join(f"{json.dumps(k)}:{v}" for k, v in parts.items()) + "}", dict(parts)
    changed = [k for k, v in parts.items() if k not in ALWAYS_SEND and prev.get(k) != v]
    if not changed:
        return None, prev
    body = ['"type":"delta"', f'"now":{parts.get("now", "null")}'] + [f"{json.dumps(k)}:{parts[k]}" for k in changed]
    return "{" + ",".join(body) + "}", dict(parts)


async def send_ws(ws, msg: str):
    """Suuri tila osissa: iOS/iPadOS Safarin WebSocket-toteutus ei välttämättä ota vastaan yli 1 Mt:n viestiä.
    Osaviesti: "\x01<tunniste>/<osa>/<osia>|<data>"; selain kokoaa osat ennen JSONin jäsennystä."""
    if len(msg) <= WS_CHUNK:
        await ws.send_str(msg)
        return
    tag = random.randrange(1 << 30)
    parts = [msg[i:i + WS_CHUNK] for i in range(0, len(msg), WS_CHUNK)]
    for i, part in enumerate(parts):
        await ws.send_str(f"\x01{tag}/{i}/{len(parts)}|{part}")


def _iso(ts) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts)))
    except (TypeError, ValueError):
        return ""


# --------------------------------------------------------------------------
# Brandmeister-yhteys
# --------------------------------------------------------------------------
def decode_payload(msg):
    """BM lähettää {'topic': ..., 'payload': '<json-merkkijono>'}; hyväksytään myös muut muodot."""
    if isinstance(msg, (list, tuple)) and msg:
        msg = msg[0]
    payload = msg.get("payload", msg) if isinstance(msg, dict) else msg
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8", "replace")
    if isinstance(payload, str):
        payload = json.loads(payload)
    return payload if isinstance(payload, dict) else None


def bm_retry_delay(n: int) -> int:
    """Odotus n:nnen peräkkäisen epäonnistuneen yhteysyrityksen jälkeen: 10, 20, 40, 80, 120, 120 … s."""
    return min(120, 10 * 2 ** max(0, n - 1))


def bm_thread(mon: Monitor, loop: asyncio.AbstractEventLoop):
    """Sama synkroninen socket.io-asiakas kuin Brandmeisterin virallisessa
    Python-esimerkissä. Ajetaan omassa säikeessään."""
    sio = socketio.Client(reconnection=True, reconnection_delay=2,
                          reconnection_delay_max=30, logger=False, engineio_logger=False,
                          websocket_extra_options=ws_options())
    warned = {"parse": False}
    fails = {"n": 0}      # peräkkäiset epäonnistuneet yhteydet: odotus kasvaa 10 s → 2 min, lokiin vain harvoin

    def call(fn, *a):
        if loop.is_closed():          # ohjelma sulkeutuu: myöhässä tulevat viestit ohitetaan
            return
        try:
            loop.call_soon_threadsafe(fn, *a)
        except RuntimeError:
            pass

    def set_status(**kw):
        mon.status.update(**kw)
        mon.dirty = True

    history: list[dict] = []

    @sio.event
    def connect():
        log.info("Yhdistetty Brandmeisteriin" + (f" ({fails['n']} epäonnistuneen yrityksen jälkeen)" if fails["n"] else ""))
        fails["n"] = 0
        call(lambda: set_status(connected=True, since=time.time(), error=None))
        # Ilman join-viestiä palvelin ei lähetä mitään. "everything" = koko verkko,
        # jota tarvitaan *-hakuihin ja koko verkon dataliikenteeseen.
        history.clear()
        sio.emit("join", "everything")
        sio.emit("searchHouse", {"query": None, "amount": HISTORY_ROWS})

    @sio.on("searchHouseComplete")
    def history_done(*_):
        rows = sorted(history, key=lambda p: float(p.get("Start") or 0))
        history.clear()
        log.info("Historiasta ladattu %d tapahtumaa", len(rows))
        for p in rows:
            call(mon.handle_payload, p, True)

    @sio.event
    def connect_error(data):
        (log.warning if fails["n"] == 0 else log.debug)("Yhteysvirhe: %s", data)
        call(lambda: set_status(connected=False, error=str(data)))

    @sio.event
    def disconnect(*_):
        log.warning("Yhteys Brandmeisteriin katkesi")
        call(lambda: set_status(connected=False))

    def on_any(event, data):
        mon.status["raw"] = mon.status.get("raw", 0) + 1
        mon.status["last_raw_event"] = event
        try:
                p = decode_payload(data)
        except Exception as e:  # noqa: BLE001
            if not warned["parse"]:
                warned["parse"] = True
                log.warning("Tuntematon viestimuoto (%s): %s – %r", event, e, str(data)[:300])
            return
        if p is not None:
            call(mon.handle_payload, p)

    @sio.on("mqtt")
    def on_mqtt(data):
        if isinstance(data, dict) and data.get("topic") == "LH-Startup":
            try:
                p = decode_payload(data)
                if p:
                    history.append(p)
            except Exception:  # noqa: BLE001
                pass
            return
        on_any("mqtt", data)

    @sio.on("*")
    def catch_all(event, data=None):
        if mon.status.get("raw", 0) < 5:
            log.info("Tapahtuma '%s': %s", event, str(data)[:200])
        on_any(event, data)

    while True:
        try:
            sio.connect(BM_URL, socketio_path=LH_PATH, transports=["websocket"], wait_timeout=20)
            sio.wait()
        except Exception as e:  # noqa: BLE001
            fails["n"] += 1
            delay = bm_retry_delay(fails["n"])
            # ilman verkkoa (esim. kentällä) ei täytetä lokia: ensimmäinen virhe ja sitten noin tunnin välein
            (log.warning if fails["n"] == 1 or fails["n"] % 30 == 0 else log.debug)(
                "Yhteysvirhe: %s – yritetään uudelleen %d s päästä (%d. yritys)", e, delay, fails["n"])
            call(lambda e=e: set_status(connected=False, error=str(e)))
            time.sleep(delay)
            continue
        time.sleep(10)


async def bm_loop(mon: Monitor):
    import threading
    loop = asyncio.get_running_loop()
    threading.Thread(target=bm_thread, args=(mon, loop), daemon=True).start()
    while True:
        await asyncio.sleep(3600)


def diagnose(seconds: int = 30):
    """Tulostaa mitä Brandmeisterin palvelimelta oikeasti tulee."""
    import platform
    import engineio
    print(f"{APP_NAME} {__version__} – vianetsintä")
    print(f"Python {platform.python_version()} / {platform.system()} {platform.release()}")
    print(f"python-socketio {getattr(socketio, '__version__', '?')}, "
          f"python-engineio {getattr(engineio, '__version__', '?')}")
    counts: dict[str, int] = {}
    shown = [0]
    sio = socketio.Client(logger=False, engineio_logger=False, websocket_extra_options=ws_options())

    @sio.event
    def connect():
        print(f"[{time.strftime('%H:%M:%S')}] YHDISTETTY, kuunnellaan {seconds} s…")
        sio.emit("join", "everything")

    @sio.event
    def connect_error(data):
        print("YHTEYSVIRHE:", data)

    @sio.event
    def disconnect(*_):
        print("Yhteys katkesi")

    @sio.on("*")
    def any_event(event, data=None):
        counts[event] = counts.get(event, 0) + 1
        if shown[0] < 5:
            shown[0] += 1
            print(f"\n--- tapahtuma '{event}' ---\n{str(data)[:800]}")

    @sio.on("mqtt")
    def mqtt(data):
        any_event("mqtt", data)

    try:
        sio.connect(BM_URL, socketio_path=LH_PATH, transports=["websocket"], wait_timeout=20)
        time.sleep(seconds)
    except Exception as e:  # noqa: BLE001
        print("VIRHE:", repr(e))
    finally:
        try:
            sio.disconnect()
        except Exception:  # noqa: BLE001
            pass
    print("\nYhteenveto:", counts or "EI YHTÄÄN TAPAHTUMAA")


async def demo_loop(mon: Monitor):
    """Tuottaa keksittyä liikennettä käyttöliittymän testaamiseen."""
    mon.status.update(connected=True, since=time.time())
    mon.tg_names.update({244: "Finland", 2441: "Uusimaa", 2442: "Turku", 2443: "Tampere",
                         2449: "Lappi", 91: "Worldwide", 24400: "Finland Chat"})
    users = [("OH2ABC", "Matti", 2440001), ("OH3XYZ", "Pekka", 2440002), ("OH6QQ", "Liisa", 2440003),
             ("OH1TT", "Juha", 2440004), ("DL1AAA", "Hans", 2620001), ("OH8RR", "Anna", 2440005)]
    tgs = [244, 2441, 2442, 2443, 2449, 91, 24400, 3100]
    rpts = [(244101, "OH2RUC"), (244202, "OH3RAA"), (244603, "OH6RAE"), (244804, "OH8RAB"), (244905, "OH9RAA"),
            (244012345, "OH1TT"), (262102, "DB0ABC"), (310203, "W1ABC")]
    me = mon.qso.my_call()
    if me:      # esimerkkiyhteydet lokin kokeilemiseen: vuorottelu TG 244:ssä ja yksityispuhelu
        t = time.time() - 900
        for i, (c, nm, uid) in enumerate([(me, "", 2440999), ("OH2ABC", "Matti", 2440001), (me, "", 2440999),
                                         ("OH2ABC", "Matti", 2440001)]):
            mon.handle_payload({"SessionID": f"dq{i}", "SourceCall": c, "SourceName": nm, "SourceID": uid,
                                "DestinationID": 244, "CallTypes": ["Voice", "Group"], "LinkCall": "OH2RUC",
                                "Start": int(t + i * 60), "Stop": int(t + i * 60 + 40), "Event": "Session-Stop"})
        mon.handle_payload({"SessionID": "dqp", "SourceCall": "OH6QQ", "SourceName": "Liisa", "SourceID": 2440003,
                            "DestinationID": 2440999, "DestinationCall": me, "CallTypes": ["Voice", "Private"],
                            "Start": int(time.time() - 120), "Stop": int(time.time() - 90), "Event": "Session-Stop"})
    mon.heardme.demo_seed()
    n = 0
    while True:
        n += 1
        mon.heardme.demo_tick()
        call, name, uid = random.choice(users)
        start = time.time()
        sid = f"demo-{n}"
        if random.random() < 0.2:
            to = random.choice(users)
            base = {"SessionID": sid, "SourceCall": call, "SourceName": name, "SourceID": uid,
                    "DestinationID": to[2], "DestinationCall": to[0], "CallTypes": ["Data", "Private"],
                    "LinkCall": "OH2RUA", "Start": int(start), "Stop": 0, "DataCount": 3}
            mon.handle_payload({**base, "Event": "Session-Start"})
            await asyncio.sleep(1)
            mon.handle_payload({**base, "Event": "Session-Stop", "Stop": int(time.time())})
            await asyncio.sleep(random.uniform(1, 3))
            continue
        tg = random.choice(tgs)
        ctx, link = random.choice(rpts[:6]) if uid // 10000 == 244 else (rpts[6] if uid // 10000 == 262 else rpts[7])
        base = {"SessionID": sid, "SourceCall": call, "SourceName": name, "SourceID": uid, "ContextID": ctx,
                "DestinationID": tg, "CallTypes": ["Voice", "Group"], "LinkCall": link,
                "Slot": 2, "Start": int(start), "Stop": 0}
        mon.handle_payload({**base, "Event": "Session-Start"})
        dur = random.uniform(1, 12)
        await asyncio.sleep(dur)
        mon.handle_payload({**base, "Event": "Session-Stop", "Stop": int(start + dur)})
        await asyncio.sleep(random.uniform(0.5, 4))


# --------------------------------------------------------------------------
# Web-palvelin
# --------------------------------------------------------------------------
HOSE_URL = "wss://hose.brandmeister.network/spotter/?token=test:test"
REMOTE_KEY = web.RequestKey("remote", bool) if hasattr(web, "RequestKey") else "remote"


def make_app(mon: Monitor) -> web.Application:
    @web.middleware
    async def lan_guard(request, handler):
        """Lähiverkkoportin pyynnöt: kirjautuminen, aina kielletyt toiminnot, Vain katselu -tila, Origin-tarkistus."""
        sock = request.transport.get_extra_info("sockname") if request.transport else None
        remote = bool((mon.lan_site is not None or mon.lan_tls_site is not None) and sock and mon.local_port
                      and sock[1] != mon.local_port)
        request[REMOTE_KEY] = remote
        if not lanmod.host_allowed(request.headers.get("Host")):
            log.warning("Pyyntö hylätty: tuntematon Host-nimi %r", request.headers.get("Host", "")[:80])
            return web.Response(status=421, text="Misdirected request")
        if not remote:
            return await handler(request)
        path, method = request.path, request.method
        if mon.lan_tls_site is not None and not request.secure and path != lanmod.CA_PATH:
            # HTTPS päällä: salaamaton lähiverkkoportti vain ohjaa salattuun (ja jakaa varmentajan asennettavaksi)
            if method in ("GET", "HEAD"):
                host = request.host.rsplit(":", 1)[0] if not request.host.endswith("]") else request.host
                raise web.HTTPFound(f"https://{host}:{mon.lan_tls_state['port']}{request.path_qs}")
            return web.json_response({"ok": False, "error": tr("Käytä salattua osoitetta (https)")}, status=403)
        if path.startswith("/static/") or path in lanmod.REMOTE_PUBLIC:
            return await handler(request)
        token = request.cookies.get(lanmod.COOKIE)
        if not mon.lan.check(token):
            if path in ("/", "/car") and method == "GET":
                raise web.HTTPFound("/login" + ("?next=car" if path == "/car" else ""))
            return web.json_response({"ok": False, "error": tr("Kirjaudu sisään")}, status=401)
        if path in ("/", "/car") and method == "GET":    # sivun latauksessa eväste uusitaan (liukuva voimassaolo)
            fresh = mon.lan.renew(token)
            if fresh:
                resp = await handler(request)
                resp.set_cookie(lanmod.COOKIE, fresh, max_age=lanmod.SESSION_DAYS * 86400, httponly=True,
                                samesite="Strict", path="/", secure=request.secure)
                return resp
        if method not in ("GET", "HEAD"):
            origin = request.headers.get("Origin")
            if origin and origin.split("://", 1)[-1] != request.host:
                return web.json_response({"ok": False, "error": tr("Kielletty")}, status=403)
        deny = (path, method) in lanmod.REMOTE_DENY or \
            (mon.cfg["lan"]["mode"] == "view" and method not in ("GET", "HEAD") and path != "/api/lan/logout"
             and not path.startswith("/api/push/")       # oman laitteen ilmoitukset myös Vain katselu -tilassa
             and path not in ("/api/activations/ref", "/api/aprs/preview", "/api/car/pos"))   # vain luku / laitteen sijainti
        if deny:
            return web.json_response({"ok": False, "error": tr("Tämä toiminto on käytettävissä vain ohjelman omalla koneella.")},
                                     status=403)
        return await handler(request)

    async def no_stale_page(request, response):
        """Sivu ja sen skriptit aina tuoreina: päivityksen jälkeen selain (esim. iPadin Safari) ei saa yhdistellä
        uutta sivua ja vanhoja välimuistissa olevia skriptejä. Karttatiilet saavat jäädä välimuistiin."""
        if request.path in ("/", "/car", "/login") or request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"

    app = web.Application(middlewares=[lan_guard], client_max_size=24 * 1024 * 1024)   # ADIF-tuonti
    app.on_response_prepare.append(no_stale_page)

    index_cache: dict = {}

    async def index(_):
        """Sivu muistista; skripti- ja tyylitiedostoihin versio (?v=…), jotta selain ei käytä vanhaa
        (mahdollisesti rikki tullutta) kopiota välimuistista päivityksen jälkeen."""
        f = STATIC_DIR / "index.html"
        mt = f.stat().st_mtime
        if index_cache.get("mt") != mt:
            html = f.read_text(encoding="utf-8")
            html = re.sub(r'((?:src|href)="/static/[^"?#]+\.(?:js|css))"', rf'\1?v={__version__}"', html)
            html = html.replace("__BMM_VERSION__", __version__)
            index_cache.update(mt=mt, body=html.encode("utf-8"))
        lang = (mon.cfg.get("language") or "").encode("ascii", "ignore")[:5]
        return web.Response(body=index_cache["body"].replace(b"__BMM_LANG__", lang), content_type="text/html", charset="utf-8")

    async def app_js(_):
        """Pääskripti yhtenä tiedostona (osat static/js/*.js), ks. webui.py."""
        from .webui import app_js as build
        return web.Response(body=await asyncio.to_thread(build), content_type="text/javascript", charset="utf-8")

    async def car_page(request):
        """Autonäkymä: sama sivu omalla osoitteellaan ja omalla sovellusluettelolla (Koti-valikon kuvake avaa /car)."""
        r = await index(request)
        r.body = r.body.replace(b'href="/static/manifest.webmanifest"', b'href="/static/manifest-car.webmanifest"')
        return r

    async def ws_handler(request):
        remote = request.get(REMOTE_KEY)
        if remote:
            log.info("Lähiverkko: WebSocket %s (%s)", request.remote, request.headers.get("User-Agent", "")[:80])
        ws = web.WebSocketResponse(heartbeat=30)
        await ws.prepare(request)
        msg, mon.ws_sent[ws] = snapshot_message(snapshot_parts(mon.snapshot()), None)
        mon.clients.add(ws)
        try:
            await send_ws(ws, msg)
            async for _ in ws:
                pass
        finally:
            mon.clients.discard(ws)
            mon.ws_sent.pop(ws, None)
            if remote:
                log.info("Lähiverkko: WebSocket suljettu %s", request.remote)
        return ws

    hose_relays: set = set()

    async def hose_relay(request):
        """Hoseline-kuuntelun välitys ohjelman kautta: selain → /ws/hose → wss://hose.brandmeister.network.
        Osa selaimista (iPadin Safari) ei saa suoraa yhteyttä Hoselineen; välitys kulkee samaa yhteyttä
        kuin sivu (myös https/wss lähiverkossa). Viestit välitetään sellaisenaan (MessagePack)."""
        if len(hose_relays) >= 8:
            return web.Response(status=429, text="too many listeners")
        ws = web.WebSocketResponse(heartbeat=30, protocols=("spotter",), max_msg_size=1 << 20)
        await ws.prepare(request)
        hose_relays.add(ws)
        log.info("Kuuntelu välitetään ohjelman kautta (%s%s)", request.remote, ", lähiverkko" if request.get(REMOTE_KEY) else "")
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=15),
                                             connector=aiohttp.TCPConnector(ssl=client_ssl_context())) as s, \
                    s.ws_connect(HOSE_URL, protocols=("spotter",), heartbeat=30, max_msg_size=1 << 20) as up:

                async def down():
                    async for m in up:
                        if m.type == aiohttp.WSMsgType.BINARY:
                            await ws.send_bytes(m.data)
                        elif m.type == aiohttp.WSMsgType.TEXT:
                            await ws.send_str(m.data)
                        elif m.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.ERROR):
                            break
                    await ws.close()

                t = asyncio.create_task(down())
                try:
                    async for m in ws:
                        if m.type == aiohttp.WSMsgType.BINARY:
                            await up.send_bytes(m.data)
                        elif m.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.ERROR):
                            break
                finally:
                    t.cancel()
        except Exception as e:  # noqa: BLE001
            log.warning("Kuuntelun välitys: Hoseline-yhteys epäonnistui: %s", friendly_error(e))
            if not ws.closed:
                await ws.close(code=1011, message=b"hoseline unreachable")
        finally:
            hose_relays.discard(ws)
        return ws

    def alert_text(a: dict) -> tuple[str, str]:
        """Hälytyksen otsikko ja teksti (sama kuin sivun alertText) push-ilmoitukseen."""
        k = a.get("kind")
        if k == "aprs":
            return tr("APRS-viesti: {c}", c=a.get("from") or ""), ""
        if k == "palvelu":
            return str(a.get("title") or ""), str(a.get("body") or "")
        if k == "laite_pois":
            return tr("Laite {call} pois verkosta", call=a.get("call")), f"ID {a.get('id')}" + (f" · {a['via']}" if a.get("via") else "")
        if k == "laite_ok":
            return tr("Laite {call} palasi verkkoon", call=a.get("call")), f"ID {a.get('id')}"
        who = str(a.get("call") or "") + (f" ({a['name']})" if a.get("name") else "")
        where = (f"TG {a['tg']}" + (f" {a['tg_name']}" if a.get("tg_name") else "")) if a.get("tg") else "→ " + str(a.get("to") or "")
        return tr("{who} aktiivinen", who=who), where + (f" · {a['via']}" if a.get("via") else "")

    mon.alert_text = alert_text

    async def push_info(request):
        ep = request.query.get("endpoint", "")
        mine = mon.push.find(ep) if ep else None
        return web.json_response({"ok": True, "key": mon.push.public_key(), "subs": mon.push.public(),
                                  "mine": mine["id"] if mine else ""})

    async def push_subscribe(request):
        b = await request.json()
        name = str(b.get("name") or "").strip() or device_name(request.headers.get("User-Agent", ""))
        try:
            s = mon.push.subscribe(b.get("sub") or {}, name, b.get("alerts", True), b.get("msgs", True))
        except (ValueError, TypeError, KeyError) as e:
            msg = {"tuntematon push-palvelu": "Tuntematon push-palvelu"}.get(str(e), "Virheellinen tilaus")
            return web.json_response({"ok": False, "error": tr(msg)}, status=400)
        return web.json_response({"ok": True, "id": s["id"], "subs": mon.push.public()})

    async def push_update(request):
        b = await request.json()
        ok = mon.push.update(str(b.get("id", "")), **{k: b[k] for k in ("alerts", "msgs", "name") if k in b})
        return web.json_response({"ok": ok, "subs": mon.push.public()})

    async def push_remove(request):
        b = await request.json()
        mon.push.remove(str(b.get("id", "")), str(b.get("endpoint", "")))
        return web.json_response({"ok": True, "subs": mon.push.public()})

    async def push_test(request):
        b = await request.json()
        sid = str(b.get("id", ""))
        if not any(s["id"] == sid for s in mon.push.subs):
            return web.json_response({"ok": False, "error": tr("Virheellinen tilaus")}, status=404)
        n = await mon.push.send({"title": tr("Testi-ilmoitus"), "body": tr("Ilmoitukset toimivat tällä laitteella."),
                                 "tag": "test"}, only=sid, urgency="high")
        s = next((x for x in mon.push.subs if x["id"] == sid), None)
        return web.json_response({"ok": n > 0, "error": (s or {}).get("last_err", ""), "subs": mon.push.public()})

    async def service_worker(_):
        return web.FileResponse(STATIC_DIR / "sw.js", headers={"Content-Type": "text/javascript; charset=utf-8",
                                                           "Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})

    async def act_ref(request):
        """Lokikirjaukseen: käynnissä olevan POTA/WWFF-aktivoinnin kohde kutsun ja bandin mukaan."""
        try:
            body = await request.json()
        except (ValueError, TypeError):
            body = {}
        body = body if isinstance(body, dict) else {}
        call = str(body.get("call") or "").upper()[:20]
        band = str(body.get("band") or "")[:6]
        out = {"ok": True, "ref": mon.act.find_ref(call, band) if call else None,
               "jota": in_jota(time.time()) and bool(mon.cfg["activations"].get("jota_log"))}
        # lokiin kirjattaessa: kutsun DXCC-maa (uusi maa / uusi kaista) ja kilpailun tupla
        if call and CALL_RE.match(call):
            from .awards import is_new
            try:
                qid = int(body.get("id") or 0) or None
            except (TypeError, ValueError):
                qid = None
            out["dxcc"] = is_new(mon.qso.db, call, band)
            d = mon.qso.dupe(call, band, str(body.get("mode") or ""), qid)
            out["dupe"] = {"start": d["start"], "band": d["band"]} if d else None
        cc = mon.qso.contest_cfg
        if cc.get("on") and cc.get("id"):
            from .contest import sent_exchange
            out["contest"] = {"id": cc["id"], "stx": sent_exchange(cc)}
        return web.json_response(out)

    async def act_selfspot(request):
        """Oma aktivointi-ilmoitus suoraan POTAan tai WWFF:ään (käyttäjän lähettämä; Vain katselu -tila estää)."""
        try:
            body = await request.json()
        except (ValueError, TypeError):
            body = {}
        body = body if isinstance(body, dict) else {}
        try:
            if body.get("kind") == "agenda":        # suunniteltu WWFF-aktivointi
                from .activations import wwff_agenda_body
                args = (mon.qso.my_call() or ("OH0DEMO" if mon.demo else ""), body.get("ref"), body.get("start"), body.get("end"),
                        body.get("band") or "", body.get("mode") or "", body.get("comment") or "", body.get("pin") or "")
                if mon.demo:
                    ag = wwff_agenda_body(*args)
                    ag.pop("dryrun", None)
                    return web.json_response({"ok": True, "demo": True, "agenda": ag, "park": {"ref": ag["reference"], "name": "Demo"}})
                res = await mon.act.wwff_agenda(*args, test=bool(body.get("test")))
                return web.json_response({"ok": True, **res})
            prog = "wwff" if body.get("prog") == "wwff" else "pota"
            if mon.demo:            # demossa ei lähetetä mitään: tarkistus ja esikatselu
                from .activations import pota_spot_body, wwff_spot_body
                build = wwff_spot_body if prog == "wwff" else pota_spot_body
                spot = build(mon.qso.my_call() or "OH0DEMO", body.get("ref"), body.get("mhz"), body.get("mode"),
                             body.get("comment") or "")
                spot.setdefault("frequency", f"{spot.get('frequency_khz', 0):g}")
                return web.json_response({"ok": True, "demo": True, "spot": spot, "park": {"ref": spot["reference"], "name": "Demo"}})
            res = await mon.act.self_spot(mon.qso.my_call(), body.get("ref"), body.get("mhz"), body.get("mode"),
                                          body.get("comment") or "", prog=prog, test=bool(body.get("test")))
        except (ValueError, RuntimeError) as e:
            return web.json_response({"ok": False, "error": str(e)})
        return web.json_response({"ok": True, **res})

    # ---------- aktivointiavustaja ----------
    def _assist_pos():
        """GPS-sijainti, muuten kotisijainti. → (lat, lon, lähde) tai None."""
        pos = mon.gps.position() if getattr(mon, "gps", None) else None
        if pos:
            return pos["lat"], pos["lon"], "gps"
        h = mon.act.home()
        return (h[0], h[1], "home") if h else None

    def _assist_state(radius=None) -> dict:
        from .actassist import active, counts, normalize_mine
        mine = normalize_mine({"radius": radius} if radius else {}, mon.cfg["activations"].get("mine") or {})
        p = _assist_pos()
        near = mon.act.dir.nearby(p[0], p[1], mine["radius"]) if p else {"pota": [], "wwff": []}
        hz, mode = mon.station.rig_now()
        return {"ok": True, "mine": mine, "active": active(mine),
                "pos": {"lat": round(p[0], 5), "lon": round(p[1], 5), "src": p[2],
                        "cc": mon.act.countries.at(p[0], p[1])} if p else None,
                "home_cc": mon.act.home_cc(), "near": near, "dir": mon.act.dir.info(),
                "counts": counts(mon.qso.db, mine) if active(mine) else {},
                "rig": {"mhz": round(hz / 1e6, 4) if hz else None, "mode": mode or ""},
                "call": mon.qso.my_call(), "aprs_call": mon.station.beacon_call(),
                "aprs_route": mon.station.beacon.get("route") or "rf", "wwff_direct": bool(mon.act.wwff_key()[0])}

    async def _body(request) -> dict:
        try:
            b = await request.json()
        except (ValueError, TypeError):
            b = {}
        return b if isinstance(b, dict) else {}

    async def assist_get(request):
        return web.json_response(_assist_state(request.query.get("radius") or None))

    async def assist_update(request):
        p = _assist_pos()
        ccs = [c for c in ((mon.act.countries.at(p[0], p[1]) if p else ""), mon.act.home_cc()) if c]
        if not ccs:
            return web.json_response({"ok": False, "error": tr("Sijainti puuttuu: kytke GPS tai aseta kotisijainti")})
        from .activations import UA
        try:
            res = await mon.act.dir.update(ccs, UA, force=bool((await _body(request)).get("force")))
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)})
        return web.json_response({**_assist_state(), "result": res})

    def _assist_object(mine: dict, kill: bool = False) -> str | None:
        """APRS-objekti kohteesta, taajuudesta ja moodista (majakan reitillä: radio, APRS-IS tai molemmat)."""
        from .actassist import aprs_object, object_comment
        name = mine.get("obj") if kill else (mine.get("pota") or mine.get("wwff") or mine.get("sota"))
        if not name:
            return None
        p = _assist_pos()                       # GPS ensin, sitten kohteen piste luettelosta, viimeisenä koti
        if not p or p[2] != "gps":
            ref = next((r for r in (mon.act.dir.find(g, mine.get(g)) for g in ("pota", "wwff") if mine.get(g)) if r), None)
            p = (ref[2], ref[3], "ref") if ref else p
        lat, lon = (p[0], p[1]) if p else (None, None)
        if lat is None:
            raise ValueError(tr("Sijainti puuttuu: kytke GPS tai aseta kotisijainti"))
        call = mon.station.beacon_call()
        if not call or not CALL_RE.match(call):
            raise ValueError(tr("Aseta majakan kutsu tai APRS-IS-tunnus"))
        info = aprs_object(name, lat, lon, object_comment(mine, mon.qso.my_call() or call), kill=kill)
        if mon.demo:
            return tr("demo: {x}", x=info)
        sent, errors = mon.station._send(call, info)
        if not sent:
            raise ConnectionError("; ".join(errors) or tr("APRS-objektia ei lähetetty"))
        log.info("Aktivointi: APRS-objekti %s (%s): %s", call, ", ".join(sent), info)
        return ", ".join(sent)

    async def assist_start(request):
        """Aloittaa (tai päivittää) oman aktivoinnin: kohteet, taajuus ja moodi. Loki täyttää omat kohteet tästä."""
        from .actassist import active, normalize_mine
        b = await _body(request)
        try:
            old = mon.cfg["activations"].get("mine") or {}
            mine = normalize_mine(b, old)
            if not (mine["pota"] or mine["wwff"] or mine["sota"]):
                raise ValueError(tr("Valitse vähintään yksi kohde"))
            if not active(old) or b.get("restart"):
                mine["start"] = time.time()
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)})
        mon.cfg["activations"] = {**mon.cfg["activations"], "mine": mine}
        mon.save_config()
        mon.dirty = True
        return web.json_response(_assist_state())

    async def assist_stop(request):
        from .actassist import DEFAULT_MINE, normalize_mine
        mine = normalize_mine({}, mon.cfg["activations"].get("mine") or {})
        note = None
        if mine.get("obj"):
            try:
                _assist_object(mine, kill=True)          # objekti pois APRS-kartoilta
            except (ValueError, ConnectionError, OSError) as e:
                note = str(e)
        keep = {k: mine[k] for k in ("mhz", "mode", "aprs", "radius")}
        mon.cfg["activations"] = {**mon.cfg["activations"], "mine": {**DEFAULT_MINE, **keep}}
        mon.save_config()
        mon.dirty = True
        return web.json_response({**_assist_state(), "note": note})

    async def assist_announce(request):
        """Yksi painallus: oma ilmoitus POTAan ja WWFF:ään sekä APRS-objekti. Kukin kohde raportoidaan erikseen."""
        from .actassist import active, normalize_mine
        b = await _body(request)
        try:
            mine = normalize_mine({k: b[k] for k in ("mhz", "mode") if k in b}, mon.cfg["activations"].get("mine") or {})
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)})
        if not active(mine):
            return web.json_response({"ok": False, "error": tr("Aloita aktivointi ensin")})
        targets = [t for t in (b.get("targets") or ["pota", "wwff", "aprs"]) if t in ("pota", "wwff", "aprs")]
        call = mon.qso.my_call() or ("OH0DEMO" if mon.demo else "")
        res: dict = {}
        test = bool(b.get("test"))
        spot_targets = [t for t in ("pota", "wwff") if t in targets and mine.get(t)]
        if spot_targets:
            if not call:
                res["error"] = tr("Aseta oma kutsu lokin asetuksiin")
            elif mon.demo:
                res.update({t: {"ok": True, "demo": True} for t in spot_targets})
            else:
                try:
                    res.update(await mon.act.announce(call, mine, spot_targets, str(b.get("comment") or "")[:40], test=test))
                except ValueError as e:
                    res["error"] = str(e)
        if "aprs" in targets and mine.get("aprs") and not test:
            try:
                via = _assist_object(mine)
                res["aprs"] = {"ok": True, "via": via}
                mine["obj"] = (mine.get("pota") or mine.get("wwff") or mine.get("sota"))[:9]
            except (ValueError, ConnectionError, OSError) as e:
                res["aprs"] = {"ok": False, "error": str(e)}
        mon.cfg["activations"] = {**mon.cfg["activations"], "mine": mine}
        mon.save_config()
        return web.json_response({**_assist_state(), "result": res})

    async def act_park(request):
        """POTA- tai WWFF-kohteen nimi lomakkeelle (tarkistus ennen ilmoitusta)."""
        ref = str(request.query.get("ref", "")).strip().upper()[:12]
        prog = "wwff" if request.query.get("prog") == "wwff" else "pota"
        try:
            info = await mon.act.ref_info(prog, ref)
        except Exception as e:  # noqa: BLE001
            from .messaging import friendly_error
            return web.json_response({"ok": False, "error": friendly_error(e)})
        return web.json_response({"ok": True, "park": info})

    async def snapshot_http(_):
        """Sama tila kuin WebSocketissa – varatie selaimille, joissa WebSocket ei aukea."""
        return web.Response(text=json.dumps(mon.snapshot(), ensure_ascii=False, default=str), content_type="application/json")

    client_log_t: list = []

    async def client_log(request):
        """Selaimen virheet ja yhteystapahtumat ohjelman lokiin (vianetsintä etälaitteilla)."""
        now = time.time()
        client_log_t[:] = [t for t in client_log_t if now - t < 60]
        if len(client_log_t) < 30:
            client_log_t.append(now)
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                body = {}
            log.info("Selain %s%s: %s", request.remote, " (lähiverkko)" if request.get(REMOTE_KEY) else "",
                     str(body.get("msg", ""))[:500])
        return web.json_response({"ok": True})

    async def get_config(_):
        return web.json_response(mon.public_config())

    async def post_config(request):
        try:
            body = await request.json()
            if request.get(REMOTE_KEY) and (any(k in body for k in lanmod.CONFIG_DENY) or
                                          lanmod.has_secret_change(body, [f for f, _ in QSO_SECRETS.values()])):
                return web.json_response({"ok": False, "error": tr("Avaimia ja salasanoja voi muuttaa vain ohjelman omalla koneella.")},
                                         status=403)
            if request.get(REMOTE_KEY) and lanmod.has_address_change(body, mon.cfg):
                return web.json_response({"ok": False, "error": tr("Palvelin- ja syöteosoitteita voi muuttaa vain ohjelman omalla koneella.")},
                                         status=403)
            body.pop("lan", None)               # lähiverkkoasetukset vain /api/lan-kautta
            mon.update_config(body)
            return web.json_response({"ok": True, "config": mon.public_config()})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def config_backup(_):
        data = mon.backup()
        name = time.strftime("monitor-for-amateur-radio-asetukset-%Y%m%d.json")
        return web.Response(text=json.dumps(data, indent=2, ensure_ascii=False), content_type="application/json",
                            headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})

    async def config_restore(request):
        try:
            data = await request.json()
            res = mon.restore(data)
            return web.json_response({"ok": True, **res, "config": mon.public_config()})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def backup_list(_):
        return web.json_response({"ok": True, "items": await in_thread(mon.backups.items), **mon.backups.snapshot(), "dir": str(mon.backups.dir),
                                  "now": mon.qso.count()}, headers={"Cache-Control": "no-store"})

    async def backup_do(request):
        """op = make (heti), log (palauta loki), settings (palauta asetukset)."""
        try:
            b = await request.json()
            op, name = b.get("op"), b.get("name") or ""
            if op == "make":
                p = await mon.backups.make(force=True)
                return web.json_response({"ok": True, "name": p.name if p else ""})
            if op == "log":
                return web.json_response({"ok": True, "qsos": await mon.backups.restore_log(name)})
            if op == "seen":                         # ilmoitus rikkinäisestä tiedostosta on luettu
                if mon.cfg.pop("rescued", None):
                    mon.save_config()
                    mon.dirty = True
                return web.json_response({"ok": True, "config": mon.public_config()})
            if op == "settings":
                return web.json_response({"ok": True, **mon.restore(await in_thread(mon.backups.settings, name)), "config": mon.public_config()})
            raise ValueError(tr("Virheellinen valinta"))
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def backup_file(request):
        """Kopio ladattavaksi ilman avaimia ja salasanoja."""
        try:
            p = mon.backups.path(request.query.get("name", ""))
            data = await in_thread(mon.backups.public, p)
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=404)
        return web.Response(body=data, content_type="application/zip",
                            headers={"Content-Disposition": f'attachment; filename="{p.name}"', "Cache-Control": "no-store"})

    async def backup_import(request):
        try:
            return web.json_response({"ok": True, "name": await in_thread(mon.backups.add_file, await request.read())})
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def clear(_):
        mon.calls.clear()
        mon.data.clear()
        mon.data_index.clear()
        for s in mon.tg_stats.values():
            s.update(count=0, airtime=0.0, last=None)
        mon.dirty = True
        return web.json_response({"ok": True})

    async def test_message(request):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        text = (body.get("text") or "").strip() or tr("Monitor for Amateur Radio: testiviesti {t}", t=time.strftime("%H:%M"))
        m = mon.cfg["messaging"]
        if not m.get("enabled"):
            return web.json_response({"ok": False, "error": tr("APRS-IS-lähetys on pois päältä (APRS → Asetukset → Radio ja yhteydet → APRS-IS-yhteys)")}, status=400)
        if not m.get("recipients"):
            return web.json_response({"ok": False, "error": tr("Vastaanottajia ei ole määritetty")}, status=400)
        mon.hub.announce("", text, source="testi")
        return web.json_response({"ok": True})

    async def check_feeds(_):
        mon.hub.feeds.wake.set()
        return web.json_response({"ok": True})

    async def preview_feed(request):
        url = request.query.get("url", "")
        try:
            title, items = await mon.hub.feeds.fetch(url)
            return web.json_response({"ok": True, "title": title, "items": items[:5]})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": friendly_error(e)}, status=400)

    async def fb_bundle(request):
        """Palautepaketti ladattavaksi (käyttäjä voi tarkistaa sisällön)."""
        data, _names = await in_thread(feedback.build_bundle, mon, request.query.get("message", ""), request.query.get("logs") == "1")
        name = feedback.bundle_name(request.query.get("call", ""))
        return web.Response(body=data, content_type="application/zip",
                            headers={"Content-Disposition": f'attachment; filename="{name}"'})

    async def fb_info(request):
        _data, names = await in_thread(feedback.build_bundle, mon, "", request.query.get("logs") == "1")
        call = mon.cfg["devices"].get("my_call") or (mon.cfg["messaging"].get("login") or "").split("-")[0]
        return web.json_response({"files": names, "size": len(_data), "call": call,
                                  "enabled": bool(mon.cfg.get("feedback_url") or feedback.FEEDBACK_URL)})

    async def fb_send(request):
        b = await request.json()
        msg = str(b.get("message") or "").strip()
        if not msg:
            return web.json_response({"ok": False, "error": tr("Kirjoita viesti")}, status=400)
        url = mon.cfg.get("feedback_url") or feedback.FEEDBACK_URL
        if not url:
            return web.json_response({"ok": False, "error": tr("Palautteen lähetys ei ole vielä käytössä – tallenna paketti ja lähetä se itse.")}, status=400)
        call = str(b.get("call") or "").strip().upper()
        data, names = await in_thread(feedback.build_bundle, mon, msg, bool(b.get("logs")))
        name = feedback.bundle_name(call)
        try:
            await feedback.send(url, feedback.payload(msg, call, str(b.get("email") or "").strip(), data, name))
        except RuntimeError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=502)
        log.info("Palaute lähetetty (%s, %d tavua, %s)", name, len(data), ", ".join(names))
        return web.json_response({"ok": True, "name": name})

    async def sat_map(request):
        """Satelliitit-välilehden kartta: lasketaan pyydettäessä (sivu kysyy muutaman sekunnin välein)."""
        svc = mon.services.services["satellites"]
        data = await in_thread(svc.map_data)
        return web.json_response(data)

    async def ma_area_list(request):
        """MeteoAlarm-maan alueet (nimi ja EMMA_ID) syötteestä alueen valintaa varten."""
        country = request.query.get("country", "")
        if country not in MA_COUNTRIES:
            return web.json_response({"ok": False, "error": tr("Tuntematon maa: {c}", c=country)}, status=400)
        try:
            items = [w for w in parse_meteoalarm(await fetch_text(MA_FEED.format(country), 60))
                     if not w["expires"] or w["expires"] > time.time()]          # listalle vain voimassa olevien alueet
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": friendly_error(e)}, status=502)
        areas = ma_areas(items)
        return web.json_response({"ok": True, "areas": areas, "warnings": len(items)})

    async def station(request):
        q = (request.query.get("q") or "").strip().upper().split("-")[0]
        if not q:
            return web.json_response({"ok": False, "error": tr("Anna kutsu tai DMR-ID")}, status=400)
        is_id = q.isdigit()
        out = {"ok": True, "q": q, "registry": [], "devices": [], "heard": [], "errors": []}
        call = q
        try:
            if is_id:
                r = await mon.api.registry(int(q))
                if r:
                    out["registry"] = [r] if isinstance(r, dict) else list(r)
                    call = (out["registry"][0].get("Call") or "").upper() or q
            if not is_id or call != q:
                out["registry"] = out["registry"] or await mon.api.registry_by_call(call)
        except Exception as e:  # noqa: BLE001
            out["errors"].append(tr("Rekisteri: {e}", e=friendly_error(e)))
        try:
            if not call.isdigit():
                out["devices"] = await mon.api.devices_by_call(call)
        except Exception as e:  # noqa: BLE001
            out["errors"].append(tr("Laitteet: {e}", e=friendly_error(e)))
        ids = {int(r.get("ID")) for r in out["registry"] if str(r.get("ID", "")).isdigit()}
        if is_id:
            ids.add(int(q))
        heard = []
        for i in ids:
            heard += mon.heard.lookup(dmr_id=i)
        if not call.isdigit():
            heard += [e for e in mon.heard.lookup(call=call) if e not in heard]
        out["heard"] = sorted(heard, key=lambda e: -float(e.get("start") or 0))[:10]
        out["call"] = call
        out["local_calls"] = [c for c in list(mon.stats.calls)[-5000:] if (c["call"] or "").upper() == call][-10:][::-1]
        out["watched"] = call in mon.cfg["watch"]["list"] or q in mon.cfg["watch"]["list"]
        return web.json_response(out, dumps=lambda o: json.dumps(o, default=str))

    async def stats(request):
        try:
            hours = int(request.query.get("hours") or 24)
            tg = request.query.get("tg")
            tg = int(tg) if tg else None
        except ValueError:
            return web.json_response({"ok": False, "error": tr("Virheellinen parametri")}, status=400)
        hours = max(1, min(24 * 14, hours))
        return web.json_response({"ok": True, **mon.stats.compute(hours, tg)}, dumps=lambda o: json.dumps(o, default=str))

    async def stats_bm(request):
        try:
            tg = int(request.query.get("tg") or 0)
        except ValueError:
            tg = 0
        if tg <= 0:
            return web.json_response({"ok": False, "error": tr("Anna puheryhmä")}, status=400)
        hit = mon.stats.bm_cache.get(str(tg))
        if hit and time.time() - hit[0] < 300:
            users = hit[1]
        else:
            try:
                users = await in_thread(bm_user_history, [tg], timeout=45)
            except Exception as e:  # noqa: BLE001
                return web.json_response({"ok": False, "error": friendly_error(e)}, status=502)
            mon.stats.bm_cache[str(tg)] = (time.time(), users)
        users = sorted(users, key=lambda u: -u["count"])
        return web.json_response({"ok": True, "tg": tg, "name": mon.tg_name(tg), "total_users": len(users),
                                  "total_calls": sum(u["count"] for u in users),
                                  "oldest": min((u["last"] for u in users), default=None), "users": users[:25]})

    async def device_action(request):
        try:
            b = await request.json()
            dev = int(b["id"])
            if dev not in mon.devmon.ids():
                raise ValueError(tr("Laite ei ole seurattavien listalla"))
            act = b.get("action")
            slot = int(b.get("slot", 0))
            if act == "add":
                r = await mon.api.add_static(dev, slot, int(b["tg"]))
            elif act == "delete":
                r = await mon.api.delete_static(dev, slot, int(b["tg"]))
            elif act == "drop_dynamic":
                r = await mon.api.drop_dynamic(dev, slot)
            elif act == "drop_call":
                r = await mon.api.drop_call(dev, slot)
            elif act == "reset":
                r = await mon.api.reset_connection(dev)
            else:
                raise ValueError(tr("Tuntematon toiminto"))
            await asyncio.sleep(1)
            mon.devmon.wake.set()
            return web.json_response({"ok": True, "result": r}, dumps=lambda o: json.dumps(o, default=str))
        except BMApiError as e:
            if e.status == 403:   # 401 = avain hylätty kokonaan, 403 = laite ei kuulu tilille
                # Brandmeister ei salli: ei oma laite -> hallintatyökalut piiloon tästä laitteesta
                for d in mon.cfg["devices"]["list"]:
                    if d["id"] == dev:
                        d["own"] = False
                mon.save_config()
                return web.json_response({"ok": False, "not_own": True, "error": tr(
                    "Brandmeister ei salli tätä toimintoa tälle laitteelle, joten se ei ole tämän API-avaimen tilin laite. "
                    "Hallintatyökalut piilotettiin; ne saa takaisin valinnalla Oma laite.")}, status=403)
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": friendly_error(e)}, status=400)

    async def devices_refresh(_):
        mon.api.invalidate("/device/")
        mon.devmon.wake.set()
        return web.json_response({"ok": True})

    async def device_lookup(request):
        call = (request.query.get("call") or "").strip().upper()
        try:
            return web.json_response({"ok": True, "devices": await mon.api.devices_by_call(call)},
                                     dumps=lambda o: json.dumps(o, default=str))
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": friendly_error(e)}, status=400)

    async def test_alert(_):
        mon.watcher.seq += 1
        mon.watcher.alerts.appendleft({"seq": mon.watcher.seq, "time": time.time(), "kind": "testi", "call": "TESTI",
                                       "name": tr("Testihälytys"), "id": 0, "tg": 91, "tg_name": mon.tg_name(91), "via": ""})
        mon.touch()
        return web.json_response({"ok": True})

    async def checkin_action(req):
        try:
            body = await req.json()
            ci, action = mon.checkin, body.get("action")
            if req.get(REMOTE_KEY) and action in ("sheet_connect", "sheet_disconnect"):
                return web.json_response({"ok": False, "error": tr("Tämä toiminto on käytettävissä vain ohjelman omalla koneella.")},
                                         status=403)
            if action == "start":
                await ci.a_start(body.get("tg"), body.get("round"), body.get("date", ""), body.get("operator", ""))
            elif action == "stop":
                ci.stop()
            elif action == "log":
                await ci.a_log(body.get("call", ""))
            elif action == "unlog":
                await ci.a_unlog(body.get("call", ""))
            elif action == "edit":
                await ci.a_edit(body.get("call", ""), body.get("field", ""), body.get("value", ""))
            elif action == "sheet_connect":
                await ci.connect_sheet(body.get("url", ""), body.get("code", ""), allow_test=bool(os.environ.get("BMM_SHEET_TEST")))
            elif action == "sheet_disconnect":
                ci.disconnect_sheet()
            elif action == "sheet_sync":
                if ci.sheet and ci.s["active"]:
                    await ci._remote("list", {})
            elif action == "copied":
                ci.mark_copied(body.get("upto", 0))
            else:
                raise ValueError(tr("Tuntematon toiminto"))
            return web.json_response({"ok": True, "checkin": ci.snapshot()})
        except (ValueError, SheetError) as e:
            return web.json_response({"ok": False, "error": str(e), "checkin": mon.checkin.snapshot()}, status=400)

    async def checkin_export(req):
        fmt = req.query.get("fmt", "tsv")
        since = int(req.query.get("since", "0") or 0)
        text = mon.checkin.export("csv" if fmt == "csv" else "tsv", since=since, header=req.query.get("header") == "1")
        if fmt == "csv":
            s = mon.checkin.s
            name = f"checkin_TG{s['tg']}_kierros{s['round']}.csv"
            return web.Response(body=("\ufeff" + text).encode("utf-8"), content_type="text/csv", charset="utf-8",
                                headers={"Content-Disposition": f'attachment; filename="{name}"'})
        return web.Response(text=text, content_type="text/plain", charset="utf-8")

    async def update_check(_):
        return web.json_response({"ok": True, "update": await mon.updater.check()})

    async def update_install(_):
        try:
            if mon.cfg["backup"].get("on"):
                try:
                    await mon.backups.make()        # uusi versio voi muuttaa asetusten ja lokin muotoa
                except Exception:  # noqa: BLE001 – päivitys ei saa jäädä tästä kiinni (esim. levy täynnä)
                    pass
            await mon.updater.install()
            return web.json_response({"ok": True})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": friendly_error(e)}, status=400)

    async def ping(_):
        return web.json_response({"app": APP_ID, "version": __version__})

    def home():
        loc = mon.cfg["services"]["location"]
        return (loc["lat"], loc["lon"]) if loc.get("lat") is not None else None

    async def aprsrx_station(request):
        """Asemakortti: mitä oma radio ja APRS-IS tietävät yhdestä asemasta."""
        call = (request.query.get("call") or "").strip()
        if not re.fullmatch(r"[A-Z0-9]{1,9}-[a-z]{1,2}", call):          # APRS-IS:n pieni SSID (OH2ABC-i) säilyy
            call = call.upper()
        if not IS_CALL_RE.match(call):
            return web.json_response({"ok": False, "error": tr("Virheellinen kutsu: {x}", x=call[:12])}, status=400)
        mon.aprsrx._commit()
        return web.json_response(await in_thread(mon.aprsrx.follow.card, call, request.query.get("period", "24h"), home()))

    async def aprsrx_extra(request):
        q = request.query
        mon.aprsrx._commit()
        return web.json_response(await in_thread(mon.aprsrx.extra, q.get("layer", ""), q.get("period", "24h"), home(),
                                                 q.get("mode", "all"), (q.get("via") or "").upper() or None, radio_q(request)))

    # ---------------- Winlink (Pat) ----------------
    def wl_err(e: Exception, status: int = 502):
        return web.json_response({"ok": False, "error": str(e)}, status=status)

    async def wl_message(request):
        try:
            m = await mon.winlink.message(request.match_info["box"], request.match_info["mid"])
        except PatError as e:
            return wl_err(e)
        return web.json_response({"ok": True, "message": m})

    async def wl_attachment(request):
        try:
            data, _ctype = await mon.winlink.attachment(request.match_info["box"], request.match_info["mid"],
                                                       request.match_info["name"])
        except PatError as e:
            return wl_err(e)
        from urllib.parse import quote as _q
        name = request.match_info["name"]
        # aina ladattavana tiedostona: Winlink-lomakkeiden HTML/JS ei saa suoritua ohjelman sivun alkuperässä
        return web.Response(body=data, content_type="application/octet-stream", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{_q(name)}", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox"})

    async def wl_compose(request):
        b = await request.json()
        try:
            await mon.winlink.compose(str(b.get("to") or ""), str(b.get("cc") or ""), str(b.get("subject") or ""),
                                      str(b.get("body") or ""))
        except PatError as e:
            return wl_err(e, 400)
        return web.json_response({"ok": True})

    async def wl_fetch(request):
        if mon.winlink.busy:
            return wl_err(PatError(tr("Haku on jo käynnissä")), 409)
        try:
            b = await request.json()
        except ValueError:
            b = {}
        via = str((b or {}).get("connect") or "").strip()
        if via and via != mon.cfg["winlink"].get("connect") and via not in mon.winlink.aliases and not mon.winlink.demo:
            return wl_err(PatError(tr("Tuntematon yhteys: {x}", x=via[:40])), 400)

        async def go():
            try:
                await mon.winlink.fetch(via or None)
            except PatError as e:
                log.info("Winlink-haku: %s", e)
        asyncio.get_running_loop().create_task(go())
        return web.json_response({"ok": True})

    async def wl_delete(request):
        b = await request.json()
        try:
            await mon.winlink.delete(str(b.get("box") or ""), str(b.get("mid") or ""))
        except PatError as e:
            return wl_err(e)
        return web.json_response({"ok": True})

    async def wl_archive(request):
        b = await request.json()
        try:
            await mon.winlink.archive(str(b.get("mid") or ""))
        except PatError as e:
            return wl_err(e)
        return web.json_response({"ok": True})

    async def wl_start(_):
        try:
            msg = await mon.winlink.start()
        except PatError as e:
            return wl_err(e, 400)
        return web.json_response({"ok": True, "message": msg})

    async def doctor_check(request):
        from . import doctor
        return web.json_response(await doctor.run(mon, mon.cfg_path.parent, force=request.query.get("force") == "1"))

    async def signal_path(_):
        from . import signalpath
        return web.json_response({"ok": True, **signalpath.build(mon)}, headers={"Cache-Control": "no-store"})

    async def heard_me_view(request):
        await mon.heardme.fill_positions()
        return web.json_response({"ok": True, **mon.heardme.build(request.query.get("period") or "24h")}, headers={"Cache-Control": "no-store"})

    async def wl_detect(_):
        await in_thread(mon.winlink.detect, True)
        mon.winlink.cfg_at = 0
        await mon.winlink.refresh()
        return web.json_response({"ok": True, "state": mon.winlink.snapshot()})

    async def wl_gwcheck(_):
        if not mon.cfg["winlink"].get("gw_calls"):
            return web.json_response({"ok": False, "error": tr("Lisää ensin valvottava gateway")}, status=400)
        try:
            await mon.winlink.gw_check(manual=True)
        except PatError as e:
            return wl_err(e, 400)
        return web.json_response({"ok": not mon.winlink.gw_error, "error": mon.winlink.gw_error,
                                  "state": mon.winlink.snapshot()})

    async def wl_posreport(_):
        try:
            msg = await mon.winlink.posreport()
        except PatError as e:
            return wl_err(e, 400)
        return web.json_response({"ok": True, "message": msg})

    async def wl_radio_apply(_):
        try:
            msg = await mon.winlink.apply_radio()
        except PatError as e:
            mon.winlink.radio_msg = str(e)
            return wl_err(e, 400)
        return web.json_response({"ok": True, "message": msg, "state": mon.winlink.snapshot()})

    async def wl_rig_test(request):
        b = await request.json()
        try:
            r = await mon.winlink.rig_test(str(b.get("id") or ""))
        except PatError as e:
            return wl_err(e, 400)
        if r.get("ok"):
            return web.json_response({"ok": True, "hz": r["hz"], "mode": r.get("mode", ""),
                                      "message": tr("Radio vastaa: {f} MHz {m}", f=f"{r['hz'] / 1e6:.4f}", m=r.get("mode", ""))})
        err = {"connect": tr("rigctld ei vastaa – onko se käynnissä ja osoite oikein?"),
               "address": tr("Virheellinen osoite: {x}", x="")}.get(r.get("error"), tr("Radio ei vastaa – onko radio päällä ja CAT-portti ja nopeus oikein?"))
        return web.json_response({"ok": False, "error": err})

    async def wl_modem_test(request):
        b = await request.json()
        try:
            msg = await mon.winlink.modem_test(str(b.get("type") or ""))
        except PatError as e:
            return wl_err(e, 400)
        return web.json_response({"ok": True, "message": msg})

    async def wl_rmslist(request):
        try:
            lst = await mon.winlink.rmslist(request.query.get("type", ""), request.query.get("force") == "1")
        except PatError as e:
            return wl_err(e, 400)
        return web.json_response({"ok": True, "list": lst})

    async def wl_rig_models(_):
        path = await in_thread(rigctl.find_rigctld)
        models = await in_thread(rigctl.list_models, path) if path else []
        return web.json_response({"ok": True, "found": bool(path), "path": path, "models": models,
                                  "speeds": list(rigctl.SPEEDS)})

    def trail_q(request) -> int:
        try:
            v = int(request.query.get("trail", 0))
        except ValueError:
            return 0
        return v if v in TRAIL_CHOICES else 0

    async def adsb_planes(request):
        return web.json_response({"ok": True, "planes": mon.adsb.plane_list(trail_q(request)), "state": mon.adsb.snapshot(),
                                  "now": time.time()})

    async def car_pos(request):
        """Autonäkymä kertoo laitteen sijainnin: lentokoneet, laivat ja tieliikenne haetaan auton ympäriltä."""
        b = await request.json()
        try:
            lat, lon = float(b.get("lat")), float(b.get("lon"))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "lat/lon"}, status=400)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return web.json_response({"ok": False, "error": "lat/lon"}, status=400)
        if any(b.get(k) for k in ("planes", "ships", "traffic", "is")):
            mon.set_car(lat, lon, bool(b.get("planes")), bool(b.get("ships")), bool(b.get("traffic")), bool(b.get("is")))
        if b.get("src") == "ipad":                   # laitteen oma sijainti (ei ohjelman GPS tai koti): Matkavahti
            def num_or_none(v, hi):
                return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= hi else None
            mon.trip.on_device(lat, lon, num_or_none(b.get("course"), 360), num_or_none(b.get("speed"), 400))
        return web.json_response({"ok": True})

    async def trip_state(_):
        return web.json_response({"ok": True, **mon.trip.snapshot()}, headers={"Cache-Control": "no-store"})

    async def traffic_map(request):
        """Tieliikennetiedotteet kartalle (sijainti viivoina ja pisteenä). car=1: autonäkymän sijainnin ympäriltä."""
        T = mon.services.services["traffic"]
        car = mon.car_center("traffic") if request.query.get("car") == "1" else None
        items = T.near(car) if car else T.active
        return web.json_response({"ok": True, "items": items, "state": {k: T.status.get(k) for k in ("error", "checked", "active")},
                                  "enabled": bool(T.cfg.get("enabled"))})

    async def tool_stations(request):
        """Toistimet, majakat ja digit (SRAL). Luettelo haetaan, jos se puuttuu tai on yli vuorokauden vanha;
        refresh=1 hakee uudelleen (enintään 10 min välein)."""
        S = mon.sral
        if request.query.get("refresh") == "1" or S.stale():
            await S.refresh(force=request.query.get("refresh") == "1")
        return web.json_response({"ok": True, **S.snapshot()})

    async def tool_los(request):
        """Näköyhteys: maastoprofiili A → B (Open-Meteo, Copernicus DEM), kaarevuus ja 1. Fresnel-vyöhyke."""
        from .sral import los_profile
        q = request.query
        try:
            a = (float(q["alat"]), float(q["alon"]))
            b = (float(q["blat"]), float(q["blon"]))
            ha = min(500.0, max(0.0, float(q.get("ha", 10))))
            hb = min(500.0, max(0.0, float(q.get("hb", 10))))
            f = min(300000.0, max(1.0, float(q.get("f", 145))))
            hb_abs = float(q["hbabs"]) if q.get("hbabs") not in (None, "") else None
            if not all(-90 <= p[0] <= 90 and -180 <= p[1] <= 180 for p in (a, b)):
                raise ValueError
            if hb_abs is not None and not -500 <= hb_abs <= 9000:
                raise ValueError
        except (KeyError, ValueError):
            return web.json_response({"ok": False, "error": tr("Tarkista pisteet ja korkeudet")}, status=400)
        try:
            return web.json_response({"ok": True, **(await los_profile(a, b, ha, hb, f, hb_abs))})
        except Exception as e:  # noqa: BLE001
            from .messaging import friendly_error
            return web.json_response({"ok": False, "error": friendly_error(e) if not isinstance(e, ValueError) else str(e)})

    async def tool_chirp(request):
        """CHIRP-tiedosto valituista kanavista: RepeaterBook (rb=id,id; vain alle 24 h vanhoista hauista) ja SRAL (ids=1,2,3).
        Vain analogiset FM-asemat. Tiedosto on käyttäjän oman radion ohjelmointiin."""
        from .repeaterbook import chirp_csv, chirp_rows
        from .sral import chirp_rows as sral_rows
        ids = []
        for x in request.query.get("ids", "").split(","):
            if x.strip().isdigit():
                ids.append(int(x))
        ids = ids[:500]
        rb_ids = [x for x in request.query.get("rb", "").split(",") if re.fullmatch(r"[\w.\-]{1,40}", x)][:500]
        by = {r["id"]: r for r in mon.sral.items}
        rows = chirp_rows(mon.repeaterbook.resolve(rb_ids)) + sral_rows([by[i] for i in ids if i in by])
        body = chirp_csv(rows)
        name = "chirp-repeaterbook" if rb_ids and not ids else "chirp-sral" if ids and not rb_ids else "chirp"
        return web.Response(body=body.encode("utf-8"), content_type="text/csv", charset="utf-8", headers={
            "Content-Disposition": f'attachment; filename="{name}-{time.strftime("%Y%m%d")}.csv"', "Cache-Control": "no-store"})

    async def tool_rb(request):
        """RepeaterBook: tila (GET) tai toiminto (POST: search / token)."""
        RB = mon.repeaterbook
        if request.method == "GET":
            return web.json_response({"ok": True, **RB.public()})
        try:
            body = await request.json()
        except (ValueError, TypeError):
            body = {}
        action = str(body.get("action") or "")
        try:
            if action == "token":
                if request.get(REMOTE_KEY):
                    return web.json_response({"ok": False, "error": tr("Tämä toiminto on käytettävissä vain ohjelman omalla koneella.")},
                                             status=403)
                RB.set_token(str(body.get("token") or ""))
                return web.json_response({"ok": True, **RB.public()})
            if action == "search":
                r = await RB.search(dict(body.get("q") or {}))
                return web.json_response({"ok": True, **r, **RB.public()})
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e), **RB.public()})
        return web.json_response({"ok": False, "error": "action"}, status=400)

    async def tool_beacons(request):
        """Majakat (SRAL) ja niiden kuuleminen PSK Reporterissa / RBN:ssä."""
        try:
            mins = max(15, min(1440, int(request.query.get("mins", 360))))
        except ValueError:
            mins = 360
        S = mon.sral
        if S.stale():
            await S.refresh()
        bc = [r for r in S.items if r["type"] == "beacon" and r.get("freq")]
        heard = await in_thread(mon.prop.beacon_heard, [(r["call"], r["freq"]) for r in bc], mins)
        return web.json_response({"ok": True, "mins": mins, "error": S.error,
                                  "items": [{**r, "heard": heard.get(f"{r['call']}|{r['freq']:g}")} for r in bc]})

    def _latlon(request, max_km: float, default_km: float):
        q = request.query
        lat, lon = float(q["lat"]), float(q["lon"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("lat/lon")
        k = min(max_km, max(1.0, float(q.get("km") or default_km)))
        return lat, lon, k

    async def api_trains(request):
        """Junat annetun pisteen ympäriltä (APRS-kartta: kartan keskipiste, autonäkymä: auton sijainti)."""
        try:
            lat, lon, k = _latlon(request, 400, 60)
        except (KeyError, ValueError):
            return web.json_response({"ok": False, "error": "lat/lon"}, status=400)
        trains = await mon.roadinfo.trains_near(lat, lon, k)
        return web.json_response({"ok": True, "trains": trains, "error": mon.roadinfo.error})

    async def api_roadwx(request):
        try:
            lat, lon, _ = _latlon(request, 50, 40)
        except (KeyError, ValueError):
            return web.json_response({"ok": False, "error": "lat/lon"}, status=400)
        return web.json_response(await mon.roadinfo.roadwx(lat, lon, get_lang()))

    async def api_warnareas(request):
        """Säävaroitusten alueet näkyvälle kartan osalle: bbox=länsi,etelä,itä,pohjoinen."""
        try:
            w, s, e, n = (float(x) for x in request.query["bbox"].split(","))
            if not (-90 <= s < n <= 90 and -540 <= w < e <= 540):
                raise ValueError
        except (KeyError, ValueError):
            return web.json_response({"ok": False, "error": "bbox"}, status=400)
        return web.json_response(await mon.warnareas.get((w, s, e, n)))

    async def api_cams(request):
        try:
            lat, lon, k = _latlon(request, 120, 25)
        except (KeyError, ValueError):
            return web.json_response({"ok": False, "error": "lat/lon"}, status=400)
        return web.json_response({"ok": True, "cams": await mon.roadinfo.cams_near(lat, lon, k)})

    async def tool_bm(request):
        """DMR-toistimien BrandMeister-tila (yhdistetty nyt) ja viimeisin liikenne seuratuissa puheryhmissä."""
        from .sral import bm_match
        S = mon.sral
        if S.stale():
            await S.refresh()
        await S.refresh_bm()
        m = bm_match(S.items, S.bm) if S.bm_at else {}
        items = {str(sid): {**v, "last": mon.rptmap.last_for(v["id"])} for sid, v in m.items()}
        return web.json_response({"ok": True, "known": bool(S.bm_at), "updated": S.bm_at, "error": S.bm_error, "items": items})

    async def openspot_action(request):
        """openSPOT-hotspotit: laitteen lisäys/muokkaus/poisto (vain ohjelman omalta koneelta), pikakutsu, profiili, SMS."""
        OS = mon.openspot
        try:
            body = await request.json()
            action = body.get("action")
            if action in ("save", "remove") and request.get(REMOTE_KEY):
                return web.json_response({"ok": False, "error": tr("Tämä toiminto on käytettävissä vain ohjelman omalla koneella.")},
                                         status=403)
            out = {}
            if action == "save":
                out["id"] = OS.save_device(body)
            elif action == "remove":
                OS.remove_device(str(body.get("id") or ""))
            elif action == "reconnect":
                OS.get(body.get("id")).reconnect()
            elif action == "quickcall":
                await OS.get(body.get("id")).quickcall(int(body.get("tg") or 0), int(body.get("ts") or 1), bool(body.get("private")))
            elif action == "profile":
                await OS.get(body.get("id")).set_profile(int(body.get("n")))
            elif action == "sms":
                await OS.get(body.get("id")).send_sms(int(body.get("dst") or 0), str(body.get("text") or ""),
                                                      bool(body.get("group")), bool(body.get("to_radio")))
            elif action == "aprs":
                await OS.get(body.get("id")).send_aprs(str(body.get("to") or ""), str(body.get("text") or ""))
            elif action == "pocsag":
                await OS.get(body.get("id")).send_pocsag(int(body.get("ric") or 0), str(body.get("text") or ""), bool(body.get("alert")))
            elif action == "dapnet_save":
                if request.get(REMOTE_KEY):
                    return web.json_response({"ok": False, "error": tr("Tämä toiminto on käytettävissä vain ohjelman omalla koneella.")},
                                             status=403)
                mon.dapnet.save(body)
            elif action == "dapnet":
                out["sent"] = await mon.dapnet.send(str(body.get("to") or ""), str(body.get("text") or ""), str(body.get("group") or ""))
            else:
                raise ValueError(tr("Tuntematon toiminto"))
            return web.json_response({"ok": True, **out, "openspot": OS.snapshot(), "cfg": OS.public(), "dapnet": mon.dapnet.public()})
        except (ValueError, TypeError, ConnectionError, asyncio.TimeoutError, aiohttp.ClientError) as e:
            return web.json_response({"ok": False, "error": str(e) or e.__class__.__name__}, status=400)

    async def openspot_backup(request):
        if request.get(REMOTE_KEY):
            return web.json_response({"ok": False, "error": tr("Tämä toiminto on käytettävissä vain ohjelman omalla koneella.")}, status=403)
        try:
            dev = mon.openspot.get(request.query.get("id"))
            data = await dev.backup()
        except (ValueError, TypeError, ConnectionError, asyncio.TimeoutError, aiohttp.ClientError) as e:
            return web.json_response({"ok": False, "error": str(e) or e.__class__.__name__}, status=400)
        host = re.sub(r"[^A-Za-z0-9.-]", "_", dev.host)
        prof = (dev.st.get("active_cp") or 0) + 1
        name = f"{host}-profiili{prof}-{time.strftime('%Y%m%d')}.cfg"
        return web.Response(body=data, content_type="application/octet-stream",
                            headers={"Content-Disposition": f'attachment; filename="{name}"'})

    async def openspot_restore(request):
        """Varmuuskopion palautus openSPOT3:n muuhun kuin käytössä olevaan profiiliin (vain ohjelman omalta koneelta)."""
        if request.get(REMOTE_KEY):
            return web.json_response({"ok": False, "error": tr("Tämä toiminto on käytettävissä vain ohjelman omalla koneella.")}, status=403)
        try:
            dev = mon.openspot.get(request.query.get("id"))
            prof = int(request.query.get("profile", "-1"))
            data = await request.content.read(65 * 1024 + 1)
            await dev.restore(prof, data)
        except (ValueError, TypeError, ConnectionError, asyncio.TimeoutError, aiohttp.ClientError) as e:
            return web.json_response({"ok": False, "error": str(e) or e.__class__.__name__}, status=400)
        return web.json_response({"ok": True, "openspot": mon.openspot.snapshot()})

    async def api_acars(request):
        """ACARS/VDL2-viestit (vain paikallisesti). ?hex=461E2A,… rajaa koneisiin; ?all=1 myös tyhjät viestit."""
        q = request.query
        hexes = {h for h in re.split(r"[,\s]+", q.get("hex", "").upper()) if re.fullmatch(r"[0-9A-F]{6}", h)} or None
        to = None if "all" not in q else q.get("all") != "1"
        return web.json_response({"ok": True, "msgs": mon.acars.messages(to, hexes, 300 if hexes is None else 20),
                                  **({"air": mon.acars.links.aircraft(mon.acars.names), "ground": mon.acars.links.ground()} if hexes is None else {}),
                                  **mon.acars.snapshot()})

    async def api_acars_fresh(_):
        return web.json_response({"ok": True, **mon.acars.fresh()}, headers={"Cache-Control": "no-store"})

    async def api_acars_derived(request):
        try:
            return web.json_response({"ok": True, "n": mon.acars.derive(await request.json())})
        except (ValueError, TypeError, AttributeError) as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def api_range(request):
        """Kuuluvuus suunnittain: ?src=adsb|msg|ais|aprs&period=24h|7d|30d&radio=<id>&mark=<antenninvaihto>."""
        q = request.query
        mon.ranges.flush()
        mon.aprsrx._commit()
        return web.json_response(await in_thread(mon.ranges.view, q.get("src", ""), q.get("period", "24h"), q.get("radio", ""),
                                                   int(q["mark"]) if q.get("mark", "").isdigit() else 0))

    async def api_range_mark(request):
        """Antenninvaihto: {op: add, name, prev, t, src} tai {op: del, id}."""
        try:
            b = await request.json()
            if b.get("op") == "del":
                mon.ranges.del_mark(b.get("id"))
                return web.json_response({"ok": True})
            return web.json_response({"ok": True, "id": mon.ranges.add_mark(b.get("name"), float(b.get("t") or time.time()), str(b.get("src") or ""), b.get("prev"))})
        except (ValueError, TypeError, AttributeError) as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def api_gpswatch(_):
        return web.json_response(mon.gpswatch.view())

    async def api_acars_dump(request):
        """Viestit viime tunneilta tiedostoon tallennusta varten (?hours=1–24). Väliaikainen: poistetaan, kun tulkki on valmis."""
        try:
            hours = max(1, min(24, int(request.query.get("hours", 3))))
        except ValueError:
            hours = 3
        return web.json_response({"ok": True, "hours": hours, "msgs": mon.acars.dump(hours)}, headers={"Cache-Control": "no-store"})

    async def acars_dump_file(request):
        """Oma ikkuna: selaimen kokoama tiedosto kulkee palvelimen kautta, jotta käyttäjä voi valita tallennuspaikan. Vain muistissa, kunnes se on haettu."""
        if request.method == "POST":
            text = (await request.json()).get("text")
            if not isinstance(text, str) or not text:
                return web.json_response({"ok": False, "error": tr("Virheellinen valinta")}, status=400)
            mon.acars.dumpfile = text
            return web.json_response({"ok": True})
        text, mon.acars.dumpfile = mon.acars.dumpfile, ""
        if not text:
            raise web.HTTPNotFound()
        return web.Response(text=text, content_type="application/json", headers={
            "Content-Disposition": f'attachment; filename="acars-vdl2-{time.strftime("%Y%m%d-%H%M")}.json"', "Cache-Control": "no-store"})

    async def tool_digicover(request):
        """APRS-digikattavuus: SRALin rekisteröidyt digit vs. radiolla kuullut (digin toistamana tai suoraan)."""
        try:
            days = max(1, min(30, int(request.query.get("days", 30))))
        except ValueError:
            days = 30
        S = mon.sral
        if S.stale():
            await S.refresh()
        mon.aprsrx._commit()
        heard = await in_thread(mon.aprsrx.heard_calls, days)
        base = lambda c: c.split("-")[0]
        def pick(tbl, call):
            if call in tbl:
                return {**tbl[call], "as": call}
            if "-" not in call:          # SRALissa ilman SSID:tä → mikä tahansa saman peruskutsun SSID
                hits = [(c, v) for c, v in tbl.items() if base(c) == call]
                if hits:
                    c, v = max(hits, key=lambda kv: kv[1]["last"])
                    return {"n": sum(x[1]["n"] for x in hits), "last": v["last"], "as": c}
            return None
        items = [{**r, "via": pick(heard["via"], r["call"]), "direct": pick(heard["direct"], r["call"])}
                 for r in S.items if r["type"] == "digi"]
        st = mon.aprsrx.snapshot()
        return web.json_response({"ok": True, "days": days, "items": items, "error": S.error,
                                  "rx_on": bool(st.get("enabled")), "rx_connected": bool(st.get("connected"))})

    async def ais_ships(request):
        return web.json_response({"ok": True, "ships": mon.ais.ship_list(trail_q(request)), "state": mon.ais.snapshot(),
                                  "dirways": mon.ais.dirways, "atons": mon.ais.aton_list(), "other": mon.ais.other_list()})

    async def prop_data(request):
        q = request.query
        try:
            mins = int(q.get("mins", 60))
        except ValueError:
            mins = 60
        mins = mins if mins in PROP_WINDOWS else 60
        bands = [b for b in q.get("bands", "").split(",") if b]
        modes = [m for m in q.get("modes", "").split(",") if m]
        return web.json_response({"ok": True, **(await in_thread(mon.prop.query, mins, bands, modes)),
                                  "state": mon.prop.snapshot()})

    async def hf_list(request):
        """HF-välilehden lista. ?mins=30&cls=PH,CW&bands=20m&near=1&need=0&q=OH"""
        q = request.query
        try:
            mins = int(q.get("mins", 30))
        except ValueError:
            mins = 30
        cls = [c for c in q.get("cls", "").split(",") if c in HF_CLASSES]
        bands = [b for b in q.get("bands", "").split(",") if b in HF_LIST]
        return web.json_response({"ok": True, **mon.hf.query(mins if mins in HF_MINUTES else 30, cls, bands, q.get("near", "1") != "0", q.get("need") == "1",
                                                             q.get("q", "")[:20]), "nodes": mon.hf.nodes(), "state": mon.hf.snapshot()})

    async def hf_spot(request):
        """Oma spotti DX-klusteriin: vain käyttäjän painikkeesta (Vain katselu -tila estää)."""
        b = await request.json()
        try:
            r = await mon.hf.send_spot(float(str(b.get("khz") or 0).replace(",", ".")), b.get("call"), b.get("comment") or "")
        except (TypeError, ValueError) as e:
            return web.json_response({"ok": False, "error": str(e) if str(e) and not str(e).startswith("could not") else tr("Tarkista taajuus")})
        return web.json_response({"ok": True, "reply": r})

    async def wsjtx_reply(request):
        """Vastaus HF-listan CQ-asemalle WSJT-X:n kautta. Voi käynnistää lähetyksen: vain käyttäjän vahvistamasta painalluksesta."""
        b = await request.json()
        if b.get("confirm") is not True:
            return web.json_response({"ok": False, "error": tr("Virheellinen valinta")}, status=400)
        try:
            return web.json_response({"ok": True, **(await mon.wsjtx.reply(b.get("call")))})
        except (OSError, ValueError) as e:
            return web.json_response({"ok": False, "error": str(e)})

    async def wsjtx_halt(request):
        try:
            return web.json_response({"ok": True, "n": mon.wsjtx.halt()})
        except (OSError, ValueError) as e:
            return web.json_response({"ok": False, "error": str(e)})

    async def sdr_scan(request):
        await mon.sdr.scan()
        return web.json_response({"ok": True, "sdr": mon.sdr.snapshot()})

    async def sdr_test(request):
        """Lukee tikkua muutaman sekunnin ja palauttaa kopioitavan raportin."""
        b = await request.json()
        sid = str(b.get("id") or "")
        if not any(f["id"] == sid for f in mon.sdr.found) and mon.sdr.stick(sid) is None:
            return web.json_response({"ok": False, "error": tr("Tikku ei ole kiinni tietokoneessa")})
        try:
            return web.json_response({"ok": True, "test": await mon.sdr.test(sid), "sdr": mon.sdr.snapshot()})
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)})

    async def hfrx_data(_):
        """SDR-tikun kuuntelun puretut viestit, uusin viimeisenä."""
        return web.json_response({"ok": True, "dec": list(mon.sdr.hf.decodes), "hf": mon.sdr.hf.snapshot()})

    async def hfrx_tune(request):
        b = await request.json()
        try:
            await mon.sdr.hf.tune(b.get("hz"), b.get("m"), b.get("sq"))
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)})
        return web.json_response({"ok": True, "hf": mon.sdr.hf.snapshot(), "config": mon.public_config()})

    async def hfrx_devices(_):
        """Äänilähdöt WSJT-X:n virtuaalikaapelin valintaan."""
        from .hfrx import list_devices
        from .sdr import find_tool
        exe = "" if mon.sdr.demo else find_tool("hfdec")
        rows = await asyncio.to_thread(list_devices, exe) if exe else [{"name": "CABLE Input (VB-Audio Virtual Cable)", "cable": True}] if mon.sdr.demo else []
        return web.json_response({"ok": True, "devices": rows})

    async def hfrx_ws(request):
        """Kuuntelu selaimeen: signaalin taso ja puretut viestit JSON-tekstinä. Binäärikehykset: A + tyhjä tavu + 12 kHz:n 16-bittiset näytteet
        (?audio=1), W ja N = vesiputouksen rivi (HfRx.read). Selain valitsee rivit viestillä {"spec": "W" | "N" | ""}."""
        rx = mon.sdr.hf
        if len(rx.listeners) >= 8:
            return web.Response(status=429, text="too many listeners")
        ws = web.WebSocketResponse(heartbeat=30, max_msg_size=1024)
        await ws.prepare(request)
        me = Listener(request.query.get("audio") == "1", request.query.get("spec") or "")
        rx.listeners.add(me)
        rx.control()

        async def pump():
            while True:
                x = await me.q.get()
                await (ws.send_bytes(x) if isinstance(x, bytes) else ws.send_json(x))
        t = asyncio.create_task(pump())
        try:
            async for m in ws:
                if m.type != aiohttp.WSMsgType.TEXT:
                    break
                try:
                    spec = str(json.loads(m.data).get("spec") or "")
                except (ValueError, AttributeError):
                    continue
                if spec in ("", "W", "N") and spec != me.spec:
                    me.spec = spec
                    rx.control()
        finally:
            rx.listeners.discard(me)
            rx.control()
            t.cancel()
        return ws

    async def tropo_data(request):
        try:
            h = max(0, min(71, int(request.query.get("h", 0))))
        except ValueError:
            h = 0
        out = mon.tropo.query(h)
        out["aprs"] = await in_thread(mon.aprsrx.tropo_meter, home())
        return web.json_response({"ok": True, **out})

    async def aprsrx_serialports(_):
        from .radios import serial_ports
        return web.json_response({"ports": await in_thread(serial_ports)})

    async def aprsrx_findradio(_):
        from .radios import find_radios
        skip = {r.get("serial") for r in mon.cfg["aprsrx"].get("radios") or [] if r.get("serial") and r.get("enabled", True)}
        wr = mon.cfg["winlink"].get("radio") or {}
        skip |= {m.get("path") for m in (wr.get("modems") or {}).values() if m.get("path")}
        skip |= {r.get("port") for r in wr.get("rigs") or [] if r.get("port")}
        return web.json_response({"ok": True, "ports": await in_thread(find_radios, skip)})

    async def aprsrx_audiodevices(request):
        """Äänikortit Direwolf-radiolle (Windows/macOS: Direwolf listaa laitteensa; vain omalta koneelta)."""
        from .direwolf import list_devices
        res = await in_thread(list_devices, request.query.get("force") == "1")
        return web.json_response({"ok": True, **res})

    async def station_beacon_now(request):
        """Majakka tai tilaviesti heti (Lähetä nyt -painikkeet); vain Täysi käyttö -tilassa (POST)."""
        try:
            body = await request.json() if request.can_read_body else {}
        except Exception:  # noqa: BLE001
            body = {}
        try:
            how = mon.station.send_status() if (body or {}).get("what") == "status" else mon.station.send_beacon()
            return web.json_response({"ok": True, "route": how, "station": mon.station.snapshot()})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def aprsrx_mixer(request):
        """Äänikorttiradion tulo- ja lähtötaso (Linux: ALSA-mikseri). GET lukee, POST asettaa; vain omalta koneelta."""
        from . import mixer
        if request.method == "POST":
            b = await request.json()
            rid = str(b.get("id") or "")
        else:
            b, rid = {}, request.query.get("id", "")
        r = next((x for x in mon.cfg["aprsrx"].get("radios") or [] if x.get("id") == rid and x.get("type") == "dw_audio"), None)
        if not r:
            return web.json_response({"ok": False, "error": tr("Tallenna ensin muutokset")}, status=400)
        card = mixer.card_of((r.get("dw") or {}).get("adev_in", ""))
        try:
            if request.method == "POST":
                if b.get("system"):
                    return web.json_response({"ok": mixer.open_system_settings()})
                res = await in_thread(mixer.set_level, card, str(b.get("name") or ""), str(b.get("dir") or ""), int(b.get("pct") or 0))
            else:
                res = await in_thread(mixer.levels, card)
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True, **res})

    async def aprsrx_txtest(request):
        """Lähetystesti äänikorttiradiolle: lyhyt tilaviesti (>), jotta lähtötason ja avauksen voi tarkistaa."""
        from .messaging import TOCALL
        b = await request.json()
        rid = str(b.get("id") or "")
        ln = mon.aprsrx.links.get(rid)
        call = mon.station.beacon_call()
        if not ln or not ln.can_tx():
            return web.json_response({"ok": False, "error": tr("Radio ei ole yhteydessä tai lähetys ei ole sallittu")}, status=400)
        if not call:
            return web.json_response({"ok": False, "error": tr("Aseta majakan kutsu tai APRS-IS-tunnus")}, status=400)
        if time.time() - getattr(mon, "_txtest_at", 0) < 10:
            return web.json_response({"ok": False, "error": tr("Odota {n} s ennen seuraavaa ilmoitusta", n=10)}, status=400)
        mon._txtest_at = time.time()
        from .aprsrx import encode_ax25
        try:
            ln.transmit(encode_ax25(call, TOCALL, [], b">Monitor for Amateur Radio TX test"))
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True})

    async def aprsrx_rig_freq(request):
        b = await request.json()
        try:
            st = await mon.aprsrx.set_freq(str(b.get("id") or ""), float(str(b.get("mhz") or "0").replace(",", ".")))
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True, "rig": st})

    async def rig_get(request):
        """Radiopaneeli: kaikki käytössä olevat radiot; ohjattavista luetaan samalla taajuus, moodi, signaali ja säädöt."""
        desk = mon.aprsrx.desk
        await desk.live(str(request.query.get("id") or ""))
        return web.json_response({"ok": True, "radios": desk.all()})

    async def rig_set(request):
        """Yksi säätö: taajuus, moodi, bandi, muistipaikka, A/B, split, teho, kohinasalpa, ääni tai toistinväli. Ei avaa lähetintä."""
        b = await request.json()
        try:
            st = await mon.aprsrx.desk.set(str(b.get("id") or ""), str(b.get("op") or ""), b.get("v"))
        except (TypeError, ValueError) as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True, "radio": st})

    async def rig_mem(request):
        """Radion muistipaikat (null = takaisin valmiisiin)."""
        b = await request.json()
        try:
            st = mon.aprsrx.desk.set_mem(str(b.get("id") or ""), b.get("mem"))
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        mon.save_config()
        return web.json_response({"ok": True, "radio": st})

    async def aprsrx_rig_test(request):
        b = await request.json()
        addr = mon.aprsrx.rig_addr(str(b.get("id") or ""))
        if not addr:
            return web.json_response({"ok": False, "error": tr("Tallenna ensin muutokset")})
        r = await rigctl.query(addr)
        if r.get("ok"):
            return web.json_response({"ok": True, "message": tr("Radio vastaa: {f} MHz {m}", f=f"{r['hz'] / 1e6:.4f}", m=r.get("mode", ""))})
        if r.get("error") == "connect":
            return web.json_response({"ok": False, "error": tr("rigctld ei vastaa – onko se käynnissä ja osoite oikein?")})
        return web.json_response({"ok": False, "error": tr("Radio ei vastaa – onko radio päällä ja CAT-portti ja nopeus oikein?")})

    def radio_q(request) -> str | None:
        """APRS-kartan radiovalinta: vain asetuksissa oleva radio, muuten kaikki."""
        r = request.query.get("radio") or ""
        return r if r and any(x.get("id") == r for x in mon.aprsrx.all_radios()) else None

    async def aprsrx_summary(request):
        period = request.query.get("period", "24h")
        mon.aprsrx._commit()
        return web.json_response(await in_thread(mon.aprsrx.summary, period, home(), radio_q(request)))

    async def aprsrx_cells(request):
        q = request.query
        try:
            res = min(100.0, max(0.5, float(q.get("res", 5))))
        except ValueError:
            res = 5.0
        mode = q.get("mode", "all")
        via = (q.get("via") or "").upper() or None
        mon.aprsrx._commit()
        return web.json_response(await in_thread(mon.aprsrx.cells, q.get("period", "24h"), mode, via, res, home(), radio_q(request)))

    # ---------------- loki ----------------
    async def log_list(request):
        q = request.query
        try:
            limit = max(0, min(5000, int(q.get("limit", 200))))
        except ValueError:
            limit = 200
        rows = mon.qso.list(limit, q.get("q", "").strip(), q.get("mode", "").strip(),
                            q.get("prop", "").strip(), q.get("qsl", "").strip())
        from .pskr import heard_me
        recent = [r for r in rows if time.time() - float(r.get("start") or 0) < 8 * 3600]
        heard_me(recent, list(mon.prop.spots), mon.qso.my_call())       # kuuliko toinen asema minut (PSK Reporter/RBN)
        return web.json_response({"ok": True, "rows": rows, "count": mon.qso.count()})

    async def log_save(request):
        try:
            body = await request.json()
            if body.get("id"):
                mon.qso.update(int(body["id"]), body)
                qid = int(body["id"])
            else:
                qid = mon.qso.add(body)
            return web.json_response({"ok": True, "id": qid})
        except (ValueError, KeyError) as e:
            return web.json_response({"ok": False, "error": str(e)})

    async def log_import(request):
        """ADIF-tiedoston tuonti: {adif, dry}. dry = vain laskenta (uudet / kaksoiskappaleet / virheelliset)."""
        try:
            body = await request.json()
            res = mon.qso.import_adif(str(body.get("adif") or ""), bool(body.get("dry")))
            if not body.get("dry"):
                log.info("Loki: ADIF-tuonti %s", res)
            return web.json_response({"ok": True, **res})
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)})

    async def log_import_qrz(request):
        try:
            body = await request.json()
            res = await mon.qso.import_qrz(bool(body.get("dry")))
            if not body.get("dry"):
                log.info("Loki: tuonti QRZ:sta %s", res)
            return web.json_response({"ok": True, **res})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e) or e.__class__.__name__})

    async def log_qsl_sync(request):
        try:
            body = await request.json()
        except ValueError:
            body = {}
        svc = body.get("svc")
        try:
            res = await mon.qso.qsl_sync([svc] if svc else None, full=bool(body.get("full")))
            return web.json_response({"ok": True, "result": res})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e) or e.__class__.__name__})

    async def log_delete(request):
        mon.qso.delete(int(request.match_info["id"]), remote=request.query.get("remote") == "1")
        return web.json_response({"ok": True})

    async def log_export(request):
        rows = list(reversed(mon.qso.list(0)))
        call = (mon.qso.my_call() or "loki").lower()
        if request.match_info["fmt"] == "adi":
            body, ctype, ext = adif_file(rows), "text/plain", "adi"
        else:
            body, ctype, ext = "\ufeff" + csv_file(rows), "text/csv", "csv"
        return web.Response(text=body, content_type=ctype, charset="utf-8", headers={
            "Content-Disposition": f'attachment; filename="{call}-{time.strftime("%Y%m%d")}.{ext}"'})

    async def log_awards(request):
        """Diplomiseuranta: DXCC, ruudut (VUCC) ja kaista–tila-ruudukko. ?qsl=lotw,eqsl,qrz&direct=1"""
        from .awards import summary
        q = request.query
        qsl = [x for x in q.get("qsl", "lotw,eqsl,qrz,card").split(",") if x]
        return web.json_response({"ok": True, **summary(mon.qso.db, qsl, q.get("direct", "1") != "0")})

    def _cards_query(q) -> tuple[list[dict], dict]:
        """Tarravalinta osoitteen parametreista: sent=unsent|all, from, to (epoch), call, direct=1/0."""
        from .qslcard import normalize_cards, select
        cards = normalize_cards({}, mon.cfg["log"].get("cards") or {})
        try:
            t0, t1 = float(q.get("from") or 0), float(q.get("to") or 9e12)
        except ValueError:
            t0, t1 = 0.0, 9e12
        call = re.sub(r"[^A-Z0-9/*-]", "", str(q.get("call") or "").upper())[:20]
        rows = select(mon.qso.db, "all" if q.get("sent") == "all" else "unsent", t0, t1, call,
                      q.get("direct", "1" if cards["direct"] else "0") != "0")
        return rows, cards

    async def log_cards(request):
        """QSL-tarrojen esikatselu: montako yhteyttä ja tarraa sekä yhteyksien tunnisteet (merkintää varten)."""
        from .qslcard import group_labels, rows_per_label
        rows, cards = _cards_query(request.query)
        lay = request.query.get("layout") or cards["layout"]
        labels = group_labels(rows, rows_per_label(lay))
        return web.json_response({"ok": True, "qsos": len(rows), "labels": len(labels), "ids": [r["id"] for r in rows],
                                  "calls": sorted({r["call"] for r in rows})[:12]})

    async def log_cards_pdf(request):
        from .qslcard import LAYOUTS, labels_pdf
        rows, cards = _cards_query(request.query)
        q = request.query
        layout = q.get("layout") if q.get("layout") in LAYOUTS else cards["layout"]
        try:
            skip = max(0, min(60, int(q.get("skip") or 0)))
        except ValueError:
            skip = 0
        pdf, n = labels_pdf(rows, layout, skip, cards["pse"], cards["footer"], cards["date_fmt"])
        return web.Response(body=pdf, content_type="application/pdf", headers={
            "Content-Disposition": f'inline; filename="qsl-labels-{time.strftime("%Y%m%d")}.pdf"'})

    async def log_cards_mark(request):
        """Merkitsee yhteyksien paperikortit lähetetyiksi (tai poistaa merkinnän: clear=true)."""
        try:
            b = await request.json()
        except (ValueError, TypeError):
            b = {}
        ids = [int(x) for x in (b.get("ids") or []) if str(x).isdigit()][:5000]
        day = "" if b.get("clear") else time.strftime("%Y%m%d", time.gmtime())
        mon.qso.db.executemany("UPDATE qsos SET card_sent=?, updated=? WHERE id=?", [(day, time.time(), i) for i in ids])
        mon.qso.db.commit()
        mon.qso.changed()
        return web.json_response({"ok": True, "n": len(ids)})

    async def log_contests(request):
        from .contest import sessions
        return web.json_response({"ok": True, "sessions": sessions(mon.qso.db)})

    async def log_cabrillo(request):
        """Cabrillo 3.0 -vienti: ?id=KILPAILU&start=&end= (epoch). Otsakkeet kilpailuasetuksista."""
        from .contest import cabrillo
        q = request.query
        cid = q.get("id", "").strip().upper()
        if not re.match(r"^[A-Z0-9_\-]{1,32}$", cid):
            return web.json_response({"ok": False, "error": tr("Virheellinen arvo: {x}", x=cid)}, status=400)
        try:
            t0, t1 = float(q.get("start") or 0), float(q.get("end") or 9e12)
        except ValueError:
            t0, t1 = 0.0, 9e12
        rows = [dict(r) for r in mon.qso.db.execute(
            "SELECT * FROM qsos WHERE contest_id=? AND start>=? AND start<=? ORDER BY start", (cid, t0, t1))]
        if not mon.qso.my_call():
            return web.json_response({"ok": False, "error": tr("Aseta oma kutsu lokin asetuksiin")}, status=400)
        lc = mon.cfg["log"]
        body = cabrillo(rows, cid, mon.qso.my_call(), lc.get("my_grid") or "", (lc.get("contest") or {}).get("cab") or {})
        call = (mon.qso.my_call() or "log").lower().replace("/", "-")
        return web.Response(text=body, content_type="text/plain", charset="utf-8", headers={
            "Content-Disposition": f'attachment; filename="{call}-{cid.lower()}.log"'})

    async def log_candidate(request):
        d = mon.qso.candidate_defaults(request.match_info["cid"])
        return web.json_response({"ok": bool(d), "qso": d, "error": None if d else tr("Ehdokasta ei löydy")})

    async def log_dismiss(request):
        body = await request.json()
        mon.qso.detector.close(str(body.get("id") or ""))
        mon.dirty = True
        return web.json_response({"ok": True})

    async def log_qrz_test(request):
        try:
            st = await mon.qso.qrz_status()
            return web.json_response({"ok": bool(st.get("ok")), "state": st, "error": st.get("error")})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": friendly_error(e)})

    async def log_qrz_retry(request):
        body = await request.json() if request.can_read_body else {}
        mon.qso.retry_qrz(int(body["id"]) if body.get("id") else None)
        return web.json_response({"ok": True})

    async def log_svc_retry(request):
        body = await request.json() if request.can_read_body else {}
        try:
            mon.qso.retry(request.match_info["svc"], int(body["id"]) if body.get("id") else None)
        except ValueError:
            return web.json_response({"ok": False, "error": tr("Tuntematon toiminto")})
        return web.json_response({"ok": True})

    async def log_wavelog_test(request):
        try:
            st = await mon.qso.wavelog_test()
            return web.json_response({"ok": bool(st.get("ok")), "state": st, "stations": st.get("stations") or [],
                                      "error": st.get("error")})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": friendly_error(e)})

    async def log_hamqth_test(request):
        try:
            st = await mon.qso.hamqth_test()
            return web.json_response({"ok": bool(st.get("ok")), "state": st, "error": st.get("error")})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": friendly_error(e)})

    async def aprsrx_stations(request):
        q = request.query
        via = (q.get("via") or "").upper() or None
        mon.aprsrx._commit()
        return web.json_response(await in_thread(mon.aprsrx.stations, q.get("period", "24h"), q.get("mode", "all"),
                                                 via, home(), trail_q(request), radio_q(request)))

    async def tile(request):
        try:
            z, x, y = (int(request.match_info[k]) for k in ("z", "x", "y"))
        except ValueError:
            raise web.HTTPNotFound()
        if not (0 <= z <= 19 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
            raise web.HTTPNotFound()
        tmpl = mon.cfg.get("map_tiles") or DEFAULT_TILES
        key = hashlib.sha1(tmpl.encode()).hexdigest()[:10]
        path = mon.cfg_path.parent / "tiles" / key / str(z) / str(x) / f"{y}.png"
        fresh = path.exists() and time.time() - path.stat().st_mtime < 7 * 86400
        down = mon.tile_down_until > time.time()      # tiilipalvelin ei vastaa: ei jonoteta pyyntöjä turhaan
        if not fresh and not down:
            url = tmpl.replace("{s}", "abc"[(x + y) % 3]).replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))
            # OpenStreetMapin käyttöehdot: sovellus tunnistaa itsensä omalla User-Agentilla.
            ua = f"MonitorForAmateurRadio/{__version__} (+https://github.com/hannulma/monitor-for-amateur-radio)"
            try:
                # Selain avaa samaan osoitteeseen vain ~6 yhteyttä kerrallaan: tiilipyyntö ei saa jäädä jonoon
                # pitkäksi aikaa, muuten muut sivun pyynnöt (tilastot, satelliitit) odottavat sen takana.
                await asyncio.wait_for(mon.tile_sem.acquire(), 3)
            except asyncio.TimeoutError:
                if path.exists():
                    return web.FileResponse(path, headers={"Cache-Control": "max-age=300"})
                raise web.HTTPServiceUnavailable()
            try:
                async with http_session(8) as s, s.get(url, headers={"User-Agent": ua}) as r:
                    if r.status == 200:
                        data = await r.read()
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(data)
                        fresh = True
                        mon.tile_fail = 0
                    else:
                        log.debug("Karttatiili %s: HTTP %s", url, r.status)
            except Exception as e:  # noqa: BLE001
                log.debug("Karttatiili %s: %s", url, e)
                mon.tile_fail += 1
                if mon.tile_fail >= 3:
                    mon.tile_down_until = time.time() + 60
                    log.info("Karttatiilipalvelin ei vastaa – tauko 60 s")
            finally:
                mon.tile_sem.release()
        if not path.exists():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={"Cache-Control": "max-age=86400"})

    async def vtile(request):
        layer = request.match_info["layer"]
        try:
            z, x, y = (int(request.match_info[k]) for k in ("z", "x", "y"))
        except ValueError:
            raise web.HTTPNotFound()
        if layer not in ("world", "detail") or not (0 <= z <= 20 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
            raise web.HTTPNotFound()
        data, gz = await asyncio.to_thread(mon.maps.tile, layer, z, x, y)
        if not data:
            return web.Response(status=204, headers={"Cache-Control": "max-age=3600"})
        hd = {"Content-Type": "application/vnd.mapbox-vector-tile", "Cache-Control": "max-age=86400"}
        if gz:
            hd["Content-Encoding"] = "gzip"
        return web.Response(body=data, headers=hd)

    async def maps_get(request):
        return web.json_response(mon.maps.snapshot())

    async def maps_refresh(request):
        return web.json_response(await mon.maps.refresh())

    async def maps_download(request):
        b = await request.json()
        try:
            mon.maps.start(list(b.get("ids") or []))
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True, **mon.maps.snapshot()})

    async def maps_cancel(request):
        mon.maps.cancel()
        return web.json_response({"ok": True})

    async def maps_delete(request):
        b = await request.json()
        try:
            mon.maps.delete(str(b.get("id") or ""))
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True, **mon.maps.snapshot()})

    async def nets_list(request):
        if request.query.get("refresh"):
            await mon.nets.refresh(force=True)
        days = 2 if request.query.get("days") != "7" else 7
        return web.json_response(await in_thread(mon.nets.snapshot, days))

    async def ui_show(_):
        if mon.ui is None:
            return web.json_response({"ok": False})
        await in_thread(mon.ui.show, timeout=5)
        return web.json_response({"ok": True})

    async def shutdown(_):
        log.info("Sammutus käyttöliittymästä")
        asyncio.get_running_loop().call_later(0.3, mon.shutdown_event.set)
        return web.json_response({"ok": True})

    app.router.add_get("/api/ping", ping)
    app.router.add_get("/api/doctor", doctor_check)
    app.router.add_get("/api/signal", signal_path)
    app.router.add_get("/api/heardme", heard_me_view)
    app.router.add_post("/api/update/check", update_check)
    app.router.add_post("/api/checkin", checkin_action)
    app.router.add_get("/api/checkin/export", checkin_export)
    app.router.add_post("/api/update/install", update_install)
    app.router.add_post("/api/shutdown", shutdown)
    app.router.add_post("/api/ui/show", ui_show)
    app.router.add_get("/api/aprsrx/summary", aprsrx_summary)
    app.router.add_get("/api/nets", nets_list)
    app.router.add_get("/api/aprsrx/cells", aprsrx_cells)
    app.router.add_get("/api/aprsrx/stations", aprsrx_stations)
    app.router.add_get("/api/aprsrx/station", aprsrx_station)
    app.router.add_get("/api/aprsrx/serialports", aprsrx_serialports)
    app.router.add_post("/api/aprsrx/findradio", aprsrx_findradio)
    app.router.add_get("/api/aprsrx/audiodevices", aprsrx_audiodevices)
    app.router.add_get("/api/aprsrx/mixer", aprsrx_mixer)
    app.router.add_post("/api/aprsrx/mixer", aprsrx_mixer)
    app.router.add_post("/api/aprsrx/txtest", aprsrx_txtest)
    async def station_object(request):
        """Omat objektit: save (uusi tai muutos, old = muokattava), send (lähetä nyt), remove."""
        try:
            body = await request.json()
            ob, what = mon.station.objects, body.get("action")
            if what == "save":
                o = ob.put(body, str(body.get("old") or ""))
                err = o["error"] if not o["ok"] else None
            elif what == "send":
                ob.send_now(str(body.get("name") or ""))
                err = None
            elif what == "remove":
                ob.remove(str(body.get("name") or ""))
                err = None
            else:
                raise ValueError(tr("Virheellinen valinta"))
            mon.station.wake.set()
            mon.touch()
            return web.json_response({"ok": True, "warn": err, "objects": ob.snapshot()})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    app.router.add_post("/api/station/object", station_object)
    app.router.add_post("/api/station/beacon", station_beacon_now)
    app.router.add_post("/api/aprsrx/rig/freq", aprsrx_rig_freq)
    app.router.add_post("/api/aprsrx/rig/test", aprsrx_rig_test)
    app.router.add_get("/api/rig", rig_get)
    app.router.add_post("/api/rig/set", rig_set)
    app.router.add_post("/api/rig/mem", rig_mem)
    app.router.add_get("/api/aprsrx/extra", aprsrx_extra)
    app.router.add_get("/api/ais", ais_ships)
    app.router.add_post("/api/car/pos", car_pos)
    app.router.add_get("/api/traffic/map", traffic_map)
    app.router.add_get("/api/trip", trip_state)
    app.router.add_get("/api/tools/stations", tool_stations)
    app.router.add_get("/api/tools/los", tool_los)
    app.router.add_get("/api/tools/chirp.csv", tool_chirp)
    app.router.add_get("/api/repeaterbook", tool_rb)
    app.router.add_post("/api/repeaterbook", tool_rb)
    app.router.add_get("/api/tools/beacons", tool_beacons)
    app.router.add_get("/api/tools/digicover", tool_digicover)
    app.router.add_post("/api/openspot", openspot_action)
    app.router.add_post("/api/openspot/restore", openspot_restore)
    app.router.add_get("/api/acars", api_acars)
    app.router.add_get("/api/acars/fresh", api_acars_fresh)
    app.router.add_post("/api/acars/derived", api_acars_derived)
    app.router.add_get("/api/range", api_range)
    app.router.add_post("/api/range/mark", api_range_mark)
    app.router.add_get("/api/gpswatch", api_gpswatch)
    app.router.add_get("/api/acars/dump", api_acars_dump)
    app.router.add_post("/api/acars/dump", acars_dump_file)
    app.router.add_get("/api/acars/dump/file", acars_dump_file)
    app.router.add_get("/api/tools/bm", tool_bm)
    app.router.add_get("/api/trains", api_trains)
    app.router.add_get("/api/roadwx", api_roadwx)
    app.router.add_get("/api/cams", api_cams)
    app.router.add_get("/api/warnareas", api_warnareas)
    app.router.add_get("/api/openspot/backup", openspot_backup)
    app.router.add_get("/api/adsb", adsb_planes)
    app.router.add_get("/api/winlink/msg/{box}/{mid}", wl_message)
    app.router.add_get("/api/winlink/att/{box}/{mid}/{name}", wl_attachment)
    app.router.add_post("/api/winlink/compose", wl_compose)
    app.router.add_post("/api/winlink/fetch", wl_fetch)
    app.router.add_post("/api/winlink/delete", wl_delete)
    app.router.add_post("/api/winlink/archive", wl_archive)
    app.router.add_post("/api/winlink/start", wl_start)
    app.router.add_post("/api/winlink/detect", wl_detect)
    app.router.add_post("/api/winlink/gwcheck", wl_gwcheck)
    app.router.add_post("/api/winlink/posreport", wl_posreport)
    app.router.add_post("/api/winlink/radio/apply", wl_radio_apply)
    app.router.add_post("/api/winlink/radio/rigtest", wl_rig_test)
    app.router.add_post("/api/winlink/radio/modemtest", wl_modem_test)
    app.router.add_get("/api/winlink/rmslist", wl_rmslist)
    app.router.add_get("/api/winlink/radio/models", wl_rig_models)
    app.router.add_get("/api/prop", prop_data)
    app.router.add_post("/api/sdr/scan", sdr_scan)
    app.router.add_post("/api/sdr/test", sdr_test)
    app.router.add_get("/api/hfrx", hfrx_data)
    app.router.add_get("/api/hfrx/devices", hfrx_devices)
    app.router.add_post("/api/hfrx/tune", hfrx_tune)
    app.router.add_get("/ws/hfrx", hfrx_ws)
    app.router.add_get("/api/hf", hf_list)
    app.router.add_post("/api/hf/spot", hf_spot)
    app.router.add_post("/api/wsjtx/reply", wsjtx_reply)
    app.router.add_post("/api/wsjtx/halt", wsjtx_halt)
    app.router.add_get("/api/tropo", tropo_data)
    app.router.add_get("/api/log", log_list)
    app.router.add_post("/api/log", log_save)
    app.router.add_delete("/api/log/{id:\\d+}", log_delete)
    app.router.add_get("/api/log/export.{fmt:(adi|csv)}", log_export)
    app.router.add_get("/api/log/candidate/{cid}", log_candidate)
    app.router.add_get("/api/log/awards", log_awards)
    app.router.add_get("/api/log/contests", log_contests)
    app.router.add_get("/api/log/cards", log_cards)
    app.router.add_get("/api/log/cards.pdf", log_cards_pdf)
    app.router.add_post("/api/log/cards/mark", log_cards_mark)
    app.router.add_get("/api/log/cabrillo", log_cabrillo)
    app.router.add_post("/api/log/dismiss", log_dismiss)
    app.router.add_post("/api/log/import", log_import)
    app.router.add_post("/api/log/import/qrz", log_import_qrz)
    app.router.add_post("/api/log/qsl/sync", log_qsl_sync)
    app.router.add_post("/api/log/qrz/test", log_qrz_test)
    app.router.add_post("/api/log/qrz/retry", log_qrz_retry)
    app.router.add_post("/api/log/hamqth/test", log_hamqth_test)
    app.router.add_post("/api/log/wavelog/test", log_wavelog_test)
    app.router.add_post("/api/log/{svc:(eqsl|hamqth|wavelog|clublog|hrdlog)}/retry", log_svc_retry)
    app.router.add_get("/tiles/{z}/{x}/{y}.png", tile)
    app.router.add_get("/vtiles/{layer}/{z}/{x}/{y}.mvt", vtile)
    app.router.add_get("/api/maps", maps_get)
    app.router.add_post("/api/maps/refresh", maps_refresh)
    app.router.add_post("/api/maps/download", maps_download)
    app.router.add_post("/api/maps/cancel", maps_cancel)
    app.router.add_post("/api/maps/delete", maps_delete)
    app.router.add_get("/api/station", station)
    app.router.add_get("/api/stats", stats)
    app.router.add_get("/api/stats/bm", stats_bm)
    app.router.add_post("/api/device/action", device_action)
    app.router.add_post("/api/devices/refresh", devices_refresh)
    app.router.add_get("/api/devices/lookup", device_lookup)
    app.router.add_post("/api/alerts/test", test_alert)
    async def aprs_send(request):
        from .messaging import SEND_PARTS, clean_text, split_message, validate_call
        try:
            body = await request.json()
            m = mon.cfg["messaging"]
            if not m.get("login"):
                raise ValueError(tr("Aseta oma APRS-IS-tunnus (APRS-välilehti)"))
            a = mon.hub.aprs
            to = validate_call(str(body.get("to", "")))
            route, wait = mon.hub.pick_route(to, body.get("route")), int(body.get("wait") or 0)      # wait: h, viesti lähtee kun asema kuuluu
            if wait:
                pass                                                   # yhteyttä ei tarvita vielä
            elif route == "rf":
                if not mon.hub.rf_ready():
                    raise ValueError(tr("Ei yhteyttä Graywolfiin – viestiä ei voi lähettää radiolla"))
            else:
                if not a.connected:
                    raise ValueError(tr("APRS-IS-yhteys ei ole auki"))
                if a.verified is False:
                    raise ValueError(tr("Passcode ei kelpaa – viestejä ei välitetä"))
            frm = validate_call(str(body.get("from") or m["login"]))
            if frm.split("-")[0] not in mon.hub.watch_bases():
                raise ValueError(tr("Lähettäjän pitää olla oma kutsusi tai seurattava kutsu"))
            text = clean_text(str(body.get("text", "")), bool(m.get("ascii")))
            if not text:
                raise ValueError(tr("Kirjoita viesti"))
            parts = split_message(text, SEND_PARTS)
            if wait:
                o = mon.hub.waiting.add(to, parts, frm, body.get("route"), wait)
                return web.json_response({"ok": True, "waiting": o["id"], "parts": len(parts)})
            for part in parts:
                a.send(to, part, source="vastaus", src=frm, route=route)
            return web.json_response({"ok": True, "parts": len(parts), "route": route})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def aprs_wait(request):
        """Odottava viesti: send (lähetä nyt) tai remove."""
        try:
            body = await request.json()
            {"send": mon.hub.waiting.send_now, "remove": mon.hub.waiting.remove}[body.get("action")](int(body.get("id") or 0))
            return web.json_response({"ok": True})
        except KeyError:
            return web.json_response({"ok": False, "error": tr("Virheellinen valinta")}, status=400)
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def aprs_preview(request):
        """Merkkilaskuri: lähetettävä teksti (sama muunnos kuin lähetyksessä) ja sen jako APRS-viesteihin."""
        from .messaging import APRS_MSG_MAX, SEND_PARTS, clean_text, split_info
        try:
            body = await request.json()
        except ValueError:
            body = {}
        text = clean_text(str(body.get("text", ""))[:2000], bool(mon.cfg["messaging"].get("ascii")))
        parts, cut = split_info(text, SEND_PARTS) if text else ([], False)
        return web.json_response({"ok": True, "chars": len(text), "max": APRS_MSG_MAX, "max_parts": SEND_PARTS,
                                  "parts": parts, "truncated": cut})

    async def bln_send(request):
        """Oma tiedote: tunnus, ryhmä, teksti, reitti (rf/is/both), kesto tunteina."""
        try:
            body = await request.json()
            b = mon.hub.bln.add_own(str(body.get("line", "")), str(body.get("group", "")), str(body.get("text", "")),
                                    str(body.get("route") or "is"), int(body.get("hours") or 4))
            if b["route"] in ("rf", "both") and not mon.hub.rf_ready():
                if b["route"] == "rf":
                    mon.hub.bln.stop_own(b["addr"])
                    raise ValueError(tr("Ei yhteyttä Graywolfiin – viestiä ei voi lähettää radiolla"))
            mon.hub.bln_tick()
            return web.json_response({"ok": True, "bulletin": b})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def bln_stop(request):
        body = await request.json()
        mon.hub.bln.stop_own(str(body.get("addr", "")))
        return web.json_response({"ok": True})

    async def bln_seen(request):
        mon.hub.bln.new_count = 0
        mon.touch()
        return web.json_response({"ok": True})

    async def aprs_group(request):
        """ANSRVR: join / leave / cq / keep."""
        try:
            body = await request.json()
            a = mon.hub.aprs
            if not a.connected and not mon.hub.rf_ready():
                raise ValueError(tr("APRS-IS-yhteys ei ole auki"))
            res = mon.hub.bln.group_cmd(str(body.get("action", "")), str(body.get("group", "")), str(body.get("text", "")))
            mon.save_config()
            mon.touch()
            return web.json_response({"ok": True, **res})
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    app.router.add_post("/api/aprs/send", aprs_send)
    app.router.add_post("/api/aprs/wait", aprs_wait)
    app.router.add_post("/api/aprs/bln/send", bln_send)
    app.router.add_post("/api/aprs/bln/stop", bln_stop)
    app.router.add_post("/api/aprs/bln/seen", bln_seen)
    app.router.add_post("/api/aprs/group", aprs_group)
    app.router.add_post("/api/aprs/preview", aprs_preview)
    app.router.add_post("/api/test_message", test_message)
    app.router.add_post("/api/feeds/check", check_feeds)
    app.router.add_get("/api/feeds/preview", preview_feed)
    app.router.add_get("/api/services/meteoalarm_areas", ma_area_list)
    app.router.add_get("/api/satellites/map", sat_map)
    app.router.add_get("/api/feedback/bundle", fb_bundle)
    app.router.add_get("/api/feedback/info", fb_info)
    app.router.add_post("/api/feedback/send", fb_send)
    async def lan_login_page(_):
        return web.Response(text=lanmod.login_page(get_lang(), APP_NAME), content_type="text/html")

    async def lan_login(request):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        ip = request.remote or "?"
        try:
            token = mon.lan.login(ip, str(body.get("password") or ""), mon.lan_hash)
        except PermissionError as e:
            log.info("Lähiverkko: kirjautuminen epäonnistui (%s)", ip)
            return web.json_response({"ok": False, "error": str(e)}, status=401)
        resp = web.json_response({"ok": True})
        resp.set_cookie(lanmod.COOKIE, token, max_age=lanmod.SESSION_DAYS * 86400, httponly=True, samesite="Strict", path="/",
                        secure=request.secure)
        log.info("Lähiverkko: kirjautuminen %s", ip)
        return resp

    async def lan_pair(request):
        """Etälaite: POST pyytää yhdistämistä (→ id, koodi), GET ?id= kysyy tilaa; hyväksytylle eväste kerran."""
        if not request.get(REMOTE_KEY):
            return web.json_response({"ok": False, "error": tr("Tämä toiminto on käytettävissä vain ohjelman omalla koneella.")},
                                     status=400)
        ip = request.remote or "?"
        if request.method == "POST":
            if not mon.lan_hash:
                return web.json_response({"ok": False, "error": tr("Aseta salasana")}, status=403)
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                body = {}
            try:
                r = mon.lan_pair.create(ip, str(body.get("name") or ""))
            except PermissionError as e:
                return web.json_response({"ok": False, "error": str(e)}, status=429)
            log.info("Lähiverkko: yhdistämispyyntö %s (%s)", ip, r["name"] or "?")
            mon.touch()
            return web.json_response({"ok": True, "id": r["id"], "code": r["code"], "ttl": lanmod.PAIR_TTL})
        state = mon.lan_pair.poll(request.query.get("id", ""))
        resp = web.json_response({"ok": True, "state": state})
        if state == "allowed":
            resp.set_cookie(lanmod.COOKIE, mon.lan.issue(), max_age=lanmod.SESSION_DAYS * 86400, httponly=True,
                            samesite="Strict", path="/", secure=request.secure)
            log.info("Lähiverkko: yhdistäminen hyväksytty %s", ip)
        return resp

    async def lan_pair_decide(request):
        body = await request.json()
        ok = mon.lan_pair.decide(str(body.get("key") or ""), bool(body.get("allow")))
        mon.touch()
        return web.json_response({"ok": ok, "pending": mon.lan_pair.pending()})

    async def lan_logout(request):
        mon.lan.logout(request.cookies.get(lanmod.COOKIE))
        resp = web.json_response({"ok": True})
        resp.del_cookie(lanmod.COOKIE, path="/")
        return resp

    async def lan_me(request):
        return web.json_response({"remote": bool(request.get(REMOTE_KEY)), "mode": mon.cfg["lan"]["mode"]})

    async def lan_get(_):
        return web.json_response({"ok": True, **(await mon.lan_public())})

    async def lan_post(request):
        try:
            body = await request.json()
            pw = body.pop("password", None)
            body.pop("gen", None)
            new = normalize_lan(body, mon.cfg["lan"])
            rotate = False
            if pw is not None and pw != "********":
                pw = str(pw)
                if len(pw) < lanmod.MIN_PW:
                    raise ValueError(tr("Salasanan pitää olla vähintään {n} merkkiä", n=lanmod.MIN_PW))
                h = lanmod.hash_password(pw)
                secret_store.save_field(new, "pw", "lan-password", h)
                mon.lan_hash = h
                rotate = True                           # salasanan vaihto kirjaa etälaitteet ulos
            if new["enabled"] and not mon.lan_hash:
                raise ValueError(tr("Aseta salasana"))
            if new["mode"] != mon.cfg["lan"]["mode"]:
                rotate = True
            mon.cfg["lan"] = new
            if rotate:
                mon.lan_logout_all(save=False)
            mon.save_config()
            await mon.lan_apply()
            return web.json_response({"ok": True, **(await mon.lan_public()), "config": mon.public_config()})
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)

    async def lan_logout_all(_):
        mon.lan_logout_all()
        return web.json_response({"ok": True, **(await mon.lan_public())})

    def _fw_exe() -> str:
        return sys.executable if getattr(sys, "frozen", False) else ""

    async def rptmap_seen(_):
        """Selain kertoo toistinkartan olevan näkyvissä: laitteiden sijainteja haetaan vain silloin."""
        mon.rptmap.wanted = time.time() + 180
        return web.json_response({"ok": True})

    async def lan_fw_get(_):
        st = await asyncio.to_thread(lanmod.firewall_status, mon.cfg["lan"]["port"], _fw_exe())
        if st.get("error"):
            log.warning("Lähiverkko: palomuurin tila: %s", st["error"])
        return web.json_response({"ok": True, **st})

    async def lan_fw_post(_):
        ok, msg = await asyncio.to_thread(lanmod.firewall_allow, mon.cfg["lan"]["port"], _fw_exe())
        st = await asyncio.to_thread(lanmod.firewall_status, mon.cfg["lan"]["port"], _fw_exe())
        log.info("Lähiverkko: palomuurisääntö: %s; tila nyt %s (ohjelma %s)", msg, st, _fw_exe() or "-")
        if ok and not st.get("rule"):
            msg = tr("Sääntö lisättiin, mutta sitä ei löydy tarkistuksessa") + f" ({msg}; {st.get('error') or ''})"
        return web.json_response({**st, "ok": ok, **({} if ok and st.get("rule") else {"error": msg})})

    async def lan_qr(request):
        url = request.query.get("u", "")
        ok = any(url == a for a in (await mon.lan_public())["addresses"])
        svg = lanmod.qr_svg(url) if ok else None
        if not svg:
            raise web.HTTPNotFound()
        return web.Response(text=svg, content_type="image/svg+xml")

    async def lan_ca(_):
        from . import tlsca
        try:
            pem = await asyncio.to_thread(tlsca.ca_pem, mon.tls_dir)
        except OSError:
            raise web.HTTPNotFound() from None
        return web.Response(body=pem, content_type="application/x-x509-ca-cert",
                            headers={"Content-Disposition": 'attachment; filename="bmmonitor-ca.crt"',
                                     "X-Content-Type-Options": "nosniff"})

    async def touch_icon(request):
        name = "favicon-32.png" if request.path.endswith(".ico") else "apple-touch-icon.png"
        return web.FileResponse(STATIC_DIR / "icons" / name, headers={"Cache-Control": "max-age=86400"})

    app.router.add_get(lanmod.CA_PATH, lan_ca)
    for _p in lanmod.TOUCH_ICONS:
        app.router.add_get(_p, touch_icon)
    app.router.add_get("/login", lan_login_page)
    app.router.add_post("/api/lan/login", lan_login)
    app.router.add_post("/api/lan/pair", lan_pair)
    app.router.add_get("/api/lan/pair", lan_pair)
    app.router.add_post("/api/lan/pair/decide", lan_pair_decide)
    app.router.add_post("/api/lan/logout", lan_logout)
    app.router.add_get("/api/lan/me", lan_me)
    app.router.add_get("/api/lan", lan_get)
    app.router.add_post("/api/lan", lan_post)
    app.router.add_post("/api/lan/logout_all", lan_logout_all)
    app.router.add_get("/api/lan/qr.svg", lan_qr)
    app.router.add_get("/api/rptmap/seen", rptmap_seen)
    app.router.add_get("/api/lan/firewall", lan_fw_get)
    app.router.add_post("/api/lan/firewall", lan_fw_post)
    app.router.add_get("/", index)
    app.router.add_get("/car", car_page)
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/ws/hose", hose_relay)
    app.router.add_get("/api/push", push_info)
    app.router.add_post("/api/activations/ref", act_ref)
    app.router.add_get("/api/activations/assist", assist_get)
    app.router.add_post("/api/activations/assist/update", assist_update)
    app.router.add_post("/api/activations/assist/start", assist_start)
    app.router.add_post("/api/activations/assist/stop", assist_stop)
    app.router.add_post("/api/activations/assist/announce", assist_announce)
    app.router.add_post("/api/activations/selfspot", act_selfspot)
    app.router.add_get("/api/activations/park", act_park)
    app.router.add_post("/api/push/subscribe", push_subscribe)
    app.router.add_post("/api/push/update", push_update)
    app.router.add_post("/api/push/remove", push_remove)
    app.router.add_post("/api/push/test", push_test)
    app.router.add_get("/sw.js", service_worker)
    app.router.add_get("/api/snapshot", snapshot_http)
    app.router.add_post("/api/clientlog", client_log)
    app.router.add_get("/api/config", get_config)
    app.router.add_post("/api/config", post_config)
    app.router.add_get("/api/config/export", config_backup)
    app.router.add_get("/api/backup", backup_list)
    app.router.add_post("/api/backup", backup_do)
    app.router.add_get("/api/backup/file", backup_file)
    app.router.add_post("/api/backup/import", backup_import)
    app.router.add_post("/api/config/restore", config_restore)
    app.router.add_post("/api/clear", clear)
    app.router.add_get("/static/app.js", app_js)
    app.router.add_static("/static", STATIC_DIR)
    return app


def _can_bind(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if sys.platform != "win32":
            # kuten aiohttp: suljetun yhteyden TIME_WAIT-tila ei estä samaa porttia
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def free_port(preferred: int, wait: float = 0) -> int:
    """Ensisijaisesti sama portti (selainvälilehti yhdistää siihen uudelleen); tarvittaessa odotetaan."""
    deadline = time.time() + wait
    while not _can_bind(preferred) and time.time() < deadline:
        time.sleep(0.5)
    for port in range(preferred, preferred + 50):
        if _can_bind(port):
            return port
    raise RuntimeError(tr("Vapaata porttia ei löytynyt"))


def running_instance(port: int) -> bool:
    """Onko ohjelma jo käynnissä tässä portissa?"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1.5) as r:
            return json.loads(r.read().decode()).get("app") == APP_ID
    except Exception:  # noqa: BLE001
        return False


async def run(args, ui=None):
    cfg_path = Path(args.config) if args.config else config_dir() / "config.json"
    mon = Monitor(cfg_path, demo=args.demo)
    try:
        await _run(args, mon, cfg_path, ui)
    finally:
        if ui is not None:
            ui.cancel()
            ui.server_stopped()


def start_loop_watchdog(loop, limit: float = 10.0) -> None:
    """Vianetsintä: jos tapahtumasilmukka on jumissa yli `limit` s, kaikkien säikeiden pinot lokiin."""
    import faulthandler
    import threading
    state = {"beat": time.monotonic(), "dumped": 0.0}

    def beat():
        state["beat"] = time.monotonic()
        loop.call_later(1.0, beat)
    loop.call_soon(beat)

    def watch():
        while not loop.is_closed():
            time.sleep(2)
            lag = time.monotonic() - state["beat"]
            if lag > limit and time.monotonic() - state["dumped"] > 300:
                state["dumped"] = time.monotonic()
                log.warning("Ohjelman pääsilmukka jumissa %.0f s – säikeiden tila:", lag)
                try:
                    for h in logging.getLogger().handlers:
                        h.flush()
                    faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
                except Exception:  # noqa: BLE001
                    pass
    threading.Thread(target=watch, name="loop-watchdog", daemon=True).start()


def show_running(port: int) -> bool:
    """Pyydä jo käynnissä olevaa ohjelmaa näyttämään oma ikkunansa."""
    import urllib.request
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/ui/show", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return bool(json.loads(r.read().decode()).get("ok"))
    except Exception:  # noqa: BLE001
        return False


async def _run(args, mon, cfg_path, ui):
    if not cfg_path.exists():
        mon.save_config()
    preferred = args.port or int(mon.cfg.get("port", 8765))
    if args.wait_for_exit:   # päivityksen jälkeen: odota, että vanha versio on sulkeutunut
        for _ in range(60):
            if not running_instance(preferred):
                break
            await asyncio.sleep(0.5)
    if not args.demo and running_instance(preferred):
        url = f"http://127.0.0.1:{preferred}/"
        print(f"{APP_NAME} on jo käynnissä: {url}")
        if not args.no_browser and not show_running(preferred):
            webbrowser.open(url)
        return
    port = free_port(preferred, wait=30 if args.wait_for_exit else 0)

    runner = web.AppRunner(make_app(mon))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    mon.runner, mon.local_port = runner, port
    await mon.lan_apply()
    url = f"http://127.0.0.1:{port}/"
    print(f"{APP_NAME} {__version__} käynnissä: {url}")
    print(f"Asetukset: {cfg_path}")
    print("Lopeta painamalla Ctrl+C tai Ohjelma → Sulje ohjelma.")
    log.info("%s %s käynnissä: %s", APP_NAME, __version__, url)
    if ui is not None:
        mon.ui = ui
        loop = asyncio.get_running_loop()
        ui.server_started(url, lambda: loop.call_soon_threadsafe(mon.shutdown_event.set))
    elif not args.no_browser:
        webbrowser.open(url)

    tasks = [asyncio.create_task(mon.broadcast_loop()), asyncio.create_task(mon.load_tg_names()),
             asyncio.create_task(mon.hub.run()), asyncio.create_task(mon.devmon.run()),
             asyncio.create_task(mon.services.run())]
    tasks.append(asyncio.create_task(mon.checkin.run()))
    tasks.append(asyncio.create_task(mon.aprsrx.run()))
    tasks.append(asyncio.create_task(mon.station.run()))
    tasks.append(asyncio.create_task(mon.gps.run()))
    tasks.append(asyncio.create_task(mon.wsjtx.run()))
    tasks.append(asyncio.create_task(mon.nets.run()))
    tasks.append(asyncio.create_task(mon.qso.run()))
    tasks.append(asyncio.create_task(mon.pskr.run()))
    tasks.append(asyncio.create_task(mon.ais.run()))
    tasks.append(asyncio.create_task(mon.adsb.run()))
    tasks.append(asyncio.create_task(mon.act.run()))
    tasks.append(asyncio.create_task(mon.winlink.run()))
    tasks.append(asyncio.create_task(mon.lan_tls_watch()))
    tasks.append(asyncio.create_task(mon.push.run(mon.alert_text)))
    tasks.append(asyncio.create_task(mon.quiet.run()))
    tasks.append(asyncio.create_task(mon.backups.run()))
    tasks.append(asyncio.create_task(mon.ranges.run()))
    tasks.append(asyncio.create_task(mon.gpswatch.run()))
    tasks.append(asyncio.create_task(mon.rxwatch.run()))
    tasks.append(asyncio.create_task(mon.trip.run()))
    tasks.append(asyncio.create_task(mon.heardme.run()))
    tasks.append(asyncio.create_task(mon.prop.run()))
    tasks.append(asyncio.create_task(mon.prop.run_rbn()))
    tasks.append(asyncio.create_task(mon.hf.run()))
    tasks.append(asyncio.create_task(mon.tropo.run()))
    tasks.append(asyncio.create_task(mon.rptmap.run()))
    tasks.append(asyncio.create_task(mon.openspot.run()))
    tasks.append(asyncio.create_task(mon.acars.run()))
    tasks.append(asyncio.create_task(mon.sdr.run()))
    start_loop_watchdog(asyncio.get_running_loop())
    if not args.demo:
        tasks.append(asyncio.create_task(mon.updater.run()))
    tasks.append(asyncio.create_task(demo_loop(mon) if args.demo else bm_loop(mon)))
    try:
        await mon.shutdown_event.wait()
    finally:
        for t in tasks:
            t.cancel()
        # avoimet selainyhteydet kiinni, muuten aiohttp odottaa niitä sulkiessaan jopa minuutin
        for ws in list(mon.clients):
            try:
                await asyncio.wait_for(ws.close(code=1001, message=b"shutdown"), 2)
            except Exception:  # noqa: BLE001
                pass
        await runner.cleanup()
        mon.station.counts.save(force=True)
        mon.heardme.save(force=True)
        mon.rptmap.save_last()
        mon.aprsrx.close()
        mon.qso.close()
        mon.ranges.close()
        mon.winlink.rigprocs.stop_all()


def main():
    ap = argparse.ArgumentParser(prog="bmmonitor", description=f"{APP_NAME} – BrandMeister, APRS, loki, check-in, satelliitit ja hälytykset")
    ap.add_argument("--port", type=int, default=0, help="paikallinen portti (oletus 8765)")
    ap.add_argument("--no-browser", action="store_true",
                    help="älä avaa selainta automaattisesti (omassa ikkunassa: käynnisty taustalle)")
    ap.add_argument("--browser", action="store_true", help="käytä selainta, vaikka oma ikkuna on valittu")
    ap.add_argument("--config", help="asetustiedoston polku")
    ap.add_argument("--demo", action="store_true", help="keksitty testiliikenne, ei yhteyttä BM:ään")
    ap.add_argument("--wait-for-exit", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--check-secrets", metavar="FILE", help=argparse.SUPPRESS)
    ap.add_argument("--diag", action="store_true", help="vianetsintä: näytä mitä BM lähettää (30 s)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    if args.diag:
        diagnose()
        return
    if args.check_secrets:          # julkaisun itsetesti: toimiiko salasanavarasto paketissa
        from . import secret_store
        ok = secret_store.put("selftest", "x1") and secret_store.get("selftest") == "x1"
        secret_store.delete("selftest")
        backend = secret_store._backend.get_keyring() if secret_store._backend else None
        Path(args.check_secrets).write_text(f"secrets {'OK' if ok else 'UNAVAILABLE'} {backend}\n", encoding="utf-8")
        return
    # Ilman komentoikkunaa (Windows .exe / macOS .app) tulosteet ja loki menevät tiedostoon. macOS:n .app saa
    # Finderistä käynnistettynä tulosteen /dev/nulliin (ei None), joten pakettiversiossa aina tiedostoon:
    # muuten lopetuksen tai päivityksen aikainen kaatuminen ei jää mihinkään talteen.
    mac_app = sys.platform == "darwin" and getattr(sys, "frozen", False) and not sys.stderr.isatty() if sys.stderr else False
    if sys.stdout is None or sys.stderr is None or mac_app:
        logf = config_dir() / "monitor.log"
        try:
            if logf.exists() and logf.stat().st_size > 2_000_000:
                logf.replace(logf.with_suffix(".old.log"))
        except OSError:
            pass
        stream = open(logf, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = stream if mac_app else (sys.stdout or stream)
        sys.stderr = stream if mac_app else (sys.stderr or stream)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S",
                        stream=sys.stderr)
    feedback.install_memory_log()
    try:
        import faulthandler
        faulthandler.enable(file=sys.stderr)
    except Exception:  # noqa: BLE001
        pass
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    if sys.platform.startswith("linux") and not getattr(args, "demo", False):
        from . import linuxdesk
        linuxdesk.ensure()          # sovellusvalikon käynnistin ja kuvake (myös telakkaan kiinnitetty)
    if use_window(args):
        run_windowed(args)
        return
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass


def use_window(args) -> bool:
    """Oma ikkuna, jos se on valittu asetuksissa ja mahdollinen tällä koneella."""
    if args.browser or args.diag:
        return False
    cfg_path = Path(args.config) if args.config else config_dir() / "config.json"
    ui = (safefile.read_dict(cfg_path) or safefile.read_dict(safefile.bak_path(cfg_path)) or {}).get("ui", "window")
    return ui != "browser" and desktop.available()


def run_windowed(args) -> None:
    """Palvelin omassa säikeessään, ikkuna pääsäikeessä (macOS vaatii käyttöliittymän pääsäikeeseen)."""
    import threading
    # --no-browser ilman --wait-for-exit = käynnistys Windowsin mukana: ikkuna piiloon, kuvake näkyviin.
    # Päivityksen jälkeen (--wait-for-exit) ikkuna avataan, koska vanhan version ikkuna sulkeutui.
    cfg_path = Path(args.config) if args.config else config_dir() / "config.json"
    light = (safefile.read_dict(cfg_path) or safefile.read_dict(safefile.bak_path(cfg_path)) or {}).get("theme") == "light"
    ui = desktop.Desktop(start_hidden=args.no_browser and not args.wait_for_exit, light=light)
    errors = []

    def server():
        try:
            asyncio.run(run(args, ui))
        except Exception as e:  # noqa: BLE001
            errors.append(e)
            log.exception("Palvelin pysähtyi virheeseen")
    t = threading.Thread(target=server, name="server")
    t.start()
    ui.ready.wait()
    if ui.url is None:            # ohjelma oli jo käynnissä (ikkuna näytettiin) tai käynnistys epäonnistui
        t.join()
        return
    log.info("Käyttöliittymä omassa ikkunassa%s", " (piilossa, kuvake ilmaisinalueella)" if ui.start_hidden else "")
    try:
        ui.run(config_dir() / "webview")
    except Exception:  # noqa: BLE001
        log.exception("Omaa ikkunaa ei voitu avata – käytetään selainta")
        if not ui.start_hidden:
            webbrowser.open(ui.url)
        ui.window = None
        t.join()
        return
    # ikkuna suljettu: sammutetaan palvelin, jos se on vielä käynnissä
    if t.is_alive() and ui.on_quit:
        ui.on_quit()
    t.join(30)
    if sys.platform == "darwin":
        # Pythonin lopetus purkaisi WKWebView- ja AppKit-olioita väärässä järjestyksessä ja väärästä säikeestä,
        # mikä näkyy macOS:ssä kaatumisena ("lopetti odottamatta"). Palvelin on jo tallentanut tilansa.
        log.info("Ohjelma suljettu")
        logging.shutdown()
        for f in (sys.stdout, sys.stderr):
            try:
                f.flush()
            except Exception:  # noqa: BLE001
                pass
        os._exit(0)


if __name__ == "__main__":
    main()
