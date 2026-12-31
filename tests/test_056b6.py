"""0.56.0b6: palat samalle riville, pitkien viestien lyhennys, vikailmoitukset ja VDL2-kanavien valinta."""
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from bmmonitor import acars, sdr
from bmmonitor.sdr import VDL2_EU, SdrHub, dumpvdl2_args, normalize_channels as normalize_vdl2, normalize_sdr, stick_id, vdl2_args, vdl2_channels

STATIC = Path(acars.__file__).parent / "static"
JS = (STATIC / "js" / "23-tulkki.js").read_text("utf-8")
SID = stick_id("Realtek", "RTL2838UHIDIR", "00000001", 0)
STICK = {"id": SID, "vendor": "Realtek", "product": "RTL2838UHIDIR", "serial": "00000001", "n": 0, "use": "vdl2"}


def feed():
    return acars.AcarsFeed(SimpleNamespace(cfg={"acars": {"enabled": True, "text_only": True}}, dirty=False))


def frame(t, text, st="in progress", seq="A", num="D12", more=False):
    return json.dumps({"vdl2": {"t": {"sec": t}, "freq": 136975000, "avlc": {"src": {"addr": "502D5F", "type": "Aircraft"}, "dst": {"addr": "10902A", "type": "Ground station"},
                       "acars": {"reg": ".YL-XXX", "label": "H1", "flight": "BT0306", "msg_num": num, "msg_num_seq": seq, "reassembly": st, "more": more, "msg_text": text}}}}).encode()


def test_parts_share_a_row_in_order():
    f = feed()
    f.feed_bytes(frame(1000, "BBB", seq="B"), "x")
    k = f.messages()[0]["k"]
    f.feed_bytes(frame(1002, "DDD", seq="D"), "x")
    f.feed_bytes(frame(1003, "AAA", seq="A"), "x")
    f.feed_bytes(frame(1004, "TOINEN", seq="A", num="D13"), "x")
    rows = f.messages()
    assert [m["text"] for m in rows] == ["TOINEN", "AAABBB … DDD"] and rows[1]["part"] and rows[1]["k"] == k and "bits" not in rows[1]
    f.feed_bytes(frame(1005, "AAABBBCCCDDD", "complete", "D"), "x")
    assert [(m["text"], bool(m["part"])) for m in f.messages()] == [("AAABBBCCCDDD", False), ("TOINEN", True)]


def test_part_when_the_start_was_missed():
    f = feed()
    f.feed_bytes(frame(1000, "LOPPU", "skipped", "C"), "x")
    f.feed_bytes(frame(1001, "ALKU", "skipped", "A", "D20", True), "x")
    f.feed_bytes(frame(1002, "YKSI LOHKO", "skipped", "A", "D21"), "x")
    assert [(m["text"], m["part"]) for m in f.messages()] == [("YKSI LOHKO", False), ("ALKU", True), ("…LOPPU", True)]


def test_own_channels():
    assert normalize_vdl2(None) == [] and normalize_vdl2([136_975_000, 136_725_004, 136_975_000]) == [136_725_000, 136_975_000]
    for bad in ([117_900_000], "136975000", [136_600_000 + i * 25_000 for i in range(9)], ["x"]):
        with pytest.raises(ValueError):
            normalize_vdl2(bad)
    c = normalize_sdr({"sticks": [{**STICK, "vdl2": [136_975_000]}]})
    assert c["sticks"][0]["vdl2"] == [136_975_000]
    assert normalize_sdr({"sticks": [{**STICK, "gain": 20.7}]}, c)["sticks"][0]["vdl2"] == [136_975_000]          # muu muutos ei hukkaa kanavia
    assert "vdl2" not in normalize_sdr({"sticks": [{**STICK, "vdl2": []}]}, c)["sticks"][0]                        # tyhjä = automaattinen
    assert vdl2_channels("FI") == VDL2_EU and vdl2_channels("FI", [136_975_000]) == (136_975_000,)


def test_centre_is_never_on_a_channel():
    for ch in (VDL2_EU, (136_850_000, 136_975_000), (136_600_000, 136_975_000)):
        centre = int(vdl2_args({"vdl2": list(ch)}, 0)[3])
        a = dumpvdl2_args(ch)
        assert centre == int(a[a.index("--centerfreq") + 1]) and centre not in ch
        assert all(abs(c - centre) < sdr.VDL2_RATE / 2 - 25_000 for c in ch)
    for edge in (sdr.VDL2_LO, sdr.VDL2_HI):
        assert abs(edge - sdr.VDL2_CENTER) < sdr.VDL2_RATE / 2 - 25_000


def test_channel_counters(tmp_path):
    st = SimpleNamespace(cfg={"sdr": {"sticks": [{**STICK, "gain": None, "ppm": 0, "bias": False, "name": "", "hz": 144_800_000, "vdl2": [136_875_000, 136_975_000]}]},
                              "aprsrx": {}, "acars": {"enabled": True}}, dirty=False, adsb=None)
    h = SdrHub(st, tmp_path)
    h._channel(frame(1, "A"), 1)
    h._channel(frame(1, "A"), 0)
    h._channel(b'{"ei": "taajuutta"}', 1)
    r = h.snapshot()["sticks"][0]
    assert [c[:3] for c in r["chan"]] == [[136_875_000, 0, 0], [136_975_000, 1, 2]] and r["chan"][1][3] > 0
    a = h._sig("vdl2", st.cfg["sdr"]["sticks"][0])
    assert a != h._sig("vdl2", {**st.cfg["sdr"]["sticks"][0], "vdl2": [136_975_000]})                               # vaihto käynnistää kuuntelun uudelleen


def node(expr: str):
    """Tulkin puhtaat funktiot Nodessa ilman selainta."""
    cut = JS[JS.index("const TK_ATA"):JS.index("function tkLoad")]
    code = "const T=(s,p)=>s;const tkClock=v=>'t'+v;" + cut + f"console.log(JSON.stringify({expr}))"
    r = subprocess.run(["node", "-"], input=code, capture_output=True, encoding="utf-8", timeout=60)          # Windowsin oletus ei ole UTF-8
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
def test_fault_report_and_shortening():
    x = node("tkFault({text:'3443F0017  31Dec2026 13:32:14 CRUISE   0'})")
    assert x["title"] == "Vikailmoitus" and not x["maybe"] and x["sum"] == ["Suunnistuslaitteet", "matkalennolla", "t48734"]
    assert node("tkFault({text:'7200F0001 31Dec2026 13:32:14 TAKE OFF 0'}).sum[0]") == "Moottorit"
    assert node("[tkFault({text:'HEI'}),tkFault({text:'3443F0017 31Dec2026 13:32:14'}),tkFault({})]") == [None, None, None]
    data, atis = "60.253,60.070,49.43," * 30, "WIND 200 DEG VISIBILITY TEN KM LIGHT SNOW CLOUD BROKEN " * 8
    assert len(node(f"tkCut({json.dumps(data)})")) == 202 and node(f"tkCut({json.dumps(atis)})") is None          # luettava teksti näkyy pidempään
    assert node("tkCut('LYHYT VIESTI')") is None and node("tkCut('A\\nB\\nC\\nD\\nE')") == "A\nB …"


def test_new_texts_have_translations():
    en = (STATIC / "i18n.js").read_text("utf-8")
    for name in ("TK_ATA", "TK_PHASE"):
        body = JS[JS.index(f"const {name} = {{"):]
        for t in re.findall(r':\s*"([^"]+)"', body[:body.index("};")]):
            assert json.dumps(t, ensure_ascii=False) + ":" in en, t
