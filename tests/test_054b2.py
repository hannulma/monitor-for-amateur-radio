"""0.54.0b2: SDR-tikku – lentokoneiden viestit (VDL2) dumpvdl2:lla ja vuorottelu yhdellä tikulla."""
import asyncio
import json
import sys
import time
from pathlib import Path

import pytest
from bmmonitor import sdr
from test_054b1 import _finnish, mon, posix, stick, tools, until  # noqa: F401  (kiinnikkeet)

MSG = {"vdl2": {"t": {"sec": 1798328762}, "freq": 136975000, "sig_level": -11.4, "avlc": {
    "src": {"addr": "461E2A", "type": "Aircraft"}, "dst": {"addr": "10AB20", "type": "Ground station"},
    "acars": {"err": False, "crc_ok": True, "reg": ".OH-LWA", "label": "H1", "blk_id": "1", "flight": "AY0007", "msg_num": "M01", "msg_num_seq": "A", "msg_text": "TESTI"}}}}


def test_uses_exclude_each_other():
    n = lambda *u: sdr.normalize_sdr({"sticks": [stick(i, use=x) for i, x in enumerate(u)]})      # noqa: E731
    assert [s["use"] for s in n("adsb", "vdl2")["sticks"]] == ["adsb", "vdl2"]
    for bad in (("both", "adsb"), ("both", "vdl2"), ("vdl2", "vdl2"), ("both", "both")):
        with pytest.raises(ValueError):
            n(*bad)


def test_channels_and_command_lines():
    assert sdr.vdl2_channels("FI") == sdr.VDL2_EU and sdr.vdl2_channels("US") == sdr.VDL2_US and sdr.vdl2_channels("") == sdr.VDL2_EU
    for ch in (sdr.VDL2_EU, sdr.VDL2_US):
        assert 136_975_000 in ch and all(10_000 < abs(c - sdr.VDL2_CENTER) < sdr.VDL2_RATE * 0.4 for c in ch)      # ei keskellä eikä kaistan reunalla
    s = stick(gain=None, ppm=0, bias=False)
    a = sdr.vdl2_args(s, 2)
    assert a[:6] == ["-d", "2", "-f", "136850000", "-s", "1050000"] and a[-1] == "-" and "-T" not in a
    d = sdr.dumpvdl2_args(sdr.VDL2_EU)
    assert d[:2] == ["--iq-file", "-"] and d[d.index("--oversample") + 1] == "10" and not any("udp" in x for x in d)     # ei verkkoporttia


def test_turns(mon):      # noqa: F811
    h = mon.sdr
    h.t0 = 1000.0
    s = stick(use="both")
    assert h.want(s, 1000) == ("adsb", 120) and h.want(s, 1119) == ("adsb", 1) and h.want(s, 1120) == ("vdl2", 60) and h.want(s, 1180) == ("adsb", 120)
    assert h.want(stick(use="vdl2"), 5)[0] == "vdl2" and h.want(stick(use="aprs"), 5)[0] == "" and h.want(stick(use="off"), 5)[0] == ""
    h.busy.add(s["id"])
    assert h.want(s, 1000)[0] == ""


def test_messages_turn_on_without_a_port(mon):      # noqa: F811
    assert not mon.cfg["acars"]["enabled"] and mon.cfg["acars"]["udp"]
    mon.update_config({"sdr": {"sticks": [stick(use="both")]}})
    assert mon.cfg["acars"]["enabled"] and mon.cfg["acars"]["udp"] == "" and mon.cfg["adsb"]["source"] == "sdr"
    mon.update_config({"sdr": {"sticks": [stick(use="adsb")]}})
    assert not mon.cfg["acars"]["enabled"] and mon.cfg["adsb"]["source"] == "sdr"
    # käyttäjän oma dekooderi verkossa säilyy
    mon.update_config({"acars": {"enabled": True, "udp": "5555"}})
    mon.update_config({"sdr": {"sticks": [stick(use="vdl2")]}})
    mon.update_config({"sdr": {"sticks": [stick(use="off")]}})
    assert mon.cfg["acars"]["enabled"] and mon.cfg["acars"]["udp"] == "5555"


def test_planes_stay_on_the_map_during_messages(mon):      # noqa: F811
    mon.update_config({"sdr": {"sticks": [stick(use="both")]}})
    h = mon.sdr
    h.snap = (time.time() - 30, [{"hex": "461e2a", "lat": 60.3, "lon": 24.9, "seen_pos": 5}, {"hex": "461f91"}])
    a = h.aircraft()["aircraft"]
    assert len(a) == 1 and 34 < a[0]["seen_pos"] < 37
    h.snap = (time.time() - 200, h.snap[1])
    assert h.aircraft()["aircraft"] == []


VDL = """#!{py}
import json, sys, time
sys.stderr.write("Sampling rate set\\n")
while sys.stdin.buffer.read(4096):
    print(json.dumps({{"vdl2": {{"freq": 136975000, "avlc": {{"src": {{"addr": "461E2A", "type": "Aircraft"}}}}}}}}), flush=True)
    print(json.dumps({msg!r}), flush=True)
    print("x" * 90000, flush=True)
"""


@posix
def test_message_chain_and_turns(mon, tools, monkeypatch):      # noqa: F811
    (tools / "dumpvdl2").write_text(VDL.format(py=sys.executable, msg=MSG))
    (tools / "dumpvdl2").chmod(0o755)
    monkeypatch.setattr(sdr, "SLOT", {"adsb": 2.5, "vdl2": 2})

    async def go():
        h, sid = mon.sdr, stick()["id"]
        task = asyncio.create_task(h.run())
        mon.update_config({"sdr": {"sticks": [stick(use="vdl2")]}})
        assert await until(lambda: h.msg["n"] == 1 and h.msg["frames"] > 2), (h.msg, h.state)      # sama viesti näytetään kerran
        m = mon.acars.msgs[0]
        assert (m["reg"], m["flight"], m["text"], m["kind"], m["hex"]) == ("OH-LWA", "AY0007", "TESTI", "VDL2", "461E2A")
        assert any(k.startswith("sdr:") for k in mon.acars.sources)
        assert await until(lambda: h.snapshot()["sticks"][0]["st"] == "ok")
        r = h.snapshot()["sticks"][0]
        assert r["now"] == "vdl2" and r["msgs"] == 1 and r["st"] == "ok"
        h.t0 = time.time()
        mon.update_config({"sdr": {"sticks": [stick(use="both")]}})
        kinds = []
        t0 = time.time()
        while time.time() - t0 < 10 and kinds.count("adsb") < 2:
            k = (h.jobs.get(sid) or {}).get("kind")
            if k and (not kinds or kinds[-1] != k):
                kinds.append(k)
            await asyncio.sleep(0.02)
        assert kinds[-3:] == ["adsb", "vdl2", "adsb"], kinds
        assert not (h.state.get(sid) or {}).get("error")
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert not h.jobs
    asyncio.run(go())


def test_glib_shim_is_ours():
    d = Path(__file__).parent.parent / "tools" / "glib-shim"
    assert "MIT" in (d / "glib.h").read_text("utf-8") and "glib.h" in (d / "gmodule.h").read_text("utf-8")
    assert json.dumps(MSG)
