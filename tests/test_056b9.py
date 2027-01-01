"""0.56.0b9: perinteinen ACARS tikulla, oma taajuus sekä otsikot Koneen varoitus ja Pyyntö hylätty."""
import asyncio
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from bmmonitor import acars, sdr
from bmmonitor.sdr import normalize_channels, normalize_sdr, stick_id
from test_054b1 import _finnish, mon, stick  # noqa: F401  (kiinnikkeet)

ROOT = Path(__file__).parent.parent
STATIC = Path(acars.__file__).parent / "static"
JS = (STATIC / "js" / "21-sdr.js").read_text("utf-8")
A, B = ({"id": stick_id("Realtek", "RTL2838U", x), "vendor": "Realtek", "product": "RTL2838U", "serial": x, "n": 0} for x in ("1", "2"))
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")


def rows(*uses, **k):
    return normalize_sdr({"sticks": [{**x, "use": u, **k} for x, u in zip((A, B), uses)]})["sticks"]


def line(freq, level, tail="OH-LVA", text="MOI", **k):
    return json.dumps({"timestamp": 1000.5, "channel": 0, "freq": freq, "level": level, "error": 0, "mode": "2", "label": "10", "block_id": "1", "tail": tail, "flight": "AY0302", "msgno": "M21A", "text": text, "assstat": "skipped", **k}).encode() + b"\n"


# ---------------------------------------------------------------- käytöt ja kanavat
def test_two_dongles_can_listen_to_both_kinds():
    assert [r["use"] for r in rows("vdl2", "acars")] == ["vdl2", "acars"]
    for x, y in (("msgs", "vdl2"), ("acars", "msgs"), ("both", "vdl2"), ("acars", "acars")):
        with pytest.raises(ValueError):
            rows(x, y)


def test_channels_by_region_and_own():
    assert sdr.acars_channels("FI") == sdr.ACARS_EU == (131_525_000, 131_550_000, 131_725_000, 131_825_000, 131_850_000)
    assert sdr.acars_channels("US") == sdr.ACARS_US and sdr.acars_channels("JP") == sdr.ACARS_ASIA and sdr.acars_channels("FI", [131_450_000]) == (131_450_000,)
    for tbl in (sdr.ACARS_EU, sdr.ACARS_US, sdr.ACARS_ASIA):
        assert normalize_channels(list(tbl), "acars") == sorted(tbl)
        mid = sdr.mid_center(tbl)
        assert min(abs(mid - c) for c in tbl) >= 12_500 and max(abs(mid - c) for c in tbl) < sdr.acars_rate(tbl) * 0.45 and sdr.acars_rate(tbl) % 12_000 == 0
    assert sdr.mid_center(sdr.ACARS_EU) == 131_687_500
    r = rows("acars", acars=["131450000", 131_526_000])[0]
    assert r["acars"] == [131_450_000, 131_525_000] and "vdl2" not in r


def test_channels_must_fit_in_one_band():
    assert normalize_channels([129_125_000, 131_125_000], "acars") == [129_125_000, 131_125_000]
    for v, k in (([129_125_000, 131_550_000], "acars"), ([131_550_000, 136_975_000], "acars"), ([136_000_000, 136_975_000], "vdl2")):
        with pytest.raises(ValueError, match="kHz"):
            normalize_channels(v, k)
    with pytest.raises(ValueError):
        normalize_channels([144_800_000], "acars")
    assert sdr.vdl2_center([136_975_000]) == 136_850_000 and sdr.vdl2_center([136_850_000]) == 136_862_500          # ennallaan
    c = sdr.vdl2_center([136_100_000, 136_500_000])
    assert abs(c - 136_300_000) <= 12_500 and c % 25_000 == 12_500


def test_command_lines():
    s = stick(use="acars", acars=list(sdr.ACARS_EU))
    assert sdr.acars_args(s, 1)[:6] == ["-d", "1", "-f", "131687500", "-s", "1200000"] and sdr.acars_args(s, 1)[-1] == "-"
    x = sdr.acarsdec_args(sdr.ACARS_EU)
    assert x[x.index("--iqfile") + 1] == "file=-,sr=1200000,format=U8" and x[x.index("-c") + 1:] == ["131.6875", "131.525", "131.550", "131.725", "131.825", "131.850"]
    assert "sr=2400000,format=S16" in " ".join(sdr.acarsdec_args(sdr.ACARS_EU, True)) and "sr=2400000,format=U8" in " ".join(sdr.acarsdec_args(sdr.ACARS_US))


def test_turns(mon):      # noqa: F811
    h = mon.sdr
    h.t0 = 1000
    assert [h.want(stick(use="msgs"), t) for t in (1000, 1059, 1060, 1119, 1120)] == [("vdl2", 60), ("vdl2", 1), ("acars", 60), ("acars", 1), ("vdl2", 60)]
    assert h.want(stick(use="acars"), 5)[0] == "acars" and h.want(stick(use="both"), 1125)[0] == "vdl2"


def test_messages_turn_on_with_the_use(mon):      # noqa: F811
    mon.update_config({"sdr": {"sticks": [{**A, "use": "acars"}]}})
    assert mon.cfg["acars"]["enabled"] and mon.cfg["acars"]["udp"] == ""
    mon.update_config({"sdr": {"sticks": [{**A, "use": "msgs"}]}})
    assert mon.cfg["acars"]["enabled"]
    mon.update_config({"sdr": {"sticks": [{**A, "use": "off"}]}})
    assert not mon.cfg["acars"]["enabled"]


# ---------------------------------------------------------------- viestit
def test_leaking_signal_is_counted_on_the_strongest_channel(mon):      # noqa: F811
    mon.cfg["acars"].update(enabled=True)
    h = mon.sdr

    async def go():
        r = asyncio.StreamReader()
        for x in (line(131.825, -41.2), line(131.725, -8.1), b"Acarsdec 4.7\n", b"{rikki\n", b"[1]\n", line(131.85, -44), line(131.525, -12, "SE-RKB")):
            r.feed_data(x)
        task = asyncio.get_running_loop().create_task(h._acars_read(SimpleNamespace(stdout=r), "Tikku", 0.05))
        await asyncio.sleep(0.2)
        r.feed_data(line(131.55, -20, "OH-LVB"))
        r.feed_eof()                               # loppuun kuultu viesti ei katoa
        await task
    asyncio.run(go())
    assert {m["reg"]: (m["freq"], m["kind"]) for m in mon.acars.messages()} == {"OH-LVA": (131.725, "ACARS"), "SE-RKB": (131.525, "ACARS"), "OH-LVB": (131.55, "ACARS")}
    assert {k: v[:2] for k, v in h.achan.items()} == {131_725_000: [1, 1], 131_525_000: [1, 1], 131_550_000: [1, 1]} and not h.chan and h.poa["n"] == 3 and h.msg["n"] == 0


def test_status_has_both_lists(mon):      # noqa: F811
    mon.update_config({"sdr": {"sticks": [{**A, "use": "msgs", "acars": [131_450_000]}]}})
    h = mon.sdr
    h.msg.update(n=2, frames=9, last=50.0)
    h.poa.update(n=3, frames=3, last=70.0)
    h.achan[131_450_000] = [3, 3, 70.0]
    r = h.snapshot()["sticks"][0]
    assert (r["msgs"], r["frames"], r["last"], r["now"]) == (5, 12, 70.0, "vdl2") and r["achan"] == [[131_450_000, 3, 3, 70.0]] and [c[0] for c in r["chan"]][-1] == 136_975_000
    assert any(x.startswith("ACARS: 131.450 3/3") for x in h._msg_report(mon.cfg["sdr"]["sticks"][0]))
    assert h.snapshot()["acars"] == list(sdr.acars_channels(h._cc()))


def test_split_file_on_classic_acars():
    x = acars.parse(json.loads(line(131.525, -9, libacars={"arinc622": {}})))
    assert x["kind"] == "ACARS" and x["freq"] == 131.525 and x["reg"] == "OH-LVA" and "mf" not in x
    x = acars.parse(json.loads(line(131.525, -9, text="S007002BBBB", libacars={"miam": {"file_segment": {"file_id": 7, "segment_id": 2}}})))
    assert (x["mf"], x["seg"], x["part"], x["text"]) == (7, 2, True, "BBBB")


def test_simulated_signal_has_right_parity_and_crc():
    spec = importlib.util.spec_from_file_location("make_signals", ROOT / "tools" / "sdrtest" / "make_signals.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    bits = m.acars_bits("OH-LVA", "AY0302", "10", "MOI")
    by = [sum(b << i for i, b in enumerate(bits[k:k + 8])) for k in range(0, len(bits), 8)]
    at = by.index(0x01)
    assert all(bin(b).count("1") & 1 for b in by[16:-3]) and bytes(b & 127 for b in by[at + 1:-3]).startswith(b"2.OH-LVA\x15101\x02M01AAY0302MOI")


# ---------------------------------------------------------------- käyttöliittymä
@needs_node
def test_type_of_own_frequency():
    line_ = next(x for x in JS.splitlines() if x.startswith("const sdrChanKind"))
    r = subprocess.run(["node", "-"], input=line_ + "\nconsole.log(JSON.stringify([129.125,131.55,135.9,136,136.975].map(sdrChanKind)))", capture_output=True, encoding="utf-8", timeout=60)
    assert json.loads(r.stdout) == ["acars", "acars", "acars", "vdl2", "vdl2"]


def test_interface_offers_own_frequency():
    assert 'data-act="addch"' in JS and 'data-s="addk"' in JS and "sdrAddChannel" in JS
    assert re.search(r"const SDR_ACARS = \[.*\b131525, 131550, 131725, 131825, 131850\]", JS)


@needs_node
def test_warning_and_rejected_request_in_plain_language():
    src = (STATIC / "js" / "23-tulkki.js").read_text("utf-8")
    ata, i = src.index("const TK_ATA"), src.index("const TK_FWC")
    fmt = (STATIC / "js" / "26-viestimuodot.js").read_text("utf-8")
    code = ("const T=(s,p)=>s.replace('{n}',(p||{}).n),tkClock=v=>'t'+v;" + fmt[fmt.index("const TK_LRU"):fmt.index("function tkFlr(")] + src[ata:src.index("};", ata) + 2] + "\n" + src[i:src.index("// pitkä viesti näytetään lyhennettynä")]
            + "\nconsole.log(JSON.stringify([tkCfds({warning_message:'NAV GPS2 FAULT',ata:'34-58-00',ata_chapter:'34',flight_phase:'06',message_timestamp:5}),"
              "tkCfds({fault_message:'GPSSU 1,,,,HARD',ata:'73-20-00',ata_chapter:'73'})]))")
    r = subprocess.run(["node", "-"], input=code, capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    w, f = json.loads(r.stdout)
    assert w["title"] == "Koneen varoitus" and w["sum"][1:] == ["NAV GPS2 FAULT", "t5"] and ["Lennon vaihe", "ilmassa"] in w["rows"] and "34-58" in str(w["rows"][0])
    assert f["title"] == "Vikailmoitus" and f["sum"] == ["Moottorit", "GPSSU 1 HARD"]
    assert '"Reject for Request": "Pyyntö hylätty"' in src


def test_decoder_is_built_and_checked():
    b, c = ((ROOT / "tools" / x).read_text("utf-8") for x in ("build_sdr.sh", "check_sdr.py"))
    assert "4f0e5541240f930bc3b5d206e8a4033391120a5d" in b and "LICENSE-acarsdec.txt" in b and "LICENSE-cJSON.txt" in b and '"acarsdec"' in c
