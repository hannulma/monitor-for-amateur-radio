"""0.54.0b3: HF-kuuntelu SDR-tikulla – taajuudet, hfdecin tuloste, viestit HF-listaan, WSJT-X:n ääni ja verkkoradio."""
import asyncio
import json
import struct

import pytest
from bmmonitor import hfrx, sdr
from test_054b1 import _finnish, mon, stick  # noqa: F401  (kiinnikkeet)


def hf_stick(n=0, **hf):
    return stick(n, use="hf", hf=hf)


# ---------------------------------------------------------------- asetukset ja komentorivit
def test_settings():
    c = sdr.normalize_sdr({"sticks": [hf_stick(hz="7074000", m="FT8"), stick(1, use="adsb")], "wsjtx": {"on": 1}})
    assert c["sticks"][0]["hf"] == {"hz": 7074000, "m": "FT8", "ds": "auto", "up": 0.0, "sq": 3} and "hf" not in c["sticks"][1]
    assert c["wsjtx"] == {"on": True, "dev": "", "port": 4542}
    # osittainen muutos säilyttää muun, ja taajuus pysyy, vaikka tikku on välillä muussa käytössä
    sid = c["sticks"][0]["id"]
    d = sdr.normalize_sdr({"sticks": [{"id": sid, "use": "aprs"}]}, c)
    d = sdr.normalize_sdr({"sticks": [{"id": sid, "use": "hf", "hf": {"up": "125,0"}}]}, d)
    assert d["sticks"][0]["hf"] == {"hz": 7074000, "m": "FT8", "ds": "auto", "up": 125.0, "sq": 3} and d["wsjtx"]["on"]
    with pytest.raises(ValueError):
        sdr.normalize_sdr({"sticks": [hf_stick(), hf_stick(1)]})


@pytest.mark.parametrize("bad", [{"hz": 5}, {"hz": "x"}, {"hz": 3e9}, {"m": "WFM"}, {"sq": 10}, {"sq": "a"}, {"ds": "x"}, {"up": -1}, {"up": "a"}])
def test_bad_hf(bad):
    with pytest.raises(ValueError):
        hfrx.normalize_hf(bad)


def test_bad_port():
    for p in (80, 70000, "x"):
        with pytest.raises(ValueError):
            hfrx.normalize_wsjtx({"port": p})


def test_how_the_stick_hears():
    n = lambda **k: sdr.normalize_sdr({"sticks": [hf_stick(**k)]})["sticks"][0]      # noqa: E731
    v4 = {**n(hz=7e6), "product": "Blog V4"}
    assert [hfrx.direct(x) for x in (n(hz=7e6), n(hz=28.5e6), n(hz=7e6, ds="i"), n(hz=7e6, ds="tuner"), n(hz=7e6, up=125), v4)] == ["q", "", "i", "", "", ""]
    a = hfrx.iq_args(n(hz=14_074_000), 1)
    assert a[:6] == ["-d", "1", "-f", "14175000", "-s", "1200000"] and a[-2:] == ["-D", "-"] and "-T" not in a and "-g" not in a          # koko bandi mahtuu kaistaan
    assert hfrx.iq_args(n(hz=7_000_000, up=125, ds="auto"), 0)[3] == "132150000" and "-I" in hfrx.iq_args(n(hz=7_000_000, ds="i"), 0)
    # CW: näytössä on kantoaallon taajuus, ja sävel kuuluu 700 Hz:n kohdalla
    assert hfrx.base_hz(n(hz=14_030_000, m="CW")["hf"]) == 14_029_300 and hfrx.base_hz(n(hz=3_700_000, m="LSB")["hf"]) == 3_700_000


# ---------------------------------------------------------------- hfdecin kehykset
def frame(t, d):
    d = d if isinstance(d, bytes) else json.dumps(d).encode()
    return t.encode() + struct.pack("<H", len(d)) + d


def run_frames(rx, s, data):
    async def go():
        r = asyncio.StreamReader()
        r.feed_data(data)
        r.feed_eof()
        await rx.read(type("P", (), {"stdout": r})(), s)
    asyncio.run(go())


def test_frames_to_listeners_and_lists(mon):      # noqa: F811
    mon.cfg["services"]["location"].update(lat=60.2, lon=24.9)
    mon.cfg["hf"]["enabled"] = True
    mon.update_config({"sdr": {"sticks": [hf_stick(hz=14_074_000)]}})
    rx, s = mon.sdr.hf, mon.sdr.hf.stick()
    a, b = hfrx.Listener(True), hfrx.Listener(False)
    rx.listeners |= {a, b}
    dec = [{"snr": -7, "dt": 0.2, "hz": 1234, "msg": "CQ POTA SM0ABC JO89"}, {"snr": 3, "dt": 0, "hz": 700, "msg": "SM0ABC DL1XYZ -05"}, {"snr": 3, "dt": 0, "hz": 900, "msg": "TNX 73 GL"}]
    run_frames(rx, s, frame("J", {"lvl": -52.5}) + frame("A", b"\1\2") + frame("J", {"t": 1798330470, "m": "FT8", "dec": dec}) + b"J\5\0{rik")
    q = lambda x: [x.q.get_nowait() for _ in range(x.q.qsize())]      # noqa: E731
    got = q(a)
    assert got[0] == {"lvl": -52.5, "sq": 1} and got[1] == b"A\0\1\2" and got[2]["m"] == "FT8" and [type(x) for x in q(b)] == [dict, dict]
    r = rx.decodes[0]
    assert (r["call"], r["grid"], r["cq"], r["snr"], r["hz"], r["df"], r["name"]) == ("SM0ABC", "JO89", True, -7, 14_074_000, 1234, "Sweden")
    assert [d["call"] for d in rx.decodes] == ["SM0ABC", "DL1XYZ", ""] and rx.count == 3 and rx.lvl is None      # ketju pysähtyi: ei vanhaa tasoa
    assert {(k[0], k[1]) for k in mon.hf.spots} == {("SM0ABC", "20m"), ("DL1XYZ", "20m")}


def test_own_call_is_not_a_spot(mon, monkeypatch):      # noqa: F811
    mon.cfg["services"]["location"].update(lat=60.2, lon=24.9)
    mon.cfg["hf"]["enabled"] = True
    monkeypatch.setattr(mon.hf, "my_call", lambda: "OH2BEA")
    mon.update_config({"sdr": {"sticks": [hf_stick()]}})
    mon.sdr.hf.event({"t": 1, "m": "FT8", "dec": [{"snr": 3, "dt": 0, "hz": 700, "msg": "CQ OH2BEA KP20"}]}, {"hz": 14_074_000})
    assert mon.sdr.hf.decodes[0]["call"] == "OH2BEA" and not mon.hf.spots


def test_slow_listener_drops_the_oldest(mon):      # noqa: F811
    a = hfrx.Listener(True)
    mon.sdr.hf.listeners.add(a)
    for i in range(300):
        mon.sdr.hf.send(b"A\0" + bytes([i % 256]))
    assert a.q.qsize() <= 51


# ---------------------------------------------------------------- WSJT-X
def test_net_rig(mon):      # noqa: F811
    mon.update_config({"sdr": {"sticks": [hf_stick(hz=14_200_000, m="USB")]}})
    rig = mon.sdr.hf.rig
    c = lambda x: asyncio.run(rig.command(x))      # noqa: E731
    assert c("f") == "14200000\n" and c("\\get_freq") == "14200000\n" and c("\\chk_vfo") == "0\n" and c("\\dump_state").startswith("1\n2\n") and c("\\dump_state").endswith("done\n")
    assert c("F 7074000.000000") == "RPRT 0\n" and mon.cfg["sdr"]["sticks"][0]["hf"]["hz"] == 7_074_000
    assert mon.cfg["sdr"]["sticks"][0]["hf"]["m"] == "DIGI"      # digiohjelma tarvitsee koko kaistan, ei puheen suodatinta
    assert c("F x") == "RPRT -1\n" and c("F 1") == "RPRT -1\n" and c("M PKTUSB -1") == "RPRT 0\n" and c("m") == "PKTUSB\n3000\n" and c("s") == "0\nVFOA\n"
    assert c("T 0") == "RPRT 0\n" and c("T 1") == "RPRT -11\n" and c("t") == "0\n" and c("S 1 VFOB") == "RPRT -11\n" and c("q") is None and c("\\send_morse x") == "RPRT -11\n"
    mon.sdr.hf.stick()["hf"]["m"] = "FT8"
    c("F 14074000")
    assert mon.sdr.hf.stick()["hf"]["m"] == "FT8"


def test_net_rig_port_only_when_on(mon, monkeypatch):      # noqa: F811
    monkeypatch.setattr(hfrx, "linux_sink", lambda on: on)

    async def go():
        import socket
        with socket.socket() as k:
            k.bind(("127.0.0.1", 0))
            port = k.getsockname()[1]
        mon.update_config({"sdr": {"sticks": [hf_stick()], "wsjtx": {"port": port}}})
        rx = mon.sdr.hf
        await rx.sync()
        assert rx.rig.server is None
        mon.update_config({"sdr": {"wsjtx": {"on": True}}})
        await rx.sync()
        r, w = await asyncio.open_connection("127.0.0.1", port)
        w.write(b"f\n")
        assert await r.readline() == b"14074000\n" and rx.snapshot()["wsjtx"]["clients"] == 1
        mon.update_config({"sdr": {"wsjtx": {"on": False}}})
        await rx.sync()
        assert await r.read() == b"" and rx.rig.server is None
        w.close()
    asyncio.run(go())


def test_sound_device_choice(mon, monkeypatch):      # noqa: F811
    mon.update_config({"sdr": {"sticks": [hf_stick()], "wsjtx": {"on": True}}})
    rx = mon.sdr.hf
    monkeypatch.setattr(hfrx.sys, "platform", "linux")
    assert rx.dec_args(rx.stick())[-2:] == ["--play", "Monitor_HF"]
    monkeypatch.setattr(hfrx.sys, "platform", "win32")
    assert "--play" not in rx.dec_args(rx.stick())      # kaapelia ei ole valittu: ei soiteta kaiuttimiin
    mon.update_config({"sdr": {"wsjtx": {"dev": "CABLE Input (VB-Audio Virtual Cable)"}}})
    assert rx.dec_args(rx.stick())[-1].startswith("CABLE Input")
    rx.event({"err": "nodev"}, {})
    assert "CABLE Input" in rx.snapshot()["wsjtx"]["error"]


def test_tune_without_a_stick(mon):      # noqa: F811
    with pytest.raises(ValueError):
        asyncio.run(mon.sdr.hf.tune(hz=7_074_000))
    assert mon.sdr.hf.snapshot() is None and mon.sdr.snapshot()["hf"] is None
