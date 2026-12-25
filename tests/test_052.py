"""0.52.0b1: asemakortti, asemien seuranta ja APRS-hätäviestit."""
import time
from types import SimpleNamespace as NS

import pytest
from bmmonitor.aprsfollow import emergency, normalize_follow, station_text
from bmmonitor.aprsrx import DEFAULT_APRSRX, AprsRx, encode_ax25, normalize_aprsrx
from bmmonitor.i18n import set_lang
from bmmonitor.quiet import AlertLog, QuietHours
from bmmonitor.webpush import alert_target


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


HOME = (60.2, 24.9)


def pos(lat, lon, sym="/>", text=""):
    f = lambda v, n: f"{int(v):0{n}d}{(v - int(v)) * 60:05.2f}"      # noqa: E731
    return f"!{f(lat, 2)}N{sym[0]}{f(lon, 3)}E{sym[1]}{text}".encode()


@pytest.fixture
def make(tmp_path):
    made = []

    def _make(**cfg):
        c = normalize_aprsrx({"enabled": True, "is_km": 100, **cfg}, DEFAULT_APRSRX)
        w = NS(seq=0, alerts=[])
        sent = []
        hub = NS(announce=lambda p, t, **k: sent.append((t, k)), aprs=NS(connected=True, since=time.time() - 9e5), aprs_msgs=[], handle_message=lambda *a: None)
        mon = NS(cfg={"aprsrx": c, "services": {"location": {"lat": HOME[0], "lon": HOME[1]}}, "messaging": {}}, touch=lambda: None, hub=hub, watcher=w)
        w.alerts = AlertLog(mon)
        r = AprsRx(mon, tmp_path / "rx.sqlite")
        r.sent = sent
        made.append(r)
        return r
    yield _make
    for r in made:
        r.db.close()


def titles(r):
    return [a["title"] for a in reversed(r.mon.watcher.alerts)]


FOL = [{"call": "oh2abc-9", "on": ["heard", "move", "area", "silent"], "area": {"km": 5, "name": "Mökki", "lat": 60.5, "lon": 25.0}}]


def test_station_text():
    assert station_text("APRS", pos(60.1, 24.5, text="088/036/A=000328 Matkalla !W12!")) == {"speed": 67, "course": 88, "alt": 100, "comment": "Matkalla"}
    assert station_text("APRS", b">091234zTauolla") == {"status": "Tauolla"}
    assert station_text("APRS", pos(60.1, 24.5, "/_", "220/004g005t041")) == {}                    # sääpaketin luvut eivät ole kommentti
    m = station_text("T0RUUP", b"`(_fn\"Oj/`\"4T}Kuuntelen_%")
    assert m["comment"] == "Kuuntelen" and m["alt"] == 61 and m["speed"] == 37 and m["course"] == 251


def test_emergency_codes():
    ok = b"`(_fn\"Oj/"
    assert emergency("T0RUUP", ok) == ""                                    # S/T… = tavallinen sijaintikommentti
    assert emergency("600UUP", ok) == "mice" and emergency("60L0UP-1", ok) == "mice"
    assert emergency("A00UUP", ok) == ""
    assert emergency("APRS", pos(60.1, 24.5, text="!EMERGENCY! apua")) == "text"
    assert emergency("APRS", pos(60.1, 24.5, text="!TESTALARM! harjoitus")) == ""
    assert emergency("APRS", b":OH2ABC   :!EMERGENCY! kuulitko") == "" and emergency("APRS", b"") == ""


def test_follow_settings():
    f = normalize_follow(FOL)[0]
    assert f["call"] == "OH2ABC-9" and f["silent_min"] == 60 and f["area"] == {"km": 5.0, "name": "Mökki", "lat": 60.5, "lon": 25.0}
    assert len(normalize_follow([*FOL, *FOL])) == 1
    for bad in ([{"call": "Q5VAN-7"}], [{"call": "WIDE2-1"}], [{"call": ""}], ["OH2ABC"], [{"call": "OH2ABC", "area": {"lat": 60}}],
                [{"call": f"OH2A{chr(65 + i // 26)}{chr(65 + i % 26)}"} for i in range(51)]):
        with pytest.raises(ValueError):
            normalize_follow(bad)
    c = normalize_aprsrx({"follow": FOL}, None)
    assert c["emergency"] == {"enabled": True, "quiet": True, "sms": False}
    assert normalize_aprsrx({"emergency": {"quiet": False}}, c)["follow"][0]["call"] == "OH2ABC-9"       # osittainen tallennus säilyttää muut


def test_follow_events(make):
    r = make(follow=FOL)
    f, t0 = r.follow, time.time() - 40000
    send = lambda lat, lon, t, src="rf": f.on_packet("OH2ABC-9", "APRS", pos(lat, lon), src, t)          # noqa: E731
    send(60.3, 25.0, t0)
    assert titles(r) == ["OH2ABC-9 kuuluu"]                                   # ennen kuulematon asema
    r.mon.watcher.alerts.clear()
    send(60.3005, 25.0, t0 + 600)                                             # GPS:n hajonta ei ole liikettä
    assert titles(r) == []
    send(60.32, 25.0, t0 + 1200)
    send(60.40, 25.0, t0 + 1800)
    assert titles(r) == ["OH2ABC-9 lähti liikkeelle"]
    assert "km pohjoisessa" in r.mon.watcher.alerts[0]["body"] and r.mon.watcher.alerts[0]["body"].endswith("Kuultu radiolla")
    send(60.48, 25.0, t0 + 2400, "is")
    assert titles(r)[1:] == ["OH2ABC-9 saapui: Mökki"]
    send(60.452, 25.0, t0 + 2700)                                             # 5,3 km: reunalla ei vielä poistunut
    assert len(titles(r)) == 2
    send(60.40, 25.0, t0 + 3000)
    assert titles(r)[2:] == ["OH2ABC-9 poistui: Mökki"]
    send(10.0, 10.0, t0 + 3060)                                               # mahdoton siirtymä ohitetaan
    assert len(titles(r)) == 3 and f.state["OH2ABC-9"]["lat"] == 60.4
    send(60.40, 25.0, t0 + 3000 + 3 * 3600)
    assert titles(r)[3:] == ["OH2ABC-9 kuuluu taas"]
    assert all(a["service"] == "aprsfollow" and a["call"] == "OH2ABC-9" for a in r.mon.watcher.alerts) and r.sent == []
    assert alert_target(r.mon.watcher.alerts[0]) == {"tab": "aprs", "go": "aprs-cov"}


def test_new_follow_starts_from_history(make):
    r = make()
    now = time.time()
    r.handle_frame(encode_ax25("OH2ABC-9", "APRS", [], pos(60.3, 25.0)), now - 3 * 3600, "r1")
    r.handle_is_line("OH2DEF>APRS,TCPIP*,qAC,T2FIN:" + pos(60.40, 25.0).decode())
    r.mon.cfg["aprsrx"]["follow"] = normalize_follow([*FOL, {"call": "OH2DEF", "on": ["heard"]}])
    a, b = r.snapshot()["follow"]
    assert abs(now - 3 * 3600 - a["last"]) < 1 and a["lat"] == 60.3 and a["src"] == "rf" and not a["moving"] and b["src"] == "is" and b["lat"] == 60.4
    r.handle_is_line("OH2DEF>APRS,TCPIP*,qAC,T2FIN:" + pos(60.40, 25.0).decode())
    assert titles(r) == []
    r.handle_frame(encode_ax25("OH2ABC-9", "APRS", [], pos(60.32, 25.0)), now, "r1")
    assert titles(r) == ["OH2ABC-9 kuuluu taas", "OH2ABC-9 lähti liikkeelle"]


def test_silence_needs_working_reception(make):
    r = make(follow=FOL, follow_sms=True)
    now = time.time()
    r.follow.on_packet("OH2ABC-9", "APRS", pos(60.3, 25.0), "rf", now - 5000)
    r.status.update(connected=True, since=now - 60, last=now - 10)            # yhteys vasta avattu
    r.mon.watcher.alerts.clear()
    r.sent.clear()
    r.follow.tick(now)
    assert titles(r) == []
    r.status["since"] = now - 9000
    r.follow.tick(now)
    r.follow.tick(now + 60)
    assert titles(r) == ["OH2ABC-9 hiljentyi"] and len(r.sent) == 1 and len(r.sent[0][0]) <= 67
    assert r.snapshot()["follow"][0]["silent"]
    r.follow.save()
    again = type(r.follow)(r, r.follow.path)                                  # tila säilyy uudelleenkäynnistyksessä
    assert again.state["OH2ABC-9"]["silent"]


def test_emergency_alert_and_quiet_hours(make):
    r = make()
    mon = r.mon
    mon.cfg["quiet"] = {"enabled": True, "from": "00:00", "to": "23:59"}
    mon.quiet = QuietHours(mon)
    mon.quiet.active = lambda: True
    now = time.time()
    emg = pos(60.3, 25.0, text="!EMERGENCY!")
    r.handle_frame(encode_ax25("OH2EMG-7", "APRS", [], emg), now, "r1")
    r.handle_frame(encode_ax25("OH2EMG-7", "APRS", [], emg), now + 60, "r1")
    a = mon.watcher.alerts[0]
    assert titles(r) == ["APRS-HÄTÄVIESTI: OH2EMG-7"] and a["level"] == "bad" and not a.get("quiet") and "hätänumeroon" in a["body"]
    assert r.snapshot()["emg"][0]["call"] == "OH2EMG-7" and r.sent == []
    r.handle_frame(encode_ax25("OH2EMG-7", "APRS", [], pos(60.3, 25.0)), now + 120, "r1")
    assert titles(r)[1:] == ["OH2EMG-7: hätätila päättyi"] and r.snapshot()["emg"] == []
    mon.cfg["aprsrx"]["emergency"] = {"enabled": True, "quiet": False, "sms": True}
    r.follow.on_packet("OH2EM2", "APRS", emg, "rf", now)
    assert mon.watcher.alerts[0]["quiet"] and r.sent[0][0].startswith("APRS-HÄTÄ OH2EM2 ")
    r.follow.on_packet("SM5FAR", "APRS", pos(66.0, 20.0, text="!EMERGENCY!"), "is", now)                 # kaukana, vain verkosta
    r.follow.on_packet("Q5VAN-7", "APRS", emg, "is", now)                                                # verkosta vain radioamatöörikutsut
    assert len(titles(r)) == 3
    mon.cfg["aprsrx"]["emergency"]["enabled"] = False
    r.follow.on_packet("OH2EM3", "APRS", emg, "rf", now)
    assert len(titles(r)) == 3 and r.snapshot()["emg"] == []


def test_third_party_emergency_belongs_to_the_original_station(make):
    r = make()
    r.handle_frame(encode_ax25("OH2IGT", "APRS", [], b"}OH9EMG-9>APRS,TCPIP,OH2IGT*:" + pos(60.3, 25.0, text="!EMERGENCY!")), time.time(), "r1")
    assert titles(r) == ["APRS-HÄTÄVIESTI: OH9EMG-9"]


def test_station_card(make):
    r = make(follow=[{"call": "OH2ABC-9", "on": []}], radios=[{"id": "r1", "name": "FTM", "type": "sim", "enabled": True}])
    now = time.time()
    for i, (lat, via) in enumerate(((60.30, []), (60.30, ["OH2RDK*", "WIDE2-1"]), (60.35, []))):
        r.handle_frame(encode_ax25("OH2ABC-9", "APRS", via, pos(lat, 25.0, text="000/020 Moi")), now - 3000 + i * 600, "r1")
    r.handle_is_line("OH2ABC-9>APRS,TCPIP*,qAC,T2FIN:" + pos(60.40, 25.0).decode())
    r.handle_frame(encode_ax25("OH2ABC", "APRS", [], b">QRV"), now, "r1")
    r.mon.hub.aprs_msgs.append({"time": now, "from": "OH2ABC-9", "to": "OH2BEA-3", "text": "terve", "dir": "in", "status": ""})
    r._commit()
    c = r.follow.card("OH2ABC-9", "24h", HOME)
    assert c["packets"] == 3 and c["direct"] == 2 and c["how"] == [{"via": "", "n": 2}, {"via": "OH2RDK", "n": 1}] and c["kind"] == "mobile"
    assert [p[1] for p in c["track"]] == [60.3, 60.35, 60.4] and [p[3] for p in c["track"]] == ["rf", "rf", "is"] and 10.9 < c["track_km"] < 11.3
    assert c["heard"][0]["radios"] == ["FTM"] and c["heard"][1]["via"] == "OH2RDK" and c["info"]["comment"] == "Moi"
    assert c["others"] == ["OH2ABC"] and c["msgs"][0]["text"] == "terve" and c["follow"]["call"] == "OH2ABC-9" and c["emg"] is None
    e = r.follow.card("OH9XYZ", "30d", HOME)
    assert e["packets"] == 0 and e["track"] == [] and e["heard"] == [] and e["follow"] is None


def test_followed_station_from_network_without_area(make):
    r = make(is_km=0, follow=FOL)
    assert r.is_filter() == "b/OH2ABC-9" and not r.wants_is()
    assert r.follow.wants("OH2ABC-9>APRS,TCPIP*:!") and not r.follow.wants("OH2ABC>APRS,TCPIP*:!")
