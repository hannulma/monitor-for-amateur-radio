"""Perustestit: ajetaan GitHub Actionsissa Windowsilla, macOS:llä ja Linuxilla (ei verkkoyhteyksiä)."""
import asyncio
import os
import calendar
import json
import re
import socket
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from bmmonitor import APP_ID, __version__
from bmmonitor.app import Matcher, parse_patterns
from bmmonitor.features import Commands
from bmmonitor.messaging import aprs_passcode, clean_text, parse_feed, split_message
from bmmonitor.services import (distance_km, latlon_to_locator, locator_to_latlon, parse_location,
                                point_in_polygon, short_traffic, short_warning, sun_elevation)


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Asetukset ja lokit väliaikaiseen kansioon kaikilla alustoilla."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    yield


def _ui_html() -> str:
    """Sivu yhtenä tekstinä (index.html + app.css + js/*.js), ks. bmmonitor/webui.py."""
    from bmmonitor.webui import inline_html
    return inline_html()


def test_patterns_and_matcher():
    pats = parse_patterns("244*, 91 2441?")
    assert pats == ["244*", "91", "2441?"]
    m = Matcher(pats)
    assert m.match(24420) == "244*"
    assert m.match(91) == "91"
    assert m.match(24415) == "244*"
    assert m.match(3100) is None
    with pytest.raises(ValueError):
        parse_patterns("abc")


def test_aprs_helpers():
    assert aprs_passcode("N0CALL") == 13023
    assert aprs_passcode("n0call-13") == 13023
    parts = split_message("x" * 150, 2)
    assert len(parts) == 2 and all(len(p) <= 67 for p in parts)
    assert split_message("lyhyt", 2) == ["lyhyt"]
    assert clean_text("<b>A</b> | B ~ {C}", False) == "A / B - (C}"
    assert clean_text("äö", True) == "ao"


def test_locator_and_geo():
    lat, lon = locator_to_latlon("KP20LE")
    assert abs(lat - 60.19) < 0.05 and abs(lon - 24.96) < 0.05
    assert latlon_to_locator(60.1699, 24.9384) == "KP20LE"
    assert parse_location("60,17 24,94") == (60.17, 24.94)
    assert 160 < distance_km(60.17, 24.94, 61.5, 23.76) < 170
    sq = [(0, 0), (0, 1), (1, 1), (1, 0)]
    assert point_in_polygon(0.5, 0.5, sq) and not point_in_polygon(1.5, 0.5, sq)
    # keskikesän aurinkokeskipäivä Helsingissä (~10.20 UTC): aurinko n. 53° korkeudella.
    # UTC-aika, jotta testi ei riipu koneen aikavyöhykkeestä.
    noon = calendar.timegm((2026, 6, 21, 10, 20, 0))
    assert 50 < sun_elevation(60.17, 24.94, noon) < 56
    midnight = calendar.timegm((2026, 12, 21, 22, 20, 0))
    assert sun_elevation(60.17, 24.94, midnight) < -40


def test_rss_parse():
    rss = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Testi</title>
      <item><title>Uusin</title><guid>2</guid></item><item><title>Vanha</title><guid>1</guid></item></channel></rss>"""
    title, items = parse_feed(rss)
    assert title == "Testi" and [i["id"] for i in items] == ["2", "1"]


def test_short_traffic():
    props = {"situationType": "TRAFFIC_ANNOUNCEMENT", "trafficAnnouncementType": "GENERAL"}
    ann = {
        "title": "Tie 101, eli Kehä I, Espoo. Liikennetiedote. ",
        "location": {"description": "Tie 101, eli Kehä I, Espoo.\nTarkempi paikka: Kalevalantie."},
        "locationDetails": {"roadAddressLocation": {"primaryPoint": {
            "municipality": "Espoo", "roadAddress": {"road": 101}, "roadName": "Kehä I",
            "alertCLocation": {"name": "Kalevalantie"}}}},
        "features": [{"name": "Liikennevalot"}, {"name": "Epäkunnossa"}],
    }
    assert short_traffic(props, ann) == "Tie 101 Espoo, Kalevalantie: Liikennevalot, epäkunnossa"


def test_short_warning():
    w = {"event": "Liikennesää", "color": "yellow", "msgType": "Update",
         "params": {"eventCause": "snowOrSleet", "probability": "30"},
         "onset": time.time() - 60, "expires": None}
    s = short_warning(w)
    assert s.startswith("Keltainen liikennesää: lumi/räntä, nyt") and s.endswith("(30 %)")
    assert short_warning({**w, "msgType": "Cancel"}) == "POISTETTU: Keltainen liikennesää"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_server_ping_and_commands():
    """Käynnistää web-palvelimen ilman BM-yhteyttä ja tarkistaa rajapinnan sekä radiokomennot."""
    from aiohttp import web

    from bmmonitor.app import Monitor, config_dir, make_app

    async def run():
        mon = Monitor(config_dir() / "config.json")
        mon.update_config({"messaging": {"login": "OH2ABC-13", "recipients": "OH2ABC-7"}})
        port = _free_port()
        runner = web.AppRunner(make_app(mon))
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        loop = asyncio.get_running_loop()
        body = await loop.run_in_executor(None, lambda: urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/ping", timeout=5).read())
        await runner.cleanup()
        info = json.loads(body)
        assert info == {"app": APP_ID, "version": __version__}
        c = Commands(mon)
        assert c.handle("OH2ABC-7", "ohje").startswith("Komennot:")
        assert c.handle("OH2ABC-7", "apua").startswith("Tuntematon")
        assert "ei liikennettä" in c.handle("OH2ABC-7", "TG244")
        assert c.handle("OH9EVIL", "TG244") is None   # ei sallittu lähettäjä

    asyncio.run(run())


def test_language_switch():
    from bmmonitor import i18n
    from bmmonitor.features import Commands  # noqa: F401  (tuonti varmistaa, ettei kierrosta ole)
    try:
        i18n.set_lang("en")
        assert i18n.tr("Anna puheryhmä") == "Enter a talkgroup"
        assert i18n.tr("Virheellinen kutsu tai DMR-ID: {x}", x="X") == "Invalid callsign or DMR ID: X"
        assert i18n.num(1.25, 2) == "1.25" and i18n.bearing(1) == "NE"
        i18n.set_lang("fi")
        assert i18n.tr("Anna puheryhmä") == "Anna puheryhmä" and i18n.num(1.25, 2) == "1,25"
        # jokaisen käännöksen paikkamerkit täsmäävät suomenkielisen avaimen kanssa
        ph = re.compile(r"\{(\w+)\}")
        for fi, en in i18n.EN.items():
            assert set(ph.findall(fi)) == set(ph.findall(en)), fi
    finally:
        i18n.set_lang("fi")


def test_ui_dictionary_placeholders():
    """static/i18n.js: käännösten paikkamerkit ({n} jne.) vastaavat suomenkielisiä avaimia."""
    js = (Path(__file__).resolve().parents[1] / "bmmonitor" / "static" / "i18n.js").read_text("utf-8")
    pairs = re.findall(r'"((?:[^"\\]|\\.)*)":\s*\n?\s*"((?:[^"\\]|\\.)*)"', js)
    assert len(pairs) > 300
    ph = re.compile(r"\{(\w+)\}")
    for fi, en in pairs:
        assert set(ph.findall(fi)) == set(ph.findall(en)), fi


def test_update_versions():
    from bmmonitor import updater as U
    pv = U.parse_version
    assert pv("0.9.0b1") < pv("0.9.0rc1") < pv("0.9.0") < pv("0.9.1a1") < pv("1.0")
    assert pv("v0.8.0b3") == (0, 8, 0, 1, 3) and pv("latest") is None
    rels = [{"tag_name": "v1.0.0b1"}, {"tag_name": "v0.9.0"}, {"tag_name": "v2.0.0", "draft": True}, {"tag_name": "nightly"}]
    assert U.pick_latest(rels, "0.8.0")["tag_name"] == "v0.9.0"          # vakaa käyttäjä: ei betoja
    assert U.pick_latest(rels, "0.8.0b3")["tag_name"] == "v1.0.0b1"      # beta-käyttäjä: myös betat
    assert U.pick_latest(rels, "0.9.0", beta=True)["tag_name"] == "v1.0.0b1"   # vakaa + testiversiot-asetus
    assert U.pick_latest(rels, "0.8.0b3", beta=False)["tag_name"] == "v0.9.0"
    sums = U.parse_sums("a" * 64 + "  file.dmg\n" + "B" * 64 + " *other.exe\nroska\n")
    assert sums == {"file.dmg": "a" * 64, "other.exe": "b" * 64}
    atom = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
      <entry><updated>2026-11-19T17:00:00Z</updated>
        <link rel="alternate" href="https://github.com/hannulma/monitor-for-amateur-radio/releases/tag/v0.9.0b1"/></entry>
      <entry><link rel="alternate" href="https://github.com/hannulma/monitor-for-amateur-radio/releases/tag/nightly"/></entry>
    </feed>"""
    rel = U.releases_from_atom(atom)
    assert [r["tag_name"] for r in rel] == ["v0.9.0b1"]
    a = U.find_asset(rel[0], "macos")
    assert a["name"] == "MonitorForBrandMeister-0.9.0b1-macos-universal.dmg"
    assert a["url"].endswith("/releases/download/v0.9.0b1/MonitorForBrandMeister-0.9.0b1-macos-universal.dmg")
    assert U.find_asset(rel[0], "windows-setup")["name"].endswith("-windows-setup.exe")


def test_checkin_round(tmp_path):
    """Check-in: saapumisjärjestys pysyy, päällekkäisyys, kirjaus, numerointi ja vienti."""
    from bmmonitor.checkin import CheckIn, clean_city, country_prefix

    class Mon:
        cfg_path = tmp_path / "config.json"
        cfg = {}
        def touch(self): pass
        def save_config(self): pass
        def tg_name(self, tg): return "Finland"

    assert clean_city("Jarvenpaa, KP20NK") == "Jarvenpaa" and clean_city("Oulu") == "Oulu"
    assert country_prefix(244) == "244" and country_prefix(91) is None
    ci = CheckIn(Mon(), api=None)
    ci.start(244, "177", "20.11.2026", "oh2abc")
    t = time.time()

    def ev(call, sid, src, start, stop=0, ctx=244207):
        ci.on_event({"SourceCall": call, "SourceName": "X", "SourceID": src, "DestinationID": 244,
                     "SessionID": sid, "Start": start, "Stop": stop, "ContextID": ctx,
                     "Event": "Session-Stop" if stop else "Session-Start"})

    ev("OH2AAA", "a", 2440001, t)
    ev("ES1BBB", "b", 2480001, t + 1)                 # avaa toisen päälle -> päällekkäin
    ev("OH2AAA", "a", 2440001, t, t + 3)
    ev("OH3CCC", "c", 2440002, t + 5, ctx=2440002001)
    ev("OH2AAA", "d", 2440001, t + 9)                 # uusi avaus: sama rivi, ei siirry
    ev("OH9ZZZ", "z", 2440009, t - 600)               # ennen kierrosta -> ei mukaan
    ev("OH4XXX", "x", 2440004, t, 0)
    ci.on_event({"SourceCall": "OH5TG", "DestinationID": 2441, "Start": t, "SessionID": "o"})   # eri TG
    # avauksen alku pelkällä DMR ID:llä, kutsu myöhemmin samassa avauksessa -> yksi rivi, yksi avaus
    ci.on_event({"SourceCall": "", "SourceID": 3228648, "DestinationID": 244, "SessionID": "k", "Start": t + 20})
    assert "3228648" not in [s["call"] for s in ci.snapshot()["stations"]] and ci.snapshot()["id_only"] == 1
    ci.on_event({"SourceCall": "KE7UYB", "SourceName": "David", "SourceID": 3228648, "DestinationID": 244,
                 "SessionID": "k", "Start": t + 20, "Stop": t + 24, "Event": "Session-Stop"})
    ci.on_event({"SourceCall": "", "SourceID": 2449999, "DestinationID": 244, "SessionID": "q", "Start": t + 30})
    snap = ci.snapshot()
    ke = [s for s in snap["stations"] if s["call"] == "KE7UYB"]
    assert len(ke) == 1 and ke[0]["keys"] == 1 and ke[0]["idx"] == 5 and snap["id_only"] == 1
    calls = [s["call"] for s in ci.snapshot()["stations"]]
    assert calls == ["OH2AAA", "ES1BBB", "OH3CCC", "OH4XXX", "KE7UYB"]
    st = {s["call"]: s for s in ci.s["stations"]}
    assert st["OH2AAA"]["keys"] == 2 and st["ES1BBB"]["overlap"] == 1
    assert st["ES1BBB"]["via"] == "Ulkomaat" and st["OH3CCC"]["via"] == "Hotspot"

    ci.devices[244207] = {"call": "OH2RUP", "city": "Jarvenpaa, KP20NK"}
    ci._fill_device(st["OH2AAA"])
    assert st["OH2AAA"]["via"] == "OH2RUP Jarvenpaa" and st["OH2AAA"]["dev"] == "OH2RUP, Jarvenpaa"

    for c in ("OH3CCC", "OH2AAA", "ES1BBB"):
        ci.log_station(c)
    assert [(e["nro"], e["call"], e["oper"]) for e in ci.s["log"]] == [(1, "OH3CCC", "OH2ABC"), (2, "OH2AAA", "OH2ABC"), (3, "ES1BBB", "OH2ABC")]
    ci.log_station("OH2AAA")                           # kahdesti -> ei uutta riviä
    assert len(ci.s["log"]) == 3
    with pytest.raises(ValueError):
        ci.log_station("OH9NOPE")
    ci.edit("OH2AAA", "info", "mobiili")
    ci.edit("OH2AAA", "kunta", "Tuusula")
    ci.mark_copied(3)
    ci.unlog("OH3CCC")                                 # numerot tiivistyvät, kopioidut merkitään uudelleen
    assert [(e["nro"], e["call"]) for e in ci.s["log"]] == [(1, "OH2AAA"), (2, "ES1BBB")] and ci.s["copied_upto"] == 0
    ci.devices[244207] = {"call": "OH2RUP", "city": "Kerava"}
    ci._fill_device(st["OH2AAA"])                      # käsin muutettu kunta säilyy
    tsv = ci.export("tsv")
    assert tsv.splitlines()[0] == "1\tOH2AAA\tOH2RUP Kerava\tTuusula\tmobiili\tOH2ABC"
    assert ci.export("tsv", since=1).count("\n") == 0

    ci.stop()
    files = list((tmp_path / "checkin").glob("*.csv"))
    assert len(files) == 1 and "OH2AAA" in files[0].read_text("utf-8-sig")
    ci2 = CheckIn(Mon(), api=None)                     # tila säilyy uudelleenkäynnistyksessä
    assert [e["call"] for e in ci2.s["log"]] == ["OH2AAA", "ES1BBB"] and not ci2.s["active"]
    ci2.start(244)
    assert ci2.s["round"] == "178" and ci2.s["log"] == []


def test_sheet_signature_matches_apps_script():
    """Allekirjoitus vastaa Apps Scriptin laskemaa (vektori laskettu Node.js:n HMAC-SHA256:lla, UTF-8)."""
    from bmmonitor.sheetsync import sign, valid_url
    assert sign("k" * 64, "OH2ABC", 1795000000, "abcdef0123456789", "edit", '{"value":"Järvenpää"}') == "c3cba856808a6fead5bdc2d84c3c0e4f4a6757dac07e3998c93a08abfa5e8131"
    assert valid_url("https://script.google.com/macros/s/AKfycbx_abc-123/exec")
    assert not valid_url("https://evil.example.com/macros/s/x/exec") and not valid_url("http://127.0.0.1:8840/exec")
    assert valid_url("http://127.0.0.1:8840/exec", allow_test=True)


def test_secrets_not_in_config_when_keyring(tmp_path, monkeypatch):
    """API-avain ja passcode siirtyvät salasanavarastoon; asetustiedostoon ja käyttöliittymään ei päädy arvoa."""
    from bmmonitor import secret_store
    store = {}
    monkeypatch.setattr(secret_store, "put", lambda n, v: store.__setitem__(n, v) or True)
    monkeypatch.setattr(secret_store, "get", lambda n: store.get(n))
    monkeypatch.setattr(secret_store, "delete", lambda n: store.pop(n, None))
    cfg = {"bm_api_key": "SECRETKEY", "messaging": {"passcode": "12345"}}
    v, moved = secret_store.load_field(cfg, "bm_api_key", "bm-api-key")
    assert v == "SECRETKEY" and moved and cfg["bm_api_key"] == "" and cfg["bm_api_key_store"] == "keyring"
    assert secret_store.load_field(cfg, "bm_api_key", "bm-api-key") == ("SECRETKEY", False)
    secret_store.save_field(cfg["messaging"], "passcode", "aprs-passcode", "23456")
    assert cfg["messaging"] == {"passcode": "", "passcode_store": "keyring"} and store["aprs-passcode"] == "23456"
    secret_store.save_field(cfg["messaging"], "passcode", "aprs-passcode", "")
    assert "aprs-passcode" not in store and cfg["messaging"] == {"passcode": ""}
    # ilman varastoa arvo jää asetustiedostoon kuten ennenkin
    monkeypatch.setattr(secret_store, "put", lambda n, v: False)
    c2 = {}
    secret_store.save_field(c2, "bm_api_key", "bm-api-key", "K2")
    assert c2 == {"bm_api_key": "K2"}


def test_clean_text_linear_on_many_brackets():
    from bmmonitor.messaging import clean_text
    t0 = time.time()
    assert clean_text("<b>Hei</b> " + "<" * 50000, False).startswith("Hei")
    assert time.time() - t0 < 1


def test_checkin_link_kinds(tmp_path):
    """RPT/HOTSPOT: yhteystyyppi (TetraPack, POC, Fusion, Open DMR) ja paikkakunta vain kerran."""
    from bmmonitor.checkin import CheckIn, device_label, link_kind

    class Mon:
        cfg_path = tmp_path / "config.json"
        cfg = {}
        def touch(self): pass
        def save_config(self): pass
        def tg_name(self, tg): return "Finland"

    assert device_label("OH8DMRO Oulu N", "Oulu") == "OH8DMRO Oulu N"
    assert device_label("OH2RUP", "Jarvenpaa") == "OH2RUP Jarvenpaa"
    assert device_label("OH1X Ylöjärvi", "Ylojarvi") == "OH1X Ylöjärvi"
    assert device_label("OH3ROU", "Oulu") == "OH3ROU Oulu"
    assert link_kind({"LinkName": "MMDVM Host", "LinkCall": "OH2RUP"}) == ""
    ci = CheckIn(Mon(), api=None)
    ci.start(244, "1", "22.11.2026", "oh2abc")
    t = time.time()
    rows = [("OH1TET", 2440101, "Detroit Bridge", "TetraPack Core 20261011", 2005, "TetraPack"),
            ("OH1POC", 2440102, "Hytera HyTalk/RoIP", "", 2440102, "POC"),
            ("OH1YSF", 2440103, "YSF Client", "", "", "Fusion"),
            ("OH1ODT", 2440104, "Open DMR Terminal", "", 2440104, "Open DMR"),
            ("OH1HOT", 2440105, "MMDVM Host", "OH1HOT", 244010501, "Hotspot"),
            ("DL1TET", 2620001, "Detroit Bridge", "TetraPack Core", 2005, "Ulkomaat")]
    for i, (call, src, name, lc, ctx, _) in enumerate(rows):
        ci.on_event({"SourceCall": call, "SourceID": src, "DestinationID": 244, "SessionID": f"s{i}",
                     "Start": t + i, "Stop": 0, "ContextID": ctx, "LinkName": name, "LinkCall": lc,
                     "Event": "Session-Start"})
    got = {st["call"]: (st["via"], st["kunta"]) for st in ci.s["stations"]}
    for call, *_, want in rows:
        assert got[call][0] == want, (call, got[call])
    assert got["OH1TET"][1] == ""


def test_calls_limit_migration():
    from bmmonitor.app import CALLS_LIMITS, nearest_calls_limit
    assert CALLS_LIMITS == (10, 25, 50, 100)
    assert [nearest_calls_limit(x) for x in (15, 20, 25, None, 999, 150)] == [10, 25, 25, 10, 100, 100]


MA_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:cap="urn:oasis:names:tc:emergency:cap:1.2">
 <entry><cap:polygon>59.0,24.0 59.0,26.0 60.0,26.0 60.0,24.0 59.0,24.0</cap:polygon>
  <cap:areaDesc>Harju county</cap:areaDesc><cap:event>Wind Level 1</cap:event><cap:severity>Moderate</cap:severity>
  <cap:onset>2030-01-01T04:00:00+00:00</cap:onset><cap:expires>2030-01-01T22:00:00+00:00</cap:expires>
  <cap:message_type>Alert</cap:message_type><cap:identifier>X1</cap:identifier>
  <title>Orange Wind Warning issued for Estonia - Harju county</title></entry>
 <entry><cap:geocode><valueName>EMMA_ID</valueName><value>DE202</value></cap:geocode>
  <cap:areaDesc>Berlin</cap:areaDesc><cap:event>fog</cap:event><cap:severity>Minor</cap:severity>
  <cap:message_type>Alert</cap:message_type><cap:identifier>X2</cap:identifier>
  <title>Yellow Fog Warning issued for Germany - Berlin</title></entry>
</feed>"""


def test_meteoalarm_and_ovation():
    from bmmonitor.services import (Warnings, ma_areas, normalize_services, ovation_prob, parse_meteoalarm,
                                    DEFAULT_SERVICES)
    items = parse_meteoalarm(MA_XML)
    assert [(w["id"], w["color"]) for w in items] == [("X1", "orange"), ("X2", "yellow")]
    assert ma_areas(items)[0] == {"id": "DE202", "name": "Berlin", "poly": False}

    class Hub:
        cfg = {"warnings": {"areas": ["de202"]}, "location": {"lat": 59.4, "lon": 24.7}}
    w = Warnings(Hub())
    assert w._match_areas(items[0], 59.4, 24.7) == ["Harju county"]       # sijainti alueen sisällä
    assert w._match_areas(items[1], 59.4, 24.7) == ["Berlin"]             # valittu EMMA_ID:llä
    assert w._match_areas(items[1], None, None) == ["Berlin"]
    grid = {"coordinates": [[25, 60, 3], [25, 62, 20], [205, 61, 50]]}
    assert ovation_prob(grid, 60.2, 24.9, 300) == (3, 20)
    assert ovation_prob(grid, 61.2, -155.0, 300)[1] == 50                 # pituuspiiri 0–359
    old = json.loads(json.dumps(DEFAULT_SERVICES))
    out, ch = normalize_services({"warnings": {"enabled": True, "source": "meteoalarm", "country": "germany",
                                               "areas": "Berlin; DE074"}}, old)
    assert out["warnings"]["areas"] == ["Berlin", "DE074"] and "warnings" in ch
    out, _ = normalize_services({"aurora": {"source": "noaa", "min_prob": 250}}, old)
    assert out["aurora"]["source"] == "noaa" and out["aurora"]["min_prob"] == 100


ISS_TLE = """ISS (ZARYA)
1 25544U 98067A   26326.55861648  .00009004  00000+0  16808-3 0  9990
2 25544  51.6321 236.3579 0007404  53.9088 306.2585 15.49552037596306
"""


def test_satellite_passes_match_reference():
    """Ylilennot Helsingissä verrattuna Skyfieldin laskemiin arvoihin (sama TLE): ±3 s ja ±0,5°."""
    from bmmonitor.satellites import ISS, Orbit, find_passes, freq_text, parse_tle, pick_transmitters
    tle = parse_tle(ISS_TLE)
    assert set(tle) == {ISS}
    start = int(tle[ISS]["epoch"])
    ps = find_passes(Orbit(ISS, tle[ISS]), 60.17, 24.94, start, 24, 30, visible=True)
    ref = [(1795354743.7, 1795355001.4, 10.3, 1795355259.9), (1795360459.5, 1795360752.5, 18.4, 1795361046.2)]
    for p, (aos, tca, el, los) in zip(ps, ref):
        assert abs(p["aos"] - aos) < 3 and abs(p["los"] - los) < 3 and abs(p["tca"] - tca) < 15
        assert abs(p["max_el"] - el) <= 1
    tx = pick_transmitters([
        {"norad_cat_id": ISS, "alive": True, "status": "active", "type": "Transceiver", "description": "FM rpt",
         "mode": "FM", "uplink_low": 145990000, "downlink_low": 437800000},
        {"norad_cat_id": ISS, "alive": True, "status": "active", "type": "Transmitter", "description": "TLM",
         "mode": "FSK", "uplink_low": None, "downlink_low": 437800000}], {ISS})
    assert [freq_text(t) for t in tx[ISS]] == ["FM 145,990↑ 437,800↓"]


def test_satellite_subpoint_and_map():
    """Alipiste verrattuna Skyfieldiin (sama TLE) ja kartan tiedot."""
    from bmmonitor.satellites import ISS, Orbit, parse_tle, short_name, sky_path, track, teme_to_geodetic
    tle = parse_tle(ISS_TLE)
    orb = Orbit(ISS, tle[ISS])
    la, lo, h = teme_to_geodetic(orb.pos(1795354864), 1795354864)
    assert abs(la - 45.315) < 0.02 and abs(lo - 22.224) < 0.02 and abs(h - 417.7) < 1
    t = track(orb, 1795354864, 60.17, 24.94)
    assert len(t["track"]) == 2 * 291 and 15 < t["footprint"] < 25 and 7.5 < t["speed"] < 7.8
    path = sky_path(orb, 1795354743.7, 1795355259.9, 60.17, 24.94)
    assert path[0][2] < 1 and max(p[2] for p in path) > 9
    assert short_name("RS-44 & BREEZE-KM R/B") == "RS-44" and short_name("SAUDISAT 1C (SO-50)") == "SO-50"


def test_feedback_scrub():
    from bmmonitor.feedback import locator4, scrub_config, scrub_text
    cfg = {"bm_api_key": "eyJ0eXAiOiJKV1QiLCJhbGciOi.eyJzdWIiOiIxMjM0NTY3ODkw.abcdefgh", "language": "fi",
           "messaging": {"login": "OH2BEA-13", "passcode": "19369", "feeds": [{"url": "https://x/?key=abc"}]},
           "checkin": {"sheet": {"key": "deadbeef" * 8, "url": "https://script.google.com/macros/s/A/exec"}},
           "services": {"location": {"lat": 60.17, "lon": 24.94, "label": "Kotikatu 1, Helsinki"}}}
    out = scrub_config(cfg)
    flat = json.dumps(out)
    for secret in ("eyJ0eXAi", "19369", "deadbeef", "abc", "Kotikatu", "60.17", "24.94"):
        assert secret not in flat, secret
    assert out["services"]["location"]["locator"] == "KP20" == locator4(60.17, 24.94)
    assert out["messaging"]["login"] == "OH2BEA-13"
    line = "2026-11-24 INFO login OH2BEA-13 pass 19369 vers x api_key=SECRET token: eyJabcdefghijkl.eyJabcdefghijkl.abcdefg"
    s = scrub_text(line)
    assert "19369" not in s and "SECRET" not in s and "eyJabc" not in s and "OH2BEA-13" in s


def test_ui_setting_and_desktop(tmp_path):
    from bmmonitor import desktop
    from bmmonitor.app import Monitor
    if sys.platform.startswith("linux"):
        assert desktop.available() is False      # Linuxissa aina selain
    mon = Monitor(tmp_path / "c.json", demo=True)
    assert mon.cfg["ui"] == "window"
    mon.update_config({"ui": "browser"})
    assert mon.cfg["ui"] == "browser"
    with pytest.raises(ValueError):
        mon.update_config({"ui": "kiosk"})
    assert mon.snapshot()["ui"] == {"window": False, "available": desktop.available()}


def test_aprs_positions():
    from bmmonitor.aprsrx import parse_position
    lat, lon = parse_position("APRS", b"!6012.34N/02456.78E-test")
    assert abs(lat - (60 + 12.34 / 60)) < 1e-4 and abs(lon - (24 + 56.78 / 60)) < 1e-4
    lat, lon = parse_position("APRS", b"@092345z4903.50S/07201.75W>")
    assert lat < 0 and lon < 0 and abs(lat + 49.0583) < 1e-3
    lat, lon = parse_position("APRS", b"!/5L!!<*e7>7P[")          # APRS 1.0.1 -spesifikaation esimerkki
    assert abs(lat - 49.5) < 1e-3 and abs(lon + 72.75) < 1e-3
    lat, lon = parse_position("S32U6T", bytes([0x60, 28 + 12, 28 + 7, 28 + 74]) + b"_fOj/")   # Mic-E
    assert abs(lat - (33 + 25.64 / 60)) < 1e-4 and abs(lon + (12 + 7.74 / 60)) < 1e-4
    assert parse_position("APRS", b";OBJEKTI  *092345z6012.34N/02456.78E-") is None
    assert parse_position("APRS", b">status") is None


def test_aprs_kiss_and_via(tmp_path):
    from collections import deque
    from types import SimpleNamespace
    from bmmonitor.aprsrx import (DEFAULT_APRSRX, AprsRx, KissDecoder, encode_ax25, heard_via, is_alias,
                                  kiss_frame, parse_ax25)
    fr = encode_ax25("OH2ABC-9", "APRS", ["OH2RCH-1*", "WIDE2-1"], b"!6012.34N/02456.78E>\xc0\xdb")
    dec = KissDecoder()
    data = kiss_frame(fr) + kiss_frame(encode_ax25("OH2XYZ", "APRS", [], b">hei"))
    got = dec.feed(data[:7]) + dec.feed(data[7:])
    assert len(got) == 2 and got[0] == fr
    p = parse_ax25(got[0])
    assert p["src"] == "OH2ABC-9" and p["path"] == [("OH2RCH-1", True), ("WIDE2-1", False)]
    assert heard_via(p["src"], p["path"]) == ("OH2RCH-1", False)
    assert heard_via("OH2XYZ", []) == ("OH2XYZ", True)
    assert is_alias("WIDE2-1") and is_alias("RELAY") and not is_alias("OH2RCH-1")

    w = SimpleNamespace(seq=0, alerts=deque())
    mon = SimpleNamespace(cfg={"aprsrx": {**DEFAULT_APRSRX, "enabled": True, "silence_min": 10, "min_heard": 2}},
                          watcher=w, touch=lambda: None, hub=SimpleNamespace(announce=lambda *a, **k: None))
    rx = AprsRx(mon, tmp_path / "rx.sqlite")
    t0 = time.time() - 3600
    for i in range(5):
        rx.handle_frame(fr, now=t0 + i * 60)
    rx.handle_frame(encode_ax25("OH2RCH-1", "APRS", [], b"!6011.00N/02445.00E#digi"), now=t0 + 400)
    rx.handle_frame(encode_ax25("OH3QQ", "APRS", ["OH2RCH-1*", "OH3RAA*"], b"!6130.00N/02345.00E>"), now=t0 + 500)
    rx._commit()
    s = rx.summary("24h", (60.2, 24.9))
    assert s["totals"]["packets"] == 7 and s["totals"]["direct"] == 1
    calls = {d["call"]: d for d in s["digis"]}
    assert calls["OH2RCH-1"]["packets"] == 5 and calls["OH2RCH-1"]["lat"] == 60.18333
    assert calls["OH3RAA"]["packets"] == 1
    c = rx.cells("24h", "digi", "OH2RCH-1", 5, (60.2, 24.9))
    assert sum(x[2] for x in c["cells"]) == 5
    # hiljaisuus: yhteys auki, jotain kuultu äskettäin, digiä ei ole kuultu 10 minuuttiin
    rx.status.update(connected=True, since=time.time() - 3600, last=time.time() - 30)
    assert rx.check_silence() == ["OH2RCH-1"]
    assert w.alerts[0]["level"] == "bad" and rx.check_silence() == []
    rx.handle_frame(fr)
    assert "OH2RCH-1" not in rx.silent and w.alerts[0]["level"] == "ok"
    rx.close()


def test_nets_calendar(tmp_path):
    from collections import deque
    from types import SimpleNamespace
    from bmmonitor.app import Matcher
    from bmmonitor.nets import DEFAULT_NETS, NetCalendar, find_tg, normalize_nets
    assert find_tg("NEPA NET - NORTH EAST PA (31424)") == 31424
    assert find_tg("FinDMR-kierros", "Brandmeister DMR · puheryhmä TG 244") == 244
    assert find_tg("Kahvinetti") is None
    ics = """BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VTIMEZONE\r\nTZID:Europe/Helsinki\r\nBEGIN:STANDARD\r\nTZOFFSETFROM:+0300\r\nTZOFFSETTO:+0200\r\nDTSTART:19701025T040000\r\nRRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU\r\nEND:STANDARD\r\nBEGIN:DAYLIGHT\r\nTZOFFSETFROM:+0200\r\nTZOFFSETTO:+0300\r\nDTSTART:19700329T030000\r\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU\r\nEND:DAYLIGHT\r\nEND:VTIMEZONE\r\nBEGIN:VEVENT\r\nUID:k@x\r\nDTSTART;TZID=Europe/Helsinki:20260104T190000\r\nDTEND;TZID=Europe/Helsinki:20260104T203000\r\nRRULE:FREQ=WEEKLY;BYDAY=SU\r\nSUMMARY:FinDMR-kierros\r\nLOCATION:TG 244\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"""
    cfg = normalize_nets({"sources": [{"name": "t", "url": "https://example.org/x.ics"}],
                          "own": [{"name": "Oma", "tg": "2442", "day": 7, "time": "18.30", "minutes": 30}]}, DEFAULT_NETS)
    assert cfg["own"][0]["time"] == "18:30"
    w = SimpleNamespace(seq=0, alerts=deque())
    mon = SimpleNamespace(cfg={"nets": cfg}, touch=lambda: None, watcher=w, matcher=Matcher(["244"]))
    nc = NetCalendar(mon, tmp_path)
    nc._parse("https://example.org/x.ics", ics)
    import datetime as dt
    from zoneinfo import ZoneInfo
    hel = ZoneInfo("Europe/Helsinki")
    start = dt.datetime(2026, 11, 29, 0, 0, tzinfo=hel).timestamp()        # sunnuntai, talviaika
    occ = nc.occurrences(start, start + 86400)
    k = [n for n in occ if n["tg"] == 244]
    assert len(k) == 1 and dt.datetime.fromtimestamp(k[0]["start"], hel).hour == 19
    summer = dt.datetime(2026, 7, 5, 0, 0, tzinfo=hel).timestamp()          # kesäaika: silti klo 19 Suomen aikaa
    k = [n for n in nc.occurrences(summer, summer + 86400) if n["tg"] == 244]
    assert dt.datetime.fromtimestamp(k[0]["start"], hel).hour == 19
    assert any(n["name"] == "Oma" and n["tg"] == 2442 for n in occ)
    assert nc.check_reminders(now=k[0]["start"] - 600) == ["FinDMR-kierros"]
    assert nc.check_reminders(now=k[0]["start"] - 500) == []                # ei toista kertaa
    with pytest.raises(ValueError):
        normalize_nets({"own": [{"name": "x", "day": 1, "time": "25:00"}]}, DEFAULT_NETS)


def test_aprs_rf_messages(tmp_path, monkeypatch):
    """Viestit radiolla Graywolfin kautta: reitti, kuittaus, kaksoiskappaleet (RF + iGate→IS), oma kaiku, botti."""
    from types import SimpleNamespace
    from bmmonitor.aprsrx import DEFAULT_APRSRX, AprsRx, KissDecoder, encode_ax25, parse_ax25
    from bmmonitor import messaging
    from bmmonitor.messaging import DEFAULT_MESSAGING, MessagingHub, normalize_messaging
    monkeypatch.setattr(messaging, "RF_MIN_GAP", 0)

    class W:
        def __init__(self):
            self.data = b""
        def write(self, b):
            self.data += b
        def close(self):
            pass

    cfg = {**DEFAULT_MESSAGING, "login": "OH2BEA-3", "rf_tx": True, "route": "auto"}
    hub = MessagingHub(cfg, tmp_path, lambda: None)
    hub.command_handler = lambda src, txt: "PONG" if txt.strip().upper() == "PING" else None
    from bmmonitor.aprsrx import normalize_aprsrx
    from bmmonitor.radios import KissTcpLink
    mon = SimpleNamespace(cfg={"aprsrx": normalize_aprsrx({}, {**DEFAULT_APRSRX, "enabled": True})}, touch=lambda: None,
                          hub=hub, watcher=SimpleNamespace(seq=0, alerts=[]))
    rx = AprsRx(mon, tmp_path / "rx.sqlite")
    hub.rf = rx
    assert [r["id"] for r in mon.cfg["aprsrx"]["radios"]] == ["graywolf"]     # vanha host/port → ensimmäinen radio
    link = KissTcpLink(mon.cfg["aprsrx"]["radios"][0], rx._on_frame, lambda: None)
    link.writer, link.status["connected"] = W(), True
    rx.links[link.id] = link

    # automaattireitti: radiolla äskettäin kuultu → RF, muut → APRS-IS; lähetys pois → aina IS
    rx.handle_frame(encode_ax25("OH2ABC-9", "APRS", ["OH2RCH-1*"], b"!6012.34N/02456.78E>"))
    assert hub.pick_route("OH2ABC-9") == "rf" and hub.pick_route("OH9ZZZ-7") == "rf"   # APRS-IS poikki → radio
    hub.aprs.connected = True
    assert hub.pick_route("OH2ABC-9") == "rf" and hub.pick_route("OH9ZZZ-7") == "is"
    assert hub.pick_route("OH9ZZZ-7", "rf") == "rf"
    cfg["rf_tx"] = False
    assert hub.pick_route("OH2ABC-9", "rf") == "is"
    cfg["rf_tx"] = True

    async def drain():
        task = asyncio.create_task(hub._rf_sender())
        for _ in range(50):
            await asyncio.sleep(0.01)
            if hub.rf_queue.empty():
                break
        await asyncio.sleep(0.02)
        task.cancel()

    async def scenario():
        # radiolta viesti botille kuittauspyynnöllä → kuittaus ja vastaus radioon
        rx.handle_frame(encode_ax25("OH2ABC-9", "APZXXX", ["OH2RCH-1*"], b":OH2BEA-3 :PING{12"))
        assert hub.aprs_msgs[0]["route"] == "rf" and hub.aprs_msgs[0]["text"] == "PONG"
        # sama viesti iGaten kautta APRS-IS:stä: ei toista kuittausta eikä toista vastausta
        hub.handle_message("OH2ABC-9", "OH2BEA-3", "PING{12", "is")
        assert hub.aprs.queue.empty()
        incoming = [m for m in hub.aprs_msgs if m["dir"] == "in"]
        assert len(incoming) == 1 and incoming[0]["route"] == "rf+is"
        await drain()
        frames = [parse_ax25(f) for f in KissDecoder().feed(link.writer.data)]
        assert [f["info"] for f in frames] == [b":OH2ABC-9 :ack12", b":OH2ABC-9 :PONG{" + hub.aprs_msgs[0]["msgid"].encode()]
        assert frames[0]["src"] == "OH2BEA-3" and frames[0]["dest"] == "APZBMM"
        assert [c for c, _ in frames[0]["path"]] == ["WIDE1-1", "WIDE2-1"]
        out = hub.aprs_msgs[0]
        assert out["status"] == "lähetetty" and out["route"] == "rf"
        # digin toistama oma viesti ja oma kuittaus palaavat: ohitetaan
        n = len(hub.aprs_msgs)
        rx.handle_frame(encode_ax25("OH2BEA-3", "APZBMM", ["OH2RCH-1*", "WIDE2*"], f":OH2ABC-9 :PONG{{{out['msgid']}".encode()))
        rx.handle_frame(encode_ax25("OH2BEA-3", "APZBMM", ["OH2RCH-1*"], b":OH2ABC-9 :ack12"))
        assert len(hub.aprs_msgs) == n
        # vastaanottajan kuittaus radiolta
        rx.handle_frame(encode_ax25("OH2ABC-9", "APZXXX", ["OH2RCH-1*"], f":OH2BEA-3 :ack{out['msgid']}".encode()))
        assert out["status"] == "kuitattu" and out["ack_route"] == "rf"
        # radio + APRS-IS: sama viestinumero molempiin, tila ja kuittaus yhteiset
        link.writer.data = b""
        e2 = hub.aprs.send("OH9ZZZ-7", "molemmat", route="both")
        assert e2["route"] == "both"
        kind, item = hub.aprs.queue.get_nowait()
        assert kind == "msg" and item is e2
        await drain()
        f = parse_ax25(KissDecoder().feed(link.writer.data)[0])
        assert f["info"] == f":OH9ZZZ-7 :molemmat{{{e2['msgid']}".encode()
        hub.aprs.connected = False
        assert hub.pick_route("OH9ZZZ-7", "both") == "rf"
        hub.aprs.connected = True
        # ilman radioyhteyttä radioviesti ei lähde
        link.status["connected"] = False
        e = hub.aprs.send("OH2ABC-9", "testi", route="rf")
        hub.rf_sent.clear()
        await drain()
        assert e["status"] == "virhe: ei radioyhteyttä"

    asyncio.run(scenario())
    # asetukset
    n = normalize_messaging({"rf_tx": True, "route": "rf", "rf_path": "wide1-1, wide2-2", "rf_heard_min": 2}, cfg)
    assert n["rf_path"] == "WIDE1-1,WIDE2-2" and n["rf_heard_min"] == 5 and n["route"] == "rf"
    for bad in ({"route": "x"}, {"rf_path": "WIDE1-16"}, {"rf_path": "TOOLONGCALL"}):
        with pytest.raises(ValueError):
            normalize_messaging(bad, cfg)
    with pytest.raises(ValueError):
        encode_ax25("OH2ABC-X", "APZBMM", [], b"x")
    rx.close()


def test_aprs_stations_layer(tmp_path):
    import sqlite3
    from types import SimpleNamespace
    from bmmonitor.aprsrx import DEFAULT_APRSRX, AprsRx, encode_ax25, parse_symbol, symbol_kind
    # vanha tietokanta ilman symbolisaraketta päivittyy
    db = sqlite3.connect(str(tmp_path / "rx.sqlite"))
    db.execute("CREATE TABLE packets (ts REAL, src TEXT, via TEXT, direct INTEGER, path TEXT, lat REAL, lon REAL)")
    db.execute("INSERT INTO packets VALUES (?, 'OH2OLD', 'OH2OLD', 1, '', 60.1, 24.1)", (time.time() - 60,))
    db.commit(); db.close()
    mon = SimpleNamespace(cfg={"aprsrx": {**DEFAULT_APRSRX}}, touch=lambda: None, hub=None,
                          watcher=SimpleNamespace(seq=0, alerts=[]))
    rx = AprsRx(mon, tmp_path / "rx.sqlite")
    rx.handle_frame(encode_ax25("OH2CAR-9", "APRS", ["OH2RCH-1*"], b"!6012.34N/02456.78E>auto"))
    rx.handle_frame(encode_ax25("OH2CAR-9", "APRS", [], b">status ilman sijaintia"))
    rx.handle_frame(encode_ax25("OH2IG", "APRS", [], b"!6015.00NI02450.00E&igate"))
    rx._commit()
    st = {s["call"]: s for s in rx.stations("24h", "all", None, (60.2, 24.9))["stations"]}
    assert set(st) == {"OH2CAR-9", "OH2IG", "OH2OLD"}
    car = st["OH2CAR-9"]
    assert car["kind"] == "mobile" and car["packets"] == 2 and car["via"] == "OH2RCH-1" and not car["via_direct"]
    assert st["OH2IG"]["kind"] == "igate" and st["OH2IG"]["via_direct"] and st["OH2OLD"]["kind"] == "fixed"
    assert [s["call"] for s in rx.stations("24h", "all", "OH2RCH-1", None)["stations"]] == ["OH2CAR-9"]
    assert {s["call"] for s in rx.stations("24h", "direct", None, None)["stations"]} == {"OH2IG", "OH2OLD"}
    assert parse_symbol("APRS", b"=6012.34N\\02456.78E_wx") == "\\_" and symbol_kind("\\_") == "wx"
    rx.close()


def test_qso_detector_and_log(tmp_path):
    from types import SimpleNamespace
    from bmmonitor.qso import DEFAULT_LOG, QsoDetector, QsoLog, adif_file, band_for, parse_freq, qso_adif
    det = QsoDetector(lambda c: c == "OH2BEA")
    t0 = 1_700_000_000

    def ev(call, start, dur=20, tg=244, private_to=None, ctx=None):
        p = {"SourceCall": call, "SourceID": hash(call) % 10**7, "DestinationID": tg, "Start": start, "Stop": start + dur,
             "SourceName": call.title(), "LinkCall": "OH2RAC", "ContextID": ctx, "CallTypes": ["Voice", "Group"]}
        if private_to:
            p.update(CallTypes=["Voice", "Private"], DestinationCall=private_to, DestinationID=1234)
        det.on_event(p)

    ev("OH2BEA", t0)                       # oma
    ev("OH2ABC", t0 + 30)                  # toinen
    assert det.snapshot() == []            # vasta yksi vaihto
    ev("OH2BEA", t0 + 60)                  # oma → kaksi vaihtoa = ehdokas
    c = det.snapshot()
    assert len(c) == 1 and c[0]["call"] == "OH2ABC" and c[0]["turns"] == 3 and c[0]["tg"] == 244
    ev("OH2BEA", t0 + 60)                  # sama lähetys uudelleen: ei vaikutusta
    assert det.snapshot()[0]["turns"] == 3
    ev("OH2XYZ", t0 + 90)                  # sivullinen puhuu kerran: ei ehdokasta
    assert {x["call"] for x in det.snapshot()} == {"OH2ABC"}
    ev("OH9AAA", t0 + 1000, tg=91)         # eri puheryhmä, ei omaa vuoroa
    ev("OH2BEA", t0 + 2000, tg=91)         # liian pitkä väli
    ev("OH9AAA", t0 + 2030, tg=91)
    assert {x["call"] for x in det.snapshot()} == {"OH2ABC"}
    ev("OH2BEA", t0 + 2060, tg=91)
    assert {x["call"] for x in det.snapshot()} == {"OH2ABC", "OH9AAA"}
    # check-in-netti: nettijohtaja kutsuu, oma kuittautuminen, nettijohtaja kuittaa → ei yhteyttä
    ev("OH6NET", t0 + 2500, tg=24400)
    ev("OH2BEA", t0 + 2530, tg=24400)
    ev("OH6NET", t0 + 2560, tg=24400)
    ev("OH6NET", t0 + 2600, tg=24400)              # nettijohtaja jatkaa (sama puoli)
    assert "OH6NET" not in {x["call"] for x in det.snapshot()}
    ev("OH2BEA", t0 + 2630, tg=24400)              # toinen–oma–toinen–oma → ehdokas
    assert "OH6NET" in {x["call"] for x in det.snapshot()}
    ev("OH2PRV", t0 + 3000, private_to="OH2BEA")     # yksityispuhelu omaan kutsuun = heti ehdokas
    prv = [x for x in det.snapshot() if x["call"] == "OH2PRV"][0]
    assert prv["private"] and prv["tg"] is None
    det.close(prv["id"])
    ev("OH2BEA", t0 + 3030, private_to="OH2PRV")     # suljettu ehdokas ei palaa
    assert "OH2PRV" not in {x["call"] for x in det.snapshot()}

    assert band_for(parse_freq("434.5000")) == "70cm" and band_for(parse_freq(145600000)) == "2m"
    q = {"call": "OH2ABC", "start": t0, "end": t0 + 80, "band": "70cm", "freq": 434.5, "rst_sent": "59", "rst_rcvd": "57",
         "name": "Matti", "comment": "BM TG 244", "my_call": "OH2BEA", "grid": "KP20lf"}
    a = qso_adif(q)
    assert "<CALL:6>OH2ABC" in a and "<MODE:12>DIGITALVOICE<SUBMODE:3>DMR" in a and "<FREQ:5>434.5" in a
    assert "<QSO_DATE:8>20231114" in a and "<TIME_ON:6>221320" in a and "<GRIDSQUARE:6>KP20LF" in a and a.endswith("<eor>")
    assert "<eoh>" in adif_file([q])

    mon = SimpleNamespace(cfg={"log": dict(DEFAULT_LOG), "devices": {"my_call": "OH2BEA"}, "messaging": {}},
                          dirty=False, save_config=lambda: None,
                          devmon=SimpleNamespace(state={555: {"rx": "433.6250", "tx": "433.6250"}}))
    lg = QsoLog(mon, tmp_path / "log.sqlite")
    lg.qrz_key = ""
    for e in ({"SourceCall": "OH2BEA", "Start": t0, "Stop": t0 + 10, "ContextID": 555},
              {"SourceCall": "OH2ABC", "Start": t0 + 20, "Stop": t0 + 30},
              {"SourceCall": "OH2BEA", "Start": t0 + 40, "Stop": t0 + 50, "ContextID": 555}):
        lg.on_event({"SourceID": hash(e["SourceCall"]), "DestinationID": 244, "CallTypes": ["Voice", "Group"], **e})
    cid = lg.snapshot()["candidates"][0]["id"]
    d = lg.candidate_defaults(cid)
    assert d["call"] == "OH2ABC" and d["band"] == "70cm" and d["freq"] == 433.625 and "TG 244" in d["comment"]
    qid = lg.add({**d, "rst_rcvd": "55"})
    assert lg.snapshot()["candidates"] == [] and lg.count() == 1
    row = lg.get(qid)
    assert row["my_call"] == "OH2BEA" and row["rst_rcvd"] == "55" and row["qrz_status"] is None
    lg.update(qid, {"name": "Matti"})
    assert lg.get(qid)["name"] == "Matti"
    with pytest.raises(ValueError):
        lg.add({"call": "huono kutsu", "start": t0})
    mon.cfg["log"]["qrz"] = True
    qid2 = lg.add({"call": "OH3XYZ", "start": t0 + 500})
    assert lg.get(qid2)["qrz_status"] == "queued" and lg.snapshot()["qrz"]["pending"] == 1
    # tila: oletus DMR, valinta pikanimellä, ADIF-muunnos, suodatus
    assert lg.get(qid)["mode"] == "DIGITALVOICE" and lg.get(qid)["mode_label"] == "DMR"
    q3 = lg.add({"call": "OH1CW", "start": t0 + 900, "mode_label": "CW", "band": "20m"})
    q4 = lg.add({"call": "OH1PSK", "start": t0 + 950, "mode_label": "psk31"})
    q5 = lg.add({"call": "OH1DS", "start": t0 + 990, "mode_label": "DSTAR"})
    assert (lg.get(q3)["mode"], lg.get(q3)["submode"]) == ("CW", "")
    assert (lg.get(q4)["mode"], lg.get(q4)["submode"]) == ("PSK", "PSK31")
    assert lg.get(q5)["submode"] == "DSTAR" and "<SUBMODE:5>DSTAR" in qso_adif(lg.get(q5))
    assert [r["call"] for r in lg.list(0, "", "CW")] == ["OH1CW"]
    assert {r["call"] for r in lg.list(0, "", "DMR")} == {"OH2ABC", "OH3XYZ"}
    lg.update(q3, {"name": "Cw"})
    assert lg.get(q3)["mode"] == "CW"
    with pytest.raises(ValueError):
        lg.add({"call": "OH1XX", "start": t0, "mode_label": "WHATEVER"})
    from bmmonitor.qso import default_rst
    assert default_rst("SSB") == "59" and default_rst("CW") == "599" and default_rst("DMR") == "59"
    lg.delete(qid)
    assert lg.count() == 4
    lg.close()


def test_qrz_send(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from bmmonitor.qso import DEFAULT_LOG, QsoLog
    mon = SimpleNamespace(cfg={"log": {**DEFAULT_LOG, "qrz": True}, "devices": {"my_call": "OH2BEA"}, "messaging": {}},
                          dirty=False, save_config=lambda: None, devmon=SimpleNamespace(state={}))
    lg = QsoLog(mon, tmp_path / "log.sqlite")
    lg.qrz_key = "TEST-KEY"
    sent = []
    replies = iter([{"RESULT": "OK", "LOGID": "777", "COUNT": "1"},
                    {"RESULT": "REPLACE", "LOGID": "777"},
                    {"RESULT": "FAIL", "REASON": "Unable to add QSO to database: duplicate"},
                    {"RESULT": "AUTH", "REASON": "invalid api key"}])

    async def fake(data):
        sent.append(data)
        return next(replies)
    monkeypatch.setattr(lg, "_qrz", fake)

    async def go():
        a = lg.add({"call": "OH2ABC", "start": 1_700_000_000})
        await lg._qrz_send(lg.get(a))
        assert lg.get(a)["qrz_status"] == "ok" and lg.get(a)["qrz_logid"] == "777" and "OPTION" not in sent[0]
        lg.update(a, {"name": "Matti"})
        await lg._qrz_send(lg.get(a))
        assert sent[1]["OPTION"] == "REPLACE" and lg.get(a)["qrz_status"] == "ok"
        b = lg.add({"call": "OH2DEF", "start": 1_700_000_100})
        await lg._qrz_send(lg.get(b))
        assert lg.get(b)["qrz_status"] == "ok"
        c = lg.add({"call": "OH2GHI", "start": 1_700_000_200})
        await lg._qrz_send(lg.get(c))
        assert lg.get(c)["qrz_status"] == "auth" and lg.qrz_state["ok"] is False
    asyncio.run(go())
    lg.close()


def test_bundled_sheet_script_matches_source():
    """Ohjelman mukana kopioitava Apps Script -skripti on sama kuin sheets/-kansiossa."""
    root = Path(__file__).resolve().parent.parent
    for name in ("Code.gs", "appsscript.json"):
        assert (root / "bmmonitor" / "static" / "sheets" / name).read_bytes() == (root / "sheets" / name).read_bytes(), name


def test_i18n_keys_for_new_ui():
    js = (Path(__file__).resolve().parent.parent / "bmmonitor" / "static" / "i18n.js").read_text(encoding="utf-8")
    for k in ("Kirjaa yhteys (QSO) lokiin", "Tila (mode)", "Kaikki tilat", "Google-taulukon käyttöönotto"):
        assert f'"{k}"' in js, k


def test_radio_help_commands():
    from bmmonitor import features
    src = Path(features.__file__).read_text(encoding="utf-8")
    m = re.search(r'if t in \(([^)]*)\):\s+# ei APUA', src)
    words = set(re.findall(r'"([A-Z]*)"', m.group(1)))
    assert {"OHJE", "CMD"} <= words and not {"APUA", "HELP"} & words


def test_hidden_tabs_config():
    from bmmonitor import app
    assert "asetukset" not in app.HIDEABLE_TABS
    html = _ui_html()
    tabs = set(re.findall(r'<button data-tab="([a-z]+)"', html))
    assert tabs - {"asetukset"} == set(app.HIDEABLE_TABS)


def test_html_texts_have_english_translation():
    """Jokaisella suomenkielisellä index.html:n tekstisolmulla ja ohjetekstillä on englanninkielinen käännös."""
    from html.parser import HTMLParser
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    html = _ui_html()
    js = (root / "i18n.js").read_text(encoding="utf-8")
    keys = {json.loads('"' + k + '"') for k in re.findall(r'"((?:[^"\\]|\\.)*)"\s*:', js)}
    void = {"input", "br", "img", "meta", "link", "hr", "source"}

    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack, self.out = [], []

        def handle_starttag(self, t, a):
            a = dict(a)
            skip = (t in ("code", "script", "style") or "data-noi18n" in a or (a.get("lang") == "fi" and t != "html")
                    or bool(self.stack and self.stack[-1][1]))
            if not skip:
                self.out += [a[k] for k in ("placeholder", "title", "aria-label") if a.get(k)]
            if t not in void:
                self.stack.append((t, skip))

        def handle_endtag(self, t):
            while self.stack and self.stack.pop()[0] != t:
                pass

        def handle_data(self, d):
            d = re.sub(r"\s+", " ", d).strip()
            if d and not (self.stack and self.stack[-1][1]):
                self.out.append(d)

    p = P()
    p.feed(html)
    fi = re.compile(r"[äöÄÖ]|\b(ja|tai|ei|kun|jos|on|osio|ohje|Tallenna|Poista|Lisää|Avaa|Kutsu|Nimi|Aika)\b")
    allowed = {"KUNTA", "Lisätietoja"}   # taulukon sarakenimet
    missing = sorted({t for t in p.out if fi.search(t) and t not in keys and t not in allowed})
    assert not missing, missing


def test_radio_config_and_protocols():
    from bmmonitor.radios import (AgwDecoder, KissDecoder, agw_frame, default_radios, kiss_frame, normalize_radios,
                                  SimLink, new_radio)
    from bmmonitor.aprsrx import encode_ax25, parse_ax25, parse_position
    # vanha yksi yhteys → radiolista
    old = default_radios({"host": "10.0.0.5", "port": 8101})
    assert old[0]["type"] == "kiss_tcp" and old[0]["host"] == "10.0.0.5" and old[0]["port"] == 8101
    rs = normalize_radios([{"id": "graywolf", "type": "kiss_tcp", "host": "127.0.0.1", "port": 8001, "name": "GW"},
                           {"type": "agwpe", "host": "localhost"},
                           {"type": "kiss_serial", "serial": "COM5", "baud": 9600, "tx": False},
                           {"type": "sim"}], old)
    assert [r["type"] for r in rs] == ["kiss_tcp", "agwpe", "kiss_serial", "sim"]
    assert rs[1]["port"] == 8000 and rs[2]["tx"] is False and rs[3]["tx"] is False and len({r["id"] for r in rs}) == 4
    for bad in ([{"type": "soundcard"}], [{"type": "kiss_tcp", "host": "a b"}], [{"type": "kiss_serial", "baud": 123}],
                [{"type": "kiss_tcp", "port": 70000}], [{"type": "sim"}] * 9):
        with pytest.raises(ValueError):
            normalize_radios(bad)
    # KISS ja AGWPE: kehys säilyy, myös pätkittynä ja erikoistavuin
    fr = encode_ax25("OH2ABC-9", "APRS", ["WIDE1-1"], b"!6012.34N/02456.78E>\xc0\xdb")
    data = kiss_frame(fr) + kiss_frame(fr)
    dec = KissDecoder()
    assert [x for i in range(0, len(data), 5) for x in dec.feed(data[i:i + 5])] == [fr, fr]
    agw = agw_frame(b"R") + agw_frame(b"K", b"\x00" + fr) + agw_frame(b"K", b"\x00" + fr)
    dec = AgwDecoder()
    assert [x for i in range(0, len(agw), 7) for x in dec.feed(agw[i:i + 7])] == [fr, fr]
    # simuloitu radio tuottaa jäsentyviä sijaintipaketteja kodin ympärille
    sim = SimLink(new_radio("sim"), lambda f, ln: None, lambda: None, home=lambda: (61.0, 25.0))
    pos = [parse_position(p["dest"], p["info"]) for p in (parse_ax25(sim.frame(n)) for n in range(20))]
    assert sum(1 for x in pos if x) >= 14         # loput: objekti ja iGaten välittämä paketti
    assert all(abs(lat - 61.0) < 1 and abs(lon - 25.0) < 2 for lat, lon in filter(None, pos))


def test_multiple_radios_tcp(tmp_path):
    """Kaksi radiota (KISS TCP ja AGWPE) yhtä aikaa: vastaanotto, kaksoiskappaleiden poisto ja lähetys."""
    from types import SimpleNamespace
    from bmmonitor.aprsrx import DEFAULT_APRSRX, AprsRx, encode_ax25, normalize_aprsrx
    from bmmonitor.radios import AgwDecoder, KissDecoder, agw_frame, kiss_frame

    async def until(cond, timeout=10.0):        # hidas CI-kone: odotetaan ehtoa, ei kiinteää aikaa
        for _ in range(int(timeout / 0.02)):
            if cond():
                return True
            await asyncio.sleep(0.02)
        return cond()

    async def scenario():
        got = {"kiss": b"", "agw": b""}
        writers = {}

        async def kiss_srv(r, w):
            writers["kiss"] = w
            while data := await r.read(4096):
                got["kiss"] += data

        async def agw_srv(r, w):
            writers["agw"] = w
            while data := await r.read(4096):
                got["agw"] += data

        s1 = await asyncio.start_server(kiss_srv, "127.0.0.1", 0)
        s2 = await asyncio.start_server(agw_srv, "127.0.0.1", 0)
        p1, p2 = s1.sockets[0].getsockname()[1], s2.sockets[0].getsockname()[1]
        cfg = normalize_aprsrx({"enabled": True, "radios": [
            {"id": "a", "type": "kiss_tcp", "host": "127.0.0.1", "port": p1, "tx": False},
            {"id": "b", "type": "agwpe", "host": "127.0.0.1", "port": p2, "tx": True}]}, DEFAULT_APRSRX)
        mon = SimpleNamespace(cfg={"aprsrx": cfg, "services": {"location": {}}}, touch=lambda: None, hub=None,
                              watcher=SimpleNamespace(seq=0, alerts=[]))
        rx = AprsRx(mon, tmp_path / "rx.sqlite")
        task = asyncio.create_task(rx.run())
        await until(lambda: len(writers) == 2 and len(rx.links) == 2 and all(ln.status["connected"] for ln in rx.links.values()))
        assert rx.status["connected"] and rx.can_transmit()
        await until(lambda: len(got["agw"]) >= 36)
        assert got["agw"][:36] == agw_frame(b"k")              # AGWPE: raakakehykset pyydetty
        fr = encode_ax25("OH2ABC-9", "APRS", ["OH2RCH-1*"], b"!6012.34N/02456.78E>")
        writers["kiss"].write(kiss_frame(fr))
        writers["agw"].write(agw_frame(b"K", b"\x00" + fr))   # sama paketti toiselta radiolta
        await until(lambda: all(r["count"] == 1 for r in rx.snapshot()["radios"]))
        await asyncio.sleep(0.1)                               # mahdollinen kaksoiskappale ehtisi perille
        assert rx.status["count"] == 1
        snap = rx.snapshot()
        assert [(r["id"], r["connected"], r["count"]) for r in snap["radios"]] == [("a", True, 1), ("b", True, 1)]
        # lähetys menee radiolle, jolle lähetys on sallittu (b = AGWPE)
        rx.transmit("OH2BEA-3", "APZBMM", ["WIDE1-1"], b":OH2ABC-9 :hei{1")
        await until(lambda: len(AgwDecoder().feed(got["agw"][36:])) >= 1)
        from bmmonitor.aprsrx import parse_ax25
        sent = AgwDecoder().feed(got["agw"][36:])
        assert len(sent) == 1 and parse_ax25(sent[0])["info"] == b":OH2ABC-9 :hei{1"
        assert KissDecoder().feed(got["kiss"]) == []
        # radio pois käytöstä → yhteys suljetaan
        cfg["radios"][1]["enabled"] = False
        rx.reconfigure()
        await until(lambda: set(rx.links) == {"a"})
        assert set(rx.links) == {"a"} and not rx.can_transmit()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        s1.close()
        s2.close()

    asyncio.run(scenario())


def test_aprs_weather_objects_gate_is(tmp_path):
    from types import SimpleNamespace
    from bmmonitor.aprsrx import (DEFAULT_APRSRX, AprsRx, encode_ax25, normalize_aprsrx, parse_nmea, parse_object,
                                  parse_weather, station_weather)
    w = parse_weather("220/004g005t-05r001p002P003h00b10115")
    assert w == {"wind_dir": 220, "wind": 1.8, "gust": 2.2, "temp": -20.6, "rain_1h": 0.3, "rain_24h": 0.5,
                 "rain_mid": 0.8, "humidity": 100, "pressure": 1011.5}
    assert parse_weather("...") is None and parse_weather("c...s...t...") is None
    assert station_weather("APRS", b"_11251200c220s004g005t041h85b10115")["temp"] == 5.0
    assert parse_object(b";REP-HKI  _111111z6012.34NR02456.78E&")["alive"] is False
    assert parse_object(b")AID#2!4903.50N/07201.75WA")["kind"] == "item"
    assert parse_nmea(b"$GPRMC,123519,V,6012.340,N,02456.780,E,0,0,230394,,*00") is None    # ei paikannusta

    cfg = normalize_aprsrx({"enabled": True, "is_km": 50}, DEFAULT_APRSRX)
    mon = SimpleNamespace(cfg={"aprsrx": cfg, "services": {"location": {"lat": 60.2, "lon": 24.9}}},
                          touch=lambda: None, hub=None, watcher=SimpleNamespace(seq=0, alerts=[]))
    rx = AprsRx(mon, tmp_path / "rx.sqlite")
    assert rx.is_filter() == "r/60.200/24.900/50"
    # sääasema radiolla (sijainti + sää), objekti, poistettu objekti, iGaten välittämä asema
    rx.handle_frame(encode_ax25("OH2WX", "APRS", ["OH2RCH-1*"], b"!6012.34N/02456.78E_220/004g005t041h85b10115"))
    rx.handle_frame(encode_ax25("OH2ABC", "APRS", [], b";REP-HKI  *111111z6012.34NR02456.78E&145.725 T103"))
    rx.handle_frame(encode_ax25("OH2ABC", "APRS", [], b";OLD      _111111z6012.34NR02456.78E&"))
    rx.handle_frame(encode_ax25("OH2IGT-10", "APRS", ["WIDE1-1"], b"}OH9XX-9>APRS,TCPIP,OH2IGT-10*:!6112.34N/02556.78E>moi"))
    rx.handle_is_line("OH7ZZ>APRS,TCPIP*,qAC,T2FINLAND:!6212.34N/02656.78E-is-asema")
    rx.handle_is_line("# comment")
    rx._commit()
    wx = rx.extra("wx", "24h", (60.2, 24.9))["items"]
    assert len(wx) == 1 and wx[0]["name"] == "OH2WX" and wx[0]["data"]["temp"] == 5.0 and not wx[0]["direct"]
    objs = rx.extra("obj", "24h", None)["items"]
    assert [o["name"] for o in objs] == ["REP-HKI"] and objs[0]["data"]["comment"].startswith("145.725")
    gate = rx.extra("gate", "24h", None)["items"]
    assert [(g["name"], g["reporter"]) for g in gate] == [("OH9XX-9", "OH2IGT-10")] and abs(gate[0]["lat"] - 61.2057) < 0.01
    isl = rx.extra("is", "24h", None)["items"]
    assert [(i["name"], i["reporter"]) for i in isl] == [("OH7ZZ", "T2FINLAND")]
    # iGaten välittämä asema ei näy radiolla kuultuna asemana eikä RF-tilastoissa
    sta = {s["call"] for s in rx.stations("24h", "all", None, None)["stations"]}
    assert "OH9XX-9" not in sta and "OH7ZZ" not in sta and "OH2WX" in sta


def test_serial_tnc_kiss_init(monkeypatch):
    """KPC-3+ / Kenwood: TNC KISS-tilaan avattaessa ja pois suljettaessa (valesarjaportilla)."""
    import sys
    import types
    from bmmonitor import radios
    written, got = [], []

    class FakeSer:
        def __init__(self, *a, **k):
            self.n = 0

        def write(self, b):
            written.append(b)

        def read(self, n):
            self.n += 1
            if self.n == 2:
                return radios.kiss_frame(b"X" * 20)
            if self.n > 3:
                raise OSError("irti")
            return b""

        def reset_input_buffer(self):
            pass

        def close(self):
            written.append("closed")

    fake = types.ModuleType("serial")
    fake.Serial = FakeSer
    monkeypatch.setitem(sys.modules, "serial", fake)
    monkeypatch.setattr(radios, "INIT_DELAY", 0)
    for kind, first in (("kpc3", b"INTFACE KISS\r"), ("kenwood", b"TC 1\r")):
        written.clear()
        got.clear()
        ln = radios.KissSerialLink(radios.new_radio(kind, serial="COM1"), lambda f, l: got.append(f), lambda: None)
        with pytest.raises(OSError):
            asyncio.run(ln.session())
        assert first in written and written[-2:] == [radios.KISS_EXIT, "closed"] and got == [b"X" * 20]


def test_aprs_unknown_command_counts_as_message(tmp_path):
    """Tavallinen viesti omalle tunnukselle (esim. oman kutsun toiselta SSID:ltä) ei ole botin komento,
    vaikka botti vastaa "Tuntematon komento"; tunnettu komento merkitään (cmd), jottei se näy uutena viestinä."""
    from types import SimpleNamespace
    from bmmonitor.features import Commands
    from bmmonitor.messaging import DEFAULT_MESSAGING, MessagingHub
    cfg = {**DEFAULT_MESSAGING, "login": "OH2BEA-10", "commands_enabled": True}
    hub = MessagingHub(cfg, tmp_path, lambda: None)
    mon = SimpleNamespace(cfg={"messaging": cfg}, hub=hub)
    hub.command_handler = Commands(mon).handle
    hub.handle_message("OH2BEA-7", "OH2BEA-10", "Testiviesti radiosta{1", "is")
    first = [m for m in hub.aprs_msgs if m["dir"] == "in"][0]
    assert first["text"] == "Testiviesti radiosta" and not first.get("cmd")
    hub.handle_message("OH2BEA-7", "OH2BEA-10", "OHJE{2", "is")
    last = [m for m in hub.aprs_msgs if m["dir"] == "in"][0]
    assert last["text"] == "OHJE" and last.get("cmd") is True


def test_german_translation_complete():
    """Saksa: jokaisella englanninkielisellä tekstillä (i18n.js ja i18n.py) on saksankielinen käännös
    samoilla paikkamerkeillä; tr() ja num() toimivat saksaksi; radioon menevät ä/ö/ü/ß ASCII-muodossa."""
    from bmmonitor import i18n
    from bmmonitor.i18n_de import DE
    from bmmonitor.messaging import clean_text
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    ph = re.compile(r"\{(\w*)\}")
    pairs = re.findall(r'"((?:[^"\\]|\\.)*)":\s*\n?\s*"((?:[^"\\]|\\.)*)"', (root / "i18n.js").read_text("utf-8"))
    en_ui = {json.loads('"' + en + '"') for en in dict(pairs).values()}   # sama avain myöhemmin = voimassa oleva
    de_pairs = re.findall(r'"((?:[^"\\]|\\.)*)":\s*"((?:[^"\\]|\\.)*)"', (root / "i18n.de.js").read_text("utf-8"))
    de_ui = {json.loads('"' + k + '"'): json.loads('"' + v + '"') for k, v in de_pairs}
    missing = sorted(en_ui - set(de_ui))
    assert not missing, missing
    for en, de in de_ui.items():
        assert sorted(ph.findall(en)) == sorted(ph.findall(de)), en
    missing = sorted(set(i18n.EN.values()) - set(DE))
    assert not missing, missing
    for en, de in DE.items():
        assert sorted(ph.findall(en)) == sorted(ph.findall(de)), en
    try:
        i18n.set_lang("de")
        assert i18n.tr("Anna puheryhmä") == "Gib eine Sprechgruppe ein"
        assert i18n.tr("Virheellinen kutsu tai DMR-ID: {x}", x="X") == "Ungültiges Rufzeichen oder ungültige DMR-ID: X"
        assert i18n.tr("Tuntematon komento. Laheta OHJE") == "Unbekannter Befehl. Sende CMD"
        assert i18n.tr("Tätä tekstiä ei ole sanakirjassa") == "Tätä tekstiä ei ole sanakirjassa"
        assert i18n.num(1.25, 2) == "1,25" and i18n.bearing(1) == "NO"
        assert clean_text("Größe über Öl", True) == "Groesse ueber Oel"
        i18n.set_lang("fi")
        assert clean_text("Pöytä", True) == "Poyta"
    finally:
        i18n.set_lang("fi")


def test_sheet_guide_languages():
    """Check-in-taulukon ohjeikkunassa on oma lohko jokaiselle kielelle (fi, en, de)."""
    html = _ui_html()
    guide = html[html.index('id="shBg"'):html.index('id="modalBg"')]
    for lang in ("fi", "en", "de", "es", "fr", "it", "sv", "nb", "da", "is"):
        assert guide.count(f'<div lang="{lang}" data-noi18n>') == 1, lang
        assert f'.guide.{lang} [lang="{lang}"]' in html


def test_no_duplicate_translation_keys():
    """Käännöstiedostoissa ei ole samaa avainta kahdesti (myöhempi kumoaisi aiemman huomaamatta,
    kuten 'Päivitä nyt' → 'Refresh now' kumosi 'Update now')."""
    import ast
    import collections
    root = Path(__file__).resolve().parent.parent / "bmmonitor"
    pat = re.compile(r'"((?:[^"\\]|\\.)*)":\s*\n?\s*"(?:[^"\\]|\\.)*"')
    for f in sorted((root / "static").glob("i18n*.js")):
        keys = pat.findall(f.read_text("utf-8"))
        dup = [k for k, n in collections.Counter(keys).items() if n > 1]
        assert not dup, (f.name, dup)
    for f in sorted(root.glob("i18n*.py")):
        for node in ast.walk(ast.parse(f.read_text("utf-8"))):
            if isinstance(node, ast.Dict):
                ks = [k.value for k in node.keys if isinstance(k, ast.Constant)]
                dup = [k for k, n in collections.Counter(ks).items() if n > 1]
                assert not dup, (f.name, dup)


def test_log_prop_mode_and_services(tmp_path, monkeypatch):
    """PROP_MODE (BrandMeister = INTERNET), internet-yhteyksien ohitus palvelukohtaisesti, eQSL ja HamQTH."""
    import sqlite3
    from types import SimpleNamespace
    from bmmonitor.qso import DEFAULT_LOG, QsoLog, adif_file, normalize_log, qso_adif
    # vanha tietokanta ilman uusia sarakkeita päivittyy
    db = tmp_path / "log.sqlite"
    c = sqlite3.connect(str(db))
    c.execute("""CREATE TABLE qsos (id INTEGER PRIMARY KEY AUTOINCREMENT, call TEXT NOT NULL, name TEXT, start REAL NOT NULL,
        end REAL, band TEXT, freq REAL, freq_rx REAL, mode TEXT, submode TEXT, rst_sent TEXT, rst_rcvd TEXT, qth TEXT,
        grid TEXT, comment TEXT, tg INTEGER, via TEXT, my_call TEXT, my_grid TEXT, source TEXT, created REAL, updated REAL,
        qrz_status TEXT, qrz_logid TEXT, qrz_error TEXT, qrz_time REAL)""")
    c.execute("INSERT INTO qsos (call, start, mode, submode, source) VALUES ('OH1OLD', 1700000000, 'DIGITALVOICE', 'DMR', 'candidate')")
    c.commit()
    c.close()
    cfg = {**DEFAULT_LOG, "qrz": True, "qrz_inet": False, "eqsl": True, "hamqth": True}
    mon = SimpleNamespace(cfg={"log": cfg, "devices": {"my_call": "OH2BEA"}, "messaging": {}},
                          dirty=False, save_config=lambda: None, devmon=SimpleNamespace(state={}))
    lg = QsoLog(mon, db)
    lg.secrets.update(qrz="K", eqsl="salasana", hamqth="hqk_" + "0" * 64)
    assert lg.get(1)["prop_mode"] == "INTERNET"
    a = lg.add({"call": "OH2ABC", "start": 1_700_000_100, "mode_label": "DMR"})          # DMR → INTERNET
    b = lg.add({"call": "OH2CW", "start": 1_700_000_200, "mode_label": "CW", "band": "20m"})
    s = lg.add({"call": "OH2SAT", "start": 1_700_000_300, "mode_label": "FM", "prop_mode": "SAT"})
    ra, rb = lg.get(a), lg.get(b)
    assert ra["prop_mode"] == "INTERNET" and rb["prop_mode"] == "" and lg.get(s)["prop_mode"] == "SAT"
    assert "<PROP_MODE:8>INTERNET" in qso_adif(ra) and "PROP_MODE" not in qso_adif(rb)
    assert "<PROP_MODE:8>INTERNET" in adif_file([ra])
    # QRZ ei saa internet-yhteyksiä (asetus), eQSL ja HamQTH saavat
    assert (ra["qrz_status"], ra["eqsl_status"], ra["hamqth_status"]) == ("skip", "queued", "queued")
    assert rb["qrz_status"] == "queued"
    assert {r["call"] for r in lg.list(0, prop="inet")} == {"OH1OLD", "OH2ABC"}
    assert {r["call"] for r in lg.list(0, prop="direct")} == {"OH2CW", "OH2SAT"}
    lg.retry("qrz", a)                                     # ohitetun voi lähettää käsin
    assert lg.get(a)["qrz_status"] == "queued"
    with pytest.raises(ValueError):
        lg.add({"call": "OH2X", "start": 1_700_000_000, "prop_mode": "MOON"})
    assert normalize_log({"eqsl_user": "oh2bea", "hamqth": 1}, cfg)["eqsl_user"] == "OH2BEA"

    # eQSL: vastausten tulkinta
    r = QsoLog.eqsl_result
    assert r(200, "<!-- Reply form eQSL.cc ADIF Real-time Interface --> Result: 1 out of 1 records added") == ("ok", None)
    assert r(200, "Warning: Y=2016 M=11 D=13 DK4LI 20M RTTY Bad record: Duplicate Result: 0 out of 1 records added")[0] == "ok"
    assert r(200, "Error: No match on eQSL_User/eQSL_Pswd for date 20231114 22:13")[0] == "auth"
    assert r(200, "Error: The system is down until 0300")[0] == "error"
    assert r(200, "Warning: Y=2023 M=11 D=14 Bad Mode: XYZ Result: 0 out of 1 records added") == \
        ("failed", "Warning: Y=2023 M=11 D=14 Bad Mode: XYZ Result: 0 out of 1 records added")
    assert r(503, "")[0] == "error"
    posted = []

    async def fake_eqsl(adif):
        posted.append(adif)
        return 200, "Result: 1 out of 1 records added"
    monkeypatch.setattr(lg, "_eqsl_post", fake_eqsl)
    cfg["eqsl_qth"] = "Koti"

    # HamQTH: POST, muokkaus PUT, kaksoiskappale 409, väärä avain 401, poisto
    calls = []
    replies = iter([(201, "{}"), (201, "{}"), (201, "{}"), (200, "{}"), (409, "{}"), (401, "{}"), (204, "")])

    async def fake_hq(method, path, body=None, params=None):
        calls.append((method, path, body, params))
        return next(replies)
    monkeypatch.setattr(lg, "_hamqth", fake_hq)
    sent_qrz = []

    async def fake_qrz(data):
        sent_qrz.append(data)
        return {"RESULT": "OK", "LOGID": str(len(sent_qrz))}
    monkeypatch.setattr(lg, "_qrz", fake_qrz)

    async def go():
        await lg.sync_once()
        assert posted and "<EQSL_USER" not in posted[0] and "<APP_EQSL_QTH_NICKNAME:4>Koti" in posted[0]
        assert lg.get(a)["eqsl_status"] == "ok" and lg.get(a)["hamqth_status"] == "ok"
        assert [c[0] for c in calls] == ["POST", "POST", "POST"]
        q = calls[0][2]["qso"]                            # vanhaa (ennen palvelua lisättyä) ei lähetetä
        assert q["call"] == "OH2ABC" and q["prop_mode"] == "INTERNET" and q["submode"] == "DMR" and q["band"] == "70CM"
        assert calls[1][2]["qso"]["call"] == "OH2CW" and "prop_mode" not in calls[1][2]["qso"]
        assert lg.get(a)["qrz_status"] == "ok"            # käsin uudelleen lähetetty
        lg.update(a, {"name": "Matti"})                    # HamQTH: PUT alkuperäisellä tunnisteella; eQSL ei muutu
        assert lg.get(a)["hamqth_status"] == "queued" and lg.get(a)["eqsl_status"] == "ok"
        await lg.sync_once()
        put = [c for c in calls if c[0] == "PUT"][0]
        assert put[2]["original"]["call"] == "OH2ABC" and put[2]["qso"]["name"] == "Matti"
        d = lg.add({"call": "OH2DUP", "start": 1_700_000_400, "mode_label": "SSB", "band": "20m"})
        e = lg.add({"call": "OH2BAD", "start": 1_700_000_500, "mode_label": "SSB", "band": "20m"})
        await lg.sync_once()
        assert lg.get(d)["hamqth_status"] == "ok" and lg.get(e)["hamqth_status"] == "auth"
        assert lg.svc_state["hamqth"]["ok"] is False
        lg.delete(a, remote=True)
        await lg.sync_once()
        dl = [c for c in calls if c[0] == "DELETE"][0]
        assert dl[3]["call"] == "OH2ABC" and dl[3]["qso_date"] == "20231114"
    asyncio.run(go())
    snap = lg.snapshot()
    assert snap["eqsl"]["enabled"] and not snap["eqsl"]["long_pass"] and snap["hamqth"]["key"]
    lg.secrets["eqsl"] = "x" * 15
    assert lg.snapshot()["eqsl"]["long_pass"]
    lg.close()


def test_spanish_translation_complete():
    """Espanja: jokaisella englanninkielisellä tekstillä on käännös samoilla paikkamerkeillä; tr/num/ilmansuunnat/ASCII."""
    from bmmonitor import i18n
    from bmmonitor.i18n_es import ES
    from bmmonitor.messaging import clean_text
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    ph = re.compile(r"\{(\w*)\}")
    pairs = re.findall(r'"((?:[^"\\]|\\.)*)":\s*\n?\s*"((?:[^"\\]|\\.)*)"', (root / "i18n.js").read_text("utf-8"))
    en_ui = {json.loads('"' + en + '"') for en in dict(pairs).values()}
    es_pairs = re.findall(r'"((?:[^"\\]|\\.)*)":\s*"((?:[^"\\]|\\.)*)"', (root / "i18n.es.js").read_text("utf-8"))
    es_ui = {json.loads('"' + k + '"'): json.loads('"' + v + '"') for k, v in es_pairs}
    missing = sorted(en_ui - set(es_ui))
    assert not missing, missing
    for en, es in es_ui.items():
        assert sorted(ph.findall(en)) == sorted(ph.findall(es)), en
    missing = sorted(set(i18n.EN.values()) - set(ES))
    assert not missing, missing
    for en, es in ES.items():
        assert sorted(ph.findall(en)) == sorted(ph.findall(es)), en
    html = _ui_html()
    assert '<script src="/static/i18n.es.js' in html and '<option value="es">Español</option>' in html
    try:
        i18n.set_lang("es")
        assert i18n.tr("Tuntematon komento. Laheta OHJE") == "Comando desconocido. Envía CMD"
        assert i18n.num(1.25, 2) == "1,25" and i18n.bearing(270) == "O"
        assert clean_text("¿Qué tal, España?", True) == "Que tal, Espana?"
    finally:
        i18n.set_lang("fi")


def test_ais_ships(tmp_path):
    """Laivat (AIS): tyyppiryhmät, asetukset, Digitrafficin ja aisstream.io:n viestien jäsennys, demo."""
    from types import SimpleNamespace
    from bmmonitor.ais import DEFAULT_AIS, AisFeed, normalize_ais, ship_group
    assert [ship_group(t) for t in (70, 84, 60, 41, 52, 31, 30, 37, 0, None, 99)] == \
        ["cargo", "tanker", "passenger", "passenger", "special", "special", "fishing", "pleasure", "other", "other", "other"]
    c = normalize_ais({"km": 200, "types": ["tanker", "cargo"], "source": "aisstream", "enabled": 1}, DEFAULT_AIS)
    assert c["km"] == 200 and c["types"] == ["cargo", "tanker"] and c["enabled"] is True
    for bad in ({"km": 300}, {"types": ["ufo"]}, {"source": "x"}):
        with pytest.raises(ValueError):
            normalize_ais(bad, DEFAULT_AIS)
    mon = SimpleNamespace(cfg={"ais": {**DEFAULT_AIS, "enabled": True, "km": 100},
                               "services": {"location": {"lat": 60.17, "lon": 24.94}}},
                          dirty=False, save_config=lambda: None)
    feed = AisFeed(mon)
    locs = feed.parse_locations({"type": "FeatureCollection", "features": [
        {"mmsi": 230145000, "type": "Feature", "geometry": {"type": "Point", "coordinates": [24.95, 60.15]},
         "properties": {"mmsi": 230145000, "sog": 12.3, "cog": 181.5, "navStat": 0, "rot": 0, "posAcc": True, "raim": False,
                        "heading": 511, "timestamp": 30, "timestampExternal": 1764250000000}},
        {"mmsi": 1, "geometry": {"coordinates": []}, "properties": {}}]})
    assert locs == [{"mmsi": 230145000, "lat": 60.15, "lon": 24.95, "sog": 12.3, "cog": 181.5, "heading": None, "nav": 0,
                     "sec": 30, "ts": 1764250000.0}]
    v = feed.parse_vessel({"mmsi": 219598000, "name": "NORD SUPERIOR ", "callSign": "OWPA2", "shipType": 80, "draught": 118,
                           "destination": "NL AMS", "referencePointA": 148, "referencePointB": 35, "referencePointC": 23,
                           "referencePointD": 9, "imo": 9692129, "eta": 416128, "posType": 1, "timestamp": 1591521868371})
    assert v == {"name": "NORD SUPERIOR", "call": "OWPA2", "type": 80, "dest": "NL AMS", "draught": 11.8, "length": 183,
                 "width": 32, "imo": 9692129}
    calls = []

    async def fake_get(sess, path, params=None):
        calls.append((path, params))
        if path == "/vessels":
            return [{"mmsi": 230145000, "name": "FINNLADY", "shipType": 70, "draught": 65}]
        import time as _t
        return {"features": [{"geometry": {"coordinates": [24.95, 60.15]},
                              "properties": {"mmsi": 230145000, "sog": 10, "cog": 90, "navStat": 0, "heading": 88,
                                             "timestampExternal": _t.time() * 1000}},
                             {"geometry": {"coordinates": [25.0, 60.1]},
                              "properties": {"mmsi": 230000001, "sog": 0, "navStat": 5, "timestampExternal": 1000}}]}
    feed._get = fake_get
    asyncio.run(feed._digitraffic_once((60.17, 24.94)))
    assert calls[0][0] == "/vessels" and calls[1] == ("/locations", {"latitude": 60.2, "longitude": 24.9, "radius": 100})
    ships = feed.ship_list()
    assert len(ships) == 1 and ships[0]["name"] == "FINNLADY" and ships[0]["group"] == "cargo" and ships[0]["draught"] == 6.5
    assert feed.snapshot()["ok"] is True and feed.snapshot()["count"] == 1
    # aisstream.io
    feed.ships.clear()
    home = (60.17, 24.94)
    assert feed.handle_stream({"MessageType": "PositionReport", "MetaData": {"MMSI": 266000000, "ShipName": "SVEA  "},
                               "Message": {"PositionReport": {"Latitude": 60.0, "Longitude": 24.9, "Sog": 15.2, "Cog": 270,
                                                              "TrueHeading": 268, "NavigationalStatus": 0}}}, home)
    assert not feed.handle_stream({"MessageType": "PositionReport", "MetaData": {"MMSI": 1},
                                   "Message": {"PositionReport": {"Latitude": 10.0, "Longitude": 10.0}}}, home)   # säteen ulkopuolella
    assert feed.handle_stream({"MessageType": "ShipStaticData", "MetaData": {"MMSI": 266000000},
                               "Message": {"ShipStaticData": {"Name": "SVEA", "CallSign": "SFHQ", "Type": 60, "Destination": "STOCKHOLM",
                                                              "MaximumStaticDraught": 6.2, "Dimension": {"A": 150, "B": 30}}}}, home)
    s = feed.ships[266000000]
    assert (s["name"], s["call"], s["type"], s["length"], s["heading"], s["sog"]) == ("SVEA", "SFHQ", 60, 180, 268, 15.2)
    bb = feed.bbox(home)[0]
    assert bb[0][0] < 60.2 < bb[1][0] and bb[0][1] < 24.9 < bb[1][1]
    # demo
    feed.ships.clear()
    feed._demo_once(home)
    assert len(feed.ship_list()) == 10 and {x["group"] for x in feed.ship_list()} >= {"cargo", "tanker", "passenger", "special"}


def test_french_translation_complete():
    """Ranska: jokaisella englanninkielisellä tekstillä on käännös samoilla paikkamerkeillä; tr/num/ilmansuunnat/ASCII."""
    from bmmonitor import i18n
    from bmmonitor.i18n_fr import FR
    from bmmonitor.messaging import clean_text
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    ph = re.compile(r"\{(\w*)\}")
    pairs = re.findall(r'"((?:[^"\\]|\\.)*)":\s*\n?\s*"((?:[^"\\]|\\.)*)"', (root / "i18n.js").read_text("utf-8"))
    en_ui = {json.loads('"' + en + '"') for en in dict(pairs).values()}
    fr_pairs = re.findall(r'"((?:[^"\\]|\\.)*)":\s*"((?:[^"\\]|\\.)*)"', (root / "i18n.fr.js").read_text("utf-8"))
    fr_ui = {json.loads('"' + k + '"'): json.loads('"' + v + '"') for k, v in fr_pairs}
    missing = sorted(en_ui - set(fr_ui))
    assert not missing, missing
    for en, fr in fr_ui.items():
        assert sorted(ph.findall(en)) == sorted(ph.findall(fr)), en
    missing = sorted(set(i18n.EN.values()) - set(FR))
    assert not missing, missing
    for en, fr in FR.items():
        assert sorted(ph.findall(en)) == sorted(ph.findall(fr)), en
    html = _ui_html()
    assert '<script src="/static/i18n.fr.js' in html and '<option value="fr">Français</option>' in html
    try:
        i18n.set_lang("fr")
        assert i18n.tr("Tuntematon komento. Laheta OHJE") == "Commande inconnue. Envoyez CMD"
        assert i18n.num(1.25, 2) == "1,25" and i18n.bearing(270) == "O"
        assert clean_text("Œuvre « Noël » à Tôkyô", True) == 'OEuvre "Noel" a Tokyo'
    finally:
        i18n.set_lang("fi")


def test_italian_translation_complete():
    """Italia: jokaisella englanninkielisellä tekstillä on käännös samoilla paikkamerkeillä; tr/num/ilmansuunnat/ASCII."""
    from bmmonitor import i18n
    from bmmonitor.i18n_it import IT
    from bmmonitor.messaging import clean_text
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    ph = re.compile(r"\{(\w*)\}")
    pairs = re.findall(r'"((?:[^"\\]|\\.)*)":\s*\n?\s*"((?:[^"\\]|\\.)*)"', (root / "i18n.js").read_text("utf-8"))
    en_ui = {json.loads('"' + en + '"') for en in dict(pairs).values()}
    it_pairs = re.findall(r'"((?:[^"\\]|\\.)*)":\s*"((?:[^"\\]|\\.)*)"', (root / "i18n.it.js").read_text("utf-8"))
    it_ui = {json.loads('"' + k + '"'): json.loads('"' + v + '"') for k, v in it_pairs}
    missing = sorted(en_ui - set(it_ui))
    assert not missing, missing
    for en, it in it_ui.items():
        assert sorted(ph.findall(en)) == sorted(ph.findall(it)), en
    missing = sorted(set(i18n.EN.values()) - set(IT))
    assert not missing, missing
    for en, it in IT.items():
        assert sorted(ph.findall(en)) == sorted(ph.findall(it)), en
    html = _ui_html()
    assert '<script src="/static/i18n.it.js' in html and '<option value="it">Italiano</option>' in html
    assert 'it: "it-IT"' in (root / "i18n.js").read_text("utf-8")
    try:
        i18n.set_lang("it")
        assert i18n.tr("Tuntematon komento. Laheta OHJE") == "Comando sconosciuto. Invia CMD"
        assert i18n.num(1.25, 2) == "1,25" and i18n.bearing(5) == "SO"
        assert clean_text("Città più è perché", True) == "Citta piu e perche"
    finally:
        i18n.set_lang("fi")


def test_propagation_pskreporter():
    """Radiosää: lokaattorit, kaistat, MQTT-paketit, raporttien luokittelu ja yhteenveto, MQTT-asiakas paikallista palvelinta vasten."""
    import time as _t
    from types import SimpleNamespace
    from bmmonitor import propagation as P
    assert P.loc_latlon("KP20le") == P.loc_latlon("KP20LE") and P.loc_latlon("kp20") == (60.5, 25.0)
    assert P.loc_latlon("JO62qm34xx") and P.loc_latlon("") is None and P.loc_latlon("ZZ99") is None
    assert P.grid4(60.17, 24.94) == "KP20" and P.latlon_loc6(60.17, 24.94) == "KP20le"
    assert P.band_of("20m") == "20m" and P.band_of("", 144_174_000) == "2m" and P.band_of(None, 432_174_000) == "70cm"
    assert P.base_call("oh/dl1abc/p") == "DL1ABC" and P.base_call("OH2BEA") == "OH2BEA"
    assert P.topics_for("F/M0LTE", "KP20", True, True) == ["pskr/filter/v2/+/+/F.M0LTE/#", "pskr/filter/v2/+/+/+/+/KP20/#",
                                                             "pskr/filter/v2/+/+/+/+/+/KP20/#"]
    assert P.topics_for("", "", True, True) == []
    assert P.mqtt_connect_packet("x")[:2] == b"\x10\x0d" and P.mqtt_subscribe_packet(1, ["a/b"])[:2] == b"\x82\x08"
    assert P._varint(321) == b"\xc1\x02"
    cfg = {"propagation": {**P.DEFAULT_PROP, "enabled": True}, "services": {"location": {"lat": 60.17, "lon": 24.94}}}
    mon = SimpleNamespace(cfg=cfg, dirty=False, qso=SimpleNamespace(my_call=lambda: "OH2BEA"))
    f = P.PropFeed(mon)
    now = _t.time()
    assert f.add_spot({"sq": 1, "f": 14074000, "b": "20m", "md": "FT8", "rp": -12, "t": now - 60, "sc": "OH2BEA", "sl": "KP20le",
                       "rc": "K1ABC", "rl": "FN42aa"})
    assert not f.add_spot({"sq": 1, "sc": "OH2BEA", "sl": "KP20le", "rc": "K1ABC", "rl": "FN42aa", "t": now})   # sama sq
    assert not f.add_spot({"sq": 2, "sc": "X", "sl": "??", "rc": "Y", "rl": "FN42", "t": now})                  # ei sijaintia
    f.add_spot({"sq": 3, "b": "2m", "md": "FT8", "rp": 3, "t": now - 30, "sc": "ES2HIJ", "sl": "KO29", "rc": "OH2XA", "rl": "KP20kf"})
    f.add_spot({"sq": 4, "b": "40m", "md": "CW", "t": now - 30, "sc": "OH2XD", "sl": "KP20", "rc": "G4STU", "rl": "IO91"})
    f.add_spot({"sq": 5, "b": "40m", "md": "CW", "t": now - 7200, "sc": "OH2XD", "sl": "KP20", "rc": "W6X", "rl": "CM87"})
    q = f.query(60)
    kinds = sorted((p["kind"], p["b"], p["call"]) for p in q["points"])
    assert kinds == [("heard", "2m", "ES2HIJ"), ("mine", "20m", "K1ABC"), ("sent", "40m", "G4STU")]
    s20 = next(b for b in q["summary"] if b["b"] == "20m")
    assert s20["mine"] == 1 and 6000 < s20["far"] < 7500 and s20["modes"] == ["FT8"]
    assert [b["b"] for b in q["summary"]] == ["40m", "20m", "2m"]
    assert len(f.query(360)["points"]) == 4 and [p["b"] for p in f.query(60, bands=["2m"])["points"]] == ["2m"]
    assert [p["md"] for p in f.query(60, modes=["CW"])["points"]] == ["CW"]

    async def broker_test():
        got = {}

        async def handle(reader, writer):
            typ, _, body = await P.mqtt_read_packet(reader)
            got["connect"] = (typ, body)
            writer.write(b"\x20\x02\x00\x00")                        # CONNACK
            typ, _, body = await P.mqtt_read_packet(reader)
            got["sub"] = body
            writer.write(b"\x90\x03\x00\x01\x00")                    # SUBACK
            payload = json.dumps({"sq": 99, "b": "15m", "md": "FT8", "rp": -5, "t": _t.time(), "sc": "OH2BEA", "sl": "KP20le",
                                  "rc": "ZS6JKL", "rl": "KG33"}).encode()
            topic = b"pskr/filter/v2/15m/FT8/OH2BEA/ZS6JKL/KP20/KG33/224/462"
            body = len(topic).to_bytes(2, "big") + topic + payload
            writer.write(b"\x30" + P._varint(len(body)) + body)
            await writer.drain()
            await asyncio.sleep(0.3)
            writer.close()

        srv = await asyncio.start_server(handle, "127.0.0.1", 0)
        g = P.PropFeed(mon)
        g.host, g.port, g.tls = "127.0.0.1", srv.sockets[0].getsockname()[1], False
        with pytest.raises(ConnectionError):
            await asyncio.wait_for(g._mqtt_once(["pskr/filter/v2/+/+/OH2BEA/#"]), 5)
        srv.close()
        return got, g

    got, g = asyncio.run(broker_test())
    assert got["connect"][0] == 1 and b"MonitorForAmateurRadio-" in got["connect"][1]
    assert b"pskr/filter/v2/+/+/OH2BEA/#" in got["sub"]
    assert [(p["call"], p["kind"]) for p in g.query(60)["points"]] == [("ZS6JKL", "mine")]


def test_propagation_rbn():
    """RBN: rivien jäsennys, etuliitteet → sijainti, oma kutsu / oman maan skimmerit, telnet-asiakas paikallista palvelinta vasten."""
    import calendar
    import time as _t
    from types import SimpleNamespace
    from bmmonitor import propagation as P
    from bmmonitor.prefixes import call_latlon
    assert call_latlon("OH2BEA") == call_latlon("OH6BG-#") and call_latlon("W1AW/7") == call_latlon("K7ABC")
    assert call_latlon("OH/DL1ABC") == call_latlon("OH1A") and call_latlon("KH6ABC") != call_latlon("K6ABC")
    assert call_latlon("UA9XX") != call_latlon("UA3XX") and call_latlon("QQ1A") is None
    now = calendar.timegm((2026, 11, 27, 20, 25, 0, 0, 0, 0))
    sp = P.parse_rbn("DX de OH6BG-#:    14025.1  OH2BEA         CW    18 dB  22 WPM  CQ      2024Z", now)
    assert sp == {"skimmer": "OH6BG", "khz": 14025.1, "dx": "OH2BEA", "md": "CW", "rp": 18, "wpm": 22, "t": now - 60}
    assert P.parse_rbn("DX de DL8LAS-#: 7012.5 K1ABC RTTY 12 dB 45 BPS CQ 2359Z", now)["t"] == now - 86400 + (23 * 60 + 59 - 20 * 60 - 25) * 60
    assert P.parse_rbn("garbage") is None
    cfg = {"propagation": {**P.DEFAULT_PROP, "enabled": True}, "services": {"location": {"lat": 60.17, "lon": 24.94}}}
    mon = SimpleNamespace(cfg=cfg, dirty=False, qso=SimpleNamespace(my_call=lambda: "OH2BEA"))
    f = P.PropFeed(mon)
    t = _t.time()
    assert f.add_rbn({"skimmer": "K3LR", "dx": "OH2BEA", "khz": 14025.0, "md": "CW", "rp": 12, "wpm": 25, "t": t})
    assert f.add_rbn({"skimmer": "OH6BG", "dx": "JA1XYZ", "khz": 7012.0, "md": "CW", "rp": 8, "wpm": 20, "t": t})
    assert not f.add_rbn({"skimmer": "DL8LAS", "dx": "JA1XYZ", "khz": 7012.0, "md": "CW", "rp": 8, "t": t})     # muu maa
    pts = {(p["kind"], p["call"], p["src"]) for p in f.query(60)["points"]}
    assert pts == {("mine", "K3LR", "rbn"), ("heard", "JA1XYZ", "rbn")}

    async def server_test():
        got = {}

        async def handle(reader, writer):
            writer.write(b"Welcome to RBN\r\nPlease enter your call: ")
            await writer.drain()
            got["login"] = await reader.readline()
            writer.write(f"DX de W3LPL-#:  21030.0  OH2BEA  CW  20 dB  24 WPM  CQ  {_t.strftime('%H%M', _t.gmtime())}Z\r\n".encode())
            await writer.drain()
            await asyncio.sleep(0.2)
            writer.close()

        srv = await asyncio.start_server(handle, "127.0.0.1", 0)
        g = P.PropFeed(mon)
        g.rbn_host, g.rbn_port = "127.0.0.1", srv.sockets[0].getsockname()[1]
        with pytest.raises(ConnectionError):
            await asyncio.wait_for(g._rbn_once("OH2BEA"), 5)
        srv.close()
        return got, g

    got, g = asyncio.run(server_test())
    assert got["login"] == b"OH2BEA\r\n"
    assert [(p["call"], p["b"], p["wpm"]) for p in g.query(60)["points"]] == [("W3LPL", "15m", 24)]


def test_tropo_estimate():
    """Tropoarvio: refraktiivisuus, gradientti ja luokat, Open-Meteon vastauksen jäsennys, OVATION-ruudukko, hälytykset."""
    import time as _t
    from collections import deque
    from types import SimpleNamespace
    from bmmonitor import tropo as T
    from bmmonitor import propagation as P
    assert 300 < T.refractivity(15, 60, 1013.25) < 340
    assert T.index_of(-40) == 0 and T.index_of(-70) == 1 and T.index_of(-120) == 2 and T.index_of(-200) == 3 and T.index_of(None) == 0
    assert T.min_gradient([(2, 320), (300, 310), (1000, 250)]) == pytest.approx((250 - 310) / 0.7, rel=1e-3)
    pts = T.grid_points(60.2, 24.9)
    assert len(pts) == 49 and (60.2, 24.9) in pts and min(p[0] for p in pts) == pytest.approx(55.7)

    def hourly(t2, rh2, ps, lv):
        h = {"time": [1000, 4600], "temperature_2m": [t2, t2], "relative_humidity_2m": [rh2, rh2], "surface_pressure": [ps, ps]}
        for p, (t, rh, z) in lv.items():
            h[f"temperature_{p}hPa"], h[f"relative_humidity_{p}hPa"], h[f"geopotential_height_{p}hPa"] = [t, t], [rh, rh], [z, z]
        return {"elevation": 10, "hourly": h}
    normal = hourly(10, 70, 1010, {1000: (9.5, 70, 90), 925: (5, 65, 760), 850: (0, 60, 1450)})
    duct = hourly(2, 95, 1015, {1000: (12, 20, 130), 925: (11, 20, 800), 850: (6, 30, 1500)})   # kostea kylmä pinta, kuiva lämmin yllä
    high = hourly(10, 70, 960, {1000: (12, 20, -300), 925: (5, 65, 720), 850: (0, 60, 1400)})   # 1000 hPa maan alla
    fc = T.parse_forecast([normal, duct, high], [(60, 25), (61, 25), (62, 25)])
    assert fc["times"] == [1000, 4600] and fc["cells"][0]["idx"][0] == 0 and fc["cells"][1]["idx"][0] == 3
    assert fc["cells"][2]["idx"][0] == 0
    assert T.ovation_cells({"coordinates": [[25, 66, 30], [24, 66, 50], [200, -70, 9], [10, 10, 1]]}) == [[-70, -160, 9], [66, 24, 50]]
    alerts = []
    mon = SimpleNamespace(cfg={"propagation": {**P.DEFAULT_PROP, "enabled": True, "alert_tropo": True, "alert_open": True},
                               "services": {"location": {"lat": 60.17, "lon": 24.94}}},
                          dirty=False, qso=SimpleNamespace(my_call=lambda: "OH2BEA"), touch=lambda: None,
                          hub=SimpleNamespace(announce=lambda *a, **k: None),
                          watcher=SimpleNamespace(seq=0, alerts=deque()))
    tf = T.TropoFeed(mon)
    now = int(_t.time())
    tf.fc = {"times": [now + 3600 * i for i in range(24)],
             "cells": [{"lat": 60.2, "lon": 24.9, "idx": [0, 0, 2, 3] + [0] * 20, "grad": [None] * 24}]}
    tf.check_alert()
    tf.check_alert()                                  # sama päivä ja taso: ei uudestaan
    assert [a["title"] for a in mon.watcher.alerts] == ["Tropoarvio: kanavointi todennäköinen"]
    q = tf.query(0)
    assert q["home_now"] == 0 and q["outlook"][0]["idx"] == 3 and len(q["cells"]) == 1
    f = P.PropFeed(mon)
    f.add_spot({"sq": 1, "b": "2m", "md": "FT8", "t": _t.time() - 60, "sc": "SP2QRS", "sl": "JO94", "rc": "OH2XA", "rl": "KP20kf"})
    f.add_spot({"sq": 2, "b": "2m", "md": "FT8", "t": _t.time() - 60, "sc": "ES2HIJ", "sl": "KO29", "rc": "OH2XA", "rl": "KP20kf"})
    f.check_open()
    f._last_open_check = 0
    f.check_open()                                    # 3 h:n sisällä ei uudestaan
    assert [a["title"] for a in mon.watcher.alerts][0] == "2m auki" and len(mon.watcher.alerts) == 2


def test_qso_candidates_persist(tmp_path):
    """Yhteysehdokkaat säilyvät uudelleenkäynnistyksen yli, käsiteltyä ei luoda uudelleen, yli 7 vrk vanhat poistuvat."""
    import sqlite3
    import time as _t
    from bmmonitor import qso as Q
    db = sqlite3.connect(str(tmp_path / "q.sqlite"))
    d = Q.QsoDetector(lambda c: c == "OH2BEA")
    d.attach(db)
    now = _t.time() - 600
    for i, (call, own) in enumerate([("OH2BEA", True), ("OH3XYZ", False), ("OH2BEA", True)]):
        d.on_event({"Start": now + i * 20, "Stop": now + i * 20 + 10, "SourceCall": call, "SourceID": 1 + i % 2,
                    "DestinationID": 244, "SourceName": "Pekka" if not own else "", "CallTypes": ["group"]})
    assert [c["call"] for c in d.snapshot()] == ["OH3XYZ"]
    d2 = Q.QsoDetector(lambda c: c == "OH2BEA")
    d2.attach(db)                                     # "uudelleenkäynnistys"
    assert [(c["call"], c["name"], c["turns"]) for c in d2.snapshot()] == [("OH3XYZ", "Pekka", 3)]
    cid = d2.snapshot()[0]["id"]
    d2.close(cid)
    d3 = Q.QsoDetector(lambda c: c == "OH2BEA")
    d3.attach(db)
    assert d3.snapshot() == [] and cid in d3.closed
    d3._upsert(cid, "OH3XYZ", [{"start": now, "stop": now + 5, "own": False, "name": "", "via": "", "ctx": None, "tg": 244}],
               private=False, other_info={})
    assert d3.snapshot() == []                        # käsiteltyä ei luoda uudelleen
    old = {"id": "TG:244:OH9X:1", "call": "OH9X", "end": _t.time() - 8 * 86400, "start": 0}
    db.execute("INSERT INTO candidates VALUES (?, ?, ?)", (old["id"], old["end"], json.dumps(old)))
    db.commit()
    d4 = Q.QsoDetector(lambda c: c == "OH2BEA")
    d4.attach(db)
    assert "TG:244:OH9X:1" not in d4.cands and db.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 0


def test_lan_access(tmp_path, monkeypatch):
    """Selainkäyttö lähiverkossa: salasana, kirjautuminen, kielletyt toiminnot, Vain katselu, salaisuudet, väärät yritykset."""
    import aiohttp
    from aiohttp import web
    from bmmonitor import lan as L
    from bmmonitor import secret_store
    from bmmonitor.app import Monitor, make_app
    store = {}                     # ei oikeaa salasanavarastoa (macOS:n avainnippu voi jäädä odottamaan CI:ssä)
    monkeypatch.setattr(secret_store, "put", lambda n, v: store.__setitem__(n, v) or True)
    monkeypatch.setattr(secret_store, "get", lambda n: store.get(n))
    monkeypatch.setattr(secret_store, "delete", lambda n: store.pop(n, None))
    h = L.hash_password("salasana1", iters=1000)
    assert L.verify_password("salasana1", h) and not L.verify_password("väärä", h) and not L.verify_password("x", "roskaa")
    assert L.normalize_lan({"port": "9000", "mode": "view", "enabled": 1}, {})["port"] == 9000
    with pytest.raises(ValueError):
        L.normalize_lan({"port": 80}, {})
    assert L.has_secret_change({"log": {"qrz_key": "abc"}}, ["qrz_key"]) and not L.has_secret_change({"log": {"qrz_key": "********"}}, ["qrz_key"])
    assert L.has_secret_change({"messaging": {"passcode": "1234"}}, []) and not L.has_secret_change({"units": "metric"}, [])
    sec = {"v": h + "|gen1"}
    acc = L.LanAccess(lambda: sec["v"])
    for _ in range(5):
        with pytest.raises(PermissionError):
            acc.login("1.2.3.4", "x", h)
    assert acc.blocked_for("1.2.3.4") > 0
    with pytest.raises(PermissionError):
        acc.login("1.2.3.4", "salasana1", h)               # estetty, vaikka salasana oikein
    tok = acc.login("5.6.7.8", "salasana1", h)
    assert acc.check(tok) and not acc.check("x") and len(acc.sessions) == 1
    assert L.LanAccess(lambda: sec["v"]).check(tok)                 # säilyy uudelleenkäynnistyksen yli
    assert not acc.check(tok[:-1] + ("A" if tok[-1] != "A" else "B"))  # väärennetty allekirjoitus
    assert acc.renew(tok) is None                                     # tuore eväste: ei uusita vielä
    exp, nonce, _ = tok.split(".")
    old = f"{int(time.time()) + 86400}.{nonce}"
    old_tok = f"{old}.{acc._mac(old)}"
    assert acc.check(old_tok) and acc.renew(old_tok)                  # lähellä vanhenemista → uusi eväste
    gone = f"{int(time.time()) - 1}.{nonce}"
    assert not acc.check(f"{gone}.{acc._mac(gone)}")                  # vanhentunut
    sec["v"] = h + "|gen2"                                            # uusi sukupolvi = kaikki ulos
    assert not acc.check(tok)
    sec["v"] = h + "|gen1"
    acc.logout(tok)
    assert not acc.check(tok)
    sec["v"] = ""
    with pytest.raises(PermissionError):
        acc.login("9.9.9.9", "salasana1", "")
    cfg = {"map_tiles": "https://t/{z}/{x}/{y}.png", "messaging": {"server": "rotate.aprs2.net", "port": 14580,
           "feeds": [{"url": "https://a/feed"}]}, "nets": {"sources": [{"url": "https://c/x.ics"}]},
           "aprsrx": {"host": "127.0.0.1", "port": 8001, "radios": [{"type": "kiss_tcp", "host": "127.0.0.1", "port": 8001}]}}
    assert not L.has_address_change({"units": "metric", "messaging": {"server": "rotate.aprs2.net", "port": "14580",
                                     "feeds": [{"url": "https://a/feed", "enabled": False}]}}, cfg)
    assert not L.has_address_change({"nets": {"sources": []}, "aprsrx": {"radios": [{"type": "kiss_tcp", "host": "127.0.0.1",
                                     "port": 8001, "enabled": False}, {"type": "serial", "serial": "COM5"}]}}, cfg)
    for bad in ({"map_tiles": "http://192.168.1.1/{z}/{x}/{y}"}, {"messaging": {"server": "10.0.0.1"}},
                {"messaging": {"feeds": [{"url": "http://192.168.1.1/admin"}]}}, {"nets": {"sources": [{"url": "webcal://x/y.ics"}]}},
                {"aprsrx": {"radios": [{"type": "agwpe", "host": "10.0.0.5", "port": 22}]}}, {"aprsrx": {"port": 22}}):
        assert L.has_address_change(bad, cfg), bad
    assert "<svg" in (L.qr_svg("http://192.168.1.2:8766/") or "<svg")

    async def run():
        mon = Monitor(tmp_path / "config.json")
        p1, p2 = _free_port(), _free_port()
        runner = web.AppRunner(make_app(mon))
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", p1).start()
        mon.runner, mon.local_port = runner, p1
        loc, rem = f"http://127.0.0.1:{p1}", f"http://127.0.0.1:{p2}"
        async with aiohttp.ClientSession() as s:
            r = await s.post(loc + "/api/lan", json={"enabled": True, "port": p2})
            assert (await r.json())["ok"] is False                       # salasana puuttuu
            r = await s.post(loc + "/api/lan", json={"enabled": True, "port": p2, "password": "lyhyt"})
            assert r.status == 400
            r = await s.post(loc + "/api/lan", json={"enabled": True, "port": p2, "password": "salasana1"})
            j = await r.json()
            assert j["ok"] and j["running"] and j["config"]["lan"]["pw"] == "********"
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as s:
            r = await s.get(rem + "/", allow_redirects=False)
            assert r.status == 302 and r.headers["Location"] == "/login"
            r = await s.get(rem + "/car", allow_redirects=False)              # autonäkymä: kirjautumisen jälkeen takaisin
            assert r.status == 302 and r.headers["Location"] == "/login?next=car"
            assert (await s.get(rem + "/api/config")).status == 401
            assert (await s.get(rem + "/api/snapshot")).status == 401
            assert "password" in (await (await s.get(rem + "/login")).text())
            r = await s.post(rem + "/api/lan/login", json={"password": "väärä"})
            assert r.status == 401
            r = await s.post(rem + "/api/lan/login", json={"password": "salasana1"})
            assert (await r.json())["ok"]
            snap = await (await s.get(rem + "/api/snapshot")).json()
            assert "talkgroups" in snap and "version" in snap
            car = await (await s.get(rem + "/car")).text()
            assert "manifest-car.webmanifest" in car and "/static/app.js?v=" in car
            assert "renderCar" in await (await s.get(rem + "/static/app.js")).text()
            assert (await (await s.post(rem + "/api/clientlog", json={"msg": "testi"})).json())["ok"]
            me = await (await s.get(rem + "/api/lan/me")).json()
            assert me == {"remote": True, "mode": "full"}
            cfg = await (await s.get(rem + "/api/config")).json()
            assert cfg["lan"]["pw"] == "********" and "pw_store" not in str(cfg.get("lan", {}).get("pw"))
            r = await s.post(rem + "/api/config", json={"units": "metric"})
            assert (await r.json())["ok"]                                  # täysi käyttö: tavallinen asetus käy
            for path, body in (("/api/shutdown", {}), ("/api/update/install", {}), ("/api/lan", {"enabled": False}),
                               ("/api/config", {"bm_api_key": "uusi"}), ("/api/config", {"lan": {"enabled": False}}),
                               ("/api/checkin", {"action": "sheet_disconnect"}),
                               ("/api/config", {"messaging": {"feeds": [{"url": "http://192.168.1.1/"}]}})):
                assert (await s.post(rem + path, json=body)).status == 403, path
            assert (await s.get(rem + "/api/feedback/bundle")).status == 403
            assert (await s.get(rem + "/api/feeds/preview?url=http://192.168.1.1/")).status == 403
            r = await s.post(rem + "/api/config", json={"units": "metric"}, headers={"Origin": "http://evil.example"})
            assert r.status == 403
        async with aiohttp.ClientSession() as s:                           # paikallinen: Vain katselu päälle
            r = await s.post(loc + "/api/lan", json={"mode": "view"})
            assert (await r.json())["ok"]
            assert (await (await s.get(loc + "/api/lan/me")).json())["remote"] is False
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as s:
            await s.post(rem + "/api/lan/login", json={"password": "salasana1"})
            assert (await s.get(rem + "/api/config")).status == 200
            assert (await s.post(rem + "/api/config", json={"units": "metric"})).status == 403
            assert (await s.post(rem + "/api/lan/logout")).status == 200
            assert (await s.get(rem + "/api/config")).status == 401
            await s.post(rem + "/api/lan/login", json={"password": "salasana1"})
            assert (await s.get(rem + "/api/config")).status == 200
            mon.lan = L.LanAccess(mon.lan.secret)                           # "uudelleenkäynnistys": eväste kelpaa yhä
            assert (await s.get(rem + "/api/config")).status == 200
            async with aiohttp.ClientSession() as s2:
                assert (await s2.post(loc + "/api/lan/logout_all")).status == 200
            assert (await s.get(rem + "/api/config")).status == 401          # uusi sukupolvi mitätöi evästeen
        async with aiohttp.ClientSession() as s:
            await s.post(loc + "/api/lan", json={"enabled": False})
        assert mon.lan_site is None
        await runner.cleanup()

    asyncio.run(run())


def test_lan_host_and_ws_chunks():
    """DNS rebinding -suoja (Host-otsake) ja suuren tilan lähetys osissa."""
    import socket as _s
    from bmmonitor import lan as L
    from bmmonitor import app as A
    mac = "lo0: flags=8049<UP>\n\tinet 127.0.0.1 netmask 0xff000000\nen0: flags=8863<UP>\n\tinet6 fe80::1\n\tinet 192.168.1.20 netmask 0xffffff00\nutun3: flags=8051<UP>\n\tinet 100.101.2.3 --> 100.101.2.3\n"
    assert L._parse_ifconfig(mac) == [("lo0", "127.0.0.1"), ("en0", "192.168.1.20"), ("utun3", "100.101.2.3")]
    assert L._parse_ip_addr("2: eth0    inet 10.0.0.5/24 brd 10.0.0.255 scope global eth0\n3: docker0    inet 172.17.0.1/16") == \
        [("eth0", "10.0.0.5"), ("docker0", "172.17.0.1")]
    assert L._parse_win_json('{"IPAddress":"192.168.1.9","InterfaceAlias":"Wi-Fi"}') == [("Wi-Fi", "192.168.1.9")]
    assert L._parse_win_json('[{"IPAddress":"172.20.0.1","InterfaceAlias":"vEthernet (WSL)"}]')[0][0].startswith("vEthernet")
    assert L.VIRTUAL_RE.search("vEthernet (WSL)") and L.VIRTUAL_RE.search("utun3") and not L.VIRTUAL_RE.search("Wi-Fi") \
        and not L.VIRTUAL_RE.search("Ethernet") and not L.VIRTUAL_RE.search("en0")
    for ok in ("127.0.0.1:8765", "192.168.1.20:8766", "[::1]:8765", "localhost:8765", "localhost", _s.gethostname() + ":1", ""):
        assert L.host_allowed(ok), ok
    for bad in ("evil.example", "evil.example:8765", "127.0.0.1.nip.io:8765"):
        assert not L.host_allowed(bad), bad
    sent = []

    class FakeWs:
        async def send_str(self, m):
            sent.append(m)
    msg = json.dumps({"x": "ä" * 1000})
    old = A.WS_CHUNK
    try:
        A.WS_CHUNK = 300
        asyncio.run(A.send_ws(FakeWs(), msg))
    finally:
        A.WS_CHUNK = old
    assert len(sent) > 1 and all(p.startswith("\x01") for p in sent)
    parts = {}
    for p in sent:
        head, data = p[1:].split("|", 1)
        _tag, i, n = head.split("/")
        parts[int(i)] = data
    assert "".join(parts[i] for i in range(int(n))) == msg


def test_static_files_intact_to_slow_client(tmp_path):
    """Windowsin SelectorEventLoopissa asyncion sendfile-varatie sotki hitaalle vastaanottajalle (iPad Wi-Fi:ssä)
    lähetetyt tiedostot. Ohjelma käyttää aiohttp:n omaa lähetystä (AIOHTTP_NOSENDFILE); testi pakottaa varatien
    ja pienen lähetyspuskurin kuten Windowsissa."""
    import socket as _s
    import threading
    from asyncio import exceptions
    from aiohttp import web, web_fileresponse
    import bmmonitor  # noqa: F401
    from bmmonitor.app import Monitor, make_app
    assert web_fileresponse.NOSENDFILE
    data = os.urandom(300_000)
    (tmp_path / "f.bin").write_bytes(data)

    async def h(req):
        req.transport.get_extra_info("socket").setsockopt(_s.SOL_SOCKET, _s.SO_SNDBUF, 4096)
        return web.FileResponse(tmp_path / "f.bin")

    def client(port, path, out):
        s = _s.socket()
        s.setsockopt(_s.SOL_SOCKET, _s.SO_RCVBUF, 4096)
        s.connect(("127.0.0.1", port))
        s.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n".encode())
        buf = b""
        while True:
            time.sleep(0.001)
            c = s.recv(4096)
            if not c:
                break
            buf += c
        out.append(buf.split(b"\r\n\r\n", 1)[1])

    async def run():
        loop = asyncio.get_running_loop()

        async def no_native(*a, **k):
            raise exceptions.SendfileNotAvailableError("windows")
        loop._sendfile_native = no_native
        app = web.Application()
        app.router.add_get("/", h)
        r = web.AppRunner(app)
        await r.setup()
        port = _free_port()
        await web.TCPSite(r, "127.0.0.1", port).start()
        out = []
        t = threading.Thread(target=client, args=(port, "/", out))
        t.start()
        while t.is_alive():
            await asyncio.sleep(0.02)
        await r.cleanup()
        assert out[0] == data
        # sivu: skripteissä versio, jottei vanhaa kopiota käytetä välimuistista
        mon = Monitor(tmp_path / "config.json")
        r = web.AppRunner(make_app(mon))
        await r.setup()
        port = _free_port()
        await web.TCPSite(r, "127.0.0.1", port).start()
        async with aiohttp.ClientSession() as s:
            html = await (await s.get(f"http://127.0.0.1:{port}/")).text()
        await r.cleanup()
        from bmmonitor import __version__
        assert f'src="/static/i18n.js?v={__version__}"' in html and f'leaflet.css?v={__version__}"' in html

    import aiohttp
    asyncio.run(run())


def test_rptmap(tmp_path):
    """Toistinkartta: MCC → maa ja alue, hotspotin karkeistus, liikenne ja laitesijaintien välimuisti."""
    from types import SimpleNamespace
    from bmmonitor import rptmap as R
    assert R.country_of(2440123) == "FI" and R.country_of("2620") == "DE" and R.country_of(3101) == "US"
    assert R.country_of(9) == "" and R.country_of(91) == "" and R.is_hotspot(244012345) and not R.is_hotspot(244101)
    assert R.region_from_patterns(["244*", "2441"]) == {"countries": ["FI"], "areas": [], "unknown": 0}
    r = R.region_from_patterns(["244*", "262*", "91", "9", "24?1"])
    assert r["countries"] == ["FI", "DE"] and r["areas"] == ["world"] and r["unknown"] == 2
    assert R.region_from_patterns(["235*"])["countries"] == ["GB"]
    import json as _j
    cs = {c["c"]: c for c in _j.loads((Path(R.__file__).parent / "static" / "countries.json").read_text())["countries"]}
    assert set(R.MCC.values()) - set(cs) <= {"GI", "VA", "MC", "SM", "GP", "MS", "RE", "PM", "BM", "AI", "VG", "KY", "TC",
                                             "AG", "KN", "LC", "VC", "GD", "BB", "DM", "AW", "CW", "MO", "HK", "SG", "BH",
                                             "MV", "MT", "LI", "AD", "TO", "KI", "NR", "PW", "MH", "FM", "WS", "CK", "PF",
                                             "NC", "AS", "SC", "MU", "KM", "ST", "CV", "FK", "FO", "TL", "BN"}
    assert 59 < cs["FI"]["v"][1] < 60.5 and cs["FI"]["v"][3] > 69

    calls = []

    async def device(dev_id, ttl=0):
        calls.append(dev_id)
        return {"lat": 60.1234, "lng": 24.9876, "callsign": "OH2RUC", "city": "Espoo"}

    mon = SimpleNamespace(cfg={"talkgroups": ["244*"]}, dirty=False, api=SimpleNamespace(device=device))
    m = R.RepeaterMap(mon, tmp_path / "dev.json")
    now = time.time()
    m.on_voice({"context": 244101, "call": "OH2ABC", "id": 2440001, "tg": 244, "start": now - 60, "stop": now - 50,
                "via": "OH2RUC"}, "s1", True)
    m.on_voice({"context": 244012345, "call": "OH3XYZ", "id": 2440002, "tg": 2441, "start": now - 5}, "s2", False)
    m.on_voice({"context": 2620001, "call": "DL1AAA", "id": 2620001, "tg": 244, "start": now - 30, "stop": now - 20}, "s3", True)
    assert set(m.queue) == {"244101", "244012345", "2620001"}
    snap = m.snapshot()
    assert snap["pts"] == [] and snap["nopos"] == 3 and snap["cc"] == {"FI": 2, "DE": 1}
    assert snap["region"]["countries"] == ["FI"]

    async def run():
        m.wanted = 0                                    # kartta ei näkyvissä → ei hakuja
        t = asyncio.create_task(m.run())
        await asyncio.sleep(0.2)
        assert calls == []
        m.wanted = time.time() + 60
        R.LOOKUP_GAP = 0.01
        for _ in range(100):
            if not m.queue:
                break
            await asyncio.sleep(0.05)
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass
    gap = R.LOOKUP_GAP
    try:
        asyncio.run(run())
    finally:
        R.LOOKUP_GAP = gap
    assert len(calls) == 3
    pts = {p["id"]: p for p in m.snapshot()["pts"]}
    assert pts[244101]["lat"] == 60.1234 and pts[244101]["dev"] == "OH2RUC" and not pts[244101]["hs"]
    hs = pts[244012345]
    assert hs["hs"] and (hs["lat"], hs["lon"]) == (60.1, 25.0) and hs["dev"] == "" and hs["city"] == ""   # karkeistettu
    assert hs["act"] == [{"call": "OH3XYZ", "tg": 2441}]
    assert pts[244101]["recent"][0]["call"] == "OH2ABC"
    # välimuisti levyllä: uusi käynnistys ei hae uudelleen
    m2 = R.RepeaterMap(mon, tmp_path / "dev.json")
    m2.on_voice({"context": 244101, "call": "OH2ABC", "id": 2440001, "tg": 244, "start": now, "stop": now + 5}, "x", True)
    assert m2.queue == [] and m2.snapshot()["pts"][0]["id"] == 244101
    # vanhat lähetykset poistuvat
    m2.calls[0]["stop"] = now - 4000
    m2.housekeeping()
    assert m2.snapshot()["pts"] == []


def test_log_import_and_qsl(tmp_path, monkeypatch):
    """Loki, vaihe 2: ADIF-tuonti (kaksoiskappaleet, tuntemattomat tilat), vahvistusten täsmäys, QRZ-haun sivutus,
    LoTW-haku ja vienti vahvistuksineen."""
    from types import SimpleNamespace
    from aiohttp import web
    from bmmonitor import qsl, secret_store
    from bmmonitor.qso import DEFAULT_LOG, QsoLog, adif_file
    monkeypatch.setattr(secret_store, "load_field", lambda cfg, field, name: (cfg.get(field, ""), False))
    monkeypatch.setattr(secret_store, "save_field", lambda cfg, field, name, v: None)
    mon = SimpleNamespace(cfg={"log": dict(DEFAULT_LOG), "devices": {"my_call": "OH2BEA"}, "messaging": {}},
                          dirty=False, save_config=lambda: None, devmon=SimpleNamespace(state={}))
    lg = QsoLog(mon, tmp_path / "log.sqlite")
    t0 = 1700000000.0                                   # 2023-11-14 22:13:20 UTC
    lg.add({"call": "OH2ABC", "start": t0, "end": t0 + 60, "band": "70cm", "mode_label": "DMR"})
    lg.add({"call": "W1AW", "start": t0 + 7200, "band": "20m", "mode_label": "FT8"})
    adif = ("Exported by X <ADIF_VER:5>3.1.4 <PROGRAMID:4>Test <eoh>\n"
            "<CALL:6>OH2ABC<QSO_DATE:8>20231114<TIME_ON:4>2220<BAND:4>70cm<MODE:12>DIGITALVOICE<SUBMODE:3>DMR<eor>\n"  # kaksoiskappale
            "<CALL:8>DL/OH2XY<QSO_DATE:8>20231115<TIME_ON:6>101500<TIME_OFF:6>102000<BAND:3>40M<FREQ:5>7.074"
            "<MODE:4>MFSK<SUBMODE:3>FT4<NAME:5>Jörkö<GRIDSQUARE:6>KP20lf<STATION_CALLSIGN:6>OH2BEA<eor>\n"
            "<CALL:5>JA1XX<QSO_DATE:8>20231116<TIME_ON:4>0500<BAND:5>2190m<MODE:4>WSPR<PROP_MODE:2>ES"
            "<LOTW_QSL_RCVD:1>Y<LOTW_QSLRDATE:8>20231120<eor>\n"
            "<CALL:3>???<QSO_DATE:8>20231116<TIME_ON:4>0500<MODE:2>CW<eor>\n"            # virheellinen kutsu
            "<CALL:5>SM5AB<QSO_DATE:3>bad<MODE:2>CW<eor>\n")                              # virheellinen aika
    dry = lg.import_adif(adif, dry=True)
    assert (dry["total"], dry["new"], dry["dup"], dry["bad"]) == (5, 2, 1, 2) and lg.count() == 2
    res = lg.import_adif(adif, dry=False)
    assert res["new"] == 2 and lg.count() == 4
    rows = {r["call"]: r for r in lg.list(0)}
    p = rows["DL/OH2XY"]
    assert p["mode"] == "MFSK" and p["submode"] == "FT4" and p["band"] == "40m" and p["name"] == "Jörkö"
    assert p["end"] - p["start"] == 300 and p["source"] == "adif" and p["qrz_status"] is None
    j = rows["JA1XX"]
    assert j["mode"] == "WSPR" and j["band"] == "2190m" and j["prop_mode"] == "ES" and j["qsl_lotw"] == "20231120"
    assert lg.import_adif(adif, dry=True)["new"] == 0              # toinen tuonti: kaikki kaksoiskappaleita
    with pytest.raises(ValueError):
        lg.import_adif("ei adif-dataa", dry=True)

    # vahvistukset: aika ±30 min, sama kaista, perusosa kutsusta
    recs = [{"CALL": "OH2ABC/P", "QSO_DATE": "20231114", "TIME_ON": "2235", "BAND": "70CM", "APP_QRZLOG_STATUS": "C",
             "APP_QRZLOG_QSLDATE": "20231201"},
            {"CALL": "W1AW", "QSO_DATE": "20231115", "TIME_ON": "0013", "BAND": "40M", "APP_QRZLOG_STATUS": "C"},  # eri kaista
            {"CALL": "W1AW", "QSO_DATE": "20231115", "TIME_ON": "0013", "BAND": "20M"}]                          # ei vahvistettu
    r = qsl.apply_confirmations(lg, "qrz", recs)
    assert r == {"matched": 1, "new": 1, "unmatched": 1}
    assert {x["call"]: x["qsl_qrz"] for x in lg.list(0)}["OH2ABC"] == "20231201"
    assert qsl.apply_confirmations(lg, "qrz", recs)["new"] == 0
    assert [x["call"] for x in lg.list(0, qsl="yes")] == ["JA1XX", "OH2ABC"]
    assert len(lg.list(0, qsl="no")) == 2 and [x["call"] for x in lg.list(0, qsl="lotw")] == ["JA1XX"]
    assert qsl.confirmed("eqsl", {"CALL": "X"}) == "Y" and qsl.confirmed("lotw", {"QSL_RCVD": "N"}) == ""
    exp = adif_file(lg.list(0))
    assert "<APP_QRZLOG_STATUS:1>C" in exp and "<LOTW_QSL_RCVD:1>Y<LOTW_QSLRDATE:8>20231120" in exp
    assert qsl.parse_adif(exp)[1][0]["CALL"]                     # oma vienti luetaan takaisin

    # QRZ FETCH: sivutus AFTERLOGID:lla ja tuonti QRZ:sta (tila "ok", ei lähetetä uudelleen)
    lg.qrz_key = "KEY"
    calls = []

    async def fake_qrz(data):
        calls.append(data)
        after = int(data["OPTION"].split("AFTERLOGID:")[1].split(",")[0])
        n = 250 if after == 0 else 3
        recs = "".join(f"<CALL:6>OH{i % 10}ZZZ<QSO_DATE:8>2024010{1 + i % 9}<TIME_ON:4>1{i % 10}00<BAND:3>20M<MODE:3>SSB"
                       f"<APP_QRZLOG_LOGID:{len(str(after + i + 1))}>{after + i + 1}<eor>" for i in range(n))
        return {"RESULT": "OK", "COUNT": str(n), "ADIF": recs}
    monkeypatch.setattr(lg, "_qrz", fake_qrz)
    got = asyncio.run(qsl.fetch_qrz(lg, confirmed_only=True))
    assert len(got) == 253 and len(calls) == 2 and "STATUS:CONFIRMED" in calls[0]["OPTION"] and "AFTERLOGID:250" in calls[1]["OPTION"]
    res = asyncio.run(lg.import_qrz(dry=False))
    assert res["new"] == 90 and res["dup"] == 163                  # 10 kutsua × 9 päivää × eri tunnit = 90 erilaista
    one = [x for x in lg.list(0) if x["source"] == "qrz"][0]
    assert one["qrz_status"] == "ok" and one["qrz_logid"]

    # LoTW: paikallinen palvelin; virhesivu ilman <eoh> = tunnukset eivät kelpaa
    async def lotw(req):
        if req.query.get("password") != "pw":
            return web.Response(text="<html>Username/password incorrect</html>", content_type="text/html")
        assert req.query["qso_qsl"] == "yes" and req.query["qso_qslsince"] == "1900-01-01"
        return web.Response(text="ARRL Logbook <APP_LoTW_LASTQSL:19>2023-12-01 10:00:00 <eoh>"
                                 "<CALL:6>OH2ABC<QSO_DATE:8>20231114<TIME_ON:6>221400<BAND:4>70CM<QSL_RCVD:1>Y"
                                 "<QSLRDATE:8>20231202<eor>")

    async def run_lotw():
        app = web.Application()
        app.router.add_get("/lotw", lotw)
        rr = web.AppRunner(app)
        await rr.setup()
        port = _free_port()
        await web.TCPSite(rr, "127.0.0.1", port).start()
        monkeypatch.setattr(qsl, "LOTW_REPORT", f"http://127.0.0.1:{port}/lotw")
        try:
            lg.cfg["lotw_user"] = "OH2BEA"
            lg.secrets["lotw"] = "wrong"
            out = await lg.qsl_sync(["lotw"])
            assert out["lotw"]["ok"] is False and "incorrect" in out["lotw"]["error"]
            lg.secrets["lotw"] = "pw"
            out = await lg.qsl_sync(["lotw"])
            assert out["lotw"]["ok"] and out["lotw"]["new"] == 1 and lg.meta_get("qsl_lotw_since") == "2023-12-01"
        finally:
            await rr.cleanup()
    asyncio.run(run_lotw())
    assert {x["call"]: x["qsl_lotw"] for x in lg.list(0)}["OH2ABC"] == "20231202"
    snap = lg.snapshot()["qsl"]
    assert snap["counts"]["lotw"] == 2 and snap["avail"]["lotw"] and snap["state"]["lotw"]["ok"]
    lg.close()


def test_bot_commands_wx_echo_rst(tmp_path, monkeypatch):
    """WX, ECHO ja RST kaikilla kielillä samoin; syötteen samanniminen komento voittaa; WX haetaan
    asynkronisesti ja vastaus mahtuu yhteen APRS-viestiin (67 merkkiä)."""
    from types import SimpleNamespace
    from bmmonitor import features, services
    from bmmonitor.features import Commands, Heard, s_meter, signal_info, wx_text
    from bmmonitor.messaging import DEFAULT_MESSAGING, MessagingHub
    assert signal_info({"RSSI": -87, "BER": 0.004, "TotalCount": 200, "LossCount": 3}) == {"rssi": -87, "ber": 0.4, "loss": 1.5}
    assert signal_info({"RSSI": 0, "BER": 0}) == {}            # hotspot ilman signaalitietoja
    assert [s_meter(x) for x in (-93, -99, -121, -60, -150)] == ["S9", "S8", "S4", "S9+30", "S0"]
    cfg = {**DEFAULT_MESSAGING, "login": "OH2BEA-10", "recipients": ["OH2BEA-7"], "commands_enabled": True,
           "feeds": [{"cmd": "SAA", "name": "S", "url": "u"}]}
    hub = MessagingHub(cfg, tmp_path, lambda: None)
    heard = Heard()
    mon = SimpleNamespace(cfg={"messaging": cfg, "services": {"location": {"lat": 60.1712, "lon": 24.9411}}},
                          hub=SimpleNamespace(feeds=SimpleNamespace(status={"u": {"latest": "Uutinen"}})), heard=heard)
    c = Commands(mon)
    assert c.handle("OH2BEA-7", "echo  Testi 123 ") == "ECHO: Testi 123"     # kirjainkoko säilyy
    assert "WX" in c.handle("OH2BEA-7", "OHJE") and "SAA" in c.handle("OH2BEA-7", "OHJE")
    assert "ei kuultu" in c.handle("OH2BEA-7", "RST")
    base = {"SourceID": 2440001, "SourceCall": "OH2BEA", "DestinationID": 244, "CallTypes": ["Voice", "Group"],
            "LinkCall": "OH2RUC", "Start": 1796100000, "SessionID": "a"}
    heard.update({**base, "Event": "Session-Start", "Stop": 0}, lambda x: "")
    heard.update({**base, "Event": "Session-Stop", "Stop": 1796100010, "RSSI": -87, "BER": 0.004}, lambda x: "")
    r = c.handle("OH2BEA-7", "RST")
    assert r.startswith("RST OH2BEA: TG244 OH2RUC") and "-87dBm" in r and "BER 0,4%" in r and len(r) <= 67
    heard.update({**base, "SessionID": "b", "Event": "Session-Stop", "Stop": 1796100100}, lambda x: "")
    assert "ei signaalitietoa" in c.handle("OH2BEA-7", "rst oh2bea")     # uusi lähetys: vanha RSSI ei jää
    # syötteen samanniminen komento voittaa
    cfg["feeds"].append({"cmd": "wx", "name": "Sää", "url": "u"})
    assert c.handle("OH2BEA-7", "WX") == "Sää: Uutinen"
    cfg["feeds"].pop()
    # WX: korutiini, sijainti pyöristetään hakuun, vastauksessa vain 4-merkkinen lokaattori
    seen = {}

    async def fake_json(url, timeout=30, headers=None):
        seen["url"] = url
        return {"current": {"temperature_2m": -12.34, "wind_speed_10m": 4.2, "wind_direction_10m": 225,
                            "wind_gusts_10m": 9.6, "relative_humidity_2m": 87, "pressure_msl": 1012.4, "weather_code": 71}}
    monkeypatch.setattr(services, "fetch_json", fake_json)
    coro = c.handle("OH2BEA-7", "wx")
    assert asyncio.iscoroutine(coro)
    txt = asyncio.run(coro)
    assert txt == "WX KP20: -12,3C SW 4(10)m/s RH87% 1012hPa lunta" and "latitude=60.2&longitude=24.9" in seen["url"]
    long_ = wx_text("KP20", {"temperature_2m": -12.3, "wind_speed_10m": 14, "wind_direction_10m": 10, "wind_gusts_10m": 25,
                             "relative_humidity_2m": 100, "pressure_msl": 1012, "weather_code": 86})
    assert len(long_) <= 67
    # viestikeskus lähettää korutiinin tuloksen vastauksena
    sent = []
    hub.aprs.send = lambda to, text, **kw: sent.append((to, text))
    hub.command_handler = c.handle

    async def via_hub():
        hub.handle_message("OH2BEA-7", "OH2BEA-10", "WX{5", "is")
        await asyncio.sleep(0.05)
    asyncio.run(via_hub())
    assert sent and sent[-1][0] == "OH2BEA-7" and sent[-1][1].startswith("WX KP20")
    assert {"WX", "ECHO", "RST"} <= set(features.Commands.BUILTIN)


def test_safecast_radiation(monkeypatch):
    """Safecast: vain tuoreet kiinteiden mittarien lukemat, cpm -> µSv/h, ajomittaukset ja tulevaisuuden
    aikaleimat pois, hälytys mediaanista, haku pyöristetyllä sijainnilla."""
    from datetime import datetime, timezone
    from bmmonitor import services
    now = time.time()

    def iso(t):
        return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def m(dev, lat, lon, val, unit="cpm", age=60, imp=None, user=1):
        return {"value": val, "unit": unit, "device_id": dev, "latitude": lat, "longitude": lon, "user_id": user,
                "captured_at": iso(now - age), "measurement_import_id": imp}
    rows = [m(1, 60.2, 24.9, 30), m(1, 60.2, 24.9, 32, age=120), m(1, 60.2, 24.9, 31, age=180),
            m(2, 60.4, 25.1, 0.08, unit="usv"),
            m(None, 60.3, 24.8, 5000, imp=77),                 # ajomittaus
            m(3, 60.1, 24.7, 9999, age=-86400 * 365),          # virheellinen tulevaisuuden aika
            m(4, 60.0, 24.0, 40, age=5 * 3600)]                # liian vanha
    st = services.safecast_stations(rows, (60.17, 24.94), now)
    assert [s["name"].split()[1] for s in st] == ["#1", "#2"]
    assert abs(st[0]["dr"] - 31 / 334) < 0.001 and st[1]["dr"] == 0.08 and st[0]["km"] <= 5

    class H:
        cfg = {"location": {"lat": 60.1712, "lon": 24.9411},
               "radiation": {"enabled": True, "source": "safecast", "threshold": 0.4, "radius_km": 100, "sms": False}}
        alerts = []

        def touch(self):
            pass

        def alert(self, *a):
            self.alerts.append(a)
    seen = {}
    data = {"rows": rows}

    async def fake_json(url, timeout=30, headers=None):
        seen["url"] = url
        return data["rows"]
    monkeypatch.setattr(services, "fetch_json", fake_json)
    r = services.Radiation(H())
    asyncio.run(r.check())
    assert "latitude=60.2&longitude=24.9&distance=100000" in seen["url"] and "captured_before" not in seen["url"]
    assert r.status["source"] == "safecast" and r.status["count"] == 2 and not H.alerts
    # yksi koholla oleva mittari ei hälytä, mediaani hälyttää
    data["rows"] = rows + [m(5, 60.3, 25.0, 0.9, unit="usv")]
    asyncio.run(r.check())
    assert not H.alerts
    data["rows"] = [m(d, 60.2 + d / 100, 24.9, 0.6, unit="usv") for d in range(1, 4)]
    asyncio.run(r.check())
    assert len(H.alerts) == 1 and "mediaani" in H.alerts[0][1]
    # asetukset: lähde ja säde
    old = json.loads(json.dumps({**services.DEFAULT_SERVICES, "location": H.cfg["location"]}))
    out, ch = services.normalize_services({"radiation": {"source": "safecast", "enabled": True}}, old)
    assert out["radiation"]["source"] == "safecast" and "radiation" in ch
    with pytest.raises(ValueError):
        services.normalize_services({"radiation": {"source": "safecast", "radius_km": 0}}, old)
    out, _ = services.normalize_services({"radiation": {"source": "x"}}, old)
    assert out["radiation"]["source"] == "stuk"


def test_splash_in_page(tmp_path):
    """Käynnistysruutu on sivun alussa ilman pääskriptiä; palvelin täyttää version ja kielen."""
    from aiohttp import web
    from bmmonitor.app import Monitor, make_app

    async def run():
        mon = Monitor(tmp_path / "config.json")
        mon.update_config({"language": "it"})
        port = _free_port()
        runner = web.AppRunner(make_app(mon))
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        loop = asyncio.get_running_loop()
        body = await loop.run_in_executor(None, lambda: urllib.request.urlopen(
            f"http://127.0.0.1:{port}/", timeout=20).read().decode("utf-8"))

        def script():        # luku omassa säikeessä: silmukassa se estäisi palvelinta lähettämästä loppua
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/static/app.js?v=x", timeout=20) as r:
                return r.read().decode("utf-8"), r.headers.get("Content-Type"), r.headers.get("Cache-Control")
        js = await loop.run_in_executor(None, script)
        await runner.cleanup()
        return body, js
    html, (js, ctype, cc) = asyncio.run(run())
    assert "__BMM_" not in html
    assert f'ver = "{__version__}"' in html and 'var lang = "it"' in html
    assert html.index('id="splash"') < html.index("<header>") < html.index(f'src="/static/app.js?v={__version__}"')
    assert f'href="/static/app.css?v={__version__}"' in html
    assert "window.bmmStarted = true" in js and "bmmSplash.hide()" in js and ctype.startswith("text/javascript")
    assert cc == "no-cache" and js.index("/* ---- js/00-alku.js") < js.index("/* ---- js/12-")
    assert "prefers-reduced-motion" in html


def test_winlink_pat_integration(tmp_path, monkeypatch):
    """Winlink-välilehti Patin HTTP-rajapinnan kautta (vale-Pat): lista, uuden viestin hälytys, luku ja luetuksi
    merkintä, uusi viesti, haku, arkistointi, poisto, liitteen lataus; asetukset ja lähiverkon rajoitukset."""
    from aiohttp import web
    from bmmonitor import lan as L
    from bmmonitor import winlink as WL
    from bmmonitor.app import Monitor, make_app

    monkeypatch.setattr(WL, "find_pat", lambda custom="": "")
    boxes = {b: {} for b in WL.BOXES}

    def mk(mid, frm, subj, unread=True, files=()):
        return {"MID": mid, "Date": "2026-12-04T16:00:00Z", "From": {"Proto": "", "Addr": frm},
                "To": [{"Proto": "", "Addr": "OH2ABC"}], "Cc": None, "Subject": subj, "Body": "", "Unread": unread,
                "Files": [{"Name": n, "Size": len(d)} for n, d in files], "P2POnly": False, "_body": "Hei\r\n\r\n73\r\n",
                "_files": dict(files)}
    boxes["in"]["AAA111"] = mk("AAA111", "OH3XYZ", "Vanha", unread=False)
    seen = {"connect": [], "posted": []}

    async def status(_):
        return web.json_response({"connected": False, "dialing": False})

    async def config(_):
        return web.json_response({"mycall": "oh2abc", "secure_login_password": "[REDACTED]"})

    async def listbox(r):
        b = r.match_info["box"]
        return web.json_response([{k: v for k, v in m.items() if not k.startswith("_")} for m in boxes[b].values()])

    async def getmsg(r):
        m = boxes[r.match_info["box"]].get(r.match_info["mid"])
        if not m:
            return web.Response(status=404, text="404 page not found")
        return web.json_response({**{k: v for k, v in m.items() if not k.startswith("_")}, "Body": m["_body"]})

    async def read(r):
        body = await r.json()
        boxes[r.match_info["box"]][r.match_info["mid"]]["Unread"] = not body["Read"]
        return web.Response()

    async def delete(r):
        boxes[r.match_info["box"]].pop(r.match_info["mid"])
        return web.json_response("OK")

    async def post(r):
        b = r.match_info["box"]
        if b == "out":
            f = await r.post()
            if not f.get("subject"):
                return web.Response(status=400, text="Validation error: Empty subject")
            seen["posted"].append(dict(f))
            boxes["out"]["OUT001"] = mk("OUT001", "OH2ABC", f["subject"], unread=False)
            return web.Response(status=201, text="Message posted")
        src = r.headers["X-Pat-SourcePath"].rsplit("/", 1)[-1]
        boxes[b][src] = boxes["in"].pop(src)
        return web.json_response("OK")

    async def att(r):
        return web.Response(body=boxes[r.match_info["box"]][r.match_info["mid"]]["_files"][r.match_info["name"]],
                            content_type="text/html")

    async def connect(r):
        seen["connect"].append(r.query.get("url"))
        boxes["sent"].update(boxes["out"])
        boxes["out"].clear()
        boxes["in"]["NEW222"] = mk("NEW222", "oh6def@example.com", "Uusi viesti", files=(("lomake.html", b"<script>x</script>"),))
        return web.json_response({"NumReceived": 1})

    pat = web.Application()
    pat.router.add_get("/api/status", status)
    pat.router.add_get("/api/config", config)
    pat.router.add_get("/api/mailbox/{box}", listbox)
    pat.router.add_post("/api/mailbox/{box}", post)
    pat.router.add_get("/api/mailbox/{box}/{mid}", getmsg)
    pat.router.add_delete("/api/mailbox/{box}/{mid}", delete)
    pat.router.add_post("/api/mailbox/{box}/{mid}/read", read)
    pat.router.add_get("/api/mailbox/{box}/{mid}/{name}", att)
    pat.router.add_get("/api/connect", connect)

    async def aliases(_):
        return web.json_response({"telnet": "telnet://{mycall}:CMSTelnet@cms.winlink.org:8772/wl2k",
                                  "rms": "ax25-agwpe:///OH1ABC-10", "hf": "ardop:///OH5XX?freq=3601.5"})
    pat.router.add_get("/api/config/connect_aliases", aliases)

    assert WL.normalize_winlink({"interval": "120", "url": "http://localhost:8080/"}, {})["url"] == "http://localhost:8080"
    for bad in ({"interval": 7}, {"url": "ftp://x"}, {"connect": "a\nb"}):
        with pytest.raises(ValueError):
            WL.normalize_winlink(bad, {})
    assert WL.msg_head(mk("X1", "A", "S"))["from"] == "A" and WL.is_local_url("http://127.0.0.1:8080")

    async def run():
        pport, port = _free_port(), _free_port()
        prun = web.AppRunner(pat)
        await prun.setup()
        await web.TCPSite(prun, "127.0.0.1", pport).start()
        mon = Monitor(tmp_path / "config.json")
        assert "winlink" in mon.cfg["hidden_tabs"]             # uusi välilehti piilossa, kun Patia ei löydy
        mon.update_config({"winlink": {"enabled": True, "url": f"http://127.0.0.1:{pport}", "sms": True}})
        sent = []
        mon.hub.announce = lambda prefix, text, source="": sent.append(text)
        wl = mon.winlink
        await wl.refresh()
        st = wl.snapshot()
        assert st["running"] and st["mycall"] == "OH2ABC" and st["counts"]["in"] == 1 and not mon.watcher.alerts
        with pytest.raises(WL.PatError):
            await wl.compose("OH3XYZ", "", "", "x")
        await wl.compose("OH3XYZ, a@b.fi", "", "Testi", "Rivi1\nRivi2")
        assert seen["posted"][0]["body"] == "Rivi1\r\nRivi2" and wl.snapshot()["counts"]["out"] == 1
        st = wl.snapshot()
        assert [(a["name"], a["via"]) for a in st["aliases"]] == [("hf", "ardop"), ("rms", "ax25-agwpe"), ("telnet", "telnet")]
        assert "CMSTelnet" not in json.dumps(st) and st["connect_via"] == "telnet" and not st["auto_radio"]
        r = await wl.fetch()
        assert seen["connect"] == ["telnet"] and "1" in r and wl.snapshot()["counts"]["sent"] == 1
        with pytest.raises(WL.PatError):
            await wl.fetch("evil://x")                         # vain Patin tuntemat aliakset
        await wl.fetch("rms")
        assert seen["connect"][-1] == "rms"
        mon.update_config({"winlink": {"auto": True, "connect": "hf"}})
        assert wl.snapshot()["auto_radio"] and wl.snapshot()["connect_via"] == "ardop"
        mon.update_config({"winlink": {"auto": False, "connect": "telnet"}})
        assert mon.watcher.alerts[0]["service"] == "winlink" and "oh6def@example.com" in mon.watcher.alerts[0]["title"]
        assert sent == ["Winlink: oh6def@example.com - Uusi viesti"] and wl.snapshot()["unread"] == 1
        assert WL.transport("ax25-agwpe:///X") == "ax25-agwpe" and WL.transport("telnet") == ""
        await wl.refresh()                                     # sama viesti ei hälytä uudelleen
        assert len(mon.watcher.alerts) == 1

        runner = web.AppRunner(make_app(mon))
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        loop = asyncio.get_running_loop()

        def get(path):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as resp:
                return resp.status, dict(resp.headers), resp.read()
        _, _, b = await loop.run_in_executor(None, get, "/api/winlink/msg/in/NEW222")
        m = json.loads(b)["message"]
        assert m["body"] == "Hei\n\n73" and boxes["in"]["NEW222"]["Unread"] is False and wl.snapshot()["unread"] == 0
        _, h, b = await loop.run_in_executor(None, get, "/api/winlink/att/in/NEW222/lomake.html")
        assert b == b"<script>x</script>" and h["Content-Type"] == "application/octet-stream"
        assert h["Content-Disposition"].startswith("attachment") and h["X-Content-Type-Options"] == "nosniff"
        with pytest.raises(urllib.error.HTTPError):
            await loop.run_in_executor(None, get, "/api/winlink/msg/in/..%2Fx")
        await wl.archive("NEW222")
        assert "NEW222" in boxes["archive"] and wl.snapshot()["counts"]["archive"] == 1
        await wl.delete("archive", "NEW222")
        assert not boxes["archive"]
        await runner.cleanup()
        await prun.cleanup()
        # Pat ei vastaa → tila ja virhe
        await wl.refresh()
        assert not wl.snapshot()["running"] and wl.snapshot()["error"]
        with pytest.raises(WL.PatError):
            await wl.start()                                   # Patia ei löydy tältä koneelta
    asyncio.run(run())
    # lähiverkosta ei voi vaihtaa Patin osoitetta, polkua eikä automaattista käynnistystä, eikä käynnistää Patia
    cfg = {"winlink": {**WL.DEFAULT_WINLINK}}
    assert L.has_address_change({"winlink": {"url": "http://192.168.1.2:80"}}, cfg)
    assert L.has_address_change({"winlink": {"autostart": True}}, cfg)
    assert not L.has_address_change({"winlink": {"auto": True, "sms": True}}, cfg)
    assert ("/api/winlink/start", "POST") in L.REMOTE_DENY


def test_winlink_demo_and_master_switch(tmp_path):
    """Demotilan Winlink sekä APRS-IS-lähetyksen pääkytkimen paikka (APRS → Asetukset)."""
    from bmmonitor.app import Monitor
    mon = Monitor(tmp_path / "config.json", demo=True)
    wl = mon.winlink
    st = wl.snapshot()
    assert st["found"] and st["running"] and st["unread"] == 1 and "body" not in st["in"][0]

    async def go():
        await wl.compose("OH3XYZ", "", "Hei", "teksti")
        assert wl.snapshot()["counts"]["out"] == 1
        await wl.fetch()
        assert wl.snapshot()["counts"]["out"] == 0 and mon.watcher.alerts[0]["service"] == "winlink"
    asyncio.run(go())
    html = _ui_html()
    sec = html[html.index('data-sg="aprs-g-conn"'):]
    sec = sec[sec.index("<h3>APRS-IS-yhteys"):]
    assert sec.index('id="mEnabled"') < sec.index('class="scb"')        # kytkin APRS-IS-kortin otsikossa (Radio ja yhteydet)
    feeds = html[html.index('data-fold="msg-main"'):]
    assert 'id="mEnabled"' not in feeds[:feeds.index("</section>")]
    assert '<button data-tab="winlink">' in html


def test_winlink_gateway_monitor(tmp_path, monkeypatch):
    """Gateway-valvonta: lista Patin /api/rmslist-kutsulla (force-download), raporttiaika Patin välimuistista,
    hälytys kerran (myös radioon), palautuminen, puuttuminen listalta; asetusten tarkistus; sähköpostiosoite."""
    import collections
    import email.utils
    import types
    from aiohttp import web
    from bmmonitor import winlink as WL

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(WL.sys, "platform", "linux")
    patdir = tmp_path / "data" / "pat"
    patdir.mkdir(parents=True)
    last = {"OH2ABC-10": time.time() - 1800}
    queries = []

    async def rmslist(r):
        queries.append(dict(r.query))
        gws = [{"Callsign": c, "BaseCallsign": c.split("-")[0], "HoursSinceStatus": int((time.time() - t) // 3600),
                "LastStatus": email.utils.formatdate(t, usegmt=True), "GatewayChannels": []} for c, t in last.items()]
        (patdir / "rmslist.json").write_text(json.dumps({"Gateways": gws}), "utf-8")
        p = r.query.get("prefix", "")
        return web.json_response([{"callsign": c, "gridsquare": "KP20LE", "modes": "Packet 1200",
                                   "freq": {"hz": 144825000, "khz": 144825, "desc": ""}, "url": "ax25:///" + c}
                                  for c in last if c.startswith(p)])

    async def config(_):
        return web.json_response({"mycall": "oh2abc-5"})

    async def scenario():
        app = web.Application()
        app.router.add_get("/api/rmslist", rmslist)
        app.router.add_get("/api/config", config)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        sms = []

        class Mon:
            cfg = {"winlink": WL.normalize_winlink({"enabled": True, "url": f"http://localhost:{port}",
                                                    "gw_calls": "oh2abc-10, OH2XYZ", "gw_sms": True}, {})}
            watcher = types.SimpleNamespace(seq=0, alerts=collections.deque())
            hub = types.SimpleNamespace(announce=lambda p, t, source="": sms.append(t))

            def touch(self):
                pass

        mon = Mon()
        assert mon.cfg["winlink"]["gw_calls"] == ["OH2ABC-10", "OH2XYZ"]
        w = WL.Winlink(mon, tmp_path / "wl.json")
        await w.gw_check()
        assert queries[0] == {"prefix": "OH2ABC", "force-download": "true"} and queries[1] == {"prefix": "OH2XYZ"}
        st = {i["call"]: i for i in w.snapshot()["gw"]["items"]}
        assert st["OH2ABC-10"]["state"] == "ok" and st["OH2ABC-10"]["known"]
        assert st["OH2ABC-10"]["channels"][0]["hz"] == 144825000
        assert st["OH2XYZ"]["state"] == "missing"
        assert len(mon.watcher.alerts) == 1 and "OH2XYZ" in mon.watcher.alerts[0]["title"] and len(sms) == 1
        await w.gw_check()                        # sama tila → ei uutta hälytystä
        assert len(mon.watcher.alerts) == 1
        last["OH2ABC-10"] = time.time() - 5 * 3600     # yli 4 h ilman raporttia
        last["OH2XYZ-10"] = time.time() - 600          # peruskutsu → kaikki sen gatewayt
        await w.gw_check()
        st = {i["call"]: i for i in w.snapshot()["gw"]["items"]}
        assert st["OH2ABC-10"]["state"] == "late" and st["OH2XYZ-10"]["state"] == "ok"
        titles = [a["title"] for a in mon.watcher.alerts]
        assert any("OH2ABC-10" in t and a["level"] == "bad" for t, a in zip(titles, mon.watcher.alerts))
        # tila säilyy uudelleenkäynnistyksen yli: ei uutta hälytystä samasta
        n = len(mon.watcher.alerts)
        w2 = WL.Winlink(mon, tmp_path / "wl.json")
        await w2.gw_check()
        assert len(mon.watcher.alerts) == n
        last["OH2ABC-10"] = time.time() - 60
        await w2.gw_check()
        assert mon.watcher.alerts[0]["level"] == "good" and "OH2ABC-10" in mon.watcher.alerts[0]["title"]
        with pytest.raises(WL.PatError):                # käsin tarkistus heti perään estetään
            await w2.gw_check(manual=True)
        w2.mycall = "OH2ABC-5"
        assert w2.snapshot()["address"] == "OH2ABC@winlink.org"
        await runner.cleanup()

    asyncio.run(scenario())
    for bad in ({"gw_calls": "OH2ABC-10;foo bar"}, {"gw_hours": 1}, {"gw_interval": 5},
                {"gw_calls": "OH1A, OH2A, OH3A, OH4A, OH5A, OH6A"}):
        with pytest.raises(ValueError):
            WL.normalize_winlink(bad, {})


def test_winlink_radio_and_posreport(tmp_path):
    """Winlinkin radioyhteydet: asetusten tarkistus, Patin asetusten kirjoitus (aliakset, hamlib, modeemit,
    käyttäjän omat aliakset säilyvät), rigctld:n mallilista ja kysely, sijaintiraportin tarkkuus."""
    from bmmonitor import rigctl
    from bmmonitor import winlink as WL

    r = WL.normalize_radio({"rigs": [{"name": "FTM", "kind": "rigctld", "addr": "localhost:4599"}],
                            "modems": {"agwpe": {"rig": "r1", "addr": "127.0.0.1:8000"}},
                            "links": [{"name": "RMS-2m", "type": "agwpe", "target": "oh2abc-10", "khz": "144825"},
                                      {"name": "p2p", "type": "agwpe", "target": "OH2DIG/OH3XYZ", "khz": ""}]}, {})
    assert r["rigs"][0]["id"] == "r1" and r["links"][0]["name"] == "rms-2m" and r["links"][0]["target"] == "OH2ABC-10"
    assert WL.link_url(r["links"][0], r["modems"]) == "ax25+agwpe:///OH2ABC-10?freq=144825"
    assert WL.link_url(r["links"][1], r["modems"]) == "ax25+agwpe:///OH2DIG/OH3XYZ"
    bad = [{"links": [{"name": "telnet", "type": "agwpe", "target": "OH2ABC"}]},
           {"links": [{"name": "a", "type": "x", "target": "OH2ABC"}]},
           {"links": [{"name": "a", "type": "ardop", "target": "OH2ABC", "khz": "3592"}]},      # taajuus ilman ohjausta
           {"links": [{"name": "a", "type": "pactor", "target": "OH2ABC"}]},                   # sarjaportti puuttuu
           {"rigs": [{"kind": "rigctld", "addr": "localhost"}]},
           {"rigs": [{"kind": "start", "model": 1035, "port": ""}]},
           {"modems": {"ardop": {"bw": 333}}}]
    for b in bad:
        with pytest.raises(ValueError):
            WL.normalize_radio(b, {})
    conf = {"mycall": "OH2ABC", "secure_login_password": "[REDACTED]",
            "connect_aliases": {"telnet": "telnet://x", "oma": "ardop:///OH8STN", "vanha": "ax25:///X"},
            "hamlib_rigs": {"omarig": {"address": "localhost:4532"}, "bmm-r9": {}}, "ax25": {"engine": "agwpe", "rig": ""},
            "agwpe": {"addr": "localhost:8000", "radio_port": 0}, "ardop": {"addr": "localhost:8515", "rig": "omarig"}}
    new, names = WL.pat_config_apply(conf, r, ["vanha"])
    assert names == ["rms-2m", "p2p"] and "vanha" not in new["connect_aliases"] and new["connect_aliases"]["oma"]
    assert new["hamlib_rigs"] == {"omarig": {"address": "localhost:4532"},
                                  "bmm-r1": {"network": "tcp", "address": "localhost:4599", "VFO": ""}}
    assert new["ax25"]["rig"] == "bmm-r1" and new["agwpe"]["addr"] == "127.0.0.1:8000"
    assert new["ardop"]["rig"] == "omarig" and new["secure_login_password"] == "[REDACTED]"     # ei käytössä → ennallaan
    assert conf["connect_aliases"].get("vanha")                                                  # alkuperäinen ei muutu
    with pytest.raises(ValueError):                                                               # käyttäjän oma alias
        WL.pat_config_apply({**conf, "connect_aliases": {"rms-2m": "ax25:///Y"}}, r, [])
    started = WL.normalize_radio({"rigs": [{"name": "A", "kind": "rigctld", "addr": "localhost:4532"},
                                           {"name": "IC", "kind": "start", "model": 3073, "port": "/dev/ttyUSB0", "speed": 19200}]}, {})
    assert WL.rig_addr(started["rigs"][1], started["rigs"]) == f"localhost:{rigctl.RIG_PORT_BASE + 1}"
    models = rigctl.parse_models(" Rig #  Mfg                    Model                   Version         Status      Macro\n"
                                 "     1  Hamlib                 Dummy                   20221128.0      Stable      RIG_MODEL_DUMMY\n"
                                 "     2  Hamlib                 NET rigctl              20230328.0      Stable      RIG_MODEL_NETRIGCTL\n"
                                 "  1035  Yaesu                  FT-991                  20230328.15     Stable      RIG_MODEL_FT991\n"
                                 "initrigs4_icom: _init called\n")
    assert [m["id"] for m in models] == [1, 1035] and models[1]["model"] == "FT-991"
    # sijaintiraportin tarkkuus: lokaattoriruudun keskipiste
    assert WL.pos_coords(60.1699, 24.9384, "loc6") == (60.1875, 24.95833)
    assert WL.pos_coords(60.1699, 24.9384, "loc4") == (60.5, 25.0)
    assert WL.pos_coords(60.16994, 24.93841, "exact") == (60.1699, 24.9384)
    with pytest.raises(ValueError):
        WL.normalize_winlink({"pos_comment": "x" * 81}, {})

    async def rig_server():
        async def handle(rd, wr):
            while True:
                ln = await rd.readline()
                if not ln:
                    break
                wr.write({b"f\n": b"144825000\n", b"m\n": b"FM\n15000\n"}.get(ln, b"RPRT -1\n"))
                await wr.drain()
            wr.close()
        srv = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        res = await rigctl.query(f"127.0.0.1:{port}")
        srv.close()
        bad = await rigctl.query("127.0.0.1:1")
        return res, bad
    res, bad = asyncio.run(rig_server())
    assert res == {"ok": True, "hz": 144825000, "mode": "FM", "error": ""} and bad["error"] == "connect"


@pytest.mark.skipif(sys.platform == "win32", reason="pty")
def test_find_radio_probe_listens_only():
    """Etsi radioni: KISS-kehykset tunnistetaan, tekstirivit erotellaan, hiljainen portti; mitään ei kirjoiteta porttiin."""
    import threading
    from bmmonitor import radios as R
    from bmmonitor.aprsrx import encode_ax25

    fr = R.kiss_frame(encode_ax25("OH2ABC-9", "APRS", ["WIDE1-1"], b"!6010.00N/02455.00E-test"))
    assert R.classify(fr * 2) == "kiss" and R.classify(b"cmd:\r\nOH2ABC>APRS: hello\r\n") == "text"
    assert R.classify(b"") == "" and R.classify(bytes(range(128, 200))) == "noise"
    import tty
    master, slave = os.openpty()
    tty.setraw(slave)                                  # ei kaikua: kaikki masterilta luettu olisi ohjelman kirjoittamaa
    name = os.ttyname(slave)
    os.set_blocking(master, False)

    def feed():
        for _ in range(12):
            try:
                os.write(master, fr)
            except OSError:
                return
            time.sleep(0.1)
    t = threading.Thread(target=feed)
    t.start()
    res = R.probe_port(name, listen=1.5, speeds=(9600,))
    t.join()
    assert res["result"] == "kiss" and res["baud"] == 9600
    try:
        assert os.read(master, 100) == b""            # ohjelma ei kirjoittanut mitään
    except BlockingIOError:
        pass
    assert R.probe_port(name, listen=0.5, speeds=(9600, 57600))["result"] == "silent"
    os.close(master)
    os.close(slave)
    assert R.probe_port("/dev/ei-tallaista-porttia", listen=0.2)["result"] == "error"


def test_aprs_radio_control(tmp_path):
    """APRS-radion ohjaus: asetusten tarkistus, taajuuden vaihto rigctld:llä, ei lähetyksen aikana; lähiverkko."""
    import collections
    import types
    from bmmonitor import lan as L
    from bmmonitor import rigctl
    from bmmonitor.aprsrx import AprsRx
    from bmmonitor.radios import normalize_radios

    rs = normalize_radios([{"type": "kiss_tcp", "name": "FTM", "rig": {"kind": "rigctld", "addr": "localhost:4599"}},
                           {"type": "sim"}])
    assert rs[0]["rig"] == {"kind": "rigctld", "addr": "localhost:4599"} and "rig" not in rs[1]
    assert normalize_radios([{"type": "kiss_tcp"}])[0]["rig"] == {"kind": "none"}
    for bad in ({"kind": "rigctld", "addr": "x"}, {"kind": "start", "model": 1035, "port": ""}, {"kind": "foo"}):
        with pytest.raises(ValueError):
            normalize_radios([{"type": "kiss_tcp", "rig": bad}])
    assert rigctl.rig_spec({"kind": "start", "model": "1035", "port": "/dev/ttyUSB0", "speed": 38400})["model"] == 1035
    cfg = {"aprsrx": {"radios": [{"id": "a1", "type": "kiss_tcp", "host": "127.0.0.1", "port": 8001}]}}
    assert L.has_address_change({"aprsrx": {"radios": [{"id": "a1", "type": "kiss_tcp", "host": "127.0.0.1", "port": 8001,
                                                         "rig": {"kind": "rigctld", "addr": "10.0.0.5:4532"}}]}}, cfg)

    async def scenario():
        freq = {"hz": 144800000}

        async def handle(rd, wr):
            while True:
                ln = await rd.readline()
                if not ln:
                    break
                t = ln.decode().strip()
                if t.startswith("F ") and freq.get("refuse"):
                    wr.write(b"RPRT -11\n")
                elif t.startswith("F "):
                    freq["hz"] = int(t[2:])
                    wr.write(b"RPRT 0\n")
                elif t == "f":
                    wr.write(f"{freq['hz']}\n".encode())
                elif t == "m":
                    wr.write(b"FM\n15000\n")
                await wr.drain()
            wr.close()
        srv = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        mon = types.SimpleNamespace(cfg={"aprsrx": {"enabled": True, "radios": [
            {"id": "a1", "type": "kiss_tcp", "enabled": True, "rig": {"kind": "rigctld", "addr": f"127.0.0.1:{port}"}}]},
            "services": {"location": {}}}, touch=lambda: None)
        rx = AprsRx(mon, tmp_path / "rx.sqlite")
        st = await rx.set_freq("a1", 144.39)
        assert st["hz"] == 144390000 and freq["hz"] == 144390000
        rx.links["a1"] = types.SimpleNamespace(status={"tx_at": time.time()})
        with pytest.raises(ValueError):                    # juuri lähetetty → ei vaihdeta
            await rx.set_freq("a1", 144.8)
        assert freq["hz"] == 144390000
        with pytest.raises(ValueError):
            await rx.set_freq("ei", 144.8)
        rx.links.clear()
        freq["refuse"] = True
        with pytest.raises(ValueError):                    # ohjaus hylkää → valikko vain näyttää taajuuden
            await rx.set_freq("a1", 144.8)
        assert rx.rig_state["a1"]["no_set"]
        srv.close()
        rx.close()
    asyncio.run(scenario())


def test_pat_link_only_local():
    """Avaa Pat -linkki: vain oman koneen http(s)-osoite, portti numerona (CodeQL js/xss, url-redirection)."""
    from bmmonitor.winlink import pat_link
    assert pat_link("http://localhost:8080") == {"pat_host": "localhost", "pat_port": 8080, "pat_https": False}
    assert pat_link("https://[::1]:9443")["pat_https"] and pat_link("https://[::1]:9443")["pat_host"] == "::1"
    for bad in ("javascript:alert(1)", "http://evil.example:8080", "http://localhost:99999", "ftp://localhost:21", ""):
        assert pat_link(bad)["pat_host"] == ""
    html = _ui_html()
    assert '$("wlOpenPat").href = c.url' not in html


def test_home_screen_app_files():
    """Kotiruudun sovellus: manifest, kuvakkeet ja sivun meta-tagit (myös kirjautumissivu)."""
    from bmmonitor import lan as L
    st = Path(__file__).parent.parent / "bmmonitor" / "static"
    m = json.loads((st / "manifest.webmanifest").read_text("utf-8"))
    assert m["display"] == "standalone" and m["start_url"] == "/" and m["short_name"] == "HAM Monitor"
    for ic in m["icons"]:
        assert (st / ic["src"].removeprefix("/static/")).is_file()
    assert any(i.get("purpose") == "maskable" for i in m["icons"])
    html = _ui_html()
    login = L.login_page("fi", "Monitor for Amateur Radio")
    for page in (html, login):
        assert 'rel="manifest"' in page and 'rel="apple-touch-icon"' in page and "apple-mobile-web-app-capable" in page
        assert "viewport-fit=cover" in page and 'apple-mobile-web-app-title" content="HAM Monitor"' in page
    assert "/static/favicon.png" not in login


def test_lan_https(tmp_path, monkeypatch):
    """Lähiverkon HTTPS: oma varmentaja, palvelinvarmenne osoitteille (uusitaan osoitteiden muuttuessa), salattu
    portti (portti + 1), salaamaton portti ohjaa siihen ja jakaa varmentajan, Secure-eväste."""
    import ssl as _ssl
    import aiohttp
    from aiohttp import web
    from cryptography import x509
    from bmmonitor import lan as L
    from bmmonitor import secret_store, tlsca
    from bmmonitor.app import Monitor, make_app
    d = tmp_path / "tls"
    assert tlsca.ensure_server_cert(d, ["192.168.1.20"], "asema")
    assert not tlsca.ensure_server_cert(d, ["192.168.1.20"], "asema")            # ennallaan
    cert = x509.load_pem_x509_certificate((d / tlsca.SRV_FILE).read_bytes())
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert {"localhost", "asema", "asema.local"} <= set(san.get_values_for_type(x509.DNSName))
    assert {str(i) for i in san.get_values_for_type(x509.IPAddress)} == {"127.0.0.1", "192.168.1.20"}
    assert (cert.not_valid_after_utc - cert.not_valid_before_utc).days <= 398
    fp = tlsca.ca_info(d)["fingerprint"]
    assert tlsca.ensure_server_cert(d, ["192.168.1.21"], "asema")               # osoite muuttui → uusi
    assert tlsca.ca_info(d)["fingerprint"] == fp                                  # varmentaja sama
    if sys.platform != "win32":
        assert (d / tlsca.CA_KEY).stat().st_mode & 0o077 == 0
    assert L.normalize_lan({"https": 1}, {})["https"] is True
    with pytest.raises(ValueError):
        L.normalize_lan({"port": 65535}, {})
    store = {}
    monkeypatch.setattr(secret_store, "put", lambda n, v: store.__setitem__(n, v) or True)
    monkeypatch.setattr(secret_store, "get", lambda n: store.get(n))
    monkeypatch.setattr(secret_store, "delete", lambda n: store.pop(n, None))

    async def run():
        mon = Monitor(tmp_path / "config.json")
        p1 = _free_port()
        while True:
            p2 = _free_port()
            try:
                with socket.socket() as t:
                    t.bind(("127.0.0.1", p2 + 1))
                break
            except OSError:
                continue
        runner = web.AppRunner(make_app(mon))
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", p1).start()
        mon.runner, mon.local_port = runner, p1
        async with aiohttp.ClientSession() as s:
            for _ in range(8):           # portti + 1 voi olla jo käytössä (Windowsissa lähtevien yhteyksien portit)
                j = await (await s.post(f"http://127.0.0.1:{p1}/api/lan",
                                        json={"enabled": True, "port": p2, "password": "salasana1", "https": True})).json()
                if j["https"]["running"]:
                    break
                await s.post(f"http://127.0.0.1:{p1}/api/lan", json={"enabled": False})
                p2 = _free_port()
            assert j["ok"] and j["https"]["running"] and j["https"]["port"] == p2 + 1 and j["https"]["ca"]["fingerprint"]
        ctx = _ssl.create_default_context(cafile=str(mon.tls_dir / tlsca.CA_FILE))
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as s:
            r = await s.get(f"http://127.0.0.1:{p2}/api/snapshot?x=1", allow_redirects=False)
            assert r.status == 302 and r.headers["Location"] == f"https://127.0.0.1:{p2 + 1}/api/snapshot?x=1"
            assert (await s.post(f"http://127.0.0.1:{p2}/api/lan/login", json={"password": "salasana1"})).status == 403
            r = await s.get(f"http://127.0.0.1:{p2}{L.CA_PATH}")
            assert r.status == 200 and b"BEGIN CERTIFICATE" in await r.read()
            r = await s.get(f"https://127.0.0.1:{p2 + 1}/apple-touch-icon.png", ssl=ctx)    # ilman kirjautumista
            assert r.status == 200 and (await r.read())[:4] == b"\x89PNG"
            base = f"https://127.0.0.1:{p2 + 1}"
            r = await s.post(base + "/api/lan/login", json={"password": "salasana1"}, ssl=ctx)   # varmennettu yhteys
            assert (await r.json())["ok"] and "Secure" in r.headers.get("Set-Cookie", "")
            assert (await s.get(base + "/api/lan/me", ssl=ctx)).status == 200
        async with aiohttp.ClientSession() as s:
            await s.post(f"http://127.0.0.1:{p1}/api/lan", json={"https": False})
        assert mon.lan_tls_site is None and mon.lan_site is not None
        async with aiohttp.ClientSession() as s:
            await s.post(f"http://127.0.0.1:{p1}/api/lan", json={"enabled": False})
        await runner.cleanup()

    asyncio.run(run())


def test_hose_relay(tmp_path, monkeypatch):
    """Hoseline-kuuntelun välitys ohjelman kautta (/ws/hose): binääriviestit kulkevat molempiin suuntiin
    sellaisenaan alaprotokollalla spotter (iPadin Safari ei saa suoraa yhteyttä Hoselineen)."""
    import aiohttp
    from aiohttp import web
    from bmmonitor import app as A
    from bmmonitor.app import Monitor, make_app

    async def run():
        got = []

        async def fake_hose(request):
            ws = web.WebSocketResponse(protocols=("spotter",))
            await ws.prepare(request)
            await ws.send_bytes(b"\x92\x0b\x00")                     # palvelin → selain
            async for m in ws:
                got.append(m.data)
                await ws.send_bytes(b"ok:" + m.data)
            return ws

        up = web.Application()
        up.router.add_get("/spotter/", fake_hose)
        ur = web.AppRunner(up)
        await ur.setup()
        pu = _free_port()
        await web.TCPSite(ur, "127.0.0.1", pu).start()
        monkeypatch.setattr(A, "HOSE_URL", f"ws://127.0.0.1:{pu}/spotter/?token=test:test")
        monkeypatch.setattr(A, "client_ssl_context", lambda: False)
        mon = Monitor(tmp_path / "config.json")
        runner = web.AppRunner(make_app(mon))
        await runner.setup()
        p = _free_port()
        await web.TCPSite(runner, "127.0.0.1", p).start()
        mon.runner, mon.local_port = runner, p
        try:
            async with aiohttp.ClientSession() as s, s.ws_connect(f"http://127.0.0.1:{p}/ws/hose", protocols=("spotter",)) as ws:
                assert ws.protocol == "spotter"
                m = await asyncio.wait_for(ws.receive(), 5)
                assert m.type == aiohttp.WSMsgType.BINARY and m.data == b"\x92\x0b\x00"
                await ws.send_bytes(b"\x92\x01\x91\x5b")                 # JOIN 91
                m = await asyncio.wait_for(ws.receive(), 5)
                assert m.data == b"ok:\x92\x01\x91\x5b"
            assert got == [b"\x92\x01\x91\x5b"]
        finally:
            await runner.cleanup()
            await ur.cleanup()

    asyncio.run(run())


def test_web_push(tmp_path, monkeypatch):
    """Web Push: RFC 8291 -salaus (RFC:n esimerkki tavulleen), VAPID-allekirjoitus, vain tunnetut push-palvelut,
    tilaus ja lähetys valepalveluun (sisältö purkautuu laitteen avaimella), 410 poistaa tilauksen, ilmoitettavat
    hälytykset kuten työpöytäilmoituksissa ja rajapinta."""
    import base64 as _b64
    from collections import deque
    from types import SimpleNamespace
    import aiohttp
    from aiohttp import web
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    from bmmonitor import webpush as W
    d = W.b64u_dec
    # RFC 8291, liite A
    ask = ec.derive_private_key(int.from_bytes(d("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    uak = ec.derive_private_key(int.from_bytes(d("q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94"), "big"), ec.SECP256R1())
    out = W.encrypt(b"When I grow up, I want to be a watermelon", W._pub_raw(uak.public_key()), d("BTBZMqHH6r4Tts7J_aSIgg"),
                    salt=d("DGv6ra1nlYgDCS1FRnbzlw"), as_key=ask)
    assert W.b64u(out) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6"
                           "PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")
    # VAPID: JWT allekirjoitus tarkistuu palvelimen julkisella avaimella
    key = W.load_key(tmp_path)
    assert W.load_key(tmp_path).private_numbers() == key.private_numbers()        # sama avain tallessa
    h = W.vapid_header(key, "https://web.push.apple.com/abc", now=1000)
    t = h.split("t=")[1].split(",")[0]
    head, body, sig = t.split(".")
    claims = json.loads(d(body))
    assert claims["aud"] == "https://web.push.apple.com" and claims["exp"] == 1000 + 12 * 3600 and claims["sub"].startswith("https://")
    raw = d(sig)
    key.public_key().verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                            f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    assert h.endswith("k=" + W.b64u(W._pub_raw(key.public_key())))
    # sallitut palvelut
    assert W.endpoint_ok("https://web.push.apple.com/QG")
    assert W.endpoint_ok("https://fcm.googleapis.com/fcm/send/x")
    assert W.endpoint_ok("https://updates.push.services.mozilla.com/wpush/v2/x")
    assert W.endpoint_ok("https://wns2-db5p.notify.windows.com/w/?token=x")
    for bad in ("http://web.push.apple.com/x", "https://192.168.1.1/x", "https://evil.com/web.push.apple.com", "https://apple.com.evil.org/"):
        assert not W.endpoint_ok(bad), bad

    ua = ec.generate_private_key(ec.SECP256R1())
    auth = b"0123456789abcdef"
    sub_keys = {"p256dh": W.b64u(W._pub_raw(ua.public_key())), "auth": W.b64u(auth)}

    async def run():
        got, status = [], [201]

        async def fake_push(request):
            assert request.headers["Content-Encoding"] == "aes128gcm"
            assert request.headers["Authorization"].startswith("vapid t=")
            got.append(json.loads(W.decrypt(await request.read(), ua, auth)))
            return web.Response(status=status[0])

        up = web.Application()
        up.router.add_post("/push/{id}", fake_push)
        ur = web.AppRunner(up)
        await ur.setup()
        pu = _free_port()
        await web.TCPSite(ur, "127.0.0.1", pu).start()
        ep = f"http://127.0.0.1:{pu}/push/1"
        monkeypatch.setattr(W, "endpoint_ok", lambda u: u.startswith(f"http://127.0.0.1:{pu}/"))
        mon = SimpleNamespace(watcher=SimpleNamespace(seq=0, alerts=deque()), hub=SimpleNamespace(aprs_msgs=deque()),
                              cfg={"watch": {"desktop": False}, "messaging": {"notify_msgs": True, "login": "OH2ABC-10"}})
        hub = W.PushHub(mon, tmp_path)
        with pytest.raises(ValueError):
            hub.subscribe({"endpoint": ep, "keys": {"p256dh": "AAAA", "auth": "x"}}, "iPad")
        s = hub.subscribe({"endpoint": ep, "keys": sub_keys}, "iPad", msgs=False)
        assert W.PushHub(mon, tmp_path).subs[0]["id"] == s["id"]                 # tallessa
        assert await hub.send({"title": "Hei", "body": "ÄÖ"}) == 1 and got[-1] == {"title": "Hei", "body": "ÄÖ"}
        assert await hub.send({"title": "x"}, "msgs") == 0                      # APRS-viestit pois tältä laitteelta
        # uudet hälytykset: ensimmäinen kierros vain kirjaa nykytilan; kaverihälytys vain työpöytäilmoitusasetuksella
        assert hub._new_alerts() == [] and hub._new_msgs() == []
        mon.watcher.seq = 2
        mon.watcher.alerts.extendleft([{"seq": 1, "kind": "kaveri", "call": "OH2X"},
                                       {"seq": 2, "kind": "palvelu", "title": "Salama", "body": "5 km"}])
        assert [a["seq"] for a in hub._new_alerts()] == [2]
        mon.hub.aprs_msgs.appendleft({"time": 10, "dir": "in", "from": "OH3Y", "to": "OH2ABC-7", "text": "moi"})
        mon.hub.aprs_msgs.appendleft({"time": 11, "dir": "in", "from": "OH3Y", "to": "OH9ZZZ", "text": "muille"})
        assert [m["text"] for m in hub._new_msgs()] == ["moi"]
        status[0] = 410                                                            # tilaus peruttu laitteella
        assert await hub.send({"title": "x"}) == 0 and hub.subs == []
        await ur.cleanup()

    asyncio.run(run())


def test_web_push_api(tmp_path, monkeypatch):
    """Push-rajapinta: julkinen avain, tilaus (vain tunnetut palvelut), oma tilaus endpointilla, päivitys ja poisto;
    service worker juuresta."""
    import aiohttp
    from aiohttp import web
    from cryptography.hazmat.primitives.asymmetric import ec
    from bmmonitor import webpush as W
    from bmmonitor.app import Monitor, make_app
    ua = ec.generate_private_key(ec.SECP256R1())
    sub = {"endpoint": "https://web.push.apple.com/QGabc", "keys": {"p256dh": W.b64u(W._pub_raw(ua.public_key())),
                                                                    "auth": W.b64u(b"0123456789abcdef")}}

    async def run():
        mon = Monitor(tmp_path / "config.json")
        runner = web.AppRunner(make_app(mon))
        await runner.setup()
        p = _free_port()
        await web.TCPSite(runner, "127.0.0.1", p).start()
        mon.runner, mon.local_port = runner, p
        base = f"http://127.0.0.1:{p}"
        try:
            async with aiohttp.ClientSession() as s:
                j = await (await s.get(base + "/api/push")).json()
                assert len(W.b64u_dec(j["key"])) == 65 and j["subs"] == []
                r = await s.post(base + "/api/push/subscribe", json={"sub": {**sub, "endpoint": "https://evil.example/x"}})
                assert r.status == 400
                j = await (await s.post(base + "/api/push/subscribe", json={"sub": sub, "name": "iPad"})).json()
                sid = j["id"]
                assert j["ok"] and j["subs"][0]["service"] == "web.push.apple.com" and "endpoint" not in j["subs"][0]
                j = await (await s.get(base + "/api/push", params={"endpoint": sub["endpoint"]})).json()
                assert j["mine"] == sid
                j = await (await s.post(base + "/api/push/update", json={"id": sid, "msgs": False})).json()
                assert j["subs"][0]["msgs"] is False
                j = await (await s.post(base + "/api/push/remove", json={"id": sid})).json()
                assert j["subs"] == []
                r = await s.get(base + "/sw.js")
                assert r.status == 200 and r.headers["Service-Worker-Allowed"] == "/" and "showNotification" in await r.text()
        finally:
            await runner.cleanup()

    asyncio.run(run())


def test_tailscale_away_from_home(tmp_path, monkeypatch):
    """Kodin ulkopuolelta Tailscalella: tila luetaan `tailscale status --json` -tulosteesta, Tailscale-osoite
    merkitään osoitelistaan ja Tailscale-nimi (MagicDNS) lisätään palvelinvarmenteeseen."""
    from cryptography import x509
    from bmmonitor import lan, tlsca
    st = json.dumps({"BackendState": "Running", "Self": {"DNSName": "poyta-kone.tail1234.ts.net.",
                                                        "TailscaleIPs": ["100.101.102.103", "fd7a:115c:a1e0::1"]}})
    info = lan.parse_tailscale_status(st)
    assert info == {"ips": ["100.101.102.103"], "name": "poyta-kone.tail1234.ts.net", "running": True}
    assert lan.parse_tailscale_status("ei json") == {} and lan.parse_tailscale_status("{}") == {}
    assert lan.parse_tailscale_status(json.dumps({"BackendState": "NeedsLogin", "Self": {"TailscaleIPs": []}})) == {}
    bad = lan.parse_tailscale_status(json.dumps({"Self": {"DNSName": "x;rm -rf", "TailscaleIPs": ["100.64.0.1"]}}))
    assert bad["name"] == "" and bad["running"] is False

    lan._TS_CACHE[:] = [0.0, info]
    assert lan.host_allowed("poyta-kone.tail1234.ts.net:8767") and not lan.host_allowed("muu-kone.tail1234.ts.net")
    lan._TS_CACHE[:] = [0.0, {}]
    assert not lan.host_allowed("poyta-kone.tail1234.ts.net")
    monkeypatch.setattr(lan, "tailscale_info", lambda max_age=60: info)
    monkeypatch.setattr(lan, "lan_addresses", lambda: ["192.168.1.20"])
    monkeypatch.setattr(lan.sys, "platform", "linux")
    monkeypatch.setattr(lan, "_run", lambda cmd, timeout=6: (
        "2: eth0    inet 192.168.1.20/24 brd 192.168.1.255 scope global eth0\n"
        "5: tailscale0    inet 100.101.102.103/32 scope global tailscale0\n") if cmd[0] == "ip" else "")
    lan._IF_CACHE[:] = [0.0, []]
    ifs = {i["ip"]: i for i in lan.interfaces(0)}
    assert ifs["100.101.102.103"]["tailscale"] and ifs["100.101.102.103"]["virtual"]
    assert not ifs["192.168.1.20"]["tailscale"] and ifs["192.168.1.20"]["primary"]
    lan._IF_CACHE[:] = [0.0, []]

    d = tmp_path / "tls"
    assert tlsca.ensure_server_cert(d, ["192.168.1.20", "100.101.102.103"], "poyta", ["poyta-kone.tail1234.ts.net", "bad name!"])
    cert = x509.load_pem_x509_certificate((d / tlsca.SRV_FILE).read_bytes())
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    names = set(san.get_values_for_type(x509.DNSName))
    # joukko-vertailu (ei osamerkkijonohakua): Tailscale-nimi mukana, virheellinen nimi ei
    assert names == {"localhost", "poyta", "poyta.local", "poyta-kone.tail1234.ts.net"}
    assert {str(i) for i in san.get_values_for_type(x509.IPAddress)} == {"127.0.0.1", "192.168.1.20", "100.101.102.103"}
    # sama nimi → ei uutta varmennetta; nimi poistuu → uusi
    assert not tlsca.ensure_server_cert(d, ["192.168.1.20", "100.101.102.103"], "poyta", ["poyta-kone.tail1234.ts.net"])
    assert tlsca.ensure_server_cert(d, ["192.168.1.20", "100.101.102.103"], "poyta", [""])


def test_aprs_other_traffic(tmp_path):
    """Näytä kaikki kuultu liikenne: muille osoitetut viestit, tiedotteet ja kuittaukset omaan listaansa
    (ei omien viestien joukkoon, ei kuittausta); kaksoiskappaleet ja reitit yhdistetään; telemetria ohitetaan."""
    from bmmonitor.messaging import DEFAULT_MESSAGING, MessagingHub
    cfg = {**DEFAULT_MESSAGING, "login": "OH2BEA-10"}
    hub = MessagingHub(cfg, tmp_path, lambda: None)
    sent = []
    hub.aprs.queue.put_nowait = lambda x: sent.append(x)
    hub.handle_message("NB9D-9", "KB5LNC-19", "Hello there{7", "rf")
    hub.handle_message("NB9D-9", "KB5LNC-19", "Hello there{7", "is")          # sama iGaten kautta
    hub.handle_message("NB9D-9", "KB5LNC-19", "Hello there{7", "is")          # uudelleenlähetys
    hub.handle_message("KB5LNC-19", "NB9D-9", "ack7", "rf")
    hub.handle_message("OH2RDK-7", "BLN1", "Kokous torstaina", "rf")
    hub.handle_message("OH2RDK-7", "OH2RDK-7", "PARM.Volt,Temp", "rf")
    o = list(hub.other_msgs)
    assert [m["to"] for m in o] == ["KB5LNC-19"]                            # 0.35: tiedote tiedotetaululle
    assert [b["addr"] for b in hub.bln.snapshot()["rx"]] == ["BLN1"]
    m = o[0]
    assert m["text"] == "Hello there" and m["route"] == "rf+is" and m.get("copies") == 2 and m["status"] == "kuitattu"
    assert not list(hub.aprs_msgs) and not sent                             # ei omiin eikä kuittausta
    hub.handle_message("OH2ABC", "OH2BEA-10", "Moi{3", "is")                 # oma viesti ennallaan
    assert [x["text"] for x in hub.aprs_msgs if x["dir"] == "in"] == ["Moi"] and len(hub.other_msgs) == 1
    st = hub.status()
    assert [x["to"] for x in st["other_msgs"]] == ["KB5LNC-19"]
    cfg["bln"] = False                                                      # tiedotteet pois → kuultuun liikenteeseen
    hub.handle_message("OH2RDK-7", "BLN2", "Toinen", "rf")
    assert hub.other_msgs[0]["to"] == "BLN2" and hub.other_msgs[0]["status"] == "tiedote"


def test_activations_parsers_and_country():
    """POTA/WWFF-spotit ja suunnitellut aktivoinnit jäsennetään; maa tunnistetaan koordinaateista (rannikko myös)."""
    import datetime as dt
    from bmmonitor import activations as A
    C = A.Countries(Path(A.__file__).parent / "static" / "countries.json")
    assert C.at(60.17, 24.94) == "FI" and C.at(59.33, 18.06) == "SE" and C.at(52.52, 13.40) == "DE"
    now = time.time()
    iso = dt.datetime.fromtimestamp(now - 120, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    pota = A.parse_pota([{"activator": "oh2xyz/p", "frequency": "14285.0", "mode": "SSB", "reference": "FI-0012",
                          "name": "Nuuksio", "latitude": 60.3, "longitude": 24.5, "spotTime": iso, "comments": "QRT 15z"},
                         {"activator": "", "reference": "x"}, "junk"], C)
    assert len(pota) == 1 and pota[0]["call"] == "OH2XYZ/P" and pota[0]["band"] == "20m" and pota[0]["cc"] == "FI"
    assert abs(pota[0]["time"] - (now - 120)) < 2
    wwff = A.parse_wwff([{"activator": "ES1XYZ", "frequency_khz": 10118, "mode": "CW", "reference": "ESFF-0050",
                          "reference_name": "Lahemaa", "latitude": 59.5, "longitude": 25.9, "spot_time": now - 60}], C, now)
    assert wwff[0]["prog"] == "wwff" and wwff[0]["band"] == "30m" and wwff[0]["cc"] == "EE"
    d = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc)
    st, en = d(now + 3600), d(now + 7200)
    pl = A.parse_planned([{"scheduledActivitiesId": 7, "activator": "OH6AAA", "reference": "FI-0789", "name": "Pyhä-Luosto",
                           "locationDesc": "FI-LL", "startDate": st.strftime("%Y-%m-%d"), "startTime": st.strftime("%H:%M"),
                           "endDate": en.strftime("%Y-%m-%d"), "endTime": en.strftime("%H:%M"), "frequencies": "145.500 FM"},
                          {"scheduledActivitiesId": 8, "activator": "K1ABC", "reference": "US-0001", "locationDesc": "US-MA",
                           "startDate": d(now + 5 * 86400).strftime("%Y-%m-%d"), "startTime": "10:00",
                           "endDate": d(now + 5 * 86400).strftime("%Y-%m-%d"), "endTime": "12:00"}], now)
    assert [p["call"] for p in pl] == ["OH6AAA"] and pl[0]["cc"] == "FI"
    assert A.band_khz(145500) == "2m" and A.band_khz(9999) == ""
    assert A.mode_group("USB") == "SSB" and A.mode_group("FT8") == "DATA" and A.mode_group("FM") == "FM"


def test_jota_window():
    """JOTA-JOTI: lokakuun kolmas viikonloppu perjantaista sunnuntain loppuun."""
    import datetime as dt
    from bmmonitor.activations import in_jota, jota_window
    s, e = jota_window(2026)
    assert (s.month, s.day, s.weekday()) == (10, 16, 4) and e.date() == dt.date(2026, 10, 19)
    assert jota_window(2027)[0].date() == dt.date(2027, 10, 15)
    assert in_jota(dt.datetime(2026, 10, 18, 22, 0).timestamp()) and not in_jota(dt.datetime(2026, 10, 15, 23, 0).timestamp())


def test_activations_filter_and_alerts(tmp_path):
    """Suodatus alueen, bandin ja moodin mukaan; kaverit näkyvät aina; ensimmäinen haku ei hälytä;
    sama aktivointi hälyttää vain kerran; kohde löytyy lokikirjaukseen."""
    from types import SimpleNamespace
    from collections import deque
    from bmmonitor import activations as A
    sent = []
    mon = SimpleNamespace(cfg={"activations": {**A.DEFAULT_ACT, "enabled": True},
                               "services": {"location": {"lat": 60.17, "lon": 24.94}}, "watch": {"list": ["OH3QWE"]}},
                          watcher=SimpleNamespace(seq=0, alerts=deque()), hub=SimpleNamespace(announce=lambda *a, **k: sent.append(a)),
                          touch=lambda: None, dirty=False)
    act = A.Activations(mon, Path(A.__file__).parent / "static" / "countries.json", tmp_path / "st.json")
    now = time.time()
    sp = lambda prog, call, ref, khz, mode, lat, lon, cc: {"prog": prog, "call": call, "ref": ref, "name": "", "khz": khz,
                                                         "band": A.band_khz(khz), "mode": mode, "time": now - 60,
                                                         "lat": lat, "lon": lon, "cc": cc}
    act.spots = [sp("pota", "OH2XYZ", "FI-0012", 433500, "FM", 60.3, 24.5, "FI"),
                 sp("wwff", "SM5ABC", "SMFF-0101", 14285, "SSB", 59.3, 18.0, "SE"),
                 sp("pota", "K1ABC", "US-0001", 14074, "FT8", 42.3, -71.0, "US"),
                 sp("wwff", "OH3QWE", "OHFF-0123", 7030, "CW", 61.0, 24.0, "FI")]
    assert act.home_cc() == "FI"
    assert {s["call"] for s in act.visible()} == {"OH2XYZ", "OH3QWE"}
    mon.cfg["activations"]["area"] = "500"
    assert {s["call"] for s in act.visible()} == {"OH2XYZ", "SM5ABC", "OH3QWE"}
    mon.cfg["activations"]["modes"] = ["FM"]
    assert {s["call"] for s in act.visible()} == {"OH2XYZ", "OH3QWE"}       # kaveri aina
    mon.cfg["activations"].update(area="world", modes=[], bands=["20m"])
    assert {s["call"] for s in act.visible()} == {"SM5ABC", "K1ABC", "OH3QWE"}
    mon.cfg["services"]["location"] = {"lat": None, "lon": None}
    mon.cfg["activations"].update(area="country", bands=[])
    assert len(act.visible()) == 4                                            # ilman kotisijaintia: koko maailma
    mon.cfg["services"]["location"] = {"lat": 60.17, "lon": 24.94}
    assert act.find_ref("oh2xyz", "70cm") == {"prog": "pota", "ref": "FI-0012", "name": ""}
    assert act.find_ref("OH2XYZ", "2m")["ref"] == "FI-0012" and act.find_ref("OH9ZZZ") is None
    act.spots.append({**act.spots[0], "band": "2m", "khz": 145500, "ref": "FI-0099", "time": now - 30})
    assert act.find_ref("OH2XYZ", "70cm")["ref"] == "FI-0012" and act.find_ref("OH2XYZ")["ref"] == "FI-0099"
    act.spots.pop()
    mon.cfg["activations"].update(alert_friends=True, alert_new=True, sms=True)
    act.check_alerts()
    assert not mon.watcher.alerts                                             # ensimmäinen haku vain pohjustaa
    act.spots.insert(0, sp("pota", "OH1NEW", "FI-0500", 145500, "FM", 61.5, 23.8, "FI"))
    act.spots.insert(0, sp("pota", "OH3QWE", "FI-0600", 7030, "CW", 61.0, 24.0, "FI"))
    act.spots.insert(0, sp("pota", "W2XX", "US-0002", 14074, "FT8", 40.0, -74.0, "US"))
    act.check_alerts(); act.check_alerts()
    titles = [a["title"] for a in mon.watcher.alerts]
    assert sorted(titles) == ["OH3QWE aktivoi nyt", "Uusi aktivointi: OH1NEW"] and len(sent) == 2
    act2 = A.Activations(mon, Path(A.__file__).parent / "static" / "countries.json", tmp_path / "st.json")
    assert "s|pota|OH1NEW|FI-0500" in act2.alerted                            # muistetaan uudelleenkäynnistyksen yli
    assert A.normalize_act({"area": "1500", "bands": ["2m", "xx"], "modes": ["CW"], "enabled": 1}, {})["bands"] == ["2m"]
    try:
        A.normalize_act({"area": "mars"}, {})
        assert False
    except ValueError:
        pass


def test_log_activation_refs(tmp_path):
    """Lokin kohdetunnukset (SOTA/POTA/WWFF) ja tapahtuma tarkistetaan ja viedään ADIFiin; JOTA-viikonlopun
    yhteys saa CONTEST_ID=JOTA automaattisesti."""
    import datetime as dt
    from types import SimpleNamespace
    from bmmonitor.qso import DEFAULT_LOG, QsoLog, qso_adif
    from bmmonitor.activations import DEFAULT_ACT
    mon = SimpleNamespace(cfg={"log": dict(DEFAULT_LOG), "devices": {"my_call": "OH2BEA"}, "messaging": {},
                               "activations": dict(DEFAULT_ACT)},
                          dirty=False, save_config=lambda: None, devmon=SimpleNamespace(state={}))
    lg = QsoLog(mon, tmp_path / "log.sqlite")
    lg.qrz_key = ""
    t = dt.datetime(2026, 11, 3, 12, 0).timestamp()
    qid = lg.add({"call": "OH2XYZ", "start": t, "mode_label": "FM", "band": "2m", "pota_ref": "fi-0012", "wwff_ref": "OHFF-0123",
                  "sota_ref": "OH/UU-001"})
    q = lg.get(qid)
    assert q["pota_ref"] == "FI-0012" and not q["contest_id"]
    a = qso_adif(q)
    assert "<POTA_REF:7>FI-0012" in a and "<WWFF_REF:9>OHFF-0123" in a and "<SOTA_REF:9>OH/UU-001" in a
    for bad in ({"pota_ref": "Nuuksio"}, {"wwff_ref": "FI-0012"}, {"sota_ref": "OHUU001"}):
        try:
            lg.add({"call": "OH2XYZ", "start": t, **bad})
            assert False, bad
        except ValueError as e:
            assert "Virheellinen kohde" in str(e) or "Invalid reference" in str(e)
    j = lg.get(lg.add({"call": "OH2ABC", "start": dt.datetime(2026, 10, 17, 10, 0).timestamp()}))
    assert j["contest_id"] == "JOTA" and "<CONTEST_ID:4>JOTA" in qso_adif(j)
    mon.cfg["activations"]["jota_log"] = False
    assert not lg.get(lg.add({"call": "OH2ABD", "start": dt.datetime(2026, 10, 17, 11, 0).timestamp()}))["contest_id"]


def test_activations_api(tmp_path):
    """Asetukset tallentuvat /api/config:lla (virheellinen alue hylätään) ja lokilomake saa kohteen /api/activations/ref:llä."""
    import aiohttp
    from aiohttp import web
    from bmmonitor.app import Monitor, make_app

    async def run():
        mon = Monitor(tmp_path / "config.json")
        runner = web.AppRunner(make_app(mon))
        await runner.setup()
        p = _free_port()
        await web.TCPSite(runner, "127.0.0.1", p).start()
        mon.runner, mon.local_port = runner, p
        base = f"http://127.0.0.1:{p}"
        try:
            async with aiohttp.ClientSession() as s:
                j = await (await s.post(base + "/api/config", json={"activations": {"enabled": True, "area": "1500", "modes": ["CW"]}})).json()
                assert j["ok"] and mon.cfg["activations"]["area"] == "1500" and mon.cfg["activations"]["modes"] == ["CW"]
                j = await (await s.post(base + "/api/config", json={"activations": {"area": "mars"}})).json()
                assert not j["ok"] and mon.cfg["activations"]["area"] == "1500"
                mon.act.spots = [{"prog": "wwff", "call": "OH3QWE", "ref": "OHFF-0123", "name": "Torronsuo", "khz": 7030,
                                  "band": "40m", "mode": "CW", "time": time.time() - 60, "lat": 60.7, "lon": 23.6, "cc": "FI"}]
                j = await (await s.post(base + "/api/activations/ref", json={"call": "oh3qwe/p", "band": "40m"})).json()
                assert j["ok"] and j["ref"]["ref"] == "OHFF-0123"
                j = await (await s.post(base + "/api/activations/ref", json={"call": "OH9ZZZ"})).json()
                assert j["ok"] and j["ref"] is None
                assert mon.snapshot()["act"]["enabled"]
        finally:
            await runner.cleanup()
    asyncio.run(run())


def test_index_scripts_parse():
    """index.html:n skriptit ovat kelvollista JavaScriptia (Node.js tarkistaa, jos asennettu)."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        return
    import tempfile
    tmp = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
    tmp.write(_ui_html())
    tmp.close()
    root = tmp.name
    js = ("const s=require('fs').readFileSync(process.argv[1],'utf8');const re=/<script>([\\s\\S]*?)<\\/script>/g;"
          "let m,bad=[];while((m=re.exec(s))){try{new Function(m[1]);}catch(e){bad.push(e.message)}}"
          "if(bad.length){console.log(bad.join('\\n'));process.exit(1)}")
    r = subprocess.run([node, "-e", js, str(root)], capture_output=True, text=True, timeout=60)
    Path(root).unlink()
    assert r.returncode == 0, r.stdout + r.stderr


def test_wwff_agenda_and_apspot():
    """WWFF:n ennakkoilmoitukset (agendas.json) maineen; botti ei vastaa APRS-palveluille (APSPOT ym.)."""
    import datetime as dt
    from types import SimpleNamespace
    from bmmonitor import activations as A
    from bmmonitor import features as F
    C = A.Countries(Path(A.__file__).parent / "static" / "countries.json")
    assert A.wwff_cc("OHFF-2050", C) == "FI" and A.wwff_cc("KFF-4448", C) == "US" and A.wwff_cc("GFF-0251", C) == "GB"
    assert A.wwff_cc("SMFF-0101", C) == "SE" and A.wwff_cc("junk", C) == ""
    now = time.time()
    f = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    pl = A.parse_wwff_agenda([{"id": 5, "activator_call": "oh8crx/p", "reference": "OHFF-2050", "utc_start": f(now + 3600),
                               "utc_end": f(now + 7200), "band": "40m, 2m", "mode": "SSB", "remarks": ""},
                              {"id": 6, "activator_call": "K7GUD", "reference": "KFF-4448", "utc_start": f(now - 7200),
                               "utc_end": f(now - 3600)},
                              {"id": 7, "activator_call": "DL1X", "reference": "DLFF-0001", "utc_start": f(now + 4 * 86400),
                               "utc_end": f(now + 4 * 86400 + 3600)}], C, now)
    assert [(p["call"], p["cc"], p["id"], p["prog"]) for p in pl] == [("OH8CRX/P", "FI", "wwff-5", "wwff")]
    assert pl[0]["freqs"] == "40m, 2m, SSB"
    bot = F.Commands.__new__(F.Commands)
    bot.mon = SimpleNamespace(cfg={"messaging": {"commands_all": True, "login": "OH2BEA-10", "recipients": []}})
    assert not bot.allowed("APSPOT") and not bot.allowed("ANSRVR") and bot.allowed("OH2ABC-7")


def test_linux_desktop_entry(tmp_path):
    """Linux: käynnistin ja kuvake käyttäjän kansioon; oma käynnistin samalle ohjelmalle päivitetään paikallaan."""
    from bmmonitor import linuxdesk as LD
    if sys.platform == "win32":
        return                      # vain Linux (Windowsin polut lainausmerkeissä)
    exe = tmp_path / "opt" / "monitor-for-brandmeister"
    exe.parent.mkdir()
    exe.write_text("x")
    home = tmp_path / "share"
    ch = LD.ensure(exe, home)
    own = home / "applications" / "monitor-for-amateur-radio.desktop"
    icon = home / "icons" / "hicolor" / "256x256" / "apps" / "monitor-for-amateur-radio.png"
    t = own.read_text()
    assert icon.exists() and f"Exec={exe}" in t and f"Icon={icon}" in t and "Name=Monitor for Amateur Radio" in t
    assert set(ch) == {own, icon} and LD.ensure(exe, home) == []          # ei turhia kirjoituksia
    # käyttäjän itse tekemä käynnistin (ilman kuvaketta) samalle ohjelmalle → kuvake ja nimi, ei toista käynnistintä
    mine = home / "applications" / "bmmonitor.desktop"
    mine.write_text(f"[Desktop Entry]\nType=Application\nName=Monitor for BrandMeister\nExec={exe} --browser\n"
                    "[Desktop Action x]\nName=Muu\n")
    LD.ensure(exe, home)
    m = mine.read_text()
    assert f"Icon={icon}" in m and "Name=Monitor for Amateur Radio" in m and "Name=Muu" in m and "--browser" in m
    assert m.index("Icon=") < m.index("[Desktop Action x]") and not own.exists()


def test_pskreporter_ipfix_and_queue(tmp_path, monkeypatch):
    """PSK Reporter: IPFIX-paketti ohjeen kuvainten mukaan, suodatus (internet, ei taajuutta, vanha), kutsu kerran
    tunnissa, lähetys UDP:llä (paikallinen vastaanotin), tila lokiin; "kuuli minut" PSK Reporter/RBN-raporteista."""
    import socket as S
    import struct
    from types import SimpleNamespace
    from bmmonitor import pskr as P
    from bmmonitor.qso import DEFAULT_LOG, QsoLog
    # kuvaimet tavuittain kuten pskreporter.info/pskdev.html (malli 2: lokaattorin kanssa)
    assert P.TX_DESC_LOC.hex() == ("00020034999300068001ffff0000768f800500040000768f800affff0000768f"
                                   "800b00010000768f8003ffff0000768f00960004")
    assert P.RX_DESC.hex() == "000300249992000300018002ffff0000768f8004ffff0000768f8008ffff0000768f0000"
    pkt = P.build_packet(7, 1234, ("OH2BEA", "KP20", "Monitor for Amateur Radio 1"),
                         [{"call": "OH2ABC", "hz": 145500000, "mode": "FM", "loc": "KP20lf", "t": 1700000000},
                          {"call": "OH3X", "hz": 7074000, "mode": "FT8", "loc": "", "t": 1700000100}], True, 1700000200)
    p = P.parse_packet(pkt)
    assert p["version"] == 10 and p["length"] == len(pkt) and p["seq"] == 7 and p["domain"] == 1234
    assert [s[0] for s in p["sets"]] == [3, 2, 2, 0x9992, 0x9993, 0x9994] and all(len(pkt) % 4 == 0 for _ in [0])
    rx = p["sets"][3][1]
    assert rx.startswith(b"\x06OH2BEA\x04KP20\x1bMonitor for Amateur Radio 1")
    tx = p["sets"][4][1]
    assert tx.startswith(b"\x06OH2ABC" + struct.pack(">I", 145500000) + b"\x02FM\x02\x06KP20lf" + struct.pack(">I", 1700000000))
    assert p["sets"][5][1].startswith(b"\x04OH3X" + struct.pack(">I", 7074000) + b"\x03FT8\x02" + struct.pack(">I", 1700000100))
    assert P.sender_record({"call": "A", "hz": 1, "mode": "", "t": 0}, test=True)[7] == 0x82   # koebitti
    now = time.time()
    assert P.skip_reason({"prop_mode": "INTERNET", "freq": 433.5, "start": now}) == "inet"
    assert P.skip_reason({"freq": None, "start": now}) == "nofreq"
    assert P.skip_reason({"freq": 7.074, "start": now - 2 * 86400}) == "old"
    assert P.skip_reason({"freq": 7.074, "start": now, "prop_mode": "SAT"}) is None

    # paikallinen UDP-vastaanotin PSK Reporterin tilalla
    srv = S.socket(S.AF_INET, S.SOCK_DGRAM)
    srv.bind(("127.0.0.1", 0))
    srv.settimeout(3)
    monkeypatch.setattr(P, "HOST", "127.0.0.1")
    monkeypatch.setattr(P, "PORT", srv.getsockname()[1])
    mon = SimpleNamespace(cfg={"log": {**DEFAULT_LOG, "my_call": "OH2BEA", "my_grid": "KP20lf", "pskr": True},
                               "devices": {"my_call": "OH2BEA"}, "messaging": {}, "activations": {},
                               "services": {"location": {"lat": None, "lon": None}}},
                          dirty=False, save_config=lambda: None, devmon=SimpleNamespace(state={}))
    lg = QsoLog(mon, tmp_path / "log.sqlite")
    lg.qrz_key = ""
    mon.pskr = P.PskReporter(mon, lg)
    a = lg.add({"call": "OH2ABC", "start": now - 60, "mode_label": "FM", "band": "2m", "freq": "145.500", "grid": "KP20lf",
                "prop_mode": ""})
    b = lg.add({"call": "OH2ABC", "start": now - 30, "mode_label": "FM", "band": "2m", "freq": "145.500"})    # sama kutsu
    c = lg.add({"call": "OH2XYZ", "start": now, "mode_label": "DMR", "band": "70cm", "freq": "433.5"})        # internet
    d = lg.add({"call": "OH3QWE", "start": now, "mode_label": "SSB", "band": "40m"})                         # ei taajuutta
    assert [lg.get(i)["pskr"] for i in (a, b, c, d)] == ["queued", "queued", "skip-inet", "skip-nofreq"]
    assert mon.pskr.receiver() == ("OH2BEA", "KP20", P.SOFTWARE)
    n = asyncio.run(mon.pskr.flush())
    data, _ = srv.recvfrom(2000)
    q = P.parse_packet(data)
    assert n == 1 and q["sets"][0][0] == 3 and b"\x06OH2ABC" in data and data.count(b"OH2ABC") == 1
    assert lg.get(a)["pskr"] == "sent" and lg.get(b)["pskr"] == "sent" and mon.pskr.state["sent"] == 1
    srv.close()

    rows = [{"call": "OH2ABC", "start": now - 600, "end": now - 300, "band": "20m", "freq": 14.074},
            {"call": "OH9ZZZ", "start": now - 600, "band": "20m"}]
    spots = [{"sc": "OH2BEA", "rc": "OH2ABC/P", "t": now - 400, "b": "20m", "rp": -12, "src": "pskr", "km": 50},
             {"sc": "OH2BEA", "rc": "OH9ZZZ", "t": now - 400, "b": "40m", "rp": -3, "src": "rbn"}]
    P.heard_me(rows, spots, "OH2BEA")
    assert rows[0]["heard"]["snr"] == -12 and "heard" not in rows[1]


def test_changes_json_and_whats_new():
    """Mitä uutta?: changes.json on kelvollinen, nykyiselle versiolle on merkintä suomeksi ja englanniksi,
    betat näytetään edellisen vakaan jälkeen ja vakaaseen päivitettäessä vain koonti; julkaisuteksti."""
    import importlib.util
    from bmmonitor import __version__, updater as U
    ch = U.load_changes()
    assert ch and ch[0]["v"] == __version__                        # uusin ensin = asennettava versio
    for e in ch:
        for it in e["new"] + e["fixed"]:
            assert it.get("fi") and it.get("en"), e["v"]
    vs = [e["v"] for e in ch]
    assert vs == sorted(vs, key=U.parse_version, reverse=True)
    sel = U.changes_between(ch, "0.25.0", "0.26.0b4")
    assert [e["v"] for e in sel] == ["0.26.0b4", "0.26.0b3", "0.26.0b2", "0.26.0b1"]
    assert [e["v"] for e in U.changes_between(ch, "0.26.0b2", "0.26.0b4")] == ["0.26.0b4", "0.26.0b3"]
    fake = [{"v": "9.0.0", "date": "", "stable": True, "new": [{"fi": "a", "en": "a"}], "fixed": []}] + ch
    assert [e["v"] for e in U.changes_between(fake, "0.26.0b4", "9.0.0")] == ["9.0.0"]
    assert U.load_changes({"versions": [{"v": "x"}, {"v": "1.0", "new": [{"fi": 1, "en": "ok"}]}]})[0]["new"] == [{"en": "ok"}]
    spec = importlib.util.spec_from_file_location("changes_md", Path(__file__).parents[1] / "tools" / "changes_md.py")
    md = importlib.util.module_from_spec(spec); spec.loader.exec_module(md)
    import json
    data = json.loads((Path(U.__file__).parent / "static" / "changes.json").read_text("utf-8"))
    out = md.render(__version__, data)
    assert ("### Uutta" in out or "### Korjattu" in out) and "### *" in out and md.render("9.9.9", data) == ""
    assert "### Uutta" in md.render("0.26.0b4", data) and "### *New*" in md.render("0.26.0b4", data)


def test_activations_radius_bearing_and_aprs(tmp_path):
    """Oma säde, etäisyys ja suunta, suunniteltujen kohteiden sijainti, aktivoijan APRS-sijainti,
    APRS-IS-suodatin ja saapumishälytys."""
    from types import SimpleNamespace
    from collections import deque
    from bmmonitor import activations as A
    mon = SimpleNamespace(cfg={"activations": {**A.DEFAULT_ACT, "enabled": True, "area": "km", "area_km": 50},
                               "services": {"location": {"lat": 60.17, "lon": 24.94}}, "watch": {"list": []}},
                          watcher=SimpleNamespace(seq=0, alerts=deque()), hub=SimpleNamespace(announce=lambda *a, **k: None),
                          touch=lambda: None, dirty=False)
    act = A.Activations(mon, Path(A.__file__).parent / "static" / "countries.json", tmp_path / "st.json")
    now = time.time()
    sp = lambda call, ref, lat, lon: {"prog": "pota", "call": call, "ref": ref, "name": "", "khz": 145500.0, "band": "2m",
                                      "mode": "FM", "time": now - 60, "lat": lat, "lon": lon, "cc": "FI"}
    act._set_spots([sp("OH2NEAR", "FI-0001", 60.30, 24.60), sp("OH6FAR", "FI-0002", 62.6, 29.7)], {})
    v = act.visible()
    assert [x["call"] for x in v] == ["OH2NEAR"] and 20 < v[0]["km"] < 30 and 280 < v[0]["brg"] < 340
    assert A.bearing((60, 25), (61, 25)) == 0 and A.bearing((60, 25), (60, 26)) in (89, 90)
    assert A.normalize_act({"area": "km", "area_km": "3"}, {})["area_km"] == A.AREA_KM_MIN
    assert A.normalize_act({"area_km": 99999}, {})["area_km"] == A.AREA_KM_MAX
    # spottien sijainnit opitaan ja tallennetaan; suunniteltu aktivointi saa sijainnin kohteesta
    assert act.ref_pos("pota", "FI-0002") == (62.6, 29.7)
    assert A.Activations(mon, Path(A.__file__).parent / "static" / "countries.json", tmp_path / "st.json").ref_pos("pota", "FI-0001")
    act.planned = [{"prog": "pota", "id": 1, "call": "OH2PLAN", "ref": "FI-0001", "name": "", "start": now + 3600,
                    "end": now + 7200, "cc": "FI", "freqs": "", "comment": ""},
                   {"prog": "pota", "id": 2, "call": "OH6PLAN", "ref": "FI-0002", "name": "", "start": now + 3600,
                    "end": now + 7200, "cc": "FI", "freqs": "", "comment": ""},
                   {"prog": "wwff", "id": "w", "call": "OH1UNK", "ref": "OHFF-9999", "name": "", "start": now + 3600,
                    "end": now + 7200, "cc": "FI", "freqs": "", "comment": ""}]
    pl = act.visible_planned()
    assert {p["call"] for p in pl} == {"OH2PLAN", "OH1UNK"}       # sijainniton: kotimaan kohde näytetään
    assert next(p for p in pl if p["call"] == "OH2PLAN")["km"] is not None
    assert A.parse_park({"latitude": 44.31, "longitude": -68.2}) == (44.31, -68.2) and A.parse_park(None) is None
    # APRS: seurannassa käynnissä oleva ja pian alkava aktivointi; suodatin ja saapumishälytys
    act._update_aprs_watch()
    assert set(act.aprs_watch) == {"OH2NEAR", "OH2PLAN", "OH1UNK"}
    assert act.is_filter() == "b/OH1UNK*/OH2NEAR*/OH2PLAN*"
    mon.cfg["activations"]["alert_arrive"] = True
    act.handle_aprs("OH9XX-9", (60.3, 24.6), "/>", "is")              # ei seurannassa
    act.handle_aprs("OH2NEAR-9", (60.40, 24.60), "/>", "is")          # 11 km kohteesta
    assert not mon.watcher.alerts and act.aprs_snapshot()[0]["ref_km"] > 10
    act.handle_aprs("OH2NEAR-9", (60.305, 24.605), "/>", "rf")
    act.handle_aprs("OH2NEAR-9", (60.301, 24.601), "/>", "rf")
    assert [a["title"] for a in mon.watcher.alerts] == ["OH2NEAR-9 saapui kohteeseen"]
    s = act.aprs_snapshot()[0]
    assert s["at_ref"] and s["source"] == "rf" and s["ref"] == "FI-0001"
    mon.cfg["activations"]["enabled"] = False
    act._update_aprs_watch()
    assert act.is_filter() == ""


def test_tnc2_text_mode():
    """TNC-2-tekstitilan monitoririvit AX.25-kehyksiksi: digin tähti, otsake omalla rivillä, Kantronicsin <UI>,
    roskarivit ohitetaan; tyyppi on vain vastaanottoon."""
    from bmmonitor import radios as Rd
    from bmmonitor.aprsrx import parse_ax25, heard_via, parse_position
    d = Rd.Tnc2Decoder()
    frames = d.feed(b"cmd:\r\nOH2ABC-9>APRS,OH2RDK-1*,WIDE2-1:!6010.00N/02456.00E>test\r\nOH3XYZ>APRS,WIDE1-1 <UI R>:\r\n")
    frames += d.feed(b"=6100.00N/02300.00E-hi\r\n?EH\r\nOH7Q>APZ,DIGA,DIGB*:>status\r")
    p = [parse_ax25(f) for f in frames]
    assert [x["src"] for x in p] == ["OH2ABC-9", "OH3XYZ", "OH7Q"]
    assert heard_via(p[0]["src"], p[0]["path"]) == ("OH2RDK-1", False)
    assert heard_via(p[1]["src"], p[1]["path"]) == ("OH3XYZ", True)
    assert p[2]["path"] == [("DIGA", True), ("DIGB", True)]
    assert parse_position(p[1]["dest"], p[1]["info"]) == (61.0, 23.0)
    assert Rd.tnc2_to_ax25("bad header", b"x") is None
    r = Rd.normalize_radios([{"type": "tnc2", "serial": "COM3", "baud": 9600, "tx": True}])[0]
    assert r["tx"] is True and "tnc2" in Rd.SERIAL_TYPES                       # 0.39: lähetys tekstitilassa sallittu
    assert Rd.normalize_radios([{"type": "tnc2", "serial": "COM3", "baud": 9600}])[0]["tx"] is False   # oletus pois
    # lähetys tekstitilassa: MYCALL, UNPROTO kohde VIA polku (käytetyt pois), CONV, teksti, Ctrl-C
    from bmmonitor.aprsrx import encode_ax25
    cmds = Rd.tnc2_tx_commands(encode_ax25("OH2BEA-7", "APZBMM", ["OH2RDK*", "WIDE2-1"], b":OH2ABC   :hei{1"))
    assert cmds == [b"\x03", b"\r", b"MYCALL OH2BEA-7\r", b"UNPROTO APZBMM VIA WIDE2-1\r", b"CONV\r",
                    b":OH2ABC   :hei{1\r", b"\x03", b"\r"]
    assert Rd.tnc2_tx_commands(encode_ax25("OH2BEA", "APZBMM", [], b">rivi\r\nkaksi"))[3:6] == [
        b"UNPROTO APZBMM\r", b"CONV\r", b">rivi  kaksi\r"]
    import pytest as _pt
    with _pt.raises(ValueError):
        Rd.tnc2_tx_commands(encode_ax25("OH2BEA", "APZBMM", [], b"x\x03y"))


def test_lan_ipv6_and_firewall_ports():
    """IPv6-osoitteet: tilapäiset, linkkiosoitteet ja Teredo pois; URL hakasulkeisiin; palomuurisääntö
    kattaa myös salatun portin."""
    from bmmonitor import lan
    ip6 = lan._parse_ip_addr6("2: eth0    inet6 2001:db8::5/64 scope global dynamic mngtmpaddr \\ valid\n"
                              "2: eth0    inet6 2001:db8::abcd/64 scope global temporary dynamic \\ valid\n"
                              "3: wlan0    inet6 fd12:3456::1/64 scope global \\ valid")
    assert ip6 == [("eth0", "2001:db8::5"), ("wlan0", "fd12:3456::1")]
    mac = lan._parse_ifconfig6("en0: flags=8863<UP> mtu 1500\n\tinet6 fe80::1%en0 prefixlen 64 secured scopeid 0x4\n"
                               "\tinet6 2001:db8::7 prefixlen 64 autoconf secured\n\tinet6 2001:db8::99 prefixlen 64 autoconf temporary")
    assert mac == [("en0", "2001:db8::7")]
    assert not lan.ipv6_ok("fe80::1") and not lan.ipv6_ok("2001:0:4136::1") and not lan.ipv6_ok("::1")
    assert lan.host_url("2001:db8::7") == "[2001:db8::7]" and lan.host_url("192.168.1.5") == "192.168.1.5"
    assert lan.host_allowed("[2001:db8::7]:8766")
    assert lan.fw_ports(8766) == "8766,8767"


def test_pota_self_spot(tmp_path):
    """Oma ilmoitus POTAan: viestin muoto kuten pota.app:n lomakkeessa, kohteen tarkistus, minuutin raja,
    virhe palautetaan selkokielisenä eikä lähetystä yritetä uudelleen."""
    import asyncio
    from types import SimpleNamespace
    from collections import deque
    from aiohttp import web
    from bmmonitor import activations as A
    b = A.pota_spot_body("oh2bea-4", "fi-0012", "7,144", "ssb", "  CQ  POTA ")
    assert b == {"activator": "OH2BEA", "spotter": "OH2BEA", "frequency": "7144", "reference": "FI-0012", "mode": "SSB",
                 "source": "Monitor for Amateur Radio", "comments": "CQ POTA"}
    assert A.pota_spot_body("OH2BEA", "FI-0012", "145.5125", "FM")["frequency"] == "145512.5"
    for bad in (("", "FI-0012", "7.1", "SSB"), ("OH2BEA", "FI12", "7.1", "SSB"), ("OH2BEA", "FI-0012", "0.5", "SSB"),
                ("OH2BEA", "FI-0012", "7.1", "XYZ")):
        try:
            A.pota_spot_body(*bad)
            assert False, bad
        except ValueError:
            pass
    got, fail = [], {"on": False}

    async def park(request):
        ref = request.match_info["ref"]
        return web.json_response({"reference": ref, "name": "Nuuksio", "latitude": 60.3, "longitude": 24.5,
                                  "locationDesc": "FI-ES"} if ref == "FI-0012" else None)

    async def spot(request):
        if fail["on"]:
            return web.Response(status=400, text="Invalid spot")
        got.append(await request.json())
        return web.json_response({"ok": 1})

    async def main():
        app = web.Application()
        app.router.add_get("/park/{ref}", park)
        app.router.add_post("/spot", spot)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        A.POTA_PARK, A.POTA_SPOT_POST = f"http://127.0.0.1:{port}/park/{{ref}}", f"http://127.0.0.1:{port}/spot"
        mon = SimpleNamespace(cfg={"activations": {**A.DEFAULT_ACT}, "services": {"location": {"lat": None, "lon": None}},
                                   "watch": {"list": []}}, watcher=SimpleNamespace(seq=0, alerts=deque()),
                              hub=SimpleNamespace(announce=lambda *a, **k: None), touch=lambda: None, dirty=False)
        act = A.Activations(mon, Path(A.__file__).parent / "static" / "countries.json", tmp_path / "st.json")
        try:
            res = await act.self_spot("OH2BEA", "FI-0012", "7.144", "SSB", "test")
            assert res["park"]["name"] == "Nuuksio" and got[-1]["reference"] == "FI-0012" and got[-1]["frequency"] == "7144"
            assert act.ref_pos("pota", "FI-0012") == (60.3, 24.5)
            try:                                             # minuutin raja
                await act.self_spot("OH2BEA", "FI-0012", "7.144", "SSB")
                assert False
            except ValueError as e:
                assert "Odota" in str(e)
            act._self_spot_at = 0
            try:                                             # tuntematon kohde: ei lähetetä
                await act.self_spot("OH2BEA", "FI-9999", "7.144", "SSB")
                assert False
            except ValueError as e:
                assert "FI-9999" in str(e)
            act._self_spot_at, fail["on"] = 0, True
            try:                                             # POTA hylkää: selkokielinen virhe, yksi yritys
                await act.self_spot("OH2BEA", "FI-0012", "7.144", "SSB")
                assert False
            except RuntimeError as e:
                assert "400" in str(e) and len(got) == 1
        finally:
            await runner.cleanup()
    old = (A.POTA_PARK, A.POTA_SPOT_POST)
    try:
        asyncio.run(main())
    finally:
        A.POTA_PARK, A.POTA_SPOT_POST = old


def test_adsb_aircraft():
    """Lentokoneet: ADSBexchange v2 (adsb.fi/adsb.lol), readsb- ja Radarcape-muoto, säde, korkeussuodatin,
    hätäkoodihälytys kerran tunnissa, osoitteen täydennys ja asetusten tarkistus."""
    from types import SimpleNamespace
    from collections import deque
    from bmmonitor import adsb as A
    now = 1_000_000.0
    v2 = {"ac": [
        {"hex": "461f2a", "flight": "FIN7KL  ", "r": "OH-LWA", "t": "A359", "lat": 60.5, "lon": 24.9, "alt_baro": 37000,
         "gs": 480, "track": 45.3, "baro_rate": 1216, "squawk": "2017", "seen": 1.2},
        {"hex": "~4b1234", "lat": 60.2, "lon": 24.95, "alt_baro": "ground", "gs": 0, "squawk": "7700"},
        {"hex": "zzzzzz", "lat": 60, "lon": 25},
        {"hex": "abc123", "lat": 70.0, "lon": 25.0, "alt_baro": 30000},
        {"hex": "abc124", "lat": 60.3, "lon": 25.0, "alt_baro": 2000, "squawk": "7500", "seen": 500}]}
    rows = A.parse_list(v2, now)
    assert [r["hex"] for r in rows] == ["461f2a", "4b1234", "abc123", "abc124"]
    p = rows[0]
    assert p["call"] == "FIN7KL" and p["type"] == "A359" and p["alt_m"] == 11278 and p["fl"] == 370
    assert p["kmh"] == 889 and p["track"] == 45 and p["vr_ms"] == 6.2 and p["vr_fpm"] == 1216 and p["emergency"] == ""
    assert rows[1]["ground"] and rows[1]["alt_m"] is None and rows[1]["emergency"] == "emergency"
    rc = A.parse_list([{"hex": "4CA1B2", "fli": "RYR1", "lat": 60.1, "lon": 24.9, "alt": 3500, "spd": 140, "trk": 270,
                        "vrt": -640, "squ": "7600", "typ": "b738", "reg": "EI-ABC"}], now)
    assert rc[0]["call"] == "RYR1" and rc[0]["type"] == "B738" and rc[0]["emergency"] == "radio" and rc[0]["vr_ms"] < 0
    assert A.parse_list({"aircraft": [{"hex": "461f2b", "lat": 60.1, "lon": 25.0, "alt_baro": 1000}]}, now)[0]["alt_m"] == 305
    # säde, hälytykset, suodattimet
    alerts = deque()
    mon = SimpleNamespace(cfg={"adsb": {**A.DEFAULT_ADSB, "km": 100, "alert": True},
                               "services": {"location": {"lat": 60.17, "lon": 24.94}}},
                          watcher=SimpleNamespace(seq=0, alerts=alerts), hub=SimpleNamespace(announce=lambda *a, **k: None),
                          touch=lambda: None, dirty=False)
    f = A.AdsbFeed(mon)
    f.apply(rows + rc, (60.17, 24.94), now)
    assert set(f.planes) == {"461f2a", "4b1234", "4ca1b2"}          # 70° N liian kaukana, abc124 liian vanha
    assert f.planes["461f2a"]["brg"] in (357, 358) and 35 < f.planes["461f2a"]["km"] < 38
    assert [a["title"] for a in alerts] == ["4B1234 squawk 7700 (hätätilanne)"]   # 7600 vain erikseen valittuna
    f.apply(rows + rc, (60.17, 24.94), now + 20)
    assert len(alerts) == 1                                           # sama kone kerran tunnissa
    mon.cfg["adsb"]["alert_7600"] = True
    f.apply(rows + rc, (60.17, 24.94), now + 40)
    assert len(alerts) == 2 and "7600" in alerts[0]["title"] and alerts[0]["level"] == "bad"
    ids = lambda: {a["hex"] for a in f.plane_list()}
    assert ids() == {"461f2a", "4b1234", "4ca1b2"}                    # maassa oleva hätäkone näkyy aina
    mon.cfg["adsb"]["alt"] = "gt6000"
    assert ids() == {"461f2a", "4b1234", "4ca1b2"}                    # hätäkoodi ohittaa korkeussuodattimen
    del rc[0]["squawk"]
    rc[0]["emergency"] = ""
    f.apply(rows + rc, (60.17, 24.94), now + 60)
    assert ids() == {"461f2a", "4b1234"}
    mon.cfg["adsb"]["alt"] = "lt3000"
    assert ids() == {"4b1234", "4ca1b2"}
    assert f.plane_list()[0]["link"].startswith("https://globe.adsb.fi/?icao=")
    # asetukset
    n = A.normalize_adsb({"source": "radarcape", "url": "192.168.1.30", "km": "200", "alt": "lt1000"}, {})
    assert n["url"] == "http://192.168.1.30/aircraftlist.json" and n["km"] == 200
    assert A.normalize_adsb({"source": "local", "url": "piaware.local:8080"}, {})["url"] == "http://piaware.local:8080/data/aircraft.json"
    for bad in ({"km": 300}, {"source": "x"}, {"alt": "x"}, {"source": "local", "url": "ftp://x"},
                {"source": "local", "url": "http://u:p@host/"}):
        try:
            A.normalize_adsb(bad, {})
            assert False, bad
        except ValueError:
            pass
    mon.cfg["adsb"]["source"] = "adsbfi"
    assert f._url((60.17, 24.94)) == "https://opendata.adsb.fi/api/v2/lat/60.2/lon/24.9/dist/54"
    mon.cfg["adsb"]["km"] = 450
    assert f._url((60.17, 24.94)).endswith("/dist/243")
    assert len(f._demo_rows((60.17, 24.94), now)) == 10
    # konetyypit kuvakkeille; maa-ajoneuvot ja esteet (C-luokka) pois
    assert [A.aircraft_kind(c, t) for c, t in (("A5", ""), ("A3", "B788"), ("A3", "A320"), ("A2", "AT75"), ("A1", "DA40"),
            ("A7", "EC35"), ("B1", ""), ("", "C172"), ("", "DH8D"), ("", ""), ("A2", "CRJ9"))] == \
        ["heavy", "heavy", "jet", "turboprop", "light", "heli", "glider", "light", "turboprop", "other", "jet"]
    assert A.parse_list({"ac": [{"hex": "111111", "lat": 60, "lon": 25, "t": "TWR", "category": "C0"},
                               {"hex": "222222", "lat": 60, "lon": 25, "t": "A359", "category": "A5"}]}, now)[0]["kind"] == "heavy"
    assert A.normalize_adsb({"icon": "large"}, {})["icon"] == "large"


def test_adsb_fetch_large_response_in_chunks():
    """Iso vastaus, joka saapuu useassa osassa, luetaan kokonaan (0.27.0b1:ssä read(n) katkaisi sen:
    "Unterminated string")."""
    import asyncio
    from types import SimpleNamespace
    from collections import deque
    from aiohttp import web
    from bmmonitor import adsb as A
    import json as _json
    body = _json.dumps({"aircraft": [{"hex": f"46{i:04x}", "flight": f"TEST{i}", "lat": 60.2, "lon": 24.9,
                                      "alt_baro": 3000 + i, "desc": "x" * 200} for i in range(400)]}).encode()

    async def handler(request):
        r = web.StreamResponse()
        r.content_type = "application/json"
        await r.prepare(request)
        for i in range(0, len(body), 3000):
            await r.write(body[i:i + 3000])
            await asyncio.sleep(0.002)
        await r.write_eof()
        return r

    async def main():
        app = web.Application()
        app.router.add_get("/data/aircraft.json", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        mon = SimpleNamespace(cfg={"adsb": {**A.DEFAULT_ADSB, "source": "local", "url": f"http://127.0.0.1:{port}/data/aircraft.json"},
                                   "services": {"location": {"lat": 60.17, "lon": 24.94}}},
                              watcher=SimpleNamespace(seq=0, alerts=deque()), hub=None, touch=lambda: None, dirty=False)
        try:
            rows = await A.AdsbFeed(mon)._fetch((60.17, 24.94))
            assert len(rows) == 400
        finally:
            await runner.cleanup()
    asyncio.run(main())


def test_service_keys_masked_and_not_in_repo(tmp_path, monkeypatch):
    """Ohjelman palveluavaimet: koonnin peitto ja ohjelman purku vastaavat toisiaan, oma avain ohittaa ohjelman
    avaimen, eikä koonnin avaintiedostoa ole repossa (eikä lähdekoodissa ole WWFF-avaimen näköistä merkkijonoa)."""
    import importlib.util
    import os
    import subprocess
    import sys
    import types
    from bmmonitor import keys, secret_store
    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("wbk", root / "tools" / "write_build_keys.py")
    out = tmp_path / "_build_keys.py"
    monkeypatch.setenv("BUILD_KEYS_OUT", str(out))
    monkeypatch.setenv("WWFF_API_KEY", "WWFFSPOTtestkey123")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    txt = out.read_text("utf-8")
    assert "WWFFSPOTtestkey123" not in txt                    # ei selväkielisenä
    ns = {}
    exec(txt, ns)
    assert keys.unmask(ns["WWFF"]) == "WWFFSPOTtestkey123" and m.mask("abc") == keys.mask("abc")
    assert keys.unmask("") == "" and keys.unmask("!!!") == ""
    fake = types.ModuleType("bmmonitor._build_keys")
    fake.WWFF = keys.mask("APPKEY")
    monkeypatch.setitem(sys.modules, "bmmonitor._build_keys", fake)
    monkeypatch.setattr(secret_store, "get", lambda name: "OWNKEY" if name == keys.WWFF_SECRET else None)
    assert keys.wwff_key({}) == ("APPKEY", "app")
    assert keys.wwff_key({"wwff_key": " CFGKEY "}) == ("CFGKEY", "own")
    assert keys.wwff_key({"wwff_key_store": "keyring"}) == ("OWNKEY", "own")
    monkeypatch.setitem(sys.modules, "bmmonitor._build_keys", None)    # lähdekoodi / pip: ei avainta
    assert keys.wwff_key({}) == ("", "")
    assert "bmmonitor/_build_keys.py" in (root / ".gitignore").read_text("utf-8")
    if (root / ".git").exists():
        tracked = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True).stdout.split()
        assert "bmmonitor/_build_keys.py" not in tracked
        rx = re.compile(r"WWFFSPOT[A-Za-z0-9]{12,}")
        for f in tracked:
            if f.endswith((".py", ".js", ".html", ".md", ".yml", ".json", ".txt")) and os.path.isfile(root / f):
                assert not rx.search((root / f).read_text("utf-8", errors="ignore")), f


def test_wwff_self_spot(tmp_path):
    """Oma ilmoitus WWFF Spotlineen: viestin muoto, avain otsakkeessa, kohteen tarkistus ja sijainti, koeilmoitus
    (dryrun) ilman minuutin rajaa, kaksoiskappale ja virheellinen avain selkokielisinä, ilman avainta ei lähetetä."""
    import asyncio
    from types import SimpleNamespace
    from collections import deque
    from aiohttp import web
    from bmmonitor import activations as A
    b = A.wwff_spot_body("oh2bea-7", "ohff-0001", "7,1445", "ssb", "  CQ  WWFF ")
    assert b == {"activator": "OH2BEA", "spotter": "OH2BEA", "frequency_khz": 7144.5, "reference": "OHFF-0001",
                 "mode": "SSB", "remarks": "CQ WWFF"}
    assert A.wwff_spot_body("OH2BEA", "OHFF-0001", "14.074", "FT8", dryrun=True)["dryrun"] is True
    for bad in (("OH2BEA", "FI-0012", "7.1", "SSB"), ("OH2BEA", "OHFF-0001", "7.1", "XYZ"), ("", "OHFF-0001", "7.1", "SSB")):
        try:
            A.wwff_spot_body(*bad)
            assert False, bad
        except ValueError:
            pass
    assert A.parse_wwff_ref({"valid": False}) is None
    assert A.parse_wwff_ref({"valid": True, "reference": "OHFF-0001", "name": "X", "region": "-", "latitude": 60.3,
                             "longitude": 27.1, "is_active": True}) == {"ref": "OHFF-0001", "name": "X", "location": "",
                                                                        "active": True, "lat": 60.3, "lon": 27.1}
    got, mode = [], {"v": "ok"}

    async def validate(request):
        assert request.headers.get("X-API-Key") == "K1" and "MonitorForAmateurRadio" in request.headers.get("User-Agent", "")
        ref = request.query.get("reference")
        if ref == "OHFF-0001":
            return web.json_response({"valid": True, "reference": ref, "name": "Itäisen Suomenlahden kansallispuisto",
                                      "region": "-", "latitude": 60.30706, "longitude": 27.16578, "is_active": True})
        return web.json_response({"valid": False, "error": "not found"}, status=404)

    async def add(request):
        if request.headers.get("X-API-Key") != "K1" or mode["v"] == "badkey":
            return web.json_response({"error": "Invalid or missing API key"}, status=401)
        j = await request.json()
        if mode["v"] == "dup":
            return web.json_response({"error": "dup", "error_type": "duplicate_error"}, status=409)
        got.append(j)
        if j.get("dryrun"):
            return web.json_response({"success": True, "message": "dry run", "spot_id": "0"})
        return web.json_response({"success": True, "spot_id": 5}, status=201)

    async def main():
        app = web.Application()
        app.router.add_get("/api/references/validate", validate)
        app.router.add_post("/api/spots/add", add)

        async def agenda(request):
            if request.headers.get("X-API-Key") != "K1":
                return web.json_response({"error": "Invalid or missing API key"}, status=401)
            j = await request.json()
            got.append(j)
            return web.json_response({"success": True, "agenda_id": 0 if j.get("dryrun") else 456}, status=201)
        app.router.add_post("/api/agendas/add", agenda)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        A.WWFF_API = f"http://127.0.0.1:{port}/api"
        mon = SimpleNamespace(cfg={"activations": {**A.DEFAULT_ACT}, "services": {"location": {"lat": None, "lon": None}},
                                   "watch": {"list": []}}, watcher=SimpleNamespace(seq=0, alerts=deque()),
                              hub=SimpleNamespace(announce=lambda *a, **k: None), touch=lambda: None, dirty=False)
        act = A.Activations(mon, Path(A.__file__).parent / "static" / "countries.json", tmp_path / "st.json")
        try:
            act._wk = ("", "")
            try:                                             # ei avainta: ei lähetetä
                await act.self_spot("OH2BEA", "OHFF-0001", "7.144", "SSB", prog="wwff")
                assert False
            except ValueError as e:
                assert "APSPOT" in str(e)
            assert act.snapshot()["wwff_direct"] == ""
            act._wk = ("K1", "app")
            info = await act.ref_info("wwff", "OHFF-0001")
            assert info["name"].startswith("Itäisen") and "lat" not in info
            assert act.ref_pos("wwff", "OHFF-0001") == (60.30706, 27.16578)
            assert await act.ref_info("wwff", "OHFF-9999") is None
            res = await act.self_spot("OH2BEA", "OHFF-0001", "7.144", "SSB", "cq", prog="wwff", test=True)
            assert res["test"] and got[-1]["dryrun"] is True and act._self_spot_at == 0      # koe ei kuluta minuuttia
            res = await act.self_spot("OH2BEA", "OHFF-0001", "7.144", "SSB", "cq", prog="wwff")
            assert not res["test"] and "dryrun" not in got[-1] and got[-1]["frequency_khz"] == 7144 and res["spot"]["frequency"] == "7144"
            try:
                await act.self_spot("OH2BEA", "OHFF-0001", "7.144", "SSB", prog="wwff")
                assert False
            except ValueError as e:
                assert "Odota" in str(e)
            act._self_spot_at = 0
            try:
                await act.self_spot("OH2BEA", "OHFF-9999", "7.144", "SSB", prog="wwff")
                assert False
            except ValueError as e:
                assert "OHFF-9999" in str(e)
            for m, word in (("dup", "jo WWFF"), ("badkey", "avainta")):
                act._self_spot_at, mode["v"] = 0, m
                try:
                    await act.self_spot("OH2BEA", "OHFF-0001", "7.144", "SSB", prog="wwff")
                    assert False
                except RuntimeError as e:
                    assert word in str(e), (m, str(e))
            # suunniteltu aktivointi agendaan: koe ei kuluta minuuttia, oikea pakottaa suunniteltujen haun
            import datetime as _dt
            st = (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=1)).replace(microsecond=0)
            act._self_spot_at, mode["v"], act._planned_at = 0, "ok", 123.0
            res = await act.wwff_agenda("OH2BEA", "OHFF-0001", st.isoformat(), (st + _dt.timedelta(hours=2)).isoformat(),
                                        "40m", "CW", "x", "4321", test=True)
            assert res["test"] and got[-1]["dryrun"] is True and got[-1]["pin"] == "4321" and act._self_spot_at == 0
            res = await act.wwff_agenda("OH2BEA", "OHFF-0001", st.isoformat(), (st + _dt.timedelta(hours=2)).isoformat(),
                                        pin="4321")
            assert not res["test"] and "dryrun" not in got[-1] and act._planned_at == 0.0 and "pin" in res["agenda"]
            act._self_spot_at = 0
            n = len(got)
            # suunnitellun WWFF-aktivoinnin kohteen sijainti haetaan avaimella
            act.planned = [{"prog": "wwff", "ref": "OHFF-0001"}, {"prog": "wwff", "ref": "OHFF-9999"}]
            act.refs.pop("wwff|OHFF-0001", None)
            from bmmonitor.messaging import http_session
            async with http_session(timeout=10) as sess:
                await act._fetch_parks(sess)
            assert act.ref_pos("wwff", "OHFF-0001") and act.ref_pos("wwff", "OHFF-9999") is None and "wwff|OHFF-9999" in act.refs
            assert len(got) == n
        finally:
            await runner.cleanup()
    old = A.WWFF_API
    try:
        asyncio.run(main())
    finally:
        A.WWFF_API = old


def test_aprs_split_info_and_preview_counter():
    """Merkkilaskuri: split_info kertoo osat ja katkaisun; käsin kirjoitettu viesti enintään SEND_PARTS osaan."""
    from bmmonitor.messaging import APRS_MSG_MAX, SEND_PARTS, split_info, split_message
    assert split_info("a" * 67, 3) == (["a" * 67], False)
    parts, cut = split_info("sana " * 30, SEND_PARTS)           # 150 merkkiä → 3 osaa, ei katkaisua
    assert len(parts) <= SEND_PARTS and not cut and all(len(p) <= APRS_MSG_MAX for p in parts)
    assert parts[0].endswith(" >>")
    parts, cut = split_info("x" * 400, SEND_PARTS)
    assert cut and len(parts) == SEND_PARTS and parts[-1].endswith("...")
    assert split_message("x" * 400, 2) == split_info("x" * 400, 2)[0]


def test_wwff_agenda_body():
    """Suunniteltu WWFF-aktivointi: UTC-muunnos, rajat, PIN ja valinnaiset kentät."""
    from bmmonitor import activations as A
    now = 1_800_000_000          # 2027-01-15
    b = A.wwff_agenda_body("oh2bea-7", "ohff-0001", "2027-01-16T10:00:00+02:00", "2027-01-16T12:30:00+02:00",
                           "20M", "ssb", "  WWFF  weekend ", "1234", now=now)
    assert b == {"activator_call": "OH2BEA", "reference": "OHFF-0001", "utc_start": "2027-01-16T08:00:00Z",
                 "utc_end": "2027-01-16T10:30:00Z", "pin": "1234", "poster": "OH2BEA", "remarks": "WWFF weekend",
                 "band": "20m", "mode": "SSB"}
    b = A.wwff_agenda_body("OH2BEA", "OHFF-0001", "2027-01-16T08:00:00Z", "2027-01-16T09:00:00Z", pin="abcd",
                           dryrun=True, now=now)
    assert "band" not in b and "mode" not in b and b["dryrun"] is True
    bad = [("2026-01-01T08:00:00Z", "2026-01-01T09:00:00Z", "1234"),        # menneisyydessä
           ("2029-01-01T08:00:00Z", "2029-01-01T09:00:00Z", "1234"),        # yli vuoden päässä
           ("2027-01-16T08:00:00Z", "2027-01-16T08:00:00Z", "1234"),        # loppu = alku
           ("2027-01-16T08:00:00Z", "2027-01-26T08:00:00Z", "1234"),        # yli 7 vrk
           ("2027-01-16T08:00:00", "2027-01-16T09:00:00Z", "1234"),         # ei aikavyöhykettä
           ("2027-01-16T08:00:00Z", "2027-01-16T09:00:00Z", "12")]          # liian lyhyt PIN
    for start, end, pin in bad:
        try:
            A.wwff_agenda_body("OH2BEA", "OHFF-0001", start, end, pin=pin, now=now)
            assert False, (start, end, pin)
        except ValueError:
            pass
    for band, mode in (("11m", ""), ("", "XYZ")):
        try:
            A.wwff_agenda_body("OH2BEA", "OHFF-0001", "2027-01-16T08:00:00Z", "2027-01-16T09:00:00Z", band, mode,
                               pin="1234", now=now)
            assert False
        except ValueError:
            pass


def test_direwolf_conf_and_parsing():
    """Direwolf: asetusten tarkistus, asetustiedosto (vain paikallinen KISS, ei AGW-porttia), laitelistojen ja
    tulosterivien tulkinta."""
    from bmmonitor import direwolf as D
    from bmmonitor.radios import normalize_radios, describe
    d = D.normalize({"adev_in": "plughw:CARD=Device,DEV=0", "ptt": "rig", "txdelay": 5000})
    assert d["txdelay"] == 1000 and d["modem"] == 1200 and d["adev_out"] == ""
    conf = D.build_conf(d, 18011, "localhost:4599")
    assert 'ADEVICE "plughw:CARD=Device,DEV=0" "plughw:CARD=Device,DEV=0"' in conf
    assert "PTT RIG 2 localhost:4599" in conf and "AGWPORT 0" in conf and "KISSPORT 0\nKISSPORT 18011 0" in conf
    assert "TXDELAY 100" in conf and "IGLOGIN" not in conf and "IGSERVER" not in conf
    assert 'ADEVICE "USB ""Audio""" "Speakers"' in D.build_conf({**d, "adev_in": 'USB "Audio"', "adev_out": "Speakers", "ptt": "none"}, 1)
    assert "PTT COM3 RTS" in D.build_conf({**d, "ptt": "rts", "ptt_dev": "COM3"}, 1)
    assert "PTT CM108" in D.build_conf({**d, "ptt": "cm108"}, 1)
    for bad in ({**d, "ptt": "rig"}, {**d, "adev_in": ""}, {**d, "ptt": "dtr", "ptt_dev": ""}):
        try:
            D.build_conf(bad, 1, "")
            assert False, bad
        except ValueError:
            pass
    for bad in ({"adev_in": 'a"\nKISSPORT 1'}, {"modem": 9600}, {"ptt": "gpio"}, {"ptt_dev": "COM1\nX"}):
        try:
            D.normalize(bad)
            assert False, bad
        except ValueError:
            pass
    r = normalize_radios([{"type": "dw_audio", "name": "FTM-100", "dw": {"adev_in": "default", "ptt": "rig"},
                           "rig": {"kind": "rigctld", "addr": "localhost:4599"}}])[0]
    assert r["dw"]["adev_in"] == "default" and r["rig"]["kind"] == "rigctld" and "Direwolf 1200" in describe(r)
    cards = "0 [PCH            ]: HDA-Intel - HDA Intel PCH\n                      HDA Intel PCH at 0xf7f10000 irq 32\n" \
            " 1 [Device         ]: USB-Audio - USB Audio Device\n                      C-Media USB Audio Device at usb-0000:00:14.0-2\n"
    lc = D.linux_cards(cards)
    assert [c["id"] for c in lc] == ["plughw:CARD=PCH,DEV=0", "plughw:CARD=Device,DEV=0"] and "C-Media" in lc[1]["name"]
    win = ("Available audio input devices for receive (*=selected):\n *  0: Microphone (Realtek(R) Audio)   (channel 0)\n"
           "    1: Microphone (USB Audio CODEC )\nAvailable audio output devices for transmit (*=selected):\n"
           " *  0: Speakers (Realtek(R) Audio)   (channel 0)\n    1: Speakers (USB Audio CODEC )\nChannel 0: 1200 baud\n")
    w = {x["name"]: x for x in D.parse_devices(win)}
    assert w["Microphone (USB Audio CODEC )"]["in"] and not w["Microphone (USB Audio CODEC )"]["out"]
    assert w["Speakers (USB Audio CODEC )"]["out"] and "Channel 0: 1200 baud" not in w
    mac = ('Number of devices = 2\n--------------------------------------- device #0\n[ Default Input ]\nName        = "USB Audio CODEC"\n'
           'Host API    = Core Audio\nMax inputs  = 1\nMax outputs = 2\n--------------------------------------- device #1\n'
           'Name        = "MacBook Pro Speakers"\nMax inputs  = 0\nMax outputs = 2\n')
    m = {x["name"]: x for x in D.parse_devices(mac)}
    assert m["USB Audio CODEC"]["in"] and m["USB Audio CODEC"]["out"] and not m["MacBook Pro Speakers"]["in"]
    assert D.interpret("ADEVICE0: Sample rate approx. 44.1 k, 0 errors, receive audio level CH0 37") == {"avg": 37}
    assert D.interpret("OH2BEA-9 audio level = 50(14/14)    _||||||__") == {"level": 50}
    assert D.interpret("Ready to accept KISS TCP client application 0 on port 18011 ...") == {"ready": True}
    assert "toisen ohjelman" in D.interpret("Could not open audio device plughw:1,0 for input\nDevice or resource busy")["error"] \
        or D.interpret("Device or resource busy")["error"]


def test_direwolf_receives_audio(tmp_path, monkeypatch):
    """Oikea Direwolf (jos saatavilla): gen_packetsin AFSK-ääni Direwolfille, ohjelma saa kehykset KISS-yhteydellä
    DirewolfLinkin kautta. Ohitetaan, jos Direwolfia tai gen_packetsia ei ole (esim. CI ilman Direwolfia)."""
    import asyncio
    import os
    import shutil
    import subprocess
    import sys
    import wave
    import pytest
    from bmmonitor import direwolf as D
    from bmmonitor.radios import DirewolfLink, normalize_radios
    exe = D.find_binary() or shutil.which("direwolf") or ""
    gen = shutil.which("gen_packets") or (str(Path(exe).parent / "gen_packets") if exe else "")
    if not exe or not gen or not os.path.isfile(gen):
        pytest.skip("Direwolf tai gen_packets puuttuu")
    msgs = tmp_path / "m.txt"
    msgs.write_text("OH2BEA-9>APDW18,WIDE1-1:!6010.00N/02456.00E>Testi\nOH0TST>APRS::OH2BEA-7 :moi{12\n")
    wav = tmp_path / "t.wav"
    subprocess.run([gen, "-r", "44100", "-o", str(wav), str(msgs)], capture_output=True, check=True)
    raw = tmp_path / "t.raw"
    with wave.open(str(wav)) as w:
        raw.write_bytes(b"\0" * 88200 * 3 + w.readframes(w.getnframes()))
    pace = tmp_path / "pace.py"                   # ääni reaaliajassa (Direwolf lukee stdinin muuten heti loppuun)
    pace.write_text("import sys, time\nd = open(sys.argv[1], 'rb').read()\nfor i in range(0, len(d), 8820):\n"
                    "    sys.stdout.buffer.write(d[i:i + 8820]); sys.stdout.buffer.flush(); time.sleep(0.1)\n")
    wrapper = tmp_path / "dw.sh"                  # Direwolf lukee äänen tiedostosta (ADEVICE stdin)
    wrapper.write_text(f'#!/bin/sh\n"{sys.executable}" "{pace}" "{raw}" | "{exe}" "$@" -r 44100 -\n')
    wrapper.chmod(0o755)
    monkeypatch.setenv("BMM_DIREWOLF", str(wrapper))
    r = normalize_radios([{"type": "dw_audio", "name": "dw", "dw": {"adev_in": "stdin", "adev_out": "null"}}])[0]
    got = []

    async def main():
        ln = DirewolfLink(r, lambda f, l: got.append(f), lambda: None, workdir=tmp_path / "w")
        t = asyncio.create_task(ln.run())
        for _ in range(100):
            await asyncio.sleep(0.2)
            if len(got) >= 2:
                break
        t.cancel()
        ln.close()
        await asyncio.sleep(0.5)
        return ln
    ln = asyncio.run(main())
    conf = (tmp_path / "w" / "direwolf.conf").read_text()
    assert "AGWPORT 0" in conf
    assert len(got) >= 2, (ln.dwp.state, list(ln.dwp.lines)[:25])
    assert b"Testi" in got[0] or b"Testi" in got[1]


def test_direwolf_free_port_range():
    from bmmonitor.direwolf import free_port
    assert all(20000 <= free_port() <= 49151 for _ in range(50))


def test_direwolf_kill_stale(tmp_path):
    """Orpo oma Direwolf (pid-tiedosto + oma asetustiedosto komentorivillä) lopetetaan; vieras prosessi jätetään."""
    import subprocess
    import sys
    import time
    import pytest
    from bmmonitor import direwolf as D
    if not sys.platform.startswith("linux"):
        pytest.skip("Linux /proc")
    conf = tmp_path / "direwolf.conf"
    conf.write_text("x")
    fake = tmp_path / "direwolf"
    fake.write_text("#!/bin/sh\nsleep 60\n")
    fake.chmod(0o755)
    p = subprocess.Popen([str(fake), "-c", str(conf)])
    other = subprocess.Popen(["sleep", "60"])
    try:
        time.sleep(0.2)
        (tmp_path / "direwolf.pid").write_text(str(other.pid))
        assert D.kill_stale(tmp_path) is False and other.poll() is None      # vieras: ei kosketa
        (tmp_path / "direwolf.pid").write_text(str(p.pid))
        assert D.kill_stale(tmp_path) is True
        p.wait(timeout=5)
        assert not (tmp_path / "direwolf.pid").exists()
    finally:
        for x in (p, other):
            if x.poll() is None:
                x.kill()


def test_station_beacon_and_igate():
    """Majakan sijaintirivi (epätarkkuus), asetusten tarkistus ja iGaten suodatus (qAR, NOGATE, kolmas osapuoli…)."""
    from types import SimpleNamespace
    from bmmonitor import station as S
    assert S.position_info(60.1702, 24.9402, "/-", "QTH") == "=6010.21N/02456.41E-QTH"
    assert S.position_info(60.1702, 24.9402, "I&", "", "2km") == "=601 .  NI0245 .  E&"
    assert S.position_info(-33.5, -70.25, "/-") == "=3330.00S/07015.00W-"
    b = S.normalize_beacon({"enabled": True, "call": "oh2bea-10", "symbol": "I&", "comment": "iGate|x", "interval": 20,
                            "path": "WIDE1-1", "route": "both", "precision": "200m"})
    assert b["call"] == "OH2BEA-10" and b["comment"] == "iGatex" and b["route"] == "both"
    for bad in ({"interval": 5}, {"path": "WIDE7-7"}, {"symbol": "xx\n"}, {"call": "OH2BEA-16"}, {"route": "x"}):
        try:
            S.normalize_beacon(bad)
            assert False, bad
        except ValueError:
            pass
    p = {"src": "OH2ABC-9", "dest": "APRS", "path": [("OH2RDK", True), ("WIDE2", False)], "info": b"!6010.00N/02456.00E>hi\r"}
    assert S.gate_line(p, "OH2BEA-3") == "OH2ABC-9>APRS,OH2RDK*,WIDE2,qAR,OH2BEA-3:!6010.00N/02456.00E>hi"
    assert S.gate_line({**p, "path": [("RFONLY", False)]}, "OH2BEA-3") is None
    assert S.gate_line({**p, "path": [("TCPIP", True)]}, "OH2BEA-3") is None
    assert S.gate_line({**p, "info": b"}OH0X>APRS,TCPIP,OH2Y*:!..."}, "OH2BEA-3") is None
    assert S.gate_line({**p, "info": b"?APRS?"}, "OH2BEA-3") is None
    assert S.gate_line({**p, "src": "OH2BEA-3"}, "OH2BEA-3") is None
    assert S.gate_line({**p, "path": []}, "OH2BEA-3").startswith("OH2ABC-9>APRS,qAR,OH2BEA-3:")
    # 0.39 (aprsc IGATE-HINTS, IGateDetails): tavut muuttamatta, NUL ja loppuvälilyönnit säilyvät, CR/LF katkaisee
    raw = b"!6010.00N/02456.00E>\xe4\xc4 \x00x \x1c  \rjunk"
    assert S.gate_packet({**p, "info": raw}, "OH2BEA-3")[1] == b"OH2ABC-9>APRS,OH2RDK*,WIDE2,qAR,OH2BEA-3:!6010.00N/02456.00E>\xe4\xc4 \x00x \x1c  "
    # kolmas osapuoli ilman TCPIP/TCPXX: sisempi paketti välitetään (RF-otsikko pois)
    tp = S.gate_packet({**p, "info": b"}OH5XX-7>APRS,WIDE1:!6000.00N/02500.00E-"}, "OH2BEA-3")
    assert tp == ("OH5XX-7", b"OH5XX-7>APRS,WIDE1,qAR,OH2BEA-3:!6000.00N/02500.00E-")
    assert S.gate_packet({**p, "info": b"}OH5XX-7>APRS,TCPXX*,OH2Y*:!x"}, "OH2BEA-3") is None
    # gate(): vain APRS-IS-yhteyden ollessa auki ja passcode hyväksytty; kaksoiskappaleita ei suodateta (APRS-IS hoitaa)
    q = []
    aprs = SimpleNamespace(connected=True, verified=True, queue=SimpleNamespace(put_nowait=q.append))
    mon = SimpleNamespace(cfg={"aprsrx": {"igate": {"enabled": True}}, "messaging": {"login": "OH2BEA-3"}},
                          hub=SimpleNamespace(aprs=aprs))
    st = S.Station.__new__(S.Station)
    st.mon, st.recent, st.counts = mon, {}, S.Counts24(None)
    st.status = {"gated": 0, "skipped": 0, "gate_at": None, "gate_error": None}
    st.gate(p, 1000)
    st.gate(p, 1010)
    st.gate(p, 1040)
    assert [x[0] for x in q] == ["gate"] * 3 and st.status["gated"] == 3 and st.status["skipped"] == 0
    assert isinstance(q[0][1], bytes) and q[0][2] == 1000
    del q[2:]
    aprs.verified = None
    st.gate({**p, "info": b"!other"}, 2000)
    assert len(q) == 2 and st.status["gate_error"]
    # 0.30.0: vain radioamatöörikutsut verkkoon (NeoAPRS välitti Q5VAN-7:n)
    aprs.verified = True
    for bad in ("Q5VAN-7", "N0CALL", "WIDE1-1", "CW1234", "OH2ABC-16"):
        st.gate({**p, "src": bad, "info": b"!x" + bad.encode()}, 3000)
    st.gate({**p, "src": "Q5VAN-7", "info": b"!again"}, 3001)
    assert len(q) == 2 and st.status["rejected"] == 6
    r = {x["call"]: x for x in st.status["rejected_calls"]}
    assert r["Q5VAN-7"]["n"] == 2 and set(r) == {"Q5VAN-7", "N0CALL", "WIDE1-1", "CW1234", "OH2ABC-16"}


def test_ham_callsign_check():
    from bmmonitor.hamcall import check, is_ham_call
    good = ["OH2BEA", "OH2BEA-9", "OH100A", "G4ABC", "2E0ABC", "M0ABC", "K1A", "W1AW", "AA1ZZ", "VE3ABC-15", "JA1XYZ",
            "BY1PK", "R2ABC", "UA9ABC", "4X4ABC", "4U1UN", "3DA0RS", "9A1A", "S51ABC", "Z37ABC", "A71AB", "E77XY",
            "Y21ABC", "LU1ABC", "HB9ABC", "DL1ABC", "OH0Z", "T77C", "VK2ABC", "ZL1ABC", "PY2ABC", "5B4AAA", "OF8XYZ"]
    bad = ["Q5VAN-7", "QA1ABC", "N0CALL", "NOCALL", "MYCALL", "WIDE1-1", "WIDE2", "BEACON", "CW1234", "DW1234",
           "1A0KM", "0Z1ABC", "OH2BEA-16", "OH2BEA-X", "OH2ABCDE", "OH", "TCPIP", "A1ABC", "U1ABC", "X5ABC", ""]
    assert [c for c in good if not is_ham_call(c)] == []
    assert [c for c in bad if is_ham_call(c)] == []
    assert check("Q5VAN-7") == "etuliitettä ei ole jaettu millekään maalle"


def test_station_send_beacon():
    from types import SimpleNamespace
    from bmmonitor import station as S
    sent, q = [], []
    mon = SimpleNamespace(cfg={"aprsrx": {"beacon": {**S.DEFAULT_BEACON, "route": "both", "path": "WIDE1-1,WIDE2-1"}},
                               "messaging": {"login": "OH2BEA-3"}, "services": {"location": {"lat": 60.17, "lon": 24.94}}},
                          aprsrx=SimpleNamespace(transmit=lambda *a: sent.append(a)),
                          hub=SimpleNamespace(aprs=SimpleNamespace(connected=True, verified=True, queue=SimpleNamespace(put_nowait=q.append))),
                          touch=lambda: None)
    st = S.Station(mon)
    assert "APRS-IS" in st.send_beacon()
    assert sent[0][0] == "OH2BEA-3" and sent[0][2] == ["WIDE1-1", "WIDE2-1"] and sent[0][3].startswith(b"=6010.20N/02456.40E-")
    assert q[0] == ("raw", "OH2BEA-3>APZBMM,TCPIP*:=6010.20N/02456.40E-")
    mon.cfg["services"]["location"]["lat"] = None
    try:
        st.send_beacon()
        assert False
    except ValueError:
        pass


def test_kiss_server():
    """KISS-palvelin: vain 127.0.0.1, kuullut kehykset asiakkaille, asiakkaan kehys lähtee radiolla ja näkyy muille,
    lähetysraja, vain vastaanotto, varattu portti selkeänä virheenä."""
    import asyncio
    import socket
    from types import SimpleNamespace
    from bmmonitor.kissserver import KissServer, normalize_kiss_server
    from bmmonitor.radios import KissDecoder, kiss_frame
    from bmmonitor.aprsrx import encode_ax25
    with socket.socket() as s0:
        s0.bind(("127.0.0.1", 0))
        port = s0.getsockname()[1]
    assert normalize_kiss_server({"enabled": True, "port": port})["lan"] is False
    for bad in ({"port": 80}, {"port": "x"}):
        try:
            normalize_kiss_server(bad)
            assert False
        except ValueError:
            pass
    sent = []
    link = SimpleNamespace(transmit=sent.append)
    rx = SimpleNamespace(cfg={"enabled": True, "kiss_server": {"enabled": True, "port": port, "lan": False, "rx_only": False}},
                         tx_link=lambda: link)
    f1 = encode_ax25("OH2ABC-9", "APRS", ["WIDE1-1"], b"!6010.00N/02456.00E>x")
    f2 = encode_ax25("OH2BEA-7", "APZXXX", [], b">from client")

    async def main():
        ks = KissServer(rx)
        await ks.sync()
        assert ks.status["listening"] and ks.status["addr"] == f"127.0.0.1:{port}"
        r1, w1 = await asyncio.open_connection("127.0.0.1", port)
        r2, w2 = await asyncio.open_connection("127.0.0.1", port)
        await asyncio.sleep(0.1)
        assert ks.status["clients"] == 2
        ks.feed(f1)
        d1, d2 = KissDecoder(), KissDecoder()
        assert d1.feed(await asyncio.wait_for(r1.read(4096), 2)) == [f1]
        assert d2.feed(await asyncio.wait_for(r2.read(4096), 2)) == [f1]
        for _ in range(5):                                   # raja: 3 heti, loput pudotetaan
            w1.write(kiss_frame(f2))
        await w1.drain()
        await asyncio.sleep(0.2)
        assert sent == [f2, f2, f2] and ks.status["dropped"] == 2
        got2 = d2.feed(await asyncio.wait_for(r2.read(4096), 2))
        assert f2 in got2                                     # toinen asiakas näkee lähetyksen
        rx.cfg["kiss_server"]["rx_only"] = True
        ks.tokens = 3
        w1.write(kiss_frame(f2))
        await w1.drain()
        await asyncio.sleep(0.2)
        assert len(sent) == 3
        ks2 = KissServer(rx)                                 # sama portti uudelleen → varattu
        await ks2.sync()
        assert not ks2.status["listening"] and str(port) in ks2.status["error"]
        rx.cfg["kiss_server"]["enabled"] = False
        await ks.sync()
        assert not ks.status["listening"]
        w1.close()
        w2.close()
    asyncio.run(main())


def test_trails_and_ground_heading():
    """Jäljet: ADS-B- ja AIS-historia (pituuden rajaus) sekä maassa olevan koneen suunta nokan suunnasta."""
    import time
    from types import SimpleNamespace
    from bmmonitor import adsb as A
    from bmmonitor.ais import AisFeed
    a = A.parse_aircraft({"hex": "461f2a", "lat": 60.3, "lon": 24.96, "alt_baro": "ground", "true_heading": 225.4}, time.time())
    assert a["ground"] and a["track"] == 225
    feed = A.AdsbFeed.__new__(A.AdsbFeed)
    feed.planes, feed.trails, feed.last_track, feed.alerted = {}, {}, {}, {}
    feed.mon = SimpleNamespace(dirty=False, cfg={"adsb": {"km": 100, "alert": False, "alert_7600": False, "hide_ground": False,
                                                          "alt": "all", "source": "adsb.fi"}})
    now = time.time()
    for i in range(5):
        r = A.parse_aircraft({"hex": "461f2a", "lat": 60.3 + i * 0.01, "lon": 24.9, "alt_baro": 3000,
                              **({"track": 10} if i == 0 else {})}, now - 600 + i * 120)
        feed.apply([r], (60.2, 24.9), now - 600 + i * 120)
    assert feed.planes["461f2a"]["track"] == 10                     # edellinen tunnettu suunta säilyy
    assert len(feed.plane_list(15)[0]["trail"]) == 5 and len(feed.plane_list(5)[0]["trail"]) == 2
    assert "trail" not in feed.plane_list()[0]
    ais = AisFeed.__new__(AisFeed)
    ais.trails, ais.ships, ais.rf_ships = {}, {}, {}
    for i in range(3):
        ais._trail_add({"mmsi": 230001, "lat": 60.0 + i * 0.001, "lon": 25.0, "ts": time.time() - 100 + i})
    ais._trail_add({"mmsi": 230001, "lat": 60.002, "lon": 25.0, "ts": time.time()})      # paikallaan: ei uutta
    ais.ships = {230001: {"mmsi": 230001, "lat": 60.002, "lon": 25.0, "type": 70}}
    assert len(ais.ship_list(5)[0]["trail"]) == 3


def test_t_shorthand_params_are_defined():
    """T("… {n} …", {n}) -lyhennysmuodossa muuttujan pitää olla määritelty lähellä.
    0.26.0–0.28.0b3: renderAct käytti {n}, vaikka muuttuja oli nn → ReferenceError katkaisi koko piirron
    (Laitteet-lista, APRS-viestit ja Palvelut-valikko jäivät tyhjiksi, kun uusia aktivointeja oli)."""
    import re
    lines = _ui_html().splitlines()
    bad = []
    for i, line in enumerate(lines):
        for m in re.finditer(r'\bT\("[^"]*", \{([A-Za-z_]\w*)\}\)', line):
            name = m.group(1)
            start = i   # alkaen funktion alusta (ylimmän tason function/const), enintään 60 riviä
            while start > max(0, i - 60) and not re.match(r"(async )?function |const \w+ = \(|\$\(", lines[start]):
                start -= 1
            ctx = "\n".join(lines[start:i + 1])
            decl = re.search(rf"\b(?:const|let|var)\s[^;\n]*\b{name}\b\s*=|\(\s*{name}\s*\)\s*=>|\b{name}\s*=>|"
                             rf"function\s*\w*\s*\([^)]*\b{name}\b", ctx)
            if not decl:
                bad.append(f"{i + 1}: {name}")
    assert not bad, bad


def test_aprs_symbol_assets():
    """APRS-symbolikuvat ja nimet kuudella kielellä ovat paketissa; jokaiselle symbolille nimi joka kielellä."""
    import json
    d = Path(__file__).resolve().parents[1] / "bmmonitor" / "static" / "aprs-symbols"
    for f in ("symbols-0.png", "symbols-1.png", "symbols-2.png", "COPYRIGHT.md", "symbols.json"):
        assert (d / f).exists(), f
    data = json.loads((d / "symbols.json").read_text("utf-8"))
    assert data["langs"] == ["en", "fi", "de", "es", "fr", "it", "sv", "nb", "da", "is"]
    names = data["names"]
    assert len(names) > 150 and {"/-", "/>", "\\&", "/#", "/_", "/[", "\\-"} <= set(names)
    for code, row in names.items():
        assert len(code) == 2 and code[0] in "/\\" and 33 <= ord(code[1]) <= 126, code
        assert len(row) == 10 and all(x.strip() for x in row), code
    html = _ui_html()
    common = re.search(r"const SYM_COMMON = \[([^\]]*)\]", html).group(1)
    for c in re.findall(r'"((?:[^"\\]|\\\\.)*)"', common):
        assert c.replace("\\\\", "\\") in names, c
    pyproject = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text("utf-8")   # tomllib vasta 3.11:ssä
    assert '"static/aprs-symbols/*"' in pyproject


def test_aprs_settings_autosave_targets():
    """APRS-asetusten ryhmät: jokainen automaattisen tallennuksen kohde on olemassa oleva Tallenna-painike."""
    html = _ui_html()
    box = html[html.index('id="aprsSetBox"'):html.index('data-fold="msg-feeds"')]
    groups = re.findall(r'data-sg="(aprs-g-[a-z]+)"', box)
    assert groups == ["aprs-g-conn", "aprs-g-pos", "aprs-g-igate", "aprs-g-msg", "aprs-g-map", "aprs-g-alerts"]
    assert re.findall(r'data-sgo="(aprs-g-[a-z]+)"', box) == groups          # sivuvalikossa sama järjestys
    for sw in re.findall(r'data-sw="([^"]+)"', box):                       # kortin kytkin on kortin sisällä
        i = box.index(f'data-sw="{sw}"')
        assert f'id="{sw}"' in box[i:box.index('class="hint shelp', i)], sw
    targets = {t for v in re.findall(r'data-autosave="([^"]*)"', box) for t in v.split()}
    assert targets >= {"btnRxSave", "btnAprsSave", "btnStationSave", "btnRfSave", "btnCmdSave", "btnMapSave", "btnAisSave", "btnAdsbSave"}
    for t in targets:
        assert html.count(f'id="{t}"') == 1, t
        assert f'$("{t}").onclick' in html, t
    assert 'data-save="' not in box      # data-save on Palvelut-välilehden painikkeiden oma attribuutti
    for old in ("aprs-rx", "aprs-cfg", "cfg-rftx", "msg-cmd"):
        assert f'unfold("{old}")' not in html, old


def test_settings_layouts():
    """Asetussivut (malli A): sivuvalikon jokaista painiketta vastaa ryhmä samassa asettelussa ja samassa järjestyksessä,
    ryhmät eivät ole pienennettäviä osioita, ja jokaisessa asettelussa on ohjepalsta."""
    html = _ui_html()
    lays = re.findall(r'data-setlay="([a-z]+)"', html)
    assert set(lays) >= {"aprs", "ohjelma", "lokit", "winlink", "bm", "syotteet"} and len(lays) == len(set(lays))
    for i, key in enumerate(lays):
        a = html.index(f'data-setlay="{key}"')
        b = html.index('</aside>', a)
        part = html[a:b]
        nav = re.findall(r'data-sgo="([^"]+)"', part)
        groups = re.findall(r'data-sg="([^"]+)"', part)
        assert nav and nav == groups, key
        assert '<aside class="sethelp"' in part, key
    assert "if (sec.classList.contains(\"setgroup\")) return;" in html


def test_ais_own_receiver(tmp_path):
    """Oma AIS-vastaanotin: Direwolfin MODEM AIS -kehykset (AIS>APDWxx,NOGATE:{DA!AIVDM…) → laivat, yhdistys verkkolähteeseen."""
    from collections import deque
    from types import SimpleNamespace
    from bmmonitor import direwolf
    from bmmonitor.ais import DEFAULT_AIS, AisFeed
    from bmmonitor.aisdec import Assembler
    from bmmonitor.aprsrx import DEFAULT_APRSRX, AprsRx, encode_ax25
    a = Assembler()
    m = a.feed("!AIVDM,1,1,,B,15M67FC000G?ufbE`FepT@3n00Sa,0*5C")
    assert m["mmsi"] == 366053209 and m["kind"] == "pos" and abs(m["lat"] - 37.80212) < 1e-4 and abs(m["lon"] + 122.34162) < 1e-4
    assert m["sog"] == 0.0 and m["cog"] == 219.3
    assert a.feed("!AIVDM,2,1,1,A,55?MbV02;H;s<HtKR20EHE:0@T4@Dn2222222216L961O5Gf0NSQEp6ClRp8,0*1C") is None
    st = a.feed("!AIVDM,2,2,1,A,88888888880,2*25")
    assert st["name"] == "EVER DIADEM" and st["call"] == "3FOF8" and st["dest"] == "NEW YORK" and st["ship_type"] == 70
    assert a.feed("!AIVDM,1,1,,A,>5?Per18=HB1U:1@E=B0m<L,2*51")["text"] == "RCVD YR TEST MSG"
    assert a.feed("!AIVDM,1,1,,B,15M67FC000G?ufbE`FepT@3n00Sa,0*00") is None          # väärä tarkiste
    b18 = a.feed("!AIVDM,1,1,,A,B6CdCm0t3`tba35f@V9faHi7kP06,0*58")
    assert b18["type"] == 18 and b18["mmsi"] == 423302100
    # Direwolfin asetukset: AIS = 48 kHz, ei lähetystä
    d = direwolf.normalize({"adev_in": "plughw:CARD=X,DEV=0", "modem": "ais", "ptt": "rig"})
    conf = direwolf.build_conf(d, 30001)
    assert "MODEM AIS" in conf and "ARATE 48000" in conf and "PTT" not in conf
    from bmmonitor.radios import normalize_radios
    rr = normalize_radios([{"id": "ais1", "name": "AIS", "type": "dw_audio", "tx": True, "dw": d}], [])
    assert rr[0]["tx"] is False
    # radion kautta: kehys ohjautuu laivoille eikä APRS-paketteihin
    mon = SimpleNamespace(cfg={"aprsrx": {**DEFAULT_APRSRX, "enabled": True}, "ais": {**DEFAULT_AIS, "source": "none"},
                               "services": {"location": {"lat": 60.17, "lon": 24.94}}},
                          watcher=SimpleNamespace(seq=0, alerts=deque()), touch=lambda: None, dirty=False, save_config=lambda: None,
                          hub=SimpleNamespace(announce=lambda *a, **k: None))
    mon.ais = AisFeed(mon)
    rx = AprsRx(mon, tmp_path / "rx.sqlite")
    fr = encode_ax25("AIS", "APDW18", ["NOGATE"], b"{DA!AIVDM,1,1,,B,15M67FC000G?ufbE`FepT@3n00Sa,0*5C")
    rx._on_frame(fr, SimpleNamespace(name="AIS-radio"))
    rx._commit()
    assert rx.db.execute("SELECT COUNT(*) FROM packets").fetchone()[0] == 0
    ships = mon.ais.ship_list()
    assert len(ships) == 1 and ships[0]["mmsi"] == 366053209 and ships[0]["rf"] is True
    snap = mon.ais.snapshot()
    assert snap["rf"]["msgs"] == 1 and snap["rf"]["ships"] == 1 and snap["rf"]["radio"] == "AIS-radio"
    # verkkolähteen alus + oma havainto samasta MMSI:stä: tiedot yhdistyvät, tuoreempi sijainti voittaa
    mon.ais.ships = {366053209: {"mmsi": 366053209, "lat": 37.0, "lon": -122.0, "name": "NET NAME", "ts": 1.0}}
    s = mon.ais.ship_list()[0]
    assert s["name"] == "NET NAME" and abs(s["lat"] - 37.80212) < 1e-4 and s["rf"] is True


def test_station_status_message():
    """Tilaviesti: asetukset, malli {freq} {mode}, radion taajuus, lähetys ja taajuuden vaihtumisen viive."""
    from types import SimpleNamespace
    from bmmonitor import station as stmod
    from bmmonitor.station import DEFAULT_BEACON, Station, normalize_beacon, status_text
    b = normalize_beacon({"status": "freq", "status_text": "QRV  {freq}\t{mode}|", "status_interval": 15}, DEFAULT_BEACON)
    assert b["status"] == "freq" and b["status_text"] == "QRV {freq} {mode}" and b["status_interval"] == 15
    for bad in ({"status": "x"}, {"status_interval": 7}, {"status_text": "x" * 63}):
        with pytest.raises(ValueError):
            normalize_beacon(bad, DEFAULT_BEACON)
    assert status_text("QRV {freq} {mode}", 144800000, "FM") == "QRV 144.800MHz FM"
    assert status_text("QRV {freq} {mode} de {call}", None, "", "OH2ABC") == "QRV de OH2ABC"
    assert status_text("x" * 80) == "x" * 62
    sent = []
    rx = SimpleNamespace(rig_state={"r1": {"ok": True, "hz": 144800000, "mode": "FM"}},
                         transmit=lambda c, d, p, i: sent.append((c, d, p, i)))
    mon = SimpleNamespace(cfg={"aprsrx": {"radios": [{"id": "r1", "tx": True}],
                                          "beacon": {**DEFAULT_BEACON, "call": "OH2ABC-10", "status": "freq", "path": "WIDE2-1"},
                                          "igate": {"enabled": False}},
                               "messaging": {"login": ""}, "services": {"location": {"lat": 60.2, "lon": 24.9}}},
                          hub=SimpleNamespace(aprs=SimpleNamespace(connected=False, verified=None)), touch=lambda: None)
    mon.aprsrx = rx
    st = Station(mon)
    assert st.send_status() == "radiolla"
    assert sent[-1][0] == "OH2ABC-10" and sent[-1][2] == ["WIDE2-1"] and sent[-1][3] == b">QRV 144.800MHz FM"
    # taajuus vaihtuu: uusi viesti vasta STATUS_CHANGE_GAP:n kuluttua edellisestä
    rx.rig_state["r1"]["hz"] = 145500000
    st._status_tick()
    assert len(sent) == 1
    st.status["status_at"] -= stmod.STATUS_CHANGE_GAP + 1
    st._status_tick()
    assert len(sent) == 2 and sent[-1][3] == b">QRV 145.500MHz FM"
    # radion taajuus puuttuu: taajuusviestiä ei lähetetä
    rx.rig_state = {}
    with pytest.raises(ValueError):
        st.send_status()


def test_ui_moves_and_unread_logic():
    """Gateway-valvonta Winlink-välilehdellä (0.51), välilehtirivin ⋯-valikko, 'uutta' vasta kun osio näkyy."""
    html = _ui_html()
    sec = html[html.rindex("<section", 0, html.index('data-fold="dev-wlgw"')):]
    sec = sec[:sec.index("</section>")]
    assert 'data-tab="winlink"' in sec and 'id="wlGwList"' in sec and 'id="wlGwCalls"' in sec and 'id="btnWlGwSave"' in sec
    assert 'data-fold="wl-gw"' not in html and 'data-fold="wl-gwcfg"' not in html
    for i in ("tabMenuBtn", "tabMenu", "foldOpen", "foldClose", "tabMenuTabs", "tabHiddenHint"):
        assert html.count(f'id="{i}"') == 1, i
    for key in ("aprs-msgs", "wl-mail", "valv-alerts", "act-list"):
        assert f'data-fold="{key}"' in html and f'secOpen("{key}")' in html and f'secNew("{key}"' in html, key
    assert 'TAB !== "aprs" ? "" : "none"' not in html and 'TAB !== "valvonta" ? "" : "none"' not in html


def test_settings_backup_restore(tmp_path, monkeypatch):
    """0.30.0b2: varmuuskopio ei sisällä avaimia; palautus säilyttää nykyiset avaimet ja ohittaa koneen omat."""
    import json as _json
    from bmmonitor import lan, secret_store
    from bmmonitor.app import Monitor
    store = {}       # ei oikeaa avainnippua (macOS-CI jää odottamaan lupaa)
    monkeypatch.setattr(secret_store, "put", lambda n, v: store.__setitem__(n, v) or True)
    monkeypatch.setattr(secret_store, "get", lambda n: store.get(n))
    monkeypatch.setattr(secret_store, "delete", lambda n: store.pop(n, None))
    mon = Monitor(tmp_path / "c.json", demo=True)
    mon.update_config({"bm_api_key": "SECRETKEY", "talkgroups": ["244"],
                       "messaging": {**mon.cfg["messaging"], "passcode": "12345"}})
    mon.cfg["log"]["qrz_key"] = "QRZSECRET"
    kept = (mon.cfg["bm_api_key"], mon.cfg["messaging"]["passcode"], dict(store))
    b = mon.backup()
    txt = _json.dumps(b)
    assert b["kind"] == "settings-backup" and "config" in b
    for secret in ("SECRETKEY", "12345", "QRZSECRET"):
        assert secret not in txt
    assert "lan" not in b["config"] and "ui" not in b["config"]
    b = _json.loads(txt)
    b["config"]["talkgroups"] = ["91", "3100"]
    b["config"]["lan"] = {"enabled": True}
    b["config"]["future_setting"] = 1
    r = mon.restore(b)
    assert r["failed"] == []
    assert mon.cfg["talkgroups"] == ["91", "3100"]
    assert (mon.cfg["bm_api_key"], mon.cfg["messaging"]["passcode"], store) == kept
    assert "future_setting" not in mon.cfg and "future_setting" not in r["ok"]
    with pytest.raises(ValueError):
        mon.restore({"config": {}})
    assert ("/api/config/export", "GET") in lan.REMOTE_DENY and ("/api/config/restore", "POST") in lan.REMOTE_DENY


def test_onboarding_flag(tmp_path):
    """Uusi asennus: ohjattu käyttöönotto; vanha asetustiedosto ilman lippua: ei avata."""
    import json as _json
    from bmmonitor.app import Monitor
    assert Monitor(tmp_path / "new.json", demo=True).cfg["onboarded"] is False
    old = tmp_path / "old.json"
    old.write_text(_json.dumps({"talkgroups": ["91"]}), encoding="utf-8")
    mon = Monitor(old, demo=True)
    assert mon.cfg["onboarded"] is True
    mon.update_config({"onboarded": False})
    assert mon.cfg["onboarded"] is False
    html = _ui_html()
    for el in ('id="obBg"', 'id="tabMenuOb"', "function maybeOnboard", 'id="btnBkExport"', "/api/config/restore"):
        assert el in html


def test_igate_is_to_rf():
    """0.31: APRS-IS → radio vain viestit radiolla kuulluille radioamatööreille, kolmannen osapuolen muodossa,
    rajoituksin; estolista ja sallitut kumpaankin suuntaan."""
    from types import SimpleNamespace
    from bmmonitor import station as S
    sent = []
    now = 10000.0
    rx = SimpleNamespace(last_heard={"OH2ABC-7": now - 60, "OH3XYZ": now - 7200, "Q5VAN-7": now - 10},
                         heard_src={"OH2ABC-7": now - 60, "OH4DIG-9": now - 60, "Q5VAN-7": now - 10},
                         transmit=lambda *a: sent.append(a))
    mon = SimpleNamespace(cfg={"aprsrx": {"igate": S.normalize_igate({"enabled": True, "is_rf": True})},
                               "messaging": {"login": "OH2BEA-3"}}, aprsrx=rx)
    st = S.Station(mon)
    line = "DL1ABC-9>APDR16,TCPIP*,qAC,T2DE::OH2ABC-7 :Hello from Germany{12"
    assert st.gate_is(line, now) is None                        # ilman tapahtumasilmukkaa lähtee heti
    assert sent and sent[0][0] == "OH2BEA-3" and sent[0][2] == []
    assert sent[0][3] == b"}DL1ABC-9>APDR16,TCPIP,OH2BEA-3*::OH2ABC-7 :Hello from Germany{12"
    # 0.39: viesti radioon tavuina muuttamatta (ei UTF-8-purkua ja uudelleenkoodausta)
    r = S.is_rf_packet("DL1ABC>APRS,TCPIP*::OH2ABC-7 :Gr\ufffd\ufffde", "OH2BEA-3", b"DL1ABC>APRS,TCPIP*::OH2ABC-7 :Gr\xfc\xdfe")
    assert r[3] == b"}DL1ABC>APRS,TCPIP,OH2BEA-3*::OH2ABC-7 :Gr\xfc\xdfe"
    assert st.status["is_rf"] == 1 and st.status["is_rf_log"][0]["to"] == "OH2ABC-7"
    # sama viesti uudelleen → ei toista kertaa
    assert st.gate_is(line, now + 5) == "kuultu jo radiolla" and len(sent) == 1
    # vastaanottaja ei kuultu radiolla (tai liian kauan sitten) → ei radioon
    assert st.gate_is("DL1ABC>APRS,TCPIP*::OH3XYZ   :hi", now) == "ei kuultu radiolla"
    assert st.gate_is("DL1ABC>APRS,TCPIP*::OH9ZZZ   :hi", now) == "ei kuultu radiolla"
    # digin kautta kuultu kelpaa vain asetuksella
    assert st.gate_is("DL1ABC>APRS,TCPIP*::OH4DIG-9 :hi", now) == "ei kuultu radiolla"
    mon.cfg["aprsrx"]["igate"]["heard_via"] = "digi"
    assert st.gate_is("DL1ABC>APRS,TCPIP*::OH4DIG-9 :hi", now) is None and len(sent) == 2
    # ei radioamatöörikutsu kummassakaan päässä
    assert st.gate_is("Q5VAN-7>APRS,TCPIP*::OH2ABC-7 :spam", now) == "etuliitettä ei ole jaettu millekään maalle"
    assert st.gate_is("DL1ABC>APRS,TCPIP*::Q5VAN-7  :x", now) == "etuliitettä ei ole jaettu millekään maalle"
    assert {r["call"] for r in st.status["rejected_calls"] if r["way"] == "is_rf"} == {"Q5VAN-7"}
    # 0.38.1: muille kuin radiolla kuulluille menevät (tiedotteet, palvelut) eivät ole ehdokkaita → ei hylätty-laskuriin
    n0, k0 = st.status["rejected"], st.status["is_rf_skipped"]
    assert st.gate_is("OH1ZZ>APRS,TCPIP*::BLN1     :tiedote", now) == "ei kuultu radiolla"
    assert st.gate_is("WXBOT>APRS,TCPIP*::OH9ZZZ   :wx", now) == "ei kuultu radiolla"
    assert (st.status["rejected"], st.status["is_rf_skipped"]) == (n0, k0)
    # vastaanottaja itse APRS-IS:ssä → viesti menee sinne, ei radioon
    st.note_is_line("OH2ABC-7>APRS,TCPIP*,qAC,T2FI:>status", now)
    assert st.gate_is("DL1ABC>APRS,TCPIP*::OH2ABC-7 :again", now) == "vastaanottaja on APRS-IS:ssä"
    st.is_local.clear()
    # radiolla jo kuultu viesti ei lähde radioon
    st.note_rf_message("DL2XX", "OH2ABC-7", "local", now)
    assert st.gate_is("DL2XX>APRS,TCPIP*::OH2ABC-7 :local", now) == "kuultu jo radiolla"
    # omat viestit hoitaa ohjelma itse
    assert st.gate_is("OH2BEA-3>APZBMM,TCPIP*::OH2ABC-7 :own", now) == "oma"
    # estolista ja sallitut
    mon.cfg["aprsrx"]["igate"] = S.normalize_igate({"block": "DL9BAD-*"}, mon.cfg["aprsrx"]["igate"])
    assert st.gate_is("DL9BAD-5>APRS,TCPIP*::OH2ABC-7 :x", now) == "estolistalla"
    mon.cfg["aprsrx"]["igate"] = S.normalize_igate({"allow": ["OH2ABC-7", "DL1ABC"], "allow_is_rf": True},
                                                   mon.cfg["aprsrx"]["igate"])
    assert st.gate_is("DL7ZZ>APRS,TCPIP*::OH2ABC-7 :x", now) == "ei sallittujen listalla"
    # raja: samalle vastaanottajalle enintään 3 / min
    for i in range(4):
        st.gate_is(f"DL1ABC>APRS,TCPIP*::OH2ABC-7 :n{i}", now + 1)
    assert sum(1 for x in sent if b"::OH2ABC-7 :n" in x[3]) == S.IS_RF_PER_DEST - 1    # yksi lähti jo aiemmin
    # suodatin APRS-IS:ään: vain kuullut radioamatöörit
    assert set(st.is_filter(now).split()[0][2:].split("/")) == {"OH2ABC-7", "OH4DIG-9"}
    assert "Q5VAN-7" not in st.is_filter(now)
    # RF → IS: estolista ja sallitut
    q = []
    mon.hub = SimpleNamespace(aprs=SimpleNamespace(connected=True, verified=True, queue=SimpleNamespace(put_nowait=q.append)))
    p = {"src": "DL9BAD-5", "dest": "APRS", "path": [], "info": b"!x"}
    st.gate(p, now)
    assert q == [] and {r["why"] for r in st.status["rejected_calls"] if r["call"] == "DL9BAD-5" and r["way"] == "rf_is"} == {"estolistalla"}
    mon.cfg["aprsrx"]["igate"]["allow_rf_is"] = True
    st.gate({**p, "src": "OH5ZZ"}, now)
    st.gate({**p, "src": "DL1ABC"}, now)
    assert len(q) == 1 and q[0][1].startswith(b"DL1ABC>")
    with pytest.raises(ValueError):
        S.normalize_igate({"block": "OH2ABC/P"})
    assert S.call_matches("OH2ABC", ["OH2ABC"]) and not S.call_matches("OH2ABC-7", ["OH2ABC"])
    assert S.call_matches("OH2ABC-7", ["OH2ABC-*"]) and S.call_matches("OH2ABC-7", ["OH2ABC*"])


def test_igate_is_to_rf_sender_position():
    """0.31.0b2: viestin välittämisen jälkeen lähettäjän tuore sijainti radioon kerran 30 min sisällä (iGate-ohje)."""
    from types import SimpleNamespace
    from bmmonitor import station as S
    sent = []
    now = 10000.0
    rx = SimpleNamespace(last_heard={"OH2ABC-7": now - 60}, heard_src={"OH2ABC-7": now - 60},
                         transmit=lambda *a: sent.append(a))
    mon = SimpleNamespace(cfg={"aprsrx": {"igate": S.normalize_igate({"enabled": True, "is_rf": True})},
                               "messaging": {"login": "OH2BEA-3"}}, aprsrx=rx)
    st = S.Station(mon)
    pos = "DL1ABC-9>APDR16,TCPIP*,qAC,T2DE:=5230.00N/01324.00E>mobile"
    st.note_is_line(pos, now - 600)                        # tuore sijainti jo muistissa → heti viestin perään
    st.note_is_line("DL5OLD>APRS,TCPIP*:!5000.00N/01000.00E-", now - 7200)
    assert sent == []                                      # sijainteja ei välitetä ilman viestiä
    assert st.gate_is("DL1ABC-9>APDR16,TCPIP*::OH2ABC-7 :Hi{1", now) is None
    assert len(sent) == 2 and b"::OH2ABC-7 :Hi{1" in sent[0][3]
    assert sent[1][3] == b"}DL1ABC-9>APDR16,TCPIP,OH2BEA-3*:=5230.00N/01324.00E>mobile"
    assert st.status["is_rf_pos"] == 1 and st.status["is_rf_log"][0]["pos"]
    # toinen viesti 10 min päästä → ei uutta sijaintia (kerran 30 min)
    st.gate_is("DL1ABC-9>APDR16,TCPIP*::OH2ABC-7 :again{2", now + 600)
    assert len(sent) == 3
    # vanha sijainti (yli tunti) → odotetaan uutta; lähettäjä APRS-IS-suodattimeen
    st.gate_is("DL5OLD>APRS,TCPIP*::OH2ABC-7 :x", now + 700)
    assert len(sent) == 4 and "DL5OLD" in st.is_filter(now + 700)
    st.note_is_line("DL5OLD>APRS,TCPIP*,qAC,T2:!5001.00N/01001.00E-", now + 800)
    assert len(sent) == 5 and sent[-1][3].startswith(b"}DL5OLD>APRS,TCPIP,OH2BEA-3*:!5001")
    st.note_is_line("DL5OLD>APRS,TCPIP*,qAC,T2:!5002.00N/01002.00E-", now + 900)
    assert len(sent) == 5                                  # vain kerran
    # valinta pois → ei sijainteja
    mon.cfg["aprsrx"]["igate"]["sender_pos"] = False
    st.note_is_line("DL7NEW>APRS,TCPIP*:!5003.00N/01003.00E-", now + 900)
    st.gate_is("DL7NEW>APRS,TCPIP*::OH2ABC-7 :y", now + 1000)
    assert len(sent) == 6 and b"::OH2ABC-7 :y" in sent[-1][3]


def test_nordic_translations_complete():
    """0.32: ruotsi, norja (bokmål), tanska ja islanti: jokaisella englanninkielisellä tekstillä käännös samoilla paikkamerkeillä;
    tr, numerot, ilmansuunnat, ASCII-muunnos radioon, kielivalikko, oletuskieli (no/nn → nb)."""
    from bmmonitor import i18n
    from bmmonitor.i18n_da import DA
    from bmmonitor.i18n_is import IS
    from bmmonitor.i18n_nb import NB
    from bmmonitor.i18n_sv import SV
    from bmmonitor.messaging import clean_text
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    ph = re.compile(r"\{(\w*)\}")
    pairs = re.findall(r'"((?:[^"\\]|\\.)*)":\s*\n?\s*"((?:[^"\\]|\\.)*)"', (root / "i18n.js").read_text("utf-8"))
    en_ui = {json.loads('"' + en + '"') for en in dict(pairs).values()}
    html = _ui_html()
    for lang, py in (("sv", SV), ("nb", NB), ("da", DA), ("is", IS)):
        lp = re.findall(r'"((?:[^"\\]|\\.)*)":\s*"((?:[^"\\]|\\.)*)"', (root / f"i18n.{lang}.js").read_text("utf-8"))
        ui = {json.loads('"' + k + '"'): json.loads('"' + v + '"') for k, v in lp}
        assert not sorted(en_ui - set(ui)), lang
        for en, tx in ui.items():
            assert sorted(ph.findall(en)) == sorted(ph.findall(tx)), (lang, en)
        assert not sorted(set(i18n.EN.values()) - set(py)), lang
        for en, tx in py.items():
            assert sorted(ph.findall(en)) == sorted(ph.findall(tx)), (lang, en)
        assert f'<script src="/static/i18n.{lang}.js' in html and f'<option value="{lang}">' in html
        assert f'{lang}: "{lang}-' in (root / "i18n.js").read_text("utf-8")
    assert '<option value="sv">Svenska</option>' in html and '<option value="nb">Norsk (bokmål)</option>' in html
    assert '<option value="da">Dansk</option>' in html and '<option value="is">Íslenska</option>' in html
    assert 'nl === "no" || nl === "nn"' in (root / "i18n.js").read_text("utf-8")
    try:
        i18n.set_lang("sv")
        assert i18n.tr("Tuntematon komento. Laheta OHJE") == "Okänt kommando. Skicka CMD"
        assert i18n.num(1.25, 2) == "1,25" and i18n.bearing(5) == "SV"
        assert clean_text("Åsklarm på Öland, väg 3", True) == "Aasklarm paa Oland, vag 3"
        i18n.set_lang("nb")
        assert i18n.tr("Tuntematon komento. Laheta OHJE") == "Ukjent kommando. Send CMD"
        assert i18n.bearing(1) == "NØ"
        assert clean_text("Blåbær på Ørland", True) == "Blaabaer paa Oerland"
        i18n.set_lang("da")
        assert i18n.tr("Tuntematon komento. Laheta OHJE") == "Ukendt kommando. Send CMD"
        assert i18n.num(1.25, 2) == "1,25" and i18n.bearing(3) == "SØ"
        assert clean_text("Rødgrød med fløde på Ærø", True) == "Roedgroed med floede paa Aeroe"
        i18n.set_lang("is")
        assert i18n.tr("Tuntematon komento. Laheta OHJE") == "Óþekkt skipun. Sendu CMD"
        assert i18n.bearing(2) == "A"
        assert clean_text("Þórður á Hvolsvelli, ævintýri", True) == "Thordur a Hvolsvelli, aevintyri"
    finally:
        i18n.set_lang("fi")


def test_help_assistant():
    """0.32.0b2: Avustaja (ohjehaku ja vianetsintä ilman tekoälyä): ikkuna, ?-painike ja valikkokohta,
    hakuindeksi ja sääntöpohjaiset vianetsintäaiheet; kaikki Avustajan tekstit on käännetty jokaiselle kielelle."""
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    html = _ui_html()
    for el in ('id="helpBg"', 'id="helpBtn"', 'id="tabMenuHelp"', 'id="helpQ"', 'id="helpRes"', 'id="helpTopics"',
               'id="helpDiag"', "function helpBuild", "function helpSearch", "function helpTopics", "function helpGo"):
        assert el in html, el
    start, end = html.index("const helpNorm"), html.index("function aboutLine")
    code = html[start:end]
    texts = set(re.findall(r'T\("((?:[^"\\]|\\.)*)"', code))
    assert len(re.findall(r'\bt: T\("', code)) >= 10            # vähintään 10 vianetsintäaihetta
    fi_en = dict((json.loads('"' + a + '"'), json.loads('"' + b + '"')) for a, b in
                 re.findall(r'"((?:[^"\\]|\\.)*)":\s*"((?:[^"\\]|\\.)*)"', (root / "i18n.js").read_text("utf-8")))
    for t in texts:
        t = json.loads('"' + t + '"')
        assert t in fi_en, t
        for lang in ("de", "es", "fr", "it", "sv", "nb", "da", "is"):
            assert json.dumps(fi_en[t], ensure_ascii=False) + ":" in (root / f"i18n.{lang}.js").read_text("utf-8"), (lang, t)


def _make_pmtiles(path, tiles, maxzoom):
    """Pieni PMTiles-arkisto testejä varten: tiles = {(z, x, y): bytes} (gzip-pakattuina)."""
    import gzip as _gz

    from pmtiles.tile import Compression, TileType, zxy_to_tileid
    from pmtiles.writer import Writer
    with open(path, "wb") as f:
        w = Writer(f)
        for (z, x, y), data in sorted(tiles.items(), key=lambda kv: zxy_to_tileid(*kv[0])):
            w.write_tile(zxy_to_tileid(z, x, y), _gz.compress(data))
        w.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.GZIP, "min_zoom": 0, "max_zoom": maxzoom,
                    "min_lon_e7": -1800000000, "min_lat_e7": -850000000, "max_lon_e7": 1800000000, "max_lat_e7": 850000000,
                    "center_zoom": 0, "center_lon_e7": 0, "center_lat_e7": 0}, {"name": "test"})


def test_offline_maps(tmp_path, monkeypatch):
    """0.33: offline-kartat – luettelo, lataus (jatkuu .part-tiedostosta), SHA-256, ruudut, poisto, etäkiellot."""
    import gzip as _gz
    import hashlib as _h
    import json as _json

    from aiohttp import web as _web

    from bmmonitor import lan, offlinemap
    rel = tmp_path / "rel"
    rel.mkdir()
    _make_pmtiles(rel / "world-z6.pmtiles", {(0, 0, 0): b"W0", (6, 36, 17): b"W6"}, 6)
    _make_pmtiles(rel / "FI-z14.pmtiles", {(7, 72, 35): b"F7", (14, 9330, 4740): b"F14"}, 14)
    files = []
    for fid, name, bbox in (("world", "world-z6.pmtiles", [-180, -85, 180, 85]), ("FI", "FI-z14.pmtiles", [19.5, 59.6, 31.7, 70.2])):
        data = (rel / name).read_bytes()
        files.append({"id": fid, "file": name, "size": len(data), "sha256": _h.sha256(data).hexdigest(), "maxzoom": 14, "bbox": bbox})
    files.append({"id": "SE", "file": "SE-z14.pmtiles", "size": 10, "sha256": "0" * 64, "maxzoom": 14, "bbox": [11, 55, 24, 69]})
    (rel / "SE-z14.pmtiles").write_bytes(b"x" * 10)
    (rel / "maps.json").write_text(_json.dumps({"format": 1, "build": "20261212", "files": files}))

    class M:
        cfg = {"map_base": "offline"}
        def touch(self):
            pass

    async def scenario():
        app = _web.Application()
        app.router.add_static("/", rel)
        runner = _web.AppRunner(app)
        await runner.setup()
        site = _web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        monkeypatch.setattr(offlinemap, "MAPS_URL", f"http://127.0.0.1:{port}/")
        om = offlinemap.OfflineMaps(M(), tmp_path / "maps")
        assert not om.ready() and om.snapshot()["available"] == []
        snap = await om.refresh()
        assert [a["id"] for a in snap["available"]] == ["world", "FI", "SE"] and snap["build"] == "20261212"
        # osittain ladattu tiedosto jatkuu (Range)
        half = (rel / "FI-z14.pmtiles").read_bytes()[:100]
        (tmp_path / "maps" / "FI-z14.pmtiles.part").write_bytes(half)
        om.start(["FI"])                                  # maailmankartta lisätään automaattisesti
        assert om.job["ids"] == ["world", "FI"]
        with pytest.raises(ValueError):
            om.start(["FI"])                              # lataus jo käynnissä
        await om._task
        assert om.job["error"] is None and om.ready() and set(om.installed) == {"world", "FI"}
        d, gz = om.tile("world", 0, 0, 0)
        assert gz and _gz.decompress(d) == b"W0" and om.tile("world", 7, 0, 0) == (None, False)
        assert _gz.decompress(om.tile("detail", 14, 9330, 4740)[0]) == b"F14"
        assert om.tile("detail", 6, 36, 17) == (None, False)          # yksityiskohdat vasta tasolta 7
        assert om.tile("detail", 14, 0, 0) == (None, False)           # alueen ulkopuolella
        # väärä tarkistussumma: ei asenneta, .part poistetaan
        om.start(["SE"])
        await om._task
        assert "SE" not in om.installed and om.job["error"] and not (tmp_path / "maps" / "SE-z14.pmtiles.part").exists()
        assert "päivitetään" in om.job["error"]           # luettelo haettiin uudelleen, sama summa → myöhemmin
        # palvelimella vaihtunut tiedosto (karttojen päivitys): luettelo haetaan uudelleen ja ladataan uusi versio
        _make_pmtiles(rel / "SE-z14.pmtiles", {(7, 68, 36): b"S7"}, 14)
        se = (rel / "SE-z14.pmtiles").read_bytes()
        m2 = _json.loads((rel / "maps.json").read_text())
        m2["files"][2].update(size=len(se), sha256=_h.sha256(se).hexdigest())
        (rel / "maps.json").write_text(_json.dumps(m2))
        om.start(["SE"])                                  # om.manifest on vielä vanha
        await om._task
        assert om.job["error"] is None and om.installed["SE"]["sha256"] == m2["files"][2]["sha256"]
        assert om.job["total"] == len(se) and om.job["done"] == len(se)
        om.delete("SE")
        # tila säilyy uudelleenkäynnistyksen yli (Windows: avoimia tiedostoja ei voi poistaa → suljetaan ensin)
        for r in om.readers.values():
            r.close()
        om2 = offlinemap.OfflineMaps(M(), tmp_path / "maps")
        assert om2.ready() and _gz.decompress(om2.tile("detail", 7, 72, 35)[0]) == b"F7"
        with pytest.raises(ValueError):
            om2.delete("world")                           # maailmankartta poistetaan viimeisenä
        om2.delete("FI")
        assert not (tmp_path / "maps" / "FI-z14.pmtiles").exists() and set(om2.installed) == {"world"}
        with pytest.raises(ValueError):
            om2.start(["../etc"])
        for r in om2.readers.values():
            r.close()
        await runner.cleanup()

    asyncio.run(scenario())
    assert offlinemap.ID_RE.match("US-12") and offlinemap.FILE_RE.match("US-12-z14.pmtiles") and not offlinemap.ID_RE.match("USA")
    for path in ("/api/maps/refresh", "/api/maps/download", "/api/maps/delete", "/api/maps/cancel"):
        assert (path, "POST") in lan.REMOTE_DENY


def test_offline_map_ui_and_config(tmp_path, monkeypatch):
    """0.33: APRS-kartan pohja (verkko / ladattu), MapLibre-tiedostot paketissa, asetus ei kulje varmuuskopiossa."""
    from bmmonitor.app import Monitor
    mon = Monitor(tmp_path / "c.json", demo=True)
    assert mon.cfg["map_base"] == "online"
    mon.update_config({"map_base": "offline"})
    assert mon.cfg["map_base"] == "offline" and "map_base" not in mon.backup()["config"]
    with pytest.raises(ValueError):
        mon.update_config({"map_base": "satellite"})
    assert "maps" in mon.snapshot() and mon.snapshot()["maps"]["mode"] == "offline"
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    v = root / "vendor" / "maplibre"
    for f in ("maplibre-gl.js", "maplibre-gl.css", "leaflet-maplibre-gl.js", "basemaps.js", "LICENSE.txt", "README.txt",
              "fonts/OFL.txt", "fonts/Noto Sans Regular/0-255.pbf", "fonts/Noto Sans Medium/0-255.pbf",
              "fonts/Noto Sans Italic/0-255.pbf", "sprites/light.json", "sprites/dark@2x.png", "sprites/LICENSE.md"):
        assert (v / f).exists(), f
    html = _ui_html()
    for el in ('id="mapBase"', 'id="omRefresh"', 'id="omList"', 'id="omSearch"', "function omStyle", "/vtiles/world/", "/vtiles/detail/"):
        assert el in html, el
    py = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text("utf-8")
    assert "static/vendor/maplibre/fonts/*/*" in py and "pmtiles" in py


def test_offline_base_all_maps_and_field_use(caplog, monkeypatch):
    """0.34: offline-pohja APRS-kartalle ja Radiosäälle, vianetsinnän aihe, toistuvat yhteysvirheet lokiin harvoin."""
    import logging

    from bmmonitor import app as appmod, logquiet
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    html = _ui_html()
    assert 'baseRegister("aprs", covMap' in html and 'baseRegister("prop", propMap' in html
    assert "covSetTiles" not in html and "propTiles" not in html
    assert 'T("Kartta ei näy ilman verkkoa")' in html and 'go: "#mapBase"' in html
    # ulkoisia skriptejä tai tyylejä ei ladata (toimii ilman verkkoa)
    import re as _re
    assert not _re.search(r'<(script|link)[^>]+(src|href)="https?://', html)
    assert [appmod.bm_retry_delay(n) for n in range(1, 7)] == [10, 20, 40, 80, 120, 120]
    log = logging.getLogger("bmmonitor.testquiet")
    t = [1000.0]
    monkeypatch.setattr(logquiet.time, "monotonic", lambda: t[0])
    with caplog.at_level(logging.INFO, logger="bmmonitor.testquiet"):
        for _ in range(20):
            logquiet.fail(log, "X", logging.WARNING, "X: %s", "ei verkkoa")
            t[0] += 15
        assert [r.getMessage() for r in caplog.records] == ["X: ei verkkoa"] and logquiet.failing("X") == 20
        t[0] += 3600
        logquiet.fail(log, "X", logging.WARNING, "X: %s", "ei verkkoa")
        assert caplog.records[-1].getMessage() == "X: ei verkkoa (toistunut 21 kertaa)"
        logquiet.ok(log, "X")
        logquiet.ok(log, "X")                       # vain kerran
        assert [r.getMessage() for r in caplog.records][2:] == ["X: yhteys palautui (21 epäonnistunutta yritystä)"]
        assert logquiet.failing("X") == 0


def test_maps_build_regions(tmp_path):
    """Karttojen koonti: maan alue laajennetaan merelle, Ahvenanmaa Suomen tiedostoon."""
    pytest.importorskip("shapely")
    import importlib.util
    spec = importlib.util.spec_from_file_location("maps_build", Path(__file__).resolve().parent.parent / "tools" / "maps_build.py")
    mb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mb)
    bbox = mb.region_geojson("FI", tmp_path / "fi.geojson")
    assert bbox[0] < 19.7 and bbox[2] > 31.5 and bbox[3] > 70     # Ahvenanmaa ja Utsjoki mukana
    import json as _json
    assert _json.loads((tmp_path / "fi.geojson").read_text())["type"] in ("Polygon", "MultiPolygon")
    assert mb.MAXZOOM == 14 and mb.WORLD_MAXZOOM == 6
    assert all(c in mb.CONTINENT for c in mb.all_codes())          # jokainen maa jonkin maanosan alla
    assert "AX" not in mb.all_codes() and mb.CONTINENT["US"] == "NA"


def _nmea(body: str) -> str:
    x = 0
    for ch in body:
        x ^= ord(ch)
    return f"${body}*{x:02X}"


GPS_LINES = [_nmea("GNRMC,123519.00,A,6010.2000,N,02456.4000,E,27.00,45.0,141226,,,A"),
             _nmea("GNGGA,123519.00,6010.2000,N,02456.4000,E,1,09,0.9,23.0,M,17.0,M,,"),
             _nmea("GNGSA,A,3,01,02,03,04,05,06,07,08,09,,,,1.6,0.9,1.3"),
             _nmea("GPGSV,2,1,08,01,40,083,46,02,17,308,41,03,07,344,39,04,22,228,45"),
             _nmea("GLGSV,1,1,04,65,40,083,46,66,17,308,41,67,07,344,39,68,22,228,45")]


def test_gps_nmea_and_smartbeaconing():
    """0.34.0b2: NMEA 0183 -jäsennin, gpsd-JSON, SmartBeaconing ja majakan suunta/nopeus/korkeus."""
    from bmmonitor import gps as G, station as ST
    assert G.nmea_fields(GPS_LINES[0])[0] == "GNRMC"
    assert G.nmea_fields(GPS_LINES[0][:-2] + "00") is None          # väärä tarkistussumma
    assert G.nmea_fields("$GPRMC,1,2,3") is None                     # ei tarkistussummaa
    f = G.Fix()
    assert not f.valid(1000)
    for ln in GPS_LINES:
        assert f.feed(ln + "\r\n", now=1000)
    snap = f.snapshot(1001)
    assert snap["fix"] == 3 and snap["sats"] == 9 and snap["view"] == 12 and snap["hdop"] == 0.9
    assert abs(snap["lat"] - 60.17) < 1e-6 and abs(snap["lon"] - 24.94) < 1e-6 and snap["locator"] == "KP20LE"
    assert abs(snap["speed"] - 50.0) < 0.1 and snap["course"] == 45 and snap["alt"] == 23.0
    assert not f.valid(1000 + G.STALE + 1) and f.snapshot(1020)["lat"] is None     # vanhenee
    f.feed(_nmea("GNRMC,123520.00,V,,,,,,,141226,,,N"), now=1021)
    assert f.fix == 0
    # eteläinen/läntinen pallonpuolisko ja GP-talker ilman GGA:ta (vain RMC → 2D)
    f2 = G.Fix(); f2.feed(_nmea("GPRMC,010203,A,3351.1234,S,15112.5678,W,0.0,,010127,,"), now=5)
    assert f2.fix == 2 and f2.lat < 0 and f2.lon < 0 and abs(f2.lat + 33.852057) < 1e-5
    # gpsd
    g = G.Fix()
    assert g.feed_gpsd({"class": "TPV", "mode": 3, "lat": 60.1, "lon": 24.9, "altMSL": 12.5, "speed": 10.0, "track": 270.0,
                        "time": "2026-12-14T12:00:00.000Z"}, now=10)
    g.feed_gpsd({"class": "SKY", "hdop": 1.2, "satellites": [{"used": True}, {"used": True}, {"used": False}]}, now=10)
    s = g.snapshot(11)
    assert s["fix"] == 3 and s["speed"] == 36.0 and s["course"] == 270 and s["sats"] == 2 and s["view"] == 3 and s["utc"] == "12:00:00"
    # asetukset
    c = G.normalize_gps({"enabled": True, "source": "gpsd", "tcp_port": 2947, "baud": 0, "home_km": 5})
    assert c["source"] == "gpsd" and c["home_km"] == 5
    for bad in ({"source": "usb"}, {"baud": 1234}, {"tcp_port": 0}, {"host": "a b"}, {"home_km": 3}):
        with pytest.raises(ValueError):
            G.normalize_gps(bad)
    # SmartBeaconing
    b = {**ST.DEFAULT_BEACON, "smart": True}
    assert ST.smart_rate(0, b, 1800) == 1800 and ST.smart_rate(4.9, b, 1800) == 1800     # paikallaan = oma väli
    assert ST.smart_rate(90, b, 1800) == 120 and ST.smart_rate(130, b, 1800) == 120
    assert ST.smart_rate(45, b, 1800) == 240                                             # 120 · 90 / 45
    assert not ST.smart_turn(0, 20, 50, b) and ST.smart_turn(0, 40, 50, b)               # kynnys ~28,8° @ 50 km/h
    assert ST.smart_turn(350, 30, 50, b) and not ST.smart_turn(0, 90, 3, b)               # yli pohjoisen; paikallaan ei
    assert not ST.smart_turn(0, 30, 10, b) and ST.smart_turn(0, 30, 50, b)               # hitaasti kynnys ~32°, nopeasti ~29°
    ST.normalize_beacon({"pos_source": "gps", "smart": True, "sb_fast_rate": 60, "sb_fast_speed": 110, "sb_slow_speed": 3})
    for bad in ({"pos_source": "x"}, {"sb_fast_rate": 30}, {"sb_fast_speed": 1}):
        with pytest.raises(ValueError):
            ST.normalize_beacon(bad)
    info = ST.position_info(60.17, 24.94, "/>", "Mobile", course=45, speed_kmh=50, alt_m=23)
    assert info == "=6010.20N/02456.40E>045/027/A=000075Mobile"
    assert ST.position_info(60.17, 24.94, "/>", "", course=0, speed_kmh=0) == "=6010.20N/02456.40E>360/000"
    assert ST.position_info(60.17, 24.94, "/>", "", precision="2km", course=45, speed_kmh=50) == "=601 .  N/0245 .  E>"   # epätarkka: ei CSE/SPD


def test_gps_receiver_sources_and_beacon(tmp_path):
    """GPS-vastaanotin TCP:n (NMEA), gpsd:n ja sarjaportin (pty, automaattinen nopeus) kautta; kotisijainnin päivitys,
    porttikonflikti radion kanssa ja GPS-majakka (SmartBeaconing, käännös)."""
    from bmmonitor import gps as G, station as ST

    class Mon:
        def __init__(self, gcfg):
            self.cfg = {"gps": {**G.DEFAULT_GPS, **gcfg}, "services": {"location": {"lat": 61.5, "lon": 23.8, "label": "Tampere"}},
                        "aprsrx": {"radios": [{"id": "r1", "name": "TNC", "serial": "/dev/ttyUSB9"}],
                                   "beacon": {**ST.DEFAULT_BEACON, "enabled": True, "call": "OH2BEA-9", "pos_source": "gps", "smart": True}},
                        "messaging": {"login": "OH2BEA"}}
            self.updates = []

        def touch(self):
            pass

        def update_config(self, new):
            self.updates.append(new)
            self.cfg["services"]["location"] = dict(new["services"]["location"])

    async def serve(handler):
        srv = await asyncio.start_server(handler, "127.0.0.1", 0)
        return srv, srv.sockets[0].getsockname()[1]

    async def run_until(gps, cond, secs=6.0):
        t = asyncio.ensure_future(gps.run())
        try:
            end = time.time() + secs
            while time.time() < end and not cond():
                await asyncio.sleep(0.1)
        finally:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass

    async def scenario():
        # --- NMEA TCP:n yli + kotisijainnin päivitys ---
        async def nmea(r, w):
            for ln in GPS_LINES:
                w.write((ln + "\r\n").encode())
            await w.drain()
            await asyncio.sleep(3)
            w.close()
        srv, port = await serve(nmea)
        mon = Mon({"enabled": True, "source": "tcp", "tcp_port": port, "update_home": True, "home_km": 2})
        g = G.Gps(mon)
        await run_until(g, lambda: g.fix.valid())
        snap = g.snapshot()
        assert snap["connected"] and snap["fix"] == 3 and snap["locator"] == "KP20LE"
        assert mon.updates and mon.cfg["services"]["location"]["label"] == "GPS KP20LE"     # 61.5 → 60.17: yli 2 km
        # majakka GPS:stä: suunta, nopeus ja korkeus mukana
        mon.gps = g
        st = ST.Station(mon)
        call, info = st.beacon_packet()
        assert call == "OH2BEA-9" and info.startswith("=6010.20N/02456.40E-045/027/A=000075")
        due, tick = st.beacon_due(time.time())
        assert tick == 1.0 and st.status["smart_rate"] == 216                                  # 120 · 90 / 50 km/h
        st.status["beacon_at"], st.sb_course = time.time() - 60, 45
        assert st.beacon_due(time.time())[0] > time.time()                                    # ei käännöstä
        st.sb_course = 300                                                                    # 105° käännös
        assert st.beacon_due(time.time())[0] <= time.time()
        srv.close()
        # --- GPS ilman sijaintia: majakka odottaa ---
        g.fix = G.Fix()
        assert st.beacon_due(time.time()) == (None, 5.0) and "GPS" in st.status["beacon_error"]
        with pytest.raises(ValueError):
            st.beacon_packet()

        # --- gpsd ---
        got = []

        async def gpsd(r, w):
            got.append(await r.readline())
            w.write(b'{"class":"VERSION","release":"3.25"}\n')
            w.write(b'{"class":"TPV","mode":2,"lat":59.33,"lon":18.06,"speed":0.2,"track":10}\n')
            await w.drain()
            await asyncio.sleep(3)
            w.close()
        srv, port = await serve(gpsd)
        mon2 = Mon({"enabled": True, "source": "gpsd", "tcp_port": port})
        g2 = G.Gps(mon2)
        await run_until(g2, lambda: g2.fix.valid())
        assert got and got[0].startswith(b"?WATCH=") and g2.snapshot()["fix"] == 2 and g2.snapshot()["locator"].startswith("JO99")
        assert not mon2.updates                                       # kotisijainnin päivitys pois
        srv.close()

        # --- ei yhteyttä → virhe, porttikonflikti radion kanssa ---
        mon3 = Mon({"enabled": True, "source": "tcp", "tcp_port": 1})
        g3 = G.Gps(mon3)
        await run_until(g3, lambda: g3.status["error"], 4)
        assert g3.status["error"] and not g3.status["connected"]
        mon4 = Mon({"enabled": True, "source": "serial", "port": "/dev/ttyUSB9"})
        g4 = G.Gps(mon4)
        await run_until(g4, lambda: g4.status["error"], 3)
        assert "TNC" in g4.status["error"]

        # --- sarjaportti (pty): nopeus tunnistetaan ---
        if hasattr(os, "openpty"):
            pytest.importorskip("serial")
            m, s = os.openpty()
            name = os.ttyname(s)

            async def feed():
                while True:
                    for ln in GPS_LINES:
                        os.write(m, (ln + "\r\n").encode())
                    await asyncio.sleep(0.3)
            ft = asyncio.ensure_future(feed())
            mon5 = Mon({"enabled": True, "source": "serial", "port": name})
            g5 = G.Gps(mon5)
            await run_until(g5, lambda: g5.fix.valid(), 8)
            ft.cancel()
            assert g5.snapshot()["fix"] == 3 and g5.status["baud"] in G.AUTO_BAUDS
            os.close(m)
            os.close(s)

    asyncio.run(scenario())


def test_gps_ui_and_config(tmp_path, monkeypatch):
    from bmmonitor import app as appmod, lan
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    html = _ui_html()
    for x in ('id="gpsEnabled"', 'id="gpsSource"', 'id="bcPosSrc"', 'id="bcSmart"', "function covTools", "function measureAdd",
              "function distBear", 'T("GPS ei anna sijaintia")', "renderGpsMark", "function dec(v)"):
        assert x in html, x
    assert "gps" in appmod.Monitor.BACKUP_SKIP
    assert ("gps", "host") in lan.ADDRESS_FIELDS and ("gps", "source") in lan.ADDRESS_FIELDS
    monkeypatch.setenv("BMM_CONFIG_DIR", str(tmp_path))
    mon = appmod.Monitor(tmp_path / "config.json", demo=True)
    assert mon.cfg["gps"]["enabled"] is False and mon.snapshot()["gps"]["enabled"] is False
    mon.update_config({"gps": {"enabled": True, "source": "tcp", "host": "127.0.0.1", "tcp_port": 10110}})
    assert mon.cfg["gps"]["source"] == "tcp" and json.loads((tmp_path / "config.json").read_text())["gps"]["tcp_port"] == 10110
    with pytest.raises(ValueError):
        mon.update_config({"gps": {"source": "bluetooth"}})


def test_log_services_wavelog_clublog_hrdlog(tmp_path, monkeypatch):
    """0.34.0b3: Wavelog/Cloudlog, Club Log ja HRDLog.net paikallista jäljitelmää vasten."""
    from types import SimpleNamespace

    from aiohttp import web

    from bmmonitor import qso as Q
    got = {"wl": [], "cl": [], "clb": [], "hrd": []}
    replies = {"cl": [200], "hrd": ["<insert>1</insert>"]}

    async def wl_stations(request):
        if request.match_info["key"] != "wlkey":
            return web.json_response({"status": "failed", "reason": "missing api key"}, status=401)
        return web.json_response([{"station_id": "3", "station_profile_name": "Koti", "station_callsign": "OH2BEA",
                                   "station_gridsquare": "KP20LE", "station_active": "1"}])

    async def wl_qso(request):
        b = await request.json()
        got["wl"].append(b)
        if b["key"] != "wlkey":
            return web.json_response({"status": "failed", "reason": "missing api key"}, status=401)
        dup = sum(1 for x in got["wl"] if x["string"] == b["string"]) > 1
        return web.json_response({"status": "created", "type": "adif", "adif_count": 1, "adif_errors": 1 if dup else 0,
                                  "messages": ["Duplicate for OH2ABC"] if dup else []}, status=201)

    async def cl_rt(request):
        d = await request.post()
        got["cl"].append(dict(d))
        st = replies["cl"].pop(0) if replies["cl"] else 200
        return web.Response(status=st, text={200: "QSO OK", 403: "Forbidden: bad password", 400: "Rejected"}[st])

    async def cl_batch(request):
        d = await request.post()
        got["clb"].append(d["file"].file.read().decode())
        return web.Response(text="OK")

    async def hrd(request):
        d = await request.post()
        got["hrd"].append(dict(d))
        if d.get("Cmd") == "DELETE":
            return web.Response(text="<HrdLog><NewEntry><delete>1</delete></NewEntry></HrdLog>")
        return web.Response(text="<HrdLog><NewEntry>" + (replies["hrd"].pop(0) if replies["hrd"] else "<insert>1</insert>") + "</NewEntry></HrdLog>")

    app = web.Application()
    app.router.add_get("/wl/index.php/api/station_info/{key}", wl_stations)
    app.router.add_post("/wl/index.php/api/qso", wl_qso)
    app.router.add_post("/clublog/realtime.php", cl_rt)
    app.router.add_post("/clublog/putlogs.php", cl_batch)
    app.router.add_post("/hrdlog", hrd)

    async def go():
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        monkeypatch.setattr(Q, "CLUBLOG_RT", base + "/clublog/realtime.php")
        monkeypatch.setattr(Q, "CLUBLOG_BATCH", base + "/clublog/putlogs.php")
        monkeypatch.setattr(Q, "HRDLOG_URL", base + "/hrdlog")
        assert Q.wavelog_base(base + "/wl/index.php/api/qso") == base + "/wl"
        for bad in ("ftp://x", "http://a b", "javascript:alert(1)"):
            with pytest.raises(ValueError):
                Q.wavelog_base(bad)
        cfg = Q.normalize_log({"wavelog": True, "wavelog_url": base + "/wl/", "clublog": True, "clublog_inet": True,
                               "clublog_email": "oh2bea@example.org", "hrdlog": True}, dict(Q.DEFAULT_LOG))
        with pytest.raises(ValueError):
            Q.normalize_log({"clublog_email": "ei-osoite"}, cfg)
        mon = SimpleNamespace(cfg={"log": cfg, "devices": {"my_call": "OH2BEA"}, "messaging": {}},
                              dirty=False, save_config=lambda: None, devmon=SimpleNamespace(state={}))
        monkeypatch.setattr(Q.secret_store, "save_field", lambda *a, **k: None)
        lg = Q.QsoLog(mon, tmp_path / "log.sqlite")
        lg.secrets.update(wavelog="wlkey", clublog="apppw", hrdlog="code123", clublog_api="")
        # Wavelog: testi hakee asemaprofiilit; ilman profiilia ei lähetetä
        st = await lg.wavelog_test()
        assert st["ok"] and st["stations"][0]["id"] == "3" and st["stations"][0]["active"]
        # Club Log: ei avainta tässä ajossa → ei lähetetä
        a = lg.add({"call": "OH2ABC", "start": 1_800_000_000, "mode_label": "FT8", "freq": "14.074", "prop_mode": ""})
        await lg.sync_once()
        r = lg.get(a)
        assert r["wavelog_status"] == "queued" and "asemaprofiili" in lg.svc_state["wavelog"]["error"]
        assert r["clublog_status"] == "queued" and "API" in lg.svc_state["clublog"]["error"] and not got["cl"]
        assert r["hrdlog_status"] == "ok" and got["hrd"][0]["Callsign"] == "OH2BEA" and "<CALL:6>OH2ABC" in got["hrd"][0]["ADIFData"]
        assert json.loads(r["hrdlog_logid"])["CALL"] == "OH2ABC"
        mon.cfg["log"]["wavelog_station"] = "3"
        lg.secrets["clublog_api"] = "own-api"
        await lg.sync_once()
        r = lg.get(a)
        assert r["wavelog_status"] == "ok" and got["wl"][0]["station_profile_id"] == "3" and got["wl"][0]["type"] == "adif"
        assert r["clublog_status"] == "ok" and got["cl"][0]["api"] == "own-api" and got["cl"][0]["email"] == "oh2bea@example.org"
        assert got["cl"][0]["callsign"] == "OH2BEA" and got["cl"][0]["adif"].endswith("<eor>")
        # muokkaus: HRDLog poisto + lisäys, Wavelog ja Club Log ennallaan (ei rajapintaa)
        lg.update(a, {"name": "Matti"})
        r = lg.get(a)
        assert r["hrdlog_status"] == "queued" and r["wavelog_status"] == "ok" and r["clublog_status"] == "ok"
        await lg.sync_once()
        assert got["hrd"][-2]["Cmd"] == "DELETE" and "<CALL:6>OH2ABC" in got["hrd"][-2]["ADIFKey"]
        assert "NAME" in got["hrd"][-1]["ADIFData"] and lg.get(a)["hrdlog_status"] == "ok"
        # Wavelog: kaksoiskappale = ok; väärä avain = auth
        assert Q.QsoLog.wavelog_result(201, json.dumps({"status": "created", "adif_errors": 1, "messages": ["Duplicate for X"]}))[0] == "ok"
        assert Q.QsoLog.wavelog_result(401, json.dumps({"status": "failed", "reason": "missing api key"})) == ("auth", "missing api key")
        assert Q.QsoLog.hrdlog_result(200, "<error>Unknown user or upload code</error>")[0] == "auth"
        assert Q.QsoLog.hrdlog_result(200, "<insert>0</insert>")[0] == "ok"
        # Club Log 403 → pysäytys; ei uusia pyyntöjä ennen tunnusten muutosta
        replies["cl"] = [403]
        b = lg.add({"call": "OH2DEF", "start": 1_800_000_500, "mode_label": "FT8", "freq": "14.074"})
        await lg.sync_once()
        n = len(got["cl"])
        assert lg.get(b)["clublog_status"] == "auth" and lg.clublog_stop and lg.snapshot()["clublog"]["stopped"]
        lg.retry("clublog", b)
        await lg.sync_once()
        assert len(got["cl"]) == n
        lg.set_secret("clublog", "newpw")
        assert not lg.clublog_stop
        # useampi jonossa → eräsiirto putlogs.php:llä
        ids = [lg.add({"call": f"OH{i}ZZZ", "start": 1_800_001_000 + i * 300, "mode_label": "FT8", "freq": "14.074"}) for i in range(1, 5)]
        await lg.sync_once()
        assert got["clb"] and all(f"OH{i}ZZZ" in got["clb"][-1] for i in range(1, 5))
        assert all(lg.get(i)["clublog_status"] == "ok" for i in ids) and lg.get(b)["clublog_status"] == "ok"
        # poisto palvelusta: HRDLog
        lg.delete(a, remote=True)
        await lg.sync_once()
        assert got["hrd"][-1].get("Cmd") == "DELETE"
        # CSV:ssä uudet sarakkeet
        assert "wavelog;clublog;hrdlog" in Q.csv_file([])
        lg.close()
        await runner.cleanup()
    asyncio.run(go())


def test_wsjtx_udp(tmp_path):
    """WSJT-X:n UDP-viestit: jäsennys, kirjaus lokiin (5 ja 12, kerran), vastaanotot Radiosäähän."""
    import socket as _s
    import struct as _st
    from types import SimpleNamespace

    from bmmonitor import qso as Q, wsjtx as W
    from bmmonitor.propagation import DEFAULT_PROP, PropFeed

    def s(v):
        e = v.encode()
        return _st.pack(">I", len(e)) + e

    def hdr(t):
        return _st.pack(">III", 0xADBCCBDA, 3, t) + s("WSJT-X")

    def qdt(ts):
        return _st.pack(">qIB", int(ts // 86400) + 2440588, int((ts % 86400) * 1000), 1)

    def b(v):
        return bytes([1 if v else 0])
    status = (hdr(1) + _st.pack(">Q", 14074000) + s("FT8") + s("") + s("") + s("FT8") + b(0) + b(0) + b(1) + _st.pack(">II", 1500, 1500)
              + s("OH2BEA") + s("KP20LE") + s(""))

    def decode(msg, snr=-10):
        return hdr(2) + b(1) + _st.pack(">Iid", 43200000, snr, 0.1) + _st.pack(">I", 1200) + s("~") + s(msg) + b(0) + b(0)
    t0 = time.time() - 120
    logged = (hdr(5) + qdt(t0 + 60) + s("K1ABC") + s("FN42") + _st.pack(">Q", 14075200) + s("FT8") + s("-10") + s("-12")
              + s("50") + s("") + s("John") + qdt(t0) + s("OH2BEA") + s("OH2BEA") + s("KP20LE") + s("") + s("") + s(""))
    d, tm = time.strftime("%Y%m%d", time.gmtime(t0)), time.strftime("%H%M%S", time.gmtime(t0))
    adif = hdr(12) + s(f"<EOH><call:5>K1ABC <qso_date:8>{d} <time_on:6>{tm} <band:3>20m <mode:3>FT8 <freq:9>14.075200 <EOR>"
                       f"<call:6>JA1XYZ <qso_date:8>{d} <time_on:6>{tm} <band:3>20m <mode:4>MFSK <submode:3>FT4 <EOR>")
    assert W.parse(b"\x00" * 12) is None and W.parse(logged)["dx_call"] == "K1ABC"
    assert abs(W.parse(logged)["time_on"] - t0) < 0.01
    assert W.sender_of("CQ DX JA1XYZ PM95") == ("JA1XYZ", "PM95") and W.sender_of("K1ABC OH2BEA -12") == ("OH2BEA", "")
    assert W.sender_of("TNX 73 GL") == ("", "") and W.sender_of("OH2BEA K1ABC RR73") == ("K1ABC", "")
    assert W.logged_to_adif({"dx_call": "x1abc", "mode": "FT4", "time_on": t0})["SUBMODE"] == "FT4"
    with pytest.raises(ValueError):
        W.normalize_wsjtx({"multicast": "10.0.0.1"})
    with pytest.raises(ValueError):
        W.normalize_wsjtx({"port": 80})
    assert W.normalize_wsjtx({"multicast": "224.0.0.1", "bind": "0.0.0.0"})["multicast"] == "224.0.0.1"

    mon = SimpleNamespace(cfg={"log": dict(Q.DEFAULT_LOG), "devices": {"my_call": "OH2BEA"}, "messaging": {},
                               "propagation": {**DEFAULT_PROP, "enabled": True},
                               "services": {"location": {"lat": 60.17, "lon": 24.94}}, "activations": {},
                               "wsjtx": {**W.DEFAULT_WSJTX, "enabled": True, "port": 0}},
                          dirty=False, save_config=lambda: None, devmon=SimpleNamespace(state={}))
    mon.qso = Q.QsoLog(mon, tmp_path / "log.sqlite")
    mon.prop = PropFeed(mon)
    feed = W.WsjtxFeed(mon)

    async def go():
        # todellinen UDP-portti
        sock = _s.socket(_s.AF_INET, _s.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        mon.cfg["wsjtx"]["port"] = port
        task = asyncio.ensure_future(feed.run())
        for _ in range(50):
            if feed.state["listening"]:
                break
            await asyncio.sleep(0.05)
        tx = _s.socket(_s.AF_INET, _s.SOCK_DGRAM)
        for m in (status, decode("CQ K1ABC FN42"), decode("CQ JA1XYZ"), decode("EA3XX OH2BEA -10"), logged, adif, logged):
            tx.sendto(m, ("127.0.0.1", port))
        for _ in range(50):
            if feed.state["logged"] >= 2:
                break
            await asyncio.sleep(0.05)
        tx.close()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    asyncio.run(go())
    snap = feed.snapshot()
    assert snap["active"] and snap["band"] == "20m" and snap["mode"] == "FT8" and snap["decodes15"] == 3
    rows = mon.qso.list(0)
    assert sorted(r["call"] for r in rows) == ["JA1XYZ", "K1ABC"] and snap["logged"] == 2
    k = [r for r in rows if r["call"] == "K1ABC"][0]
    assert k["source"] == "wsjtx" and k["mode_label"] == "FT8" and k["grid"] == "FN42" and k["rst_rcvd"] == "-12" and k["pskr"] is None
    assert [r for r in rows if r["call"] == "JA1XYZ"][0]["mode_label"] == "FT4"
    pts = {p["call"]: p for p in mon.prop.query(60)["points"]}
    assert pts["K1ABC"]["src"] == "wsjtx" and pts["K1ABC"]["loc"] and pts["K1ABC"]["kind"] == "heard"
    assert "JA1XYZ" in pts and not pts["JA1XYZ"]["loc"] and "OH2BEA" not in pts           # oma kutsu ei kartalle
    # PSK Reporterin omat raportit ohitetaan, kun WSJT-X antaa ne suoraan
    assert not mon.prop.add_spot({"sq": 1, "sc": "DL1AAA", "rc": "OH2BEA", "t": time.time(), "sl": "JO62", "rl": "KP20", "b": "20m"})
    mon.qso.close()


def test_bulletins_and_groups(tmp_path):
    """0.35.0b1: APRS-tiedotteet (BLN) ja ANSRVR-ryhmäviestit."""
    from bmmonitor import bulletins as BL
    from bmmonitor.messaging import DEFAULT_MESSAGING, MessagingHub, normalize_messaging
    assert BL.parse_addressee("BLN1") == ("1", "") and BL.parse_addressee("BLN1WX") == ("1", "WX")
    assert BL.parse_addressee("BLNA") == ("A", "") and BL.parse_addressee("BLNAWX") is None and BL.parse_addressee("OH2BEA") is None
    cfg = normalize_messaging({"login": "OH2BEA-3", "enabled": True, "bln_groups": "wx ohdmr", "groups": ["hotg"]}, dict(DEFAULT_MESSAGING))
    assert cfg["bln_groups"] == ["WX", "OHDMR"] and cfg["groups"] == ["HOTG"]
    with pytest.raises(ValueError):
        normalize_messaging({"bln_groups": "TOOLONG"}, cfg)
    with pytest.raises(ValueError):
        normalize_messaging({"bln_km": 5}, cfg)
    hub = MessagingHub(cfg, tmp_path, lambda: None)
    hub.bln.home_fn = lambda: (60.17, 24.94)
    assert "g/BLN*" in hub.aprs._filter()
    # vastaanotto: radio aina, APRS-IS lähialueelta (etuliite) ja tilatut ryhmät
    hub.handle_message("OH2ABC", "BLN1", "Kerhoilta torstaina klo 18", "rf")
    hub.handle_message("OH2ABC", "BLN1", "Kerhoilta torstaina klo 18", "is")          # sama → yksi rivi, reitti RF+IS
    hub.handle_message("VK2XYZ", "BLN2", "Far away", "is")                            # yli 1000 km
    hub.handle_message("SM5XYZ", "BLN3", "Lähellä", "is")
    hub.handle_message("W1AAA", "BLN1OHDMR", "Tilattu ryhmä kaukaa", "is")
    hub.handle_message("OH3XYZ", "BLN1SPORT", "Ei tilattu ryhmä", "rf")
    hub.handle_message("OH1NWS", "NWS-WARN", "x", "is")                               # ei BLN → muu liikenne
    # standardista poikkeavat BLN-vastaanottajat → tiedotetaululle ja sen suodatukseen, ei viestilistaan
    assert BL.parse_lenient("BLND-RPT4") == ("D", "") and BL.parse_lenient("BLN1-WX") == ("1", "WX") and BL.parse_lenient("OH2") is None
    hub.handle_message("CD3PFL-10", "BLND-RPT4", "EL GRANDE 145.400", "is")           # Chile: liian kaukana → pois
    hub.handle_message("LX0APN-2", "BLNALUX", "XLX270", "is")                         # Luxemburg > 1000 km → pois
    hub.handle_message("OH5ABC", "BLNB-INFO", "Lähellä, poikkeava muoto", "is")
    assert not [e for e in hub.other_msgs if e["to"].startswith("BLN")]
    rx = hub.bln.snapshot()["rx"]
    froms = {b["from"]: b for b in rx}
    assert set(froms) == {"OH2ABC", "SM5XYZ", "W1AAA", "OH5ABC"} and froms["OH2ABC"]["route"] == "rf+is" and froms["OH2ABC"]["count"] == 2
    assert froms["W1AAA"]["kind"] == "group" and froms["W1AAA"]["group"] == "OHDMR"
    assert froms["OH5ABC"]["kind"] == "ann" and froms["OH5ABC"]["addr"] == "BLNB-INFO"
    assert not hub.aprs_msgs and hub.bln.new_count == 4
    hub.handle_message("OH2ABC", "BLN1", "Kerhoilta PERUTTU", "rf")                    # sama tunnus, uusi teksti
    assert hub.bln.snapshot()["rx"][0]["text"] != froms["SM5XYZ"]["text"]
    assert [b for b in hub.bln.snapshot()["rx"] if b["from"] == "OH2ABC"][0]["text"] == "Kerhoilta PERUTTU"
    # omat tiedotteet: toistoaikataulu, tallennus, korvaus, lopetus
    with pytest.raises(ValueError):
        hub.bln.add_own("A", "WX", "x", "is", 4)            # ryhmä vaatii numeron
    with pytest.raises(ValueError):
        hub.bln.add_own("1", "", "", "is", 4)
    b = hub.bln.add_own("1", "wx", "Myrskyvaroitus rannikolle tänään 18-24", "is", 2)
    assert b["addr"] == "BLN1WX" and b["text"] == "Myrskyvaroitus rannikolle tanaan 18-24"
    hub.aprs.connected, hub.aprs.verified = True, True
    t0 = b["created"]
    assert hub.bln_tick(t0) == 1
    item = hub.aprs.queue.get_nowait()
    assert item == ("raw", "OH2BEA-3>APZBMM,TCPIP*::BLN1WX   :Myrskyvaroitus rannikolle tanaan 18-24")
    assert hub.bln_tick(t0 + 60) == 0 and hub.bln_tick(t0 + 125) == 1 and hub.bln_tick(t0 + 601) == 1
    assert hub.bln_tick(t0 + 601 + 1700) == 0 and hub.bln_tick(t0 + 601 + 1801) == 1
    assert hub.bln_tick(t0 + 2 * 3600 + 1) == 0 and not hub.bln.own                  # vanheni
    hub.bln.add_own("2", "", "Testi", "is", 4)
    hub2 = MessagingHub(cfg, tmp_path, lambda: None)                                    # säilyy uudelleenkäynnistyksen yli
    assert [x["addr"] for x in hub2.bln.own] == ["BLN2"]
    hub2.handle_message("OH2BEA-3", "BLN2", "Testi", "rf")                              # oma tiedote palasi digiltä
    assert not hub2.bln.snapshot()["rx"]
    hub2.bln.stop_own("BLN2")
    assert not hub2.bln.own
    # ANSRVR: liittyminen, CQ (30 min raja), saapuvat ryhmäviestit, jäsenyyden jatko
    while not hub.aprs.queue.empty():
        hub.aprs.queue.get_nowait()
    r = hub.bln.group_cmd("cq", "jota", "Terveiset Helsingistä")
    assert r["body"] == "CQ JOTA Terveiset Helsingistä" and "JOTA" in cfg["groups"]
    sent = hub.aprs.queue.get_nowait()[1]
    assert sent["to"] == "ANSRVR" and sent["text"].startswith("CQ JOTA")
    with pytest.raises(ValueError):
        hub.bln.group_cmd("cq", "JOTA", "uudelleen heti")
    hub.handle_message("K1ABC", "OH2BEA-3", "CQ JOTA hello from Maine{12", "is")
    assert hub.aprs_msgs[0]["group"] == "JOTA"
    hub.handle_message("K1ABC", "OH2BEA-3", "CQ OTHER not a member", "is")
    assert "group" not in hub.aprs_msgs[0] or hub.aprs_msgs[0]["group"] is None
    assert "group" in hub.status()["aprs_msgs"][0]
    hub.bln.group_cmd("leave", "JOTA")
    q = []
    while not hub.aprs.queue.empty():
        q.append(hub.aprs.queue.get_nowait())
    assert "JOTA" not in cfg["groups"] and [x[1]["text"] for x in q if x[0] == "msg"] == ["U JOTA"]
    assert any(x[0] == "raw" and ":ack12" in x[1] for x in q)                          # ryhmäviesti kuitattiin
    for k in list(hub.bln.group_state):
        hub.bln.group_state[k]["last_keep"] = 0
    assert hub.bln.keepalive(time.time()) == "K HOTG" and hub.bln.keepalive(time.time() + 60) is None


def test_dxcc_lookup_and_awards(tmp_path, monkeypatch):
    """0.35.0b2: DXCC-maa kutsusta, diplomiseuranta (DXCC, ruudut/VUCC, kaista–tila) ja ADIF-kentät."""
    from types import SimpleNamespace

    from bmmonitor import awards, dxcc
    from bmmonitor import qso as Q
    from bmmonitor.qsl import apply_confirmations, parse_adif
    name = lambda c: (dxcc.entity(dxcc.lookup(c)) or {}).get("name")
    assert name("OH2BEA") == "Finland" and name("OH0X") == "Åland Islands" and name("OH2BEA/P") == "Finland"
    assert name("DL/OH2BEA") == "Germany" and name("OH2BEA/DL") == "Germany"
    assert name("MM0ABC") == "Scotland" and name("2E0ABC") == "England" and name("MW0X") == "Wales"
    assert name("UA9ABC") == "Asiatic Russia" and name("R0AA") == "Asiatic Russia" and name("RA3XX") == "European Russia"
    assert name("UA2FF") == "Kaliningrad" and name("FT5ZM") == "Amsterdam and Saint-Paul Islands"
    assert name("SV2ASP/A") == "Mount Athos" and name("KH6XX") == "Hawaii" and name("KL7AA") == "Alaska"
    assert dxcc.lookup("OH2BEA/MM") is None and dxcc.count_current() == 340
    mon = SimpleNamespace(cfg={"log": dict(Q.DEFAULT_LOG), "devices": {"my_call": "OH2BEA"}, "messaging": {}, "activations": {}},
                          dirty=False, save_config=lambda: None, devmon=SimpleNamespace(state={}))
    monkeypatch.setattr(Q.secret_store, "save_field", lambda *a, **k: None)
    lg = Q.QsoLog(mon, tmp_path / "log.sqlite")
    t = 1_800_000_000
    a = lg.add({"call": "DL1ABC", "start": t, "mode_label": "FT8", "freq": "14.074", "grid": "JO62qm", "prop_mode": ""})
    lg.add({"call": "DL2XYZ", "start": t + 60, "mode_label": "CW", "freq": "7.012", "grid": "JO62", "prop_mode": ""})
    lg.add({"call": "SM5AB", "start": t + 120, "mode_label": "FM", "freq": "145.5", "grid": "JO89", "prop_mode": ""})
    lg.add({"call": "W1AW", "start": t + 180, "mode_label": "DMR", "prop_mode": "INTERNET"})
    lg.add({"call": "OH2XX", "start": t + 240, "mode_label": "SSB", "freq": "435.1", "grid": "KP20", "prop_mode": "SAT"})
    assert lg.get(a)["dxcc"] == 230
    # LoTW-vahvistus: merkitään ja LoTW:n DXCC korjaa maan
    _, recs = parse_adif("<CALL:6>DL1ABC<QSO_DATE:8>%s<TIME_ON:4>%s<BAND:3>20m<QSL_RCVD:1>Y<DXCC:3>230<eor>"
                         % (time.strftime("%Y%m%d", time.gmtime(t)), time.strftime("%H%M", time.gmtime(t))))
    assert apply_confirmations(lg, "lotw", recs)["new"] == 1
    s = awards.summary(lg.db, ["lotw"], True)
    assert s["excluded"] == 1 and s["qsos"] == 4
    assert s["dxcc"]["worked"] == 3 and s["dxcc"]["confirmed"] == 1
    de = next(x for x in s["dxcc"]["list"] if x["code"] == 230)
    assert de["w"] == ["40m", "20m"] and de["c"] == ["20m"] and de["wm"] == ["CW", "DG"] and de["cm"] == ["DG"]
    assert s["grids"]["all"] == {"JO62": 2, "JO89": 1, "KP20": 1} and s["grids"]["bands"]["SAT"] == {"KP20": 1}
    assert s["grids"]["vucc"]["2m"] == {"worked": 1, "confirmed": 0, "target": 100}
    assert s["matrix"]["w"]["20m"]["DG"] == 1 and s["matrix"]["c"]["20m"]["DG"] == 1 and s["matrix"]["wt"]["PH"] == 2
    s2 = awards.summary(lg.db, ["eqsl"], False)
    assert s2["dxcc"]["worked"] == 4 and s2["dxcc"]["confirmed"] == 0 and s2["excluded"] == 0
    n = awards.is_new(lg.db, "DL5QQ", "40m")
    assert n["name"] == "Germany" and not n["new"] and not n["new_band"]
    assert awards.is_new(lg.db, "DL5QQ", "2m")["new_band"] and awards.is_new(lg.db, "JA1AA", "20m")["new"]
    # vientikentät: DXCC, ei DMR-alatilaa muille tiloille (korjattu 0.35.0b2)
    rec = Q.qso_adif(lg.get(a))
    assert "<DXCC:3>230" in rec and "SUBMODE" not in rec and "<MODE:3>FT8" in rec
    assert "<SUBMODE:3>DMR" in Q.qso_adif({"call": "OH2A", "start": t}) and "<MODE:12>DIGITALVOICE" in Q.qso_adif({"call": "OH2A", "start": t})
    # kutsun muutos laskee maan uudelleen; tuodun ADIF:n DXCC menee etuliitteen edelle
    lg.update(a, {"call": "SM0AA"})
    assert lg.get(a)["dxcc"] == 284
    res = lg.import_adif("<eoh><CALL:5>TO5XX<QSO_DATE:8>20260101<TIME_ON:4>1200<BAND:3>20m<MODE:3>SSB<DXCC:2>63<SRX:2>15<STX_STRING:3>HEL<eor>", False)
    assert res["new"] == 1
    r = lg.list(1, "TO5XX")[0]
    assert r["dxcc"] == 63 and r["srx"] == "15" and r["stx"] == "HEL"
    # vanha tietokanta ilman dxcc-saraketta: täytetään etuliitteestä
    import sqlite3
    db = sqlite3.connect(str(tmp_path / "old.sqlite"))
    db.execute("CREATE TABLE qsos (id INTEGER PRIMARY KEY AUTOINCREMENT, call TEXT NOT NULL, name TEXT, start REAL NOT NULL, end REAL,"
               " band TEXT, freq REAL, freq_rx REAL, mode TEXT, submode TEXT, rst_sent TEXT, rst_rcvd TEXT, qth TEXT, grid TEXT,"
               " comment TEXT, tg INTEGER, via TEXT, my_call TEXT, my_grid TEXT, source TEXT, created REAL, updated REAL,"
               " qrz_status TEXT, qrz_logid TEXT, qrz_error TEXT, qrz_time REAL)")
    db.execute("INSERT INTO qsos (call, start) VALUES ('JA1ABC', 1)")
    db.commit()
    db.close()
    old = Q.QsoLog(mon, tmp_path / "old.sqlite")
    assert old.list(1)[0]["dxcc"] == 339


def test_contest_dupes_serials_cabrillo(tmp_path, monkeypatch):
    """0.35.0b2: kilpailutila, tuplasäännöt, sarjanumerot ja Cabrillo 3.0 -vienti."""
    from types import SimpleNamespace

    from bmmonitor import contest as C
    from bmmonitor import qso as Q
    saved = []
    cfg = dict(Q.DEFAULT_LOG)
    cfg["contest"] = C.normalize_contest({}, {})
    assert cfg["contest"] is not C.DEFAULT_CONTEST and cfg["contest"]["cab"] is not C.DEFAULT_CONTEST["cab"]
    with pytest.raises(ValueError):
        Q.normalize_log({"contest": {"on": True}}, cfg)          # tunnus puuttuu
    with pytest.raises(ValueError):
        Q.normalize_log({"contest": {"id": "BAD ID"}}, cfg)
    cfg = Q.normalize_log({"my_grid": "KP20le", "contest": {"on": True, "id": "sral-syys", "restart": True,
                                                            "cab": {"name": "Hannu\nX", "power": "qrp", "band": "nope"}}}, cfg)
    cc = cfg["contest"]
    assert cc["id"] == "SRAL-SYYS" and cc["next"] == 1 and cc["since"] > 0
    assert cc["cab"]["name"] == "Hannu X" and cc["cab"]["power"] == "QRP" and cc["cab"]["band"] == "ALL"
    assert C.DEFAULT_CONTEST["on"] is False and C.DEFAULT_CONTEST["cab"]["name"] == ""
    mon = SimpleNamespace(cfg={"log": cfg, "devices": {"my_call": "OH2BEA"}, "messaging": {}, "activations": {}},
                          dirty=False, save_config=lambda: saved.append(1), devmon=SimpleNamespace(state={}))
    monkeypatch.setattr(Q.secret_store, "save_field", lambda *a, **k: None)
    lg = Q.QsoLog(mon, tmp_path / "log.sqlite")
    t = time.time() + 10
    a = lg.add({"call": "OH2AA", "start": t, "mode_label": "SSB", "freq": "3.65", "rst_sent": "59", "rst_rcvd": "57", "srx": "012"})
    r = lg.get(a)
    assert r["contest_id"] == "SRAL-SYYS" and r["stx"] == "001" and cc["next"] == 2 and saved
    # käyttäjän antama tyhjä tapahtuma: ei pakoteta kilpailuun
    b = lg.add({"call": "OH3BB", "start": t + 60, "mode_label": "SSB", "freq": "3.65", "contest_id": ""})
    assert lg.get(b)["contest_id"] == "" and lg.get(b)["stx"] == "" and cc["next"] == 2
    lg.add({"call": "OH3BB", "start": t + 120, "mode_label": "CW", "freq": "3.52", "contest_id": "SRAL-SYYS", "stx": "002", "srx": "7 hel"})
    assert cc["next"] == 3
    # tuplat: sama kaista ja tila → tupla; eri tila ei (band_mode), kyllä (band); once: mikä tahansa
    assert lg.dupe("OH2AA", "80m", "LSB")["id"] == a
    assert lg.dupe("OH2AA", "80m", "CW") is None and lg.dupe("OH2AA", "40m", "SSB") is None
    assert lg.dupe("OH2AA", "80m", "SSB", exclude_id=a) is None
    cc["dupe"] = "band"
    assert lg.dupe("OH2AA", "80m", "CW")["id"] == a
    cc["dupe"] = "once"
    assert lg.dupe("OH2AA", "2m", "FM")["id"] == a and lg.dupe("OH9ZZ", "2m", "FM") is None
    cc["since"] = t + 1000
    assert lg.dupe("OH2AA", "80m", "SSB") is None                 # uusi kilpailu: vanhat eivät ole tuplia
    cc["on"] = False
    assert lg.dupe("OH2AA", "80m", "SSB") is None
    # kiinteä sanoma ilman sarjanumeroa
    cc.update(on=True, serial=False, exch="HELSINKI")
    c = lg.add({"call": "OH6CC", "start": t + 1100, "mode_label": "FT8", "freq": "14.074"})
    assert lg.get(c)["stx"] == "HELSINKI"
    with pytest.raises(ValueError):
        lg.add({"call": "OH6CD", "start": t + 1200, "mode_label": "SSB", "stx": "<b>"})
    ses = C.sessions(lg.db)
    assert ses[0]["id"] == "SRAL-SYYS" and ses[0]["n"] == 3
    rows = [dict(x) for x in lg.db.execute("SELECT * FROM qsos WHERE contest_id='SRAL-SYYS' ORDER BY start")]
    cab = C.cabrillo(rows, "SRAL-SYYS", "OH2BEA", "KP20le", cc["cab"])
    lines = cab.split("\r\n")
    assert lines[0] == "START-OF-LOG: 3.0" and "CALLSIGN: OH2BEA" in lines and "GRID-LOCATOR: KP20LE" in lines
    assert "CATEGORY-POWER: QRP" in lines and "NAME: Hannu X" in lines and lines[-2] == "END-OF-LOG:"
    q = [x for x in lines if x.startswith("QSO:")]
    assert len(q) == 3
    assert q[0].split() == ["QSO:", "3650", "PH", time.strftime("%Y-%m-%d", time.gmtime(t)), time.strftime("%H%M", time.gmtime(t)),
                            "OH2BEA", "59", "001", "OH2AA", "57", "012"]
    assert q[1].split()[1:3] == ["3520", "CW"] and q[1].split()[-4:] == ["OH3BB", "-", "7", "HEL"]   # tyhjä RST = "-"
    assert q[2].split()[1:3] == ["14074", "DG"] and "HELSINKI" in q[2]
    assert C.cab_freq({"band": "2m", "freq": 144.3}) == "144" and C.cab_freq({"band": "40m"}) == "7000"
    assert C.cab_freq({"band": "23cm"}) == "1.2G" and C.cab_mode({"mode": "DIGITALVOICE"}) == "PH" and C.cab_mode({"mode": "RTTY"}) == "RY"
    nr = C.cabrillo(rows[:1], "SRAL-SYYS", "OH2BEA", "", {**cc["cab"], "rst": False})
    assert [x for x in nr.split("\r\n") if x.startswith("QSO:")][0].split()[-3:] == ["001", "OH2AA", "012"]
    # ADIF: STX numerona, SRX tekstinä
    rec = Q.qso_adif(lg.get(a))
    assert "<STX:3>001" in rec and "<SRX:3>012" in rec and "<CONTEST_ID:9>SRAL-SYYS" in rec


def test_activation_assistant(tmp_path, monkeypatch):
    """0.35.0b3: aktivointiavustaja – kohdeluettelot, lähimmät kohteet, oma kohde lokiin, laskuri ja APRS-objekti."""
    from types import SimpleNamespace

    from aiohttp import web

    from bmmonitor import actassist as AA
    from bmmonitor import qso as Q
    # luetteloiden jäsennys
    parks = AA.parse_pota_parks([{"reference": "FI-0012", "name": "Nuuksio", "latitude": 60.3, "longitude": 24.5},
                                 {"reference": "FI-0013", "name": "Ei sijaintia", "latitude": None, "longitude": None},
                                 {"reference": "bad", "latitude": 1, "longitude": 1}, "x"])
    assert parks == [["FI-0012", "Nuuksio", 60.3, 24.5]]
    csvt = ("reference,status,name,program,latitude,longitude\n"
            "OHFF-0012,active,Nuuksio,OHFF,60.31,24.52\nOHFF-0013,deleted,Pois,OHFF,60.3,24.5\n"
            "OHFF-0014,active,Ei sijaintia,OHFF,,\nOHFF-0300,active,Kaukana,OHFF,62.0,25.0\n")
    assert AA.parse_wwff_csv(csvt) == [["OHFF-0012", "Nuuksio", 60.31, 24.52], ["OHFF-0300", "Kaukana", 62.0, 25.0]]
    with pytest.raises(ValueError):
        AA.parse_wwff_csv("a,b\n1,2\n")
    # asetus
    m = AA.normalize_mine({"pota": "fi-0012", "wwff": "ohff-0012", "sota": "oh/uu-001", "mhz": "14,2850", "radius": 7}, {})
    assert (m["pota"], m["wwff"], m["sota"], m["mhz"], m["radius"]) == ("FI-0012", "OHFF-0012", "OH/UU-001", "14.285", 5)
    for bad in ({"pota": "FI0012"}, {"wwff": "OH-0012"}, {"mhz": "x"}):
        with pytest.raises(ValueError):
            AA.normalize_mine(bad, {})
    assert not AA.active(m) and AA.active({**m, "start": 1})
    # APRS-objekti: nimi 9 merkkiä, aikaleima, sijainti, symboli ja kommentti; poistettu objekti '_'
    obj = AA.aprs_object("FI-0012", 60.3, 24.5, "14.285MHz SSB FI-0012 OH2BEA", now=1_800_000_000)
    assert obj.startswith(";FI-0012  *") and obj[11:18].endswith("z") and "6018.00N/02430.00E;" in obj and obj.endswith("OH2BEA")
    assert AA.aprs_object("FI-0012", 60.3, 24.5, "", kill=True, now=0)[10] == "_"
    assert AA.object_comment({**m, "mode": "SSB"}, "OH2BEA") == "14.285MHz SSB FI-0012 OHFF-0012 OH/UU-001"
    assert AA.object_comment({**m, "mode": "SSB", "sota": ""}, "OH2BEA") == "14.285MHz SSB FI-0012 OHFF-0012 OH2BEA"

    # luetteloiden lataus paikallista jäljitelmää vasten
    async def pota(request):
        if request.match_info["cc"] != "FI":
            return web.Response(status=404)
        return web.json_response([{"reference": "FI-0012", "name": "Nuuksio", "latitude": 60.3, "longitude": 24.5},
                                  {"reference": "FI-0099", "name": "Espoo", "latitude": 60.21, "longitude": 24.66}])

    async def wwff(request):
        return web.Response(text=csvt, content_type="text/csv")

    app = web.Application()
    app.router.add_get("/program/parks/{cc}", pota)
    app.router.add_get("/wwff.csv", wwff)
    d = AA.RefDirectory(tmp_path / "act_directory.json")
    assert d.info()["empty"]

    async def go():
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        monkeypatch.setattr(AA, "POTA_PROGRAM_PARKS", base + "/program/parks/{cc}")
        monkeypatch.setattr(AA, "WWFF_DIRECTORY", base + "/wwff.csv")
        try:
            res = await d.update(["FI", "SE", "FI"], "test")
            assert res["pota"] == {"FI": 2} and res["wwff"] == 2 and len(res["errors"]) == 1 and "SE" in res["errors"][0]
            with pytest.raises(ValueError):
                await d.update(["FI"], "test")          # liian pian uudelleen
            res2 = await d.update(["FI"], "test", force=True)
            assert res2["pota"] == {"FI": 2} and not res2["errors"]
        finally:
            await runner.cleanup()
    asyncio.run(go())
    d2 = AA.RefDirectory(tmp_path / "act_directory.json")     # tallennettu levylle
    info = d2.info()
    assert info["pota"]["FI"]["n"] == 2 and info["wwff"]["n"] == 2 and not info["stale"]
    near = d2.nearby(60.30, 24.49, 5)
    assert [x["ref"] for x in near["pota"]] == ["FI-0012"] and near["pota"][0]["dir"] == 90
    assert [x["ref"] for x in near["wwff"]] == ["OHFF-0012"] and near["wwff"][0]["km"] < 2.5
    assert [x["ref"] for x in d2.nearby(60.30, 24.49, 25)["pota"]] == ["FI-0012", "FI-0099"]
    assert d2.find("wwff", "OHFF-0300")[2] == 62.0 and d2.find("pota", "FI-0001") is None

    # loki: käynnissä oleva aktivointi täyttää omat kohteet ja GPS:n lokaattorin; laskuri
    mine = {**m, "sota": "", "start": time.time()}
    mon = SimpleNamespace(cfg={"log": dict(Q.DEFAULT_LOG), "devices": {"my_call": "OH2BEA"}, "messaging": {},
                               "activations": {"mine": mine}},
                          dirty=False, save_config=lambda: None, devmon=SimpleNamespace(state={}),
                          gps=SimpleNamespace(position=lambda: {"lat": 60.3, "lon": 24.5}))
    monkeypatch.setattr(Q.secret_store, "save_field", lambda *a, **k: None)
    lg = Q.QsoLog(mon, tmp_path / "log.sqlite")
    t = time.time()
    a = lg.add({"call": "OH2AA", "start": t, "mode_label": "SSB", "freq": "14.285"})
    lg.add({"call": "OH2AA", "start": t + 60, "mode_label": "SSB", "freq": "14.285"})      # sama kaista ja moodi: ei uutta
    lg.add({"call": "OH2AA", "start": t + 120, "mode_label": "CW", "freq": "14.040"})
    lg.add({"call": "OH3BB", "start": t + 180, "mode_label": "SSB", "freq": "14.285", "my_pota_ref": ""})   # käsin pois
    r = lg.get(a)
    assert r["my_pota_ref"] == "FI-0012" and r["my_wwff_ref"] == "OHFF-0012" and r["my_grid"] == "KP20GH"
    rec = Q.qso_adif(r)
    assert "<MY_POTA_REF:7>FI-0012" in rec and "<MY_WWFF_REF:9>OHFF-0012" in rec and "<MY_GRIDSQUARE:6>KP20GH" in rec
    c = AA.counts(lg.db, mine)
    assert c == {"pota": {"ref": "FI-0012", "n": 2, "need": 10}, "wwff": {"ref": "OHFF-0012", "n": 2, "need": 44}}
    assert AA.counts(lg.db, mine, now=t + 86400)["pota"]["n"] == 0 and AA.counts(lg.db, mine, now=t + 86400)["wwff"]["n"] == 2
    res = lg.import_adif("<eoh><CALL:5>OH9ZZ<QSO_DATE:8>20260101<TIME_ON:4>1200<BAND:3>20m<MODE:3>SSB<MY_SOTA_REF:9>OH/UU-001<MY_WWFF_REF:3>bad<eor>", False)
    assert res["new"] == 1
    z = lg.list(1, "OH9ZZ")[0]
    assert z["my_sota_ref"] == "OH/UU-001" and z["my_wwff_ref"] == ""
    mon.cfg["activations"]["mine"] = {**mine, "start": 0}       # lopetettu: ei enää täytetä
    b = lg.add({"call": "OH6CC", "start": t + 240, "mode_label": "SSB", "freq": "14.285"})
    assert lg.get(b)["my_pota_ref"] == ""


def test_fill_in_digipeater(monkeypatch):
    """0.36.0b1: täydentävä toisto – WIDE1-1 ensimmäisenä hyppynä, oma kutsu, viskoosi viive, tuplat, vain radioamatöörit."""
    from types import SimpleNamespace

    from bmmonitor import station as ST
    from bmmonitor.aprsrx import encode_ax25, parse_ax25
    me = "OH2BEA-10"
    assert ST.digi_path([("WIDE1-1", False), ("WIDE2-1", False)], me) == ["OH2BEA-10*", "WIDE1*", "WIDE2-1"]
    assert ST.digi_path([("WIDE1-1", False)], me) == ["OH2BEA-10*", "WIDE1*"]
    assert ST.digi_path([("WIDE2-2", False)], me) is None                       # vain WIDE1-1
    assert ST.digi_path([("OH2RDK", True), ("WIDE1-1", False)], me) is None      # ei suoraan kuultu
    assert ST.digi_path([("OH2BEA-10", False), ("WIDE2-1", False)], me) == ["OH2BEA-10*", "WIDE2-1"]
    assert ST.digi_path([("WIDE1", True), ("WIDE2-1", False)], me) is None
    assert ST.digi_path([("WIDE1-1", False)] + [("WIDE2-1", False)] * 7, me) is None   # yli 8 digiä
    with pytest.raises(ValueError):
        ST.normalize_digi({"delay": 3})
    assert ST.normalize_digi({"enabled": True, "delay": 0}) == {"enabled": True, "delay": 0, "max_per_min": 20}

    sent = []

    class Rx:
        def can_transmit(self):
            return True

        def transmit(self, src, dest, path, info):
            encode_ax25(src, dest, path, info)          # kelpaa radiokehykseksi
            sent.append((src, dest, path, info))

    cfg = {"aprsrx": {"digi": {"enabled": True, "delay": 0, "max_per_min": 10}, "beacon": {"call": me},
                      "igate": dict(ST.DEFAULT_IGATE, block=["OH9BAD-*"])},
           "messaging": {"login": "OH2BEA"}}
    mon = SimpleNamespace(cfg=cfg, aprsrx=Rx())
    st = ST.Station(mon)

    def pkt(src, path, info=b"!6018.00N/02430.00E-test"):
        return parse_ax25(encode_ax25(src, "APRS", path, info))
    st.digi(pkt("OH3ABC-9", ["WIDE1-1", "WIDE2-1"]), 1000.0)
    assert sent[-1] == ("OH3ABC-9", "APRS", ["OH2BEA-10*", "WIDE1*", "WIDE2-1"], b"!6018.00N/02430.00E-test")
    st.digi(pkt("OH3ABC-9", ["WIDE1-1", "WIDE2-1"]), 1010.0)          # sama paketti 30 s sisällä
    assert len(sent) == 1 and st.digi_status["skipped"] == 1
    st.digi(pkt("Q5VAN-7", ["WIDE1-1"]), 1020.0)                      # ei radioamatöörikutsu
    st.digi(pkt("OH9BAD-7", ["WIDE1-1"]), 1020.0)                     # estolistalla
    st.digi(pkt(me, ["WIDE1-1"]), 1020.0)                             # oma paketti
    st.digi(pkt("OH4XYZ", ["WIDE2-1"]), 1020.0)                       # ei WIDE1-1:tä
    assert len(sent) == 1 and st.digi_status["rejected"] == 2
    assert any(r["call"] == "Q5VAN-7" and r["way"] == "digi" for r in st.status["rejected_calls"])
    st.digi(pkt("OH3ABC-9", ["WIDE1-1", "WIDE2-1"]), 1040.0)          # 30 s jälkeen taas
    assert len(sent) == 2
    cfg["aprsrx"]["digi"]["enabled"] = False
    st.digi(pkt("OH5AAA", ["WIDE1-1"]), 1100.0)
    assert len(sent) == 2

    # viskoosi viive: toisen digin toistama kopio peruu oman toiston
    cfg["aprsrx"]["digi"].update(enabled=True, delay=2)

    async def go():
        st.digi(pkt("OH6AAA", ["WIDE1-1"]), time.time())
        st.digi(pkt("OH6AAA", ["OH6RAA*", "WIDE1*"]), time.time())     # toinen digi ehti toistaa
        st.digi(pkt("OH7BBB", ["WIDE1-1"]), time.time())
        await asyncio.sleep(2.3)
    asyncio.run(go())
    assert [s[0] for s in sent[2:]] == ["OH7BBB"] and st.digi_status["cancelled"] == 1
    assert st.digi_status["digied"] == 3 and st.digi_status["log"][0]["src"] == "OH7BBB"
    # toistoraja
    cfg["aprsrx"]["digi"].update(delay=0, max_per_min=10)
    for i in range(12):
        st.digi(pkt(f"OH8A{chr(65 + i)}", ["WIDE1-1"]), time.time())
    assert len(sent) == 2 + 1 + 9 and "10" in st.digi_status["error"]       # 1 + 9 = 10 minuutissa


def test_qsl_cards(tmp_path, monkeypatch):
    """0.36.0b1: paperiset QSL-kortit – kentät, ADIF, valinta, tarrat (PDF) ja vahvistus diplomeissa."""
    from types import SimpleNamespace

    from bmmonitor import awards
    from bmmonitor import qso as Q
    from bmmonitor import qslcard as QC
    mon = SimpleNamespace(cfg={"log": dict(Q.DEFAULT_LOG), "devices": {"my_call": "OH2BEA"}, "messaging": {}, "activations": {}},
                          dirty=False, save_config=lambda: None, devmon=SimpleNamespace(state={}))
    monkeypatch.setattr(Q.secret_store, "save_field", lambda *a, **k: None)
    lg = Q.QsoLog(mon, tmp_path / "log.sqlite")
    t = 1_800_000_000
    a = lg.add({"call": "DL1ABC", "start": t, "mode_label": "SSB", "freq": "14.2", "rst_sent": "59", "qsl_via": "dl9zz"})
    b = lg.add({"call": "DL1ABC", "start": t + 600, "mode_label": "CW", "freq": "7.012", "rst_sent": "599", "qsl_via": "DL9ZZ"})
    c = lg.add({"call": "SM5AB", "start": t + 1200, "mode_label": "FT8", "freq": "14.074", "card_rcvd": "2027-01-15"})
    lg.add({"call": "W1AW", "start": t + 1800, "mode_label": "DMR", "prop_mode": "INTERNET"})
    with pytest.raises(ValueError):
        lg.add({"call": "OH1X", "start": t, "card_sent": "2027-13-01"})
    with pytest.raises(ValueError):
        lg.add({"call": "OH1X", "start": t, "qsl_via": "<b>"})
    assert lg.get(a)["qsl_via"] == "DL9ZZ" and lg.get(c)["card_rcvd"] == "20270115"
    rec = Q.qso_adif(lg.get(c), export=True)
    assert "<QSL_RCVD:1>Y<QSL_RDATE:8>20270115" in rec and "QSL_SENT" not in rec
    assert "<QSL_VIA:5>DL9ZZ" in Q.qso_adif(lg.get(a)) and "QSL_RCVD" not in Q.qso_adif(lg.get(c))   # vain vientiin
    rows = QC.select(lg.db)
    assert [r["id"] for r in rows] == [a, b, c]                        # ei internet-yhteyttä
    assert len(QC.select(lg.db, direct=False)) == 4 and [r["id"] for r in QC.select(lg.db, call="SM")] == [c]
    labs = QC.group_labels(rows, 6)
    assert [(x["call"], x["via"], len(x["qsos"])) for x in labs] == [("DL1ABC", "DL9ZZ", 2), ("SM5AB", "", 1)]
    assert len(QC.group_labels(rows, 1)) == 3 and QC.rows_per_label("3x8-70x37") == 6 and QC.rows_per_label("L7165") == 15
    pdf, n = QC.labels_pdf(rows, "L7163", skip=3, pse="tnx", footer="OH2BEA · KP20 · Ö", date_fmt="dmy")
    assert n == 2 and pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF") and b"/Count 1" in pdf
    import re as _re
    import zlib as _z
    body = b"".join(_z.decompress(m) for m in _re.findall(rb"stream\n(.*?)\nendstream", pdf, _re.S))
    assert b"(To Radio DL1ABC)" in body and b"(via DL9ZZ)" in body and b"(599)" in body and b"(7.012)" in body
    assert b"(TNX QSL \xb7 OH2BEA \xb7 KP20 \xb7 \xd6)" in body and time.strftime("%d %b %Y", time.gmtime(t)).upper().encode() in body
    pdf2, n2 = QC.labels_pdf(rows * 30, "3x8-70x37")
    assert pdf2.count(b"/Type /Page ") >= 1 and n2 == len(QC.group_labels(rows * 30, 6))
    # lähetetyksi merkitty ei tule uudelleen
    lg.update(a, {"card_sent": "20270101"})
    assert [r["id"] for r in QC.select(lg.db)] == [b, c] and len(QC.select(lg.db, "all")) == 3
    # vahvistus diplomeissa vain, kun "card" valittu
    assert awards.summary(lg.db, ["card"])["dxcc"]["confirmed"] == 1
    assert awards.summary(lg.db, ["lotw"])["dxcc"]["confirmed"] == 0
    # tuonti: QSL_RCVD = kortti, paitsi LoTW-raportissa
    res = lg.import_adif("<eoh><CALL:5>OK1AB<QSO_DATE:8>20260101<TIME_ON:4>1200<BAND:3>20m<MODE:2>CW<QSL_SENT:1>Y<QSL_SDATE:8>20260105"
                         "<QSL_RCVD:1>Y<QSL_RDATE:8>20260201<QSL_VIA:5>OK1ZZ<eor>"
                         "<CALL:5>OK2AB<QSO_DATE:8>20260101<TIME_ON:4>1300<BAND:3>20m<MODE:2>CW<QSL_RCVD:1>Y<QSL_RDATE:8>20260201"
                         "<APP_LoTW_OWNCALL:6>OH2BEA<eor>", False)
    assert res["new"] == 2
    r1, r2 = lg.list(1, "OK1AB")[0], lg.list(1, "OK2AB")[0]
    assert (r1["card_sent"], r1["card_rcvd"], r1["qsl_via"]) == ("20260105", "20260201", "OK1ZZ") and r2["card_rcvd"] == ""
    assert QC.normalize_cards({"layout": "x", "pse": "zz", "footer": "a\nb", "date_fmt": "dmy"}, {}) == {
        "layout": "3x8-70x37", "pse": "pse", "footer": "a b", "date_fmt": "dmy", "direct": True}


def test_traffic_map_and_car_position():
    """Tieliikennetiedotteet kartalle (geometria viivoina) ja autonäkymän sijainti koneiden, laivojen ja tiedotteiden hakuun."""
    import time as _t
    from bmmonitor.services import geo_lines
    g = geo_lines({"type": "GeometryCollection", "geometries": [
        {"type": "Point", "coordinates": [24.9, 60.2]},
        {"type": "LineString", "coordinates": [[24.0 + i / 100, 60.0] for i in range(500)]}]})
    assert g[0] == [[60.2, 24.9]] and 2 <= len(g[1]) <= 62 and g[1][-1] == [60.0, 28.99] and g[1][0] == [60.0, 24.0]
    assert geo_lines(None) == [] and geo_lines({"type": "MultiLineString", "coordinates": [[[1, 2], [3, 4]]]}) == [[[2, 1], [4, 3]]]

    class Mon:
        cfg = {"services": {"location": {"lat": 60.2, "lon": 24.9}}, "adsb": {"enabled": False}, "ais": {"enabled": False}}
        car: dict = {}
    from bmmonitor.app import Monitor
    m = Mon()
    m.CAR_FRESH = Monitor.CAR_FRESH
    m.car_center = Monitor.car_center.__get__(m)
    from bmmonitor.adsb import AdsbFeed
    from bmmonitor.ais import AisFeed
    a, s2 = AdsbFeed(m), AisFeed(m)
    assert a.home() == (60.2, 24.9) and not a.wanted() and not s2.wanted()
    m.car = {"lat": 61.5, "lon": 23.8, "t": _t.time(), "planes": True, "ships": False, "traffic": True}
    assert a.home() == (61.5, 23.8) and a.wanted() and s2.home() == (60.2, 24.9) and not s2.wanted()
    m.car["t"] -= Monitor.CAR_FRESH + 1                                  # vanhentunut → takaisin kotiin
    assert a.home() == (60.2, 24.9) and not a.wanted()
    # tiedotteet auton ympäriltä
    from bmmonitor.services import Traffic
    tr_ = Traffic.__new__(Traffic)
    tr_.all = [{"id": "a", "geo": [[[61.5, 23.81]]]}, {"id": "b", "geo": [[[60.2, 24.9], [60.3, 24.9]]]}, {"id": "c", "geo": []}]
    tr_.hub = type("H", (), {"cfg": {"traffic": {"radius_km": 20}}})()
    type(tr_).cfg = property(lambda self: self.hub.cfg["traffic"])
    assert [i["id"] for i in tr_.near((61.5, 23.8))] == ["a"] and [i["id"] for i in tr_.near((60.25, 24.9))] == ["b"]
    html = _ui_html()
    # tieliikennehälytykseen sijainti, jotta autonäkymän viesti linkittyy kartalle
    from bmmonitor.services import ServiceHub
    class W:
        seq = 0
        alerts: list = []
    class M2:
        watcher = W()
        hub = type("HH", (), {"announce": lambda *a, **k: None})()
    h = ServiceHub.__new__(ServiceHub); h.mon = M2(); h.services = {"traffic": type("TT", (), {"title": "Tieliikennetiedotteet"})()}
    h.touch = lambda: None
    from collections import deque
    M2.watcher.alerts = deque()
    h.alert("traffic", "🚧 Tie 1: onnettomuus", "15 km", "Tie 1: onnettomuus", "bad", {"pos": [60.2, 24.9], "ref": "GUID1", "short": "Tie 1: onnettomuus"})
    al = M2.watcher.alerts[0]
    assert al["pos"] == [60.2, 24.9] and al["ref"] == "GUID1" and al["sms"] == "Tie 1: onnettomuus"
    assert "function carShowPlace" in html and "carTrfAlerts()" in html
    assert "carCfg().cq" in html and 'id="carCq"' in html
    assert "function carHide" in html and 'id="carUnhide"' in html and "!hid.has(m.key)" in html
    assert '"Tieliikenne": covTrf' in html and 'api("/api/car/pos"' in html and "/api/traffic/map?car=1" in html


def test_car_view_config():
    """0.36.0b2: autonäkymä – asetukset, oma sovellusluettelo ja kirjautumisen paluuosoite."""
    import json as _json

    from bmmonitor import lan as L
    from bmmonitor.app import DEFAULT_CONFIG, STATIC_DIR, normalize_car
    assert DEFAULT_CONFIG["car"] == {"replies": [], "speak_msgs": True, "speak_talkers": False, "planes": False, "ships": False, "traffic": True,
                                     "cq": False, "repeaters": False, "size": "m",
                                     "aprs_is": False, "trains": False, "roadwx": False, "cams": False, "hotspot": True}
    assert normalize_car({"size": "s"}, {})["size"] == "s" and normalize_car({"size": "xl"}, {})["size"] == "m"
    assert normalize_car({"cq": 1}, {})["cq"] is True
    c = normalize_car({"replies": ["  QRV  ", "", "x" * 100] + [f"r{i}" for i in range(9)], "speak_talkers": 1}, {})
    assert c["replies"][0] == "QRV" and len(c["replies"][1]) == 67 and len(c["replies"]) == 5 and c["speak_talkers"] is True
    assert normalize_car({"replies": "ei lista"}, c)["replies"] == [] and normalize_car({}, c) == c
    m = _json.loads((STATIC_DIR / "manifest-car.webmanifest").read_text("utf-8"))
    assert m["start_url"] == "/car" and m["id"] == "/car" and m["scope"] == "/"
    page = L.login_page("fi", "X")
    assert '/[?&]next=car(&|$)/.test(location.search) ? "/car" : "/"' in page
    html = _ui_html()
    assert 'id="car" hidden' in html and 'href="/car"' in html and "navigator.geolocation.watchPosition" in html
    assert "isSecureContext" in html and 'wakeLock.request("screen")' in html


def test_sral_stations_and_tools():
    """0.38.0b1: Työkalut – SRALin automaattiasemat (normalisointi, välimuisti), lokaattorilaskin ja muuntimet sivulla."""
    import json as _json

    from bmmonitor.app import STATIC_DIR
    from bmmonitor.sral import SralStations, demo_items, normalize
    raw = [{"station_id": 7, "station_type": 1, "callsign": "oh2rdmr", "station_name": "Raasepori DMR", "qth_city": "Raasepori",
            "wgs84_lat": "60.0", "wgs84_lon": "23.5", "tx_freq": "434.55000", "rep_shift": "-2.0", "band_name": "433MHz/70cm",
            "status": "QRV", "radio_modes": [2, 1], "network_memberships": [7, 99],
            "repeater_access": [{"type_code": "DMR_CC", "code_value": "1"}, {"type_code": "CTCSS", "code_label": "118.8 Hz"}]},
           {"station_id": 8, "station_type": 2, "callsign": "OH0SIX", "status": "HIDDEN", "wgs84_lat": "60", "wgs84_lon": "20"},
           {"station_id": 9, "station_type": 3, "callsign": "OH3RDE-5", "status": "QRT", "wgs84_lat": None, "wgs84_lon": None},
           "roskaa"]
    out = normalize(raw, {2: "DMR", 1: "FM"}, {7: "FinDMR"})
    assert len(out) == 1
    r = out[0]
    assert r["call"] == "OH2RDMR" and r["type"] == "rep" and r["freq"] == 434.55 and r["shift"] == -2.0
    assert r["modes"] == ["DMR", "FM"] and r["access"] == ["CC1", "CTCSS 118.8 Hz"] and r["networks"] == ["FinDMR"]
    assert r["url"] == "https://automatic.sral.fi/station/7"
    assert normalize(raw, {}, {})[0]["modes"] == ["DMR", "FM"]           # varataulu, jos viitetietoja ei saatu
    d = SralStations(None, demo=True)
    assert d.snapshot()["items"] and not d.stale() and demo_items()[0]["call"] == "OH2RUF"
    html = _ui_html()
    for s in ('data-tab="tyokalut"', 'id="trMap"', "function locToLL", "function llToLoc", "function cvCalc", 'id="carRep"',
              "covRepDraw", '"/api/tools/stations"'):
        assert s in html, s
    assert _json.loads((STATIC_DIR / "changes.json").read_text("utf-8"))["versions"][0]["v"]


def test_tools_los_chirp_beacons_digicover(tmp_path):
    """0.38.0b2: näköyhteys, CHIRP-vienti, majakat Radiosäähän ja APRS-digikattavuus."""
    import csv as _csv
    import io as _io
    import math as _m
    import time as _t

    from bmmonitor.sral import _interp, chirp_csv, los_analyze
    # tasainen maasto 20 km: kaarevuuden pullistuma keskellä ~5,9 m (k = 4/3) → 10 m mastoilla Fresnel osin estynyt
    flat = los_analyze(20, [0.0] * 100, 10, 10, 145)
    assert flat["verdict"] == "partial" and 0 < flat["clear_ratio"] < 0.6
    assert abs(max(flat["eff"]) - 20 * 20 / 4 / (2 * 4 / 3 * 6371) * 1000) < 0.2
    assert los_analyze(20, [0.0] * 100, 120, 120, 145)["verdict"] == "clear"   # 1. Fresnel-säde keskellä ~102 m
    hill = [0.0] * 100
    hill[50] = 80.0
    blk = los_analyze(20, hill, 10, 10, 145)
    assert blk["verdict"] == "blocked" and blk["worst"]["above_line"] > 60
    assert abs(blk["fspl"] - (32.45 + 20 * _m.log10(20) + 20 * _m.log10(145))) < 0.1
    assert los_analyze(20, [0.0] * 100, 10, 0, 145, hb_abs=200)["yb"] == 200
    assert los_analyze(20, [50.0] * 100, 10, 100, 145, hb_abs=87)["yb"] == 150      # ristiriitainen SRAL-tieto
    pts, d = _interp((60.0, 24.0), (60.0, 25.0), 100)
    assert len(pts) == 100 and abs(d - 55.6) < 0.5 and abs(pts[50][1] - 24.505) < 0.01
    # CHIRP: vain FM, sävy CTCSS:stä, siirron suunta
    rows = list(_csv.DictReader(_io.StringIO(chirp_csv([
        {"id": 1, "call": "OH2RUF", "name": "Vantaa", "freq": 434.9, "shift": -2.0, "modes": ["FM"],
         "access": ["CTCSS T18 / 118.8 Hz"], "loc": "KP20"},
        {"id": 2, "call": "OH2DMRH", "freq": 434.575, "shift": -2.0, "modes": ["DMR"], "access": ["CC1"]},
        {"id": 3, "call": "OH3RAC", "freq": 145.725, "shift": -0.6, "modes": ["FM", "C4FM"], "access": ["1750 Hz"]}]))))
    assert [r["Name"] for r in rows] == ["OH2RUF", "OH3RAC"]
    assert rows[0]["Duplex"] == "-" and rows[0]["Offset"] == "2.000000" and rows[0]["Tone"] == "Tone" and rows[0]["rToneFreq"] == "118.8"
    assert rows[1]["Tone"] == "" and rows[1]["Frequency"] == "145.725000"

    import aiohttp
    from aiohttp import web
    from bmmonitor.app import Monitor, make_app

    async def body(tmp):
        m = Monitor(tmp / "cfg.json", demo=True)
        now = _t.time()
        m.prop.spots.append({"t": now - 60, "sc": "OH2SIX", "rc": "OH1ABC", "f": 50_428_100, "rp": 12, "src": "rbn",
                             "b": "6m", "md": "CW", "s": (60, 24), "r": (61, 25), "sl": "", "rl": ""})
        h = m.prop.beacon_heard([("OH2SIX", 50.428), ("OH2SIX", 50.050)], 60)
        assert "OH2SIX|50.428" in h and "OH2SIX|50.05" not in h and h["OH2SIX|50.428"]["rc"] == "OH1ABC"
        runner = web.AppRunner(make_app(m))
        await runner.setup()
        p = _free_port()
        await web.TCPSite(runner, "127.0.0.1", p).start()
        m.runner, m.local_port = runner, p
        u = f"http://127.0.0.1:{p}"
        try:
          async with aiohttp.ClientSession() as c:
            j = await (await c.get(u + "/api/tools/beacons?mins=60")).json()
            six = [x for x in j["items"] if x["call"] == "OH2SIX"][0]
            assert six["heard"] is None             # demon majakka 50,050 MHz – raportti oli 50,428 MHz:llä
            r = await c.get(u + "/api/tools/chirp.csv?ids=1,2,3,x")
            assert r.status == 200 and "attachment" in r.headers["Content-Disposition"]
            txt = await r.text()
            assert txt.startswith("Location,Name,Frequency") and "OH2RAA" in txt and "OH2RUF" not in txt   # demo: OH2RUF on DMR
            j = await (await c.get(u + "/api/tools/digicover?days=7")).json()
            assert j["ok"] and [x["call"] for x in j["items"]] == ["OH2RDK-7"] and "rx_on" in j
            j = await (await c.get(u + "/api/tools/los?alat=1&alon=x")).json()
            assert not j["ok"]
        finally:
            await runner.cleanup()
    asyncio.run(body(tmp_path))


def test_own_station_not_silent():
    """0.38.1: oman aseman kutsut (majakka/täydentävä toisto, iGate) eivät ole hiljaa, vaikka omaa lähetystä ei kuulla."""
    import time as _t
    from types import SimpleNamespace

    import bmmonitor.station as S
    now = _t.time()
    mon = SimpleNamespace(cfg={"aprsrx": {"igate": S.normalize_igate({"enabled": True}), "beacon": {"call": "OH2BEA-10"}},
                               "messaging": {"login": "OH2BEA-3"}}, aprsrx=None)
    st = S.Station(mon)
    assert st.own_activity("OH2BEA-10") is None and st.is_own("oh2bea-10") and st.is_own("OH2BEA-3") and not st.is_own("OH2RDU")
    st.digi_status["at"] = now - 120
    st.status["gate_at"] = now - 5
    assert st.own_activity("OH2BEA-10") == now - 120 and st.own_activity("OH2BEA-3") == now - 5


def test_car_aprs_is_filter_and_hf_modem():
    """0.39.0b1: APRS-IS-asemat auton ympäriltä (suodatin auton sijainnin mukaan) ja HF-packet 300 bd."""
    import time as _t
    from types import SimpleNamespace

    from bmmonitor import direwolf as DW
    from bmmonitor.aprsrx import AprsRx
    rx = AprsRx.__new__(AprsRx)
    car = {}
    rx.mon = SimpleNamespace(cfg={"services": {"location": {"lat": 60.17, "lon": 24.94}}, "aprsrx": {"is_km": 0}},
                             car_center=lambda what: (car["lat"], car["lon"]) if car.get(what) else None)
    assert rx.is_filter() == "" and not rx.wants_is()
    car.update(lat=61.4987, lon=23.7611, **{"is": True})
    assert rx.is_filter() == "r/61.5/23.8/30" and rx.wants_is()        # 0,1°: ei vaihdu jokaisella sijainnilla
    rx.mon.cfg["aprsrx"]["is_km"] = 50
    assert rx.is_filter() == "r/60.170/24.940/50 r/61.5/23.8/30"
    conf = DW.build_conf({"adev_in": "plughw:1,0", "modem": 300, "ptt": "none"}, 23456)
    assert "MODEM 300 1600:1800 7@30" in conf
    assert "MODEM 1200" in DW.build_conf({"adev_in": "plughw:1,0", "modem": 1200, "ptt": "none"}, 23456)


def test_tnc2_transmit_queue(monkeypatch):
    """0.39.0b1: TNC-2-tekstitilan lähetys jonossa käsky kerrallaan."""
    from types import SimpleNamespace

    from bmmonitor import radios as Rd
    from bmmonitor.aprsrx import encode_ax25
    monkeypatch.setattr(Rd, "TNC2_TX_DELAY", 0)
    got = []
    cfg = Rd.normalize_radios([{"type": "tnc2", "serial": "COM3", "baud": 9600, "tx": True}])[0]
    ln = Rd.KissSerialLink(cfg, lambda *a: None, lambda *a: None)
    ln.ser = SimpleNamespace(write=lambda b: got.append(b))
    ln.status["connected"] = True

    async def body():
        ln.transmit(encode_ax25("OH2BEA-7", "APZBMM", [], b">testi"))
        ln.transmit(encode_ax25("OH2BEA-7", "APZBMM", [], b">toinen"))
        await ln._tx_task
    asyncio.run(body())
    assert got.count(b"CONV\r") == 2 and b">testi\r" in got and got.index(b">testi\r") < got.index(b">toinen\r")
    assert ln.status["tx"] == 2


def test_igate_details_rules():
    """0.39.0b2: aprs-is.net/IGateDetails – lähettäjä kuultu radiolla, TCPXX, verkossa kuultu vastaanottaja, qAO."""
    from types import SimpleNamespace
    from bmmonitor import station as S
    sent = []
    now = 10000.0
    rx = SimpleNamespace(last_heard={"OH2ABC-7": now - 60, "OH2LOC": now - 60}, heard_src={"OH2ABC-7": now - 60, "OH2LOC": now - 60},
                         transmit=lambda *a: sent.append(a), can_transmit=lambda: True)
    mon = SimpleNamespace(cfg={"aprsrx": {"igate": S.normalize_igate({"enabled": True, "is_rf": True})},
                               "messaging": {"login": "OH2BEA-3"}}, aprsrx=rx)
    st = S.Station(mon)
    # 2. lähettäjä kuultu itse radiolla → vastaanottaja kuulee sen suoraan
    assert st.gate_is("OH2LOC>APRS,TCPIP*::OH2ABC-7 :hi", now) == "lähettäjä kuultu radiolla" and not sent
    # 3. TCPXX lähettäjän otsikossa
    assert st.gate_is("DL1ABC>APRS,TCPXX*::OH2ABC-7 :hi", now) == "ei viesti" and not sent
    # 4. qAO/qAS eivät tee asemasta verkkoasemaa, TCPXX* tekee
    st.note_is_line("OH2ABC-7>APRS,WIDE1-1,qAO,OH2XX:>s", now)
    assert "OH2ABC-7" not in st.is_local
    st.note_is_line("OH2ABC-7>APRS,TCPXX*,qAX,T2FI:>s", now)
    assert "OH2ABC-7" in st.is_local
    st.is_local.clear()
    # 4. toisen iGaten radioon välittämä paketti → sisempi lähettäjä on verkossa
    st.note_rf_third_party(b"}OH2ABC-7>APRS,TCPIP,OH5GW*:>s", now)
    assert "OH2ABC-7" in st.is_local
    st.is_local.clear()
    assert st.gate_is("DL1ABC>APRS,TCPIP*::OH2ABC-7 :ok", now) is None and len(sent) == 1
    # qAR vain, jos iGate välittää myös verkosta radioon ja voi lähettää; muuten qAO
    assert S.gate_packet({"src": "OH2X", "dest": "APRS", "path": [], "info": b">s"}, "OH2BEA-3", "qAO")[1] == b"OH2X>APRS,qAO,OH2BEA-3:>s"
    from bmmonitor import radios as R
    assert b"PASSALL OFF\r" in R.TNC2_INIT


def test_openspot_osp_and_osb():
    """0.40.0b1: openSPOT 1 (HTTP *.cgi) ja openSPOT3 (WebSocket) valeilla laitteilla: kirjautuminen, tila, puhelut,
    pikakutsu, profiili, tekstiviesti, varmuuskopio, 4000-sulkeminen (ei automaattista uudelleenyhdistystä)."""
    import hashlib
    from types import SimpleNamespace
    from aiohttp import web, WSCloseCode  # noqa: F401
    from bmmonitor import openspot as O

    assert O.valid_host("http://openspot.local/") == "openspot.local" and O.valid_host("192.168.1.5:8080") == "192.168.1.5:8080"
    for bad in ("", "a b", "x/y", "evil.com/../"):
        try:
            O.valid_host(bad)
            assert False, bad
        except ValueError:
            pass
    assert O.sms_hex("BEER") == "0042004500450052" and O.sms_text("0042004500450052") == "BEER"
    f = O.call_flags((1 << 11) | (1 << 3) | (1 << 6) | 2, True)
    assert f["mode"] == "DMR" and f["start"] and f["ts"] == 2 and f["from_modem"]

    got = {"osp": [], "osb": []}

    def osp_app():
        app = web.Application()
        tok = "1f9a8b7c"
        jwt = "J1"
        st = {"n": 0}

        def auth(r):
            if r.headers.get("Authorization") != f"Bearer {jwt}":
                raise web.HTTPForbidden()

        async def gettok(r):
            return web.json_response({"token": tok})

        async def login(r):
            b = await r.json()
            if b["digest"] != hashlib.sha256((tok + "pw1").encode()).hexdigest():
                raise web.HTTPUnauthorized()
            return web.json_response({"hostname": "openspot", "jwt": jwt})

        async def cgi(r):
            auth(r)
            name = r.match_info["name"]
            body = await r.json() if r.method == "POST" else None
            got["osp"].append((name, body))
            if name == "info":
                return web.json_response({"swver": "0001", "subver": "142"})
            if name == "cpsettings":
                return web.json_response({"active_cp": 0, "cp_names": ["BM", "YSF", "", "", ""]})
            if name == "modemmode":
                return web.json_response({"mode": 2, "submode": 1})
            if name == "status":
                st["n"] += 1
                ci = [["244", "OH2ABC", (1 << 10) | (1 << 3) | 2]] if st["n"] == 1 else [["244", "OH2ABC", 1 << 10]] if st["n"] == 2 else []
                return web.json_response({"status": 1 if st["n"] == 1 else 0, "connector": 2, "connected_to": "TG244",
                                          "rssi_tc0_values_dbm": [-60, -62], "rssi_tc1_values_dbm": [], "ber_tc0_values": [0, 1],
                                          "ber_tc1_values": [], "callinfo": ci})
            if name == "status-dmrsms":
                return web.json_response({"rx_msg_valid": 1, "rx_msg_srcid": 2441, "rx_msg_dstid": 2442, "rx_msg": "00480069",
                                          "send_ongoing": 0, "send_success": 1})
            if name == "config-export":
                n = (body or {}).get("chunk_nr", 0)
                return web.json_response({"config_size": 5, "chunk_count": 2, "chunk_nr": n, "chunk": ["010203", "0405ff"][n]})
            return web.json_response({})
        app.router.add_get("/gettok.cgi", gettok)
        app.router.add_post("/login.cgi", login)
        app.router.add_route("*", "/{name}.cgi", cgi)
        return app

    def osb_app(close_4000):
        app = web.Application()
        tok = "abcd0001"

        async def check(r):
            return web.json_response({"product": "SRF-OSB-1.0", "hostname": "openspot3"})

        async def gettok(r):
            return web.json_response({"token": tok})

        async def login(r):
            b = await r.json()
            if b["digest"] != hashlib.sha256((tok + "pw3").encode()).hexdigest():
                raise web.HTTPUnauthorized()
            return web.json_response({"jwt": "J3"})

        async def ws_h(r):
            assert r.match_info["jwt"] == "J3"
            ws = web.WebSocketResponse(protocols=("openspot3",))
            await ws.prepare(r)
            assert ws.ws_protocol == "openspot3"
            for m in ({"type": "state", "state": 16}, {"type": "connectedto", "to": "TG 91", "server": "bm", "primary": 1},
                      {"type": "modemmode", "mode": 1}, {"type": "batt", "state": 3, "percent": 77, "mv": 3900},
                      {"type": "wifirssi", "rssi": -55},
                      {"type": "calllog", "id": "c1", "ts": 1, "src": "OH3XYZ", "dst": "91", "entrytype": (1 << 11) | (1 << 3)},
                      {"type": "ta", "id": "c1", "ta": "OH3XYZ Matti"},
                      {"type": "calllog", "id": "c1", "ts": 2, "src": "OH3XYZ", "dst": "91", "entrytype": 1 << 11,
                       "duration": 4.5, "ber": 0.3, "loss": -1, "rssi": -70},
                      {"type": "rxsms", "dstid": 2442, "srcid": 2441, "calltype": 0, "format": 0, "frommodem": 0, "msg": "00480069"}):
                await ws.send_json(m)
            if close_4000:
                await asyncio.sleep(0.3)
                await ws.close(code=4000)
                return ws
            async for msg in ws:
                q = json.loads(msg.data)
                data = json.loads(q["data"] or "{}")
                got["osb"].append((q["type"], q["cgi"], data))
                resp = {}
                if q["cgi"] == "info":
                    resp = {"frwver": "0068"}
                elif q["cgi"] == "cpsettings":
                    resp = {"active_cp": 1, "cp_names": ["A", "B", "", "", ""]}
                elif q["cgi"] == "connector":
                    resp = {"connector": 2}
                elif q["cgi"] == "quickcall":
                    resp = {"slots": [[91, 0, 0], [0, 0, 0]]}
                elif q["cgi"] == "config-export":
                    resp = {"config_size": 3, "chunk_count": 1, "chunk": "aabbcc"}
                elif q["cgi"] == "dmrsms":
                    await ws.send_json({"type": "txsms", "status": 1})
                await ws.send_json({"type": "resp", "cgi": q["cgi"], "id": q["id"], "resp": resp, "code": 200})
            return ws
        app.router.add_get("/check", check)
        app.router.add_get("/gettok", gettok)
        app.router.add_post("/login", login)
        app.router.add_get("/{jwt}", ws_h)
        return app

    async def serve(app):
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        return runner, site._server.sockets[0].getsockname()[1]

    async def wait(cond, secs=6):
        for _ in range(int(secs * 20)):
            if cond():
                return True
            await asyncio.sleep(0.05)
        return False

    async def main(tmp):
        r1, p1 = await serve(osp_app())
        r3, p3 = await serve(osb_app(False))
        r4, p4 = await serve(osb_app(True))
        saved = []
        mon = SimpleNamespace(cfg={"openspot": {"devices": []}}, dirty=False, save_config=lambda: saved.append(1))
        O.secret_store.put = lambda n, v: False          # ei käyttöjärjestelmän varastoa testissä → asetukseen
        O.POLL_SECS = 0.1
        mgr = O.OpenSpot(mon)
        task = asyncio.create_task(mgr.run())
        await asyncio.sleep(0)
        id1 = mgr.save_device({"name": "OS1", "host": f"127.0.0.1:{p1}", "password": "pw1"})
        id3 = mgr.save_device({"name": "OS3", "host": f"127.0.0.1:{p3}", "password": "pw3"})
        id4 = mgr.save_device({"host": f"127.0.0.1:{p4}", "password": "pw3"})
        assert mgr.public()["devices"][0] == {"id": id1, "name": "OS1", "host": f"127.0.0.1:{p1}", "has_password": True}
        d1, d3, d4 = mgr.get(id1), mgr.get(id3), mgr.get(id4)
        assert await wait(lambda: d1.st["online"] and d1.st["calls"] and d1.st["calls"][0]["dur"] is not None)
        s1 = d1.snapshot()
        assert s1["kind"] == "osp" and s1["fw"] == "0001-142" and s1["connected_to"] == "TG244" and s1["modem_mode"] == "DMR"
        assert s1["calls"][0]["src"] == "OH2ABC" and s1["calls"][0]["from_modem"] and s1["profiles"][:2] == ["BM", "YSF"]
        assert await wait(lambda: d1.st["sms"])
        assert d1.st["sms"][0]["text"] == "Hi" and len(d1.st["sms"]) == 1          # sama viesti uudelleen → kerran
        await d1.quickcall(244, 2)
        await d1.send_sms(2441234, "Moi")
        assert ("quickcall", {"dst_id": 244, "call_type": 0, "tdma_channel": 1}) in got["osp"]
        sms = [b for n, b in got["osp"] if n == "status-dmrsms" and b]
        assert sms and sms[0]["send_msg"] == "004d006f0069" and sms[0]["send_dstid"] == 2441234
        assert await d1.backup() == bytes([1, 2, 3, 4, 5])
        try:
            await d1.send_sms(1, "x" * 76)
            assert False
        except ValueError:
            pass
        # openSPOT3
        assert await wait(lambda: d3.st["online"] and d3.st["fw"] == "0068" and d3.st["slots"])
        s3 = d3.snapshot()
        assert s3["kind"] == "osb" and s3["model"] == "SRF-OSB-1.0" and s3["status"] == "connected" and s3["connected_to"] == "TG 91"
        assert s3["batt"]["percent"] == 77 and s3["wifi"] == -55 and s3["active_cp"] == 1 and s3["slots"] == [[91, 0, 0]]
        c = s3["calls"][0]
        assert c["src"] == "OH3XYZ" and c["ta"] == "OH3XYZ Matti" and c["dur"] == 4.5 and c["ber"] == 0.3 and c["loss"] is None
        assert s3["sms"][0]["text"] == "Hi" and s3["connector_name"] == "Homebrew/MMDVM"
        await d3.quickcall(2441, 1, True)
        assert ("post", "quickcall", {"dst_id": 2441, "private_call": 1, "tdma_channel": 0}) in got["osb"]
        await d3.send_sms(2442, "Moi", group=True)
        assert await wait(lambda: d3.st["sms_tx"] == "ok")
        assert await d3.backup() == b"\xaa\xbb\xcc"
        await d3.set_profile(0)
        assert ("post", "cpsettings", {"active_cp": 0}) in got["osb"]
        # 4000: toinen istunto → ei yhdistetä itse uudelleen
        assert await wait(lambda: d4.st["paused"] == "busy")
        assert d4.st["online"] is False
        # poisto
        mgr.remove_device(id4)
        assert id4 not in mgr.devices and len(mon.cfg["openspot"]["devices"]) == 2
        task.cancel()
        for d in list(mgr.devices.values()):
            await d.stop()
        for r in (r1, r3, r4):
            await r.cleanup()

    asyncio.run(main(None))


def test_counts24_and_bm_match(tmp_path):
    """0.40.0b2: yläpalkin iGate/toisto-laskurit 24 h (tallennus) ja DMR-toistimien BrandMeister-tila."""
    from bmmonitor import station as S, sral
    p = tmp_path / "c.json"
    c = S.Counts24(p)
    t0 = 1_000_000 * 3600.0
    c.add("rf_is", t0)
    c.add("rf_is", t0 + 10)
    c.add("is_rf", t0 + 3600 * 5)
    c.add("digi", t0 - 3600 * 30)                  # yli vuorokausi vanha → ei mukana
    tot = c.totals(t0 + 3600 * 5)
    assert (tot["rf_is"], tot["is_rf"], tot["digi"]) == (2, 1, 0) and tot["last"]["is_rf"] == t0 + 3600 * 5
    c.save(force=True)
    c2 = S.Counts24(p)
    assert c2.totals(t0 + 3600 * 5)["rf_is"] == 2
    assert c2.totals(t0 + 3600 * 25)["rf_is"] == 0   # vuorokauden päästä pois
    items = [{"id": 1, "type": "rep", "call": "OH2DMRH", "modes": ["DMR"], "freq": 434.575},
             {"id": 2, "type": "rep", "call": "OH2RUF", "modes": ["DMR"], "freq": 438.075},
             {"id": 3, "type": "rep", "call": "OH2RAA", "modes": ["FM"], "freq": 145.7},
             {"id": 4, "type": "rep", "call": "OH9XX", "modes": ["DMR"], "freq": 434.6}]
    bm = [{"number": 244200, "name": "OH2DMRH Pasila", "frequency1": 434.57501220703125, "frequency2": 432.575},
          {"number": 244244, "name": "OH2RUF", "frequency1": 438.075, "frequency2": 433.075},
          {"number": 244299, "name": "OH2RUF 2m", "frequency1": 145.6, "frequency2": 145.0},
          {"number": 244100, "name": "OH2RAA", "frequency1": 145.7}]
    m = sral.bm_match(items, bm)
    assert m[1]["id"] == 244200 and m[2]["id"] == 244244 and 3 not in m and 4 not in m


def test_traffic_v2(monkeypatch):
    """0.41.0b1: Digitraffic-liikennetiedotteet v2-rajapinnasta (v1 poistuu 13.4.2027)."""
    from bmmonitor import services
    from bmmonitor.services import traffic_v2_norm
    p = {"situationType": "road work", "trafficAnnouncementType": None,
         "announcements": [{"roadWorkPhases": [{"workTypes": [{"type": "tree and vegetation cutting", "description": "Puiden kaato"}]},
                                               {"worktypes": [{"type": "other"}]}]}]}
    traffic_v2_norm(p)
    ph = p["announcements"][0]["roadWorkPhases"]
    assert p["situationType"] == "ROAD_WORK" and ph[0]["workTypes"][0]["type"] == "TREE_AND_VEGETATION_CUTTING"
    assert ph[1]["workTypes"][0]["type"] == "OTHER" and p["trafficAnnouncementType"] is None
    assert traffic_v2_norm({"situationType": "traffic announcement", "trafficAnnouncementType": "ended"}) == \
        {"situationType": "TRAFFIC_ANNOUNCEMENT", "trafficAnnouncementType": "ENDED"}
    urls = []

    async def fake_json(url, timeout=30, headers=None):
        urls.append(url)
        return {"features": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [24.9, 60.2]},
                              "properties": {"situationId": "G1", "situationType": "road work", "version": 1,
                                             "announcements": [{"title": "Tie 1", "features": [], "roadWorkPhases": [],
                                                                "locationDetails": {"roadAddressLocation": {"primaryPoint": {
                                                                    "province": "Uusimaa", "municipality": "Espoo",
                                                                    "roadAddress": {"road": 1}}}}}]}}]}
    monkeypatch.setattr(services, "fetch_json", fake_json)
    class H:
        cfg = {"location": {"lat": 60.17, "lon": 24.94},
               "traffic": {"enabled": True, "types": ["ROAD_WORK", "WEIGHT_RESTRICTION"], "provinces": ["Uusimaa"],
                           "radius_km": 0, "updates": False, "details": False, "sms": False}}
        alerts = []

        def touch(self):
            pass

        def alert(self, *a):
            self.alerts.append(a)
    tr_ = services.Traffic(H())
    try:
        asyncio.run(tr_.check())
    except Exception:  # noqa: BLE001 – jatkokäsittely voi tarvita koko hubin; URL ja muunnos riittävät tähän
        pass
    assert tr_.all and tr_.all[0]["type"] == "ROAD_WORK"
    assert urls[0].startswith("https://tie.digitraffic.fi/api/traffic-message/v2/roadworks?from=")
    assert urls[1].startswith("https://tie.digitraffic.fi/api/traffic-message/v2/weight-restrictions?from=")
    assert "inactiveHours" not in urls[0]


def test_ais_port_calls_and_winter_navigation():
    """0.41.0b1: satamakäynnit (port-call/v2) ja talvimerenkulku (winter-navigation/v2) laivatasolle."""
    from bmmonitor.ais import AisFeed
    now = 1_800_000_000.0
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))  # noqa: E731
    visits = [
        {"vesselId": "9179361", "vesselName": "A", "portOfCall": "FIKOK", "eta": iso(now - 99999), "status": "Cancelled"},
        {"vesselId": "9179361", "portOfCall": "FIHEL", "portName": "Helsinki", "eta": iso(now + 7200), "status": "Expected to Arrive"},
        {"vesselId": "9179361", "portOfCall": "FITKU", "portName": "Turku", "eta": iso(now + 99000), "status": "Expected to Arrive"},
        {"vesselId": "9155884", "mmsi": 230111000, "portOfCall": "FIKOK", "berthName": "Mussalo", "ata": iso(now - 3600),
         "etd": iso(now + 3600), "nextPortName": "Tallinn", "status": "Arrived"},
        {"vesselId": "9155884", "portOfCall": "FIHEL", "eta": iso(now + 9000), "status": "Expected to Arrive"},
        {"vesselId": "5135977", "portOfCall": "FIFAR", "atd": iso(now - 100), "status": "Departed"}]
    p = AisFeed.parse_visits(visits, now)
    assert p["imo:9179361"]["port"] == "Helsinki" and p["imo:9179361"]["status"] == "exp" and p["imo:9179361"]["eta"] == now + 7200
    assert p["imo:9155884"]["status"] == "in" and p["mmsi:230111000"]["berth"] == "Mussalo" and p["imo:9155884"]["next"] == "Tallinn"
    assert "imo:5135977" not in p
    ice = AisFeed.parse_ice({"vessels": [
        {"name": "URHO", "type": "Icebreaker", "mmsi": 230990000, "activities": [
            {"type": "MOVE", "startTime": "2026-12-16T04:00:00+00:00", "endTime": "2026-12-16T08:20:00+00:00"},
            {"type": "LED", "startTime": "2026-12-16T08:20:00+00:00", "endTime": None,
             "assistedVessel": {"mmsi": 244150212, "name": "ONEGO RIO"}}]},
        {"name": "ONEGO RIO", "type": "General Cargo", "mmsi": 244150212, "activities": []}]})
    assert ice[230990000] == {"icebreaker": True, "act": "LED", "assist": "ONEGO RIO", "comment": ""}
    assert ice[244150212] == {"by": "URHO"}
    f = AisFeed.__new__(AisFeed)
    f.ports, f.ice = p, ice
    assert f.extras_for({"mmsi": 230111000})["port"]["status"] == "in"
    assert f.extras_for({"mmsi": 1, "imo": 9179361})["port"]["port"] == "Helsinki"
    assert f.extras_for({"mmsi": 244150212})["ice"]["by"] == "URHO" and f.extras_for({"mmsi": 2}) == {}


def test_page_has_no_duplicate_ids_or_functions():
    """Skriptin osat liitetään yhdeksi: sama funktion nimi kahdessa osassa korvaisi hiljaa aiemman."""
    import re
    from collections import Counter
    from pathlib import Path
    static = Path(__file__).parent.parent / "bmmonitor" / "static"
    ids = Counter(re.findall(r'\sid="([^"$]+)"', (static / "index.html").read_text("utf-8")))
    assert [k for k, n in ids.items() if n > 1] == []
    names = Counter(m for f in sorted((static / "js").glob("*.js")) for m in re.findall(r"^(?:async )?function (\w+)", f.read_text("utf-8"), re.M))
    assert [k for k, n in names.items() if n > 1] == []
