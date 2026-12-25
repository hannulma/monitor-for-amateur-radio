"""0.51.0b3: APRS-kartan suodatin koskee kaikkia APRS-tasoja (sääasemat, objektit, APRS-IS), ja oman radion havainto voittaa verkon."""
import time
from types import SimpleNamespace as NS

import pytest
from bmmonitor.aprsrx import DEFAULT_APRSRX, AprsRx, encode_ax25, heard_cond, normalize_aprsrx
from bmmonitor.i18n import set_lang

WX = "220/004g005t0{}h85b10115"
POS = "60{:02d}.00N{}025{:02d}.00E{}"


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


def _p(a, b, sym="/-"):
    return POS.format(a, sym[0], b, sym[1])


@pytest.fixture
def rx(tmp_path):
    cfg = normalize_aprsrx({"enabled": True, "is_km": 100}, DEFAULT_APRSRX)
    mon = NS(cfg={"aprsrx": cfg, "services": {"location": {"lat": 60.2, "lon": 24.9}}, "messaging": {}}, touch=lambda: None, hub=None,
             watcher=NS(seq=0, alerts=[]))
    r = AprsRx(mon, tmp_path / "rx.sqlite")
    now = time.time()

    def heard(src, path, info, radio="r1", ago=60):
        r.handle_frame(encode_ax25(src, "APRS", path, info.encode()), now - ago, radio)
    heard("OH2DIR", [], "!" + _p(10, 1))
    heard("OH2DIG", ["OH2RDK*", "WIDE2-1"], "!" + _p(11, 1), "r2")
    heard("OH2WXR", [], "!" + _p(12, 1, "/_") + WX.format(41))
    heard("OH2WXD", ["OH2RDK*"], "!" + _p(13, 1, "/_") + WX.format(30))
    heard("OH2DIR", [], ";OBJ-DIR  *111111z" + _p(14, 1, "/r") + "145.600")
    heard("OH2DIG", ["OH2RDK*"], ";OBJ-DIGI *111111z" + _p(15, 1, "/r") + "145.700", "r2")
    heard("OH2IGT", [], "}OH9GAT-9>APRS,TCPIP,OH2IGT*:!" + _p(16, 1, "/>") + "moi")
    heard("OH2IGT", [], "}OH9GAT-9>APRS,TCPIP,OH2IGT*:;OBJ-GATE *111111z" + _p(17, 1, "/r"))
    for ln in ("OH2NET>APRS,TCPIP*,qAC,T2FIN:!" + _p(20, 1), "OH2WXN>APRS,TCPIP*,qAC,T2FIN:!" + _p(21, 1, "/_") + WX.format(33),
               "OH2WXR>APRS,TCPIP*,qAC,T2FIN:!" + _p(12, 1, "/_") + WX.format(43)):
        r.handle_is_line(ln)
    r._commit()
    yield r
    r.db.close()


def _names(rx, layer, **kw):
    return sorted(i["name"] for i in rx.extra(layer, "24h", None, **kw)["items"])


def test_filter_condition():
    assert heard_cond("all", None, None) == ("", [])
    assert heard_cond("direct", None, "r1") == (" AND direct = 1 AND instr(radios, ?) > 0", [",r1,"])
    assert heard_cond("digi", "OH2RDK", None) == (" AND direct = 0 AND via = ?", ["OH2RDK"])


def test_everything_without_a_filter(rx):
    assert _names(rx, "wx") == ["OH2WXD", "OH2WXN", "OH2WXR"] and _names(rx, "is") == ["OH2NET", "OH2WXN", "OH2WXR"]
    assert _names(rx, "obj") == ["OBJ-DIGI", "OBJ-DIR", "OBJ-GATE"] and _names(rx, "gate") == ["OH9GAT-9"]


def test_filter_leaves_only_what_the_radio_heard(rx):
    for kw, wx, obj in (({"mode": "direct"}, ["OH2WXR"], ["OBJ-DIR"]), ({"mode": "digi"}, ["OH2WXD"], ["OBJ-DIGI"]),
                        ({"via": "OH2RDK"}, ["OH2WXD"], ["OBJ-DIGI"]), ({"via": "OH2XYZ"}, [], []),
                        ({"radio": "r1"}, ["OH2WXD", "OH2WXR"], ["OBJ-DIR"]), ({"radio": "r2"}, [], ["OBJ-DIGI"]),
                        ({"radio": "r2", "mode": "direct"}, [], [])):
        assert _names(rx, "wx", **kw) == wx and _names(rx, "obj", **kw) == obj, kw
        assert _names(rx, "is", **kw) == [] and _names(rx, "gate", **kw) == [], kw


def test_station_heard_both_ways(rx):
    """Uusin säätieto voi tulla verkosta, mutta asema on silti radiolla kuultu; suodatettuna näkyy radiolta kuultu tieto."""
    w = next(i for i in rx.extra("wx", "24h", None)["items"] if i["name"] == "OH2WXR")
    assert w["source"] == "is" and w["rf"]["direct"] is True and w["data"]["temp"] == 6.1
    w = rx.extra("wx", "24h", None, mode="direct")["items"][0]
    assert w["source"] == "rf" and "rf" not in w and w["data"]["temp"] == 5.0
    assert "rf" not in next(i for i in rx.extra("wx", "24h", None)["items"] if i["name"] == "OH2WXN")


def test_object_heard_in_both_ways_passes_both_filters(rx):
    """Viimeisin kuuleminen digin kautta ei piilota objektia, joka on kuultu myös suoraan."""
    rx.handle_frame(encode_ax25("OH2DIR", "APRS", ["OH2RDK*"], (";OBJ-DIR  *111111z" + _p(14, 1, "/r")).encode()), time.time(), "r1")
    rx._commit()
    assert "OBJ-DIR" in _names(rx, "obj", mode="direct") and "OBJ-DIR" in _names(rx, "obj", mode="digi")


def test_objects_from_older_versions(rx):
    """Ennen 0.51:tä tallennetuissa paketeissa ei ole objektin nimeä: käytetään viimeisimmän kuulemisen tapaa."""
    rx.db.execute("UPDATE packets SET obj = NULL")
    rx._commit()
    assert _names(rx, "obj", mode="direct") == ["OBJ-DIR"] and _names(rx, "obj", mode="digi") == ["OBJ-DIGI"]
    assert _names(rx, "obj", via="OH2RDK") == ["OBJ-DIGI"] and _names(rx, "obj", radio="r2") == ["OBJ-DIGI"]


def test_trail_follows_the_filter(rx):
    now = time.time()
    for ago, path, lat in ((50, [], 30), (40, ["OH2RDK*"], 40), (30, [], 31)):
        rx.handle_frame(encode_ax25("OH2MOB-9", "APRS", path, ("!" + _p(lat, 1, "/>")).encode()), now - ago, "r1")
    rx._commit()

    def trail(mode):
        st = next(s for s in rx.stations("24h", mode, None, None, 60)["stations"] if s["call"] == "OH2MOB-9")
        return [round(p[0], 2) for p in st.get("trail", [])]
    assert trail("all") == [60.5, 60.67, 60.52] and trail("direct") == [60.5, 60.52]
