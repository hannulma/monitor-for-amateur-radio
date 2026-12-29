"""0.56.0b4: Kuultu-sarake laivoille ja oman vastaanottimen lentokoneille."""
from pathlib import Path

from bmmonitor import adsb
from bmmonitor.adsb import merge, parse_list

STATIC = Path(adsb.__file__).parent / "static"


def test_aircraft_heard_is_the_latest_message():
    a, b, c, d = parse_list({"aircraft": [
        {"hex": "461f2b", "lat": 60.1, "lon": 25.0, "seen": 1.5, "seen_pos": 40},      # sijainti vanhempi kuin viimeisin viesti
        {"hex": "461f2c", "lat": 60.1, "lon": 25.0, "seen_pos": 7},
        {"hex": "461f2d", "lat": 60.1, "lon": 25.0, "seen": 9},
        {"hex": "461f2e", "lat": 60.1, "lon": 25.0}]}, 1000)
    assert (a["ts"], a["heard"]) == (960, 998.5)
    assert b["heard"] == 993 and c["heard"] == 991 and d["heard"] == 1000


def test_own_receiver_time_wins_over_the_network():
    row = {"hex": "461f2b", "lat": 60.1, "lon": 25.0}
    own, net = parse_list([{**row, "seen": 50}], 1000), parse_list([{**row, "seen": 1}], 1000)
    m = merge(own, net)[0]
    assert m["ts"] == 999 and m["heard"] == 950            # tuorein sijainti verkosta, kuulemisaika omalta vastaanottimelta


def test_ship_heard_from_every_message_kind(monkeypatch):
    from types import SimpleNamespace

    from bmmonitor.ais import AisFeed
    f = AisFeed(SimpleNamespace(cfg={"ais": {}, "services": {}}, dirty=False))
    f._asm = SimpleNamespace(feed=lambda m, now: m)
    pos = {"kind": "pos", "mmsi": 230000001, "lat": 60.1, "lon": 25.0, "sog": 0.0}
    f.feed_nmea(dict(pos), now=1000)
    assert f.rf_ships[230000001]["seen"] == 1000
    f.feed_nmea({"kind": "text", "mmsi": 230000001, "text": "HEI", "dest_mmsi": None}, now=1060)
    assert f.rf_ships[230000001]["seen"] == 1060 and f.rf_ships[230000001]["ts"] == 1000
    f.feed_nmea({"kind": "static", "mmsi": 230000001, "name": "SAMI"}, now=1120)
    s = next(x for x in f.ship_list() if x["mmsi"] == 230000001)
    assert s["seen"] == 1120 and s["ts"] == 1000
    f.feed_nmea({"kind": "text", "mmsi": 2300001, "text": "TEST", "dest_mmsi": None}, now=1130)
    assert 2300001 not in f.rf_ships                       # rannikkoasema ei ilmesty laivaksi
    f.ships[230000001] = {"mmsi": 230000001, "lat": 60.2, "lon": 25.0, "ts": 2000}      # verkon sijainti on uudempi
    s = next(x for x in f.ship_list() if x["mmsi"] == 230000001)
    assert s["lat"] == 60.2 and s["seen"] == 1120 and s["rf"]


def test_columns_in_the_page():
    html, v = (STATIC / "index.html").read_text("utf-8"), (STATIC / "js/02-valvonta.js").read_text("utf-8")
    assert '<th class="num">Etäisyys</th><th>Kuultu</th><th>Lähde</th>' in html and 'id="vlLast"' in html
    assert "shipHeard(s)" in v and 'T(own ? "Kuultu" : "Lähde")' in v
