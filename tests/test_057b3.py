"""0.57.0b3: APRS-kartalta puuttuneet asemat ja objektit: yli 6 merkin kutsut (DMR-toistin OH2DMRH), pieni SSID, verkon objektit ja sijainti tekstin perässä."""
import shutil
import time
from types import SimpleNamespace as NS

import pytest
from bmmonitor import hamcall, station
from bmmonitor.aprsrx import DEFAULT_APRSRX, AprsRx, encode_ax25, normalize_aprsrx, parse_ax25, parse_position, parse_symbol, parse_third_party, valid_source

POS = "!6012.11N/02456.00Er"


@pytest.fixture
def rx(tmp_path):
    mon = NS(cfg={"aprsrx": normalize_aprsrx({"enabled": True, "is_km": 100}, DEFAULT_APRSRX), "services": {"location": {"lat": 60.2, "lon": 24.9}}, "messaging": {}},
             touch=lambda: None, hub=None, watcher=NS(seq=0, alerts=[]))
    r = AprsRx(mon, tmp_path / "rx.sqlite")
    yield r
    r.db.close()


def heard(rx, info, src="OH2IGT"):
    rx.handle_frame(encode_ax25(src, "APRS", [], info.encode()), time.time() - 60, "r1")
    rx._commit()


def names(rx, layer, **kw):
    return sorted(i["name"] for i in rx.extra(layer, "24h", None, **kw)["items"])


@pytest.mark.parametrize("call", ["OH2DMRH", "OH2DTC-D", "DB0SDA-DP", "OH2ABC-i", "OH2ABCDEF", "OH2ABC"])
def test_network_callsigns_up_to_nine_characters(rx, call):
    assert valid_source(call) and parse_third_party(f"}}{call}>APBM1S,TCPIP,OH2IGT*:{POS}".encode())["src"] == call
    heard(rx, f"}}{call}>APBM1S,TCPIP,OH2IGT*:{POS}434.5750MHz")
    rx.handle_is_line(f"{call}>APBM1S,TCPIP*,qAS,OH2BMG:{POS}")
    rx._commit()
    assert names(rx, "gate") == [call] and names(rx, "is") == [call]
    c = rx.follow.card(call, "24h", None)
    assert c["ok"] and c["sym"] == "/r" and c["info"]["comment"].startswith("434.5750")


def test_too_long_or_not_a_callsign(rx):
    for call in ("OH2ABCDEFG", "OH2DMRH-10", "OH2DMRHX-1", "WIDE2-1", "TCPIP", "oh2abc", "OH2ABC-abc", "TOISTIN"):
        assert not valid_source(call), call
        rx.handle_is_line(f"{call}>APBM1S,TCPIP*,qAS,OH2BMG:{POS}")
    rx._commit()
    assert names(rx, "is") == []


def test_object_sent_by_a_long_callsign(rx):
    heard(rx, "}OH2DMRH>APBM1S,TCPIP,OH2IGT*:;OH2DMRH  *111111z6012.11N/02456.00ErPasila")
    o = rx.extra("obj", "24h", None)["items"]
    assert [(x["name"], x["data"]["src"], x["reporter"], x["data"]["comment"]) for x in o] == [("OH2DMRH", "OH2DMRH", "OH2IGT", "Pasila")]


def test_objects_from_the_network_are_on_the_network_layer(rx):
    for ln in ("OH2OBS>APRS,TCPIP*,qAC,T2FIN:;433.575-H*111111z6013.40N/02457.60ErToistin", "OH2OBS>APRS,TCPIP*,qAC,T2FIN:;POISTETTU_111111z6013.40N/02454.60Er",
               "POISTETTU>APRS,TCPIP*,qAC,T2FIN:" + POS, "OH2NET>APRS,TCPIP*,qAC,T2FIN:" + POS):
        rx.handle_is_line(ln)
    rx._commit()
    it = {x["name"]: x for x in rx.extra("is", "24h", None)["items"]}
    assert sorted(it) == ["433.575-H", "OH2NET"] and it["433.575-H"]["obj"] and "obj" not in it["OH2NET"] and it["433.575-H"]["data"]["src"] == "OH2OBS"
    assert names(rx, "obj") == [] and names(rx, "is", mode="direct") == []          # oman radion objektit omalla tasollaan; rajattuna verkko on piilossa


def test_position_after_text_and_lower_case_hemisphere():
    p = lambda s: (parse_position("APRS", s.encode()), parse_symbol("APRS", s.encode()))      # noqa: E731
    assert p("TheNet X-1J4 (OH2X)!6012.00N/02456.00E#") == ((60.2, 24.93333), "/#")
    assert p("!6012.00n/02456.00e>") == ((60.2, 24.93333), "/>") and p("!3349.00s/11700.00w>")[0] == (-33.81667, -117.0)
    for s in (">Hei!6012.00N/02456.00E#", ":OH2ABC   :hei!6012.00N/02456.00E#", "T#001,1!6012.00N/02456.00E#", "Moi! Terveisin", "x" * 41 + "!6012.00N/02456.00E#"):
        assert p(s) == (None, None), s


def test_igate_rules_do_not_change():
    """Kartta näyttää enemmän, mutta iGate ei: liian pitkä tai muu kuin radioamatöörikutsu ei kulje radion ja verkon välillä."""
    assert hamcall.check("OH2DMRH") and hamcall.check("Q5VAN-7") and not hamcall.check("OH2ABC-7")
    f = parse_ax25(encode_ax25("OH2IGT", "APRS", [], b"}OH2DMRH>APRS,OH2XYZ*:" + POS.encode()))
    assert station.gate_packet(f, "OH2BEA-3") is None and station.is_rf_packet("OH2DMRH>APRS,TCPIP*::OH2ABC-7 :hei", "OH2BEA-3") is None


@pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
def test_page_uses_the_network_objects():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "bmmonitor" / "static" / "js" / "10-kartat.js").read_text("utf-8")
    assert "st.obj ? objPopup(st)" in js and 'covGateData.filter(g => g.kind === "wx"' in js
