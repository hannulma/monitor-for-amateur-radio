"""0.57.0b1: FM-kuuntelu ja vesiputous SDR-tikulla: kaista, ohjaustiedosto, vesiputouksen rivit ja maakohtaiset taajuudet."""
import asyncio
import json
import shutil
import struct
import subprocess
from pathlib import Path

import pytest
from bmmonitor import hfrx, sdr
from test_054b1 import _finnish, mon, stick  # noqa: F401  (kiinnikkeet)
from test_054b3 import frame, hf_stick, run_frames


def put(mon, **hf):      # noqa: F811
    mon.update_config({"sdr": {"sticks": [hf_stick(**hf)]}})
    return mon.sdr.hf


# ---------------------------------------------------------------- kaista
def test_window_shows_the_band():
    w = hfrx.window
    assert (w(14_074_000), w(7_100_000), w(3_700_000), w(28_500_000), w(145_500_000), w(144_300_000), w(433_500_000), w(434_700_000)) == (
        14_175_000, 7_150_000, 3_750_000, 28_500_000, 145_500_000, 144_500_000, 433_500_000, 434_500_000)
    for hz in (100_000, 474_200, 1_840_000, 5_357_000, 10_136_000, 50_313_000, 145_249_000, 145_251_000, 446_006_250, 1_297_500_000):
        assert abs(hz - w(hz)) <= hfrx.SPAN + 20_000 and w(hz) >= hfrx.IQ_RATE // 2, hz          # kaikki taajuudet mahtuvat omaan kaistaansa


def test_tuning_inside_the_window_does_not_restart_the_stick(mon, tmp_path):      # noqa: F811
    rx = put(mon, hz=145_500_000, m="FM")
    rx.ctl = tmp_path / "ctl"
    h = mon.sdr
    line = lambda: rx.ctl.read_text().split()      # noqa: E731
    sig = h._sig("hf", rx.stick())
    rx.control()
    first = line()
    assert first[:1] + first[2:8] == ["HR1", "145500000", "0", "fm", "-", "3", "-"] and first[1] == first[8] and rx.ctl.stat().st_size == 120

    async def go():
        await rx.tune(145_600_000)
        assert h._sig("hf", rx.stick()) == sig and line()[2:5] == ["145600000", "100000", "fm"]
        await rx.tune(144_300_000, "USB")                      # ei mahdu samaan kaistaan: tikku viritetään uudelleen
        assert h._sig("hf", rx.stick()) != sig and rx.c == 144_500_000 and line()[2:5] == ["144300000", "-200000", "usb"]
        s2 = h._sig("hf", rx.stick())
        await rx.tune(m="CW", sq=0)
        assert h._sig("hf", rx.stick()) == s2 and line()[2:7] == ["144300000", "-200700", "cw", "-", "0"]
        await rx.tune(m="FT4")
        assert line()[4:6] == ["digi", "ft4"] and rx.ctl.stat().st_size == 120 and int(line()[1]) == int(line()[8]) > int(first[1])
        assert rx.save_at is not None                          # levylle kerran, ei joka askeleella
        rx.save_at.cancel()
        rx._save()
    asyncio.run(go())
    assert json.loads(mon.cfg_path.read_text("utf-8"))["sdr"]["sticks"][0]["hf"] == {"hz": 144_300_000, "m": "FT4", "ds": "auto", "up": 0.0, "sq": 0}


def test_two_metres_use_the_tuner():
    n = lambda **k: sdr.normalize_sdr({"sticks": [hf_stick(**k)]})["sticks"][0]      # noqa: E731
    for k in ({"ds": "q"}, {"ds": "i"}, {"up": 125}):              # lyhytaaltojen valinnat eivät koske 2 metriä
        s = n(hz=145_500_000, m="FM", **k)
        assert hfrx.direct(s) == "" and hfrx.center_hz(s) == 145_500_000 and not {"-D", "-I"} & set(hfrx.iq_args(s, 0))
    a = hfrx.iq_args({**n(hz=433_500_000, m="FM"), "gain": 0, "bias": True}, 0)
    assert a[a.index("-g") + 1] == "0.1" and a[-2:] == ["-T", "-"] and sdr.rx_cmd("hf", n(hz=433_500_000), 0)[0] == "rtl_sdr"


# ---------------------------------------------------------------- kehykset
def test_waterfall_rows_go_only_to_those_who_ask(mon, tmp_path):      # noqa: F811
    rx = put(mon, hz=145_600_000, m="FM")
    rx.ctl = tmp_path / "ctl"
    w, n, a = hfrx.Listener(False, "W"), hfrx.Listener(False, "N"), hfrx.Listener(True, "x")
    rx.listeners |= {w, n, a}
    rx.control()
    assert rx.ctl.read_text().split()[7] == "WN" and a.spec == ""
    s = rx.placed(rx.stick())
    run_frames(rx, s, frame("W", struct.pack("<if", 0, 292.96875) + bytes(range(8))) + frame("N", struct.pack("<if", 100_000, 11.71875) + b"\5\6") + frame("A", b"\1\2") + frame("J", {"lvl": -30, "sq": 0}))
    q = lambda x: [x.q.get_nowait() for _ in range(x.q.qsize())]      # noqa: E731
    gw, gn, ga = q(w), q(n), q(a)
    assert struct.unpack("<cxHfd", gw[0][:16]) == (b"W", 8, 292.96875, 145_500_000.0) and gw[0][16:] == bytes(range(8))
    assert struct.unpack("<cxHfd", gn[0][:16]) == (b"N", 2, 11.71875, 145_600_000.0)
    assert ga == [b"A\0\1\2", {"lvl": -30, "sq": 0}] and gw[1:] == gn[1:] == [{"lvl": -30, "sq": 0}] and rx.open is None          # ketju pysähtyi
    rx.listeners.clear()
    rx.control()
    assert rx.ctl.read_text().split()[7] == "-"                  # kukaan ei katso: rivejä ei lasketa


def test_decodes_use_the_frequency_of_their_own_slot(mon):      # noqa: F811
    rx = put(mon, hz=14_074_000)
    rx.event({"t": 1, "m": "FT8", "f": 7_074_000, "dec": [{"snr": 3, "dt": 0, "hz": 700, "msg": "CQ SM0ABC JO89"}]}, {"hz": 14_074_000})
    assert rx.decodes[0]["hz"] == 7_074_000


# ---------------------------------------------------------------- taajuudet maan mukaan
@pytest.mark.parametrize("cc,fm2,ph2,step,aprs", [("FI", 145_500_000, 144_300_000, [25_000, 12_500], 144_800_000), ("US", 146_520_000, 144_200_000, [20_000, 5_000], 144_390_000),
                                                 ("", 145_500_000, 144_300_000, [25_000, 12_500], 144_800_000)])
def test_presets_by_country(mon, monkeypatch, cc, fm2, ph2, step, aprs):      # noqa: F811
    monkeypatch.setattr(mon.sdr, "_cc", lambda: cc)
    v = put(mon, hz=145_500_000, m="FM").snapshot()["vhf"]
    assert (v["fm"]["2m"], v["ph"]["2m"], v["step"]) == (fm2, ph2, step)
    q = {x["n"]: x["hz"] for x in v["quick"]}
    assert q["ISS"] == 145_800_000 and q["ISS APRS"] == 145_825_000 and aprs in q.values()


# ---------------------------------------------------------------- lentotietoviesti ja toistot
JSD = Path(hfrx.__file__).parent / "static" / "js"
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")


def node(code: str):
    r = subprocess.run(["node", "-"], input=code, capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_route_message_and_repeats():
    js, va = ((JSD / x).read_text("utf-8") for x in ("23-tulkki.js", "02-valvonta.js"))
    msg = "/AY0999/ALL01/050127/EFHK/VTBS/VTBU/9XYZ\r\n%s/"
    rows = [{"hex": "461F99", "label": "16", "t": t, "text": msg % at} for t, at in ((1100, "2243"), (1090, "2243"), (1070, "2242"), (300, "2230"))]
    rows += [{"hex": "461F99", "label": "10", "t": 90, "text": "A"}, {"hex": "461F98", "label": "10", "t": 80, "text": "A"}, {"hex": "461F99", "label": "10", "t": 70, "text": "A"}, {"hex": "1", "t": 60, "text": "B", "part": 1}, {"hex": "1", "t": 50, "text": "B", "part": 1}]
    x = node("const T=(s,p)=>s.replace('{n}',(p||{}).n),LOC=()=>'fi',tkClock=v=>'t'+v,tkPlace=c=>'<'+c+'>',tkCity=c=>({EFHK:'Helsinki',VTBS:'Bangkok'})[c]||c;" + js[js.index("const TK_ROUTE"):js.index("// ATR 42/72:n raportti")]
             + va[va.index("const acSame"):va.index("function renderAcars")] + f"\nconst R={json.dumps(rows)};"
             "console.log(JSON.stringify([tkRoute(R[0].text),acFold(R).map(m=>[m.t,m.n,m.t0]),['/AY0999/ALL01/051327/EFHK/VTBS/VTBU/9XYZ 2243/','/AY0999/311226/E 24.658/N 60.590/15072/','MOI','/AY0999/ALL01/050127/EFHK/VTBS/VTBU/9XYZ 2543/'].map(tkRoute)]))")
    assert x[0]["title"] == "Lennon tiedot" and x[0]["sum"] == ["Helsinki → Bangkok", "varakenttä VTBU", f"t{22 * 3600 + 43 * 60}"]
    assert dict(x[0]["rows"]) == {"Lento": "AY0999", "Päivämäärä": "5.1.2027", "Lähtöpaikka": "<EFHK>", "Määränpää": "<VTBS>", "Varakenttä": "<VTBU>", "Lähetetty": "t81780"} and x[0]["more"] == [["Message type", "ALL01"], ["Code", "9XYZ"]]
    assert x[1] == [[1100, 3, 1070], [300, 1, 300], [90, 2, 70], [80, 1, 80], [60, 1, 60], [50, 1, 50]] and x[2] == [None] * 4
