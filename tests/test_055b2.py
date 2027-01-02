"""0.55.0b2: muut RTL-virittimet (FC0013, FC0012, E4000), tikku HF- ja Valvonta-välilehdillä ja radion bandien valinta."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from bmmonitor import sdr
from bmmonitor.radios import normalize_radios
from bmmonitor.rigdesk import RigDesk
from test_054b1 import _finnish, mon, stick, tools, until  # noqa: F401  (kiinnikkeet)

FC13, FC12, E4K, R820, R828 = "Fitipower FC0013", "Fitipower FC0012", "Elonics E4000", "Rafael Micro R820T", "Rafael Micro R828D"
STATIC = Path(sdr.__file__).parent / "static"


def limits(tuner, use="off", **kw):
    return sdr.SdrHub._limits(tuner, {"use": use, "hz": 144_800_000, "product": "RTL2838UHIDIR", **kw})


# ---------------------------------------------------------------- virittimet
def test_tuner_reach():
    assert not sdr.out_of_reach(FC13, sdr.ADSB_HZ) and sdr.at_edge(FC13, sdr.ADSB_HZ)
    assert not sdr.at_edge(R820, sdr.ADSB_HZ) and not sdr.at_edge(FC13, 144_800_000)
    assert sdr.out_of_reach(FC12, sdr.ADSB_HZ) and not sdr.out_of_reach(FC12, 144_800_000)
    assert sdr.out_of_reach(E4K, 28_074_000) and sdr.out_of_reach("FCI 2580", 144_800_000)
    assert not sdr.out_of_reach("", 1) and not sdr.out_of_reach("Uusi viritin", 1)          # tuntematon: ei väitetä mitään


def test_limits_for_the_interface():
    x = limits(FC13, "adsb")
    assert x["edge"] and "far" not in x and x["gains"][0] == 19.7 and x["gains"][-1] == -9.9
    assert limits(FC12)["far"] == ["adsb", "both"] and limits("FCI 2580")["gains"] == []
    assert limits(E4K, "hf", hf={"hz": 28_074_000, "m": "FT8", "ds": "auto", "up": 0})["far"] == ["hf"]
    assert limits(R820, "hf", hf={"hz": 7_074_000, "m": "FT8", "ds": "auto", "up": 0}) == {}         # suora näytteenotto ohittaa virittimen
    assert limits(R828, "hf", product="Blog V4", hf={"hz": 7_074_000, "m": "FT8", "ds": "auto", "up": 0}) == {}     # V4:n oma muunnin
    assert limits(R820, "aprs") == {} and limits("") == {}


def test_every_known_tuner_is_recognised_from_the_driver_line():
    for t in (FC13, FC12, E4K, R820, R828, "FCI 2580"):
        assert sdr.tuner_info(sdr.TUNER_RE.match(f"Found {t} tuner")[1])[0], t


def test_negative_gain():
    s = sdr.normalize_sdr({"sticks": [{**stick(use="adsb"), "gain": -9.9}]})["sticks"][0]
    assert s["gain"] == -9.9
    for f in (sdr.adsb_args, sdr.vdl2_args, sdr.fm_args):
        a = f(s, 0)
        assert a[a.index("-g") + 1] == "-9.9"
    a = sdr.adsb_args({**s, "gain": 0.0}, 0)
    assert a[a.index("-g") + 1] == "0.1"                          # rtl_sdr: nolla olisi automaattinen
    with pytest.raises(ValueError):
        sdr.normalize_sdr({"sticks": [{**stick(), "gain": -11}]})


def test_tuner_is_remembered(mon, tmp_path):      # noqa: F811
    s = stick(use="off")
    mon.sdr.know(s["id"], FC12)
    assert json.loads((mon.sdr.workdir / "tuners.json").read_text()) == {s["id"]: FC12}
    again = sdr.SdrHub(mon, mon.sdr.workdir)
    again.found = [{**s, "index": 0, "open": True}]
    row = again.snapshot()["sticks"][0]
    assert row["tuner"] == FC12 and row["far"] == ["adsb", "both"]
    (mon.sdr.workdir / "tuners.json").write_text("roskaa")
    assert sdr.SdrHub(mon, mon.sdr.workdir).tuners == {}


# ---------------------------------------------------------------- radion bandit
RIG = {"id": "ftm", "type": "rig", "name": "FTM-100DR", "enabled": True, "band": "vhf", "rig": {"kind": "rigctld", "addr": "localhost:4599"}}


def test_bands_setting():
    r = normalize_radios([{**RIG, "bands": ["70cm", "2m"]}])[0]
    assert r["bands"] == ["2m", "70cm"]
    assert normalize_radios([RIG], [r])[0]["bands"] == ["2m", "70cm"]                    # vanha käyttöliittymä ei hävitä valintaa
    assert "bands" not in normalize_radios([{**RIG, "bands": []}], [r])[0]               # tyhjä = automaattinen
    with pytest.raises(ValueError):
        normalize_radios([{**RIG, "bands": ["11m"]}])


def test_own_bands_win_over_the_radios_own_report():
    rx = SimpleNamespace(cfg={"radios": [RIG]}, rig_state={}, links={}, mon=None)
    d = RigDesk(rx)
    d.caps["ftm"] = {"ranges": [[30_000, 60_000_000], [144_000_000, 148_000_000], [430_000_000, 450_000_000]]}       # silta esittäytyy TS-2000:na
    assert "20m" in d.bands(RIG)
    assert d.bands({**RIG, "bands": ["2m", "70cm"]}) == ["2m", "70cm"]
    assert d.bands({**RIG, "bands": ["hf", "6m"]})[0] == "160m" and d.bands({**RIG, "bands": ["hf"]})[-1] == "10m"


# ---------------------------------------------------------------- käyttöliittymä
def test_dongle_row_is_on_both_tabs():
    html = (STATIC / "index.html").read_text("utf-8")
    at = {m[1]: m[0] for m in re.finditer(r'data-sdrat="([^"]+)"', html)}
    assert set(at) == {"hf,v2", "adsb,both", "vdl2,both,acars,msgs", "ais"}
    for use in ",".join(at).split(","):
        assert use in sdr.USES
