"""0.50: Kuulunko minä? – kuka on kuullut omat lähetykset."""
import asyncio
import json
import time
from types import SimpleNamespace as NS

import pytest

from bmmonitor.aprsrx import encode_ax25, parse_ax25
from bmmonitor.heardme import HeardMe, digis_of, kind_of, packet_key, quality
from bmmonitor.i18n import set_lang

POS = "!6010.00N/02456.00E-Testi"


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


def _mon(tmp_path, **cfg):
    c = {"messaging": {"login": "OH2BEA-3"}, "aprsrx": {"enabled": True, "beacon": {"enabled": True, "route": "rf", "path": "WIDE1-1,WIDE2-1"}},
         "services": {"location": {"lat": 60.17, "lon": 24.94}}, "propagation": {"enabled": True}, **cfg}
    m = NS(cfg=c, qso=NS(my_call=lambda: "OH2BEA"), station=NS(beacon_call=lambda: "OH2BEA-10"), status={"connected": True},
           hub=NS(aprs=NS(connected=True), watch_bases=lambda: {"OH2BEA"}), tg_name=lambda t: "Finland" if t == 244 else "",
           prop=NS(spots=[], my_call=lambda: "OH2BEA"), openspot=NS(snapshot=lambda: {"devices": []}))
    m.aprsrx = NS(snapshot=lambda: {"radios": [{"active": True}]}, db_path=tmp_path / "aprs.sqlite")
    m.heardme = HeardMe(m, tmp_path / "heardme.json")
    return m


def _rf(src, path, info=POS, dest="APZMFA"):
    return parse_ax25(encode_ax25(src, dest, path, info.encode()))


def test_paths_and_kinds():
    y, n = True, False
    assert digis_of([("WIDE1-1", n), ("WIDE2-1", n)]) == []
    assert digis_of([("OH2RDK-7", y), ("WIDE1", y), ("OH2RCH", y), ("WIDE2", y)]) == ["OH2RDK-7", "OH2RCH"]
    assert digis_of([("OH2RDK-7", n), ("WIDE1", y), ("WIDE2-1", n)]) == ["OH2RDK-7"]          # verkossa vain viimeinen on merkitty
    assert digis_of([("WIDE1", y), ("WIDE2-1", n)]) == ["?"]                                  # digi ei lisännyt kutsuaan
    assert digis_of([("OH2RUC", y), ("DMR", y)]) == ["OH2RUC"]
    assert [kind_of(x) for x in ("!6010", "`abc", ":OH2ABC   :hei", ">QRV", "}OH2", "", "?")] == ["pos", "pos", "msg", "status", "gate", "other", "other"]
    assert packet_key("APZMFA-1", "=60ä10 \x1c") == packet_key("APZMFA", "=60\ufffd10")          # merkistöt ja lopun välit eivät haittaa
    assert quality({"rssi": -70, "ber": 0.3, "loss": 0}) == "good" and quality({"rssi": None, "ber": 3.0}) == "fair"
    assert quality({"rssi": -110, "ber": 6.0}) == "poor" and quality({"rssi": None, "ber": None, "loss": None}) == ""


def test_one_transmission_many_copies(tmp_path):
    m = _mon(tmp_path)
    h, t = m.heardme, time.time() - 600
    h.on_tx("OH2BEA-10", "APZMFA", POS.encode(), t)
    h.on_rf(_rf("OH2BEA-10", ["OH2RCH*", "WIDE2-1"]), None, t + 1)
    h.on_rf(_rf("OH2BEA-10", ["OH2RCH*", "OH2RDK*", "WIDE2*"]), None, t + 3)
    h.on_is_line(f"OH2BEA-10>APZMFA,WIDE1-1,WIDE2-1,qAR,OH2XYZ-10:{POS}", t + 4)
    assert len(h.tx) == 1
    e = h.tx[0]
    assert e["digis"] == ["OH2RCH", "OH2RDK"] and e["first"] == ["OH2RCH"] and e["gate"] == "OH2XYZ-10" and e["gd"] and e["app"]
    h.pos.update({"OH2RCH": [60.4, 25.0, t], "OH2XYZ-10": [60.2, 24.5, t]})
    a = h.build()["aprs"]
    who = {w["call"]: w for w in a["who"]}
    assert a["st"] == "ok" and a["stations"][0]["code"] == "ok" and a["stations"][0]["heard"] == a["stations"][0]["n"] == 1
    assert who["OH2RCH"]["direct"] == 1 and who["OH2RDK"]["direct"] == 0 and who["OH2RDK"]["n"] == 1
    assert 25 < who["OH2RCH"]["km"] < 27 and who["OH2XYZ-10"]["gate"] and a["far"]["call"] == "OH2RCH"
    # sama sisältö myöhemmin = uusi lähetys
    h.on_rf(_rf("OH2BEA-10", ["OH2RCH*", "WIDE2-1"]), None, t + 300)
    assert len(h.tx) == 2


def test_only_own_transmissions(tmp_path):
    m = _mon(tmp_path)
    h, t = m.heardme, time.time() - 600
    h.on_rf(_rf("OH2ABC-9", ["OH2RCH*"]), (60.0, 24.0), t)
    h.on_is_line(f"OH2ABC-9>APZMFA,qAR,OH2XYZ-10:{POS}", t)
    h.on_is_line(f"OH2BEAX>APZMFA,qAR,OH2XYZ-10:{POS}", t)
    h.on_is_line("# aprsc 2.1", t)
    h.on_is_line("", t)
    h.on_tx("OH2ABC", "APZMFA", b">hei", t)
    assert not h.tx
    # suoraan verkkoon lähetetty paketti ei kerro radiosta mitään
    h.on_is_line(f"OH2BEA-5>APRS,TCPIP*,qAC,T2FINLAND:{POS}", t)
    assert not h.tx and h.build()["st"] == "none"


def test_nobody_heard_and_reasons(tmp_path):
    m = _mon(tmp_path)
    m.cfg["aprsrx"]["beacon"].update(route="both", path="")
    h, t = m.heardme, time.time() - 5000
    for i in range(4):
        h.on_tx("OH2BEA-10", "APZMFA", POS.encode(), t + i * 1000)
        h.on_net("OH2BEA-10", "APZMFA", POS, t + i * 1000)
    a = h.build()["aprs"]
    assert a["st"] == "warn" and a["stations"][0]["code"] == "none" and a["stations"][0]["n"] == 4
    assert a["hints"] == ["both", "nopath"]
    m.hub.aprs.connected = False
    assert "nois" in h.build()["aprs"]["hints"]
    # oma vastaanotin tai oma iGate ei ole todiste muista
    h.on_rf(_rf("OH2BEA-7", []), None, t + 100)
    h.on_own_gate(_rf("OH2BEA-7", []), t + 101)
    s = {x["call"]: x for x in h.build()["aprs"]["stations"]}
    assert s["OH2BEA-7"]["code"] == "self" and "owngate" in h.build()["aprs"]["hints"]
    # oma digi toisti: ei todiste, mutta toinen digi sen jälkeen on
    h.on_rf(_rf("OH2BEA-7", ["OH2BEA-10*", "WIDE2-1"]), None, t + 102)
    assert not h.ext(h._find("OH2BEA-7", packet_key("APZMFA", POS), t + 103))
    h.on_rf(_rf("OH2BEA-7", ["WIDE1*", "WIDE2-1"]), None, t + 104)
    assert h.ext(h._find("OH2BEA-7", packet_key("APZMFA", POS), t + 105)) and "anon" in h.build()["aprs"]["hints"]


def test_two_own_radios(tmp_path):
    """Oma majakka toisella omalla radiolla ja oman digin toistona: vain oma asema on kuullut."""
    m = _mon(tmp_path)
    h, t = m.heardme, time.time() - 600
    h.on_tx("OH2BEA-10", "APZMFA", POS.encode(), t)
    for dt in (0.3, 0.9):                                                  # kaksi omaa vastaanotinta, sama paketti
        h.on_rf(_rf("OH2BEA-10", ["WIDE2-1"]), None, t + dt)
        h.on_own_gate(_rf("OH2BEA-10", ["WIDE2-1"]), t + dt)
    h.on_rf(_rf("OH2BEA-7", ["OH2BEA-10*", "WIDE2-1"]), None, t)
    a = h.build()["aprs"]
    assert len(h.tx) == 2 and {s["code"] for s in a["stations"]} == {"self"} and a["st"] == "warn"
    assert [w["call"] for w in a["who"]] == ["OH2BEA-10"] and a["who"][0]["own"] and a["far"] is None


def test_fresh_and_lately(tmp_path):
    m = _mon(tmp_path)
    h, now = m.heardme, time.time()
    h.on_tx("OH2BEA-10", "APZMFA", POS.encode(), now - 5)
    b = h.build()
    assert b["st"] == "wait" and b["aprs"]["stations"][0]["code"] == "wait" and b["aprs"]["rows"][0]["fresh"]
    h.tx.clear()
    for i, heard in enumerate([True, True, False, False, False]):
        t = now - 6000 + i * 1000
        h.on_tx("OH2BEA-10", "APZMFA", POS.encode(), t)
        if heard:
            h.on_rf(_rf("OH2BEA-10", ["OH2RCH*"]), None, t + 1)
    s = h.build()["aprs"]["stations"][0]
    assert s["code"] == "lately" and s["heard"] == 2 and s["n"] == 5 and s["last"]["digis"] == ["OH2RCH"]


def test_positions_of_listeners(tmp_path):
    m = _mon(tmp_path)
    h, now = m.heardme, time.time()
    h.on_is_line(f"OH2BEA-7>APZMFA,OH2RCH*,WIDE2-1,qAO,OH2XYZ-10:{POS}", now - 100)
    assert h.is_filter(now) == "b/OH2RCH/OH2XYZ-10"                       # vain sijaintia vailla olevat, ei muita
    h.on_is_line("OH2XYZ-10>APRS,TCPIP*,qAC,T2FIN:!6012.00N/02430.00E&iGate", now)
    h.on_rf(_rf("OH2RCH", []), (60.4, 25.0), now)
    assert h.is_filter(now) == "" and abs(h.pos["OH2XYZ-10"][0] - 60.2) < 0.001
    assert not any(e["src"] != "OH2BEA-7" for e in h.tx)
    m.hub.watch_bases = lambda: {"OH2ABC"}                                # oma kutsu puuttuu muusta suodattimesta
    assert h.is_filter(now) == "b/OH2BEA*"


def test_dmr(tmp_path):
    m = _mon(tmp_path)
    h, t = m.heardme, int(time.time()) - 900
    base = {"SessionID": "a1", "SourceCall": "OH2BEA", "SourceID": 2442100, "DestinationID": 244, "CallTypes": ["Voice", "Group"], "LinkCall": "OH2RUC", "Start": t}
    h.on_dmr({**base, "Stop": 0, "Event": "Session-Start"})
    h.on_dmr({**base, "Stop": t + 12, "RSSI": -71, "BER": 0.004, "TotalCount": 200, "LossCount": 0, "Event": "Session-Stop"})
    h.on_dmr({**base, "SessionID": "b", "SourceCall": "OH2ABC", "SourceID": 2440001, "Stop": t + 5})
    d = h.build()["dmr"]
    assert d["n"] == 1 and d["st"] == "ok" and d["q"] == "good" and h.ids == {2442100}
    assert {k: d["last"][k] for k in ("tg", "tg_name", "via", "dur", "rssi", "ber")} == \
        {"tg": 244, "tg_name": "Finland", "via": "OH2RUC", "dur": 12.0, "rssi": -71, "ber": 0.4}
    # yksi viesti on monta datatapahtumaa; BrandMeisterin välittämä sijainti APRS-IS:ssä kuuluu DMR-osioon
    for i in range(4):
        h.on_dmr({**base, "SessionID": f"d{i}", "CallTypes": ["Data", "Private"], "DestinationID": 262993, "Start": t + 60 + i, "Stop": t + 61 + i}, True)
    h.on_is_line("OH2BEA-8>APBM1D,OH2RUC,DMR*,qAR,OH2RUC:=6010.00N/02456.00E[Marko", t + 100)
    d = h.build()["dmr"]
    assert [r["k"] for r in d["rows"]] == ["pos", "data", "voice"] and not h.tx and d["last"]["k"] == "voice"


def test_dmr_openspot_fills_signal(tmp_path):
    m = _mon(tmp_path)
    h, t = m.heardme, int(time.time()) - 900
    h.on_dmr({"SessionID": "a", "SourceCall": "OH2BEA", "SourceID": 2442100, "DestinationID": 244, "CallTypes": ["Voice", "Group"], "Start": t, "Stop": t + 8})
    assert h.build()["dmr"]["last"]["q"] == ""
    m.openspot.snapshot = lambda: {"devices": [{"calls": [
        {"t": t + 1, "src": "2440001", "from_modem": True, "data": False, "rssi": -50, "ber": 0.1, "loss": 0},
        {"t": t + 2, "src": "2442100", "from_modem": True, "data": False, "rssi": -68, "ber": 7.0, "loss": 0}]}]}
    d = h.build()["dmr"]
    assert d["last"]["ber"] == 7.0 and d["last"]["osp"] and d["st"] == "warn"
    assert h.dmr[0]["ber"] is None                                        # muistissa oleva rivi ei muutu


def test_hf(tmp_path):
    m = _mon(tmp_path)
    now = time.time()
    sp = lambda sc, rc, b, km, rp, t: {"sc": sc, "rc": rc, "b": b, "km": km, "rp": rp, "t": now - t, "md": "FT8"}
    m.prop.spots = [sp("OH2BEA/P", "K1ABC", "20m", 6600, -12, 100), sp("OH2BEA", "DL1XYZ", "20m", 1500, 3, 50), sp("OH2ABC", "VK2DEF", "20m", 15000, 1, 10),
                    sp("OH2BEA", "K1ABC", "40m", 6600, -20, 30), sp("OH2BEA", "JA1AAA", "15m", 7800, -20, 7 * 3600)]
    h = m.heardme.build()["hf"]
    assert h["st"] == "ok" and h["n"] == 2 and h["far"]["call"] == "K1ABC" and h["last"]["b"] == "40m"
    b = {x["b"]: x for x in h["bands"]}
    assert set(b) == {"20m", "40m"} and b["20m"]["rx"] == 2 and b["20m"]["best"] == 3 and b["20m"]["call"] == "K1ABC"
    json.dumps(h)
    m.cfg["propagation"]["enabled"] = False
    assert m.heardme.build()["hf"]["st"] == "off"


def test_saved_and_broken_file(tmp_path):
    m = _mon(tmp_path)
    h, now = m.heardme, time.time()
    h.on_tx("OH2BEA-10", "APZMFA", POS.encode(), now - 8 * 86400)
    h.on_tx("OH2BEA-10", "APZMFA", POS.encode(), now - 100)
    h.on_rf(_rf("OH2BEA-10", ["OH2RCH*"]), None, now - 99)
    h.save(force=True)
    h2 = HeardMe(m, tmp_path / "heardme.json")
    assert len(h2.tx) == 1 and h2.tx[0]["digis"] == ["OH2RCH"] and h2.build()["aprs"]["st"] == "ok" and "OH2RCH" in h2._care
    for bad in ("{", "[]", '{"aprs": [{"t": 9999999999}]}', '{"pos": {"A": [1]}}', '{"dmr": 5}'):
        (tmp_path / "heardme.json").write_text(bad, "utf-8")
        assert not HeardMe(m, tmp_path / "heardme.json").tx


def test_no_callsign(tmp_path):
    m = _mon(tmp_path, messaging={})
    m.qso.my_call, m.station.beacon_call = (lambda: ""), (lambda: "")
    m.heardme.on_is_line(f"OH2BEA-7>APZMFA,qAR,OH2XYZ-10:{POS}")
    b = m.heardme.build()
    assert b["st"] == "nocall" and not m.heardme.tx and m.heardme.is_filter() == ""


def test_api_and_hooks(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer
    from bmmonitor.app import Monitor, make_app

    async def go():
        cfg = tmp_path / "config.json"
        cfg.write_text(json.dumps({"log": {"my_call": "OH2BEA"}, "messaging": {"login": "OH2BEA-3"}}), "utf-8")
        mon = Monitor(cfg)
        sent = []
        mon.aprsrx.tx_link = lambda: NS(transmit=sent.append)
        mon.aprsrx.transmit("OH2BEA-10", "APZMFA", ["WIDE2-1"], POS.encode())
        mon.aprsrx.transmit("OH2ABC", "APZMFA", ["OH2BEA-10*"], POS.encode())              # täydentävä toisto ei ole oma lähetys
        assert len(sent) == 2 and [e["src"] for e in mon.heardme.tx] == ["OH2BEA-10"]
        mon.aprsrx.handle_frame(encode_ax25("OH2RCH", "APZMFA", [], b"!6024.00N/02500.00E#digi"))
        mon.aprsrx.handle_frame(encode_ax25("OH2BEA-10", "APZMFA", ["OH2RCH*"], POS.encode()))
        mon.hub.aprs._handle_line(f"OH2BEA-10>APZMFA,OH2RCH*,qAR,OH2XYZ-10:{POS}", "OH2BEA-3")
        mon.handle_payload({"SessionID": "x", "SourceCall": "OH2BEA", "SourceID": 2442100, "DestinationID": 244, "CallTypes": ["Voice", "Group"],
                            "LinkCall": "OH2RUC", "Start": int(time.time()) - 5, "Stop": int(time.time()), "Event": "Session-Stop"})
        mon.aprsrx._commit()
        await mon.heardme.fill_positions()                    # OH2RCH kuultiin radiolla: sijainti omista tiedoista
        assert "b/OH2XYZ-10" in mon.hub.aprs._filter()
        async with TestClient(TestServer(make_app(mon))) as c:
            j = await (await c.get("/api/heardme")).json()
            assert (await c.get("/api/heardme?period=roskaa")).status == 200
        assert j["ok"] and j["st"] == "ok" and j["aprs"]["rows"][0]["gate"] == "OH2XYZ-10" and j["dmr"]["n"] == 1
        assert next(w for w in j["aprs"]["who"] if w["call"] == "OH2RCH")["km"]            # sijainti ohjelman omista APRS-tiedoista
        assert set(j["aprs"]["hints"]) == {"nois", "noradio"}
        mon.aprsrx.close()
        mon.qso.close()
    asyncio.run(go())


def test_heardme_never_transmits():
    """Näkymä ei lähetä mitään: moduulissa ei ole lähetyskutsuja eikä uusia verkko-osoitteita."""
    from pathlib import Path
    import bmmonitor.heardme as H
    src = Path(H.__file__).read_text("utf-8")
    assert not any(x in src for x in (".transmit(", "queue.put", "http://", "https://", "announce(", "open_connection"))
