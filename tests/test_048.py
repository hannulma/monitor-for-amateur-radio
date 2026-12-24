"""0.48: varoitusten ajat käyttäjän kielellä, hiljaiset tunnit ja lähteet kotisijainnin mukaan."""
import asyncio
import json
import time
from pathlib import Path

import pytest

from bmmonitor import services as S
from bmmonitor.i18n import LANGS, NOW_WORD, WEEKDAY_SHORT, set_lang


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


def _at(days, h, m=0):
    t = time.localtime(time.time() + days * 86400)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, m, 0, 0, 0, -1))


def test_span_languages():
    assert set(WEEKDAY_SHORT) == set(NOW_WORD) == set(LANGS) and all(len(v) == 7 for v in WEEKDAY_SHORT.values())
    a, b = _at(1, 14), _at(2, 12, 30)
    wa, wb = time.localtime(a).tm_wday, time.localtime(b).tm_wday
    assert S._span(a, b) == f"{WEEKDAY_SHORT['fi'][wa]} 14–{WEEKDAY_SHORT['fi'][wb]} 12.30"
    set_lang("en")
    assert S._span(a, b) == f"{WEEKDAY_SHORT['en'][wa]} 14:00–{WEEKDAY_SHORT['en'][wb]} 12:30"
    assert S._span(time.time() - 60, None) == "now"
    w = {"event": "Wind warning", "color": "yellow", "msgType": "Alert", "onset": time.time() - 60, "expires": _at(1, 0), "params": {}}
    assert S.short_ma(w) == "Yellow: Wind warning, now–24:00"            # keskiyö = saman päivän 24
    assert S.short_ma({**w, "msgType": "Cancel"}) == "Cancelled: Yellow: Wind warning"
    for lang in LANGS:                                                    # suomea ei jää muihin kieliin
        set_lang(lang)
        assert S._span(time.time() - 60, None) == NOW_WORD[lang]
    set_lang("en")
    assert "nyt" in S.short_warning({"event": "Liikennesää", "color": "yellow", "onset": time.time() - 60, "expires": None, "params": {}})


CAP = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><content><alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">
<identifier>urn:oid:1.2.3</identifier><msgType>Alert</msgType>
<info><language>fi-FI</language><event>Tuulivaroitus maa-alueille</event><area><areaDesc>Uusimaa</areaDesc></area></info>
<info><language>sv-FI</language><event>Vindvarning</event><area><areaDesc>Nyland</areaDesc></area></info>
<info><language>en-GB</language><event>Wind warning</event><area><areaDesc>Uusimaa EN</areaDesc></area></info>
</alert></content></entry></feed>"""


def test_fmi_feed_language():
    ev = {lang: S.parse_cap_feed(CAP, lang)[0] for lang in ("fi", "sv", "en", "de")}
    assert [ev[x]["event"] for x in ("fi", "sv", "en", "de")] == ["Tuulivaroitus maa-alueille", "Vindvarning", "Wind warning", "Wind warning"]
    assert ev["sv"]["areas"][0]["name"] == "Nyland" and len({w["id"] for w in ev.values()}) == 1


def test_quiet_rules():
    from bmmonitor.quiet import is_quiet, normalize_quiet, parse_hm
    assert parse_hm("22:00") == parse_hm("22.00") == parse_hm("22") == 1320 and parse_hm("24:00") is None and parse_hm("x") is None
    c = normalize_quiet({"enabled": True, "from": "22:00", "to": "7"}, {})
    assert c == {"enabled": True, "from": "22:00", "to": "07:00"}
    assert [is_quiet(c, _at(0, h, m)) for h, m in ((21, 59), (22, 0), (2, 0), (6, 59), (7, 0), (12, 0))] == [False, True, True, True, False, False]
    d = normalize_quiet({"from": "12:00", "to": "13:00"}, c)             # saman päivän jakso
    assert is_quiet(d, _at(0, 12, 30)) and not is_quiet(d, _at(0, 2))
    assert not is_quiet({**c, "enabled": False}, _at(0, 2)) and not is_quiet({}, _at(0, 2))
    with pytest.raises(ValueError):
        normalize_quiet({"from": "kello kymmenen"}, {})
    with pytest.raises(ValueError):
        normalize_quiet({"enabled": True, "from": "22:00", "to": "22:00"}, {})


def test_quiet_alerts(tmp_path, monkeypatch):
    from bmmonitor import quiet
    from bmmonitor.app import Monitor
    mon = Monitor(tmp_path / "c.json", demo=True)
    assert mon.cfg["quiet"]["enabled"] is False
    mon.cfg["messaging"].update(enabled=True, recipients=["OH2ABC-7"])
    sent = []
    monkeypatch.setattr(mon.hub.aprs, "send", lambda to, text, source="": sent.append(text))
    night = {"on": True}
    monkeypatch.setattr(quiet, "is_quiet", lambda cfg, ts=None: bool(cfg.get("enabled")) and night["on"])
    mon.push.last_seq = mon.watcher.seq
    mon.update_config({"quiet": {"enabled": True}})
    assert mon.snapshot()["quiet"] is True
    hub = mon.services
    hub.alert("warnings", "⚠ Oranssi", "", "oranssi", "bad")
    hub.alert("radiation", "Säteily", "", "säteily", "bad")
    hub.alert("warnings", "⚠ Punainen", "", "punainen", "bad", {"urgent": True})
    mon.watcher.device_alert({"callsign": "OH2ABC", "id": 1}, False)
    mon.hub.announce("", "testi", source="testi")
    assert sent == ["punainen", "testi"]                                  # radioon vain punainen ja oma testi
    got = {a.get("title") or a["kind"]: bool(a.get("quiet")) for a in mon.watcher.alerts}
    assert got == {"⚠ Oranssi": True, "Säteily": True, "⚠ Punainen": False, "laite_pois": True}   # kaikki jäävät listaan
    assert [a["title"] for a in mon.push._new_alerts()] == ["⚠ Punainen"]
    assert sum(e.get("status") == "hiljaiset tunnit" for e in mon.hub.log) >= 2
    mon.quiet.tick()
    assert len(mon.quiet.held) == 3
    night["on"] = False                                                   # tunnit päättyivät → yksi yhteenveto, ei radioon
    mon.quiet.tick()
    mon.quiet.tick()
    top = mon.watcher.alerts[0]
    assert top["service"] == "quiet" and top["title"].endswith(": 3") and not top.get("quiet") and "Säteily" in top["body"]
    assert sum(a.get("service") == "quiet" for a in mon.watcher.alerts) == 1 and sent == ["punainen", "testi"]
    night["on"] = True                                                    # poiskytkentä kesken: ei yhteenvetoa
    hub.alert("lightning", "Salamoita", "", None, "bad")
    n = len(mon.watcher.alerts)
    mon.update_config({"quiet": {"enabled": False}})
    assert len(mon.watcher.alerts) == n and mon.quiet.held == []


def test_red_warning_is_urgent(monkeypatch):
    got = []

    class Hub:
        cfg = {"warnings": {"source": "nws", "min_color": "yellow", "areas": []}, "location": {"lat": 45.0, "lon": -93.0}}

        def touch(self): pass

        def alert(self, name, title, body, sms, level, extra=None): got.append((title, bool((extra or {}).get("urgent"))))
    feats = []

    async def fake(url, timeout=40, headers=None):
        return json.dumps({"features": feats})
    monkeypatch.setattr(S, "fetch_text", fake)
    w = S.Warnings(Hub())
    asyncio.run(w.check())
    for i, sev in enumerate(("Extreme", "Severe")):
        feats.append({"properties": {"id": str(i), "status": "Actual", "messageType": "Alert", "event": sev, "severity": sev,
                                     "areaDesc": "X", "sent": f"2026-12-24T0{i}:00:00Z", "ends": "2099-01-01T00:00:00Z"}})
    asyncio.run(w.check())
    assert [u for _, u in got] == [True, False]


def test_suggested_sources(tmp_path, monkeypatch):
    from bmmonitor import keys
    from bmmonitor.app import Monitor
    monkeypatch.setattr(keys, "trafikverket_key", lambda: "KEY")
    assert set(S.CC_METEOALARM.values()) == set(S.MA_COUNTRIES) - {"finland"}
    assert S.suggest_sources("") == {} and "warnings" not in S.suggest_sources("JP")
    mon = Monitor(tmp_path / "c.json", demo=True)
    for s in mon.cfg["services"].values():                                # tyhjä asennus: mikään palvelu ei ole päällä
        if "enabled" in s:
            s["enabled"] = False
    svc = lambda: mon.cfg["services"]  # noqa: E731

    def wizard(loc):
        mon.update_config({"services": {"location": {"text": loc}}})
        mon.update_config({"services": {"auto_sources": True}})
    wizard("59.33, 18.06")
    assert (svc()["warnings"]["source"], svc()["warnings"]["country"], svc()["traffic"]["source"]) == ("meteoalarm", "sweden", "trafikverket")
    assert svc()["aurora"]["source"] == "noaa" and not svc()["warnings"]["enabled"]        # mitään ei kytketä päälle
    wizard("44.98, -93.27")
    assert svc()["warnings"]["source"] == "nws" and svc()["warnings"]["source_by"] == "auto"
    mon.update_config({"services": {"warnings": {"source": "nws", "enabled": True}}})       # päälle samalla lähteellä: yhä ehdotus
    wizard("49.28, -123.12")
    assert svc()["warnings"]["source"] == "eccc"
    wizard("35.68, 139.69")                                                                 # Japani: ei varoituslähdettä
    assert svc()["warnings"]["source_by"] == svc()["traffic"]["source_by"] == "none" and svc()["aurora"]["source_by"] == "auto"
    wizard("49.28, -123.12")
    assert svc()["warnings"]["source_by"] == "auto"
    mon.update_config({"services": {"warnings": {"source": "fmi"}}})                        # oma valinta asetuksissa
    assert svc()["warnings"]["source_by"] == "user"
    wizard("52.52, 13.40")
    assert svc()["warnings"]["source"] == "fmi" and svc()["warnings"]["source_by"] == "user"   # ei muutu
    old = json.loads(json.dumps(S.DEFAULT_SERVICES))                                       # vanha asennus: käytössä oleva jää
    old["warnings"].update(enabled=True, source="meteoalarm", country="germany", areas=["Berlin"])
    assert "warnings" not in S.apply_sources(old, "US") and old["warnings"]["country"] == "germany"


def test_quiet_ui():
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    html = (root / "index.html").read_text(encoding="utf-8")
    js = (root / "js" / "08-viestit-ja-laitteet.js").read_text(encoding="utf-8")
    assert 'data-sgo="cfg-quiet"' in html and 'data-sg="cfg-quiet"' in html and 'id="obSrc"' in html
    assert "if (a.quiet) return;" in js and "!a.quiet" in js


# ---------- varoitusalueet kartalle ----------
SQ = [[24.0, 60.0], [25.0, 60.0], [25.0, 61.0], [24.0, 61.0], [24.0, 60.0]]


def _mon(**w):
    class M:
        cfg = {"services": {"warnings": {"source": "fmi", "country": "", "traffic_weather": True, **w}}}
    return M()


def test_simplify():
    from bmmonitor import warnareas as W
    import math
    ring = [(60 + math.sin(a / 200 * 2 * math.pi), 25 + 2 * math.cos(a / 200 * 2 * math.pi)) for a in range(201)]
    s = W.simplify(ring, 0.02)
    assert 8 < len(s) < 60 and s[0] == s[-1]
    assert max(min(math.hypot(a - c, (b - d) * .5) for c, d in ring) for a, b in s) < 0.01        # pisteet pysyvät rajalla
    assert W.simplify([(60, 25), (60.0001, 25), (60.0001, 25.0001), (60, 25.0001), (60, 25)], 0.01) == []     # katoaa kokonaan
    hole = {"type": "Polygon", "coordinates": [SQ, [[24.4, 60.4], [24.6, 60.4], [24.6, 60.6], [24.4, 60.4]]]}
    assert len(W.geo_polys(hole)[0]) == 2 and W.geo_polys(hole)[0][0][0] == (60.0, 24.0) and W.geo_polys(None) == []


def test_warnareas_fmi(monkeypatch):
    from bmmonitor import warnareas as W
    far = "2099-01-01T00:00:00+00:00"

    def alert(i, color, extra="", poly="60,24 60,25 61,25 61,24 60,24", typ="Alert", refs="", end=far):
        return (f"<entry><content><alert xmlns='urn:oasis:names:tc:emergency:cap:1.2'><identifier>urn:oid:{i}</identifier><msgType>{typ}</msgType>"
                f"<references>{refs}</references><sent>2026-12-24T10:00:00+02:00</sent><info><language>fi-FI</language><event>Tuulivaroitus</event>"
                f"<description>Tuuli: Kovaa tuulta.</description><expires>{end}</expires>{extra}<parameter><valueName>color</valueName><value>{color}</value>"
                f"</parameter><area><areaDesc>Uusimaa</areaDesc><polygon>{poly}</polygon></area></info></alert></content></entry>")
    code = "<eventCode><valueName>x</valueName><value>trafficWeather</value></eventCode>"
    feed = "<feed xmlns='http://www.w3.org/2005/Atom'>" + alert(1, "yellow") + alert(2, "red") + alert(3, "orange", code) \
        + alert(4, "yellow", poly="65,24 65,25 66,25 66,24 65,24") + alert(5, "orange", typ="Cancel", refs="a,urn:oid:4,b") \
        + alert(6, "red", end="2020-01-01T00:00:00+00:00") + "</feed>"
    n = []

    async def fake(url, timeout=40, headers=None):
        n.append(url)
        return feed
    monkeypatch.setattr(W, "fetch_text", fake)
    m = _mon()
    w = W.WarnAreas(m)
    r = asyncio.run(w.get((19, 59, 32, 70)))
    assert r["ok"] and "bbox" not in r and [x["c"] for x in r["warnings"]] == ["red", "orange", "yellow"]     # peruttu ja päättynyt pois
    assert len(r["areas"]) == 1 and r["areas"][0]["w"] == [0, 1, 2] and r["areas"][0]["n"] == "Uusimaa"       # sama alue vain kerran
    assert r["warnings"][0]["d"] == "Kovaa tuulta." and r["warnings"][0]["e"] == "Tuulivaroitus"
    asyncio.run(w.get((19, 59, 20, 60)))
    assert len(n) == 1                                                                                        # välimuisti
    m.cfg["services"]["warnings"]["traffic_weather"] = False
    assert [x["c"] for x in asyncio.run(w.get((19, 59, 32, 70)))["warnings"]] == ["red", "yellow"]


def test_warnareas_meteoalarm(tmp_path, monkeypatch):
    from bmmonitor import warnareas as W
    cap = "urn:oasis:names:tc:emergency:cap:1.2"

    def entry(i, color, geo):
        return (f"<entry><title>{color} Wind Warning issued for X</title><c:identifier>{i}</c:identifier><c:event>wind</c:event>"
                f"<c:areaDesc>A{i}</c:areaDesc><c:expires>2099-01-01T00:00:00+00:00</c:expires>{geo}</entry>")

    def gc(k, v):
        return f"<c:geocode><valueName>{k}</valueName><value>{v}</value></c:geocode>"
    feed = f"<feed xmlns='http://www.w3.org/2005/Atom' xmlns:c='{cap}'>" + entry(1, "Yellow", gc("EMMA_ID", "XX001")) \
        + entry(2, "Orange", gc("NUTS3", "XX11")) + entry(3, "Red", "<c:polygon>50,10 50,11 51,11 50,10</c:polygon>") + "</feed>"
    geo = {"features": [{"properties": {"code": "XX001"}, "geometry": {"type": "Polygon", "coordinates": [SQ]}}]}
    urls = []

    async def fake(url, timeout=40, headers=None):
        urls.append(url)
        if "repository/tree" in url:
            return json.dumps([{"path": "MeteoAlarm_Geocodes_2026_11_13.json"}, {"path": "MeteoAlarm_Geocodes_2027_01_02.json"},
                               {"path": "MeteoAlarm_Geocodes-Aliases_2027_01_02.csv"}])
        return feed

    gate = {}

    async def get(self, url):
        urls.append(url)
        await gate["open"].wait()
        return json.dumps(geo).encode() if url.endswith(".json") else b"CODE,ALIAS_CODE,ALIAS_TYPE\nXX001,XX11,NUTS3\n"
    monkeypatch.setattr(W, "fetch_text", fake)
    monkeypatch.setattr(W.Geocodes, "_get", get)

    async def go():
        gate["open"] = asyncio.Event()
        w = W.WarnAreas(_mon(source="meteoalarm", country="germany"), tmp_path)
        a = await w.get((5, 47, 15, 55))
        gate["open"].set()
        await w.geo._task
        w.cache.clear()
        return a, await w.get((5, 47, 15, 55))
    first, r = asyncio.run(go())
    assert first["busy"] and "31" in first["note"] and [x["c"] for x in first["warnings"]] == ["red"]         # syötteen omat rajat heti
    assert not r["note"] and [x["c"] for x in r["warnings"]] == ["red", "orange", "yellow"]
    assert r["warnings"][0]["e"] == "Wind" and "DWD" in r["name"] and "MeteoAlarm" in r["name"]
    assert any("2027_01_02.json" in u for u in urls)                                                          # uusin tiedosto
    n = len(urls)

    async def again():                                                                                        # uusi käynnistys: rajat levyltä
        return await W.WarnAreas(_mon(source="meteoalarm", country="germany"), tmp_path).get((5, 47, 15, 55))
    assert json.dumps(asyncio.run(again())["areas"]) == json.dumps(r["areas"]) and len(urls) == n + 1


def test_warnareas_nws(monkeypatch):
    from bmmonitor import warnareas as W

    async def fake(url, timeout=40, headers=None):
        if url.startswith("https://api.weather.gov/"):
            return json.dumps({"features": [{"properties": {"id": "b", "severity": "Extreme"}}]})
        assert "geometry=23,59,26,62" in url
        return json.dumps({"features": [{"properties": {"cap_id": i, "prod_type": "X " + i, "ends": "2099-01-01T00:00:00Z"},
                                         "geometry": {"type": "Polygon", "coordinates": [SQ]}} for i in ("a", "b", "b")]})
    monkeypatch.setattr(W, "fetch_text", fake)
    w = W.WarnAreas(_mon(source="nws"))
    r = asyncio.run(w.get((23.2, 59.4, 25.9, 61.2)))
    assert [(x["c"], x["e"]) for x in r["warnings"]] == [("red", "X b"), ("yellow", "X a")] and list(r["bbox"]) == [23, 59, 26, 62]
    assert len(r["areas"]) == 1
    assert asyncio.run(w.get((-180, -80, 180, 80)))["note"]                                                   # koko maailmaa ei haeta

    async def bad(url, timeout=40, headers=None):
        raise OSError("x")
    monkeypatch.setattr(W, "fetch_text", bad)
    assert asyncio.run(W.WarnAreas(_mon(source="nws")).get((23, 59, 26, 62)))["ok"] is False


# ---------- Ruotsin kelikamerat ja ajokeli ----------
def _iso_now(ago=0):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(time.time() - ago, timezone.utc).isoformat()


def _wxpoint(name, pos, ago=300, **surface):
    return {"Id": name, "Name": name, "Geometry": {"WGS84": f"POINT ({pos[1]} {pos[0]})"}, "Observation": {
        "Sample": _iso_now(ago), "Air": {"Temperature": {"Value": -2.5}, "VisibleDistance": {"Value": 2000}},
        "Wind": [{"Speed": {"Value": 5.1}, "Direction": {"Value": 200}}], "Weather": {"Precipitation": "snow"},
        "Aggregated30minutes": {"Wind": {"SpeedMax": {"Value": 9.0}}}, "Surface": {"Temperature": {"Value": -1.0}, **surface}}}


def test_sweden_parsers():
    from bmmonitor import roadinfo as R
    img = "https://api.trafikinfo.trafikverket.se/v2/Images/TrafficCamera_{}.Jpeg"

    def cam(i, group="g1", **k):
        return {"Id": f"C{i}", "Name": f"E4 {i}", "CameraGroup": group, "Active": True, "Type": "Väglagskamera",
                "Geometry": {"WGS84": "POINT (18.06 59.33)"}, "PhotoUrl": img.format(i), "PhotoTime": _iso_now(60), **k}
    cams = R.parse_trv_cams({"RESPONSE": {"RESULT": [{"Camera": [
        cam(1), cam(2), cam(3, Active=False), cam(4, Deleted=True), cam(5, PhotoUrl="javascript:alert(1)"), cam(6, PhotoUrl="https://example.com/x.jpg"),
        cam(7, "g2", Type="Trafikflödeskamera"), cam(8, "g3", Geometry=None)]}]}})
    assert [(c["id"], len(c["imgs"]), c["flow"]) for c in cams] == [("C1", 2, False), ("C7", 1, True)]
    assert (cams[0]["lat"], cams[0]["lon"], cams[0]["src"]) == (59.33, 18.06, "Trafikverket")
    assert R.parse_trv_cams({"RESPONSE": {}}) == [] == R.parse_trv_cams({})
    w = R.summarize_trv_wx(_wxpoint("A", (59, 18), Ice=False, Snow=True, Water=False, Grip={"Value": 0.5}))
    assert (w["air"], w["road"], w["keli"], w["precip"], w["vis"], w["wind"], w["gust"], w["slippery"]) == \
        (-2.5, -1.0, "Lunta tiellä", "Lumisade", 2.0, 5.1, 9.0, True)
    dry = R.summarize_trv_wx(_wxpoint("A", (59, 18), Ice="false", Snow="false", Water="false"))
    assert dry["keli"] == "Kuiva tie" and not dry["slippery"] and dry["friction"] is None
    assert R.summarize_trv_wx(_wxpoint("A", (59, 18), ago=5 * 3600)) is None and R.summarize_trv_wx({}) is None


def test_sweden_requests(monkeypatch):
    from bmmonitor import keys, roadinfo as R
    sent = []

    async def post(body):
        sent.append(body)
        if 'schemaversion="1.1"' in body and 'namespace="road.infrastructure"' in body:
            raise RuntimeError("Trafikverket: ObjectType 'Camera' does not exists")
        if "WeatherMeasurepoint" in body:
            return {"RESPONSE": {"RESULT": [{"WeatherMeasurepoint": [_wxpoint("Kaukana", (59.6, 18.0)), _wxpoint("Vanha", (59.331, 18.061), 9 * 3600),
                                                                     _wxpoint("Lähellä", (59.35, 18.1))]}]}}
        return {"RESPONSE": {"RESULT": [{"Camera": [{"Id": "1", "Name": "E4", "Geometry": {"WGS84": "POINT (18.06 59.33)"}, "PhotoUrl": R.TRV_IMG + "x.jpg"}]}]}}

    async def no_fi(self, url, timeout=30):
        raise AssertionError("Suomen haku Tukholmassa: " + url)
    monkeypatch.setattr(S, "trv_post", post)
    monkeypatch.setattr(R.RoadInfo, "_get", no_fi)
    monkeypatch.setattr(keys, "trafikverket_key", lambda: "KEY")

    async def go():
        r = R.RoadInfo(None)
        r.cams_at = time.time()
        r.cams = [{"id": "FI", "name": "FI", "lat": 60.2, "lon": 24.9, "presets": []}]
        wx = await r.roadwx(59.33, 18.06, "fi")
        cams = await r.cams_near(59.33, 18.06, 25)
        await r.roadwx(59.4, 18.0, "fi")
        await r.cams_near(59.4, 18.0, 25)
        return wx, cams
    wx, cams = asyncio.run(go())
    assert wx["station"] == "Lähellä" and wx["src"] == "Trafikverket" and [c["id"] for c in cams] == ["1"]
    assert len(sent) == 3 and "WITHIN" not in "".join(sent) and "59.3" not in "".join(sent)                 # sijaintia ei lähetetä; välimuisti

    async def fail(body):
        sent.append(body)
        raise RuntimeError("x")
    monkeypatch.setattr(S, "trv_post", fail)

    async def broken():
        r = R.RoadInfo(None)
        a = await r.roadwx(59.33, 18.06, "fi")
        n = len(sent)
        b = await r.roadwx(59.33, 18.06, "fi")                                                               # ei uutta yritystä heti
        return a, b, len(sent) - n
    a, b, more = asyncio.run(broken())
    assert a["ok"] is False and "KEY" not in a["error"] and b == {"ok": True, "station": None} and more == 0
    monkeypatch.setattr(keys, "trafikverket_key", lambda: "")
    assert asyncio.run(R.RoadInfo(None).cams_near(59.33, 18.06, 25)) == []


def test_country_boxes():
    from bmmonitor.roadinfo import near_country as nc
    assert nc("FI", 60.2, 24.9, 40) and not nc("SE", 60.2, 24.9, 40)
    assert nc("SE", 59.33, 18.06, 40) and not nc("FI", 59.33, 17.5, 40)
    assert nc("FI", 65.85, 24.14, 40) and nc("SE", 65.85, 24.14, 40)                                         # Tornio: molemmat
    assert not nc("FI", 52.5, 13.4, 40) and not nc("SE", 52.5, 13.4, 40)


# ---------- MeteoAlarm-hälytykset kotisijainnin mukaan myös aluetunnuksilla ----------
def test_near_polys():
    from bmmonitor.warnareas import near_polys
    sq = [(60.0, 24.0), (60.0, 25.0), (61.0, 25.0), (61.0, 24.0), (60.0, 24.0)]
    hole = [(60.4, 24.4), (60.4, 24.6), (60.6, 24.6), (60.6, 24.4), (60.4, 24.4)]
    assert near_polys(60.2, 24.2, [[sq]]) and not near_polys(60.2, 23.9, [[sq]])
    assert near_polys(59.993, 24.5, [[sq]]) and not near_polys(59.98, 24.5, [[sq]])      # alle 1 km reunasta / yli
    assert not near_polys(60.5, 24.5, [[sq, hole]]) and near_polys(60.5, 24.5, [[sq]])   # reikä ei kuulu alueeseen
    assert not near_polys(60, 24, []) and near_polys(60.2, 24.2, [[sq[:-1]]])            # avoin rengas suljetaan


def _ma_setup(monkeypatch, areas, loc=(60.5, 24.5), geo_areas=None, error=""):
    from bmmonitor import warnareas as W
    cap = "urn:oasis:names:tc:emergency:cap:1.2"
    entries = []

    def entry(i, color, inner):
        return (f"<entry><title>{color} Wind Warning issued for X</title><c:identifier>{i}</c:identifier><c:event>Wind {i}</c:event>"
                f"<c:areaDesc>A{i}</c:areaDesc><c:sent>2026-12-24T1{i}:00:00+00:00</c:sent><c:expires>2099-01-01T00:00:00+00:00</c:expires>{inner}</entry>")

    def code(v):
        return f"<c:geocode><valueName>EMMA_ID</valueName><value>{v}</value></c:geocode>"

    async def fake(url, timeout=40, headers=None):
        return f"<feed xmlns='http://www.w3.org/2005/Atom' xmlns:c='{cap}'>" + "".join(entries) + "</feed>"
    monkeypatch.setattr(S, "fetch_text", fake)
    got, asked = [], []

    class Mon:
        pass

    class Hub:
        cfg = {"warnings": {"source": "meteoalarm", "country": "france", "min_color": "yellow", "areas": areas},
               "location": {"lat": loc and loc[0], "lon": loc and loc[1]}}
        mon = Mon()

        def touch(self): pass

        def alert(self, name, title, body, sms, level, extra=None): got.append(title)
    geo = W.Geocodes(None)

    async def ensure():
        asked.append(1)
        geo.areas = geo_areas
        geo.error = error
    geo.ensure = ensure
    Hub.mon.warnareas = type("X", (), {"geo": geo})()
    return S.Warnings(Hub()), entries, entry, code, got, asked


SQ2 = [[[60.0, 24.0], [60.0, 25.0], [61.0, 25.0], [61.0, 24.0], [60.0, 24.0]]]


def test_meteoalarm_home_location(monkeypatch):
    w, entries, entry, code, got, asked = _ma_setup(monkeypatch, [], geo_areas={"FR1": [SQ2], "FR2": [[[[p[0] - 5, p[1]] for p in SQ2[0]]]]})
    asyncio.run(w.check())
    assert asked == []                                                      # ei varoituksia: aluerajoja ei ladata turhaan
    entries += [entry(1, "Yellow", code("FR1")), entry(2, "Red", code("FR2")),
                entry(3, "Orange", "<c:polygon>60,24 60,25 61,25 61,24 60,24</c:polygon>")]
    asyncio.run(w.check())                                                  # sekamaa (kuten Ranska): molemmat tavat osuvat
    assert [t.split(":")[1].split(",")[0].strip() for t in got] == ["Wind 1", "Wind 3"]
    assert w.status["active"] == 2 and w.status["note"] == "" and {x["here"] for x in w.active} == {"A1", "A3"}
    entries.append(entry(4, "Yellow", code("UUSI")))                        # tuntematon tunnus: kerrotaan
    asyncio.run(w.check())
    assert len(got) == 2 and w.status["note"].startswith("1 varoituksen")


def test_meteoalarm_no_boundaries_or_own_areas(monkeypatch):
    w, entries, entry, code, got, asked = _ma_setup(monkeypatch, [], geo_areas=None, error="x")
    entries += [entry(1, "Yellow", code("FR1")), entry(3, "Orange", "<c:polygon>60,24 60,25 61,25 61,24 60,24</c:polygon>")]
    asyncio.run(w.check())                                                  # lataus ei onnistunut: rajalliset toimivat, muusta kerrotaan
    assert w.status["active"] == 1 and "1" in w.status["note"]
    w, entries, entry, code, got, asked = _ma_setup(monkeypatch, ["FR2"], geo_areas={"FR1": [SQ2]})
    entries += [entry(1, "Yellow", code("FR1")), entry(2, "Red", code("FR2"))]
    asyncio.run(w.check())                                                  # itse valittu alue: valintaan ei lisätä mitään
    assert [x["here"] for x in w.active] == ["A2"] and asked == [] and w.status["note"] == ""
    w, *_ = _ma_setup(monkeypatch, [], loc=None)
    w.hub.cfg["location"] = {"lat": None, "lon": None}
    with pytest.raises(ValueError):
        asyncio.run(w.check())
