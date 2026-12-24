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
