"""0.56.0b5: lentokoneviestien tulkki, viestin palat yhteen ja lennonjohdon viestit (CPDLC)."""
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from bmmonitor import acars, cpdlc

HERE = Path(__file__).parent
STATIC = Path(acars.__file__).parent / "static"
VENDOR = STATIC / "vendor" / "acars"
JS = (STATIC / "js" / "23-tulkki.js").read_text("utf-8")
SAMPLES = [json.loads(x) for x in (HERE / "data" / "cpdlc.jsonl").read_text("utf-8").splitlines()]      # dumpvdl2:n oman tulostuskoodin tekemät
REPORT = ("A04/A31904,1,1/CCOH-XXX,DEC30,160135,EFHK,EDDB,0079/C105,62201,4000,45,0110,0,0110,45,X/CE0035,01787,156,244,6145,284,C83063/"
          "EC000001,01675,06261,00975,D3/EE000002,01675,05027,00975,D3/N101,00,00,00,01,00,00,00,7140/N201,00,00,00,01,00,00,00,7050/"
          "S10826,0825,0934,7140,3222,3017,0869/S20825,0825,0936,7050,3241,3095,0869/")


def feed():
    return acars.AcarsFeed(SimpleNamespace(cfg={"acars": {"enabled": True, "text_only": True}}, dirty=False))


def frame(t, text="", re_="skipped", seq="A", hexa="461F36", reg=".OH-XXX", up=False, x25=None):
    ac, gs = {"addr": hexa, "type": "Aircraft"}, {"addr": "10902A", "type": "Ground station"}
    a = {"src": gs if up else ac, "dst": ac if up else gs}
    if x25 is not None:
        a["x25"] = {"pkt_type": 0, "clnp": {"cotp": {"x225_spdu": x25}}}
    else:
        a["acars"] = {"reg": reg, "label": "H1", "flight": "AY079T", "msg_num": "D55", "msg_num_seq": seq, "reassembly": re_, "msg_text": text}
    return json.dumps({"vdl2": {"t": {"sec": t}, "freq": 136975000, "sig_level": -20, "avlc": a}}).encode()


def test_parts_disappear_when_the_message_is_complete():
    f = feed()
    f.feed_bytes(frame(1000, REPORT[:200], "in progress", "A"), "x")
    f.feed_bytes(frame(1001, REPORT[200:350], "in progress", "B"), "x")
    f.feed_bytes(frame(1001, "MUU PALA", "in progress", "B", "4AC9E1", ".SE-XXX"), "x")
    assert [m["part"] for m in f.messages()] == [True, True]            # saman viestin palat ovat yhtenä rivinä (0.56.0b6)
    f.feed_bytes(frame(1002, REPORT, "complete", "C"), "x")
    rows = f.messages()
    assert [(m["reg"], m["part"]) for m in rows] == [("OH-XXX", False), ("SE-XXX", True)] and rows[0]["text"] == REPORT


def test_cpdlc_texts():
    got = [cpdlc.message(s["cpdlc"]) for s in SAMPLES]
    assert [m["text"] for m in got] == ["CLIMB TO FL350", "PROCEED DIRECT TO TEVRU\nCLIMB TO 5000 ft", "CONTACT TALLINN CENTER 132.900 MHz",
                                        "MONITOR GUARD", "WILCO", "REQUEST FL390"]
    assert [m["up"] for m in got] == [True, True, True, True, False, False]
    assert got[2]["parts"] == [{"l": "CONTACT [unit name] [frequency]", "v": ["TALLINN CENTER", "132.900 MHz"], "t": "CONTACT TALLINN CENTER 132.900 MHz"}]


def test_cpdlc_odd_contents():
    assert cpdlc.message({}) is None and cpdlc.message({"startdown": {}}) is None and cpdlc.message({"atc_uplink_message": {"msg_data": {}}}) is None
    e = cpdlc.element({"choice_label": "CLEARED TO [position] VIA [route clearance]", "choice": "x", "data": {"position_route": {"position": {"fix": "AAA"}}}})
    assert e["t"] == "CLEARED TO VIA AAA" and e["v"] == []            # määrä ei täsmää: arvo perään, ei väärään paikkaan
    assert cpdlc.element({"choice": "uM999"})["t"] == "uM999"
    assert cpdlc.value({"hour": 16, "min": 5}) == "16:05Z" and cpdlc.value({"deg": 60, "min": 6.1, "dir": "north"}) == "60°6.1'N"


def test_cpdlc_in_the_list():
    f = feed()
    f.feed_bytes(frame(1000, "HEI"), "x")
    for i, s in enumerate(SAMPLES):
        f.feed_bytes(frame(1001 + i, up="atc_uplink_message" in s["cpdlc"], x25=s), "x")
    f.feed_bytes(frame(1010, up=True, x25={"cpdlc": {"atc_uplink_message": {"header": {"msg_id": 9}, "msg_data": {"msg_elements": [
        {"msg_element": {"choice_label": "LOGICAL ACKNOWLEDGEMENT", "choice": "uM227NULL", "data": {}}}]}}}}), "x")
    f.feed_bytes(frame(1011, x25={"x227_apdu": {"aarq": {}}}), "x")
    rows = f.messages()
    assert len(rows) == 7 and rows[0]["label"] == "CPDLC" and rows[0]["reg"] == "OH-XXX" and rows[0]["flight"] == "AY079T"      # tunnus saman koneen muista viesteistä
    assert rows[1]["atc"] == [{"l": "WILCO", "v": []}] and not rows[1]["up"]
    assert len(f.messages(False)) == 8                                 # pelkkä kuittaus vain, kun kaikki viestit näytetään


def test_decoder_is_local_and_licensed():
    js = (VENDOR / "acars-decoder.js").read_text("utf-8")
    assert not re.search(r"\bfetch\(|XMLHttpRequest|WebSocket|sendBeacon|importScripts|\beval\(|new Function", js)
    lic = (VENDOR / "LICENSE.txt").read_text("utf-8")
    assert "MIT License" in lic and "Airframes" in lic and "pako" in lic and "OurAirports" in lic
    d = json.loads((VENDOR / "airports.json").read_text("utf-8"))
    assert d["icao"]["EFHK"] == "Helsinki" and d["iata"]["HEL"] == "EFHK"
    assert "static/vendor/acars/*" in (HERE.parent / "pyproject.toml").read_text("utf-8") if (HERE.parent / "pyproject.toml").exists() else True


def test_texts_have_translations():
    en = (STATIC / "i18n.js").read_text("utf-8")
    texts = set()
    for name in ("TK_TITLE", "TK_ITEM", "TK_ENGINE", "TK_ATC"):
        body = JS[JS.index(f"const {name} = {{"):]
        texts |= set(re.findall(r':\s*"([^"]+)"', body[:body.index("};")]))
    assert len(texts) > 90 and [t for t in texts if json.dumps(t, ensure_ascii=False) + ":" not in en] == []


@pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
def test_decoder_reads_a_report():
    code = ("const fs=require('fs');const D=new Function(fs.readFileSync(process.argv[1],'utf8')+';return AcarsDecoder')();"
            "const r=new D.MessageDecoder().decode({label:'H1',text:process.argv[2]});"
            "console.log(JSON.stringify([r.decoded,r.raw.departure_icao,r.raw.arrival_icao,r.raw.maintenance.name,r.raw.altitude]))")
    out = subprocess.run(["node", "-e", code, str(VENDOR / "acars-decoder.js"), REPORT], capture_output=True, text=True, timeout=60)
    assert json.loads(out.stdout) == [True, "EFHK", "EDDB", "Engine Take-Off Report", 1787], out.stderr
