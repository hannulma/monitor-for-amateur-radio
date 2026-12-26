"""0.52.0b3: viesti, joka lähtee kun asema kuuluu, kuuntelutaajuus, radion tunnistus ja vastaukset APRS-kyselyihin."""
import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from bmmonitor.aprsdevice import by_tocall, identify, name
from bmmonitor.aprsfollow import station_text
from bmmonitor.aprsfreq import freq_text, parse_freq
from bmmonitor.aprsquery import is_query
from bmmonitor.aprsrx import DEFAULT_APRSRX, AprsRx, encode_ax25, normalize_aprsrx
from bmmonitor.i18n import set_lang
from bmmonitor.messaging import DEFAULT_MESSAGING, MessagingHub, normalize_messaging
from bmmonitor.station import DEFAULT_BEACON, Station, normalize_beacon, position_info
from bmmonitor.webpush import alert_target


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


def pos(text="", lat=b"6015.00N"):
    return b"!" + lat + b"/02454.00E>" + text.encode()


@pytest.fixture
def make(tmp_path):
    made = []

    def _make(rf=True, **msg):
        c = normalize_aprsrx({"enabled": True, "radios": [{"id": "r1", "name": "FTM", "type": "sim", "enabled": True}]}, DEFAULT_APRSRX)
        cfg = {"aprsrx": c, "services": {"location": {"lat": 60.2, "lon": 24.9}}, "messaging": {**DEFAULT_MESSAGING, "login": "OH2BEA-3", "rf_tx": rf, **msg}}
        hub = MessagingHub(cfg["messaging"], tmp_path, lambda: None)
        w = NS(seq=0, alerts=[])
        w.alerts = type("A", (list,), {"appendleft": lambda s, a: s.insert(0, a)})()
        mon = NS(cfg=cfg, touch=lambda: None, hub=hub, watcher=w)
        mon.aprsrx = rx = AprsRx(mon, tmp_path / "rx.sqlite")
        hub.rf = rx
        rx.can_transmit = lambda: rf
        hub.aprs.connected = hub.aprs.verified = True
        hub.station = NS(mon=mon, beacon={"enabled": True, "status": "off"}, status={"beacon_at": 0}, beacon_call=lambda: "OH2BEA-10", is_filter=lambda: "", objects=NS(items=[]),
                         wake=NS(set=lambda: None), sent=[], send_beacon=lambda: hub.station.sent.append("beacon"), note_rf_message=lambda *a: None)
        made.append(rx)
        return hub
    yield _make
    for r in made:
        r.db.close()


def queue(q):
    out = []
    while not q.empty():
        out.append(q.get_nowait()[1])
    return out


def hear(hub, call, info=None, now=None, via=()):
    hub.rf.handle_frame(encode_ax25(call, "APRS", list(via), info or pos()), now or time.time(), "r1")


# ---------------- radion tunnistus ----------------
def test_devices():
    assert name(by_tocall("APDW18")) == "WB2OSZ DireWolf" and by_tocall("APRX29")[1] == "Aprx" and by_tocall("APY400")[:2] == ("Yaesu", "FTM-400")
    assert by_tocall("APRS") is None and by_tocall("BEACON") is None and name(by_tocall("APZBMM")) == "Monitor for Amateur Radio"
    assert by_tocall("APZ186")[1] == "UIdigi" and by_tocall("APZQQQ")[1] == "Experimental"              # täsmällisin voittaa
    mice = b"`(_fn\"Oj/"
    assert name(identify("T0RUUP", mice + b"`\"4T}Kuuntelen_%\r")) == "Yaesu FTM-400DR" and name(identify("T0RUUP", mice + b"`hei_ ")) == "Yaesu VX-8"
    assert identify("T0RUUP", mice + b">hei=")[1] == "TH-D72" and identify("T0RUUP", mice + b"]hei")[1] == "TM-D700" and identify("T0RUUP", mice) is None
    assert station_text("T0RUUP", mice + b"`\"4T}Kuuntelen_ ")["comment"] == "Kuuntelen" and station_text("T0RUUP", mice + b">QRV=")["comment"] == "QRV"
    d = json.loads((Path(__file__).parent.parent / "bmmonitor" / "static" / "aprs-devices.json").read_text("utf-8"))
    assert "CC BY-SA 2.0" in d["license"] and len(d["tocalls"]) > 400


# ---------------- kuuntelutaajuus ----------------
@pytest.mark.parametrize("text,hz,tone,sh", [
    ("145.500MHz T088 -060 hei", 145_500_000, 885, "-"), ("QRV 145.500 FM", 145_500_000, 0, ""), ("146.52 MHz", 146_520_000, 0, ""),
    ("145.725MHz -060 T123", 145_725_000, 1230, "-"), ("iGate 144.800MHz QRV 145.6125", 145_612_500, 0, ""), ("145,612 MHz", 145_612_500, 0, ""),
    ("029.600MHz Toff", 29_600_000, 0, "")])
def test_listening_frequency(text, hz, tone, sh):
    f = parse_freq(text)
    assert (f["hz"], f["tone"], f["sh"]) == (hz, tone, sh)


@pytest.mark.parametrize("text", ["iGate 144.800MHz", "Tel 040.1234567", "V1.145.500", "LoRa 433.775 MHz", "100.300 MHz", "12.5V", "", None, "145.500"])
def test_not_a_listening_frequency(text):
    assert parse_freq(text) is None


def test_country_aprs_frequency_is_not_for_listening():
    assert parse_freq("145.570MHz") and parse_freq("145.570MHz", (145_570_000,)) is None


def test_own_frequency_in_beacon():
    assert freq_text(145_500_000, 885) == "145.500MHz T088 " and freq_text(29_600_000) == "029.600MHz "
    info = position_info(60.2, 24.9, "/>", "x" * 40, course=88, speed_kmh=67, alt_m=100, freq="145.500MHz ")
    t = station_text("APRS", info.encode())
    assert ">088/036145.500MHz /A=000328" in info and t["alt"] == 100 and t["speed"] == 67 and parse_freq(t["comment"])["hz"] == 145_500_000
    assert len(position_info(60.2, 24.9, "/-", "x" * 40, freq="145.500MHz T088 ")) == 20 + 43
    b = normalize_beacon({"freq": "fixed", "freq_mhz": "145,5", "freq_tone": 885})
    assert b["freq_mhz"] == "145.500" and normalize_beacon({"freq_mhz": "145.6125"})["freq_mhz"] == "145.6125"
    for bad in ({"freq": "fixed"}, {"freq_mhz": "100.3"}, {"freq_mhz": "abc"}, {"freq_tone": 123}, {"freq": "x"}):
        with pytest.raises(ValueError):
            normalize_beacon(bad)


def test_beacon_tells_radio_frequency_only_when_it_is_fresh():
    rx = NS(rig_state={"r2": {"ok": True, "hz": 145_612_500, "at": time.time()}}, desk=NS(aprs=lambda rid: None))
    s = NS(beacon={**DEFAULT_BEACON, "freq": "rig", "freq_rig": "r2"}, mon=NS(aprsrx=rx))
    assert Station.own_freq(s) == "145.612MHz "
    rx.rig_state["r2"]["hz"] = 144_800_000
    assert Station.own_freq(s) == ""
    rx.rig_state["r2"].update(hz=145_612_500, at=time.time() - 900)
    assert Station.own_freq(s) == ""
    s.beacon.update(freq="fixed", freq_mhz="145.500", freq_tone=0)
    assert Station.own_freq(s) == "145.500MHz "
    s.beacon["freq"] = "off"
    assert Station.own_freq(s) == ""


def test_card_tells_device_and_frequency(make):
    hub = make()
    hub.rf.handle_frame(encode_ax25("OH2ABC-9", "APY400", [], pos("145.500MHz T088 Moi")), time.time(), "r1")
    hub.rf._commit()
    c = hub.rf.follow.card("OH2ABC-9", "24h", (60.2, 24.9))
    assert c["dev"] == {"name": "Yaesu FTM-400", "cls": "rig"} and c["freq"]["hz"] == 145_500_000 and c["freq"]["tone"] == 885


# ---------------- odottava viesti ----------------
def test_waiting_message_leaves_when_station_is_heard(make):
    hub = make()
    w = hub.waiting
    w.add("OH2ABC-9", ["Moi, soita"], "OH2BEA-3", "auto", 24)
    assert hub.aprs._filter().endswith("b/OH2ABC-9") and w.snapshot()[0]["state"] == "wait" and hub.rf_queue.empty()
    hear(hub, "OH2ABC")                                    # toinen SSID ei riitä
    assert hub.rf_queue.empty()
    hear(hub, "OH2ABC-9")
    e, = queue(hub.rf_queue)
    assert e["to"] == "OH2ABC-9" and e["text"] == "Moi, soita" and e["route"] == "rf" and w.snapshot()[0]["state"] == "sent" and hub.aprs_msgs[0] is e
    e["status"] = "kuitattu"
    w.tick()
    a = hub.station.mon.watcher.alerts[0]
    assert w.items == [] and a["title"] == "Viesti perillä: OH2ABC-9" and alert_target(a) == {"tab": "aprs", "go": "aprs-msgs"}


def test_unacknowledged_message_waits_for_next_hearing_with_same_number(make):
    hub = make()
    w, t = hub.waiting, time.time()
    w.add("OH2ABC-9", ["Moi"], "OH2BEA-3", None, 24)
    hear(hub, "OH2ABC-9")
    e, = queue(hub.rf_queue)
    mid, e["status"] = e["msgid"], "ei kuittausta"
    w.tick(t)
    assert w.items[0]["state"] == "wait"
    assert w.heard("OH2ABC-9", "rf", t + 30) == 0 and w.heard("OH2ABC-9", "rf", t + 200) == 1
    e2, = queue(hub.rf_queue)
    assert e2 is e and e["msgid"] == mid and e["tries"] == 0 and e["status"] == "jonossa" and len(hub.aprs_msgs) == 1
    e["status"], e["acked"] = "ei kuittausta", True        # kuittaus tuli myöhässä
    w.tick(t)
    assert w.items == [] and "perillä" in hub.station.mon.watcher.alerts[0]["title"]


def test_waiting_message_survives_restart_and_expires(make, tmp_path):
    hub = make()
    hub.waiting.add("OH2ABC-9", ["Moi"], "OH2BEA-3", None, 6)
    w = type(hub.waiting)(hub, tmp_path / "waiting.json")
    assert w.items[0]["to"] == "OH2ABC-9" and w.items[0]["parts"] == [{"text": "Moi", "done": False}]
    w.tick(time.time() + 7 * 3600)
    assert w.items == [] and hub.station.mon.watcher.alerts[0]["title"] == "Viesti ei mennyt perille: OH2ABC-9"
    assert json.loads((tmp_path / "waiting.json").read_text("utf-8")) == {"waiting": []}


def test_waiting_message_from_network(make):
    hub = make(rf=False)
    w = hub.waiting
    w.add("OH2ABC-9", ["Moi"], "OH2BEA-3", None, 24)
    w.add("OH2DEF", ["Vain radio"], "OH2BEA-3", "rf", 24)
    hub.aprs.connected = False
    hub.aprs._handle_line("OH2ABC-9>APRS,TCPIP*,qAC,T2FIN:>QRV", "OH2BEA-3")
    assert hub.aprs.queue.empty() and w.items[0]["state"] == "wait" and w.items[0]["after"] > time.time()        # yhteys poikki
    hub.aprs.connected, w.items[0]["after"] = True, 0
    hub.aprs._handle_line("OH2ABC-9>APRS,TCPIP*,qAC,T2FIN:>QRV", "OH2BEA-3")
    hub.aprs._handle_line("OH2DEF>APRS,TCPIP*,qAC,T2FIN:>QRV", "OH2BEA-3")
    assert [e["to"] for e in queue(hub.aprs.queue)] == ["OH2ABC-9"]
    w.remove(1)
    with pytest.raises(ValueError):
        w.remove(1)
    for to, hours in (("Q5VAN-7", 24), ("WLNK-1", 24), ("OH2ABC", 5)):
        with pytest.raises(ValueError):
            w.add(to, ["x"], "OH2BEA-3", None, hours)


def test_release_happens_in_the_loop_after_a_pause(make, monkeypatch):
    hub = make()
    monkeypatch.setattr("bmmonitor.aprswait.DELAY", 0.05)

    async def run():
        hub.waiting.add("OH2ABC-9", ["Moi"], "OH2BEA-3", None, 24)
        hear(hub, "OH2ABC-9")
        assert hub.rf_queue.empty() and hub.waiting.items[0]["state"] == "due"
        hear(hub, "OH2ABC-9", pos("toinen"))
        await asyncio.sleep(0.15)
        assert len(queue(hub.rf_queue)) == 1
    asyncio.run(run())


# ---------------- APRS-kyselyt ----------------
def ask(hub, text, src="OH2ABC-9", to="OH2BEA-3", via=("OH2RDK*", "WIDE2-1"), new=True):
    if new:
        hub.queries.seen.clear()
    hear(hub, src, f":{to:<9}:{text}".encode(), via=via)
    return [e["text"] for e in queue(hub.rf_queue) if isinstance(e, dict)]


def test_query_answers(make):
    hub = make()
    now = time.time()
    hear(hub, "OH3XYZ", now=now - 1200)
    hear(hub, "OH5DIG", now=now - 600, via=["OH2RDK*"])
    hear(hub, "OH2BEA-7", now=now - 60)
    assert ask(hub, "?APRSD") == ["Directs= OH2BEA-7 OH3XYZ"]                       # ei digin kautta kuultua
    assert ask(hub, "?APRSD", to="OH2BEA-10") == ["Directs= OH2BEA-7 OH3XYZ"]                 # myös majakan kutsulla
    assert ask(hub, "?APRSD", to="OH2BEA-7") == []                                   # radion puolesta ei vastata
    assert ask(hub, "?APRST") == ["PATH= OH2ABC-9>APRS,OH2RDK*,WIDE2-1"] and ask(hub, "?PING?", via=()) == ["PATH= OH2ABC-9>APRS"]
    assert ask(hub, "?APRSH OH3XYZ")[0].startswith("OH3XYZ heard 20 min ago direct, 1 pkts")
    assert ask(hub, "?VER?", src="OH2DEF")[0].startswith("Monitor for Amateur Radio 0.")
    assert ask(hub, "?APRSM", src="OH2DEF") == ["No messages for OH2DEF"] and ask(hub, "?APRSO", src="OH2DEF") == ["No objects"]
    assert ask(hub, "?APRSP", src="OH2DEF") == [] and hub.station.sent == ["beacon"]
    e = next(m for m in hub.aprs_msgs if m["dir"] == "in")
    assert e["cmd"] and e["status"] == "kysely" and all(m["no_ack"] and not m["msgid"] for m in hub.aprs_msgs if m["dir"] == "out")


def test_query_limits(make):
    hub = make()
    assert ask(hub, "?VER?") and ask(hub, "?VER?", new=False) == []                  # sama kysely digin toistamana
    assert sum(bool(ask(hub, "?VER?")) for _ in range(10)) == 5                      # enintään 6 / 10 min asemalta
    assert ask(hub, "?VER?", src="Q5VAN-7") == []
    hub.cfg = normalize_messaging({"queries": False}, hub.cfg)
    assert ask(hub, "?VER?", src="OH2DEF") == [] and hub.aprs_msgs[0]["text"] == "?VER?" and not hub.aprs_msgs[0].get("cmd")       # tavallinen viesti
    assert is_query("?aprsd") and is_query("?APRSH OH2ABC-9") and not is_query("?") and not is_query("?APRS on hauskaa")


def test_pending_message_is_sent_again_on_request(make):
    hub = make()
    hub.waiting.add("OH2ABC-9", ["Moi"], "OH2BEA-3", None, 24)
    hub.waiting.items[0]["after"] = 0
    assert ask(hub, "?APRSM") == ["Moi"]


def test_own_query_has_no_message_number(make):
    hub = make()
    assert hub.aprs.send("OH2ABC-9", "?APRSD")["msgid"] == "" and hub.aprs.send("OH2ABC-9", "Moi")["msgid"]
