"""0.56.0b1: pelastusilma-alukset (9), turvalaitteet (21) ja muiden AIS-viestien sisältö (sää, satama, alueet, tukiasemat)."""
import importlib.util
import json
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from bmmonitor import sdr
from bmmonitor.ais import DEFAULT_AIS, OTHER_MAX, OTHER_ORDER, RF_KEEP, AisFeed, aton_bad, normalize_ais
from bmmonitor.aisdec import SIXBIT, Assembler, decode_bits

ROOT = Path(__file__).parent.parent
STATIC = Path(sdr.__file__).parent / "static"


def b(v, n):
    return format(v % (1 << n), f"0{n}b")


def txt(t, n=0):
    return "".join(b(SIXBIT.index(c), 6) for c in t.ljust(n, "@"))


def head(t, mmsi):
    return b(t, 6) + "00" + b(mmsi, 30)


def ll(lat, lon, n=28, div=600000):
    return b(round(lon * div), n) + b(round(lat * div), n - 1)


def nmea(bits):
    fill = -len(bits) % 6
    bits += "0" * fill
    body = "".join(chr(v + 48 if v < 40 else v + 56) for v in (int(bits[k:k + 6], 2) for k in range(0, len(bits), 6)))
    s = f"AIVDM,1,1,,A,{body},{fill}"
    x = 0
    for c in s:
        x ^= ord(c)
    return f"!{s}*{x:02X}"


def aton(mmsi=992300001, aid=24, name="POIJU", ext="", sec=20, off=0, status=0, virtual=0, lat=60.1, lon=24.9):
    return head(21, mmsi) + b(aid, 5) + txt(name, 20) + "1" + ll(lat, lon) + "0" * 30 + b(1, 4) + b(sec, 6) + b(off, 1) + b(status, 8) + "0" + b(virtual, 1) + "00" + txt(ext)


def feed():
    mon = SimpleNamespace(cfg={"ais": {**DEFAULT_AIS, "source": "none"}, "services": {"location": {"lat": 60.17, "lon": 24.94}}}, dirty=False)
    return AisFeed(mon)


# julkisen testiaineiston viestit (pyais, MIT); arvot tarkistettu samalla kirjastolla
@pytest.mark.parametrize("line,want", [
    ("!AIVDM,1,1,,B,91b55wi;hbOS@OdQAC062Ch2089h,0*30", {"kind": "sar", "alt": 303, "sog": 42, "lat": 58.144, "cog": 154.5}),
    ("!AIVDM,1,1,,B,E>jHDL1W73nWaanah7S39T7a2h;wror=@5nL`A2AISd002CQ1PDS@0,4*39", {"kind": "aton", "name": "NNG-OSS-S OFFSHORE WINDFARM", "aid": 3, "virtual": False}),
    ("!AIVDM,1,1,,B,E>kb9O9aS@7PUh10dh19@;0Tah2cWrfP:l?M`00003vP100,0*01", {"kind": "aton", "name": "SF OAK BAY BR VAIS E", "aid": 19, "virtual": True, "off": None}),
    ("!AIVDM,1,1,,A,802R5Ph0DmA;95<P8?<D5>1E000000018s`6><78o=T00000000000000000,0*67",
     {"what": "signal", "station": "KIEL HOLTENAU", "signal": 3, "next": 4, "at": "14:27", "lat": 54.3661}),
    ("!AIVDM,1,1,,A,802R5Ph0E0bUSrGlqfh20008H01I8aT1rJR`hbA08hah0009B6hig0H,2*0B",
     {"what": "berth", "station": "KIEL OSTUFERHAFEN", "length": 300, "depth": 12.5, "date": "07-26", "at": "14:27"}),
    ("!AIVDM,1,1,,B,803Ovrh0EP:024`@02PN04da=3V<>N0000,4*39", {"what": "area", "notice": 0, "minutes": 20, "date": "01-01"}),
    ("!AIVDM,1,1,,A,D028rqP<QNfp000000000000000,2*0C", {"what": "slots", "count": 5, "minutes": 7}),
    ("!AIVDM,1,1,,B,:6TMCD1GOS60,0*5B", {"what": "time_q", "dest_mmsi": 366972000}),
    ("!AIVDM,1,1,,A,702R5`hwCjq8,0*6B", {"what": "ack", "dest_mmsi": 265538450}),
    ("!AIVDM,1,1,,A,85Mwp`1Kf3aCnsNvBWLi=wQuNhA5t43N`5nCuI=p<IBfVqnMgPGs,0*47", {"what": "binary", "dac": 366, "fi": 56}),
    ("!AIVDM,1,1,,A,A0476BQ>J8`<h2JpH:4P0?j@2mTEw8`=DP1DEnqvj0,0*79", {"what": "dgnss", "lat": 34.30333}),
])
def test_public_samples(line, want):
    m = Assembler().feed(line)
    assert {k: m.get(k) for k in want} == want


def test_aton_state():
    m = decode_bits(aton(off=1, status=0b11100110))
    assert m["off"] is True and m["light"] == 3 and aton_bad(m)
    m = decode_bits(aton(status=0b11110010))
    assert m["off"] is False and m["light"] == 1 and m["racon"] == 2 and not aton_bad(m)
    assert decode_bits(aton(off=1, sec=60))["off"] is None            # aikaleima ei kelpaa: tieto ei ole pätevä
    assert decode_bits(aton(off=1, aid=6))["off"] is None             # kiinteä loisto ei ajaudu
    assert decode_bits(aton(off=1, virtual=1))["off"] is None
    assert aton_bad(decode_bits(aton(status=0b11100001)))
    assert not aton_bad(decode_bits(aton(status=0b00000111)))         # vain sivun 7 bitit ovat tilatietoa
    assert decode_bits(aton(name="A" * 20, ext="BCD"))["name"] == "A" * 20 + "BCD"
    assert decode_bits(aton()[:150])["kind"] == "aton"                # katkennut viesti ei kaada purkua


def env(kind, data, site=5):
    return b(kind, 4) + b(28, 5) + b(9, 5) + b(20, 6) + b(site, 7) + data.ljust(85, "0")


def test_environment_message_by_station():
    """FI 26: anturitiedot kootaan asemittain."""
    p = head(8, 2300050) + "00" + b(1, 10) + b(26, 6)
    m = decode_bits(p + env(1, txt("HARMAJA", 14)) + env(0, ll(60.1, 24.97)) + env(2, b(20, 7) + b(122, 7) + b(220, 9) + b(360, 9))
                    + env(9, b(-35, 11) + b(0, 5) + b(108, 8) + b(501, 10) + "000" + b(209, 9)) + env(7, "0" * 30 + b(110, 10) + "0" * 10 + b(12, 8) + b(5, 6) + b(210, 9)))
    assert (m["what"], m["station"], m["lat"], m["wind"], m["wdir"], m["temp"], m["press"]) == ("met", "HARMAJA", 60.1, 20, 220, -3.5, 1008)
    assert "gust" not in m and m["water"] == 1.0 and m["wave"] == 1.2 and m["vis"] == 10.8
    f = feed()
    f.feed_nmea(nmea(p + env(1, txt("A")) + env(1, txt("B"), site=6)), now=100)
    f.feed_nmea(nmea(p + env(2, b(20, 7) + b(25, 7) + b(90, 9) + b(90, 9))), now=200)       # täydentää samaa asemaa
    rows = {x["data"]["station"]: x for x in f.other_list()}
    assert set(rows) == {"A", "B"} and rows["A"]["data"]["wind"] == 20 and rows["A"]["n"] == 2 and rows["B"]["time"] == 100


def test_area_text_and_persons():
    p = head(8, 2300050) + "00" + b(1, 10) + b(22, 6) + b(1, 10) + b(7, 7) + b(12, 4) + b(28, 5) + b(10, 5) + b(0, 6) + b(262143, 18)
    circle = b(0, 3) + b(0, 2) + ll(60.0, 25.0, 25, 60000) + b(4, 3) + b(500, 12) + "0" * 18
    m = decode_bits(p + circle + b(5, 3) + txt("DIVING WORK", 14))
    assert (m["what"], m["text"], m["lat"], m["date"], m.get("minutes")) == ("area", "DIVING WORK", 60.0, "12-28", None)
    m = decode_bits(head(6, 230000001) + "00" + b(2300050, 30) + "00" + b(1, 10) + b(16, 6) + b(12, 13) + "000")
    assert (m["what"], m["count"], m["dest_mmsi"]) == ("persons", 12, 2300050)


def test_feed_keeps_atons_and_others():
    f = feed()
    heli = head(9, 111230001) + b(300, 12) + b(118, 10) + "1" + ll(60.2, 24.8) + b(850, 12) + b(20, 6) + "0" * 34
    f.feed_nmea(nmea(heli), "Tikku", now=time.time())
    f.feed_nmea(nmea(aton(off=1)), now=1000)
    f.feed_nmea(nmea(aton()), now=1180)                              # palasi paikalleen
    for k in range(3):
        f.feed_nmea(nmea(head(20, 2300050) + "00" + b(200, 12) + b(5, 4) + b(7, 3) + b(750, 11)), now=1000 + k)
    s = next(x for x in f.ship_list() if x["mmsi"] == 111230001)
    assert (s["group"], s["alt"], s["sog"], s["rf"]) == ("sar", 300, 118, True)
    a, = f.aton_list()
    assert (a["name"], a["n"], a["off"], a["bad"], a["time"]) == ("POIJU", 2, False, False, 1180)
    o, = f.other_list()
    assert (o["what"], o["n"], o["kind"], o["data"]) == ("slots", 3, "coast", {"count": 5, "minutes": 7})
    rf = f.snapshot()["rf"]
    assert rf["kinds"] == {"sar": 1, "aton": 2, "other": 3} and rf["atons"] == 1 and rf["aton_bad"] == 0
    json.dumps([f.snapshot(), f.aton_list(), f.other_list()])
    f.prune()
    assert not f.rf_atons and not f.rf_other and f.rf_ships           # vanhat pois, tuore helikopteri jää
    now = time.time()
    f.feed_nmea(nmea(aton()), now=now - RF_KEEP + 60)
    f.prune()
    assert len(f.rf_atons) == 1


def test_other_rows_are_limited():
    f = feed()
    for k in range(OTHER_MAX + 20):
        f.feed_nmea(nmea(head(10, 230000000 + k) + "00" + b(2300050, 30) + "00"), now=1000 + k)
    assert len(f.rf_other) == OTHER_MAX and min(x["time"] for x in f.rf_other.values()) == 1020


def test_distress_transmitter_is_shown_in_every_filter():
    f = feed()
    pos = head(1, 970123456) + b(14, 4) + b(128, 8) + b(0, 10) + "1" + ll(60.0, 25.0) + b(3600, 12) + b(511, 9) + b(30, 6) + "0" * 25
    f.feed_nmea(nmea(pos), now=time.time())
    s, = f.ship_list()
    assert s["group"] == "sart" and s["nav"] == 14
    js = (STATIC / "js" / "10-kartat.js").read_text("utf-8")
    assert 'AIS_ALWAYS = ["sar", "sart"]' in js and "14: \"hätälähetys käynnissä\"" in js


def test_setting_for_the_map():
    assert normalize_ais({"atons": False}, DEFAULT_AIS)["atons"] is False
    assert normalize_ais({}, {"enabled": True})["atons"] is True      # vanhat asetukset


def test_every_kind_has_a_name_and_place():
    js = (STATIC / "js" / "02-valvonta.js").read_text("utf-8")
    names = set(re.findall(r"(\w+): \"", js[js.index("const AIS_OTHER"):js.index("const AIS_SIGNAL")]))
    assert names == set(OTHER_ORDER)
    src = (Path(sdr.__file__).parent / "aisasm.py").read_text("utf-8") + (Path(sdr.__file__).parent / "aisdec.py").read_text("utf-8")
    used = set(re.findall(r'"what": "(\w+)"', src)) | set(re.findall(r'what="(\w+)"', src)) | set(re.findall(r'\d+: "(\w+)"', src))
    assert used <= names, used - names


def test_simulated_messages():
    spec = importlib.util.spec_from_file_location("make_signals", ROOT / "tools" / "sdrtest" / "make_signals.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    heli, ok, bad, met, slots = [decode_bits("".join(map(str, x))) for x in m.ais_more()]
    assert heli["kind"] == "sar" and (ok["off"], ok["light"], bad["off"], bad["light"]) == (None, 1, True, 3)
    assert (met["wind"], met["temp"], met["level"], met["wave"], met["vis"], met["press"], met["water"]) == (16, -3.5, 0.35, 1.2, 5.4, 1008, 0.8)
    base = decode_bits("".join(map(str, m.ais_texts()[-1])))
    assert (base["what"], base["at"], base["lat"]) == ("base", "09:30:15", 60.155) and slots["count"] == 5
