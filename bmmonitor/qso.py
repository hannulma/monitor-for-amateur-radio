"""Loki: yhteyksien (QSO) tunnistus BrandMeisterin puheluista, paikallinen loki ja QRZ Logbook -synkronointi.

Tunnistus: kun oma kutsu ja toinen asema vuorottelevat samassa puheryhmässä niin, että oman vuoron jälkeen
toinen vastaa ja sinä puhut vielä uudelleen (oma–toinen–oma, siis myös toinen–oma–toinen–oma), ja vuorojen väli
on enintään QSO_GAP sekuntia, syntyy yhteysehdokas. Pelkkä toinen–oma–toinen ei riitä: check-in-netissä
nettijohtaja kutsuu, asema kuittautuu ja nettijohtaja kuittaa – se ei ole yhteys. Ehdokas päättyy,
kun QSO_QUIET sekuntia on hiljaista. Yksityispuhelu omaan kutsuun tai omasta kutsusta on aina ehdokas.
Käyttäjä lisää ehdokkaan lokiin (tai ohittaa sen); lokiin lisätty yhteys lähetetään valittuihin palveluihin
(QRZ Logbook, eQSL, HamQTH, Wavelog/Cloudlog, Club Log, HRDLog.net). WSJT-X/JTDX:n kirjaamat yhteydet tulevat
lokiin suoraan (wsjtx.py). BrandMeisterin kautta pidetyt yhteydet ovat internet-avusteisia (ADIF PROP_MODE=INTERNET);
kunkin palvelun kohdalla voi valita, ettei niitä lähetetä.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import re
import sqlite3
import time
from collections import deque
from pathlib import Path
from urllib.parse import parse_qs

from . import __version__, contest, dxcc, secret_store
from .i18n import tr
from .qsl import AUTO_EVERY, QSL_SERVICES
from .qsl import BAND_RE as _QSL_BAND_RE


def qsl_band_ok(b: str) -> bool:
    return bool(_QSL_BAND_RE.match(b or ""))

log = logging.getLogger("bmmonitor.qso")

QSO_GAP = 180          # s: vuorojen suurin väli
QSO_QUIET = 600        # s: tämän jälkeen ehdokas on päättynyt
TURN_KEEP = 1800       # s: puheryhmän vuorot muistissa
CAND_KEEP = 7 * 86400  # s: käsittelemätön ehdokas säilyy (myös uudelleenkäynnistyksen yli) viikon
QRZ_URL = "https://logbook.qrz.com/api"
QRZ_RETRY = 300        # s: verkkovirheen jälkeen uusi yritys
EQSL_URL = "https://www.eqsl.cc/qslcard/ImportADIF.cfm"
HAMQTH_API = "https://www.hamqth.com/api/v2"
WAVELOG_QSO = "/index.php/api/qso"                  # Wavelog ja Cloudlog (API v1, sama muoto)
WAVELOG_STATIONS = "/index.php/api/station_info/"   # + avain: asemaprofiilit (myös avaimen testi)
CLUBLOG_RT = "https://clublog.org/realtime.php"     # yksi yhteys kerrallaan
CLUBLOG_BATCH = "https://clublog.org/putlogs.php"   # useampi kerralla (Club Login ohje: ei sarjana realtime.php:llä)
CLUBLOG_BATCH_MIN = 4                               # näin monta jonossa → eräsiirto
HRDLOG_URL = "https://robot.hrdlog.net/NewEntry.aspx"
EQSL_PASS_MAX = 14     # eQSL:n rajapinta ei hyväksy pidempää salasanaa (käyttäjien raportit)
SERVICES = ("qrz", "eqsl", "hamqth", "wavelog", "clublog", "hrdlog")
NO_EDIT = {"eqsl", "wavelog", "clublog"}    # palvelu ei tue muokkausta rajapinnassa: lähetetty jää ennalleen
SECRETS = {"qrz": ("qrz_key", "qrz-logbook-key"), "eqsl": ("eqsl_pass", "eqsl-password"),
           "hamqth": ("hamqth_key", "hamqth-api-key"), "lotw": ("lotw_pass", "lotw-password"),
           "wavelog": ("wavelog_key", "wavelog-api-key"), "clublog": ("clublog_pass", "clublog-app-password"),
           "clublog_api": ("clublog_api", "clublog-api-key"), "hrdlog": ("hrdlog_code", "hrdlog-upload-code")}
# Aktivointikohteet (ADIF 3.1.4): SOTA OH/LL-001, POTA FI-0012 (useampi pilkulla), WWFF OHFF-0123
REF_RE = {"sota_ref": re.compile(r"^[A-Z0-9]{1,4}/[A-Z0-9]{2}-\d{3}$"),
          "pota_ref": re.compile(r"^[A-Z0-9]{1,4}-\d{4,5}(?:@[A-Z0-9-]{2,6})?(?:,[A-Z0-9]{1,4}-\d{4,5}(?:@[A-Z0-9-]{2,6})?)*$"),
          "wwff_ref": re.compile(r"^[A-Z0-9]{1,4}FF-\d{4}$")}
# ADIF PROP_MODE: etenemistapa. Internet-avusteiset (BrandMeister, EchoLink, toistimet) eivät kelpaa useimpiin diplomeihin.
PROP_MODES = ("", "INTERNET", "RPT", "SAT", "ECH")
ASSISTED = {"INTERNET", "RPT", "ECH"}
NET_MODES = {"DMR", "DSTAR", "C4FM", "M17"}          # näillä tiloilla oletuksena INTERNET

DEFAULT_LOG = {
    "my_call": "",          # tyhjä = Laitteet-osion oma kutsu tai APRS-IS-tunnus
    "my_grid": "",
    "rst": "59",
    "band": "70cm",         # käytetään, jos taajuus ei ole tiedossa
    "detect": True,         # tunnista yhteysehdokkaat BrandMeisterin puheluista
    "mode": "DMR",          # käsin lisättävien yhteyksien oletustila
    "qrz": False,           # lähetä lokiin lisätyt QRZ Logbookiin
    "qrz_inet": True,       # lähetä myös internet-avusteiset (PROP_MODE INTERNET/RPT/ECH)
    # "qrz_key": salasanavarastossa (qrz-logbook-key)
    "eqsl": False, "eqsl_user": "", "eqsl_qth": "", "eqsl_inet": True,
    # "eqsl_pass": salasanavarastossa (eqsl-password)
    "hamqth": False, "hamqth_inet": True,
    # "hamqth_key": salasanavarastossa (hamqth-api-key)
    # Wavelog / Cloudlog (oma tai palveluntarjoajan palvelin): osoite, asemaprofiilin numero; avain salasanavarastossa
    "wavelog": False, "wavelog_inet": True, "wavelog_url": "", "wavelog_station": "",
    # Club Log: sähköposti, sovellussalasana (salasanavarastossa), kutsu (tyhjä = oma); ohjelman API-avain koonnissa
    "clublog": False, "clublog_inet": False, "clublog_email": "", "clublog_call": "",
    # HRDLog.net: kutsu (tyhjä = oma), upload code salasanavarastossa
    "hrdlog": False, "hrdlog_inet": True, "hrdlog_call": "",
    "lotw_user": "",        # LoTW: vain vahvistusten haku (lähetys vaatii TQSL:n)
    # "lotw_pass": salasanavarastossa (lotw-password)
    "qsl_auto": True,       # hae vahvistukset käytössä olevista palveluista automaattisesti (12 h välein)
    "pskr": False,          # ilmoita kirjatut suorat radioyhteydet PSK Reporteriin
    "pskr_test": False,     # koelähetys PSK Reporterin testivastaanottimeen (ei julkaista)
    "pskr_grid": 4,         # oma lokaattori 4 tai 6 merkkiä
    "contest": contest.DEFAULT_CONTEST,     # kilpailutila, tuplatarkistus, sarjanumerot ja Cabrillo-otsakkeet
}


def default_prop(label: str) -> str:
    return "INTERNET" if label in NET_MODES else ""

# Tila käyttöliittymän nimellä → ADIF MODE / SUBMODE (ADIF 3.1). Pikapainikkeet ensin.
MODES = {
    "SSB": ("SSB", ""), "CW": ("CW", ""), "AM": ("AM", ""), "FM": ("FM", ""), "RTTY": ("RTTY", ""),
    "PSK31": ("PSK", "PSK31"), "DSTAR": ("DIGITALVOICE", "DSTAR"), "DMR": ("DIGITALVOICE", "DMR"),
    "C4FM": ("DIGITALVOICE", "C4FM"),
    "LSB": ("SSB", "LSB"), "USB": ("SSB", "USB"), "FT8": ("FT8", ""), "FT4": ("MFSK", "FT4"), "JS8": ("MFSK", "JS8"),
    "Q65": ("MFSK", "Q65"), "JT65": ("JT65", ""), "JT9": ("JT9", ""), "MSK144": ("MSK144", ""),
    "PSK63": ("PSK", "PSK63"), "PSK125": ("PSK", "PSK125"), "OLIVIA": ("OLIVIA", ""), "CONTESTI": ("CONTESTI", ""),
    "THOR": ("THOR", ""), "DOMINO": ("DOMINO", ""), "HELL": ("HELL", ""), "MFSK": ("MFSK", ""), "SSTV": ("SSTV", ""),
    "FAX": ("FAX", ""), "ATV": ("ATV", ""), "PKT": ("PKT", ""), "M17": ("DIGITALVOICE", "M17"),
    "FREEDV": ("DIGITALVOICE", "FREEDV"), "DIGITALVOICE": ("DIGITALVOICE", ""),
}
PHONE = {"SSB", "AM", "FM", "DIGITALVOICE"}      # puhetilat: raportti RS (59), muut RST (599)


def mode_label(mode: str | None, submode: str | None) -> str:
    return (submode or mode or "").upper()


def default_rst(label: str) -> str:
    return "59" if MODES.get(label, ("", ""))[0] in PHONE else "599"


BANDS = [(1.8, 2.0, "160m"), (3.5, 4.0, "80m"), (5.06, 5.45, "60m"), (7.0, 7.3, "40m"), (10.1, 10.15, "30m"),
         (14.0, 14.35, "20m"), (18.068, 18.168, "17m"), (21.0, 21.45, "15m"), (24.89, 24.99, "12m"),
         (28.0, 29.7, "10m"), (50.0, 54.0, "6m"), (70.0, 71.0, "4m"), (144.0, 148.0, "2m"), (222.0, 225.0, "1.25m"),
         (420.0, 450.0, "70cm"), (902.0, 928.0, "33cm"), (1240.0, 1300.0, "23cm")]
BAND_NAMES = [b for _, _, b in BANDS]
CALL_RE = re.compile(r"^([A-Z0-9]{1,4}/)?[A-Z0-9]{1,4}[0-9][A-Z0-9]{0,4}(/[A-Z0-9]{1,4})?$")
GRID_RE = re.compile(r"^[A-R]{2}[0-9]{2}([A-X]{2}([0-9]{2})?)?$", re.I)


def base_call(c: str) -> str:
    c = (c or "").strip().upper()
    return re.split(r"[-/ ]", c)[0] if c else ""


def band_for(freq_mhz: float | None) -> str:
    if not freq_mhz:
        return ""
    for lo, hi, name in BANDS:
        if lo <= freq_mhz <= hi:
            return name
    return ""


def parse_freq(v) -> float | None:
    """BrandMeisterin laitteen taajuus ('434.5000', '434500000', 434.5) MHz:inä."""
    try:
        f = float(str(v).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None
    if f <= 0:
        return None
    while f > 100000:          # Hz / kHz → MHz
        f /= 1000.0
    return round(f, 6)


def _utc(ts: float, fmt: str) -> str:
    return time.strftime(fmt, time.gmtime(float(ts)))


def _adif_field(name: str, value) -> str:
    if value is None or value == "":
        return ""
    v = str(value)
    return f"<{name}:{len(v.encode('utf-8'))}>{v}"


def qso_adif(q: dict, export: bool = False) -> str:
    """Yksi yhteys ADIF-tietueena (<eor> lopussa). export: myös vahvistukset (QSL) tiedostoon."""
    parts = [
        _adif_field("CALL", q["call"]),
        _adif_field("QSO_DATE", _utc(q["start"], "%Y%m%d")),
        _adif_field("TIME_ON", _utc(q["start"], "%H%M%S")),
        _adif_field("QSO_DATE_OFF", _utc(q["end"], "%Y%m%d") if q.get("end") else ""),
        _adif_field("TIME_OFF", _utc(q["end"], "%H%M%S") if q.get("end") else ""),
        _adif_field("BAND", q.get("band")),
        _adif_field("FREQ", f"{q['freq']:.6f}".rstrip("0").rstrip(".") if q.get("freq") else ""),
        _adif_field("FREQ_RX", f"{q['freq_rx']:.6f}".rstrip("0").rstrip(".") if q.get("freq_rx") else ""),
        _adif_field("MODE", q.get("mode") or "DIGITALVOICE"),
        _adif_field("SUBMODE", q.get("submode") or ("" if q.get("mode") else "DMR")),   # tila puuttuu: vanha DMR-oletus
        _adif_field("RST_SENT", q.get("rst_sent")),
        _adif_field("RST_RCVD", q.get("rst_rcvd")),
        _adif_field("NAME", q.get("name")),
        _adif_field("QTH", q.get("qth")),
        _adif_field("GRIDSQUARE", (q.get("grid") or "").upper()),
        _adif_field("COMMENT", q.get("comment")),
        _adif_field("STATION_CALLSIGN", q.get("my_call")),
        _adif_field("MY_GRIDSQUARE", (q.get("my_grid") or "").upper()),
        _adif_field("PROP_MODE", q.get("prop_mode")),
        _adif_field("SOTA_REF", q.get("sota_ref")),
        _adif_field("POTA_REF", q.get("pota_ref")),
        _adif_field("WWFF_REF", q.get("wwff_ref")),
        _adif_field("CONTEST_ID", q.get("contest_id")),
        _adif_field("STX" if str(q.get("stx") or "").isdigit() else "STX_STRING", q.get("stx")),
        _adif_field("SRX" if str(q.get("srx") or "").isdigit() else "SRX_STRING", q.get("srx")),
        _adif_field("DXCC", q.get("dxcc")),
        _adif_field("MY_SOTA_REF", q.get("my_sota_ref")),
        _adif_field("MY_POTA_REF", q.get("my_pota_ref")),
        _adif_field("MY_WWFF_REF", q.get("my_wwff_ref")),
        _adif_field("QSL_VIA", q.get("qsl_via")),
    ]
    if export:
        if q.get("card_sent"):
            parts += [_adif_field("QSL_SENT", "Y"), _adif_field("QSL_SDATE", q["card_sent"])]
        if q.get("card_rcvd"):
            parts += [_adif_field("QSL_RCVD", "Y"), _adif_field("QSL_RDATE", q["card_rcvd"])]
        for svc, f in (("eqsl", "EQSL"), ("lotw", "LOTW")):
            v = q.get(f"qsl_{svc}")
            if v:
                parts += [_adif_field(f"{f}_QSL_RCVD", "Y"), _adif_field(f"{f}_QSLRDATE", v if len(v) == 8 else "")]
        if q.get("qsl_qrz"):
            parts += [_adif_field("APP_QRZLOG_STATUS", "C"),
                      _adif_field("APP_QRZLOG_QSLDATE", q["qsl_qrz"] if len(q["qsl_qrz"]) == 8 else "")]
    return "".join(parts) + "<eor>"


def adif_file(rows: list[dict]) -> str:
    head = (f"Monitor for Amateur Radio {__version__} ADIF export\n"
            + _adif_field("ADIF_VER", "3.1.4") + _adif_field("PROGRAMID", "MonitorForAmateurRadio")
            + _adif_field("PROGRAMVERSION", __version__) + _adif_field("CREATED_TIMESTAMP", _utc(time.time(), "%Y%m%d %H%M%S"))
            + "<eoh>\n")
    return head + "\n".join(qso_adif(r, export=True) for r in rows) + "\n"


def csv_file(rows: list[dict]) -> str:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["date_utc", "time_on", "time_off", "call", "name", "band", "freq", "mode", "prop_mode", "rst_sent",
                "rst_rcvd", "qth", "grid", "tg", "via", "comment", "qrz", "eqsl", "hamqth", "wavelog", "clublog", "hrdlog", "qsl_qrz", "qsl_eqsl",
                "qsl_lotw", "sota_ref", "pota_ref", "wwff_ref", "contest_id", "stx", "srx", "dxcc", "my_sota_ref", "my_pota_ref", "my_wwff_ref", "card_sent", "card_rcvd", "qsl_via"])
    for r in rows:
        w.writerow([_utc(r["start"], "%Y-%m-%d"), _utc(r["start"], "%H:%M"), _utc(r["end"], "%H:%M") if r.get("end") else "",
                    r["call"], r.get("name") or "", r.get("band") or "", r.get("freq") or "",
                    mode_label(r.get("mode"), r.get("submode")) or "DMR", r.get("prop_mode") or "",
                    r.get("rst_sent") or "", r.get("rst_rcvd") or "", r.get("qth") or "", r.get("grid") or "",
                    r.get("tg") or "", r.get("via") or "", r.get("comment") or "", r.get("qrz_status") or "",
                    r.get("eqsl_status") or "", r.get("hamqth_status") or "", r.get("wavelog_status") or "",
                    r.get("clublog_status") or "", r.get("hrdlog_status") or "", r.get("qsl_qrz") or "",
                    r.get("qsl_eqsl") or "", r.get("qsl_lotw") or "", r.get("sota_ref") or "", r.get("pota_ref") or "",
                    r.get("wwff_ref") or "", r.get("contest_id") or "", r.get("stx") or "", r.get("srx") or "",
                    r.get("dxcc") or "", r.get("my_sota_ref") or "", r.get("my_pota_ref") or "", r.get("my_wwff_ref") or "",
                    r.get("card_sent") or "", r.get("card_rcvd") or "", r.get("qsl_via") or ""])
    return out.getvalue()


def normalize_log(new: dict, old: dict) -> dict:
    out = dict(old)
    if "my_call" in new:
        c = str(new["my_call"] or "").strip().upper()
        if c and not CALL_RE.match(c):
            raise ValueError(tr("Virheellinen kutsu: {x}", x=c))
        out["my_call"] = c
    if "my_grid" in new:
        g = str(new["my_grid"] or "").strip()
        if g and not GRID_RE.match(g):
            raise ValueError(tr("Virheellinen lokaattori: {x}", x=g))
        out["my_grid"] = g[:2].upper() + g[2:4] + g[4:6].lower() + g[6:]
    if "rst" in new:
        out["rst"] = str(new["rst"] or "59").strip()[:3] or "59"
    if "band" in new:
        if new["band"] not in BAND_NAMES:
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["band"]))
        out["band"] = new["band"]
    if "mode" in new:
        m = str(new["mode"] or "").upper()
        if m not in MODES:
            raise ValueError(tr("Virheellinen arvo: {x}", x=m))
        out["mode"] = m
    if "pskr_grid" in new:
        out["pskr_grid"] = 6 if str(new["pskr_grid"]) == "6" else 4
    for k in ("detect", "qsl_auto", "pskr", "pskr_test") + SERVICES + tuple(f"{s}_inet" for s in SERVICES):
        if k in new:
            out[k] = bool(new[k])
    if "wavelog_url" in new:
        out["wavelog_url"] = wavelog_base(new["wavelog_url"])
    if "wavelog_station" in new:
        v = str(new["wavelog_station"] or "").strip()
        if v and not re.match(r"^\d{1,9}$", v):
            raise ValueError(tr("Virheellinen arvo: {x}", x=v))
        out["wavelog_station"] = v
    if "clublog_email" in new:
        e = str(new["clublog_email"] or "").strip()
        if e and (len(e) > 120 or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e)):
            raise ValueError(tr("Virheellinen sähköpostiosoite"))
        out["clublog_email"] = e
    for k in ("clublog_call", "hrdlog_call"):
        if k in new:
            c = str(new[k] or "").strip().upper()
            if c and not CALL_RE.match(c):
                raise ValueError(tr("Virheellinen kutsu: {x}", x=c))
            out[k] = c
    if "eqsl_user" in new:
        u = str(new["eqsl_user"] or "").strip().upper()
        if u and not re.match(r"^[A-Z0-9/]{3,20}$", u):
            raise ValueError(tr("Virheellinen kutsu: {x}", x=u))
        out["eqsl_user"] = u
    if "eqsl_qth" in new:
        out["eqsl_qth"] = str(new["eqsl_qth"] or "").strip()[:40]
    if "lotw_user" in new:
        out["lotw_user"] = str(new["lotw_user"] or "").strip()[:40]
    if "contest" in new:
        out["contest"] = contest.normalize_contest(new["contest"], old.get("contest") or {})
    if "cards" in new:
        from .qslcard import normalize_cards
        out["cards"] = normalize_cards(new["cards"], old.get("cards") or {})
    return out


def wavelog_base(v) -> str:
    """Wavelogin/Cloudlogin perusosoite: http(s)://palvelin[/polku], ilman /index.php… -loppua ja kauttaviivaa."""
    u = str(v or "").strip()
    if not u:
        return ""
    u = re.sub(r"/index\.php.*$", "", u, flags=re.I).rstrip("/")
    if not re.match(r"^https?://[A-Za-z0-9.\-\[\]:]+(/[A-Za-z0-9._~%\-/]*)?$", u) or len(u) > 200:
        raise ValueError(tr("Virheellinen osoite: {x}", x=u))
    return u


def adif_key(row: dict) -> dict:
    """Yhteyden tunniste palvelussa (HRDLog: poisto ennen muokatun lähetystä)."""
    return {"CALL": row["call"], "QSO_DATE": _utc(row["start"], "%Y%m%d"), "TIME_ON": _utc(row["start"], "%H%M%S"),
            "BAND": row.get("band") or ""}


class QsoDetector:
    """Yhteysehdokkaat puheluista. Kutsutaan jokaisesta päättyneestä lähetyksestä (Stop > 0)."""

    def __init__(self, mine):
        self.mine = mine                        # funktio: kutsu → onko oma
        self.turns: dict[str, deque] = {}       # puheryhmä → viimeisimmät vuorot
        self.cands: dict[str, dict] = {}        # ehdokas-id → ehdokas
        self.closed: dict[str, float] = {}      # lokiin lisätyt / ohitetut ehdokas-id:t
        self.seen: dict[tuple, float] = {}
        self.private_open: dict[str, tuple] = {}  # asema → (yksityispuhelu-ehdokkaan id, viimeisin vuoro)
        self.rev = 0
        self.db = None                          # QsoLog asettaa: ehdokkaat säilyvät uudelleenkäynnistyksen yli

    # ---------------- tallennus (qso_log.sqlite)
    def attach(self, db):
        self.db = db
        db.execute("CREATE TABLE IF NOT EXISTS candidates (id TEXT PRIMARY KEY, end REAL, data TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS candidates_closed (id TEXT PRIMARY KEY, t REAL)")
        now = time.time()
        db.execute("DELETE FROM candidates WHERE end < ?", (now - CAND_KEEP,))
        db.execute("DELETE FROM candidates_closed WHERE t < ?", (now - CAND_KEEP * 2,))
        db.commit()
        for cid, t in db.execute("SELECT id, t FROM candidates_closed"):
            self.closed[cid] = t
        for cid, data in db.execute("SELECT id, data FROM candidates"):
            try:
                c = json.loads(data)
            except ValueError:
                continue
            if cid not in self.closed:
                self.cands[cid] = c
        if self.cands:
            self.rev += 1

    def _save(self, cid: str):
        if self.db is None:
            return
        c = self.cands.get(cid)
        try:
            if c:
                self.db.execute("INSERT OR REPLACE INTO candidates (id, end, data) VALUES (?, ?, ?)",
                                (cid, c["end"], json.dumps(c, ensure_ascii=False)))
            else:
                self.db.execute("DELETE FROM candidates WHERE id = ?", (cid,))
            if cid in self.closed:
                self.db.execute("INSERT OR REPLACE INTO candidates_closed (id, t) VALUES (?, ?)", (cid, self.closed[cid]))
            self.db.commit()
        except Exception as e:  # noqa: BLE001
            log.warning("Ehdokkaan tallennus epäonnistui: %s", e)

    def on_event(self, p: dict, info: dict | None = None):
        stop = p.get("Stop") or 0
        start = p.get("Start") or 0
        if not stop or not start or stop < start:
            return
        call = base_call(p.get("SourceCall") or "")
        if not call:
            return
        key = (p.get("SourceID"), p.get("DestinationID"), int(float(start) // 3))
        if key in self.seen:
            return
        self.seen[key] = time.time()
        group = "private" not in [str(x).lower() for x in (p.get("CallTypes") or [])]
        own = self.mine(call)
        turn = {"start": float(start), "stop": float(stop), "call": call, "own": own,
                "name": p.get("SourceName") or "", "id": p.get("SourceID"), "ctx": p.get("ContextID"),
                "via": p.get("LinkCall") or p.get("LinkName") or "", "tg": p.get("DestinationID"),
                "tg_name": p.get("DestinationName") or ""}
        if not group:
            other = base_call(p.get("DestinationCall") or "")
            if own and other and not self.mine(other):
                self._private(other, turn, {})
            elif not own and other and self.mine(other):
                self._private(call, turn, turn)
            return
        k = f"TG:{p.get('DestinationID')}"
        q = self.turns.setdefault(k, deque(maxlen=200))
        q.append(turn)
        while q and turn["stop"] - q[0]["stop"] > TURN_KEEP:
            q.popleft()
        others = {t["call"] for t in q if not t["own"]} if own else {call}
        if not own and not any(t["own"] for t in q):
            return
        for other in others:
            self._chain(k, other, q)

    def _chain(self, k: str, other: str, q):
        seq = sorted([t for t in q if t["own"] or t["call"] == other], key=lambda t: t["start"])
        chain = [seq[-1]]
        for t in reversed(seq[:-1]):
            if chain[0]["start"] - t["stop"] > QSO_GAP:
                break
            chain.insert(0, t)
        # vuorot lohkoiksi (peräkkäiset saman puolen lähetykset yhdeksi); vaaditaan oma–toinen–oma
        blocks = [chain[0]["own"]] + [b["own"] for a, b in zip(chain, chain[1:]) if a["own"] != b["own"]]
        if not any(blocks[i] and not blocks[i + 1] and blocks[i + 2] for i in range(len(blocks) - 2)):
            return
        info = next((t for t in reversed(chain) if not t["own"]), {})
        self._upsert(f"{k}:{other}:{int(chain[0]['start'])}", other, chain, private=False, other_info=info)

    def _private(self, other: str, turn: dict, info: dict):
        """Yksityispuhelu: yksi ehdokas per asema niin kauan kuin puhutaan (hiljaisuus katkaisee)."""
        prev_cid, last = self.private_open.get(other, (None, 0.0))
        same = bool(prev_cid) and turn["start"] - last <= QSO_QUIET
        cid = prev_cid if same else f"P:{other}:{int(turn['start'])}"
        self.private_open[other] = (cid, max(last, turn["stop"]) if same else turn["stop"])
        c = self.cands.get(cid)
        prev = c["_turns"] if c else []
        self._upsert(cid, other, prev + [turn], private=True, other_info=info)

    def _upsert(self, cid: str, other: str, turns: list[dict], private: bool, other_info: dict):
        if cid in self.closed:
            return
        own_t = [t for t in turns if t["own"]]
        oth_t = [t for t in turns if not t["own"]]
        prev = self.cands.get(cid, {})
        self.cands[cid] = {
            "id": cid, "call": other, "name": other_info.get("name") or prev.get("name") or "",
            "start": min(t["start"] for t in turns), "end": max(t["stop"] for t in turns),
            "turns": len(turns), "own_turns": len(own_t), "other_turns": len(oth_t),
            "tg": None if private else turns[0].get("tg"), "tg_name": "" if private else turns[0].get("tg_name", ""),
            "private": private, "via": (oth_t[-1]["via"] if oth_t else ""),
            "my_via": own_t[-1]["via"] if own_t else "", "my_ctx": own_t[-1]["ctx"] if own_t else None,
            "_turns": turns[-50:],
        }
        self.rev += 1
        self._save(cid)

    def close(self, cid: str):
        self.cands.pop(cid, None)
        self.closed[cid] = time.time()
        self.rev += 1
        self._save(cid)

    def housekeeping(self):
        now = time.time()
        for cid, c in list(self.cands.items()):
            if now - c["end"] > CAND_KEEP:
                self.cands.pop(cid, None)
                self.rev += 1
                self._save(cid)
        for k, t in list(self.closed.items()):
            if now - t > CAND_KEEP * 2:
                self.closed.pop(k, None)
        for k, t in list(self.seen.items()):
            if now - t > TURN_KEEP * 2:
                self.seen.pop(k, None)
        if self.db is not None:
            try:
                self.db.execute("DELETE FROM candidates_closed WHERE t < ?", (now - CAND_KEEP * 2,))
                self.db.commit()
            except Exception:  # noqa: BLE001
                pass

    def snapshot(self) -> list[dict]:
        now = time.time()
        out = []
        for c in sorted(self.cands.values(), key=lambda c: -c["end"]):
            d = {k: v for k, v in c.items() if not k.startswith("_")}
            d["active"] = now - c["end"] < QSO_QUIET
            out.append(d)
        return out


class QsoLog:
    """Paikallinen loki (SQLite) ja synkronointi palveluihin (QRZ Logbook)."""

    FIELDS = ("call", "name", "start", "end", "band", "freq", "freq_rx", "mode", "submode", "rst_sent", "rst_rcvd",
              "qth", "grid", "comment", "tg", "via", "my_call", "my_grid", "prop_mode",
              "sota_ref", "pota_ref", "wwff_ref", "contest_id", "stx", "srx", "dxcc",
              "my_pota_ref", "my_wwff_ref", "my_sota_ref", "card_sent", "card_rcvd", "qsl_via")

    def __init__(self, mon, path: Path):
        self.mon = mon
        self.path = path
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._schema()
        self.rev = 0
        self.detector = QsoDetector(self.is_mine)
        self.detector.attach(self.db)
        self.secrets: dict[str, str] = {}
        moved_any = False
        for svc, (field, name) in SECRETS.items():
            self.secrets[svc], moved = secret_store.load_field(self.cfg, field, name)
            moved_any = moved_any or moved
        if moved_any:
            mon.save_config()
        self.qrz_state = {"ok": None, "error": None, "callsign": None, "count": None, "checked": None}
        self.svc_state = {s: {"ok": None, "error": None, "checked": None} for s in SERVICES[1:]}
        self.clublog_stop = False             # 403: Club Login ohje – ei uusia yrityksiä ennen tunnusten muutosta
        self.qsl_state = {s: {"ok": None, "error": None, "checked": self.meta_get(f"qsl_{s}_checked", 0.0, float),
                              "new": None, "matched": None, "unmatched": None} for s in QSL_SERVICES}
        self.qsl_busy = False
        self._pending_deletes: list[str] = []
        self._pending_hq_deletes: list[dict] = []
        self._pending_hrd_deletes: list[dict] = []
        self._wake = asyncio.Event()

    def _schema(self):
        """Taulut ja vanhojen versioiden puuttuvat sarakkeet (myös varmuuskopiosta palautetulle lokille)."""
        self.db.execute("""CREATE TABLE IF NOT EXISTS qsos (
            id INTEGER PRIMARY KEY AUTOINCREMENT, call TEXT NOT NULL, name TEXT, start REAL NOT NULL, end REAL,
            band TEXT, freq REAL, freq_rx REAL, mode TEXT, submode TEXT, rst_sent TEXT, rst_rcvd TEXT, qth TEXT,
            grid TEXT, comment TEXT, tg INTEGER, via TEXT, my_call TEXT, my_grid TEXT, source TEXT,
            created REAL, updated REAL,
            qrz_status TEXT, qrz_logid TEXT, qrz_error TEXT, qrz_time REAL)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS qsos_start ON qsos(start)")
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(qsos)")}
        if "prop_mode" not in cols:           # 0.17: etenemistapa; BrandMeisterista tunnistetut = INTERNET
            self.db.execute("ALTER TABLE qsos ADD COLUMN prop_mode TEXT")
            self.db.execute("UPDATE qsos SET prop_mode='INTERNET' WHERE source='candidate' OR submode IN ('DMR','DSTAR','C4FM','M17')")
        for svc in SERVICES[1:]:              # 0.34: myös wavelog, clublog, hrdlog
            for c, t in (("status", "TEXT"), ("logid", "TEXT"), ("error", "TEXT"), ("time", "REAL")):
                if f"{svc}_{c}" not in cols:
                    self.db.execute(f"ALTER TABLE qsos ADD COLUMN {svc}_{c} {t}")
        if "pskr" not in cols:                  # 0.26: PSK Reporter -ilmoituksen tila
            self.db.execute("ALTER TABLE qsos ADD COLUMN pskr TEXT")
        for c in ("sota_ref", "pota_ref", "wwff_ref", "contest_id"):     # 0.25: aktivointikohteet, JOTA
            if c not in cols:
                self.db.execute(f"ALTER TABLE qsos ADD COLUMN {c} TEXT")
        for c, t in (("stx", "TEXT"), ("srx", "TEXT"), ("dxcc", "INTEGER"),     # 0.35: kilpailusanomat, DXCC-maa,
                     ("my_pota_ref", "TEXT"), ("my_wwff_ref", "TEXT"), ("my_sota_ref", "TEXT"),   # oma aktivointikohde
                     ("card_sent", "TEXT"), ("card_rcvd", "TEXT"), ("qsl_via", "TEXT")):   # 0.36: paperiset QSL-kortit
            if c not in cols:
                self.db.execute(f"ALTER TABLE qsos ADD COLUMN {c} {t}")
        if "dxcc" not in cols:                  # vanhoille yhteyksille maa kutsun etuliitteestä
            rows = self.db.execute("SELECT id, call FROM qsos").fetchall()
            self.db.executemany("UPDATE qsos SET dxcc=? WHERE id=?", [(dxcc.lookup(r[1]), r[0]) for r in rows])
        for svc in QSL_SERVICES:                # 0.20: vahvistukset (päivä YYYYMMDD tai "Y")
            if f"qsl_{svc}" not in cols:
                self.db.execute(f"ALTER TABLE qsos ADD COLUMN qsl_{svc} TEXT")
        self.db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        self.db.commit()

    def replace_with(self, path: Path) -> int:
        """Korvaa lokin toisen lokitietokannan sisällöllä (varmuuskopion palautus). Palauttaa yhteyksien määrän."""
        self.db.commit()
        src = sqlite3.connect(str(path))
        try:
            src.backup(self.db)
        finally:
            src.close()
        self._schema()
        self.detector = QsoDetector(self.is_mine)
        self.detector.attach(self.db)
        self._changed()
        return self.count()

    # ---------------- asetukset ----------------
    @property
    def cfg(self) -> dict:
        return self.mon.cfg["log"]

    def my_call(self) -> str:
        c = self.cfg.get("my_call") or (self.mon.cfg.get("devices") or {}).get("my_call") or \
            (self.mon.cfg.get("messaging") or {}).get("login") or ""
        return base_call(c)

    def is_mine(self, call: str) -> bool:
        mc = self.my_call()
        return bool(mc) and base_call(call) == mc

    @property
    def qrz_key(self) -> str:
        return self.secrets.get("qrz", "")

    @qrz_key.setter
    def qrz_key(self, v: str):
        self.secrets["qrz"] = v

    def set_secret(self, svc: str, value: str):
        value = (value or "").strip()
        field, name = SECRETS[svc]
        self.secrets[svc] = value
        secret_store.save_field(self.cfg, field, name, value)
        if svc in ("clublog", "clublog_api"):
            self.clublog_stop = False
            svc = "clublog"
        if svc == "qrz":
            self.qrz_state = {"ok": None, "error": None, "callsign": None, "count": None, "checked": None}
        else:
            self.svc_state[svc] = {"ok": None, "error": None, "checked": None}
        if svc in QSL_SERVICES:
            self.qsl_state[svc].update(ok=None, error=None)
        if svc in SERVICES:
            # aiemmin tunnusten takia hylätyt yritetään uudelleen
            self.db.execute(f"UPDATE qsos SET {svc}_status='queued' WHERE {svc}_status='auth'")
            self.db.commit()
        self._changed()

    def set_qrz_key(self, key: str):
        self.set_secret("qrz", key)

    def _initial_status(self, svc: str, prop_mode: str | None) -> str | None:
        """Uuden yhteyden tila palvelussa: None = ei käytössä, skip = internet-avusteinen ohitettu, queued = jonoon."""
        if not self.cfg.get(svc):
            return None
        if (prop_mode or "") in ASSISTED and not self.cfg.get(f"{svc}_inet", True):
            return "skip"
        return "queued"

    # ---------------- tunnistus ----------------
    def on_event(self, p: dict):
        if not self.cfg.get("detect", True) or not self.my_call():
            return
        before = self.detector.rev
        self.detector.on_event(p)
        if self.detector.rev != before:
            self.mon.dirty = True

    def candidate_defaults(self, cid: str) -> dict | None:
        c = self.detector.cands.get(cid)
        if not c:
            return None
        dev = {}
        ctx = c.get("my_ctx")
        try:
            dev = self.mon.devmon.state.get(int(ctx), {}) if ctx is not None else {}
        except (TypeError, ValueError):
            dev = {}
        freq = parse_freq(dev.get("rx"))         # radio lähettää toistimen/hotspotin vastaanottotaajuudella
        freq_rx = parse_freq(dev.get("tx"))
        via = c.get("my_via") or c.get("via") or ""
        where = tr("yksityispuhelu") if c["private"] else f"TG {c['tg']}" + (f" {c['tg_name']}" if c.get("tg_name") else "")
        return {"call": c["call"], "name": c.get("name") or "", "start": c["start"], "end": c["end"], "mode_label": "DMR",
                "band": band_for(freq) or self.cfg.get("band") or "70cm", "freq": freq, "freq_rx": freq_rx,
                "rst_sent": self.cfg.get("rst") or "59", "rst_rcvd": self.cfg.get("rst") or "59",   # DMR = puhe
                "comment": f"BrandMeister {where}" + (f" via {via}" if via else ""),
                "tg": c.get("tg"), "via": via, "candidate": cid, "prop_mode": "INTERNET"}

    # ---------------- loki ----------------
    def _changed(self):
        self.rev += 1
        self.mon.dirty = True
        self._wake.set()

    changed = _changed

    def meta_get(self, k: str, default=None, conv=str):
        r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        try:
            return conv(r[0]) if r and r[0] is not None else default
        except (TypeError, ValueError):
            return default

    def set_pskr(self, ids, status: str):
        self.db.executemany("UPDATE qsos SET pskr=? WHERE id=?", [(status, int(i)) for i in ids])
        self.db.commit()
        self._changed()

    def meta_set(self, k: str, v):
        self.db.execute("INSERT INTO meta (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
        self.db.commit()

    def _clean(self, d: dict) -> dict:
        out = {}
        call = str(d.get("call") or "").strip().upper()
        if not CALL_RE.match(call):
            raise ValueError(tr("Virheellinen kutsu: {x}", x=call or "–"))
        out["call"] = call
        try:
            out["start"] = float(d.get("start"))
            out["end"] = float(d["end"]) if d.get("end") not in (None, "") else None
        except (TypeError, ValueError):
            raise ValueError(tr("Virheellinen aika")) from None
        if out["end"] is not None and out["end"] < out["start"]:
            out["end"] = out["start"]
        band = str(d.get("band") or "").strip()
        out["freq"] = parse_freq(d.get("freq")) if d.get("freq") not in (None, "") else None
        out["freq_rx"] = parse_freq(d.get("freq_rx")) if d.get("freq_rx") not in (None, "") else None
        # taajuus ratkaisee kaistan, jos ne ovat ristiriidassa
        out["band"] = band_for(out["freq"]) or (band if band in BAND_NAMES else self.cfg.get("band") or "70cm")
        grid = str(d.get("grid") or "").strip()
        if grid and not GRID_RE.match(grid):
            raise ValueError(tr("Virheellinen lokaattori: {x}", x=grid))
        out["grid"] = grid
        for k, n in (("name", 60), ("qth", 60), ("comment", 200), ("rst_sent", 3), ("rst_rcvd", 3), ("via", 30)):
            out[k] = str(d.get(k) or "").strip()[:n]
        label = str(d.get("mode_label") or "").upper() or mode_label(d.get("mode"), d.get("submode")) or \
            (self.cfg.get("mode") or "DMR")
        if label not in MODES:
            raise ValueError(tr("Virheellinen arvo: {x}", x=label))
        out["mode"], out["submode"] = MODES[label]
        if "prop_mode" in d and d.get("prop_mode") is not None:
            pm = str(d.get("prop_mode") or "").upper()
            if pm not in PROP_MODES:
                raise ValueError(tr("Virheellinen arvo: {x}", x=pm))
            out["prop_mode"] = pm
        else:
            out["prop_mode"] = default_prop(label)
        try:
            out["tg"] = int(d["tg"]) if d.get("tg") not in (None, "") else None
        except (TypeError, ValueError):
            out["tg"] = None
        for k, rx in REF_RE.items():
            for kk in (k, "my_" + k):               # toisen aseman kohde ja oma aktivointikohde
                v = str(d.get(kk) or "").strip().upper().replace(" ", "")
                if v and not rx.match(v):
                    raise ValueError(tr("Virheellinen kohde: {x}", x=v))
                out[kk] = v
        cid = str(d.get("contest_id") or "").strip().upper()
        if cid and not re.match(r"^[A-Z0-9_\-]{1,32}$", cid):
            raise ValueError(tr("Virheellinen arvo: {x}", x=cid))
        out["contest_id"] = cid
        for k in ("stx", "srx"):                    # kilpailusanoma (sarjanumero, kunta, vyöhyke…) ilman RST:tä
            v = " ".join(str(d.get(k) or "").upper().split())[:24]
            if v and not re.match(r"^[A-Z0-9/ \-]+$", v):
                raise ValueError(tr("Virheellinen arvo: {x}", x=v))
            out[k] = v
        try:
            dx = int(d.get("dxcc")) if d.get("dxcc") not in (None, "") else None
        except (TypeError, ValueError):
            dx = None
        out["dxcc"] = dx if dx and dxcc.entity(dx) else dxcc.lookup(call)
        for k in ("card_sent", "card_rcvd"):       # paperinen QSL-kortti: päivä YYYYMMDD (tyhjä = ei)
            v = re.sub(r"[-.\s]", "", str(d.get(k) or ""))
            if v and not re.match(r"^(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])$", v):
                raise ValueError(tr("Virheellinen päivämäärä: {x}", x=v))
            out[k] = v
        via = str(d.get("qsl_via") or "").strip().upper()[:20]
        if via and not re.match(r"^[A-Z0-9/ \-]+$", via):
            raise ValueError(tr("Virheellinen arvo: {x}", x=via))
        out["qsl_via"] = via
        out["my_call"] = self.my_call() or None
        out["my_grid"] = self.cfg.get("my_grid") or ""
        return out

    def clean_import(self, q: dict) -> dict:
        """ADIF-tuonnin tietue lokin muotoon. Tuntemattomat tilat, kaistat ja etenemistavat säilytetään sellaisinaan."""
        mode, sub = q.pop("adif_mode", ""), q.pop("adif_submode", "")
        label = sub or mode
        raw_mode = None
        if label in MODES:
            q["mode_label"] = label
        elif mode in MODES and MODES[mode] == (mode, ""):
            q["mode_label"] = mode
        else:
            if not mode:
                raise ValueError(tr("Virheellinen arvo: {x}", x="MODE"))
            raw_mode = (mode, sub)
            q["mode_label"] = "SSB"
        pm = q.get("prop_mode") or ""
        q["prop_mode"] = pm if pm in PROP_MODES else ""
        for k, rx in REF_RE.items():               # muiden ohjelmien kohdeviitteet: virheellinen ei kaada tuontia
            for kk in (k, "my_" + k):
                if q.get(kk) and not rx.match(str(q[kk]).replace(" ", "")):
                    q[kk] = ""
        if q.get("contest_id") and not re.match(r"^[A-Z0-9_\-]{1,32}$", q["contest_id"]):
            q["contest_id"] = ""
        band = q.get("band") or ""
        if q.get("freq") in ("", None):
            q.pop("freq", None)
        out = self._clean(q)
        if raw_mode:
            out["mode"], out["submode"] = raw_mode
        if pm and pm not in PROP_MODES:
            out["prop_mode"] = pm[:10]
        if not band_for(out.get("freq")) and band:
            out["band"] = band if (band in BAND_NAMES or qsl_band_ok(band)) else ""
        elif not out.get("freq") and not band:
            out["band"] = ""                      # ei arvata asetusten oletuskaistaa
        if q.get("my_call") and CALL_RE.match(q["my_call"]):
            out["my_call"] = q["my_call"]
        if q.get("my_grid") and GRID_RE.match(q["my_grid"]):
            out["my_grid"] = q["my_grid"]
        return out

    def insert_imported(self, q: dict, source: str, extra: dict) -> int:
        """Tuotu yhteys: ei lähetetä palveluihin automaattisesti (ne ovat yleensä jo siellä); ↻ lähettää käsin."""
        now = time.time()
        cols = list(self.FIELDS) + ["source", "created", "updated"] + list(extra)
        cur = self.db.execute(f"INSERT INTO qsos ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                              [q.get(f) for f in self.FIELDS] + [source, now, now] + list(extra.values()))
        return cur.lastrowid

    def add(self, d: dict) -> int:
        q = self._clean(d)
        try:
            from .activations import in_jota
            if not q.get("contest_id") and self.mon.cfg.get("activations", {}).get("jota_log", True) and in_jota(q["start"]):
                q["contest_id"] = "JOTA"            # JOTA-JOTI-viikonlopun yhteys
        except Exception:  # noqa: BLE001
            pass
        self._contest_fill(q, explicit="contest_id" in d)
        self._activation_fill(q, explicit=any(f"my_{k}_ref" in d for k in ("pota", "wwff", "sota")))
        qid = self._insert(q, "candidate" if d.get("candidate") else "manual")
        self._contest_after(q)
        if d.get("candidate"):
            self.detector.close(str(d["candidate"]))
        return qid

    @property
    def contest_cfg(self) -> dict:
        return self.cfg.get("contest") or {}

    def _contest_fill(self, q: dict, explicit: bool):
        """Kilpailutilassa: kilpailun tunnus ja lähetetty sanoma, ellei niitä annettu."""
        cc = self.contest_cfg
        if not contest.active(cc):
            return
        if not explicit and not q.get("contest_id"):
            q["contest_id"] = cc["id"]
        if q.get("contest_id") == cc["id"] and not q.get("stx"):
            q["stx"] = contest.sent_exchange(cc)

    def _activation_fill(self, q: dict, explicit: bool):
        """Oma aktivointi käynnissä (aktivointiavustaja): MY_POTA/WWFF/SOTA_REF ja GPS:n lokaattori."""
        from .actassist import active
        mine = (self.mon.cfg.get("activations") or {}).get("mine") or {}
        if not active(mine) or explicit:
            return
        for k in ("pota", "wwff", "sota"):
            q[f"my_{k}_ref"] = mine.get(k) or ""
        g = getattr(self.mon, "gps", None)
        pos = g.position() if g else None
        if pos:
            from .services import latlon_to_locator
            q["my_grid"] = latlon_to_locator(pos["lat"], pos["lon"])

    def _contest_after(self, q: dict):
        if contest.after_add(self.contest_cfg, q):
            try:
                self.mon.save_config()
            except Exception as e:  # noqa: BLE001
                log.info("Kilpailu: %s", e)

    def dupe(self, call: str, band: str, mode_lbl: str, exclude_id: int | None = None) -> dict | None:
        m, sm = MODES.get(str(mode_lbl or "").upper(), ("", ""))
        return contest.find_dupe(self.db, self.contest_cfg, call, band, m, sm, exclude_id)

    def _insert(self, q: dict, source: str, pskr: bool = True) -> int:
        """Uusi yhteys lokiin; käytössä oleviin palveluihin jonoon."""
        now = time.time()
        st = [self._initial_status(s, q.get("prop_mode")) for s in SERVICES]
        cols = list(self.FIELDS) + ["source", "created", "updated"] + [f"{s}_status" for s in SERVICES]
        cur = self.db.execute(f"INSERT INTO qsos ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                              [q.get(f) for f in self.FIELDS] + [source, now, now] + st)
        self.db.commit()
        qid = cur.lastrowid
        pk = getattr(self.mon, "pskr", None)
        if pskr and pk is not None and self.cfg.get("pskr"):     # PSK Reporter: suorat radioyhteydet jonoon
            try:
                self.db.execute("UPDATE qsos SET pskr=? WHERE id=?", (pk.enqueue({**q, "id": qid}), qid))
                self.db.commit()
            except Exception as e:  # noqa: BLE001
                log.info("PSK Reporter: %s", e)
        self._changed()
        return qid

    def add_adif(self, rec: dict, source: str) -> int | None:
        """Toisen ohjelman (WSJT-X/JTDX) kirjaama yhteys ADIF-tietueena lokiin ja palveluihin.
        Sama yhteys kahdesti (kutsu, kaista, alku ±2 min) lisätään vain kerran; None = oli jo lokissa."""
        from .qsl import record_to_qso
        q = self.clean_import(record_to_qso(rec))
        if self.db.execute("SELECT id FROM qsos WHERE call=? AND COALESCE(band,'')=? AND ABS(start-?)<=120",
                           (q["call"], q.get("band") or "", q["start"])).fetchone():
            return None
        try:
            from .activations import in_jota
            if not q.get("contest_id") and self.mon.cfg.get("activations", {}).get("jota_log", True) and in_jota(q["start"]):
                q["contest_id"] = "JOTA"
        except Exception:  # noqa: BLE001
            pass
        self._contest_fill(q, explicit=bool(q.get("contest_id")))
        self._activation_fill(q, explicit=any(q.get(f"my_{k}_ref") for k in ("pota", "wwff", "sota")))
        # WSJT-X ilmoittaa itse PSK Reporteriin – ei toisteta
        qid = self._insert(q, source, pskr=False)
        self._contest_after(q)
        self._changed()
        return qid

    def update(self, qid: int, d: dict):
        old = self.get(qid)
        if not old:
            raise KeyError(qid)
        merged = {**old, **d}
        if str(d.get("call") or old["call"]).strip().upper() != old["call"] and "dxcc" not in d:
            merged.pop("dxcc", None)                         # kutsu vaihtui: maa uudelleen etuliitteestä
        if "prop_mode" not in d and "mode_label" in d:       # tila vaihtui eikä etenemistapaa annettu: oletus tilan mukaan
            merged.pop("prop_mode", None)
        q = self._clean(merged)
        st = {}
        for s in SERVICES:
            prev = old.get(f"{s}_status")
            if prev == "ok":
                # eQSL, Wavelog, Club Log: ei muokkausta rajapinnassa; QRZ: REPLACE, HamQTH: PUT, HRDLog: poisto + lisäys
                st[s] = "ok" if s in NO_EDIT else "queued"
            elif prev in ("queued", "error", "failed", "auth"):
                st[s] = "queued"
            else:
                st[s] = self._initial_status(s, q.get("prop_mode"))
        sets = ", ".join(f"{s}_status=?, {s}_error=NULL" for s in SERVICES)
        self.db.execute(f"UPDATE qsos SET {', '.join(f + '=?' for f in self.FIELDS)}, updated=?, {sets} WHERE id=?",
                        [q.get(f) for f in self.FIELDS] + [time.time()] + [st[s] for s in SERVICES] + [qid])
        self.db.commit()
        self._changed()

    def delete(self, qid: int, remote: bool = False):
        old = self.get(qid)
        if not old:
            return
        self.db.execute("DELETE FROM qsos WHERE id=?", (qid,))
        self.db.commit()
        if remote and old.get("qrz_logid"):
            self._pending_deletes.append(old["qrz_logid"])
        for col, lst in (("hamqth_logid", self._pending_hq_deletes), ("hrdlog_logid", self._pending_hrd_deletes)):
            if remote and old.get(col):
                try:
                    lst.append(json.loads(old[col]))
                except ValueError:
                    pass
        self._changed()

    def get(self, qid: int) -> dict | None:
        r = self.db.execute("SELECT * FROM qsos WHERE id=?", (qid,)).fetchone()
        return {**dict(r), "mode_label": mode_label(r["mode"], r["submode"])} if r else None

    def list(self, limit: int = 200, q: str = "", mode: str = "", prop: str = "", qsl: str = "") -> list[dict]:
        sql, args, where = "SELECT * FROM qsos", [], []
        anyqsl = "(" + " OR ".join(f"COALESCE(qsl_{s},'')<>''" for s in QSL_SERVICES) + ")"
        if qsl == "yes":
            where.append(anyqsl)
        elif qsl == "no":
            where.append("NOT " + anyqsl)
        elif qsl in QSL_SERVICES:
            where.append(f"COALESCE(qsl_{qsl},'')<>''")
        if prop == "inet":
            where.append("prop_mode IN ('INTERNET','RPT','ECH')")
        elif prop == "direct":
            where.append("(prop_mode IS NULL OR prop_mode NOT IN ('INTERNET','RPT','ECH'))")
        if q:
            where.append("(call LIKE ? OR name LIKE ? OR comment LIKE ?)")
            args += [f"%{q.upper()}%", f"%{q}%", f"%{q}%"]
        if mode:
            m, sm = MODES.get(mode.upper(), (mode.upper(), ""))
            if sm:
                where.append("submode = ?")
                args.append(sm)
            else:
                where.append("mode = ? AND (submode IS NULL OR submode = '')")
                args.append(m)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY start DESC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return [{**dict(r), "mode_label": mode_label(r["mode"], r["submode"])} for r in self.db.execute(sql, args)]

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM qsos").fetchone()[0]

    def service_states(self) -> dict[str, dict]:
        """Lokipalvelujen tila lyhyesti (Signaalin reitti)."""
        return {s: {**(self.qrz_state if s == "qrz" else self.svc_state[s]), "enabled": bool(self.cfg.get(s))} for s in SERVICES}

    def snapshot(self) -> dict:
        def pend(s):
            return self.db.execute(f"SELECT COUNT(*) FROM qsos WHERE {s}_status IN ('queued','error')").fetchone()[0]
        return {"rev": self.rev, "count": self.count(), "my_call": self.my_call(),
                "modes": [[k, default_rst(k), default_prop(k)] for k in MODES],
                "candidates": self.detector.snapshot() if self.cfg.get("detect", True) else [],
                "qrz": {**self.qrz_state, "enabled": bool(self.cfg.get("qrz")), "key": bool(self.qrz_key), "pending": pend("qrz")},
                "eqsl": {**self.svc_state["eqsl"], "enabled": bool(self.cfg.get("eqsl")), "key": bool(self.secrets.get("eqsl")),
                         "long_pass": len(self.secrets.get("eqsl") or "") > EQSL_PASS_MAX, "pending": pend("eqsl")},
                "hamqth": {**self.svc_state["hamqth"], "enabled": bool(self.cfg.get("hamqth")),
                           "key": bool(self.secrets.get("hamqth")), "pending": pend("hamqth")},
                "wavelog": {**self.svc_state["wavelog"], "enabled": bool(self.cfg.get("wavelog")),
                            "key": bool(self.secrets.get("wavelog")), "pending": pend("wavelog")},
                "clublog": {**self.svc_state["clublog"], "enabled": bool(self.cfg.get("clublog")),
                            "key": bool(self.secrets.get("clublog")), "app_key": self.clublog_key()[1],
                            "stopped": self.clublog_stop, "pending": pend("clublog")},
                "hrdlog": {**self.svc_state["hrdlog"], "enabled": bool(self.cfg.get("hrdlog")),
                           "key": bool(self.secrets.get("hrdlog")), "pending": pend("hrdlog")},
                "qsl": {"auto": bool(self.cfg.get("qsl_auto", True)), "busy": self.qsl_busy,
                        "avail": {s: self.qsl_available(s) for s in QSL_SERVICES},
                        "lotw_key": bool(self.secrets.get("lotw")),
                        "counts": {s: self.db.execute(f"SELECT COUNT(*) FROM qsos WHERE COALESCE(qsl_{s},'')<>''").fetchone()[0]
                                   for s in QSL_SERVICES},
                        "state": self.qsl_state}}

    def housekeeping(self):
        before = self.detector.rev
        self.detector.housekeeping()
        if before != self.detector.rev:
            self.mon.dirty = True

    def close(self):
        try:
            self.db.close()
        except Exception:  # noqa: BLE001
            pass

    # ---------------- QRZ Logbook ----------------
    def _ua(self) -> str:
        return f"MonitorForAmateurRadio/{__version__} (+https://github.com/hannulma/monitor-for-amateur-radio)"

    async def _qrz(self, data: dict) -> dict:
        from .messaging import http_session
        async with http_session(20) as s:
            async with s.post(QRZ_URL, data={"KEY": self.qrz_key, **data}, headers={"User-Agent": self._ua()}) as r:
                text = await r.text()
                if r.status != 200:
                    raise ConnectionError(f"HTTP {r.status}")
        res = {k: v[0] for k, v in parse_qs(text.strip(), keep_blank_values=True).items()}
        if "DATA" in res:      # STATUS: sisäkkäiset nimi=arvo-parit
            res["_data"] = {k: v[0] for k, v in parse_qs(res["DATA"], keep_blank_values=True).items()}
        return res

    async def qrz_status(self) -> dict:
        if not self.qrz_key:
            raise ValueError(tr("Aseta QRZ Logbookin API-avain"))
        res = await self._qrz({"ACTION": "STATUS"})
        if res.get("RESULT") == "OK":
            d = res.get("_data") or {}
            self.qrz_state = {"ok": True, "error": None, "callsign": d.get("CALLSIGN") or res.get("CALLSIGN"),
                              "count": d.get("COUNT") or res.get("COUNT"), "checked": time.time()}
        else:
            self.qrz_state = {"ok": False, "error": res.get("REASON") or res.get("RESULT") or "?", "callsign": None,
                              "count": None, "checked": time.time()}
        self.mon.dirty = True
        return self.qrz_state

    async def _qrz_send(self, row: dict):
        replace = bool(row.get("qrz_logid"))          # muokattu yhteys korvaa aiemmin lähetetyn
        try:
            res = await self._qrz({"ACTION": "INSERT", "ADIF": qso_adif(row), **({"OPTION": "REPLACE"} if replace else {})})
        except Exception as e:  # noqa: BLE001
            self._set_qrz(row["id"], "error", None, str(e) or e.__class__.__name__)
            return False
        result, reason = res.get("RESULT", ""), res.get("REASON", "")
        if result in ("OK", "REPLACE"):
            self._set_qrz(row["id"], "ok", res.get("LOGID") or row.get("qrz_logid"), None)
        elif result == "AUTH" or "invalid api key" in reason.lower() or "access" in reason.lower():
            self._set_qrz(row["id"], "auth", None, reason or tr("API-avain ei kelpaa"))
            self.qrz_state.update(ok=False, error=reason or tr("API-avain ei kelpaa"))
        elif "duplicate" in reason.lower():
            self._set_qrz(row["id"], "ok", row.get("qrz_logid"), tr("oli jo QRZ:ssa"))
        else:
            self._set_qrz(row["id"], "failed", None, reason or result or "?")
        return True

    def _set_qrz(self, qid: int, status: str, logid, err):
        self._set(qid, "qrz", status, logid, err)

    def _set(self, qid: int, svc: str, status: str, logid, err):
        self.db.execute(f"UPDATE qsos SET {svc}_status=?, {svc}_logid=COALESCE(?, {svc}_logid), {svc}_error=?, {svc}_time=? "
                        "WHERE id=?", (status, logid, err, time.time(), qid))
        self.db.commit()
        self.rev += 1
        self.mon.dirty = True

    def retry(self, svc: str, qid: int | None = None):
        if svc not in SERVICES:
            raise ValueError(svc)
        if qid is None:
            self.db.execute(f"UPDATE qsos SET {svc}_status='queued' WHERE {svc}_status IN ('error','failed','auth')")
        else:      # myös ohitettu (internet-avusteinen) yhteys voidaan lähettää käsin
            self.db.execute(f"UPDATE qsos SET {svc}_status='queued' WHERE id=?", (qid,))
        self.db.commit()
        self._changed()

    def retry_qrz(self, qid: int | None = None):
        self.retry("qrz", qid)

    # ---------------- eQSL ----------------
    async def _eqsl_post(self, adif: str) -> tuple[int, str]:
        import aiohttp
        from .messaging import http_session
        form = aiohttp.FormData()
        form.add_field("EQSL_USER", self.cfg.get("eqsl_user") or self.my_call())
        form.add_field("EQSL_PSWD", self.secrets.get("eqsl") or "")
        form.add_field("Filename", adif.encode("utf-8"), filename="upload.adi", content_type="text/plain")
        async with http_session(30) as sess:
            async with sess.post(EQSL_URL, data=form, headers={"User-Agent": self._ua()}) as r:
                return r.status, await r.text()

    def _eqsl_adif(self, row: dict) -> str:
        rec = qso_adif(row)
        if self.cfg.get("eqsl_qth"):
            rec = rec[:-5] + _adif_field("APP_EQSL_QTH_NICKNAME", self.cfg["eqsl_qth"]) + "<eor>"
        return (_adif_field("ADIF_VER", "3.1.4") + _adif_field("PROGRAMID", "MonitorForAmateurRadio")
                + _adif_field("PROGRAMVERSION", __version__) + "<eoh>\n" + rec + "\n")

    @staticmethod
    def eqsl_result(status: int, text: str) -> tuple[str, str | None]:
        """eQSL:n vastaus → (tila, virhe). ok / auth / error (uusi yritys) / failed."""
        if status != 200:
            return "error", f"HTTP {status}"
        plain = re.sub(r"<[^>]*>", " ", text)
        m = re.search(r"Result:\s*(\d+)\s+out of\s+(\d+)\s+records added", plain, re.I)
        err = re.search(r"Error:\s*([^\r\n<]+)", plain)
        if err:
            msg = err.group(1).strip()
            if "no match" in msg.lower() or "missing eqsl" in msg.lower() or "multiple accounts" in msg.lower():
                return "auth", "Error: " + msg
            if "down" in msg.lower():
                return "error", "Error: " + msg
            return "failed", "Error: " + msg
        if re.search(r"Bad record:\s*Duplicate", plain, re.I):
            return "ok", tr("oli jo eQSL:ssä")
        if m and m.group(1) == m.group(2) and m.group(2) != "0":
            return "ok", None
        warn = re.search(r"Warning:\s*([^\r\n<]+)", plain)
        return "failed", ("Warning: " + warn.group(1).strip()) if warn else (m.group(0) if m else "?")

    async def _eqsl_send(self, row: dict) -> bool:
        try:
            status, text = await self._eqsl_post(self._eqsl_adif(row))
        except Exception as e:  # noqa: BLE001
            self._set(row["id"], "eqsl", "error", None, str(e) or e.__class__.__name__)
            return False
        st, err = self.eqsl_result(status, text)
        self._set(row["id"], "eqsl", st, None, err)
        if st == "auth":
            self.svc_state["eqsl"] = {"ok": False, "error": err, "checked": time.time()}
        elif st == "ok":
            self.svc_state["eqsl"] = {"ok": True, "error": None, "checked": time.time()}
        return st != "error"

    # ---------------- HamQTH ----------------
    @staticmethod
    def hamqth_qso(row: dict) -> dict:
        """Yhteys HamQTH:n API v2 -muodossa (ADIF-kenttänimet pienellä)."""
        d = {"call": row["call"], "qso_date": _utc(row["start"], "%Y%m%d"), "time_on": _utc(row["start"], "%H%M%S"),
             "band": (row.get("band") or "").upper(), "mode": row.get("mode") or "DIGITALVOICE"}
        if row.get("submode"):
            d["submode"] = row["submode"]
        if row.get("freq"):
            d["freq"] = f"{row['freq']:.6f}".rstrip("0").rstrip(".")
        if row.get("end"):
            d["time_off"] = _utc(row["end"], "%H%M%S")
            d["qso_date_off"] = _utc(row["end"], "%Y%m%d")
        for k, f in (("rst_sent", "rst_sent"), ("rst_rcvd", "rst_rcvd"), ("name", "name"), ("qth", "qth"),
                     ("gridsquare", "grid"), ("comment", "comment"), ("my_gridsquare", "my_grid"),
                     ("station_callsign", "my_call"), ("prop_mode", "prop_mode")):
            v = row.get(f)
            if v:
                d[k] = v.upper() if k in ("gridsquare", "my_gridsquare") else v
        return d

    @staticmethod
    def _hamqth_key_fields(q: dict) -> dict:
        return {k: q[k] for k in ("call", "qso_date", "time_on", "band", "mode") if q.get(k)}

    async def _hamqth(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> tuple[int, str]:
        from .messaging import http_session
        h = {"Authorization": f"Bearer {self.secrets.get('hamqth') or ''}", "User-Agent": self._ua(),
             "Accept": "application/json"}
        async with http_session(20) as sess:
            async with sess.request(method, HAMQTH_API + path, json=body, params=params, headers=h) as r:
                return r.status, await r.text()

    async def hamqth_test(self) -> dict:
        if not self.secrets.get("hamqth"):
            raise ValueError(tr("Aseta HamQTH:n API-avain"))
        status, _ = await self._hamqth("GET", f"/callbook/{self.my_call() or 'OH2BEA'}")
        if status == 401:
            self.svc_state["hamqth"] = {"ok": False, "error": tr("API-avain ei kelpaa"), "checked": time.time()}
        elif status in (200, 404):
            self.svc_state["hamqth"] = {"ok": True, "error": None, "checked": time.time()}
        else:
            self.svc_state["hamqth"] = {"ok": False, "error": f"HTTP {status}", "checked": time.time()}
        self.mon.dirty = True
        return self.svc_state["hamqth"]

    async def _hamqth_send(self, row: dict) -> bool:
        qso = self.hamqth_qso(row)
        orig = None
        if row.get("hamqth_logid"):
            try:
                orig = json.loads(row["hamqth_logid"])
            except ValueError:
                orig = None
        try:
            if orig:
                status, text = await self._hamqth("PUT", "/log/qso", {"original": orig, "qso": qso})
                if status == 404:          # poistettu HamQTH:sta: lisätään uudelleen
                    status, text = await self._hamqth("POST", "/log/qso", {"qso": qso})
            else:
                status, text = await self._hamqth("POST", "/log/qso", {"qso": qso})
        except Exception as e:  # noqa: BLE001
            self._set(row["id"], "hamqth", "error", None, str(e) or e.__class__.__name__)
            return False
        ident = json.dumps(self._hamqth_key_fields(qso))
        if status in (200, 201, 204):
            self._set(row["id"], "hamqth", "ok", ident, None)
            self.svc_state["hamqth"].update(ok=True, error=None)
        elif status == 409:
            self._set(row["id"], "hamqth", "ok", ident, tr("oli jo HamQTH:ssa"))
        elif status in (401, 403):
            err = tr("API-avain ei kelpaa") if status == 401 else _api_error(text) or f"HTTP {status}"
            self._set(row["id"], "hamqth", "auth", None, err)
            self.svc_state["hamqth"] = {"ok": False, "error": err, "checked": time.time()}
        elif status in (422, 400, 404):
            self._set(row["id"], "hamqth", "failed", None, _api_error(text) or f"HTTP {status}")
        else:
            self._set(row["id"], "hamqth", "error", None, f"HTTP {status}")
            return False
        return True

    def _due(self, svc: str) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            f"SELECT * FROM qsos WHERE {svc}_status='queued' OR ({svc}_status='error' AND {svc}_time < ?) "
            "ORDER BY start LIMIT 20", (time.time() - QRZ_RETRY,))]

    async def sync_once(self):
        """Yksi synkronointikierros kaikkiin käytössä oleviin palveluihin."""
        if self.qrz_key:
            while self._pending_deletes:
                logid = self._pending_deletes.pop(0)
                try:
                    await self._qrz({"ACTION": "DELETE", "LOGIDS": logid})
                except Exception as e:  # noqa: BLE001
                    log.info("QRZ-poisto epäonnistui: %s", e)
        if self.secrets.get("hamqth"):
            while self._pending_hq_deletes:
                ident = self._pending_hq_deletes.pop(0)
                try:
                    await self._hamqth("DELETE", "/log/qso", params=ident)
                except Exception as e:  # noqa: BLE001
                    log.info("HamQTH-poisto epäonnistui: %s", e)
        if self.secrets.get("hrdlog"):
            while self._pending_hrd_deletes:
                key = self._pending_hrd_deletes.pop(0)
                try:
                    await self._hrdlog_post({"Cmd": "DELETE", "ADIFKey": "".join(_adif_field(k, v) for k, v in key.items()) + "<eor>"})
                except Exception as e:  # noqa: BLE001
                    log.info("HRDLog-poisto epäonnistui: %s", e)
        senders = {"qrz": self._qrz_send, "eqsl": self._eqsl_send, "hamqth": self._hamqth_send,
                   "wavelog": self._wavelog_send, "clublog": self._clublog_send, "hrdlog": self._hrdlog_send}
        for svc, send in senders.items():
            if not self.cfg.get(svc) or not self.secrets.get(svc) or not self._svc_ready(svc):
                continue
            due = self._due(svc)
            if svc == "clublog" and len(due) >= CLUBLOG_BATCH_MIN:
                await self._clublog_batch(due)     # Club Log: useampi kerralla putlogs.php:llä
                continue
            for row in due:
                if not await send(row):
                    break          # verkkovirhe: yritetään myöhemmin
                if self.db.execute(
                        f"SELECT {svc}_status FROM qsos WHERE id=?", (row["id"],)).fetchone()[0] == "auth":
                    break          # väärät tunnukset: ei toisteta pyyntöjä (palvelu voi estää osoitteen)
                if svc == "clublog":
                    break          # Club Log: realtime.php yksi yhteys kierroksella (ei sarjana)

    # ---------------- Wavelog / Cloudlog, Club Log, HRDLog.net ----------------
    def clublog_key(self) -> tuple[str, str]:
        """Club Login API-avain: käyttäjän oma (salasanavarasto) tai ohjelman (julkaisun koonnissa); lähde own/app/""."""
        own = (self.secrets.get("clublog_api") or "").strip()
        if own:
            return own, "own"
        from .keys import built_in
        app = built_in("CLUBLOG")
        return (app, "app") if app else ("", "")

    def _svc_ready(self, svc: str) -> bool:
        """Puuttuuko palvelulta jokin pakollinen asetus (ei lähetetä turhaan)."""
        if svc == "wavelog":
            ok = bool(self.cfg.get("wavelog_url") and self.cfg.get("wavelog_station"))
            if not ok:
                self.svc_state["wavelog"].update(ok=False, error=tr("Aseta Wavelogin osoite ja asemaprofiili"))
            return ok
        if svc == "clublog":
            if self.clublog_stop:
                return False
            if not self.clublog_key()[0]:
                self.svc_state["clublog"].update(ok=False, error=tr("Club Login API-avain puuttuu tästä ohjelmaversiosta"))
                return False
            if not self.cfg.get("clublog_email"):
                self.svc_state["clublog"].update(ok=False, error=tr("Aseta Club Login sähköpostiosoite"))
                return False
        return True

    def _svc_ok(self, svc: str):
        self.svc_state[svc].update(ok=True, error=None, checked=time.time())

    def _svc_auth(self, svc: str, err: str):
        self.svc_state[svc] = {"ok": False, "error": err, "checked": time.time()}

    # Wavelog / Cloudlog (API v1): POST {url}/index.php/api/qso {key, station_profile_id, type: adif, string}
    async def _wavelog(self, method: str, path: str, body: dict | None = None) -> tuple[int, str]:
        from .messaging import http_session
        url = (self.cfg.get("wavelog_url") or "") + path
        async with http_session(20) as sess:
            async with sess.request(method, url, json=body, headers={"User-Agent": self._ua(), "Accept": "application/json"}) as r:
                return r.status, await r.text()

    @staticmethod
    def wavelog_result(status: int, text: str) -> tuple[str, str | None]:
        """Wavelogin/Cloudlogin vastaus → (tila, viesti). ok / auth / failed / error (uusi yritys)."""
        try:
            d = json.loads(text) if text.strip().startswith(("{", "[")) else {}
        except ValueError:
            d = {}
        reason = str(d.get("reason") or d.get("message") or "")[:200] if isinstance(d, dict) else ""
        if status in (401, 403):
            return "auth", reason or tr("API-avain ei kelpaa")
        if status in (200, 201) and isinstance(d, dict) and str(d.get("status", "")).lower() == "created":
            msgs = " ".join(str(m) for m in (d.get("messages") or []) if m).strip()
            if int(d.get("adif_errors") or 0) > 0:
                if "dupe" in msgs.lower() or "duplicate" in msgs.lower():
                    return "ok", tr("oli jo lokissa")
                return "failed", msgs[:200] or tr("hylätty")
            return "ok", None
        if status in (400, 422):
            return "failed", reason or f"HTTP {status}"
        if status == 404:
            return "auth", tr("Osoite ei vastaa Wavelogin rajapintaa: {e}", e="HTTP 404")
        return "error", reason or f"HTTP {status}"

    async def _wavelog_send(self, row: dict) -> bool:
        body = {"key": self.secrets.get("wavelog") or "", "station_profile_id": str(self.cfg.get("wavelog_station") or ""),
                "type": "adif", "string": qso_adif(row)}
        try:
            status, text = await self._wavelog("POST", WAVELOG_QSO, body)
        except Exception as e:  # noqa: BLE001
            self._set(row["id"], "wavelog", "error", None, str(e) or e.__class__.__name__)
            return False
        st, msg = self.wavelog_result(status, text)
        self._set(row["id"], "wavelog", st, None, msg)
        if st == "auth":
            self._svc_auth("wavelog", msg or "?")
        elif st == "ok":
            self._svc_ok("wavelog")
        return st != "error"

    async def wavelog_test(self) -> dict:
        """Avaimen ja osoitteen testi; palauttaa käyttäjän asemaprofiilit (valinta asetuksiin)."""
        key = self.secrets.get("wavelog") or ""
        if not self.cfg.get("wavelog_url") or not key:
            raise ValueError(tr("Aseta Wavelogin osoite ja API-avain"))
        status, text = await self._wavelog("GET", WAVELOG_STATIONS + key)
        stations = []
        if status == 200:
            try:
                for st in json.loads(text) or []:
                    stations.append({"id": str(st.get("station_id")), "name": str(st.get("station_profile_name") or ""),
                                     "call": str(st.get("station_callsign") or ""), "grid": str(st.get("station_gridsquare") or ""),
                                     "active": str(st.get("station_active") or "") in ("1", "True", "true")})
            except (ValueError, TypeError, AttributeError):
                status = 0
        if status == 200:
            self._svc_ok("wavelog")
        elif status in (401, 403):
            self._svc_auth("wavelog", tr("API-avain ei kelpaa"))
        else:
            self._svc_auth("wavelog", tr("Osoite ei vastaa Wavelogin rajapintaa: {e}", e=f"HTTP {status}" if status else tr("ei JSON-vastausta")))
        self.mon.dirty = True
        return {**self.svc_state["wavelog"], "stations": stations}

    # Club Log: realtime.php yksi kerrallaan, putlogs.php erälle. 403 → lopetetaan heti (muuten IP estetään).
    def _clublog_form(self) -> dict:
        return {"email": self.cfg.get("clublog_email") or "", "password": self.secrets.get("clublog") or "",
                "callsign": self.cfg.get("clublog_call") or self.my_call(), "api": self.clublog_key()[0]}

    def _clublog_forbidden(self, text: str):
        self.clublog_stop = True
        err = tr("Club Log hylkäsi tunnukset: {e}. Lähetys on pysäytetty, kunnes muutat sähköpostin, sovellussalasanan "
                 "tai kutsun.", e=(re.sub(r"<[^>]*>", " ", text or "").strip()[:150] or "HTTP 403"))
        self._svc_auth("clublog", err)
        log.warning("Club Log: %s", err)
        return err

    async def _clublog_post(self, url: str, data) -> tuple[int, str]:
        from .messaging import http_session
        async with http_session(60) as sess:
            async with sess.post(url, data=data, headers={"User-Agent": self._ua()}) as r:
                return r.status, await r.text()

    async def _clublog_send(self, row: dict) -> bool:
        try:
            status, text = await self._clublog_post(CLUBLOG_RT, {**self._clublog_form(), "adif": qso_adif(row)})
        except Exception as e:  # noqa: BLE001
            self._set(row["id"], "clublog", "error", None, str(e) or e.__class__.__name__)
            return False
        body = re.sub(r"<[^>]*>", " ", text or "").strip()[:200]
        if status == 200:
            self._set(row["id"], "clublog", "ok", None, None if "ok" in body.lower()[:10] else body or None)
            self._svc_ok("clublog")
        elif status == 403:
            self._set(row["id"], "clublog", "auth", None, self._clublog_forbidden(text))
        elif status == 400:
            self._set(row["id"], "clublog", "failed", None, body or "HTTP 400")
        else:
            self._set(row["id"], "clublog", "error", None, body or f"HTTP {status}")
            return False
        return True

    async def _clublog_batch(self, rows: list[dict]):
        import aiohttp
        rows = rows[:500]
        form = aiohttp.FormData()
        for k, v in self._clublog_form().items():
            form.add_field(k, v)
        form.add_field("file", adif_file(rows).encode("utf-8"), filename="log.adi", content_type="text/plain")
        try:
            status, text = await self._clublog_post(CLUBLOG_BATCH, form)
        except Exception as e:  # noqa: BLE001
            for r in rows:
                self._set(r["id"], "clublog", "error", None, str(e) or e.__class__.__name__)
            return
        if status == 200:
            for r in rows:
                self._set(r["id"], "clublog", "ok", None, None)
            self._svc_ok("clublog")
        elif status == 403:
            err = self._clublog_forbidden(text)
            for r in rows:
                self._set(r["id"], "clublog", "auth", None, err)
        else:
            body = re.sub(r"<[^>]*>", " ", text or "").strip()[:200] or f"HTTP {status}"
            for r in rows:
                self._set(r["id"], "clublog", "failed" if status == 400 else "error", None, body)

    # HRDLog.net: NewEntry.aspx, vastaus <insert>1 / <insert>0 (oli jo) / <error>…; muokkaus = poisto + lisäys
    async def _hrdlog_post(self, extra: dict) -> tuple[int, str]:
        from .messaging import http_session
        data = {"Callsign": self.cfg.get("hrdlog_call") or self.my_call(), "Code": self.secrets.get("hrdlog") or "",
                "App": f"MonitorForAmateurRadio {__version__}", **extra}
        async with http_session(20) as sess:
            async with sess.post(HRDLOG_URL, data=data, headers={"User-Agent": self._ua()}) as r:
                return r.status, await r.text()

    @staticmethod
    def hrdlog_result(status: int, text: str) -> tuple[str, str | None]:
        if status != 200:
            return "error", f"HTTP {status}"
        m = re.search(r"<error>(.*?)</error>", text or "", re.I | re.S)
        if m:
            msg = re.sub(r"\s+", " ", m.group(1)).strip()[:200]
            low = msg.lower()
            if "code" in low or "user" in low or "callsign" in low or "not registered" in low:
                return "auth", msg
            return "failed", msg
        if re.search(r"<insert>\s*1", text or "", re.I):
            return "ok", None
        if re.search(r"<insert>\s*0", text or "", re.I):
            return "ok", tr("oli jo lokissa")
        return "error", (re.sub(r"<[^>]*>", " ", text or "").strip()[:200] or "?")

    async def _hrdlog_send(self, row: dict) -> bool:
        try:
            if row.get("hrdlog_logid"):                 # muokattu: vanha pois ensin
                try:
                    old = json.loads(row["hrdlog_logid"])
                    await self._hrdlog_post({"Cmd": "DELETE",
                                             "ADIFKey": "".join(_adif_field(k, v) for k, v in old.items()) + "<eor>"})
                except ValueError:
                    pass
            status, text = await self._hrdlog_post({"ADIFData": qso_adif(row)})
        except Exception as e:  # noqa: BLE001
            self._set(row["id"], "hrdlog", "error", None, str(e) or e.__class__.__name__)
            return False
        st, msg = self.hrdlog_result(status, text)
        self._set(row["id"], "hrdlog", st, json.dumps(adif_key(row)) if st == "ok" else None, msg)
        if st == "auth":
            self._svc_auth("hrdlog", msg or "?")
        elif st == "ok":
            self._svc_ok("hrdlog")
        return st != "error"

    # ---------------- vahvistukset ja tuonti (qsl.py) ----------------
    def qsl_available(self, svc: str) -> bool:
        """Onko palvelun tunnukset asetettu vahvistusten hakuun."""
        if svc == "qrz":
            return bool(self.qrz_key)
        if svc == "eqsl":
            return bool(self.secrets.get("eqsl"))
        if svc == "lotw":
            return bool(self.cfg.get("lotw_user") and self.secrets.get("lotw"))
        return False

    async def qsl_sync(self, svcs=None, full: bool = False) -> dict:
        """Hakee vahvistukset palveluista ja merkitsee ne lokiin. full: koko historia (muuten edellisestä hausta)."""
        from . import qsl
        if self.qsl_busy:
            raise RuntimeError(tr("Haku on jo käynnissä"))
        self.qsl_busy = True
        self.mon.dirty = True
        out = {}
        try:
            for svc in (svcs or QSL_SERVICES):
                if not self.qsl_available(svc):
                    continue
                st = self.qsl_state[svc]
                try:
                    if svc == "qrz":
                        recs = await qsl.fetch_qrz(self, confirmed_only=True)
                    elif svc == "eqsl":
                        since = "" if full else self.meta_get("qsl_eqsl_since", "")
                        started = time.strftime("%Y%m%d%H%M", time.gmtime(time.time() - 86400))
                        recs = await qsl.fetch_eqsl(self, since)
                        self.meta_set("qsl_eqsl_since", started)
                    else:
                        since = "" if full else self.meta_get("qsl_lotw_since", "")
                        recs, last = await qsl.fetch_lotw(self, since)
                        if last:
                            self.meta_set("qsl_lotw_since", last[:10])
                    r = qsl.apply_confirmations(self, svc, recs)
                    st.update(ok=True, error=None, checked=time.time(), **r)
                except Exception as e:  # noqa: BLE001
                    st.update(ok=False, error=str(e) or e.__class__.__name__, checked=time.time())
                    log.info("Vahvistukset %s: %s", svc, e)
                self.meta_set(f"qsl_{svc}_checked", st["checked"])
                out[svc] = dict(st)
                self.rev += 1
                self.mon.dirty = True
        finally:
            self.qsl_busy = False
            self.mon.dirty = True
        return out

    async def import_qrz(self, dry: bool) -> dict:
        """QRZ Logbookin yhteydet, joita paikallisessa lokissa ei ole (lokitiedot palvelusta)."""
        from . import qsl
        if self.qsl_busy:
            raise RuntimeError(tr("Haku on jo käynnissä"))
        self.qsl_busy = True
        self.mon.dirty = True
        try:
            recs = await qsl.fetch_qrz(self, confirmed_only=False)
            return qsl.import_records(self, recs, "qrz", dry=dry, svc_ok="qrz")
        finally:
            self.qsl_busy = False
            self.mon.dirty = True

    def import_adif(self, text: str, dry: bool) -> dict:
        from . import qsl
        head, recs = qsl.parse_adif(text)
        if not recs:
            raise ValueError(tr("Tiedostossa ei ollut ADIF-tietueita"))
        return qsl.import_records(self, recs, "adif", dry=dry)

    async def _qsl_auto(self):
        if not self.cfg.get("qsl_auto", True) or self.qsl_busy:
            return
        due = [s for s in QSL_SERVICES if self.qsl_available(s)
               and time.time() - float(self.qsl_state[s].get("checked") or 0) > AUTO_EVERY]
        if due:
            await self.qsl_sync(due)

    async def run(self):
        while True:
            try:
                await asyncio.wait_for(self._wake.wait(), 60)
            except asyncio.TimeoutError:
                pass
            self._wake.clear()
            try:
                await self.sync_once()
            except Exception:  # noqa: BLE001
                log.exception("Lokin synkronointi")
            try:
                await self._qsl_auto()
            except Exception:  # noqa: BLE001
                log.exception("Vahvistusten haku")


def _api_error(text: str) -> str:
    """JSON-virhevastauksen viesti (HamQTH: {"error": …} tai {"message": …})."""
    try:
        d = json.loads(text)
    except ValueError:
        return ""
    if isinstance(d, dict):
        for k in ("error", "message", "detail", "title"):
            v = d.get(k)
            if isinstance(v, str) and v:
                return v[:200]
            if isinstance(v, dict) and v.get("message"):
                return str(v["message"])[:200]
    return ""
