"""0.55.0: Airspy R2 ja Mini SDR-tikkuluettelossa – tunnistus, komentorivit, testi ja virheet. Koko ketju: tools/sdrtest/app_chain.py."""
import asyncio
import json
import sys

import pytest
from bmmonitor import hfrx, sdr
from test_054b1 import TWO, _finnish, mon, stick, tools, until  # noqa: F401  (kiinnikkeet)

SN = "35AC63DC2D8C7A4F"


def spy(sn=SN, **kw):
    v = {"vendor": sdr.AIRSPY, "product": sdr.AIRSPY_MODEL, "serial": sn, "n": 0}
    return {"id": sdr.stick_id(v["vendor"], v["product"], sn, 0), **v, **kw}


# ---------------------------------------------------------------- tunnistus
def test_list():
    a, b = sdr.parse_airspy(json.dumps([{"serial": SN, "err": 0}, {"serial": "0", "err": -3}]))
    assert (a["id"], a["dev"], a["open"], sdr.stick_name(a)) == (spy()["id"], SN, True, "Airspy R2 / Mini")
    assert not b["open"] and b["serial"] == "" and b["err"] == -3 and a["index"] != b["index"]
    assert sdr.parse_airspy("") == [] and sdr.parse_airspy("roskaa") == []


def test_both_families_in_one_list(monkeypatch):
    monkeypatch.setattr(sdr, "find_tool", lambda n: "/x/" + n)
    out = {"/x/rtl_test": ("", TWO), "/x/airspyrx": (json.dumps([{"serial": SN, "err": 0}]), "")}
    monkeypatch.setattr(sdr, "_output", lambda exe, a, t: out[exe])
    rows, text = sdr.run_list()
    assert [sdr.family(r) for r in rows] == ["rtl", "rtl", "airspy"] and "Realtek" in text and SN in text
    # pelkkä Airspy: raportissa ei lue, että laitteita ei löytynyt
    out["/x/rtl_test"] = ("", "No supported devices found.\n")
    rows, text = sdr.run_list()
    assert len(rows) == 1 and "No supported" not in text and SN in text
    # toinen ohjelma puuttuu: toinen laiteperhe toimii silti
    monkeypatch.setattr(sdr, "find_tool", lambda n: "/x/" + n if n == "airspyrx" else "")
    assert len(sdr.run_list()[0]) == 1
    monkeypatch.setattr(sdr, "find_tool", lambda n: "")
    with pytest.raises(RuntimeError):
        sdr.run_list()


@pytest.mark.parametrize("code,word", [("nodev", "löydy"), ("access", "oikeutta"), ("busy", "Toinen ohjelma"), ("driver", "ajuri"), ("lost", "irtosi"), ("rate", "ei vastannut")])
def test_errors(monkeypatch, code, word):
    monkeypatch.setattr(sdr.sys, "platform", "linux")
    assert word in sdr.explain(f"airspyrx error: {code} (AIRSPY_ERROR_X)")


def test_busy_on_windows(monkeypatch):
    monkeypatch.setattr(sdr.sys, "platform", "win32")
    assert "Toinen ohjelma" in sdr.usb_reason(-3) and "ajuri" in sdr.usb_reason(-12)


def test_normal_lines_are_not_errors():
    for x in ("Found Rafael Micro R820T2 tuner", "Airspy R2, serial 35AC63DC2D8C7A4F, firmware AirSpy NOS v1.0.0-rc10", "sample rates 10000000 2500000",
              "status: 2500000 S/s, gain 14, level -38.0 dBFS, clipped 0.000 %, dropped 0 of 7536640"):
        assert sdr.explain(x) == ""
    assert sdr.TUNER_RE.match("Found Rafael Micro R820T2 tuner")[1] == "Rafael Micro R820T2"


# ---------------------------------------------------------------- asetukset ja komentorivit
def test_settings():
    c = sdr.normalize_sdr({"sticks": [spy(use="aprs", gain="14", rate="high"), stick(use="adsb", gain="29,7", rate="high")]})["sticks"]
    assert c[0]["gain"] == 14 and c[0]["rate"] == "high" and c[1]["gain"] == 29.7 and "rate" not in c[1]
    d = sdr.normalize_sdr({"sticks": [{"id": c[0]["id"], "use": "adsb"}]}, {"sticks": c})["sticks"][0]
    assert d["rate"] == "high" and d["gain"] == 14
    assert sdr.normalize_sdr({"sticks": [spy(rate="x")]})["sticks"][0]["rate"] == "low"
    with pytest.raises(ValueError):
        sdr.normalize_sdr({"sticks": [spy(gain=22)]})


def test_commands():
    s = sdr.normalize_sdr({"sticks": [spy(use="aprs", hz=432_500_000, ppm=1)]})["sticks"][0]
    for kind, out, hz in (("aprs", "fm", "432500000"), ("adsb", "adsb", "1090000000"), ("vdl2", "vdl2", "136850000")):
        tool, a = sdr.rx_cmd(kind, s, SN)
        assert tool == "airspyrx" and a[:8] == ["-d", SN, "-f", hz, "-o", out, "-r", "low"] and "-g" not in a and "-b" not in a
    _, a = sdr.rx_cmd("adsb", {**s, "gain": 0, "bias": True}, SN)
    assert a[-3:] == ["-g", "0", "-b"]                    # syöttöjännite vain käyttäjän valinnasta
    assert sdr.rx_cmd("adsb", stick(use="adsb"), 1)[0] == "rtl_sdr" and sdr.rx_cmd("aprs", stick(hz=1, use="aprs"), 0)[0] == "rtl_fm"
    assert sdr.dump_args(sdr.Path("/x"), None, "SC16")[3] == "SC16" and sdr.dumpvdl2_args([1], "S16_LE")[3] == "S16_LE"
    assert sdr.dump_args(sdr.Path("/x"), None)[3] == "UC8" and sdr.dumpvdl2_args([1])[3] == "U8"


def test_shortwave_goes_through_the_spyverter():
    n = lambda **h: sdr.normalize_sdr({"sticks": [spy(use="hf", hf=h)]})["sticks"][0]      # noqa: E731
    f = lambda **h: sdr.rx_cmd("hf", n(**h), SN)[1][3]      # noqa: E731
    assert f(hz=14_074_000) == "134175000" and f(hz=50_313_000) == "50500000" and f(hz=14_074_000, up=125) == "139175000"          # kaistan keskikohta
    assert f(hz=14_030_000, m="CW") == "134175000" and hfrx.direct(n(hz=7_000_000, ds="q")) == ""
    # RTL-tikun lyhytaallot ennallaan
    r = sdr.normalize_sdr({"sticks": [stick(use="hf", hf={"hz": 14_074_000})]})["sticks"][0]
    assert hfrx.tuned_hz(r) == 14_074_000 and hfrx.direct(r) == "q"


# ---------------------------------------------------------------- testi
def line(rate, got, lost):
    return f"test {rate} S/s: received {got:.1f} % in 3.5 s, dropped {lost:.3f} %, gain 14, level -38.0 dBFS, clipped 0.000 %\n"


def test_report_of_both_rates(monkeypatch):
    head, text = "Found Rafael Micro R820T2 tuner\nAirspy R2, serial X\n", {}
    monkeypatch.setattr(sdr, "find_tool", lambda n: "/x/" + n)
    monkeypatch.setattr(sdr, "_output", lambda exe, a, t: ("", head + text["t"]))
    text["t"] = line(2_500_000, 99.6, 0) + line(10_000_000, 81, 19)
    low, high = sdr.run_airspy_test(SN, "low"), sdr.run_airspy_test(SN, "high")
    assert low["ok"] and low["tuner"] == "Rafael Micro R820T2" and low["lost"] == 0      # hidas USB haittaa vain suurinta nopeutta
    assert not high["ok"] and high["lost"] == 19 and "näytenopeutta" in high["error"]
    text["t"] = "airspyrx error: lost (-)\n"
    assert "irtosi" in sdr.run_airspy_test(SN)["error"]
    text["t"] = ""
    assert not sdr.run_airspy_test(SN)["ok"]


# ---------------------------------------------------------------- ohjelma
SPY_TOOL = """#!{py}
import json, os, sys, time
a = sys.argv[1:]
d = os.path.dirname(os.path.abspath(__file__))
mode = open(d + "/mode").read().strip()
if "--list" in a:
    print(json.dumps([] if mode == "gone" else [{{"serial": "0" if mode == "noaccess" else "{sn}", "err": -3 if mode == "noaccess" else 0}}])); sys.exit(0)
e = lambda x: (sys.stderr.write(x + "\\n"), sys.stderr.flush())
e("Found Rafael Micro R820T2 tuner")
open(d + "/runs", "a").write("airspyrx " + " ".join(a) + "\\n")
while True:
    sys.stdout.buffer.write(b"\\x00" * 4096); sys.stdout.buffer.flush(); time.sleep(0.05)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="simuloidut ohjelmat ovat Python-skriptejä")
def test_hub_with_airspy(mon, tools):      # noqa: F811
    (tools / "airspyrx").write_text(SPY_TOOL.format(py=sys.executable, sn=SN))
    (tools / "airspyrx").chmod(0o755)
    sid = spy()["id"]
    row = lambda: next(r for r in mon.sdr.snapshot()["sticks"] if r["id"] == sid)      # noqa: E731

    async def go():
        await mon.sdr.scan()
        assert row()["family"] == "airspy" and row()["open"] and row()["why"] == "" and len(mon.sdr.found) == 2
        mon.update_config({"sdr": {"sticks": [spy(use="adsb")]}})
        t = asyncio.create_task(mon.sdr.run())
        assert await until(lambda: sid in mon.sdr.jobs)
        assert await until(lambda: (tools / "runs").exists() and f"airspyrx -d {SN} -f 1090000000 -o adsb -r low" in (tools / "runs").read_text())
        # nopeuden vaihto käynnistää ohjelman uudelleen
        mon.update_config({"sdr": {"sticks": [{"id": sid, "rate": "high"}]}})
        assert await until(lambda: "-r high" in (tools / "runs").read_text())
        mon.update_config({"sdr": {"sticks": []}})
        assert await until(lambda: not mon.sdr.jobs)
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
        (tools / "mode").write_text("noaccess")
        mon.update_config({"sdr": {"sticks": [spy(use="adsb")]}})
        await mon.sdr.scan()
        x = next(r for r in mon.sdr.snapshot()["sticks"] if r["family"] == "airspy" and r["here"])
        assert not x["open"] and "oikeutta" in x["why"]
        assert "oikeutta" in mon.sdr.missing(sid, mon.sdr.found)
        (tools / "mode").write_text("gone")
        await mon.sdr.scan()
        assert "ei ole kiinni" in mon.sdr.missing(sid, mon.sdr.found)
    asyncio.run(go())
