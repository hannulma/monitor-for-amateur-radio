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
        link = NS(transmit=sent.append)
        mon.aprsrx.routes.for_message = lambda to=None: ("vhf", link)
        mon.aprsrx.transmit("OH2BEA-10", "APZMFA", ["WIDE2-1"], POS.encode())
        mon.aprsrx.transmit_on(link, "OH2ABC", "APZMFA", ["OH2BEA-10*"], POS.encode())              # täydentävä toisto ei ole oma lähetys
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


# ---------------- kaksi radiota ----------------
def _air(src, path, info=POS, dest="APZMFA", cbit=True, cr=True):
    """Kehys kuten Direwolf sen antaa: kohteen C-bitti 1 ja lopussa CR."""
    f = bytearray(encode_ax25(src, dest, path, info.encode("latin-1") + (b"\r" if cr else b"")))
    if cbit:
        f[6] |= 0x80
    return bytes(f)


def _two_radios(tmp_path, names=("FTM-100", "FTM-310")):
    from bmmonitor.aprsrx import AprsRx
    cfg = {"aprsrx": {"enabled": True, "watch": [], "auto_digis": False, "silence_min": 60,
                      "radios": [{"id": f"r{i}", "name": n, "enabled": True, "type": "kiss_tcp"} for i, n in enumerate(names, 1)]}}
    mon = NS(cfg=cfg, touch=lambda: None)
    rx = AprsRx(mon, tmp_path / "rx.sqlite")
    links = [NS(id=r["id"], name=r["name"], status={}, can_tx=lambda: False) for r in cfg["aprsrx"]["radios"]]
    rx.links = {ln.id: ln for ln in links}
    return rx, links


def _rows(rx):
    return rx.db.execute("SELECT src, path, radios FROM packets ORDER BY rowid").fetchall()


def test_same_packet_from_direwolf_and_yaesu_text(tmp_path):
    from bmmonitor.radios import Tnc2Decoder
    rx, (dw, ya) = _two_radios(tmp_path)
    fed = []
    rx.kiss.feed = fed.append
    air = _air("OH2ABC-9", ["OH2RDK*", "WIDE2-1"])
    text = Tnc2Decoder().feed(f"OH2ABC-9>APZMFA,OH2RDK*,WIDE2-1 [12/25/26 11:00:00] <UI>:{POS}\r\n".encode())
    assert len(text) == 1 and text[0] != air                               # tavut eroavat, paketti on sama
    rx._on_frame(air, dw)
    rx._on_frame(text[0], ya)
    assert _rows(rx) == [("OH2ABC-9", "OH2RDK*,WIDE2-1", ",r1,r2,")] and rx.status["count"] == 1 and len(fed) == 1
    # sama lähetys toisen digin kautta on oma pakettinsa, samoin suoraan kuultu
    rx._on_frame(_air("OH2ABC-9", ["OH2RDK*", "OH2RCH*", "WIDE2*"]), dw)
    rx._on_frame(_air("OH2ABC-9", ["WIDE1-1", "WIDE2-1"]), ya)
    assert [r[2] for r in _rows(rx)] == [",r1,r2,", ",r1,", ",r2,"]
    # digin merkintätapa: kaikki käytetyt tai vain viimeinen merkitty
    from bmmonitor.aprsrx import dup_key
    assert dup_key(_air("OH2ABC", ["OH2RDK*", "OH2RCH*", "WIDE2"])) == dup_key(_air("OH2ABC", ["OH2RDK", "OH2RCH*", "WIDE2"], cbit=False, cr=False))
    assert dup_key(_air("OH2ABC", [], "`(1\x1cl \x1c>/")) == dup_key(_air("OH2ABC", [], "`(1l >/", cr=False))      # Mic-E:n ohjausmerkit
    assert dup_key(b"roska") == b"roska"
    rx.close()


def test_repeated_transmission_is_not_a_duplicate(tmp_path):
    rx, (a, b) = _two_radios(tmp_path)
    f = _air("OH2ABC", [])
    for ln in (a, b, a, b):                                                # kaksi lähetystä peräkkäin, molemmat radiot kuulevat kummankin
        rx._on_frame(f, ln)
    assert [r[2] for r in _rows(rx)] == [",r1,r2,", ",r1,r2,"]
    rx.recent = {k: {**v, "t": v["t"] - 11} for k, v in rx.recent.items()}
    rx._on_frame(f, b)                                                     # aikaikkuna umpeutunut
    assert len(_rows(rx)) == 3
    rx.links.pop("r2")
    rx._on_frame(f, a)
    rx._on_frame(f, a)
    assert len(_rows(rx)) == 5                                             # yksi radio: mitään ei pudoteta
    rx.close()


def test_igate_counts_packet_once(tmp_path):
    rx, (a, b) = _two_radios(tmp_path)
    gated = []
    rx.mon.station = NS(gate=lambda p, now: gated.append(p["src"]), digi=lambda p, now: None, note_rf_message=lambda *x: None,
                        is_own=lambda c: False, own_activity=lambda c: None)
    rx._on_frame(_air("OH2ABC", ["OH2RDK*"]), a)
    rx._on_frame(_air("OH2ABC", ["OH2RDK*"], cbit=False, cr=False), b)
    assert gated == ["OH2ABC"]
    rx.close()


def test_radio_filter_and_comparison(tmp_path):
    rx, (a, b) = _two_radios(tmp_path)
    home = (60.17, 24.94)
    near, far = "!6010.00N/02500.00E-", "!6040.00N/02500.00E-"
    for src, info, links in (("OH2AA", near, (a, b)), ("OH2BB", far, (a,)), ("OH2CC", near, (b,)), ("OH2DD", near, (b,))):
        for ln in links:
            rx._on_frame(_air(src, [], info), ln)
    rx._on_frame(_air("OH2AA", ["OH2RDK*"], near), b)
    rx.db.execute("INSERT INTO packets (ts, src, via, direct, path, lat, lon) VALUES (?, 'OH2OLD', 'OH2OLD', 1, '', 60.2, 24.9)", (time.time() - 3600,))
    rx._commit()
    s = rx.summary("24h", home)
    assert s["totals"]["packets"] == 6 and s["totals"]["stations"] == 5                     # vanha paketti mukana, kun valintana Kaikki
    c = {r["name"]: r for r in s["radios"]["rows"]}
    assert (c["FTM-100"]["packets"], c["FTM-100"]["stations"], c["FTM-100"]["only_calls"], c["FTM-100"]["far"]["call"]) == (2, 2, ["OH2BB"], "OH2BB")
    assert (c["FTM-310"]["packets"], c["FTM-310"]["stations"], c["FTM-310"]["only_calls"], c["FTM-310"]["only"]) == (4, 3, ["OH2CC", "OH2DD"], 3)
    assert s["radios"]["packets"] == 5
    one = rx.summary("24h", home, "r1")
    assert one["totals"]["packets"] == 2 and one["digis"] == [] and [f["call"] for f in one["far"]] == ["OH2BB", "OH2AA"]
    assert [d["call"] for d in rx.summary("24h", home, "r2")["digis"]] == ["OH2RDK"]
    assert {x["call"] for x in rx.stations("24h", "all", None, home, 0, "r1")["stations"]} == {"OH2AA", "OH2BB"}
    assert {x["call"] for x in rx.stations("24h", "all", None, home, 60, "r2")["stations"]} == {"OH2AA", "OH2CC", "OH2DD"}
    assert sum(x[2] for x in rx.cells("24h", "all", None, 5, home, "r2")["cells"]) == 4 and sum(x[2] for x in rx.cells("24h", "digi", None, 5, home, "r1")["cells"]) == 0
    json.dumps(s)
    rx.cfg["radios"].pop()
    assert rx.summary("24h", home)["radios"] is None                       # yksi radio: ei vertailua
    rx.close()


def test_comparison_starts_when_new_radio_is_added(tmp_path):
    rx, (a, b) = _two_radios(tmp_path)
    now = time.time()
    for t, src, r in ((now - 9000, "OH2AA", ",r1,"), (now - 8000, "OH2BB", ",r1,"), (now - 3000, "OH2AA", ",r1,r2,"), (now - 2000, "OH2CC", ",r1,")):
        rx.db.execute("INSERT INTO packets (ts, src, via, direct, path, radios) VALUES (?,?,?,1,'',?)", (t, src, src, r))
    rx.db.commit()
    c = rx.summary("24h", None)["radios"]
    assert abs(c["since"] - (now - 3000)) < 1 and c["packets"] == 2 and c["rows"][0]["only_calls"] == ["OH2CC"] and c["rows"][0]["far"] is None
    rx.close()


def test_radio_column_added_to_old_database(tmp_path):
    import sqlite3
    db = sqlite3.connect(tmp_path / "rx.sqlite")
    db.execute("CREATE TABLE packets (ts REAL, src TEXT, via TEXT, direct INTEGER, path TEXT, lat REAL, lon REAL)")
    db.execute("INSERT INTO packets VALUES (?, 'OH2OLD', 'OH2OLD', 1, '', 60.2, 24.9)", (time.time() - 100,))
    db.commit()
    db.close()
    rx, (a, b) = _two_radios(tmp_path)
    rx._on_frame(_air("OH2ABC", []), a)
    rx._commit()
    assert [r[2] for r in _rows(rx)] == [None, ",r1,"] and rx.summary("24h", None)["totals"]["packets"] == 2
    rx.close()


def test_radio_query_param(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer
    from bmmonitor.app import Monitor, make_app

    async def go():
        cfg = tmp_path / "config.json"
        cfg.write_text(json.dumps({"aprsrx": {"radios": [{"id": "r1", "name": "A", "type": "sim", "enabled": True}, {"id": "r2", "name": "B", "type": "sim", "enabled": True}]}}), "utf-8")
        mon = Monitor(cfg)
        mon.aprsrx.handle_frame(_air("OH2ABC", []), radio="r1")
        async with TestClient(TestServer(make_app(mon))) as c:
            async def n(path):
                return await (await c.get(path)).json()
            assert (await n("/api/aprsrx/summary?radio=r2"))["totals"]["packets"] == 0
            assert (await n("/api/aprsrx/summary?radio=r1"))["totals"]["packets"] == 1
            assert (await n("/api/aprsrx/summary?radio=x' OR 1"))["totals"]["packets"] == 1            # tuntematon = kaikki
            assert (await n("/api/aprsrx/summary"))["radios"]["rows"][0]["packets"] == 1
            assert (await n("/api/aprsrx/stations?radio=r2"))["stations"] == [] and (await n("/api/aprsrx/cells?radio=r2"))["cells"] == []
        mon.aprsrx.close()
        mon.qso.close()
    asyncio.run(go())


# ---------------- lähetys usealla radiolla (0.50.0b3) ----------------
class _Link:
    def __init__(self, rid, name, tx=True, connected=True):
        self.id, self.name, self.tx, self.sent = rid, name, tx, []
        self.status = {"connected": connected}

    def can_tx(self):
        return self.tx and self.status["connected"]

    def transmit(self, frame):
        self.sent.append(parse_ax25(frame))


def _station(tmp_path, radios, bands=None, **acfg):
    """radios: [(id, kaista, lähettää)]. Oikeat AprsRx, Station ja HeardMe, keksityt radiot."""
    from bmmonitor.aprsrx import AprsRx, normalize_aprsrx
    from bmmonitor.station import Station
    a = normalize_aprsrx({"enabled": True, "radios": [{"id": i, "name": i.upper(), "type": "kiss_tcp", "band": b, "tx": t} for i, b, t in radios],
                          "bands": bands or {}, "beacon": {"enabled": True, "call": "OH2BEA-10", "path": "WIDE2-1"},
                          "igate": {"enabled": True, "is_rf": True}, **acfg}, {})
    q = asyncio.Queue()
    m = NS(cfg={"aprsrx": a, "messaging": {"login": "OH2BEA-3"}, "services": {"location": {"lat": 60.17, "lon": 24.94}}, "propagation": {}},
           touch=lambda: None, qso=NS(my_call=lambda: "OH2BEA"), status={"connected": True}, tg_name=lambda t: "", prop=NS(spots=[], my_call=lambda: ""),
           hub=NS(aprs=NS(connected=True, verified=True, queue=q), watch_bases=lambda: {"OH2BEA"}, handle_message=lambda *a: None))
    m.aprsrx = rx = AprsRx(m, tmp_path / "rx.sqlite")
    links = {i: _Link(i, i.upper(), t) for i, b, t in radios}
    rx.links = links
    m.station, m.heardme = Station(m), None
    m.heardme = HeardMe(m, None)
    return m, rx, NS(**links)


def _digi_on(m, delay=0):
    m.cfg["aprsrx"]["digi"] = {"enabled": True, "delay": delay, "max_per_min": 20}


def _paths(link):
    return [",".join(c + ("*" if h else "") for c, h in p["path"]) for p in link.sent]


def test_radio_band_settings():
    from bmmonitor.aprsrx import normalize_aprsrx
    from bmmonitor.txroute import band_cfg
    a = normalize_aprsrx({"radios": [{"id": "a", "type": "kiss_tcp"}, {"id": "b", "type": "yaesu_rx", "band": "uhf", "tx": True}]}, {})
    assert [r["band"] for r in a["radios"]] == ["vhf", "uhf"] and not a["radios"][1]["tx"]
    a = normalize_aprsrx({"bands": {"uhf": {"beacon": True, "path": "none", "digi_to": ["vhf", "uhf"]}}, "main_band": "uhf"}, a)
    a = normalize_aprsrx({"bands": {"sat": {"digi_to": ["vhf"]}}, "enabled": True}, a)                       # muut kaistat säilyvät
    assert band_cfg(a, "uhf") == {"beacon": True, "msg": None, "path": "none", "digi_to": ["vhf", "uhf"]} and a["main_band"] == "uhf"
    assert band_cfg(a, "vhf")["digi_to"] == ["vhf"] and band_cfg(a, "sat")["digi_to"] == ["vhf"] and band_cfg({}, "sat")["digi_to"] == []
    assert [r["band"] for r in normalize_aprsrx({"radios": [{"id": "b", "type": "yaesu_rx"}]}, a)["radios"]] == ["uhf"]   # vanha käyttöliittymä ei nollaa
    for bad in ({"bands": {"vhf": {"digi_to": ["sat"]}}}, {"bands": {"shf": {}}}, {"bands": {"vhf": {"path": "ARISS"}}}, {"bands": []}, {"main_band": "x"},
                {"radios": [{"id": "a", "band": "x"}]}, {"bands": {"sat": {"path": "WIDE1-1"}}}):
        with pytest.raises(ValueError):
            normalize_aprsrx(bad, a)


def test_one_transmitting_radio_works_as_before(tmp_path):
    """Käyttäjän asema: yksi lähettävä ja yksi vain kuunteleva radio samalla kanavalla."""
    m, rx, L = _station(tmp_path, [("a", "vhf", True), ("b", "vhf", False)])
    _digi_on(m)
    rx._on_frame(_air("OH3ABC-9", ["WIDE1-1", "WIDE2-1"]), L.b)                      # vain kuunteleva kuuli, lähettävä toistaa
    assert _paths(L.a) == ["OH2BEA-10*,WIDE1*,WIDE2-1"] and not L.b.sent
    m.station._send("OH2BEA-10", ">koe")
    rx.transmit("OH2BEA-3", "APZMFA", ["WIDE1-1"], b":OH3ABC-9 :hei", to="OH3ABC-9")
    assert _paths(L.a)[1:] == ["WIDE2-1", "WIDE1-1"] and rx.tx_link() is L.a and rx.can_transmit()
    rx.close()


def test_digi_across_bands(tmp_path):
    m, rx, L = _station(tmp_path, [("v", "vhf", True), ("u", "uhf", True)], {"vhf": {"digi_to": ["vhf", "uhf"]}})
    _digi_on(m)
    rx._on_frame(_air("OH3AA", ["WIDE1-1"]), L.v)                                      # VHF → VHF ja UHF
    assert _paths(L.v) == _paths(L.u) == ["OH2BEA-10*,WIDE1*"]
    rx._on_frame(_air("OH3BB", ["WIDE1-1"]), L.u)                                      # UHF → vain UHF (oletus)
    assert len(L.v.sent) == 1 and len(L.u.sent) == 2
    # oma toisto kuuluu toisella radiolla: ei kiertoa
    for ln in (L.v, L.u):
        rx._on_frame(_air("OH3AA", ["OH2BEA-10*", "WIDE1*"]), ln)
    assert len(L.v.sent) == 1 and len(L.u.sent) == 2
    # vain ristiin
    m.cfg["aprsrx"]["bands"] = {"vhf": {"digi_to": ["uhf"]}, "uhf": {"digi_to": ["vhf"]}}
    rx._on_frame(_air("OH3CC", ["WIDE1-1"]), L.v)
    rx._on_frame(_air("OH3DD", ["WIDE1-1"]), L.u)
    assert L.u.sent[-1]["src"] == "OH3CC" and L.v.sent[-1]["src"] == "OH3DD" and len(L.v.sent) == 2 and len(L.u.sent) == 3
    assert m.station.digi_status["log"][0]["radio"] == "V"
    rx.close()


def test_same_packet_heard_on_two_bands_is_digipeated_on_both(tmp_path):
    m, rx, L = _station(tmp_path, [("v", "vhf", True), ("u", "uhf", True)])
    _digi_on(m)
    for ln in (L.v, L.u):                                                             # asema lähettää yhtä aikaa kummallakin kaistalla
        rx._on_frame(_air("OH3AA", ["WIDE1-1"]), ln)
    assert len(L.v.sent) == len(L.u.sent) == 1 and len(_rows(rx)) == 1
    rx.close()


def test_other_digi_cancels_only_its_own_band(tmp_path, monkeypatch):
    m, rx, L = _station(tmp_path, [("v", "vhf", True), ("u", "uhf", True), ("r", "vhf", False)], {"vhf": {"digi_to": ["vhf", "uhf"]}})
    _digi_on(m, delay=1)

    async def go():
        rx._on_frame(_air("OH3AA", ["WIDE1-1"]), L.v)
        rx._on_frame(_air("OH3AA", ["OH2RCH*", "WIDE1*"], cbit=False, cr=False), L.r)     # toinen digi VHF:llä, kuultu toisella radiolla tekstinä
        await asyncio.sleep(1.2)
    asyncio.run(go())
    assert not L.v.sent and _paths(L.u) == ["OH2BEA-10*,WIDE1*"] and m.station.digi_status["cancelled"] == 1
    rx.close()


def test_satellite_path():
    from bmmonitor.txroute import sat_digi_path
    y, n, me = True, False, "OH2BEA-10"
    assert sat_digi_path([("RS0ISS", y)], me) == ["RS0ISS*", "OH2BEA-10*"]
    assert sat_digi_path([("RS0ISS", y), ("WIDE2-1", n)], me) == ["RS0ISS*", "OH2BEA-10*"]                 # ei leviä digiverkkoon
    assert sat_digi_path([("RS0ISS", y), ("SGATE", n), ("WIDE2-1", n)], me) == ["RS0ISS*", "OH2BEA-10*", "WIDE2-1"]   # lähettäjä pyysi
    assert sat_digi_path([], me) == ["OH2BEA-10*"]                                                       # satelliitin oma majakka
    assert sat_digi_path([("ARISS", n)], me) is None                                                     # maa-asema suoraan, ei satelliitista
    assert sat_digi_path([("RS0ISS", y), (me, y)], me) is None


def test_satellite_radio(tmp_path):
    m, rx, L = _station(tmp_path, [("v", "vhf", True), ("s", "sat", True)])
    _digi_on(m)
    st = m.station
    rx._on_frame(_air("DL1ABC", ["RS0ISS*"]), L.s)
    rx._on_frame(_air("OH3AA", ["WIDE1-1"]), L.v)
    st._send("OH2BEA-10", ">koe")
    assert not L.s.sent and [p["src"] for p in L.v.sent] == ["OH3AA", "OH2BEA-10"]                        # oletus: ei toistoa kumpaankaan suuntaan
    gated = [x for x in (m.hub.aprs.queue.get_nowait() for _ in range(m.hub.aprs.queue.qsize())) if x[0] == "gate"]
    assert b"DL1ABC>APZMFA,RS0ISS*,qAO,OH2BEA-3:" in gated[0][1] and b",qAR,OH2BEA-3:" in gated[1][1]      # satelliittiin ei voi välittää viestejä
    # vain satelliitista kuultu asema ei ole lähellä: viesti ei lähde radioon
    assert not st.heard_rf("DL1ABC", time.time()) and st.heard_rf("OH3AA", time.time()) and not rx.heard_recently("DL1ABC", 600)
    assert "DL1ABC" not in st.is_filter() and "OH3AA" in st.is_filter()
    # viesti satelliitista kuullulle lähtee pääradiolla, ellei satelliittiviestejä ole valittu
    rx.transmit("OH2BEA-3", "APZMFA", ["WIDE1-1"], b":DL1ABC   :73", to="DL1ABC")
    assert not L.s.sent and _paths(L.v)[-1] == "WIDE1-1"
    m.cfg["aprsrx"]["bands"] = {"sat": {"msg": True, "beacon": True, "digi_to": ["vhf"]}, "vhf": {"beacon": True}}
    rx.transmit("OH2BEA-3", "APZMFA", ["WIDE1-1"], b":DL1ABC   :73", to="DL1ABC")
    st._send("OH2BEA-10", ">koe2")
    assert _paths(L.s) == ["ARISS", "ARISS"] and _paths(L.v)[-1] == "WIDE2-1"
    assert len([e for e in m.heardme.tx if e["k"] == "status"]) == 2                                     # sama majakka kahdella radiolla = yksi lähetys
    rx._on_frame(_air("DL2XYZ", ["RS0ISS*", "WIDE2-1"]), L.s)
    assert _paths(L.v)[-1] == "RS0ISS*,OH2BEA-10*" and len(L.s.sent) == 2
    rx.close()


def test_radio_tuned_to_satellite_frequency(tmp_path):
    """Yhden radion asema: radion ohjaus kertoo 145,825 MHz → majakka, digi ja iGaten lähetys odottavat, viesti polulla ARISS."""
    m, rx, L = _station(tmp_path, [("a", "vhf", True)])
    _digi_on(m)
    st = m.station
    rx.rig_state["a"] = {"ok": True, "hz": 145_825_000}
    sent, errors = st._send("OH2BEA-10", ">koe")
    assert sent == [] and "satelliittitaajuudella" in errors[0]
    rx._on_frame(_air("OH3AA", ["WIDE1-1"]), L.a)
    assert not L.a.sent and rx.routes.for_gate("OH3AA") is None and rx.snapshot()["routes"]["tuned_sat"] == ["a"]
    rx.transmit("OH2BEA-3", "APZMFA", ["WIDE1-1", "WIDE2-1"], b":DL1ABC   :73", to="DL1ABC")
    rx.transmit("OH2BEA-3", "APZMFA", ["RS0ISS"], b":DL1ABC   :73", to="DL1ABC")                         # käyttäjän oma satelliittipolku säilyy
    assert _paths(L.a) == ["ARISS", "RS0ISS"]
    rx.rig_state["a"]["hz"] = 144_800_000
    assert st._send("OH2BEA-10", ">koe") == (["radiolla"], []) and _paths(L.a)[-1] == "WIDE2-1"
    rx.close()


def test_message_goes_to_band_where_recipient_was_heard(tmp_path):
    m, rx, L = _station(tmp_path, [("v", "vhf", True), ("u", "uhf", True)], {"uhf": {"path": "none"}})
    rx._on_frame(_air("OH3AA", []), L.u)
    rx.transmit("OH2BEA-3", "APZMFA", ["WIDE1-1"], b":OH3AA    :hei", to="OH3AA")
    rx.transmit("OH2BEA-3", "APZMFA", ["WIDE1-1"], b":OH9ZZ    :hei", to="OH9ZZ")
    assert _paths(L.u) == [""] and _paths(L.v) == ["WIDE1-1"]
    m.cfg["aprsrx"]["main_band"] = "uhf"
    rx.transmit("OH2BEA-3", "APZMFA", ["WIDE1-1"], b":OH9ZZ    :hei", to="OH9ZZ")
    m.station._gate_tx(rx, "OH3AA", b"}DL1ABC>APRS,TCPIP,OH2BEA-3*::OH3AA    :hei")
    assert len(L.u.sent) == 3 and len(L.v.sent) == 1
    L.u.status["connected"] = False                                                                     # kaistan radio poissa: toinen hoitaa
    rx.transmit("OH2BEA-3", "APZMFA", ["WIDE1-1"], b":OH3AA    :hei", to="OH3AA")
    assert len(L.v.sent) == 2
    rx._commit()
    from bmmonitor.aprsrx import AprsRx
    rx2 = AprsRx(m, tmp_path / "rx.sqlite")                                                             # kaista muistetaan uudelleenkäynnistyksen yli
    assert rx2.routes.heard["OH3AA"]["uhf"][0] > time.time() - 60
    rx2.close()
    rx.close()


def test_beacon_on_chosen_bands(tmp_path):
    m, rx, L = _station(tmp_path, [("v", "vhf", True), ("u", "uhf", True)])
    st = m.station
    assert st._send("OH2BEA-10", ">a")[0] == ["radiolla"] and len(L.v.sent) == 1 and not L.u.sent
    m.cfg["aprsrx"]["bands"] = {"vhf": {"beacon": True}, "uhf": {"beacon": True, "path": "WIDE1-1"}}
    assert st._send("OH2BEA-10", ">b")[0] == ["radiolla (V, U)"] and _paths(L.u) == ["WIDE1-1"]
    L.u.status["connected"] = False
    assert st._send("OH2BEA-10", ">c")[0] == ["radiolla"]
    m.cfg["aprsrx"]["bands"] = {"vhf": {"beacon": False}, "uhf": {"beacon": False}}
    sent, err = st._send("OH2BEA-10", ">d")
    assert sent == [] and "ei ole valittu radiota" in err[0]
    rx.close()


def test_own_igate_waits_for_others(tmp_path, monkeypatch):
    from bmmonitor import station as S
    monkeypatch.setattr(S, "OWN_GATE_WAIT", 0.2)
    m, rx, L = _station(tmp_path, [("a", "vhf", True), ("b", "vhf", False)])
    q = m.hub.aprs.queue

    async def go():
        m.station._send("OH2BEA-10", ">eka")
        rx._on_frame(_air("OH2BEA-10", ["WIDE2-1"], ">eka"), L.b)
        rx._on_frame(_air("OH2BEA-10", ["OH2RCH*", "WIDE2*"], ">eka"), L.b)
        assert q.empty()
        m.heardme.on_is_line("OH2BEA-10>APZMFA,WIDE2-1,qAR,OH2XYZ-10:>eka")                              # toinen iGate vei
        await asyncio.sleep(0.3)
        assert q.empty() and m.heardme.tx[-1]["gate"] == "OH2XYZ-10" and not m.heardme.tx[-1]["own_gate"]
        m.station._send("OH2BEA-10", ">toka")
        rx._on_frame(_air("OH2BEA-10", ["WIDE2-1"], ">toka"), L.b)
        assert q.empty()
        await asyncio.sleep(0.3)                                                                        # kukaan muu ei vienyt: oma vie
        assert q.qsize() == 1 and b">toka" in q.get_nowait()[1] and m.heardme.tx[-1]["own_gate"]
        rx._on_frame(_air("OH2BEA-7", ["WIDE1-1"], ":OH3ABC   :hei{1"), L.b)                              # viestejä ei viivytetä
        rx._on_frame(_air("OH3ABC", ["WIDE1-1"], ">muu"), L.b)                                           # eikä muiden paketteja
        assert q.qsize() == 2
    asyncio.run(go())
    rx.close()


def test_satellite_not_watched_for_silence(tmp_path):
    m, rx, L = _station(tmp_path, [("v", "vhf", True), ("s", "sat", False)])
    for i in range(6):
        rx._on_frame(_air(f"DL{i}ABC", ["PSAT2-1*"]), L.s)
        rx._on_frame(_air(f"OH{i}ABC", ["OH2RCH*"]), L.v)
        rx._on_frame(_air(f"OH{i}ABD", ["RS0ISS*"]), L.v)
    rx._commit()
    assert set(rx.watched()) == {"OH2RCH"}
    rx.close()
