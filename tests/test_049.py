"""0.49: Liettuan tieliikennetiedotteet, Signaalin reitti ja Matkavahti."""
import asyncio
import json
import time
from pathlib import Path

import pytest

from bmmonitor import services as S
from bmmonitor.i18n import LANGS, set_lang


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


def _lt(i, typ="CONSTRUCTION", sub=None, street="A11 Šiauliai–Palanga 98.700-99.405km.", limits=(), poly="55.70 21.10 55.71 21.12", end="2099-01-01T00:00:00+02:00"):
    return {"_id": str(i), "type": typ, "subtype": sub, "creationTime": "2026-12-01T10:00:00Z", "updateTime": "2026-12-02T10:00:00Z",
            "startTime": "2026-12-01T00:00:00+02:00", "endTime": end, "description": "Kelio darbai.", "shortDescription": "Kelio remontas",
            "location": {"polyline": poly, "direction": "BOTH_DIRECTIONS", "street": street}, "restrictions":
            [{"restrictionType": k, "value": v, "transportType": "All"} for k, v in limits]}


def test_lithuania_parse():
    assert S.lt_road("A11 Šiauliai–Palanga 98.700-99.405km.") == (11, "A11 Šiauliai–Palanga", "km 98,7–99,4")
    assert S.lt_road("3647 Pandėlys–Suvainiškis–Nereta* 11.220-11.270km.") == (3647, "3647 Pandėlys–Suvainiškis–Nereta", "km 11,2–11,3")
    assert S.lt_road("1307 Biržai–Kyliškiai 5.524-5.530km.")[2] == "km 5,5"
    assert S.lt_road("0001002008 A01_012.355_08 (Gariūnų sankr.) 0.000-0.100km.") == (1, "A1 Gariūnų sankr.", "")
    assert S.lt_road("0006139005 A06_180.061_05 (A6 ir 102 kelių sankr.) 0.000-0.100km.")[:2] == (6, "A6 ir 102 kelių sankr.")
    assert S.lt_road("") == (None, "", "") and S.lt_road("Vilniaus g.") == (None, "Vilniaus g", "")
    r = S.parse_vialietuva([
        _lt(1, limits=[("speedLimit", 50.0), ("widthLimit", 2.75), ("LD", None)]),
        _lt(2, "HAZARD", "weakBridge", limits=[("weightLimit", 8.0), ("weightLimit", 5.0), ("speedLimit", 30.0)]),
        _lt(3, "HAZARD", "flooding", street="4270 Žemaitkiemis–Vabalai 5.400-7.100km.", limits=[("roadClosed", None)]),
        _lt(4, "HAZARD", "uusiKoodi"), _lt(5, poly=""), _lt(6, street=None)])
    by = {x["id"]: x for x in r}
    assert set(by) == {"1", "2", "3", "4", "6"}                                                          # ilman sijaintia ei mukaan
    assert by["1"]["short"] == "Tietyö: A11 Šiauliai–Palanga, leveys 2,75 m, 50 km/h" and by["1"]["type"] == "ROAD_WORK"
    assert by["2"]["short"] == "Heikko silta: A11 Šiauliai–Palanga, paino 5 t, 30 km/h" and by["2"]["type"] == "WEIGHT_RESTRICTION"
    assert by["3"]["severe"] and by["3"]["type"] == "TRAFFIC_ANNOUNCEMENT" and "tie suljettu" in by["3"]["short"]
    assert by["4"]["short"].startswith("Vaaratekijä tiellä") and not by["4"]["severe"] and by["6"]["short"] == "Tietyö"
    assert by["1"]["geo"] == [[[55.7, 21.1], [55.71, 21.12]]] and by["1"]["road"] == 11 and by["1"]["src"] == "Via Lietuva"
    assert by["1"]["where"].endswith("km 98,7–99,4") and S.parse_vialietuva({"error": 1}) == []
    long = S.parse_vialietuva([_lt(1, street="1018 Papilė–Draginiai–Žarėnai–Dauginčiai 12.9-16.3km.",
                                   limits=[("speedLimit", 50.0), ("widthLimit", 2.75), ("weightLimit", 8.0)])])[0]
    assert len(long["short"]) <= 67 and "paino 8 t" in long["short"] and "km/h" not in long["short"]       # tärkein rajoitus jää
    assert len(S.parse_vialietuva([_lt(1, street="4254 Privažiuojamasis kelias prie Žakainių nuo kelio Naumiestis–Gardamas–Švėkšna 0.0-1.0km.")])[0]["short"]) <= 67
    fi = {k: S.parse_vialietuva([_lt(1, "HAZARD", k)])[0]["title"] for k in S.LT_KIND}
    for lang in LANGS[1:]:
        set_lang(lang)
        for k, v in fi.items():
            assert S.parse_vialietuva([_lt(1, "HAZARD", k)])[0]["title"] != v, (lang, k)
    set_lang("en")
    assert S.parse_vialietuva([_lt(1, limits=[("widthLimit", 2.75)])])[0]["short"] == "Roadworks: A11 Šiauliai–Palanga, width 2.75 m"


def test_lithuania_lines():
    a = [[55.0, 21.0 + i / 1000] for i in range(100)]
    r = S.lt_lines(a + a)                                                                               # molemmat ajosuunnat peräkkäin
    assert len(r) == 2 and r[0][0] == a[0] and r[0][-1] == a[-1] == r[1][-1] and sum(map(len, r)) <= 62
    assert S.lt_lines([[55.0, 21.0]]) == [[[55.0, 21.0]]] and S.lt_lines([[55.0, 21.0]] * 3) == [[[55.0, 21.0]]]


def test_lithuania_service(tmp_path, monkeypatch):
    from bmmonitor.app import Monitor
    mon = Monitor(tmp_path / "c.json", demo=True)
    data, urls = [_lt(1), _lt(2, poly="54.70 25.30 54.71 25.31"), _lt(3, end="2020-01-01T00:00:00Z"), _lt(4, "HAZARD", "flooding")], []

    async def fake(url, timeout=40, headers=None):
        urls.append(url)
        return json.dumps(data)
    monkeypatch.setattr(S, "fetch_text", fake)
    mon.update_config({"services": {"location": {"text": "55.70, 21.13"}, "traffic": {
        "enabled": True, "source": "vialietuva", "radius_km": 30, "use_location": True, "types": ["TRAFFIC_ANNOUNCEMENT", "ROAD_WORK"]}}})
    T = mon.services.services["traffic"]
    asyncio.run(T.check())
    assert {i["id"] for i in T.active} == {"1", "4"} and {i["id"] for i in T.all} == {"1", "2", "4"}       # säde / koko maa / päättynyt pois
    assert [i["id"] for i in T.near((54.70, 25.30))] == ["2"]
    asyncio.run(T.check())
    assert len(urls) == 1                                                                               # 10 min välimuisti
    n = len(mon.watcher.alerts)
    data.append(_lt(9))
    T._lt = (0.0, [])
    asyncio.run(T.check())
    assert len(mon.watcher.alerts) == n + 1 and "A11" in mon.watcher.alerts[0]["title"]                 # vain uusi hälyttää
    mon.update_config({"services": {"traffic": {"radius_km": 0, "roads": "11"}}})
    asyncio.run(T.check())
    assert {i["id"] for i in T.active} == {"1", "2", "4", "9"}
    mon.update_config({"services": {"traffic": {"roads": ""}}})
    with pytest.raises(ValueError):
        asyncio.run(T.check())
    snap = mon.services.snapshot()["location"]
    assert snap["traffic_source"] == "vialietuva" and S.suggest_sources("LT")["traffic"] == {"source": "vialietuva"}
    assert S.suggest_sources("FI")["traffic"]["source"] == "digitraffic" and time.time()


def test_signal_path_nodes():
    from bmmonitor import signalpath as P
    cfg = {"enabled": True, "radios": [{"id": "a", "tx": True}, {"id": "b", "tx": True}, {"id": "c"}, {"id": "d"}, {"id": "e"}]}
    R = [{"id": "a", "name": "FTM-100", "type": "dw_audio", "active": True, "connected": True, "count": 5, "tx": 2, "last": 1.0, "level": {"n": 9, "avg": 95}},
         {"id": "b", "type": "yaesu_rx", "active": True, "connected": False, "error": "portti puuttuu"},
         {"id": "c", "type": "kiss_tcp", "active": True, "connected": True, "count": 0},
         {"id": "d", "type": "kiss_tcp", "active": False},
         {"id": "e", "type": "dw_audio", "active": True, "connected": True, "count": 9, "level": {"n": 9, "avg": 8}}]
    n = {x["id"]: x for x in P.radio_nodes({"radios": R}, cfg, 5000)}
    assert set(n) == {"radio:a", "radio:b", "radio:c", "radio:e"}                                            # ei käytössä oleva pois
    assert (n["radio:a"]["st"], n["radio:a"]["code"], n["radio:a"]["can_tx"]) == ("warn", "loud", True)
    assert n["radio:b"]["st"] == "bad" and n["radio:b"]["err"] == "portti puuttuu" and not n["radio:b"]["can_tx"]   # Yaesu FTM ei lähetä
    assert n["radio:c"]["code"] == "quiet" and n["radio:e"]["code"] == "low"
    early = {x["id"]: x for x in P.radio_nodes({"radios": R}, cfg, 10)}
    assert early["radio:b"]["st"] == "wait" and early["radio:c"]["st"] == "ok"                                # käynnistyksessä ei vielä vikaa
    assert P.radio_nodes({"radios": R}, {"enabled": False}, 5000) == []
    a = P.aprsis_node({"enabled": True, "login": "OH2ABC-3"}, {"connected": True, "verified": False, "error": "x", "rx": 7, "tx": 1}, 5000)[0]
    assert (a["st"], a["code"], a["go"], a["rx"]) == ("bad", "passcode", "#mPass", 7)
    assert P.aprsis_node({"enabled": True, "login": ""}, {}, 5000)[0]["code"] == "nologin" and P.aprsis_node({}, {}, 5000) == []
    assert P.aprsis_node({"login": "OH2ABC"}, {"connected": False, "error": "verkko poikki"}, 5000)[0]["err"] == "verkko poikki"
    lg = P.log_node({"qrz": {"enabled": True, "ok": True, "checked": 5.0}, "eqsl": {"enabled": True, "ok": False, "error": "salasana"}, "hamqth": {"enabled": False}})[0]
    assert lg["st"] == "warn" and lg["go"] == "log-eqsl" and [i["id"] for i in lg["items"]] == ["qrz", "eqsl"] and lg["last_tx"] == 5.0
    assert P.group_state([{"st": "bad"}]) == "bad" and P.group_state([{"st": "wait"}, {"st": "ok"}]) == "ok" and P.log_node({}) == []
    assert P.gps_node({"enabled": True}, {"connected": True, "data": True, "fix": 0}, 99, 0.0)[0]["code"] == "nofix"
    assert P.kiss_node({"clients": 0}, {"enabled": True, "kiss_server": {"enabled": True, "port": 8002}})[0]["code"] == "noclient"
    app = P.app_node({"radios": R}, {**cfg, "igate": {"enabled": True}}, {"c24": {"rf_is": 4}, "gate_error": None}, "OH2ABC")
    assert [(r["id"], r["on"], r["n"]) for r in app["rows"]][:2] == [("rf_is", True, 4), ("is_rf", False, 0)]
    assert P.app_node({"radios": []}, {}, {}, "")["rows"] == []


def test_signal_path_api(tmp_path):
    from bmmonitor import signalpath as P
    from bmmonitor.app import Monitor
    mon = Monitor(tmp_path / "c.json", demo=True)
    d = P.build(mon)
    assert [n["kind"] for n in d["nodes"]] == ["bm"] and d["unused"][:2] == ["radio", "aprsis"]
    mon.update_config({"messaging": {"enabled": True, "login": "OH2ABC-3"}, "services": {"space": {"enabled": True}}, "log": {"my_call": "OH2ABC"},
                       "wsjtx": {"enabled": True}, "gps": {"enabled": True}, "acars": {"enabled": True}, "ais": {"enabled": True},
                       "propagation": {"enabled": True}, "winlink": {"enabled": True}})
    d = P.build(mon)
    assert {"aprsis", "services", "wsjtx", "gps", "track", "prop", "winlink"} <= {n["kind"] for n in d["nodes"]} and d["app"]["call"] == "OH2ABC"
    json.dumps(d)
    c = mon.hub.aprs
    c._handle_line("# aprsc 2.1", "OH2ABC-3")
    assert (c.n_rx, c.last_rx) == (0, None)                                                             # palvelimen omat rivit eivät ole paketteja
    c._handle_line("OH3XYZ-9>APRS,TCPIP*:>testi", "OH2ABC-3")
    assert c.n_rx == 1 and c.last_rx
    keys = {"radio", "kiss", "openspot", "gps", "wsjtx", "acars", "bm", "aprsis", "winlink", "log", "track", "prop", "hf", "services"}
    src = (Path(S.__file__).parent / "static" / "js" / "13-signaalin-reitti.js").read_text(encoding="utf-8")
    assert all(f"{k}: " in src for k in keys | set(P.SERVICES))                                               # jokaisella solmulla on nimi


# ---------------- Matkavahti ----------------
def _trip(tmp_path, **cfg):
    from bmmonitor.app import Monitor
    mon = Monitor(tmp_path / "c.json", demo=False)
    mon.update_config({"messaging": {"enabled": True, "login": "OH2ABC-3", "recipients": ["OH2ABC-7"]}, "trip": {"enabled": True, **cfg}})
    sent = []
    mon.hub.aprs.send = lambda to, text, source="", **k: sent.append((to, text))
    return mon, mon.trip, sent


def _item(i, lat, lon, typ="ROAD_WORK", severe=False, short="Tietyö: tie 3", **k):
    from bmmonitor.tripwatch import bbox
    geo = [[[lat, lon], [lat + 0.001, lon]]]
    return {"id": i, "type": typ, "severe": severe, "short": short, "geo": geo, "_bb": bbox(geo), "start": None, "end": None, **k}


def test_trip_geometry():
    from bmmonitor import tripwatch as W
    pos = (60.0, 25.0)
    assert round(W.course(pos, (61.0, 25.0))) == 0 and round(W.course(pos, (60.0, 26.0))) in (89, 90)
    p = W.offset(pos, 90, 20)
    al, cr = W.along_cross(pos, 90, p)
    assert abs(al - 20) < 0.3 and cr < 0.3
    north = lambda km, side=0.0: W.offset(W.offset(pos, 0, km), 90, side)                                    # noqa: E731
    ahead = lambda km, side=0.0, sev=False, crs=0, dest=None: W.item_ahead(_item("x", *north(km, side)), pos, crs, sev, 30, dest)   # noqa: E731
    assert 9.5 < ahead(10) < 10.5 and ahead(-3) is None and ahead(10, 5) is None                             # takana tai sivussa: ei
    assert ahead(25) is None and 24 < ahead(25, 0, True) < 26 and ahead(40, 0, True) is None                 # tietyö vain läheltä, vakava kauempaa
    assert ahead(20, 5, True) is not None and ahead(20, 9, True) is None
    east = W.offset(pos, 90, 40)                                                                             # tie kääntyy itään määränpäätä kohti
    assert W.item_ahead(_item("x", *W.offset(pos, 90, 12)), pos, 0, False, 30) is None
    assert W.item_ahead(_item("x", *W.offset(pos, 90, 12)), pos, 0, False, 30, east) is not None
    assert W.item_ahead(_item("x", *north(14)), pos, 0, False, 30, east) is None                             # kaukana väärässä suunnassa
    assert W.item_ahead(_item("x", *north(3)), pos, None, False, 30) is None                                 # suuntaa ei tiedetä
    assert W.cut("a" * 80).endswith("…") and len(W.cut("a" * 80)) == 67


def test_trip_config_and_track():
    from bmmonitor import tripwatch as W
    c = W.normalize_trip({"enabled": 1, "call": "oh2abc-9", "ahead_km": "500", "min_gap": 0, "dest": "KP20LE"}, {})
    assert (c["enabled"], c["call"], c["ahead_km"], c["min_gap"], c["dest"]["label"]) == (True, "OH2ABC-9", 100, 1, "KP20LE")
    assert W.normalize_trip({"dest": {"lat": 60.2, "lon": 24.9}}, c)["dest"]["label"].startswith("KP20") and W.normalize_trip({"dest": None}, c)["dest"] is None
    for bad in ({"call": "ei kutsu!"}, {"ahead_km": "x"}, {"dest": "höpö"}, {"dest": {"lat": 99, "lon": 1}}):
        with pytest.raises(ValueError):
            W.normalize_trip(bad, {})
    t = W.Track()
    t.add(60.0, 25.0, 1000)
    assert not t.moving(1000)
    t.add(60.0005, 25.0, 1060)                                                                               # 55 m: paikallaan heilumista
    assert not t.moving(1060)
    t.add(60.02, 25.0, 1120)
    assert t.moving(1120) and round(t.course) == 0 and 30 < t.speed < 90 and not t.moving(1120 + W.STOP_AFTER + 1)
    t.add(61.9, 25.0, 1180)                                                                                  # mahdoton hyppy: aloitetaan alusta
    assert t.course is None
    g = W.Track()
    g.add(60.0, 25.0, 1000, 90, 80)
    assert g.moving(1000) and g.course == 90


def test_trip_follow_and_sources(tmp_path):
    from bmmonitor import tripwatch as W
    mon, T, _ = _trip(tmp_path)
    assert T.follows("OH2ABC-9") and not T.follows("OH3XYZ-9") and T.is_filter() == ""
    T.on_is_line("OH2ABC-9>APK005,WIDE1-1,qAR,OH2XX:!6015.00N/02452.00E>")
    T.on_is_line("OH3XYZ-9>APK005,WIDE1-1,qAR,OH2XX:!6015.00N/02452.00E>")
    assert list(T.tracks) == ["aprs:OH2ABC-9"]
    now = time.time()
    T.on_device(60.2, 24.9, 0, 80, now)
    assert T.pick(now)[0] == "device" and T.pick(now + W.FRESH["device"] + 5)[0] == "aprs:OH2ABC-9"
    mon.update_config({"trip": {"call": "OH3XYZ-9"}})
    assert T.follows("OH3XYZ-9") and not T.follows("OH2ABC-9") and T.is_filter() == "b/OH3XYZ*" and "b/OH3XYZ*" in mon.hub.aprs._filter()
    assert T.country((60.2, 24.9)) == "FI" and T.country((60.1, 19.95)) == "FI" and T.warn_source("EE")["source"] == "meteoalarm"
    mon.update_config({"trip": {"enabled": False}})
    asyncio.run(T.tick())
    assert T.snapshot()["state"] == "off" and not T.tracks


def test_trip_tells_once(tmp_path, monkeypatch):
    from bmmonitor import tripwatch as W
    mon, T, sent = _trip(tmp_path, sms=True, ahead_km=30)
    pos, asked = (60.25, 24.87), []
    items = [_item("work", *W.offset(pos, 0, 6)), _item("acc", *W.offset(pos, 0, 18), typ="TRAFFIC_ANNOUNCEMENT", severe=True, short="Tie 3 Hyvinkää: onnettomuus"),
             _item("behind", *W.offset(pos, 180, 4)), _item("heavy", *W.offset(pos, 0, 3), typ="WEIGHT_RESTRICTION"),
             _item("lane", *W.offset(pos, 0, 25), severe=True, short="Tie 3: Tietyö, kaista suljettu"),
             _item("later", *W.offset(pos, 0, 5), start=time.time() + 90000)]

    async def nationwide(cc):
        asked.append(cc)
        return items

    async def wx(lat, lon, lang="fi"):
        return {"ok": True, "station": "Klaukkala", "keli": "Jäätä tiellä", "slippery": True, "lat": lat, "lon": lon}

    async def areas(cc, pts):
        box = [[(59.0, 20.0), (59.0, 30.0), (62.0, 30.0), (62.0, 20.0)]]
        w = [{"c": "yellow", "e": "Tuulivaroitus merelle", "t": "", "later": False}, {"c": "red", "e": "Lumisade", "t": "klo 18–24", "later": False},
             {"c": "orange", "e": "Lumisade", "t": "", "later": True}]
        return {"ok": True, "warnings": w, "areas": [{"n": "Uusimaa", "w": [0, 1, 2], "p": [box]}]}
    monkeypatch.setattr(mon.services.services["traffic"], "nationwide", nationwide)
    monkeypatch.setattr(mon.roadinfo, "roadwx", wx)
    monkeypatch.setattr(T, "areas", areas)
    now = time.time()
    T.on_device(*pos, 0, 80, now)
    asyncio.run(T.tick(now))
    s = T.snapshot()
    assert [e["kind"] for e in s["ahead"]] == ["traffic", "warn", "slip", "traffic"] and s["state"] == "moving" and asked == ["FI"]
    assert [e["line"] for e in s["ahead"]] == ["18 km: Tie 3 Hyvinkää: onnettomuus", "Lumisade (punainen), Uusimaa, klo 18–24",
                                               "Edessä: Liukasta: Jäätä tiellä, Klaukkala", "6 km: Tietyö: tie 3"]
    assert sent == [("OH2ABC-7", "18 km: Tie 3 Hyvinkää: onnettomuus")] and len(mon.watcher.alerts) == 1      # yksi kerrallaan, tärkein ensin
    for n in range(1, 6):
        T.on_device(pos[0], pos[1], 0, 80, now + 15 * n)
        asyncio.run(T.tick(now + 15 * n))
    al = [a for a in mon.watcher.alerts if a["service"] == "trip"]
    assert len(al) == 4 and len(sent) == 1 and asked == ["FI"]                                               # jokainen kerran; radioon väli; välimuisti
    assert al[2]["urgent"] and al[2]["level"] == "bad" and al[3]["pos"]
    T.on_device(*pos, 0, 80, now + 301)
    asyncio.run(T.tick(now + 301))
    assert len(sent) == 2 and sent[1][1].startswith("Lumisade (punainen)")
    assert not W.on_road("Tuulivaroitus merelle") and not W.on_road("Gale", "NO") and W.on_road("Storm", "NL") and W.on_road("Liikennesää", "FI")


def test_trip_radio_goes_to_followed_station(tmp_path, monkeypatch):
    mon, T, sent = _trip(tmp_path, sms=True)
    e = {"key": "traffic|1", "kind": "traffic", "prio": 0, "km": 4.0, "text": "Tie 4: onnettomuus", "severe": True, "pos": [60.0, 25.0], "ref": "1"}
    T.tell([e], 1000.0, "aprs:OH2ABC-9")
    assert sent == [("OH2ABC-9", "4 km: Tie 4: onnettomuus")]
    mon.quiet.cfg.update(enabled=True)
    monkeypatch.setattr(mon.hub, "quiet_fn", lambda: True)
    T.radio_at = 0
    T.tell([{**e, "key": "traffic|2"}], 5000.0, "aprs:OH2ABC-9")
    assert len(sent) == 1                                                                                    # hiljaiset tunnit
    T.radio_at = 0
    T.tell([{**e, "key": "warn|x", "kind": "warn", "km": None, "text": "Lumisade (punainen)", "here": True}], 9000.0, "aprs:OH2ABC-9")
    assert sent[-1] == ("OH2ABC-9", "Lumisade (punainen)")                                                    # punainen pääsee läpi


def test_trip_never_messages_another_station(tmp_path):
    """Toisen asemaa voi seurata, mutta radioviesti menee vain omille vastaanottajille."""
    mon, T, sent = _trip(tmp_path, sms=True, call="SM0XYZ-9")
    assert T.follows("SM0XYZ-9")
    T.tell([{"key": "traffic|1", "kind": "traffic", "prio": 0, "km": 4.0, "text": "E4: olycka", "severe": True, "pos": [59.3, 18.0], "ref": "1"}], 1000.0, "aprs:SM0XYZ-9")
    assert sent == [("OH2ABC-7", "4 km: E4: olycka")]


def test_trip_sweden_nationwide_query(tmp_path, monkeypatch):
    """Ruotsin haku koskee koko maata: sijaintia ei ole kyselyssä, ja hylätty kenttälista haetaan ilman kenttiä."""
    from bmmonitor import keys
    mon, _, _ = _trip(tmp_path)
    T, asked = mon.services.services["traffic"], []

    async def post(body):
        asked.append(body)
        if "<INCLUDE>" in body:
            raise RuntimeError("Invalid query attribute")
        return {"RESPONSE": {"RESULT": [{"Situation": []}]}}
    monkeypatch.setattr(keys, "trafikverket_key", lambda: "testi")
    monkeypatch.setattr(S, "trv_post", post)
    assert T.has_country("SE") and asyncio.run(T.nationwide("SE")) == []
    assert len(asked) == 3 and not any("WITHIN" in q for q in asked) and all("<FILTER/>" in q for q in asked)


def test_trip_arrival_and_stop(tmp_path, monkeypatch):
    from bmmonitor import tripwatch as W
    mon, T, _ = _trip(tmp_path, dest={"lat": 60.26, "lon": 24.87})
    monkeypatch.setattr(T, "look", lambda *a: asyncio.sleep(0, []))
    now = time.time()
    T.on_device(60.25, 24.87, 0, 50, now)
    asyncio.run(T.tick(now))
    assert mon.cfg["trip"]["dest"] is None                                                                    # perillä: määränpää pois
    T.on_device(60.25, 24.87, None, 0, now + W.STOP_AFTER + 30)
    asyncio.run(T.tick(now + W.STOP_AFTER + 30))
    assert T.snapshot()["state"] == "still" and T.snapshot()["ahead"] == []


def test_lithuania_road_weather():
    from bmmonitor import roadinfo as R
    base = {"surinkimo_data_unix": str(int(time.time()) - 600), "oro_temperatura": "-2.1", "dangos_temperatura": "-1.0", "matomumas": "2000",
            "sukibimo_koeficientas": "0.82", "vejo_greitis_vidut": "3", "vejo_greitis_maks": "6", "krituliu_tipas": "Kritulių nėra", "kelio_danga": "Sausa"}
    a = R.summarize_lt_wx(base)
    assert (a["air"], a["road"], a["vis"], a["keli"], a["precip"], a["slippery"]) == (-2.1, -1.0, 2.0, "Kuiva tie", "Pouta", False)
    assert R.summarize_lt_wx({**base, "kelio_danga": "Šlapia"})["slippery"] and R.summarize_lt_wx({**base, "kelio_danga": "Apledėjusi"})["keli"] == "Jäätä tiellä"
    assert R.summarize_lt_wx({**base, "sukibimo_koeficientas": "0.3"})["slippery"] and R.summarize_lt_wx({**base, "surinkimo_data_unix": "1000"}) is None


def test_trip_has_no_repeater_data():
    """RepeaterBookin ehdot (sovellus 180): ei reitti- tai läheisyyshakua, GPS-pohjaista valintaa, karttaa eikä autonäkymää."""
    root = Path(S.__file__).parent
    code = "\n".join(ln for ln in (root / "tripwatch.py").read_text(encoding="utf-8").split('"""', 2)[2].splitlines())
    for name, src in (("tripwatch.py", code), *((p.name, p.read_text(encoding="utf-8")) for p in (root / "static" / "js").glob("*.js")
                                               if p.name.startswith(("06-", "10-", "14-")))):
        assert "repeaterbook" not in src.lower(), name
    assert "sral" not in code.lower() and "toistin" not in code.lower() and "repeater" not in code.lower()   # Matkavahti ei näytä toistimia mistään
    app = (root / "app.py").read_text(encoding="utf-8")
    users = [p.name for p in root.glob("*.py") if p.name != "repeaterbook.py" and ".repeaterbook" in p.read_text(encoding="utf-8")]
    assert set(users) <= {"app.py", "sral.py"} and app.count("mon.repeaterbook") == 2                         # vain CHIRP-osion reitit
    from bmmonitor import repeaterbook as RB
    rows = RB.parse_results({"results": [{"Callsign": "OH2RAA", "Frequency": "145.600", "Lat": "60.2", "Long": "24.9", "Nearest City": "Espoo"}]})
    assert "60.2" not in json.dumps(rows) and "24.9" not in json.dumps(rows)                                  # sijaintia ei oteta edes talteen
