"""0.54.0b1: SDR-tikut – tunnistus, asetukset, APRS-vastaanotto Direwolfilla ja lentokoneet dump1090:llä (simuloidut ohjelmat)."""
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from bmmonitor import app, direwolf, radios, sdr
from bmmonitor.adsb import parse_list as planes
from bmmonitor.i18n import set_lang

TWO = """Found 2 device(s):
  0:  Realtek, RTL2838UHIDIR, SN: 00000001
  1:  Realtek, RTL2838UHIDIR, SN: 00000001

No matching devices found.
"""


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


def stick(n=0, **kw):
    v = {"vendor": "Realtek", "product": "RTL2838UHIDIR", "serial": "00000001", "n": n}
    return {"id": sdr.stick_id(v["vendor"], v["product"], v["serial"], n), **v, **kw}


# ---------------------------------------------------------------- tunnistus
def test_list_same_serial_and_unopened():
    a, b = sdr.parse_list(TWO)
    assert a["id"] != b["id"] and (a["index"], b["index"], b["n"]) == (0, 1, 1) and a["open"]
    # tikku, jota ei voi avata: tyhjät tekstit tai roskaa
    x = sdr.parse_list("Found 1 device(s):\n  0:  , , SN: \n")[0]
    assert x["index"] == 0 and not x["open"]
    x = sdr.parse_list("  0:  Nooelec, NESDR SMArt v5, SN: 63011883\n")[0]
    assert x["product"] == "NESDR SMArt v5" and x["serial"] == "63011883"
    assert sdr.parse_list("No supported devices found.\n") == []


@pytest.mark.parametrize("line,word", [("No supported devices found.", "löydy"), ("usb_open error -3", "oikeutta"), ("usb_open error -12", "ajuri"), ("usb_claim_interface error -6", "Toinen ohjelma"),
                                       ("No supported tuner found", "viritin"), ("cb transfer status: 5, canceling...", "irtosi"), ("Device error detected, async read returned: 0", "irtosi")])
def test_errors_in_plain_language(line, word):
    assert word.lower() in sdr.explain(line).lower()


def test_normal_lines_are_not_errors():
    for x in ("Found 1 device(s):", "Using device 0: Generic RTL2832U OEM", "Found Rafael Micro R820T tuner", "[R82XX] PLL not locked!", "Sampling at 1536000 S/s.", "Signal caught, exiting!"):
        assert sdr.explain(x) == ""


# ---------------------------------------------------------------- asetukset
def test_normalize():
    c = sdr.normalize_sdr({"sticks": [stick(use="aprs", hz="432500000", gain="29,7", ppm="-3", bias=1, name=" Katto\n "), stick(1, use="adsb")]})
    a, b = c["sticks"]
    assert (a["use"], a["hz"], a["gain"], a["ppm"], a["bias"], a["name"]) == ("aprs", 432500000, 29.7, -3, True, "Katto")
    assert (b["gain"], b["hz"], b["bias"]) == (None, 144800000, False)
    # osittainen muutos säilyttää muut arvot; tunnistetietoja ei voi vaihtaa
    d = sdr.normalize_sdr({"sticks": [{"id": a["id"], "gain": None, "serial": "muu"}, {"id": b["id"]}]}, c)
    assert d["sticks"][0]["gain"] is None and d["sticks"][0]["serial"] == "00000001" and d["sticks"][0]["hz"] == 432500000 and d["sticks"][1]["use"] == "adsb"
    assert sdr.normalize_sdr({"sticks": []}, c) == {"sticks": []} and sdr.normalize_sdr({}, c) == c


@pytest.mark.parametrize("bad", [[{"id": "x"}], [stick(use="tx")], [stick(use="adsb"), stick(1, use="adsb")], [stick(hz=1000)], [stick(gain=99)], [stick(ppm=5000)], [stick(), stick()],
                                 [{**stick(), "serial": "2"}], "x", [stick(n) for n in range(5)]])
def test_bad_settings(bad):
    with pytest.raises(ValueError):
        sdr.normalize_sdr({"sticks": bad})


def test_command_lines():
    s = sdr.normalize_sdr({"sticks": [stick(use="aprs", bias=True, ppm=2)]})["sticks"][0]
    a = sdr.fm_args(s, 1)
    assert a[:4] == ["-d", "1", "-f", "144800000"] and a[-2:] == ["-T", "-"] and "-g" not in a
    assert "-T" not in sdr.fm_args({**s, "bias": False}, 0)                  # syöttöjännite vain käyttäjän valinnasta
    b = sdr.adsb_args({**s, "gain": None}, 0)
    assert b[b.index("-f") + 1] == "1090000000" and b[b.index("-g") + 1] == "49.6"
    d = sdr.dump_args(Path("/x"), (60.17123, 24.94))
    assert d[:2] == ["--ifile", "-"] and "60.171" in d and not any("net" in x for x in d)      # ei verkkoporttia


def test_bands_and_presets():
    assert [sdr.aprs_band(x) for x in (144_800_000, 432_500_000, 145_825_000, 29_250_000)] == ["vhf", "uhf", "sat", "hf"]
    assert [p["hz"] for p in sdr.aprs_presets("FI")] == [144_800_000, 432_500_000, 145_825_000]
    assert [p["hz"] for p in sdr.aprs_presets("US")] == [144_390_000, 145_825_000]


def test_direwolf_reads_a_pipe():
    t = direwolf.build_conf({"adev_in": "stdin", "adev_out": "null", "modem": 1200}, 8123, rate=24000)
    assert 'ADEVICE "stdin" "null"' in t and "ARATE 24000" in t and "PTT" not in t and "MODEM 1200" in t
    assert "ARATE" not in direwolf.build_conf({"adev_in": "x", "modem": 1200}, 8123)


# ---------------------------------------------------------------- ohjelman asetukset
@pytest.fixture
def mon(tmp_path, monkeypatch):
    for v in ("XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(v, str(tmp_path))
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"language": "fi", "onboarded": True, "services": {"location": {"lat": 60.2, "lon": 24.9}}}))
    return app.Monitor(p)


def test_use_turns_on_what_it_needs(mon):
    assert not mon.cfg["aprsrx"].get("enabled")
    mon.update_config({"sdr": {"sticks": [stick(use="aprs"), stick(1, use="adsb")]}})
    rx = mon.cfg["aprsrx"]
    assert rx["enabled"] and [r["enabled"] for r in rx["radios"]] == [False]        # koskematon oletusrivi pois, ei turhaa virhettä
    assert mon.cfg["adsb"]["source"] == "sdr" and mon.cfg["adsb"]["enabled"]
    r = mon.sdr.radios()
    assert len(r) == 1 and not r[0]["tx"] and r[0]["band"] == "vhf" and r[0] in mon.aprsrx.all_radios()
    mon.cfg["adsb"]["enabled"] = False                                               # kartan taso pois: muu muutos ei kytke sitä takaisin
    mon.update_config({"sdr": {"sticks": [stick(use="aprs"), stick(1, use="adsb", ppm=1)]}})
    assert not mon.cfg["adsb"]["enabled"]
    mon.update_config({"sdr": {"sticks": [stick(use="aprs"), stick(1, use="off")]}})
    assert mon.cfg["adsb"]["source"] == "adsbfi" and mon.cfg["aprsrx"]["enabled"]
    mon.update_config({"sdr": {"sticks": [stick(use="off")]}})
    assert not mon.cfg["aprsrx"]["enabled"]                                          # ei jää päälle ilman yhtään radiota


def test_users_own_radio_stays_on(mon):
    mon.update_config({"aprsrx": {"radios": [{"id": "a1", "type": "kiss_tcp", "name": "TNC", "host": "192.168.1.5", "port": 8001}]}})
    mon.update_config({"sdr": {"sticks": [stick(use="aprs")]}})
    mon.update_config({"sdr": {"sticks": [stick(use="off")]}})
    assert mon.cfg["aprsrx"]["radios"][0]["enabled"] and mon.cfg["aprsrx"]["enabled"]


def test_broken_saved_settings_do_not_stop_the_app(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"sdr": {"sticks": [{"id": "sdr00000000", "use": "uusi"}]}, "onboarded": True}))
    m = app.Monitor(p)
    assert m.cfg["sdr"] == {"sticks": []}


def test_stick_never_transmits(mon, tmp_path):
    mon.update_config({"sdr": {"sticks": [stick(use="aprs")]}})
    ln = mon.aprsrx._make_link(mon.sdr.radios()[0])
    ln.status["connected"] = True
    ln.cfg["tx"] = True
    assert not ln.can_tx()
    with pytest.raises(ConnectionError):
        ln.transmit(b"x")
    assert "sdr" not in radios.TYPES                                                 # ei voi lisätä radiolistasta


def test_snapshot_without_stick(mon):
    mon.update_config({"sdr": {"sticks": [stick(use="adsb")]}})
    r = mon.sdr.snapshot()["sticks"]
    assert len(r) == 1 and not r[0]["here"] and r[0]["use"] == "adsb"
    assert mon.sdr.aircraft() == {"aircraft": []}
    mon.sdr.note(stick()["id"], "bad", "Tikku ei ole kiinni tietokoneessa")
    with pytest.raises(RuntimeError, match="kiinni"):
        mon.sdr.aircraft()


# ---------------------------------------------------------------- koko ketju simuloiduilla ohjelmilla
TOOL = """#!{py}
import json, os, sys, time
n = os.path.basename(sys.argv[0]); a = sys.argv[1:]; d = os.path.dirname(os.path.abspath(sys.argv[0]))
mode = open(d + "/mode").read().strip()
e = lambda t: (sys.stderr.write(t + "\\n"), sys.stderr.flush())
if n == "dump1090":
    out = a[a.index("--write-json") + 1]; k = 0
    while sys.stdin.buffer.read(4096):
        k += 5
        with open(out + "/t", "w") as f:
            json.dump({{"now": time.time(), "messages": k, "aircraft": [{{"hex": "461e2a", "flight": "FIN7KL ", "lat": 60.3, "lon": 24.9, "alt_baro": 36000, "seen": 0.1}}, {{"hex": "461f91"}}]}}, f)
        os.replace(out + "/t", out + "/aircraft.json")
    sys.exit(1)
if mode == "gone":
    e("No supported devices found."); sys.exit(1)
e("Found 1 device(s):\\n  0:  " + (", , SN: " if mode == "noaccess" else "Realtek, RTL2838UHIDIR, SN: 00000001") + "\\n")
if "bmm-list" in a:
    e("No matching devices found."); sys.exit(1)
if mode == "noaccess":
    e("usb_open error -3"); sys.exit(1)
e("Using device 0: Generic RTL2832U OEM\\nFound Rafael Micro R820T tuner")
open(d + "/runs", "a").write(n + " " + " ".join(a) + "\\n")
while True:
    if open(d + "/mode").read().strip() == "pull":
        e("cb transfer status: 5, canceling..."); sys.exit(1)
    if n != "rtl_test":
        sys.stdout.buffer.write(b"\\x80" * 4096); sys.stdout.buffer.flush()
    time.sleep(0.05)
"""
posix = pytest.mark.skipif(sys.platform == "win32", reason="simuloidut ohjelmat ovat Python-skriptejä")


@pytest.fixture
def tools(tmp_path, monkeypatch):
    d = tmp_path / "tools"
    d.mkdir()
    for n in ("rtl_test", "rtl_fm", "rtl_sdr", "dump1090"):
        (d / n).write_text(TOOL.format(py=sys.executable))
        (d / n).chmod(0o755)
    (d / "mode").write_text("ok")
    monkeypatch.setenv("BMM_SDR_DIR", str(d))
    monkeypatch.setattr(sdr, "RETRY", 0.3)
    monkeypatch.setattr(sdr, "TEST_SECS", 0.8)
    return d


async def until(fn, secs=12):
    t0 = time.time()
    while time.time() - t0 < secs:
        if fn():
            return True
        await asyncio.sleep(0.05)
    return False


@posix
def test_aircraft_chain_unplug_and_return(mon, tools):
    async def go():
        hub = mon.sdr
        task = asyncio.create_task(hub.run())
        assert await until(lambda: hub.found)
        mon.update_config({"sdr": {"sticks": [stick(use="adsb")]}})
        sid = stick()["id"]
        st = lambda: hub.state.get(sid) or {}      # noqa: E731
        assert await until(lambda: st().get("st") == "ok"), st()
        assert planes(await asyncio.to_thread(hub.aircraft), time.time())[0]["call"] == "FIN7KL"
        assert st()["tuner"] == "Rafael Micro R820T" and (hub.air["n"], hub.air["pos"]) == (2, 1)
        (tools / "mode").write_text("pull")
        assert await until(lambda: st().get("st") == "bad" and "irtosi" in st()["error"]), st()
        (tools / "mode").write_text("gone")
        assert await until(lambda: "ei ole kiinni" in st()["error"]), st()
        (tools / "mode").write_text("noaccess")
        assert await until(lambda: "oikeutta" in st()["error"] or "ajuri" in st()["error"]), st()
        (tools / "mode").write_text("ok")
        assert await until(lambda: st().get("st") == "ok"), st()
        a = hub.adsb
        mon.update_config({"sdr": {"sticks": [stick(use="off")]}})
        assert await until(lambda: hub.adsb is None and a["stick"].old.returncode is not None and a["dump"].returncode is not None)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(go())


@posix
def test_stick_is_tested_and_released(mon, tools):
    async def go():
        hub = mon.sdr
        task = asyncio.create_task(hub.run())
        mon.update_config({"sdr": {"sticks": [stick(use="adsb")]}})
        sid = stick()["id"]
        assert await until(lambda: hub.adsb is not None)
        r = await hub.test(sid)
        assert r["ok"] and r["tuner"] == "Rafael Micro R820T" and r["lost"] == 0
        assert "RTL2838UHIDIR" in r["report"] and app.__version__ in r["report"] and "result: OK" in r["report"]
        assert await until(lambda: hub.adsb is not None)                             # kuuntelu jatkuu testin jälkeen
        (tools / "mode").write_text("noaccess")
        r = await hub.test(sid)
        assert not r["ok"] and ("oikeutta" in r["error"] or "ajuri" in r["error"])
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(go())


@posix
def test_aprs_link_starts_and_stops_the_programs(mon, tools, monkeypatch):
    """Direwolf korvataan TCP-palvelimella, joka lukee putkea: yksi KISS-kehys, ja kun tikku irtoaa, yhteys päättyy selkeään syyhyn."""
    fake = tools / "direwolf"
    fake.write_text(f"""#!{sys.executable}
import re, socket, sys, threading, os
port = int(re.search(r"KISSPORT (\\d+) 0", open(sys.argv[sys.argv.index("-c") + 1]).read())[1])
s = socket.create_server(("127.0.0.1", port)); print("Ready to accept KISS TCP client application 0 on port", port, flush=True)
def serve():
    c, _ = s.accept(); c.sendall(bytes.fromhex(os.environ["FRAME"])); c.recv(1)
threading.Thread(target=serve, daemon=True).start()
while sys.stdin.buffer.read(4096): pass
""")
    fake.chmod(0o755)
    from bmmonitor.aprsrx import encode_ax25
    monkeypatch.setenv("FRAME", radios.kiss_frame(encode_ax25("OH2BEA-9", "APDW18", ["WIDE1-1"], b"!6010.00N/02456.00E>Testi")).hex())
    monkeypatch.setenv("BMM_DIREWOLF", str(fake))
    monkeypatch.setattr(radios.SdrLink, "retry", 0.3)
    got = []

    async def go():
        mon.cfg["sdr"] = sdr.normalize_sdr({"sticks": [stick(use="aprs", hz=432_500_000)]})
        ln = radios.SdrLink(mon.sdr.radios()[0], lambda f, link: got.append(f), lambda: None, hub=mon.sdr, workdir=tools / "dw")
        task = asyncio.create_task(ln.run())
        assert await until(lambda: got), (ln.status, ln.dwp.state)
        assert ln.status["connected"] and "432500000" in (tools / "runs").read_text()
        (tools / "mode").write_text("pull")
        assert await until(lambda: "irtosi" in (ln.status["error"] or "")), ln.status
        (tools / "mode").write_text("ok")
        n = len(got)
        assert await until(lambda: len(got) > n)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        ln.close()
        assert await until(lambda: ln.stick.old.returncode is not None)
    asyncio.run(go())


def test_demo_shows_a_stick(tmp_path):
    m = NS(cfg={"sdr": {"sticks": [stick(use="adsb")]}, "aprsrx": {}, "services": {"location": {}}}, aprsrx=None, dirty=False)
    h = sdr.SdrHub(m, tmp_path, demo=True)
    asyncio.run(h.scan())
    r = h.snapshot()["sticks"][0]
    assert r["here"] and r["st"] == "ok" and r["planes"]
    m.cfg["sdr"]["sticks"][0]["use"] = "aprs"
    assert h.radios() == [] and h.snapshot()["sticks"][0]["last"]


def test_build_scripts_pin_sources():
    t = (Path(__file__).parent.parent / "tools" / "build_sdr.sh").read_text("utf-8")
    assert "LIBUSB_SHA=" in t and "RTL_REF=797f8143" in t and "D1090_REF=465e0633" in t and "SOURCES.txt" in t
    assert os.access(Path(__file__).parent.parent / "tools" / "build_sdr.sh", os.X_OK) or sys.platform == "win32"
