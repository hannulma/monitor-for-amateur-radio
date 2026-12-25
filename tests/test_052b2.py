"""0.52.0b2: LoRa-APRS omana kaistana ja omat objektit kartalle."""
import time
from types import SimpleNamespace as NS

import pytest
from bmmonitor.aprsobj import OwnObjects, clean_object, object_info
from bmmonitor.aprsrx import DEFAULT_APRSRX, AprsRx, encode_ax25, normalize_aprsrx, parse_object
from bmmonitor.i18n import set_lang
from bmmonitor.rigdesk import default_mem
from bmmonitor.txroute import TxRoutes, band_cfg, normalize_bands


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


class Link:
    def __init__(self, rid, name):
        self.id, self.name, self.sent = rid, name, []

    def can_tx(self):
        return True


def routes(*bands, **cfg):
    radios = [{"id": f"r{i}", "name": b, "band": b} for i, b in enumerate(bands)]
    rx = NS(cfg={"radios": radios, **cfg}, links={r["id"]: Link(r["id"], r["name"]) for r in radios}, rig_state={}, desk=None)
    return TxRoutes(rx)


# ---------------- LoRa ----------------
def test_lora_is_a_band_of_its_own():
    r = routes("uhf", "lora")
    assert r.tx_bands() == ["uhf", "lora"] and r.link("lora").name == "lora" and r.link("uhf").name == "uhf"
    assert r.path("lora", ["WIDE1-1", "WIDE2-1"]) == ["WIDE1-1"] and r.path("lora", []) == [] and r.path("uhf", ["WIDE1-1", "WIDE2-1"]) == ["WIDE1-1", "WIDE2-1"]
    r = routes("lora", bands={"lora": {"path": "none"}})
    assert r.path("lora", ["WIDE1-1"]) == []
    assert default_mem("lora", "FI") == [] and default_mem("uhf", "FI")[0]["hz"] == 432_500_000


def test_lora_is_not_repeated_unless_chosen():
    r = routes("vhf", "lora")
    assert r.for_digi("lora") == [] and [b for b, _ in r.for_digi("vhf")] == ["vhf"]
    cfg = {"bands": normalize_bands({"lora": {"digi_to": ["lora"]}, "vhf": {"digi_to": ["vhf", "lora"]}})}
    assert band_cfg(cfg, "lora")["digi_to"] == ["lora"]
    r = routes("vhf", "lora", **cfg)
    assert [b for b, _ in r.for_digi("vhf")] == ["vhf", "lora"] and [b for b, _ in r.for_digi("lora")] == ["lora"]


def test_message_and_beacon_on_lora():
    r = routes("vhf", "lora")
    assert [b for b, _ in r.for_beacon()] == ["vhf"]                         # majakka vain pääkaistalla, ellei valita
    r.note("OH3NGT", "OH3NGT", True, "lora", time.time())
    assert r.for_message("OH3NGT")[0] == "lora" and r.for_message("OH2ABC")[0] == "vhf"


# ---------------- omat objektit ----------------
OBJ = {"name": "Kokous", "sym": "/;", "lat": 60.17, "lon": 24.94, "comment": "Kerhoilta klo 18", "hours": 4, "every": 30, "route": "rf"}


def test_object_packet_can_be_read_back():
    o = clean_object({**OBJ, "comment": "Kerhoilta pöydässä " + "x" * 60})
    info = object_info(o, now=1798236000)
    assert info.startswith(";Kokous   *252200z6010.20N/02456.40E;Kerhoilta p") and len(o["comment"]) == 43 and info.isascii()
    p = parse_object(info.encode())
    assert p["name"] == "Kokous" and p["alive"] and abs(p["lat"] - 60.17) < 1e-4 and abs(p["lon"] - 24.94) < 1e-4 and p["sym"] == "/;"
    assert parse_object(object_info(o, alive=False).encode())["alive"] is False
    s = parse_object(object_info(clean_object({**OBJ, "lat": -33.9, "lon": -151.2})).encode())
    assert s["lat"] < -33.8 and s["lon"] < -151.1


@pytest.mark.parametrize("bad", [{"name": ""}, {"name": "liian pitkä"}, {"name": "Pöytä"}, {"name": "a|b"}, {"lat": None}, {"lat": 95}, {"hours": 5}, {"every": 1},
                                 {"route": "x"}, {"sym": "//x"}])
def test_bad_objects(bad):
    with pytest.raises(ValueError):
        clean_object({**OBJ, **bad})


@pytest.fixture
def own(tmp_path):
    c = normalize_aprsrx({"enabled": True}, DEFAULT_APRSRX)
    mon = NS(cfg={"aprsrx": c, "services": {}, "messaging": {}}, touch=lambda: None)
    mon.aprsrx = AprsRx(mon, tmp_path / "rx.sqlite")
    st = NS(mon=mon, sent=[], fail=None, beacon_call=lambda: "OH2BEA-3", is_own=lambda c: c.startswith("OH2BEA"))

    def send(call, info, route):
        if st.fail:
            return [], [st.fail]
        st.sent.append((info[1:11], route))
        return ["radiolla"], []
    st._send = send
    o = OwnObjects(st, tmp_path / "objects.json")
    yield o
    mon.aprsrx.db.close()


def test_object_schedule_and_removal(own):
    st, t = own.station, time.time()
    own.put(OBJ)
    assert st.sent == [("Kokous   *", "rf")]
    own.tick(t + 60)
    assert len(st.sent) == 1
    own.tick(t + 125)                                    # radiolla toinen kerta pian
    own.tick(t + 130)
    assert len(st.sent) == 2
    own.tick(t + 125 + 1805)
    assert len(st.sent) == 3
    own.remove("Kokous")
    assert st.sent[-1] == ("Kokous   _", "rf") and own.get("Kokous") is None and own.snapshot()[0]["kill"] == 1
    t = time.time()
    own.tick(t + 70)
    own.tick(t + 70 + 310)
    assert [s for s, _ in st.sent].count("Kokous   _") == 3 and own.items == []


def test_object_expires_and_survives_restart(own):
    own.put({**OBJ, "hours": 1, "route": "is"})
    again = OwnObjects(own.station, own.path)
    assert again.get("Kokous")["until"] == own.get("Kokous")["until"]
    again.tick(time.time() + 3601)
    assert own.station.sent[-1] == ("Kokous   _", "is") and again.items[0]["kill"] == 1


def test_failed_send_is_retried(own):
    own.station.fail = "Ei radiota, jolla voi lähettää"
    o = own.put(OBJ)
    assert not o["ok"] and "Ei radiota" in o["error"] and o["last"] is None
    own.station.fail = None
    own.tick(time.time() + 61)
    assert own.get("Kokous")["error"] is None and own.station.sent
    own.station.fail = "x"
    own.station.sent.clear()
    own.put({**OBJ, "name": "Toinen"})
    own.remove("Toinen")                                 # ei ehtinyt kenellekään: poistuu heti
    assert [o["name"] for o in own.items] == ["Kokous"]


def test_rename_edit_and_name_of_others(own):
    own.put(OBJ)
    own.put({**OBJ, "comment": "Siirtyi", "lat": 60.2}, "Kokous")
    assert len(own.items) == 1 and own.get("Kokous")["lat"] == 60.2 and own.get("Kokous")["sent"] == 1
    with pytest.raises(ValueError, match="jo objekti"):
        own.put(OBJ)
    own.put({**OBJ, "name": "Kerho"}, "Kokous")
    assert own.get("Kerho") and own.get("Kokous") is None and ("Kokous   _", "rf") in own.station.sent
    rx = own.station.mon.aprsrx
    rx.handle_frame(encode_ax25("OH7ABC", "APRS", [], object_info(clean_object({**OBJ, "name": "Muiden"})).encode()), time.time(), "r1")
    with pytest.raises(ValueError, match="OH7ABC"):
        own.put({**OBJ, "name": "Muiden"})
    rx.handle_frame(encode_ax25("OH2BEA-9", "APRS", [], object_info(clean_object({**OBJ, "name": "Omani"})).encode()), time.time(), "r1")
    own.put({**OBJ, "name": "Omani"})                    # oman toisen aseman objektin saa ottaa


def test_only_amateur_callsign_may_send(own):
    own.station.beacon_call = lambda: "Q5VAN-7"
    with pytest.raises(ValueError):
        own.put(OBJ)
    assert own.station.sent == []


def test_station_heard_by_lora_is_marked(tmp_path):
    c = normalize_aprsrx({"enabled": True, "radios": [{"id": "r1", "name": "FTM", "type": "sim", "enabled": True},
                                                      {"id": "r2", "name": "LoRa", "type": "kiss_tcp", "host": "127.0.0.1", "port": 8001, "enabled": True, "band": "lora"}]}, DEFAULT_APRSRX)
    mon = NS(cfg={"aprsrx": c, "services": {"location": {"lat": 60.2, "lon": 24.9}}}, touch=lambda: None)
    rx = AprsRx(mon, tmp_path / "rx.sqlite")
    now = time.time()
    for i, (call, rid, lat) in enumerate((("OH2ABC-9", "r1", b"6015.00N"), ("OH3NGT", "r2", b"6300.00N"))):
        rx.handle_frame(encode_ax25(call, "APRS", [], b"!" + lat + b"/02454.00E>"), now - 10 + i, rid)
    rx._commit()
    s = {x["call"]: x for x in rx.stations("24h", "all", None, (60.2, 24.9))["stations"]}
    assert s["OH3NGT"]["lora"] and "lora" not in s["OH2ABC-9"]
    assert rx.tropo_meter((60.2, 24.9))["now_call"] == "OH2ABC-9"             # LoRan kantama ei kerro VHF-kelistä
    rx.db.close()
