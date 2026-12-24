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
    keys = {"radio", "kiss", "openspot", "gps", "wsjtx", "acars", "bm", "aprsis", "winlink", "log", "track", "prop", "services"}
    src = (Path(S.__file__).parent / "static" / "js" / "13-signaalin-reitti.js").read_text(encoding="utf-8")
    assert all(f"{k}: " in src for k in keys | set(P.SERVICES))                                               # jokaisella solmulla on nimi
