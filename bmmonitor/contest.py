"""Kilpailuapu: kilpailutila, tuplatarkistus kirjattaessa, sarjanumerot ja Cabrillo-vienti.

Kilpailutilassa lokiin kirjattu yhteys saa kilpailun tunnuksen (ADIF CONTEST_ID) ja lähetetyn sanoman (STX, esim.
sarjanumero tai kunta). Tuplatarkistus katsoo saman kilpailun yhteydet kilpailun aloituksesta lähtien; sääntö
valitaan (kerran / kerran kaistaa kohden / kerran kaistaa ja tilaa kohden). Tupla ei estä kirjausta – osa kilpailuista
haluaa tuplatkin lokiin, ja tarkistaja hylkää ne.

Cabrillo 3.0 (https://wwrof.org/cabrillo/): otsakkeet ja QSO-rivit; taajuus kHz:nä HF:llä ja kaistan tunnuksena
50 MHz:stä ylöspäin (50, 70, 144, 222, 432, 902, 1.2G).
"""
from __future__ import annotations

import re
import time

from . import __version__
from .i18n import tr

DUPE_RULES = ("band_mode", "band", "once")
CAB_OPERATOR = ("SINGLE-OP", "MULTI-OP", "CHECKLOG")
CAB_BAND = ("ALL", "160M", "80M", "40M", "20M", "15M", "10M", "6M", "4M", "2M", "222", "432", "902", "1.2G")
CAB_MODE = ("MIXED", "CW", "SSB", "FM", "DIGI", "RTTY")
CAB_POWER = ("HIGH", "LOW", "QRP")
CAB_ASSISTED = ("NON-ASSISTED", "ASSISTED")
CAB_TEXT = {"name": 75, "email": 75, "club": 75, "location": 30, "operators": 120, "soapbox": 300}

DEFAULT_CONTEST = {
    "on": False,            # kilpailutila: uudet yhteydet saavat kilpailun tunnuksen ja sanoman
    "id": "",               # ADIF CONTEST_ID, esim. SRAL-SYYS, FIELD-DAY
    "since": 0,             # kilpailun aloitus (tuplatarkistus ja sarjanumerot tästä alkaen)
    "serial": True,         # lähetetty sanoma on juokseva sarjanumero
    "next": 1,              # seuraava sarjanumero
    "exch": "",             # kiinteä lähetetty sanoma (esim. kunta tai vyöhyke), jos ei sarjanumeroa
    "dupe": "band_mode",    # tuplasääntö
    "cab": {"operator": "SINGLE-OP", "band": "ALL", "mode": "MIXED", "power": "LOW", "assisted": "NON-ASSISTED",
            "rst": True, **{k: "" for k in CAB_TEXT}},
}


def mode_class(mode: str | None, submode: str | None = None) -> str:
    """Diplomien ja kilpailujen tilaluokka: CW, PH (puhe, myös digitaalinen puhe) tai DG (data)."""
    m = (mode or "").upper()
    if m == "CW":
        return "CW"
    if m in ("SSB", "AM", "FM", "DIGITALVOICE"):
        return "PH"
    return "DG"


def _choice(v, allowed, default):
    v = str(v or "").strip().upper()
    return v if v in allowed else default


def normalize_contest(new: dict, old: dict) -> dict:
    out = {**DEFAULT_CONTEST, **(old or {})}
    out["cab"] = {**DEFAULT_CONTEST["cab"], **((old or {}).get("cab") or {})}
    if not isinstance(new, dict):
        return out
    if "id" in new:
        cid = str(new["id"] or "").strip().upper()
        if cid and not re.match(r"^[A-Z0-9_\-]{1,32}$", cid):
            raise ValueError(tr("Virheellinen arvo: {x}", x=cid))
        out["id"] = cid
    if "on" in new:
        on = bool(new["on"])
        if on and not out["id"]:
            raise ValueError(tr("Anna kilpailun tunnus"))
        out["on"] = on
    if new.get("restart"):                       # uusi kilpailu: tuplat ja sarjanumerot alusta
        out["since"] = int(time.time())
        out["next"] = 1
    for k in ("serial",):
        if k in new:
            out[k] = bool(new[k])
    if "next" in new:
        try:
            out["next"] = max(1, min(99999, int(new["next"])))
        except (TypeError, ValueError):
            raise ValueError(tr("Virheellinen arvo: {x}", x=new["next"])) from None
    if "exch" in new:
        v = " ".join(str(new["exch"] or "").upper().split())[:24]
        if v and not re.match(r"^[A-Z0-9/ \-]+$", v):
            raise ValueError(tr("Virheellinen arvo: {x}", x=v))
        out["exch"] = v
    if "dupe" in new:
        out["dupe"] = new["dupe"] if new["dupe"] in DUPE_RULES else "band_mode"
    cab = new.get("cab")
    if isinstance(cab, dict):
        c = out["cab"]
        c["operator"] = _choice(cab.get("operator", c["operator"]), CAB_OPERATOR, "SINGLE-OP")
        c["band"] = _choice(cab.get("band", c["band"]), CAB_BAND, "ALL")
        c["mode"] = _choice(cab.get("mode", c["mode"]), CAB_MODE, "MIXED")
        c["power"] = _choice(cab.get("power", c["power"]), CAB_POWER, "LOW")
        c["assisted"] = _choice(cab.get("assisted", c["assisted"]), CAB_ASSISTED, "NON-ASSISTED")
        if "rst" in cab:
            c["rst"] = bool(cab["rst"])
        for k, n in CAB_TEXT.items():
            if k in cab:
                c[k] = " ".join(str(cab[k] or "").split())[:n]     # ei rivinvaihtoja otsakkeisiin
    return out


def sent_exchange(cfg: dict) -> str:
    """Seuraavan yhteyden lähetetty sanoma: sarjanumero (001) tai kiinteä sanoma."""
    if cfg.get("serial"):
        return f"{int(cfg.get('next') or 1):03d}"
    return cfg.get("exch") or ""


def active(cfg: dict) -> bool:
    return bool(cfg.get("on") and cfg.get("id"))


def find_dupe(db, cfg: dict, call: str, band: str, mode: str | None, submode: str | None = None,
              exclude_id: int | None = None) -> dict | None:
    """Saman kilpailun aiempi yhteys samaan kutsuun tuplasäännön mukaan, tai None."""
    call = str(call or "").strip().upper()
    if not active(cfg) or not call:
        return None
    rows = db.execute("SELECT id, call, start, band, mode, submode FROM qsos WHERE contest_id=? AND call=? AND start>=?"
                      " ORDER BY start DESC", (cfg["id"], call, float(cfg.get("since") or 0))).fetchall()
    rule = cfg.get("dupe") or "band_mode"
    cls = mode_class(mode, submode)
    for r in rows:
        if exclude_id and r["id"] == exclude_id:
            continue
        if rule == "once":
            return dict(r)
        if (r["band"] or "") != (band or ""):
            continue
        if rule == "band" or mode_class(r["mode"], r["submode"]) == cls:
            return dict(r)
    return None


def after_add(cfg: dict, q: dict) -> bool:
    """Kirjauksen jälkeen: sarjanumero eteenpäin. → True, jos asetukset muuttuivat."""
    if not active(cfg) or q.get("contest_id") != cfg["id"] or not cfg.get("serial"):
        return False
    stx = str(q.get("stx") or "")
    if stx.isdigit() and int(stx) >= int(cfg.get("next") or 1):
        cfg["next"] = int(stx) + 1
        return True
    return False


def sessions(db) -> list[dict]:
    """Lokin kilpailut: tunnus ja ajanjakso (yli 3 vuorokauden tauko aloittaa uuden). Uusin ensin."""
    out: list[dict] = []
    rows = db.execute("SELECT contest_id, start FROM qsos WHERE COALESCE(contest_id,'')<>'' ORDER BY contest_id, start")
    for cid, start in rows:
        last = out[-1] if out else None
        if last and last["id"] == cid and start - last["end"] <= 3 * 86400:
            last["end"] = start
            last["n"] += 1
        else:
            out.append({"id": cid, "start": start, "end": start, "n": 1})
    return sorted(out, key=lambda s: -s["end"])


# ---------------- Cabrillo ----------------
CAB_VHF = {"6m": "50", "4m": "70", "2m": "144", "1.25m": "222", "70cm": "432", "33cm": "902", "23cm": "1.2G"}
HF_EDGE = {"160m": 1800, "80m": 3500, "60m": 5351, "40m": 7000, "30m": 10100, "20m": 14000, "17m": 18068,
           "15m": 21000, "12m": 24890, "10m": 28000}


def cab_freq(q: dict) -> str:
    band = q.get("band") or ""
    if band in CAB_VHF:
        return CAB_VHF[band]
    f = q.get("freq")
    if f:
        return str(int(round(float(f) * 1000)))
    return str(HF_EDGE.get(band, 0))


def cab_mode(q: dict) -> str:
    m = (q.get("mode") or "").upper()
    if m == "CW":
        return "CW"
    if m == "FM":
        return "FM"
    if m in ("SSB", "AM", "DIGITALVOICE"):
        return "PH"
    if m == "RTTY":
        return "RY"
    return "DG"


def _clean_line(v) -> str:
    return " ".join(str(v or "").split())


def cabrillo(rows: list[dict], contest_id: str, my_call: str, my_grid: str, cab: dict) -> str:
    """Cabrillo 3.0 -tiedosto. rows aikajärjestyksessä."""
    cab = {**DEFAULT_CONTEST["cab"], **(cab or {})}
    my_call = (my_call or "").upper()
    head = [("START-OF-LOG", "3.0"), ("CREATED-BY", f"Monitor for Amateur Radio {__version__}"),
            ("CONTEST", contest_id), ("CALLSIGN", my_call),
            ("CATEGORY-OPERATOR", cab["operator"]), ("CATEGORY-ASSISTED", cab["assisted"]),
            ("CATEGORY-BAND", cab["band"]), ("CATEGORY-MODE", cab["mode"]), ("CATEGORY-POWER", cab["power"]),
            ("CATEGORY-TRANSMITTER", "ONE"), ("GRID-LOCATOR", (my_grid or "")[:6].upper()),
            ("LOCATION", cab.get("location")), ("CLUB", cab.get("club")), ("NAME", cab.get("name")),
            ("EMAIL", cab.get("email")), ("OPERATORS", cab.get("operators") or my_call),
            ("SOAPBOX", cab.get("soapbox"))]
    lines = [f"{k}: {_clean_line(v)}" for k, v in head if _clean_line(v)]
    for q in rows:
        mine = (q.get("my_call") or my_call or "").upper()
        sent = [q.get("rst_sent") or ""] if cab.get("rst", True) else []
        rcvd = [q.get("rst_rcvd") or ""] if cab.get("rst", True) else []
        sent += [str(q.get("stx") or "")]
        rcvd += [str(q.get("srx") or "")]
        exs = " ".join(f"{x or '-':<6}" for x in sent)
        exr = " ".join(f"{x or '-':<6}" for x in rcvd)
        lines.append(f"QSO: {cab_freq(q):>5} {cab_mode(q)} {time.strftime('%Y-%m-%d %H%M', time.gmtime(q['start']))} "
                     f"{mine:<13} {exs} {q['call']:<13} {exr}".rstrip())
    lines.append("END-OF-LOG:")
    return "\r\n".join(lines) + "\r\n"
