"""0.55.0b3: laivat (AIS) SDR-tikulla: rtl_sdr tai airspyrx → AIS-catcher → oman vastaanottimen laivat."""
import asyncio
import importlib.util
import sys
from pathlib import Path

import pytest
from bmmonitor import sdr
from bmmonitor.aisdec import decode_bits
from test_054b1 import _finnish, mon, posix, stick, tools, until  # noqa: F401  (kiinnikkeet)

ROOT = Path(__file__).parent.parent                  # lähdekoodi: CI:ssä ohjelma on asennettu muualle
STATIC = Path(sdr.__file__).parent / "static"
AIR = {"id": sdr.stick_id(sdr.AIRSPY, sdr.AIRSPY_MODEL, "35AC63DC2D8C7A4F"), "vendor": sdr.AIRSPY, "product": sdr.AIRSPY_MODEL, "serial": "35AC63DC2D8C7A4F", "n": 0}


# ---------------------------------------------------------------- asetukset ja komentorivit
def test_one_stick_for_ships():
    c = sdr.normalize_sdr({"sticks": [stick(use="ais"), stick(1, use="adsb")]})
    assert [s["use"] for s in c["sticks"]] == ["ais", "adsb"]
    with pytest.raises(ValueError, match="Laivoja"):
        sdr.normalize_sdr({"sticks": [stick(use="ais"), stick(1, use="ais")]})


def test_command_lines():
    s = sdr.normalize_sdr({"sticks": [stick(use="ais")]})["sticks"][0]
    tool, a = sdr.rx_cmd("ais", s, 2)
    assert tool == "rtl_sdr" and a[a.index("-f") + 1] == "162000000" and a[a.index("-s") + 1] == "1536000" and "-g" not in a and a[-1] == "-"
    a = sdr.rx_cmd("ais", {**s, "gain": 0.0}, 0)[1]
    assert a[a.index("-g") + 1] == "0.1"                                  # rtl_sdr: nolla olisi automaattinen
    tool, a = sdr.rx_cmd("ais", sdr.normalize_sdr({"sticks": [{**AIR, "use": "ais"}]})["sticks"][0], AIR["serial"])
    assert tool == "airspyrx" and a[a.index("-o") + 1] == "ais" and a[a.index("-f") + 1] == "162000000"
    assert sdr.catcher_args() == ["-r", "CU8", ".", "-s", "1536000", "-n"]
    assert sdr.catcher_args(True) == ["-r", "CS16", ".", "-s", "288000", "-n"]
    for x in ("-X", "-u", "-P", "-H", "-Q", "-N", "-S"):                    # mitään ei lähetetä verkkoon eikä portteja avata
        assert x not in sdr.catcher_args()


def test_tuner_limits():
    f = lambda t: sdr.SdrHub._limits(t, {"use": "ais"}).get("far") or []      # noqa: E731
    assert "ais" not in f("Fitipower FC0013") and "ais" not in f("Fitipower FC0012") and "ais" not in f("FCI 2580") and "ais" not in f("Rafael Micro R820T")
    assert sdr.SdrHub._limits("Fitipower FC0012", {})["far"] == ["adsb", "both"]


def test_ship_layer_follows_the_stick(mon):      # noqa: F811
    a = mon.cfg["ais"]
    assert not a["enabled"] and a["source"] == "digitraffic"
    mon.update_config({"sdr": {"sticks": [stick(use="ais")]}})
    assert a is mon.cfg["ais"] and a["enabled"] and a["source"] == "none"      # verkkohakua ei käynnistetä käyttäjän huomaamatta
    mon.update_config({"sdr": {"sticks": [stick(use="off")]}})
    assert not a["enabled"] and a["source"] == "digitraffic"


def test_users_network_source_stays(mon):      # noqa: F811
    a = mon.cfg["ais"]
    a.update(enabled=True, source="digitraffic")
    mon.update_config({"sdr": {"sticks": [stick(use="ais")]}})
    assert a["enabled"] and a["source"] == "digitraffic"
    mon.update_config({"sdr": {"sticks": [stick(use="off")]}})
    assert a["enabled"] and a["source"] == "digitraffic"


# ---------------------------------------------------------------- vastaanotto
CATCHER = """#!{py}
import sys
print("!AIVDM,1,1,,B,13KMVtPP2pQivs0RJ1d7nVBt0000,0*38", flush=True)
print("roskaa", flush=True)
print("!AIVDM,1,1,,B,13KMVtPP2pQivs0RJ1d7nVBt0000,0*00", flush=True)
print("!AIVDM,2,1,1,B,53KMVtP29EC`tU@E=@0HTph4p@T61@E=@000000t?0o:>4000@B1C4jC,0*33", flush=True)
print("!AIVDM,2,2,1,B,Rj@000000000000,2*6E", flush=True)
while sys.stdin.buffer.read(4096): pass
"""


@posix
def test_ships_from_the_stick(mon, tools):      # noqa: F811
    (tools / "AIS-catcher").write_text(CATCHER.format(py=sys.executable))
    (tools / "AIS-catcher").chmod(0o755)

    async def go():
        h, sid = mon.sdr, stick()["id"]
        task = asyncio.create_task(h.run())
        mon.update_config({"sdr": {"sticks": [stick(use="ais", name="Parveke")]}})
        assert await until(lambda: h.sea["n"] == 2), (h.sea, h.state)            # väärä tarkistussumma ja muu teksti ohitetaan
        s = mon.ais.ship_list()[0]
        assert (s["mmsi"], s["name"], s["lat"], s["lon"], s["rf"]) == (230123250, "FINLANDIA TEST", 60.13, 24.9, True)
        assert await until(lambda: h.snapshot()["sticks"][0]["st"] == "ok")
        r = h.snapshot()["sticks"][0]
        assert r["msgs"] == 2 and r["ships"] == 1 and r["last"]
        assert mon.ais.snapshot()["rf"]["radio"] == "Parveke"
        assert "162000000" in (tools / "runs").read_text()
        (tools / "mode").write_text("pull")
        assert await until(lambda: h.snapshot()["sticks"][0]["st"] == "bad"), h.state
        assert "irtosi" in h.snapshot()["sticks"][0]["error"]
        (tools / "mode").write_text("ok")
        n = h.sea["n"]
        assert await until(lambda: h.sea["n"] > n)
        dec = h.jobs[sid]["dec"]
        mon.update_config({"sdr": {"sticks": [stick(use="off")]}})
        assert await until(lambda: dec.returncode is not None and not h.jobs)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(go())


def test_simulated_ships_are_valid_messages():
    """Alustatestien laivasignaali (tools/sdrtest/make_signals.py) sisältää viestit, jotka oma purku ymmärtää."""
    spec = importlib.util.spec_from_file_location("make_signals", ROOT / "tools" / "sdrtest" / "make_signals.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    got = [decode_bits("".join(map(str, b))) for b in m.ais_messages()]
    assert [x["type"] for x in got] == [1, 5, 1, 5, 18, 24]
    assert got[0]["lat"] == 60.13 and got[1]["name"] == "FINLANDIA TEST" and got[5]["name"] == "MERI TEST"


# ---------------------------------------------------------------- käyttöliittymä ja paketit
def test_interface_knows_every_use():
    js = (STATIC / "js" / "21-sdr.js").read_text("utf-8")
    for name in ("SDR_USE", "SDR_CHIP"):
        row = next(x for x in js.splitlines() if x.startswith(f"const {name} "))
        for u in sdr.USES:
            assert f"{u}:" in row or u == "off", (name, u)
    assert 'data-sdrat="ais"' in (STATIC / "index.html").read_text("utf-8")


def test_decoder_is_built_and_checked_on_every_platform():
    b = (ROOT / "tools" / "build_sdr.sh").read_text("utf-8")
    assert "AIS_REF=a3cb3bf8" in b and "LICENSE-AIS-catcher.txt" in b
    r = (ROOT / ".github" / "workflows" / "release.yml").read_text("utf-8")
    assert r.count("tools/check_sdr.py build/sdr") == 3 and "tools/check_sdr.py build/sdr" in (ROOT / ".github" / "workflows" / "sdr.yml").read_text("utf-8")
    c = (ROOT / "tools" / "check_sdr.py").read_text("utf-8")
    for n in ("rtl_test", "rtl_fm", "rtl_sdr", "airspyrx", "dump1090", "dumpvdl2", "hfdec", "AIS-catcher"):
        assert f'("{n}", ' in c
