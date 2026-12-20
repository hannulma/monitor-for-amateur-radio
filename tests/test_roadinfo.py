import asyncio

from bmmonitor import roadinfo
from bmmonitor.roadinfo import RoadInfo, parse_meta, parse_trains, summarize_wx


def test_parse_meta_and_trains():
    meta = parse_meta({"data": {"currentlyRunningTrains": [
        {"trainNumber": 9, "departureDate": "2026-12-20", "commuterLineid": None,
         "trainType": {"name": "IC", "trainCategory": {"name": "Long-distance"}}, "operator": {"shortCode": "vr"},
         "first": [{"station": {"name": "Helsinki asema", "shortCode": "HKI"}}],
         "last": [{"station": {"name": "Joensuu asema", "shortCode": "JNS"}}]},
        {"trainNumber": 8501, "departureDate": "2026-12-20", "commuterLineid": "R",
         "trainType": {"name": "HL", "trainCategory": {"name": "Commuter"}}, "operator": {"shortCode": "vr"},
         "first": [], "last": []}]}})
    assert meta[(9, "2026-12-20")]["cat"] == "long"
    assert meta[(9, "2026-12-20")]["from"] == "Helsinki"
    assert meta[(8501, "2026-12-20")]["line"] == "R"
    geo = {"features": [
        {"geometry": {"coordinates": [24.9, 60.2]}, "properties": {"trainNumber": 9, "departureDate": "2026-12-20",
                                                                   "speed": 120, "timestamp": "2026-12-20T10:00:00Z"}},
        {"geometry": {"coordinates": [25.0, 60.3]}, "properties": {"trainNumber": 1, "departureDate": "2026-12-20",
                                                                   "speed": 0, "timestamp": "2026-12-20T10:00:00Z"}}]}
    t = parse_trains(geo, meta)
    assert len(t) == 2
    a = [x for x in t if x["num"] == 9][0]
    assert a["lat"] == 60.2 and a["lon"] == 24.9 and a["speed"] == 120 and a["to"] == "Joensuu"


def _v(name, value, fi="", en=""):
    return {"name": name, "value": value, "sensorValueDescriptionFi": fi, "sensorValueDescriptionEn": en,
            "measuredTime": "2026-12-20T10:00:00Z"}


def test_summarize_wx_slippery():
    s = summarize_wx([_v("ILMA", -3.2), _v("TIE_1", -2.1), _v("KELI_1", 7, "Jäinen", "Icy"), _v("KESKITUULI", 4)])
    assert s["slippery"] and s["keli"] == "Jäinen" and s["air"] == -3.2 and s["road"] == -2.1 and s["wind"] == 4
    assert summarize_wx([_v("KELI_1", 7, "Jäinen", "Icy")], "en")["keli"] == "Icy"
    dry = summarize_wx([_v("ILMA", 5), _v("TIE_1", 4), _v("KELI_1", 1, "Kuiva", "Dry")])
    assert not dry["slippery"]
    wet_cold = summarize_wx([_v("TIE_1", -0.5), _v("KELI_1", 3, "Märkä", "Wet")])
    assert wet_cold["slippery"]
    assert summarize_wx([_v("KITKA1_LUKU", 0.25)])["slippery"]
    assert summarize_wx([_v("VAROITUS_1", 2, "Varoitus", "Warning")])["slippery"]


def test_demo_roadinfo():
    r = RoadInfo(None, demo=True)
    t = asyncio.run(r.trains_near(60.2, 24.9, 50))
    assert t and {"long", "commuter", "cargo"} <= {x["cat"] for x in t}
    w = asyncio.run(r.roadwx(60.2, 24.9))
    assert w["ok"] and w["station"]
    c = asyncio.run(r.cams_near(60.2, 24.9, 20))
    assert c and c[0]["imgs"][0].startswith("https://weathercam.digitraffic.fi/")
    assert roadinfo.km(60, 25, 60, 25) == 0
