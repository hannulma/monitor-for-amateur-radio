"""SDR-tikut (RTL-SDR ja Airspy) suoraan ohjelmassa: tikun tunnistus, testi ja kuuntelu ilman radiota (0.54, Airspy 0.55).

Ohjelma ei pura signaaleja itse, vaan käynnistää valmiit erilliset ohjelmat (GPL, mukana asennuspaketissa kuten Direwolf):
- rtl_test: laitelista ja tikun testi
- APRS: rtl_fm (FM-ääni) → Direwolf. Tikku on APRS-osassa vain vastaanottava radio, joten kartta, iGate, kuuluvuus ja
  Kuulunko minä? toimivat kuten muillakin radioilla.
- Lentokoneet: rtl_sdr (raakanäytteet) → dump1090, jonka aircraft.json luetaan levyltä (ei verkkoporttia).
- Lentokoneiden viestit (0.54.0b2): rtl_sdr → dumpvdl2, jonka JSON-rivit luetaan sen tulosteesta ACARS-osaan. Viestit näytetään
  vain tässä ohjelmassa.
- Lentokoneiden viestit perinteisellä ACARSilla (0.56.0b9, noin 129–132 MHz): rtl_sdr → acarsdec, samoin JSON-rivit. Eri lähetystapa
  kuin VDL2:lla, joten purkuohjelmakin on eri.
- Laivat (0.55.0b3): rtl_sdr → AIS-catcher, jonka NMEA-lauseet luetaan sen tulosteesta oman vastaanottimen laivoiksi (ais.py). Molemmat
  AIS-kanavat kuunnellaan yhtä aikaa.
- Kuuntelu (0.54.0b3, FM ja vesiputous 0.57.0b1): rtl_sdr 1,2 MS/s → hfdec, ohjelman oma apuohjelma: puhe selaimeen, FT8/FT4 listaan ja ääni
  WSJT-X:lle (hfrx.py).
- Koko 2 m (0.60.0b1): sama hfdec 2,4 MS/s:n näytteistä. APRS ja satelliittien APRS puretaan koko ajan (kaksi Direwolfia, kaksi vastaanottavaa
  radiota), ja samalla voi kuunnella mitä tahansa 2 metrin taajuutta ja katsoa vesiputousta.
- Vuorottelu: sama tikku kuuntelee vuorotellen lentokoneita ja viestejä tai VDL2:ta ja ACARSia, koska niiden taajuudet ovat kaukana toisistaan.
Ohjelmien välillä on tavallinen putki, eikä tikun näytteitä kierrätetä Pythonin kautta (hfdecin valmiit äänet kulkevat).

Laiteperheet (family): "rtl" = mikä tahansa RTL2832U-piirin tikku merkistä riippumatta (rtl-sdr-ohjelmat), "airspy" = Airspy R2 ja Mini
(ohjelman oma airspyrx, joka muuntaa näytteet samojen purkuohjelmien muotoon). Muu koodi ei tunne eroa: rx_cmd() antaa komentorivin.
Tikut tunnistetaan sarjanumerosta ja tuotenimestä. Käyttö on tikkukohtainen
ja yksi kerrallaan, koska tikku kuuntelee vain kapeaa aluetta. Tikulla ei voi lähettää.
"""
from __future__ import annotations

import asyncio
import collections
import hashlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import __version__, logquiet, safefile
from .direwolf import NO_WINDOW, _cmdline, _die_with_parent
from .hfrx import LISTEN, SAT_HZ, V2_HI, V2_LO, V2_SPAN, HfRx, center_hz, direct, iq_args, normalize_hf, normalize_v2, normalize_wsjtx, tuned_hz
from .i18n import tr

log = logging.getLogger("bmmonitor.sdr")

USES = ("off", "aprs", "v2", "adsb", "vdl2", "acars", "msgs", "both", "ais", "hf")
APRS_USES = ("aprs", "v2")
AIR_USES, VDL2_USES, ACARS_USES = ("adsb", "both"), ("vdl2", "both", "msgs"), ("acars", "msgs")        # käyttö → lentokoneet / viestit lähetystavan mukaan
MSG_USES = ("vdl2", "both", "acars", "msgs")
CYCLE = {"both": ("adsb", "vdl2"), "msgs": ("vdl2", "acars")}          # vuorottelevat käytöt
SLOT = {"adsb": 120, "vdl2": 60, "acars": 60}     # s: vuorottelun jaksot. Kone pysyy kartalla 120 s viimeisestä havainnosta
MAX_STICKS = 4
EXT = ".exe" if sys.platform == "win32" else ""
FM_RATE = 24000                      # Hz: rtl_fm:n ääni Direwolfille
ADSB_HZ, ADSB_RATE, ADSB_GAIN = 1_090_000_000, 2_400_000, 49.6     # heikot pulssit: suurin vahvistus, ellei käyttäjä valitse
# VDL2-kanavat (MHz, Euroopan ja Pohjois-Amerikan käytössä olevat; 136,975 on yhteinen kutsukanava kaikkialla). Keskitaajuus ei saa
# olla kanavan kohdalla, koska tikun oma tasajännitepiikki on siinä.
VDL2_EU = (136_725_000, 136_775_000, 136_825_000, 136_875_000, 136_975_000)
VDL2_LO, VDL2_HI = 136_400_000, 137_300_000          # nämä mahtuvat oletuskeskitaajuuden näytekaistaan
VHF_LO, VHF_HI, CH_STEP, CH_MAX = 118_000_000, 137_300_000, 25_000, 8          # omat kanavat: ilmailun VHF-alue ja kanavaväli
VDL2_US = (136_650_000, 136_700_000, 136_800_000, 136_975_000)
VDL2_CENTER, VDL2_RATE, VDL2_GAIN = 136_850_000, 1_050_000, 40.2
# Perinteiset ACARS-kanavat (docs.airframes.io, mode-s.org, acarsd.org). Pohjois-Amerikan 129,125 ei mahdu samaan kaistaan 131,550:n kanssa.
ACARS_EU = (131_525_000, 131_550_000, 131_725_000, 131_825_000, 131_850_000)
ACARS_US = (130_025_000, 130_425_000, 130_450_000, 131_125_000, 131_550_000)
ACARS_ASIA = (131_450_000, 131_475_000, 131_550_000)
ACARS_RATE, ACARS_WIDE_RATE, ACARS_NARROW = 1_200_000, 2_400_000, 900_000          # acarsdec: 12 kHz:n kerrannainen; leveä, kun kanavat ovat kaukana toisistaan
CH_SPAN = {"vdl2": 900_000, "acars": 2_000_000}      # Hz: ylimmän ja alimman kanavan suurin väli
AIS_HZ, AIS_RATE = 162_000_000, 1_536_000        # kanavien 161,975 ja 162,025 MHz puolivälissä
AIS_WIDE_RATE = 288_000              # airspyrx antaa 16-bittiset näytteet valmiiksi kavennettuina
HZ_MIN, HZ_MAX = 24_000_000, 1_766_000_000
SAT_TOL = 10_000
RETRY = 10                           # s: uusi yritys, kun tikku puuttuu tai ohjelma pysähtyi
STALE = 20                           # s: lentokonetiedosto ei päivity
TEST_SECS = 5
DEFAULT_SDR = {"sticks": []}
# RTL-tikkujen viritinpiirit rtl-ohjelmien ilmoittamalla nimellä: taajuusalueet MHz (osmocomin taulukko) ja vahvistuksen portaat dB
# (librtlsdr; pitkistä luetteloista osa). Rajat vaihtelevat yksilöittäin, joten niistä vain kerrotaan eikä kuuntelua estetä.
TUNERS = {
    "E4000": (((52, 1100), (1250, 2200)), (42.0, 34.0, 29.0, 24.0, 21.5, 19.0, 16.5, 14.0, 11.5, 9.0, 6.5, 4.0, 1.5, -1.0)),
    "FC0012": (((22, 948.6),), (19.2, 17.9, 7.1, -4.0, -9.9)),
    "FC0013": (((22, 1100),), (19.7, 19.1, 18.4, 17.9, 7.1, 6.5, 5.8, -5.4, -9.9)),
    "2580": (((146, 308), (438, 924)), ()),                                                  # FCI FC2580: ei säädettävää vahvistusta
    "R820T": (((24, 1766),), None),
    "R828D": (((24, 1766),), None),
}
AIRSPY, AIRSPY_MODEL = "Airspy", "R2 / Mini"
AIRSPY_GAIN_MAX = 21                 # vahvistuksen portaat 0–21, ei desibelejä
AIRSPY_OUT = {"aprs": "fm", "adsb": "adsb", "vdl2": "vdl2", "acars": "acars", "ais": "ais", "hf": "iq"}


# ---------------- ohjelmat ----------------
def bundled_dir() -> Path | None:
    """Asennuspaketin sdr-kansio (PyInstaller) tai lähdekoodin vieressä oleva build/sdr."""
    base = getattr(sys, "_MEIPASS", None)
    cands = [Path(base) / "sdr"] if base else []
    cands.append(Path(__file__).resolve().parent.parent / "build" / "sdr")
    return next((d for d in cands if (d / f"rtl_test{EXT}").is_file()), None)


def find_tool(name: str) -> str:
    """Ohjelman polku: BMM_SDR_DIR, paketin oma kopio, PATH ja tavalliset asennuspaikat. Tyhjä = ei löydy."""
    dirs = [Path(d) for d in (os.environ.get("BMM_SDR_DIR", "").strip(),) if d]
    b = bundled_dir()
    if b:
        dirs.append(b)
    for d in dirs:
        exe = d / (name + EXT)
        if exe.is_file():
            if sys.platform != "win32" and not os.access(exe, os.X_OK):
                try:                               # paketin purku voi hukata suoritusoikeuden
                    exe.chmod(0o755)
                except OSError:
                    pass
            return str(exe)
    for n in ((name, "dump1090-fa") if name == "dump1090" else (name,)):
        p = shutil.which(n)
        if p:
            return p
        for d in () if sys.platform == "win32" else ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
            if os.path.isfile(f"{d}/{n}"):
                return f"{d}/{n}"
    return ""


# ---------------- asetukset ----------------
def stick_id(vendor: str, product: str, serial: str, n: int = 0) -> str:
    """Pysyvä tunniste: sama tikku saa samat asetukset seuraavallakin kerralla. n erottaa tikut, joilla on sama sarjanumero
    (halvoissa tikuissa se on usein 00000001)."""
    return "sdr" + hashlib.sha256(f"{vendor}|{product}|{serial}|{n}".encode()).hexdigest()[:8]


def family(s: dict) -> str:
    return "airspy" if s.get("vendor") == AIRSPY else "rtl"


def tuner_info(tuner: str) -> tuple:
    """Viritinpiirin (alueet, vahvistukset). Tuntemattomalla ei ole rajoja, ja vahvistukset None = tavalliset portaat."""
    return next((v for k, v in TUNERS.items() if k in (tuner or "")), ((), None))


def out_of_reach(tuner: str, hz: float) -> bool:
    rng = tuner_info(tuner)[0]
    return bool(rng) and not any(lo <= hz / 1e6 <= hi for lo, hi in rng)


def at_edge(tuner: str, hz: float) -> bool:
    """Taajuus on aivan virittimen alueen yläreunalla, joten herkkyys on huono (FC0013 ja lentokoneiden 1090 MHz)."""
    return any(lo <= hz / 1e6 <= hi < hz / 1e6 * 1.02 for lo, hi in tuner_info(tuner)[0])


def _num(v, lo, hi, kind=float):
    try:
        x = kind(str(v).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(tr("Virheellinen arvo: {x}", x=v)) from None
    if not lo <= x <= hi:
        raise ValueError(tr("Arvon pitää olla {a}–{b}", a=lo, b=hi))
    return x


def normalize_sdr(new: dict | None, old: dict | None = None) -> dict:
    """Tikkujen asetukset. Listasta puuttuva tikku poistetaan; tunnistetietoja (nimi, sarjanumero) ei voi muuttaa jälkikäteen."""
    prev = {s["id"]: s for s in (old or {}).get("sticks") or [] if isinstance(s, dict) and s.get("id")}
    items = (new or {}).get("sticks")
    wsjtx = normalize_wsjtx((new or {}).get("wsjtx"), (old or {}).get("wsjtx"))
    if items is None:
        return {"sticks": list(prev.values()), "wsjtx": wsjtx}
    if not isinstance(items, list) or len(items) > MAX_STICKS:
        raise ValueError(tr("Virheellinen valinta"))
    out: list[dict] = []
    for it in items:
        if not isinstance(it, dict):
            raise ValueError(tr("Virheellinen valinta"))
        sid = str(it.get("id") or "")
        if not re.fullmatch(r"sdr[0-9a-f]{8}", sid) or any(s["id"] == sid for s in out):
            raise ValueError(tr("Virheellinen valinta"))
        p = prev.get(sid) or {}
        s = {"id": sid, **{k: str(p.get(k) if p else it.get(k) or "")[:64] for k in ("vendor", "product", "serial")},
             "n": int(p.get("n") if p else _num(it.get("n") or 0, 0, 7, int))}
        if stick_id(s["vendor"], s["product"], s["serial"], s["n"]) != sid:
            raise ValueError(tr("Virheellinen valinta"))
        s["name"] = re.sub(r"[\x00-\x1f]", "", str(it.get("name", p.get("name")) or "")).strip()[:40]
        use = it.get("use", p.get("use") or "off")
        if use not in USES:
            raise ValueError(tr("Virheellinen valinta"))
        if use in AIR_USES and any(x["use"] in AIR_USES for x in out):
            raise ValueError(tr("Lentokoneita kuunnellaan yhdellä tikulla kerrallaan"))
        for uses, t in ((VDL2_USES, "VDL2"), (ACARS_USES, "ACARS")):          # eri tikut voivat kuunnella eri lähetystapoja yhtä aikaa
            if use in uses and any(x["use"] in uses for x in out):
                raise ValueError(tr("{t}-viestejä kuunnellaan yhdellä tikulla kerrallaan", t=t))
        if use == "ais" and any(x["use"] == "ais" for x in out):
            raise ValueError(tr("Laivoja kuunnellaan yhdellä tikulla kerrallaan"))
        if use in LISTEN and any(x["use"] in LISTEN for x in out):
            raise ValueError(tr("Kuuntelussa on yksi tikku kerrallaan"))
        s["use"] = use
        if use == "hf" or p.get("hf") or it.get("hf"):
            s["hf"] = normalize_hf(it.get("hf"), p.get("hf"))
        if use == "v2" or p.get("v2") or it.get("v2"):
            s["v2"] = normalize_v2(it.get("v2"), p.get("v2"))
        s["hz"] = _num(it.get("hz", p.get("hz")) or 144_800_000, HZ_MIN, HZ_MAX, lambda v: int(round(float(v))))
        if use == "v2" and "hz" in it and p and s["hz"] != p.get("hz") and not v2_ok(s["hz"]):
            raise ValueError(tr("APRS-taajuuden pitää olla 2 metrin alueella ({a}–{b} MHz), kun tikku kuuntelee koko 2 metriä.", a=V2_LO // 1_000_000, b=V2_HI // 1_000_000))
        g = it.get("gain", p.get("gain"))
        air = family(s) == "airspy"
        s["gain"] = None if g in (None, "", "auto") else int(_num(g, 0, AIRSPY_GAIN_MAX)) if air else round(_num(g, -10, 60), 1)
        if air:
            s["rate"] = "high" if it.get("rate", p.get("rate")) == "high" else "low"
        s["ppm"] = _num(it.get("ppm", p.get("ppm")) or 0, -200, 200, lambda v: int(round(float(v))))
        s["bias"] = bool(it.get("bias", p.get("bias")))
        for k in CH_SPAN:
            own = normalize_channels(it.get(k, p.get(k)), k)
            if own:
                s[k] = own
        out.append(s)
    return {"sticks": out, "wsjtx": wsjtx}


def normalize_channels(v, kind: str = "vdl2") -> list[int]:
    """Omat VDL2- tai ACARS-kanavat hertseinä, tyhjä = automaattinen. Kaikkien pitää mahtua samaan näytekaistaan."""
    if not v:
        return []
    if not isinstance(v, list):
        raise ValueError(tr("Virheellinen valinta"))
    out = sorted({_num(x, VHF_LO, VHF_HI, lambda y: int(round(float(y) / CH_STEP)) * CH_STEP) for x in v[:50]})
    if len(out) > CH_MAX:
        raise ValueError(tr("Valitse enintään {n} kanavaa", n=CH_MAX))
    if out[-1] - out[0] > CH_SPAN[kind]:
        raise ValueError(tr("Tikku ei kuule näin kaukana toisistaan olevia kanavia yhtä aikaa. Ylimmän ja alimman väli saa olla enintään {k} kHz.", k=CH_SPAN[kind] // 1000))
    return out


def aprs_presets(cc: str) -> list[dict]:
    """Taajuusvalinnat käyttäjän maan mukaan: kahden metrin APRS, 70 cm:n APRS (ITU-alue 1) ja satelliitit."""
    from .rigdesk import default_mem
    rows = [m for use in ("vhf", "uhf") for m in default_mem(use, cc) if m.get("aprs")]
    return [{"hz": m["hz"], "n": "APRS 70 cm" if m["hz"] > 400_000_000 else m["n"] if m["n"] != "APRS" else "APRS 2 m"} for m in rows] + [{"hz": SAT_HZ, "n": "Satelliitit ja ISS"}]


def aprs_band(hz: int) -> str:
    if abs(hz - SAT_HZ) <= SAT_TOL:
        return "sat"
    return "uhf" if hz >= 300_000_000 else "hf" if hz < 50_000_000 else "vhf"


def v2_ok(hz: int) -> bool:
    """APRS-taajuus, joka mahtuu samaan näytekaistaan satelliittien 145,825 MHz:n kanssa mutta ei ole sama."""
    return V2_LO <= hz <= V2_HI and SAT_TOL < abs(hz - SAT_HZ) <= 2 * V2_SPAN - 50_000


def stick_name(s: dict) -> str:
    return s.get("name") or " ".join(x for x in (s.get("vendor"), s.get("product")) if x) or tr("SDR-tikku")


def fm_args(s: dict, index: int) -> list[str]:
    """rtl_fm: FM-ääni 24 kHz:n näytteinä. -F 9 vaimentaa viereiset kanavat, dc poistaa taajuusvirheen tasajännitteen."""
    a = ["-d", str(index), "-f", str(int(s["hz"])), "-M", "fm", "-s", str(FM_RATE), "-F", "9", "-E", "dc", "-p", str(int(s.get("ppm") or 0))]
    if s.get("gain") is not None:
        a += ["-g", str(s["gain"])]
    return a + (["-T"] if s.get("bias") else []) + ["-"]


def adsb_args(s: dict, index: int) -> list[str]:
    g = ADSB_GAIN if s.get("gain") is None else s["gain"] or 0.1             # rtl_sdr: 0 = automaattinen, muuten virittimen lähin porras
    return ["-d", str(index), "-f", str(ADSB_HZ), "-s", str(ADSB_RATE), "-g", str(g), "-p", str(int(s.get("ppm") or 0))] + (["-T"] if s.get("bias") else []) + ["-"]


def vdl2_channels(cc: str, own=None) -> tuple:
    """Kuunneltavat kanavat: käyttäjän valitsemat tai maanosan mukaan."""
    from .rigdesk import region
    if own:
        return tuple(own)
    return VDL2_US if region(cc) == 2 else VDL2_EU


def acars_channels(cc: str, own=None) -> tuple:
    """Perinteiset ACARS-kanavat: käyttäjän valitsemat tai ITU-alueen mukaan."""
    from .rigdesk import region
    return tuple(own) if own else {2: ACARS_US, 3: ACARS_ASIA}.get(region(cc), ACARS_EU)


def mid_center(channels) -> int:
    """Kanavien keskikohta puolikkaan kanavavälin kohdalla: tikun tasajännitepiikki ei osu millekään kanavalle."""
    return round(((min(channels) + max(channels)) / 2 - CH_STEP / 2) / CH_STEP) * CH_STEP + CH_STEP // 2


def vdl2_center(channels) -> int:
    """Näytekaistan keskitaajuus: puoli kanavaväliä sivuun, jos kanava olisi keskellä tasajännitepiikin kohdalla."""
    if channels and not all(VDL2_LO <= c <= VDL2_HI for c in channels):
        return mid_center(channels)
    return VDL2_CENTER + (CH_STEP // 2 if VDL2_CENTER in (channels or ()) else 0)


def acars_rate(channels) -> int:
    return ACARS_RATE if max(channels) - min(channels) <= ACARS_NARROW else ACARS_WIDE_RATE


def acars_args(s: dict, index: int) -> list[str]:
    """s["acars"] = kuunneltavat kanavat (myös automaattiset, _start täyttää ne)."""
    g = VDL2_GAIN if s.get("gain") is None else s["gain"] or 0.1
    return ["-d", str(index), "-f", str(mid_center(s["acars"])), "-s", str(acars_rate(s["acars"])), "-g", str(g), "-p", str(int(s.get("ppm") or 0))] + (["-T"] if s.get("bias") else []) + ["-"]


def vdl2_args(s: dict, index: int) -> list[str]:
    g = VDL2_GAIN if s.get("gain") is None else s["gain"] or 0.1
    return ["-d", str(index), "-f", str(vdl2_center(s.get("vdl2"))), "-s", str(VDL2_RATE), "-g", str(g), "-p", str(int(s.get("ppm") or 0))] + (["-T"] if s.get("bias") else []) + ["-"]


def ais_args(s: dict, index: int) -> list[str]:
    """Ilman -g:tä vahvistus on automaattinen: laivojen signaalit vaihtelevat paljon etäisyyden mukaan."""
    a = ["-d", str(index), "-f", str(AIS_HZ), "-s", str(AIS_RATE), "-p", str(int(s.get("ppm") or 0))]
    return a + (["-g", str(s["gain"] or 0.1)] if s.get("gain") is not None else []) + (["-T"] if s.get("bias") else []) + ["-"]


def airspy_args(kind: str, s: dict, serial: str) -> list[str]:
    """airspyrx: näytteet valmiiksi purkuohjelman nopeudella. Taajuuskorjaus ja vahvistuksen automatiikka ovat apuohjelmassa."""
    hz = {"aprs": s["hz"], "adsb": ADSB_HZ, "vdl2": vdl2_center(s.get("vdl2")), "acars": mid_center(s.get("acars") or ACARS_EU), "ais": AIS_HZ}.get(kind) or center_hz(s)
    a = ["-d", str(serial), "-f", str(int(hz)), "-o", "acars" if s.get("use") == "v2" else AIRSPY_OUT[kind], "-r",          # acars = 2,4 MS/s
          s.get("rate") or "low", "-p", str(int(s.get("ppm") or 0))]
    if s.get("gain") is not None:
        a += ["-g", str(int(s["gain"]))]
    return a + (["-b"] if s.get("bias") else [])


def rx_cmd(kind: str, s: dict, dev) -> tuple[str, list[str]]:
    """Laitetta lukeva ohjelma ja sen valitsimet. kind = aprs | adsb | vdl2 | acars | ais | hf, dev = laitteen tunnus (järjestys- tai sarjanumero)."""
    if family(s) == "airspy":
        return "airspyrx", airspy_args(kind, s, dev)
    tool, fn = {"aprs": ("rtl_fm", fm_args), "adsb": ("rtl_sdr", adsb_args), "vdl2": ("rtl_sdr", vdl2_args), "acars": ("rtl_sdr", acars_args), "ais": ("rtl_sdr", ais_args), "hf": ("rtl_sdr", iq_args)}[kind]
    return tool, fn(s, dev)


def dumpvdl2_args(channels, fmt: str = "U8") -> list[str]:
    return ["--iq-file", "-", "--sample-format", fmt, "--oversample", str(VDL2_RATE // 105_000), "--centerfreq", str(vdl2_center(channels)),
            "--output", "decoded:json:file:path=-", *map(str, channels)]


def acarsdec_args(channels, wide: bool = False) -> list[str]:
    """acarsdec: näytteet vakiosyötteestä, viestit JSON-riveinä tulosteeseen. -T = kellonaika viesteihin, wide = 16-bittiset näytteet (Airspy)."""
    return ["-T", "-i", "BMM", "--output", "json:file", "--iqfile", f"file=-,sr={ACARS_WIDE_RATE if wide else acars_rate(channels)},format={'S16' if wide else 'U8'}",
            "-c", f"{mid_center(channels) / 1e6:.4f}", *(f"{c / 1e6:.3f}" for c in channels)]


def catcher_args(wide: bool = False) -> list[str]:
    """AIS-catcher: näytteet vakiosyötteestä, vain NMEA-lauseet tulosteeseen. Verkkoon se ei lähetä mitään ilman eri valitsimia."""
    return ["-r", "CS16" if wide else "CU8", ".", "-s", str(AIS_WIDE_RATE if wide else AIS_RATE), "-n"]


def dump_args(outdir: Path, home, fmt: str = "UC8") -> list[str]:
    a = ["--ifile", "-", "--iformat", fmt, "--write-json", str(outdir), "--write-json-every", "1", "--quiet"]
    return a + (["--lat", f"{home[0]:.3f}", "--lon", f"{home[1]:.3f}"] if home else [])      # maassa olevien koneiden sijainti


# ---------------- tulosteen tulkinta ----------------
LIST_RE = re.compile(r"^\s+(\d+):\s\s(.*), (.*), SN: (.*)$")
TUNER_RE = re.compile(r"^Found (.+?) tuner\s*$")
LOST_RE = re.compile(r"lost at least (\d+) bytes")
PORT_RE = re.compile(r"^\s+USB port ([\d.-]+)@(\d+)\s*$")
TWINS = 8                            # samannimisiä ja -numeroisia tikkuja enintään


def _clean(s: str) -> str:
    return re.sub(r"[^\x20-\x7e\xa0-\uffff]", "", s).strip()[:64]


def parse_list(text: str) -> list[dict]:
    """rtl_testin laitelista. Tikku, jota ei voi avata (ajuri tai käyttöoikeus), näkyy ilman nimeä ja sarjanumeroa: "open": False.
    Mukana oleva rtl_test kertoo myös USB-portin ja osoitteen, joka vaihtuu joka kerta, kun tikku kytketään."""
    out, seen = [], collections.Counter()
    for line in text.splitlines():
        m = PORT_RE.match(line)
        if m and out:
            out[-1].update(port=m[1], addr=m[2])
        m = LIST_RE.match(line)
        if not m:
            continue
        v, p, s = (_clean(x) for x in m.groups()[1:])
        n = seen[(v, p, s)]
        seen[(v, p, s)] += 1
        out.append({"index": int(m[1]), "vendor": v, "product": p, "serial": s, "n": n, "id": stick_id(v, p, s, n), "open": bool(v or p or s)})
    return out


def tell_apart(rows: list[dict], known: dict[int, dict], taken: set[int] = frozenset()) -> list[int]:
    """Samanlaiset tikut (sama valmistaja, tuote ja sarjanumero) → järjestysnumerot n, joihin asetukset on tallennettu.
    rows: [{"port", "tuner"}], known: n → {"port", "tuner"} viime kerralta, tyhjä = ei tiedossa. taken: numerot, jotka ovat jo toisella tikulla.
    Viritinpiiri ei vaihdu, joten väärä viritin sulkee tikun aina pois. Portti ratkaisee, jos virittimet ovat samat."""
    out: list[int | None] = [None] * len(rows)
    free = {n: k for n, k in sorted(known.items()) if n not in taken}
    same = lambda a, b, key: bool(a.get(key)) and a.get(key) == b.get(key)                                          # noqa: E731
    clash = lambda a, b: bool(a.get("tuner") and b.get("tuner") and a["tuner"] != b["tuner"])                       # noqa: E731
    for fits in (lambda r, k: same(r, k, "port") and not clash(r, k), lambda r, k: same(r, k, "tuner"), lambda r, k: not clash(r, k)):
        for i, r in enumerate(rows):
            if out[i] is None:
                out[i] = next((n for n, k in free.items() if fits(r, k)), None)
                free.pop(out[i], None)
    for i in range(len(rows)):                     # ennen näkemätön tikku ei saa toisen asetuksia
        if out[i] is None:
            used = {*taken, *(n for n in out if n is not None)}
            out[i] = next((n for n in range(TWINS) if n not in used and n not in known), None)
            if out[i] is None:
                out[i] = next((n for n in range(TWINS) if n not in used), TWINS - 1)
    return out


AIRSPY_ERR = re.compile(r"^airspyrx error: (\w+)")


def usb_reason(err: int) -> str:
    """libusb-virhe laitteen avauksessa selkokielellä. Windowsissa laitteen voi avata vain yksi ohjelma, ja muut saavat virheen -3."""
    if err == -6 or (err == -3 and sys.platform == "win32"):
        return tr("Toinen ohjelma käyttää tikkua (esim. readsb, dump1090 tai SDR-ohjelma). Sulje se.")
    return tr("Ohjelmalla ei ole oikeutta käyttää tikkua.") if err == -3 else tr("Tikun ajuri puuttuu tai on väärä.")


def explain(line: str) -> str:
    """Tikkuohjelman tulosterivi → selkokielinen virhe tai ""."""
    m = AIRSPY_ERR.match(line)
    if m:
        code = m[1]
        return (usb_reason({"access": -3, "busy": -6, "driver": -12}[code]) if code in ("access", "busy", "driver")
                else tr("Tikkua ei löydy. Onko se kiinni tietokoneessa?") if code == "nodev"
                else tr("Tikku irtosi tai lakkasi vastaamasta. Kokeile toista USB-porttia.") if code == "lost" else tr("Tikku ei vastannut"))
    if re.search(r"No supported devices found|No matching devices found", line):
        return tr("Tikkua ei löydy. Onko se kiinni tietokoneessa?")
    if re.search(r"usb_open error -3|LIBUSB_ERROR_ACCESS|Please fix the device permissions", line):
        return tr("Ohjelmalla ei ole oikeutta käyttää tikkua.")
    if re.search(r"usb_open error -(12|5)\b|LIBUSB_ERROR_NOT_SUPPORTED", line):
        return tr("Tikun ajuri puuttuu tai on väärä.")
    if re.search(r"usb_claim_interface error|usb_open error -6|Kernel driver is active|Resource busy", line):
        return tr("Toinen ohjelma käyttää tikkua (esim. readsb, dump1090 tai SDR-ohjelma). Sulje se.")
    if "No supported tuner found" in line:
        return tr("Tikun viritinpiiriä ei tunnistettu.")
    if re.search(r"cb transfer status|Device error detected|Library error|Failed to submit transfer", line):
        return tr("Tikku irtosi tai lakkasi vastaamasta. Kokeile toista USB-porttia.")
    return ""


def parse_airspy(text: str) -> list[dict]:
    """airspyrx --list → samanlaiset rivit kuin parse_list. Laitteella, jota ei voi avata, ei ole sarjanumeroa; "err" kertoo syyn."""
    try:
        rows = [x for x in json.loads(text or "[]") if isinstance(x, dict)]
    except ValueError:
        return []
    out, seen = [], collections.Counter()
    for i, x in enumerate(rows):
        err = int(x.get("err") or 0)
        sn = "" if err else _clean(str(x.get("serial") or ""))
        n = seen[sn]
        seen[sn] += 1
        out.append({"index": f"a{i}", "dev": sn, "vendor": AIRSPY, "product": AIRSPY_MODEL, "serial": sn, "n": n,
                    "id": stick_id(AIRSPY, AIRSPY_MODEL, sn, n), "open": not err, "err": err})
    return out


def _output(exe: str, args: list[str], timeout: float) -> tuple[str, str]:
    kw = {"creationflags": NO_WINDOW} if sys.platform == "win32" else {}
    try:
        r = subprocess.run([exe, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, cwd=str(Path(exe).parent), **kw)
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError(tr("Tikkujen haku epäonnistui: {e}", e=str(e) or e.__class__.__name__)) from None
    return r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def have_tools() -> bool:
    return bool(find_tool("rtl_test") or find_tool("airspyrx"))


def run_list(timeout: float = 15) -> tuple[list[dict], str]:
    """Kytketyt tikut (rtl_test tulostaa listan ja lopettaa avaamatta tikkua, koska pyydettyä laitetta ei ole). → (tikut, tuloste)"""
    if not have_tools():
        raise RuntimeError(tr("SDR-ohjelmat puuttuvat tästä asennuksesta (lähdekoodista ajettaessa asenna rtl-sdr ja dump1090)"))
    rows, text = [], ""
    exe = find_tool("rtl_test")
    if exe:
        out, err = _output(exe, ["-d", "bmm-list"], timeout)
        text = err + out
        rows = parse_list(text)
    exe = find_tool("airspyrx")
    if exe:
        out, _ = _output(exe, ["--list"], timeout)
        air = parse_airspy(out)
        if air:
            rows += air
            text = (text if len(rows) > len(air) else "") + "\nAirspy: " + ", ".join(x["serial"] or f"usb {x['err']}" for x in air) + "\n"
    return rows, text


AIRSPY_TEST = re.compile(r"^test (\d+) S/s: received ([\d.]+) % in [\d.]+ s, dropped ([\d.]+) %", re.M)


def run_airspy_test(serial: str, rate: str = "low", secs: float = 3) -> dict:
    """Airspyn testi kummallakin näytenopeudella. Kadonneet näytteet lasketaan käytössä olevasta nopeudesta."""
    exe = find_tool("airspyrx")
    try:
        _, text = _output(exe, ["-d", serial, "--test", str(secs)], secs * 2 + 20)
    except RuntimeError as e:
        text, err = "", str(e)
    else:
        err = next((e for e in map(explain, text.splitlines()) if e), "")
    rows = sorted((int(a), max(100 - float(b) - 1, float(c), 0)) for a, b, c in AIRSPY_TEST.findall(text))      # 1 %: palojen saapumisajan tarkkuus
    lost = rows[-1 if rate == "high" else 0][1] if rows else 0.0
    if not err and not rows:
        err = tr("Tikku ei vastannut")
    if not err and lost > 0.5:
        err = tr("Näytteitä katoaa ({p} %). Kokeile toista näytenopeutta tai toista USB-porttia ilman jakajaa.", p=f"{lost:.1f}")
    tuner = next((m[1] for m in map(TUNER_RE.match, text.splitlines()) if m), "")
    return {"ok": not err, "error": err, "tuner": tuner, "lost": round(lost, 2), "text": text}


def run_tuner(index: int, timeout: float = 5) -> str:
    """Tikun viritinpiiri: avataan ja suljetaan saman tien. Tyhjä = tikkua ei saatu auki."""
    exe = find_tool("rtl_test")
    kw = {"creationflags": NO_WINDOW} if sys.platform == "win32" else {}
    try:
        p = subprocess.Popen([exe, "-d", str(index), "-t"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, cwd=str(Path(exe).parent), **kw)
    except OSError:
        return ""
    t = threading.Timer(timeout, p.kill)
    t.start()
    try:
        tuner = next((m[1] for m in (TUNER_RE.match(x.decode("utf-8", "replace").strip()) for x in p.stderr) if m), "")
        if "E4000" in tuner:                       # valitsin -t mittaisi sen alueen; muilla ohjelma lopettaa heti itse
            p.terminate()
        p.stderr.read()
        p.stderr.close()
        p.wait()
    finally:
        t.cancel()
    return tuner


def run_test(index: int, secs: float = TEST_SECS) -> dict:
    """Lukee tikkua muutaman sekunnin (rtl_test) ja kertoo virittimen, kadonneet näytteet ja virheet."""
    exe = find_tool("rtl_test")
    kw = {"creationflags": NO_WINDOW} if sys.platform == "win32" else {}
    p = subprocess.Popen([exe, "-d", str(index), "-s", str(ADSB_RATE)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         cwd=str(Path(exe).parent), **kw)
    try:
        out, _ = p.communicate(timeout=secs)
        alive = False                              # loppui itse: tikkua ei saatu auki tai se irtosi
    except subprocess.TimeoutExpired:
        alive = True
        p.terminate()
        try:
            out, _ = p.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            out, _ = p.communicate()
    text = out.decode("utf-8", "replace")
    lost = sum(int(x) for x in LOST_RE.findall(text))
    pct = 100 * lost / (2 * ADSB_RATE * secs)
    tuner = next((m[1] for m in map(TUNER_RE.match, text.splitlines()) if m), "")
    err = "" if alive else next((e for e in map(explain, text.splitlines()) if e), "") or tr("Tikku ei vastannut")
    if not err and pct > 0.5:
        err = tr("Näytteitä katoaa ({p} %). Kokeile toista USB-porttia ilman jakajaa.", p=f"{pct:.1f}")
    lv = run_levels(index) if not err else None
    if lv and dead(*lv):
        err = tr("Tikku lähettää näytteitä, mutta ei kuule mitään. Irrota tikku ja kytke se takaisin.")
    return {"ok": not err, "error": err, "tuner": tuner, "lost": round(pct, 2), "text": text, "levels": lv}


LEVEL_BYTES = 524_288                # neljännessekunti; jälkimmäinen puolikas mitataan, koska alussa viritin vasta asettuu


def iq_levels(raw: bytes) -> tuple[float, float]:
    """Näytteiden vaihtelu (keskihajonta, 8-bittisiä askelia) I- ja Q-haarassa erikseen."""
    out = []
    for b in (raw[0::2], raw[1::2]):
        m = sum(b) / max(len(b), 1)
        out.append(round(max(sum(x * x for x in b) / max(len(b), 1) - m * m, 0) ** 0.5, 2))
    return out[0], out[1]


def dead(i: float, q: float) -> bool:
    """Toinen tai kumpikin haara on mykkä: silloin mitään ei kuulu, vaikka näytteitä tulee tasaisesti."""
    return max(i, q) < 0.05 or (max(i, q) > 0.5 and min(i, q) < 0.05 * max(i, q))


def run_levels(index: int, hz: int = AIS_HZ, timeout: float = 6) -> tuple[float, float] | None:
    """rtl_test laskee vain, tulevatko kaikki näytteet perille. Tämä katsoo, onko niissä mitään. None = ei saatu mitattua."""
    exe = find_tool("rtl_sdr")
    if not exe:
        return None
    kw = {"creationflags": NO_WINDOW} if sys.platform == "win32" else {}
    try:
        p = subprocess.Popen([exe, "-d", str(index), "-f", str(hz), "-s", "1024000", "-n", str(LEVEL_BYTES // 2), "-"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, cwd=str(Path(exe).parent), **kw)
    except OSError:
        return None
    t = threading.Timer(timeout, p.kill)
    t.start()
    try:
        raw = p.stdout.read(LEVEL_BYTES)
        p.stdout.close()
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            p.terminate()
            p.wait()
    finally:
        t.cancel()
    return iq_levels(raw[len(raw) // 4 * 2:]) if len(raw) >= LEVEL_BYTES // 2 else None


# ---------------- prosessit ----------------
class StickProc:
    """Tikkua lukeva ohjelma (rtl_fm tai rtl_sdr), jonka näytteet menevät putkeen. Tuloste kerätään tilaksi ja virheeksi."""

    def __init__(self, name: str):
        self.name = name
        self.proc: asyncio.subprocess.Process | None = None
        self.old: asyncio.subprocess.Process | None = None
        self.lines: collections.deque[str] = collections.deque(maxlen=60)
        self.error = ""
        self.tuner = ""
        self.on_tuner = None                       # kutsutaan, kun ohjelma kertoo virittimen

    async def start(self, tool: str, args: list[str], stdout: int):
        exe = find_tool(tool)
        if not exe:
            raise RuntimeError(tr("SDR-ohjelmat puuttuvat tästä asennuksesta (lähdekoodista ajettaessa asenna rtl-sdr ja dump1090)"))
        self.error = ""
        self.proc = await spawn(exe, args, stdout=stdout, stderr=asyncio.subprocess.PIPE)
        log.info("SDR %s: %s käynnistetty", self.name, tool)
        asyncio.get_running_loop().create_task(self._read(self.proc))

    async def _read(self, proc):
        while True:
            try:
                raw = await proc.stderr.readline()
            except ValueError:                     # ylipitkä rivi
                continue
            if not raw:
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            self.lines.append(line)
            m = TUNER_RE.match(line)
            if m:
                self.tuner = m[1]
                if self.on_tuner:
                    self.on_tuner(m[1])
            e = explain(line)
            if e and not self.error:
                self.error = e
                log.warning("SDR %s: %s", self.name, line)
        code = await proc.wait()
        log.info("SDR %s: tikkuohjelma pysähtyi, koodi %s", self.name, code)

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    def stop(self):
        p, self.proc = self.proc, None
        self.old = p or self.old
        end_process(p)

    async def gone(self, timeout: float = 5):
        """Odottaa, että pysäytetty ohjelma on vapauttanut tikun."""
        if self.old is not None and self.old.returncode is None:
            try:
                await asyncio.wait_for(self.old.wait(), timeout)
            except asyncio.TimeoutError:
                pass


async def spawn(exe: str, args: list[str], stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL):
    kw = {"creationflags": NO_WINDOW} if sys.platform == "win32" else {}
    if sys.platform.startswith("linux"):
        kw["preexec_fn"] = _die_with_parent
    return await asyncio.create_subprocess_exec(exe, *args, stdin=stdin, stdout=stdout, stderr=stderr, cwd=str(Path(exe).parent), **kw)


class BandFeed:
    """Yhden pakettikanavan ääni koko 2 metrin tikulta Direwolfille. SdrLink käyttää tätä samoin kuin StickProcia, mutta tikun ohjelma on hubin."""

    def __init__(self, hub, sid: str, n: int):
        self.hub, self.sid, self.n = hub, sid, n
        self.error = ""
        self.lines: tuple = ()                     # tikkuohjelman tuloste on hubin ohjelmalla
        self.w = None                              # Direwolfin vakiosyöte (StreamWriter)
        self.at = time.time()                      # viimeksi ääntä

    @property
    def tuner(self) -> str:
        return (self.hub.state.get(self.sid) or {}).get("tuner") or ""

    @property
    def running(self) -> bool:
        j = self.hub.jobs.get(self.sid)
        return j is not None and j["stick"].running

    def write(self, pcm: bytes):
        self.at = time.time()
        if self.w is not None and not self.w.is_closing() and self.w.transport.get_write_buffer_size() < 200_000:          # jumissa oleva Direwolf ei saa kasvattaa muistia
            self.w.write(pcm)

    def stop(self):
        self.w = None
        if self.hub.feeds.get((self.sid, self.n)) is self:
            del self.hub.feeds[(self.sid, self.n)]


def end_process(p):
    if p is None or p.returncode is not None:
        return
    try:
        p.terminate()
    except ProcessLookupError:
        return
    try:
        asyncio.get_running_loop().call_later(3, lambda: p.returncode is None and p.kill())
    except RuntimeError:                           # silmukka on jo suljettu (ohjelman lopetus)
        pass


def kill_stale(pidfile: Path, marker: str):
    """Lopettaa edellisestä kerrasta jääneen purkuohjelman (ohjelma kaatui): pid-tiedosto ja tuloskansio komentorivillä."""
    try:
        pid = int(pidfile.read_text().strip())
    except (OSError, ValueError):
        return
    if pid > 1 and marker in _cmdline(pid):
        log.info("Lopetetaan aiempi purkuohjelma (pid %d)", pid)
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=10, creationflags=NO_WINDOW)
            else:
                os.kill(pid, 15)
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        pidfile.unlink()
    except OSError:
        pass


class SdrHub:
    """Tikut ja niiden käyttö. Lentokonetikun ohjelmat ovat tämän hoidossa; APRS-tikut näkyvät radioina APRS-osalle (radios())."""

    def __init__(self, mon, workdir: Path, demo: bool = False):
        self.mon = mon
        self.workdir = workdir
        self.demo = demo
        self.found: list[dict] = []
        self.scanned: float | None = None
        self.scan_error = ""
        self.lock = asyncio.Lock()                 # yksi ohjelma kerrallaan etsii tai avaa tikkua
        self.wake = asyncio.Event()
        self.state: dict[str, dict] = {}           # tikku → {"st", "error", "tuner", "since"}
        self.tests: dict[str, dict] = {}
        self.tuners = self._load("tuners")         # tikku → viritinpiiri: kerran nähty muistetaan, jotta rajat tiedetään ennen käynnistystä
        self.ports = self._load("ports")           # tikku → USB-portti, jossa se viimeksi oli
        self.at: dict[str, tuple | None] = {}      # tikku → sen avain, kun se viimeksi avattiin
        self.plugged: dict[tuple, str] = {}        # (nimi, sarjanumero, portti, osoite) → tikku: pysyy samana, kunnes tikku irrotetaan
        self.last: dict[str, StickProc] = {}       # tikun viimeisin ohjelma: seuraava odottaa sen loppumista
        self.busy: set[str] = set()                # testattavana: kuuntelu odottaa
        self.jobs: dict[str, dict] = {}            # tikku → {"kind": adsb | vdl2 | acars | ais | hf, "sig", "stick": StickProc, "dec": purkuohjelma, "dir", "t0"}
        self.feeds: dict[tuple, BandFeed] = {}     # (tikku, pakettikanava) → Direwolfin syöte koko 2 metrin käytössä
        self.retry_at: dict[str, float] = {}
        self.t0 = time.time()                      # vuorottelun alkuhetki
        self.air = {"n": 0, "pos": 0, "rate": None, "total": None, "t": None, "t0": None, "heard": None, "stats": None}
        self.msg = {"n": 0, "frames": 0, "last": None}
        self.poa = {"n": 0, "frames": 0, "last": None}                         # sama perinteiselle ACARSille
        self.chan: dict[int, list] = {}           # VDL2-kanava (Hz) → [viestit, kehykset, viimeksi kuultu]
        self.achan: dict[int, list] = {}          # ACARS-kanavat samoin
        self.sea = {"n": 0, "last": None}          # AIS-viestit
        self.snap: tuple[float, list] = (0.0, [])  # viimeisimmät koneet: pysyvät kartalla viestijakson ajan
        self.hf = HfRx(self)
        self.hf_synced: tuple | None = None

    @property
    def cfg(self) -> dict:
        return self.mon.cfg["sdr"]

    def sticks(self) -> list[dict]:
        return self.cfg.get("sticks") or []

    def stick(self, sid: str) -> dict | None:
        return next((s for s in self.sticks() if s["id"] == sid), None)

    # ---------------- virittimet ----------------
    def _load(self, what: str) -> dict[str, str]:
        try:
            d = json.loads((self.workdir / f"{what}.json").read_text("utf-8"))
            return {str(k): str(v)[:60] for k, v in d.items()} if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def know(self, sid: str, tuner: str = "", port: str = ""):
        for what, d, v in (("tuners", self.tuners, tuner), ("ports", self.ports, port)):
            if not v or d.get(sid) == v:
                continue
            d[sid] = v
            self.mon.dirty = True
            if self.demo:
                continue
            try:
                self.workdir.mkdir(parents=True, exist_ok=True)
                safefile.write_json(self.workdir / f"{what}.json", dict(list(d.items())[-20:]))
            except OSError as e:
                log.info("Tikun tietojen tallennus ei onnistunut: %s", e)

    # ---------------- laitteet ----------------
    async def scan(self) -> list[dict]:
        """Etsii kytketyt tikut. Oman ohjelman jo käyttämää tikkua ei Windowsissa voi avata toiseen kertaan, joten sen nimi säilyy."""
        if self.demo:
            v, p, s = "Realtek", "RTL2838UHIDIR", "00000001"
            self.found = [{"index": 0, "vendor": v, "product": p, "serial": s, "n": 0, "id": stick_id(v, p, s), "open": True}]
            self.scanned, self.scan_error = time.time(), ""
            self.mon.dirty = True
            return self.found
        async with self.lock:
            return await self._scan()

    async def _scan(self) -> list[dict]:
        try:
            rows, _ = await self._rows()
            self.scan_error = ""
        except RuntimeError as e:
            rows, self.scan_error = [], str(e)
        self.found, self.scanned = rows, time.time()
        self.mon.dirty = True
        return rows

    async def _rows(self) -> tuple[list[dict], str]:
        """Kytketyt tikut (kutsuja pitää lukkoa), samanlaiset tikut omilla tunnuksillaan."""
        rows, text = await asyncio.to_thread(run_list)
        live = [f for f in self.found if f["id"] in self.running_ids()]
        for r in rows:
            if not r["open"] and live:
                old = next((f for f in live if r.get("port") and (f.get("port"), f.get("addr")) == (r["port"], r["addr"])), None) or next((f for f in live if f["index"] == r["index"]), None)
                if old:
                    r.update({k: old[k] for k in ("vendor", "product", "serial", "n", "id", "open", "dev") if k in old}, kept=True)
        groups: dict[tuple, list[dict]] = {}
        for r in rows:
            if r["open"] and r.get("port"):        # ilman porttia (järjestelmän oma rtl_test) jää vain järjestys
                groups.setdefault((r["vendor"], r["product"], r["serial"]), []).append(r)
        for who, twins in groups.items():
            await self._tell_apart(who, twins)
        now = {self._plug(r) for g in groups.values() for r in g}
        self.plugged = {k: v for k, v in self.plugged.items() if k in now}
        return rows, text

    @staticmethod
    def _plug(r: dict) -> tuple:
        return r["vendor"], r["product"], r["serial"], r["port"], r["addr"]

    async def _tell_apart(self, who: tuple, twins: list[dict]):
        """Samanlaisten tikkujen järjestysnumerot portin ja virittimen perusteella. Viritin luetaan vain juuri kytketystä tikusta,
        ja vain jos tikkuja on useampi tai ainoa on vaihtanut porttia."""
        ids = {n: stick_id(*who, n) for n in range(TWINS)}
        conf = {s["id"] for s in self.sticks()}
        known = {n: {"port": self.ports.get(i), "tuner": self.tuners.get(i)} for n, i in ids.items() if i in conf or i in self.ports or i in self.tuners}
        new = []
        for r in twins:
            if not r.get("kept"):
                sid = self.plugged.get(self._plug(r))
                n = next((n for n, i in ids.items() if i == sid), None)
                if n is None:
                    new.append(r)
                else:
                    r.update(n=n, id=sid)
        taken = {r["n"] for r in twins if r not in new}
        moved = len(known) == 1 and next(iter(known.values()))["tuner"] and next(iter(known.values()))["port"] not in (r["port"] for r in new)
        for r in new:
            r["tuner"] = await asyncio.to_thread(run_tuner, r["index"]) if len(twins) > 1 or len(known) > 1 or moved else ""
        for r, n in zip(new, tell_apart(new, known, taken)):
            r.update(n=n, id=ids[n])
            self.know(r["id"], r["tuner"], r["port"])
            if r.pop("tuner") or (len(twins) == 1 and len(known) < 2):          # viritintä ei saatu luettua: yritetään seuraavalla kerralla uudelleen
                self.plugged[self._plug(r)] = r["id"]
            else:
                log.info("Samanlaisten tikkujen erottelu: viritintä ei saatu luettua portista %s", r["port"])

    def running_ids(self) -> set[str]:
        out = {sid for sid, j in self.jobs.items() if j["stick"].running}
        rx = getattr(self.mon, "aprsrx", None)
        for rid, ln in (rx.links if rx is not None else {}).items():
            if getattr(ln, "stick", None) is not None and ln.stick.running:
                out.add(rid)
        return out

    async def device_of(self, sid: str):
        """Tikun tunnus ohjelmalle juuri nyt (kutsuja pitää lukkoa): RTL-tikulla järjestysnumero, koska rtl-ohjelmat tulkitsisivat
        sarjanumeron 00000001 numeroksi, Airspyllä sarjanumero."""
        rows = await self._scan()
        r = next((x for x in rows if x["id"] == sid and x["open"]), None)
        if r:
            self.at[sid] = self._plug(r) if r.get("port") else None
            return r.get("dev", r["index"])
        if self.scan_error:
            raise RuntimeError(self.scan_error)
        raise RuntimeError(self.missing(sid, rows))

    def missing(self, sid: str, rows: list[dict]) -> str:
        """Miksi tikkua ei löydy listasta: samanlainen laite on kiinni, mutta sitä ei voi avata, tai tikku ei ole kiinni."""
        s = self.stick(sid) or next((f for f in self.found if f["id"] == sid), None) or {}
        x = next((x for x in rows if not x["open"] and family(x) == family(s)), None)
        return self.no_access(x) if x else tr("Tikku ei ole kiinni tietokoneessa")

    @staticmethod
    def no_access(row: dict | None = None) -> str:
        if (row or {}).get("err"):
            return usb_reason(row["err"])
        return tr("Tikun ajuri puuttuu tai on väärä.") if sys.platform == "win32" else tr("Ohjelmalla ei ole oikeutta käyttää tikkua.")

    def note(self, sid: str, st: str, error: str = "", tuner: str = ""):
        old = self.state.get(sid) or {}
        new = {"st": st, "error": error, "tuner": tuner or old.get("tuner") or "", "since": old.get("since") if old.get("st") == st else time.time()}
        if new != old:
            self.state[sid] = new
            self.mon.dirty = True

    async def open(self, s: dict, kind: str) -> tuple[StickProc, int]:
        """Käynnistää tikkuohjelman. Palauttaa prosessin ja putken lukupään, jonka kutsuja antaa purkuohjelmalle ja sulkee."""
        sid = s["id"]
        async with self.lock:
            if sid in self.last:
                await self.last[sid].gone()
            tool, args = rx_cmd(kind, s, await self.device_of(sid))
            r, w = os.pipe()
            sp = self.last[sid] = StickProc(stick_name(s))
            at = self.at.get(sid)

            def opened(t):
                self.know(sid, t)
                if at:
                    self.plugged[at] = sid         # käytössä olevaa tikkua ei avata enää viritintä varten
            sp.on_tuner = opened
            try:
                await sp.start(tool, args, w)
            except BaseException:
                os.close(r)
                raise
            finally:
                os.close(w)
        return sp, r

    # ---------------- APRS ----------------
    def radios(self) -> list[dict]:
        """APRS-tikut radioina (vain vastaanotto). Eivät ole APRS-asetusten radiolistassa: tikun asetukset ovat vain täällä."""
        if self.demo:
            return []                              # demo ei käynnistä ohjelmia
        out = []
        for s in self.sticks():
            if s["id"] in self.busy or s["use"] not in APRS_USES:
                continue
            base = {"id": s["id"], "type": "sdr", "name": stick_name(s), "enabled": True, "tx": False, "host": "127.0.0.1", "port": 0}
            if s["use"] == "aprs":
                out.append({**base, "band": aprs_band(s["hz"]), "sdr": dict(s)})
                continue
            for n, hz in enumerate((self.v2_aprs(s), SAT_HZ)):          # kaksi kanavaa = kaksi radiota: satelliitit ovat APRS-osassa oma kaistansa
                out.append({**base, "id": s["id"] + ("s" if n else ""), "name": f"{base['name']} · {tr('satelliitit') if n else 'APRS'}", "band": aprs_band(hz), "sdr": {**s, "hz": hz, "pkt": n}})
        return out

    def v2_aprs(self, s: dict) -> int:
        """APRS-taajuus koko 2 metrin käytössä: käyttäjän oma, jos se on tällä alueella, muuten maan mukaan."""
        return s["hz"] if v2_ok(s.get("hz") or 0) else next((p["hz"] for p in aprs_presets(self._cc()) if v2_ok(p["hz"])), 144_800_000)

    async def feed(self, s: dict) -> BandFeed:
        """Pakettikanavan syöte. Odottaa, että tikku kuuntelee; sen käynnistää ja pysäyttää step()."""
        sid = s["id"]
        f = self.feeds[(sid, s["pkt"])] = BandFeed(self, sid, s["pkt"])
        for _ in range(75):
            if f.running:
                return f
            await asyncio.sleep(0.2)
        f.stop()
        raise RuntimeError((self.state.get(sid) or {}).get("error") or tr("Tikulta ei tule tietoa"))

    def pcm(self, sid: str, n: int, data: bytes):
        f = self.feeds.get((sid, n))
        if f is not None:
            f.write(data)

    # ---------------- lentokoneet ja viestit ----------------
    def adsb_stick(self) -> dict | None:
        return next((s for s in self.sticks() if s["use"] in AIR_USES), None)

    def _home(self):
        loc = self.mon.cfg["services"]["location"]
        return (loc["lat"], loc["lon"]) if loc.get("lat") is not None else None

    def _cc(self) -> str:
        rx = getattr(self.mon, "aprsrx", None)
        return rx.desk.cc() if rx is not None else ""

    def want(self, s: dict, now: float) -> tuple[str, float]:
        """Mitä tikku kuuntelee juuri nyt ja kuinka kauan vielä (vuorottelussa jakson loppuun)."""
        if s["id"] in self.busy:
            return "", 3600
        if s["use"] in LISTEN:
            return "hf", 3600                      # sama ohjelmaketju; signatuuri erottaa koko 2 metriä
        if s["use"] in SLOT or s["use"] == "ais":
            return s["use"], 3600
        parts = CYCLE.get(s["use"], ())
        t = (now - self.t0) % sum(SLOT[k] for k in parts) if parts else 0
        for k in parts:
            if t < SLOT[k]:
                return k, SLOT[k] - t
            t -= SLOT[k]
        return "", 3600

    def _listen(self, kind: str, s: dict) -> dict:
        """Tikun asetukset, joissa on mukana myös automaattisesti valitut ACARS-kanavat ja kuuntelun kaista."""
        if kind == "hf":
            return self.hf.placed(s)
        return {**s, "acars": list(acars_channels(self._cc(), s.get("acars")))} if kind == "acars" else s

    def _sig(self, kind: str, s: dict) -> tuple:
        if kind == "hf":
            return (kind, *rx_cmd(kind, s := self._listen(kind, s), "")[1], *self.hf.dec_args(s))
        if kind == "ais":
            return (kind, *rx_cmd(kind, s, "")[1])
        if kind == "acars":
            return (kind, *rx_cmd(kind, s := self._listen(kind, s), "")[1], *s["acars"])
        return (kind, s.get("gain"), s.get("ppm"), s.get("bias"), s.get("rate"), self._home() if kind == "adsb" else vdl2_channels(self._cc(), s.get("vdl2")))

    async def _start(self, kind: str, s: dict):
        tool = {"adsb": "dump1090", "vdl2": "dumpvdl2", "acars": "acarsdec", "ais": "AIS-catcher", "hf": "hfdec"}[kind]
        exe = find_tool(tool)
        if not exe:
            raise RuntimeError(tr("{p}-ohjelma puuttuu tästä asennuksesta", p=tool))
        out = self.workdir / kind
        out.mkdir(parents=True, exist_ok=True)
        pidf = self.workdir / f"{tool}.pid"
        await asyncio.to_thread(kill_stale, pidf, str(out) if kind == "adsb" else tool)
        if kind == "adsb":
            for f in ("aircraft.json", "stats.json"):
                (out / f).unlink(missing_ok=True)
        sig = self._sig(kind, s)                   # taajuus voi vaihtua kesken käynnistyksen: silloin seuraava kierros aloittaa alusta
        s = self._listen(kind, s)
        if kind == "hf":
            self.hf.ctl = out / "ctl"
            self.hf.control(s)
        sp, r = await self.open(s, kind)
        wide = family(s) == "airspy"               # 16-bittiset näytteet, RTL-tikulla 8-bittiset
        try:
            if kind == "adsb":
                dec = await spawn(exe, dump_args(out, self._home(), "SC16" if wide else "UC8"), stdin=r)
            elif kind == "ais":
                dec = await spawn(exe, catcher_args(wide), stdin=r, stdout=asyncio.subprocess.PIPE)
            elif kind == "hf":
                dec = await spawn(exe, [*self.hf.dec_args(s), "--ctl", str(self.hf.ctl)], stdin=r, stdout=asyncio.subprocess.PIPE)
            elif kind == "acars":
                dec = await spawn(exe, acarsdec_args(s["acars"], wide), stdin=r, stdout=asyncio.subprocess.PIPE)
            else:
                dec = await spawn(exe, dumpvdl2_args(vdl2_channels(self._cc(), s.get("vdl2")), "S16_LE" if wide else "U8"), stdin=r, stdout=asyncio.subprocess.PIPE)
        except BaseException:
            sp.stop()
            raise
        finally:
            os.close(r)
        try:
            pidf.write_text(str(dec.pid))
        except OSError:
            pass
        self.jobs[s["id"]] = job = {"kind": kind, "sig": sig, "stick": sp, "dec": dec, "dir": out, "t0": time.time()}
        if kind == "vdl2":
            job["task"] = asyncio.get_running_loop().create_task(self._vdl2_read(dec, stick_name(s)))
        elif kind == "acars":
            job["task"] = asyncio.get_running_loop().create_task(self._acars_read(dec, stick_name(s)))
        elif kind == "ais":
            job["task"] = asyncio.get_running_loop().create_task(self._ais_read(dec, stick_name(s)))
        elif kind == "hf":
            job["task"] = asyncio.get_running_loop().create_task(self.hf.read(dec, s))
        else:
            self.air.update(rate=None, total=None, t=None, t0=self.air["t0"] or time.time())
        self.note(s["id"], "wait")

    def _stop(self, sid: str):
        j = self.jobs.pop(sid, None)
        if j:
            j["stick"].stop()
            end_process(j["dec"])

    async def _vdl2_read(self, proc, name: str):
        """dumpvdl2:n JSON-rivit ACARS-osaan. Kaikki kehykset lasketaan: ne kertovat, kuuluuko kanavilta mitään."""
        while True:
            try:
                raw = await proc.stdout.readline()
            except ValueError:                     # ylipitkä rivi
                continue
            if not raw:
                return
            if raw.startswith(b"{"):
                self._heard(raw, name, self.msg, self.chan)

    def _heard(self, raw: bytes, name: str, m: dict, chan: dict):
        """Purkuohjelman JSON-rivi viestilistalle ja laskureihin."""
        feed = getattr(self.mon, "acars", None)
        m["frames"] += 1
        m["last"] = time.time()
        n = feed.count if feed is not None else 0
        if feed is not None:
            feed.feed_bytes(raw, f"sdr:{name}")
            m["n"] += feed.count - n
        self._channel(raw, feed.count - n if feed is not None else 0, chan)
        self.mon.dirty = True

    async def _acars_read(self, proc, name: str, hold: float = 0.4):
        """acarsdecin JSON-rivit. Voimakas lähetys vuotaa viereisille kanaville, ja sama viesti tulee silloin monelta kanavalta lähes
        yhtä aikaa: odotetaan hetki ja otetaan voimakkain, jotta kanava on oikea."""
        wait: dict[tuple, tuple[float, bytes]] = {}

        def flush():
            rows = list(wait.values())
            wait.clear()
            for _, x in rows:
                self._heard(x, name, self.poa, self.achan)
        while True:
            try:
                raw = await proc.stdout.readline()
            except ValueError:                     # ylipitkä rivi
                continue
            if not raw:
                flush()
                return
            try:
                o = json.loads(raw) if raw.startswith(b"{") else None
                level = float(o.get("level") or -99) if isinstance(o, dict) else 0
            except (ValueError, TypeError):
                o = None
            if not isinstance(o, dict):
                continue
            key = tuple(str(o.get(k) or "") for k in ("tail", "label", "msgno", "block_id", "text"))
            if not wait:
                asyncio.get_running_loop().call_later(hold, flush)
            if key not in wait or level > wait[key][0]:
                wait[key] = (level, raw)

    def _channel(self, raw: bytes, msgs: int, chan: dict | None = None):
        """Kanavakohtainen laskuri: mistä kanavista kuuluu ja milloin viimeksi. dumpvdl2 kertoo taajuuden hertseinä, acarsdec megahertseinä."""
        chan = self.chan if chan is None else chan
        x = re.search(rb'"freq":\s*([\d.]+)', raw)
        if x is None:
            return
        f = float(x[1])
        hz = int(f) if f > 1e6 else round(f * 1000) * 1000
        if len(chan) > 60 and hz not in chan:
            return
        c = chan.setdefault(hz, [0, 0, 0.0])
        c[0] += msgs
        c[1] += 1
        c[2] = time.time()

    async def _ais_read(self, proc, name: str):
        """AIS-catcherin NMEA-lauseet laivaosaan samaa tietä kuin Direwolfin vastaanottamat."""
        feed = getattr(self.mon, "ais", None)
        while True:
            try:
                raw = await proc.stdout.readline()
            except ValueError:                     # ylipitkä rivi
                continue
            if not raw:
                return
            if not raw.startswith(b"!AIVD") or feed is None:
                continue
            n = feed.rf["msgs"]
            try:
                feed.feed_nmea(raw.decode("ascii", "replace"), name)
            except Exception:  # noqa: BLE001 – yksi rikkinäinen lause ei saa pysäyttää lukua
                log.exception("AIS-lause")
            if feed.rf["msgs"] > n:
                self.sea.update(n=self.sea["n"] + feed.rf["msgs"] - n, last=time.time())
                self.mon.dirty = True

    def aircraft(self) -> dict:
        """dump1090:n viimeisin aircraft.json lentokonetasolle. Virhe on selkokielinen, jos tikku ei kuuntele."""
        s = self.adsb_stick()
        if s is None:
            raise RuntimeError(tr("Yhtään tikkua ei ole valittu lentokoneiden kuunteluun"))
        a = self.jobs.get(s["id"])
        if a is None or a["kind"] != "adsb":
            err = (self.state.get(s["id"]) or {}).get("error")
            if err:
                raise RuntimeError(err)
            return self._older()                   # ohjelmat vasta käynnistyvät tai on viestien vuoro
        p = a["dir"] / "aircraft.json"
        try:
            t = p.stat().st_mtime
            if time.time() - t > STALE:
                raise RuntimeError(tr("Tikulta ei tule tietoa"))
            d = json.loads(p.read_text("utf-8", errors="replace"))
            old = self._older()["aircraft"] if time.time() - a["t0"] < SLOT["vdl2"] else []     # vasta käynnistynyt purku ei tunne vielä kaikkia
            seen = {x.get("hex") for x in d.get("aircraft") or [] if x.get("lat") is not None}
            if s["use"] != "both" or not old:
                self.snap = (t, d.get("aircraft") or [])
                return d
            rows = [*(d.get("aircraft") or []), *(x for x in old if x.get("hex") not in seen)]
            return {**d, "aircraft": rows}
        except (OSError, ValueError):
            if time.time() - a["t0"] < STALE:
                return self._older()               # ohjelma vasta käynnistyi
            raise RuntimeError(tr("Tikulta ei tule tietoa")) from None

    def _older(self) -> dict:
        """Edellisen jakson koneet iällä korjattuina: ne pysyvät kartalla vuorottelun yli, kunnes vanhenevat."""
        t, rows = self.snap
        dt = time.time() - t
        return {"aircraft": [{**x, "seen": (x.get("seen") or 0) + dt, "seen_pos": (x.get("seen_pos") or x.get("seen") or 0) + dt}
                             for x in rows if x.get("lat") is not None] if dt < 180 else []}

    def _poll(self, s: dict):
        j = self.jobs[s["id"]]
        sp = j["stick"]
        if not sp.running or j["dec"].returncode is not None:
            raise RuntimeError(sp.error or tr("Tikun kuuntelu keskeytyi"))
        if j["kind"] in ("vdl2", "acars", "ais"):
            self.note(s["id"], "ok" if sp.tuner else "wait", tuner=sp.tuner)
            return
        if j["kind"] == "hf":
            if self.hf.lvl is None and time.time() - j["t0"] > STALE:
                raise RuntimeError(tr("Tikulta ei tule tietoa"))
            self.note(s["id"], "ok" if self.hf.lvl is not None else "wait", tuner=sp.tuner)
            return
        try:
            d = self.aircraft()
        except RuntimeError as e:
            raise RuntimeError(sp.error or str(e)) from None
        now, total = time.time(), d.get("messages")
        rows = d.get("aircraft") or []
        if isinstance(total, int):
            o = self.air
            if o["total"] is not None and total >= o["total"] and o["t"] and now > o["t"]:
                rate = (total - o["total"]) / (now - o["t"])
                o["rate"] = round(rate if o["rate"] is None else 0.7 * o["rate"] + 0.3 * rate, 1)
            o.update(total=total, t=now)
        n = (len(rows), sum(1 for x in rows if x.get("lat") is not None))
        if n[0]:
            self.air["heard"] = now
        self._air_stats(j["dir"])
        if n != (self.air["n"], self.air["pos"]):
            self.air.update(n=n[0], pos=n[1])
            self.mon.dirty = True
        self.note(s["id"], "ok" if total is not None else "wait", tuner=sp.tuner)

    def _air_stats(self, d: Path):
        """dump1090:n minuuttitilasto raporttiin: tuleeko näytteitä ja onko ilmassa ehjiä viestejä."""
        try:
            m = (json.loads((d / "stats.json").read_text("utf-8")).get("last1min") or {})
        except (OSError, ValueError):
            return
        lo, secs = m.get("local") or {}, (m.get("end") or 0) - (m.get("start") or 0)
        if lo.get("samples_processed") and secs > 0:
            self.air["stats"] = {"rate": round(lo["samples_processed"] / secs / 1e6, 2), "noise": lo.get("noise"), "signal": lo.get("signal"),
                                 "dropped": lo.get("samples_dropped") or 0, "ok": sum(lo.get("accepted") or [])}

    def quiet(self) -> int:
        """Minuutit, jotka lentokoneita on kuunneltu kuulematta yhtään."""
        t0 = self.air["heard"] or self.air["t0"]
        return int((time.time() - max(t0, self.air["t0"] or 0)) / 60) if t0 and not self.air["n"] else 0

    async def step(self) -> float:
        """Yksi kierros: lentokone- ja viestitikkujen ohjelmat asetusten ja vuoron mukaan. Palauttaa odotusajan."""
        now, wait = time.time(), 3600.0
        if self.adsb_stick() is None:
            self.air.update(t0=None, heard=None, stats=None)
        w = self.hf.wsjtx
        if self.hf_synced != (key := (w["on"], w["dev"], w["port"], self.hf.stick() is not None)):
            self.hf_synced = key
            await self.hf.sync()
        conf = {s["id"]: s for s in self.sticks()}
        for sid in list(self.jobs):
            s = conf.get(sid)
            kind = self.want(s, now)[0] if s else ""
            if self.jobs[sid]["kind"] != kind or self.jobs[sid]["sig"] != self._sig(kind, s):
                self._stop(sid)
        for sid, s in conf.items():
            kind, left = self.want(s, now)
            if not kind:
                continue
            if self.retry_at.get(sid, 0) > now:
                wait = min(wait, self.retry_at[sid] - now)
                continue
            try:
                if sid not in self.jobs:
                    await self._start(kind, s)
                else:
                    self._poll(s)
                logquiet.ok(log, f"SDR {stick_name(s)}")
                self.retry_at.pop(sid, None)
                wait = min(wait, 2, left)
            except (RuntimeError, OSError) as e:
                self._stop(sid)
                self.note(sid, "bad", str(e))
                self.retry_at[sid] = now + RETRY
                wait = min(wait, RETRY)
                logquiet.fail(log, f"SDR {stick_name(s)}", logging.WARNING, "SDR-tikku %s: %s", stick_name(s), e)
        return max(0.1, wait)

    def reconfigure(self):
        for sid in list(self.state):
            if (self.stick(sid) or {}).get("use", "off") == "off":
                self.state.pop(sid)
        self.retry_at.clear()
        self.hf_synced = None
        self.wake.set()

    async def run(self):
        if self.demo:
            await self.scan()
        elif self.sticks() or (have_tools() and not self.scanned):
            await self.scan()                      # kerran käynnistyksessä: uusi tikku näkyy asetuksissa ilman hakua
        try:
            while True:
                self.wake.clear()
                wait = 3600 if self.demo else await self.step()
                # wait eikä wait_for: Python 3.10:n wait_for hukkaa peruutuksen, jos herätys tulee samalla hetkellä
                t = asyncio.ensure_future(self.wake.wait())
                try:
                    await asyncio.wait({t}, timeout=wait)
                finally:
                    t.cancel()
        finally:
            for sid in list(self.jobs):
                self._stop(sid)
            await self.hf.rig.sync(False, 0)
            if self.hf.save_at is not None:
                self.hf.save_at.cancel()
                self.hf._save()

    # ---------------- testi ----------------
    async def test(self, sid: str) -> dict:
        """Lukee tikkua hetken ja koostaa raportin, jonka voi kopioida. Tikun oma kuuntelu keskeytetään testin ajaksi."""
        if sid in self.busy:
            raise ValueError(tr("Testi on jo käynnissä"))
        if self.demo:
            res = {"ok": True, "error": "", "tuner": "Rafael Micro R820T", "lost": 0.0, "text": "Found Rafael Micro R820T tuner\nReading samples in async mode..."}
            self.tests[sid] = {**res, "t": time.time(), "report": self.report(sid, "", res)}
            return self.tests[sid]
        self.busy.add(sid)
        rx = getattr(self.mon, "aprsrx", None)
        try:
            self.wake.set()
            if rx is not None:
                rx.reconfigure()
            for _ in range(40):                    # oma ohjelma vapauttaa tikun
                if sid not in self.running_ids():
                    break
                await asyncio.sleep(0.2)
            if sid in self.last:
                await self.last[sid].gone()
            async with self.lock:
                try:
                    rows, listing = await self._rows()
                except RuntimeError as e:
                    rows, listing = [], str(e)
                r = next((x for x in rows if x["id"] == sid), None)
                if r is None:
                    res = {"ok": False, "error": self.missing(sid, rows), "tuner": "", "lost": 0.0, "text": ""}
                elif family(r) == "airspy":
                    res = (await asyncio.to_thread(run_airspy_test, r["serial"], (self.stick(sid) or {}).get("rate") or "low") if r["open"]
                           else {"ok": False, "error": self.no_access(r), "tuner": "", "lost": 0.0, "text": ""})
                else:
                    res = await asyncio.to_thread(run_test, r["index"])
                    if not r["open"] and not res["ok"]:
                        res["error"] = self.no_access()
        finally:
            self.busy.discard(sid)
            self.wake.set()
            if rx is not None:
                rx.reconfigure()
        self.know(sid, res["tuner"])
        self.tests[sid] = {**res, "t": time.time(), "report": self.report(sid, listing, res)}
        self.mon.dirty = True
        return self.tests[sid]

    def report(self, sid: str, listing: str, res: dict) -> str:
        s = self.stick(sid) or {}
        fam = family(s or next((f for f in self.found if f["id"] == sid), {}))
        tool = find_tool("airspyrx" if fam == "airspy" else "rtl_test")
        body = "\n".join(x for x in res["text"].splitlines() if x.strip() and not x.startswith("lost at least"))
        return re.sub(r"\n{3,}", "\n\n", "\n".join([f"Monitor for Amateur Radio {__version__} · {platform.system()} {platform.release()} {platform.machine()}",
                          f"{'airspyrx' if fam == 'airspy' else 'rtl_test'}: {'bundled' if bundled_dir() and tool.startswith(str(bundled_dir())) else tool or '-'}",
                          f"use {s.get('use') or 'off'}{', ' + str(s.get('hz')) + ' Hz' if s.get('use') in APRS_USES else ''}{', ' + str(s[s['use']]) if s.get('use') in LISTEN and s.get(s['use']) else ''}, gain {s.get('gain') if s.get('gain') is not None else 'auto'}, ppm {s.get('ppm') or 0}{', rate ' + s['rate'] if s.get('rate') else ''}",
                          *self._air_report(s), *self._msg_report(s), *self._load_report(s), "", listing.replace("No matching devices found.", "").strip(), "", body.strip(), "",
                          *([f"samples at {AIS_HZ // 1_000_000} MHz: I {res['levels'][0]}, Q {res['levels'][1]}"] if res.get("levels") else []),
                          f"result: {'OK' if res['ok'] else res['error']} · tuner {res['tuner'] or '-'} · lost {res['lost']} %"])).strip() + "\n"

    def _air_report(self, s: dict) -> list[str]:
        """1090 MHz:n vastaanotto ennen testiä: näytteet, kohina ja viestit viimeisen minuutin ajalta."""
        a = self.air
        if s.get("use") not in AIR_USES or not a["t0"]:
            return []
        x, lvl = a["stats"], lambda v: "-" if v is None else f"{v} dBFS"          # noqa: E731
        return [f"1090 MHz: listened {int((time.time() - a['t0']) / 60)} min, aircraft now {a['n']}, no aircraft for {self.quiet()} min",
                f"last minute: {x['rate']} MS/s, dropped {x['dropped']}, messages {x['ok']}, noise {lvl(x['noise'])}, signal {lvl(x['signal'])}" if x else "last minute: no statistics yet"]

    def _load_report(self, s: dict) -> list[str]:
        x = self.hf.load
        return [f"hfdec: {x['load']} % of one core, {x['lost']} s of samples missing"] if s.get("use") in LISTEN and x else []

    def _msg_report(self, s: dict) -> list[str]:
        """Viestikanavat raporttiin: taajuus, viestit ja kaikki kehykset."""
        return [f"{t}: " + ", ".join(f"{hz / 1e6:.3f} {n}/{f}" for hz, (n, f, _) in sorted(tbl.items())) for uses, t, tbl in ((VDL2_USES, "VDL2", self.chan), (ACARS_USES, "ACARS", self.achan))
                if s.get("use") in uses and tbl]

    # ---------------- tila ----------------
    @staticmethod
    def _limits(tuner: str, s: dict) -> dict:
        """Virittimen vaikutus asetuksiin: gains = vahvistuksen portaat (puuttuu = tavalliset), far = käytöt, joiden taajuudelle
        viritin ei yllä, edge = lentokoneet ovat alueen reunalla."""
        rng, gains = tuner_info(tuner)
        if not rng:
            return {}
        far = [u for u, hz in (("adsb", ADSB_HZ), ("vdl2", VDL2_CENTER)) if out_of_reach(tuner, hz)]
        if far:
            far.append("both")
        if out_of_reach(tuner, ACARS_EU[0]):
            far += ["acars", "msgs"]
        if out_of_reach(tuner, AIS_HZ):
            far.append("ais")
        if s.get("use") == "aprs" and out_of_reach(tuner, s.get("hz") or 144_800_000):
            far.append("aprs")
        if out_of_reach(tuner, 144_800_000):
            far.append("v2")
        v4 = "Blog V4" in str(s.get("product"))    # ajuri kytkee oman HF-muuntimensa itse
        if s.get("use") == "hf" and not v4 and not direct(s) and out_of_reach(tuner, tuned_hz(s)):
            far.append("hf")
        return {**({"gains": list(gains)} if gains is not None else {}), **({"far": far} if far else {}), **({"edge": True} if at_edge(tuner, ADSB_HZ) else {})}

    def snapshot(self) -> dict:
        rx = getattr(self.mon, "aprsrx", None)
        links = rx.links if rx is not None else {}
        conf = {s["id"]: s for s in self.sticks()}
        rows = []
        twin = collections.Counter((f["vendor"], f["product"], f["serial"]) for f in self.found if family(f) == "rtl" and f.get("open"))
        for f in [*self.found, *({**s, "index": None, "open": False} for s in conf.values() if not any(f["id"] == s["id"] for f in self.found))]:
            s = conf.get(f["id"]) or {}
            use = s.get("use") or "off"
            st = dict(self.state.get(f["id"]) or {})
            row = {**{k: f.get(k) for k in ("id", "vendor", "product", "serial", "n")}, "here": f.get("index") is not None, "open": bool(f.get("open")), "family": family(f),
                   "why": self.no_access(f) if f.get("index") is not None and not f.get("open") else "",
                   "name": stick_name({**f, **s}), "use": use, "st": st.get("st") or ("off" if use == "off" else "wait"), "error": st.get("error") or "", "tuner": st.get("tuner") or ""}
            if use == "aprs":
                ln = links.get(f["id"])
                ls = ln.status if ln is not None else {}
                row.update(st="ok" if ls.get("connected") else "bad" if ls.get("error") else "wait", error=ls.get("error") or "", count=ls.get("count") or 0, last=ls.get("last"),
                           tuner=(ln.stick.tuner if ln is not None and ln.stick else "") or row["tuner"], rx_off=not self.mon.cfg["aprsrx"].get("enabled"))
            elif use == "ais":
                sea = getattr(self.mon, "ais", None)
                row.update(msgs=self.sea["n"], last=self.sea["last"], ships=sum(1 for x in sea.rf_ships.values() if x.get("lat") is not None) if sea is not None else 0)
            elif use == "v2":
                ch = [(links[k].status if k in links else {}) for k in (f["id"], f["id"] + "s")]
                row.update(ch=[[hz, c.get("count") or 0, c.get("last"), "" if c.get("connected") else c.get("error") or ""] for hz, c in zip((self.v2_aprs(s), SAT_HZ), ch)],
                           rx_off=not self.mon.cfg["aprsrx"].get("enabled"), count=sum(c.get("count") or 0 for c in ch), last=max((c.get("last") or 0 for c in ch)) or None, load=self.hf.load)
            elif use == "hf":
                row.update(load=self.hf.load, count=self.hf.count, last=self.hf.decodes[-1]["t"] if self.hf.decodes else None)
            elif use != "off":
                job = self.jobs.get(f["id"]) or {}
                row["now"] = job.get("kind") or CYCLE.get(use, (use,))[0]
                if use in AIR_USES:
                    row.update(planes=self.air["pos"], count=self.air["n"], rate=self.air["rate"], quiet=self.quiet())
                if use in MSG_USES:
                    m = [x for uses, x in ((VDL2_USES, self.msg), (ACARS_USES, self.poa)) if use in uses]
                    row.update(msgs=sum(x["n"] for x in m), frames=sum(x["frames"] for x in m), last=max((x["last"] or 0 for x in m)) or None)
                if use in VDL2_USES:
                    row["chan"] = [[hz, *(self.chan.get(hz) or [0, 0, 0])] for hz in vdl2_channels(self._cc(), s.get("vdl2"))]
                if use in ACARS_USES:
                    row["achan"] = [[hz, *(self.achan.get(hz) or [0, 0, 0])] for hz in acars_channels(self._cc(), s.get("acars"))]
            if self.demo and use != "off":
                row.update(st="ok", error="", tuner="Rafael Micro R820T", planes=7, ships=6, rate=183.0, msgs=14, frames=62, count=row.get("count") or 9, last=row.get("last") or time.time() - 20)
                if row.get("chan"):
                    row["chan"] = [[c[0], *d] for c, d in zip(row["chan"], [[0, 3, time.time() - 1500], [0, 0, 0], [2, 9, time.time() - 400], [4, 17, time.time() - 190], [8, 33, time.time() - 20]])]
                if row.get("achan"):
                    row["achan"] = [[c[0], *d] for c, d in zip(row["achan"], [[1, 1, time.time() - 900], [0, 0, 0], [5, 5, time.time() - 70], [3, 3, time.time() - 240], [0, 0, 0]])]
            t = self.tests.get(f["id"])
            if t:
                row["test"] = {k: t[k] for k in ("ok", "error", "tuner", "lost", "t")}
                row["tuner"] = row["tuner"] or t["tuner"]
            row["tuner"] = row["tuner"] or self.tuners.get(f["id"], "")
            if twin[(f.get("vendor"), f.get("product"), f.get("serial"))] > 1:          # muuten samannimisiä ei erota toisistaan
                row["port"] = f.get("port") or ""
                row["alike"] = sum(self.tuners.get(g["id"], "") == row["tuner"] for g in self.found if (g["vendor"], g["product"], g["serial"]) == (f["vendor"], f["product"], f["serial"])) > 1
                if row["tuner"] and not {**f, **s}.get("name"):
                    row["name"] += f" ({row['tuner'].split()[-1]})"
            row.update(self._limits(row["tuner"], s))
            row["busy"] = f["id"] in self.busy
            rows.append(row)
        return {"tools": bool(self.demo or have_tools()), "os": "win" if sys.platform == "win32" else "mac" if sys.platform == "darwin" else "linux",
                "scanned": self.scanned, "error": self.scan_error, "sticks": rows, "aprs": aprs_presets(self._cc()),
                "vdl2": list(vdl2_channels(self._cc())), "acars": list(acars_channels(self._cc())), "hf": self.hf.snapshot()}
