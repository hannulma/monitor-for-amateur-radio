"""0.47: ohjattu käyttöönotto käyttötavan mukaan."""
import re
from pathlib import Path

import pytest


def test_use_profiles_config(tmp_path):
    from bmmonitor.app import Monitor, USE_PROFILES
    mon = Monitor(tmp_path / "c.json", demo=True)
    assert mon.cfg["use_profiles"] == []
    mon.update_config({"use_profiles": ["car", "dmr"]})
    assert mon.cfg["use_profiles"] == ["dmr", "car"]                  # järjestys vakio
    with pytest.raises(ValueError):
        mon.update_config({"use_profiles": ["kaikki"]})
    with pytest.raises(ValueError):
        mon.update_config({"use_profiles": "dmr"})
    mon.update_config({"use_profiles": []})
    assert mon.cfg["use_profiles"] == []
    # käyttöliittymän valinnat ja välilehtikartta vastaavat palvelinta
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    html = (root / "index.html").read_text(encoding="utf-8")
    js = (root / "js" / "12-ohjeet-ja-tarkistus.js").read_text(encoding="utf-8")
    assert set(re.findall(r'data-use="([a-z]+)"', html)) == set(USE_PROFILES)
    m = re.search(r"const OB_USE = \{(.*?)\};", js, re.S).group(1)
    assert set(re.findall(r"(\w+): \[", m)) == set(USE_PROFILES)
    from bmmonitor.app import HIDEABLE_TABS
    assert set(re.findall(r'"([a-z]+)"', m)) <= set(HIDEABLE_TABS)
    assert len(re.findall(r'class="obstep" data-ob="(\d)"', html)) == 6


NWS = {"features": [
    {"properties": {"id": "urn:oid:2.49.0.1.840.0.abc", "status": "Actual", "messageType": "Alert", "event": "Winter Storm Warning",
                    "severity": "Severe", "headline": "Winter Storm Warning issued", "description": "Heavy snow.",
                    "areaDesc": "North St. Louis; Northern Cook", "sent": "2026-12-24T08:59:00-06:00",
                    "onset": "2026-12-24T08:59:00-06:00", "ends": "2099-12-24T18:00:00-06:00", "references": []}},
    {"properties": {"id": "urn:oid:2.49.0.1.840.0.def", "status": "Test", "messageType": "Alert", "event": "Test"}},
    {"properties": {"id": "urn:oid:2.49.0.1.840.0.ghi", "status": "Actual", "messageType": "Alert", "event": "Wind Advisory",
                    "severity": "Moderate", "headline": "Wind Advisory", "areaDesc": "Cass", "expires": "2099-01-01T00:00:00Z"}}]}

SQ = [[-123.5, 49.0], [-122.5, 49.0], [-122.5, 49.6], [-123.5, 49.6], [-123.5, 49.0]]
ECCC = {"features": [
    {"geometry": {"type": "Polygon", "coordinates": [SQ]},
     "properties": {"feature_id": "f1", "alert_code": "WW", "alert_type": "warning", "alert_name_en": "wind warning",
                    "alert_name_fr": "avertissement de vents", "risk_colour_en": "orange", "status_en": "issued",
                    "validity_datetime": "2026-12-24T10:00:00.000Z", "event_end_datetime": "2099-12-25T04:00:00.000Z",
                    "alert_text_en": "Strong winds.", "feature_name_en": "Metro Vancouver", "publication_datetime": "2026-12-24T10:00:00Z"}},
    {"geometry": {"type": "MultiPolygon", "coordinates": [[[[-80, 40], [-79, 40], [-79, 41], [-80, 40]]]]},
     "properties": {"feature_id": "f2", "alert_code": "SPS", "alert_type": "statement", "alert_name_en": "special weather statement",
                    "risk_colour_en": None, "status_en": "continued", "feature_name_en": "Elsewhere",
                    "event_end_datetime": "2099-12-25T04:00:00.000Z"}},
    {"geometry": {"type": "Polygon", "coordinates": [SQ]},
     "properties": {"feature_id": "f1", "alert_code": "FG", "alert_name_en": "fog advisory", "risk_colour_en": "yellow",
                    "status_en": "ended", "feature_name_en": "Metro Vancouver"}}]}


def test_north_america_warnings(monkeypatch):
    import asyncio
    import json
    from bmmonitor import services as S
    items = S.parse_nws(NWS)
    assert [(w["event"], w["color"], w["areas"][0]["name"]) for w in items] == [
        ("Winter Storm Warning", "orange", "North St. Louis"), ("Wind Advisory", "yellow", "Cass")]   # Test-viesti pois
    e = S.parse_eccc(ECCC, "fr")
    assert e[0]["event"] == "Avertissement de vents" and e[0]["color"] == "orange" and e[1]["color"] == "yellow"
    assert e[0]["areas"][0]["polygons"][0][0] == (49.0, -123.5) and e[2]["msgType"] == "Cancel"

    class Hub:
        cfg = {"warnings": {"source": "eccc", "min_color": "yellow", "areas": []}, "location": {"lat": 49.28, "lon": -123.12}}
        def touch(self): pass
        def alert(self, *a, **k): self.sent.append(a)
        sent = []
    urls = []

    async def fake(url, timeout=40, headers=None):
        urls.append((url, headers))
        return json.dumps(ECCC if "gc.ca" in url else NWS)
    monkeypatch.setattr(S, "fetch_text", fake)
    w = S.Warnings(Hub())
    asyncio.run(w.check())
    assert [x["event"] for x in w.active] == ["Wind warning"] and w.active[0]["here"] == "Metro Vancouver"   # vain oma alue, ei päättyneitä
    assert "bbox=-123.7,48.7,-122.5,49.9" in urls[-1][0] and "MonitorForAmateurRadio" in urls[-1][1]["User-Agent"]
    Hub.cfg["warnings"]["source"] = "nws"
    Hub.cfg["warnings"]["min_color"] = "orange"
    w = S.Warnings(Hub())
    asyncio.run(w.check())
    assert [x["event"] for x in w.active] == ["Winter Storm Warning"]
    assert "point=49.28,-123.12" in urls[-1][0] and urls[-1][1]["Accept"] == "application/geo+json"
    old = json.loads(json.dumps(S.DEFAULT_SERVICES))
    out, _ = S.normalize_services({"warnings": {"source": "nws"}}, old)
    assert out["warnings"]["source"] == "nws"
    out, _ = S.normalize_services({"warnings": {"source": "xyz"}}, old)
    assert out["warnings"]["source"] == "fmi"


TRV = {"RESPONSE": {"RESULT": [{"Situation": [
    {"Id": "S1", "Deviation": [
        {"Id": "D1", "Header": "Olycka med flera fordon", "MessageType": "Olycka", "MessageCode": "Olycka",
         "RoadNumber": "Väg 40", "RoadNumberNumeric": 40, "SeverityCode": 5, "LocationDescriptor": "Väg 40 vid Borås",
         "CreationTime": "2026-12-24T16:00:00.000+01:00", "VersionTime": "2026-12-24T16:05:00.000+01:00",
         "EndTime": "2099-12-24T20:00:00.000+01:00", "Geometry": {"Point": {"WGS84": "POINT (12.94 57.72)"}}},
        {"Id": "D2", "Header": "Beläggningsarbete", "MessageType": "Vägarbete", "RoadNumber": "E6",
         "Geometry": {"Line": {"WGS84": "LINESTRING (11.97 57.70, 11.98 57.71)"}}}]},
    {"Id": "S2", "Deleted": True, "Deviation": [{"Id": "D3", "MessageType": "Olycka"}]}]}]}}


def test_trafikverket(monkeypatch):
    import asyncio
    import json
    from bmmonitor import services as S, keys
    items = S.parse_trafikverket(TRV)
    assert [(i["id"], i["type"], i["severe"]) for i in items] == [("D1", "TRAFFIC_ANNOUNCEMENT", True), ("D2", "ROAD_WORK", False)]
    assert items[0]["short"] == "Olycka: Olycka med flera fordon, Väg 40" and items[1]["geo"][0][0] == [57.7, 11.97]
    q = S.trv_query('a"b<', (57.7, 12.0), 30)
    assert "authenticationkey='a\"b&lt;'" in q and 'value="12.0000 57.7000" radius="30000m"' in q
    assert 'namespace="Road.TrafficInfo"' in q and "<FILTER/>" in S.trv_query("k")
    with pytest.raises(ValueError):
        S.parse_trafikverket({"RESPONSE": {"RESULT": [{"ERROR": {"MESSAGE": "Invalid key"}}]}})

    class Resp:
        def __init__(self, status, body): self.status, self.body = status, body
        async def text(self): return self.body
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
    sent = []

    class Sess:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        def post(self, url, data=None, headers=None):
            sent.append(data.decode())
            if 'schemaversion="1.6"' in data.decode():
                return Resp(400, '{"RESPONSE":{"RESULT":[{"ERROR":{"MESSAGE":"ObjectType \'Situation\' does not exists."}}]}}')
            if 'limit="1"' in data.decode():
                return Resp(200, '{"RESPONSE":{"RESULT":[{"Situation":[]}]}}')
            bad = '{"RESPONSE":{"RESULT":[{"ERROR":{"SOURCE":"Request","MESSAGE":"Invalid query attribute"}}]}}'
            return Resp(400, bad) if "WITHIN" in data.decode() else Resp(200, json.dumps(TRV))
    monkeypatch.setattr(S, "http_session", lambda t=40: Sess())
    monkeypatch.setattr(keys, "trafikverket_key", lambda: "KEY")

    class Hub:
        cfg = {"traffic": {"source": "trafikverket", "radius_km": 30, "types": ["TRAFFIC_ANNOUNCEMENT", "ROAD_WORK"],
                           "use_location": True, "roads": []}, "location": {"lat": 57.72, "lon": 12.94}}
        def touch(self): pass
        def alert(self, *a, **k): pass
    t = S.Traffic(Hub())
    asyncio.run(t.check())
    assert len(sent) == 5 and 'schemaversion="1.5"' in sent[1] and t._trv_obj == ("Road.TrafficInfo", "1.5")
    assert "INCLUDE" in sent[2] and "INCLUDE" not in sent[3] and "WITHIN" not in sent[4]   # → koko maa
    assert [i["id"] for i in t.active] == ["D1"] and t.active[0]["km"] == 0.0   # D2 Göteborgissa, yli 30 km
    monkeypatch.setattr(keys, "trafikverket_key", lambda: "")
    with pytest.raises(ValueError):
        asyncio.run(S.Traffic(Hub()).check())
    old = json.loads(json.dumps(S.DEFAULT_SERVICES))
    out, _ = S.normalize_services({"traffic": {"source": "trafikverket"}}, old)
    assert out["traffic"]["source"] == "trafikverket"
