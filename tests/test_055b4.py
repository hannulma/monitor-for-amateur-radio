"""0.55.0b4: laivojen tekstiviestit (myös binääriviesteissä), viestilajien laskurit ja laivaosion suodatin."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from bmmonitor import sdr
from bmmonitor.ais import DEFAULT_AIS, TEXT_REPEAT, AisFeed, mmsi_kind
from bmmonitor.aisdec import SIXBIT, decode_bits

ROOT = Path(__file__).parent.parent
STATIC = Path(sdr.__file__).parent / "static"


def b(v, n):
    return format(v, f"0{n}b")


def txt(t):
    return "".join(b(SIXBIT.index(c), 6) for c in t)


def nmea(bits):
    fill = -len(bits) % 6
    bits += "0" * fill
    body = "".join(chr(v + 48 if v < 40 else v + 56) for v in (int(bits[k:k + 6], 2) for k in range(0, len(bits), 6)))
    s = f"AIVDM,1,1,,A,{body},{fill}"
    x = 0
    for c in s:
        x ^= ord(c)
    return f"!{s}*{x:02X}"


def head(t, mmsi):
    return b(t, 6) + "00" + b(mmsi, 30) + "00"


def feed():
    mon = SimpleNamespace(cfg={"ais": {**DEFAULT_AIS, "source": "none"}, "services": {"location": {"lat": 60.17, "lon": 24.94}}}, dirty=False)
    return AisFeed(mon)


def test_text_in_binary_messages():
    """DAC 1: FI 0 (teksti), FI 29 (kuvaus kaikille) ja FI 30 (kuvaus yhdelle). Muut binääriviestit eivät ole tekstiä."""
    m = decode_bits(head(8, 230000001) + b(1, 10) + b(0, 6) + "0" + b(5, 11) + txt("HELLO ALL"))
    assert (m["kind"], m["text"], m.get("dest_mmsi")) == ("text", "HELLO ALL", None)
    m = decode_bits(head(8, 2300050) + b(1, 10) + b(29, 6) + b(3, 10) + txt("DIVING IN PROGRESS"))
    assert (m["kind"], m["text"]) == ("text", "DIVING IN PROGRESS")
    m = decode_bits(head(6, 230000001) + b(230000002, 30) + "00" + b(1, 10) + b(30, 6) + b(3, 10) + txt("CALL ME ON CH 72"))
    assert (m["kind"], m["text"], m["dest_mmsi"]) == ("text", "CALL ME ON CH 72", 230000002)
    for dac, fi in ((1, 31), (200, 0), (235, 10)):
        assert decode_bits(head(8, 2300050) + b(dac, 10) + b(fi, 6) + "1" * 120)["kind"] == "other", (dac, fi)
    assert decode_bits(head(14, 230000001))["kind"] == "other"                # tyhjä teksti ei ole viesti
    assert decode_bits(b(6, 6) + "00" + b(230000001, 30))["kind"] == "other"   # katkennut viesti ei kaada purkua


def test_every_message_is_counted():
    f = feed()
    for bits in (head(4, 2300050) + "0" * 128, head(21, 992300001) + "0" * 232, head(8, 2300050) + b(1, 10) + b(31, 6) + "0" * 200,
                 head(14, 2300050) + txt("GALE WARNING")):
        f.feed_nmea(nmea(bits), "Tikku")
    rf = f.snapshot()["rf"]
    assert rf["msgs"] == 4 and rf["kinds"] == {"base": 1, "aton": 1, "other": 1, "text": 1}
    assert not f.rf_ships and rf["ships"] == 0          # tukiasema ja turvalaite eivät ilmesty laivoiksi


def test_text_list_joins_repeats_and_finds_names():
    f = feed()
    warn, addr = nmea(head(14, 2300050) + txt("GALE WARNING")), nmea(head(12, 230000001) + b(230000002, 30) + "00" + txt("HELLO"))
    f.feed_nmea(warn, now=1000)
    f.feed_nmea(addr, now=1010)
    f.feed_nmea(warn, now=1020)
    f.ships = {230000001: {"name": "MERI"}}
    f.rf_ships = {230000002: {"name": "SAARI"}}        # nimi voi selvitä vasta viestin jälkeen
    a, c = f.snapshot()["rf_texts"]
    assert (a["text"], a["n"], a["time"], a["kind"], a["to"]) == ("GALE WARNING", 2, 1020, "coast", None)
    assert (c["name"], c["to_name"], c["n"], c["kind"]) == ("MERI", "SAARI", 1, "ship")
    f.feed_nmea(warn, now=1020 + TEXT_REPEAT + 1)       # paljon myöhemmin sama teksti on uusi viesti
    assert [x["text"] for x in f.rf_texts] == ["GALE WARNING", "GALE WARNING", "HELLO"]
    json.dumps(f.snapshot())


def test_sender_kinds():
    assert [mmsi_kind(x) for x in (2300050, 111230001, 970123456, 992300001, 230123250)] == ["coast", "sar", "sart", "aton", "ship"]


def test_simulated_texts():
    spec = importlib.util.spec_from_file_location("make_signals", ROOT / "tools" / "sdrtest" / "make_signals.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    got = [decode_bits("".join(map(str, x))) for x in m.ais_texts()]
    assert [x["kind"] for x in got] == ["text", "text", "text", "base"]
    assert got[1]["text"] == "PASSING ON YOUR PORT SIDE" and got[1]["dest_mmsi"] == 230999120


def test_filter_in_the_ship_section():
    html, js = (STATIC / "index.html").read_text("utf-8"), (STATIC / "js" / "02-valvonta.js").read_text("utf-8")
    for v in ('data-va=""', 'data-va="ships"', 'data-va="texts"', 'id="vaKinds"', 'id="vaTextsEmpty"'):
        assert v in html
    assert "vaTextOnly" not in html + js
    f = feed()
    for k in ("pos", "sar", "static", "text", "base", "aton", "other"):
        assert f"{k}: " in next(x for x in js.splitlines() if x.startswith("const AIS_KINDS")), k
    assert f.rf["kinds"] == {}
