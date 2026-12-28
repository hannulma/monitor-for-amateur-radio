"""0.56.0b2: vain omalla vastaanottimella kuullut laivat ja koneet kartalla, oma vastaanotin + verkko, viestilajien ajat."""
import asyncio
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from bmmonitor import sdr
from bmmonitor.adsb import DEFAULT_ADSB, AdsbFeed, merge, normalize_adsb, parse_list
from bmmonitor.ais import DEFAULT_AIS, AisFeed, normalize_ais

STATIC = Path(sdr.__file__).parent / "static"
HOME = {"lat": 60.17, "lon": 24.94}


def row(hx, now, seen=1, **k):
    return {"hex": hx, "lat": 60.3, "lon": 24.9, "alt_baro": 9000, "gs": 300, "track": 90, "seen_pos": seen, **k}


def rows(now, *a):
    return parse_list({"ac": list(a)}, now)


def feed(**cfg):
    mon = SimpleNamespace(cfg={"adsb": {**DEFAULT_ADSB, "enabled": True, "km": 450, **cfg}, "services": {"location": HOME}}, dirty=False, sdr=None)
    return AdsbFeed(mon)


def test_merge_marks_own_and_fills_details():
    now = time.time()
    own = rows(now, row("461f01", now, flight="FIN1", category="A3"), row("461f02", now, flight="OWN2"))
    net = rows(now, row("461f01", now, seen=3, r="OH-LWA", t="A359", flight="FIN1", alt_baro=8900), row("461f03", now, r="OH-LKK", t="E190"))
    m = {a["hex"]: a for a in merge(own, net)}
    assert set(m) == {"461f01", "461f02", "461f03"}
    a = m["461f01"]
    assert (a["reg"], a["type"], a["kind"], a["fl"]) == ("OH-LWA", "A359", "heavy", 90)      # oma sijainti ja korkeus, verkon tyyppi
    assert a["rf"] and a["net"] and m["461f02"]["rf"] and not m["461f02"].get("net")
    assert not m["461f03"].get("rf")


def test_newer_network_position_wins_but_stays_heard():
    now = time.time()
    own, net = rows(now, row("461f01", now, seen=60, squawk="7700")), rows(now, row("461f01", now, seen=2, squawk="1234", lat=60.9))
    a, = merge(own, net)
    assert a["lat"] == 60.9 and a["rf"] and a["squawk"] == "1234" and a["emergency"] == ""
    a, = merge(rows(now, row("461f01", now, alt_baro="ground")), rows(now, row("461f01", now)))
    assert a["ground"] and a["alt_m"] is None and a["fl"] is None


def test_both_sources_are_collected():
    async def go():
        now, calls = time.time(), []
        f = feed(source="sdr", own_only=False, net="adsblol")

        async def fetch(home, src=""):
            calls.append(src)
            if src == "adsblol":
                return rows(time.time(), row("461f03", now), row("461f01", now))
            return rows(time.time(), row("461f01", now), row("461f09", now, seen=300))
        f._fetch = fetch
        home = (HOME["lat"], HOME["lon"])
        first, note = await f._collect(home, "sdr")                  # verkko ei viivytä omaa vastaanotinta
        assert [a["hex"] for a in first] == ["461f01"] and note == ""
        await f._net_task
        second, note = await f._collect(home, "sdr")
        f.apply(second, home, note=note)
        assert set(f.planes) == {"461f01", "461f03"} and calls.count("adsblol") == 1      # verkosta enintään 15 s välein
        s = f.snapshot()
        assert (s["count"], s["own"], s["both"]) == (2, 1, True)
        link = {a["hex"]: a["link"] for a in f.plane_list()}
        assert link["461f03"].startswith("https://adsb.lol/")
        f.cfg["own_only"] = True
        f.reconfigure()
        only, _ = await f._collect(home, "sdr")
        assert all(a["rf"] for a in only) and calls.count("adsblol") == 1 and not f.both()
    asyncio.run(go())


def test_one_failing_source_does_not_hide_the_other():
    async def go():
        now, bad = time.time(), {"sdr"}
        f = feed(source="sdr", own_only=False)

        async def fetch(home, src=""):
            if src in bad:
                raise RuntimeError("HTTP 500")
            return rows(time.time(), row("461f03", now))
        f._fetch = fetch
        with pytest.raises(RuntimeError):
            await f._collect((60, 25), "sdr")
        await f._net_task
        got, note = await f._collect((60, 25), "sdr")
        assert len(got) == 1 and "HTTP 500" in note
        bad.clear()
        bad.add("adsbfi")
        f._net["at"] = 0
        await f._collect((60, 25), "sdr")
        await f._net_task
        got, note = await f._collect((60, 25), "sdr")
        assert got[0]["rf"] and "HTTP 500" in note
    asyncio.run(go())


def test_settings():
    c = normalize_adsb({}, {"source": "sdr"})
    assert c["own_only"] is True and c["net"] == "adsbfi"             # vanhat asetukset: ei uusia verkkohakuja
    assert normalize_adsb({"own_only": False, "net": "adsblol"}, c)["net"] == "adsblol"
    with pytest.raises(ValueError):
        normalize_adsb({"net": "sdr"}, c)
    assert normalize_ais({"own_only": True}, DEFAULT_AIS)["own_only"] is True and DEFAULT_AIS["own_only"] is False


def test_taking_the_stick_keeps_network_aircraft(tmp_path):
    from bmmonitor.app import Monitor
    mon, sid = Monitor(tmp_path / "config.json"), sdr.stick_id("Realtek", "RTL2838UHIDIR", "1", 0)
    use = lambda u: mon.update_config({"sdr": {"sticks": [{"id": sid, "vendor": "Realtek", "product": "RTL2838UHIDIR", "serial": "1", "n": 0, "use": u}]}})      # noqa: E731
    mon.cfg["adsb"].update(enabled=True, source="adsblol")
    use("adsb")
    a = mon.cfg["adsb"]
    assert (a["source"], a["own_only"], a["net"]) == ("sdr", False, "adsblol")
    use("ais")
    assert a["source"] == "adsblol"
    a.update(enabled=False, source="adsbfi")
    use("adsb")
    assert (a["source"], a["own_only"]) == ("sdr", True)              # verkkohaku ei ollut käytössä: ei aloiteta sitä


def test_kinds_have_last_heard_time():
    f = AisFeed(SimpleNamespace(cfg={"ais": {**DEFAULT_AIS, "source": "none"}, "services": {"location": HOME}}, dirty=False))
    f.feed_nmea("!AIVDM,1,1,,A,D028rqP<QNfp000000000000000,2*0C", now=1000)
    f.feed_nmea("!AIVDM,1,1,,B,91b55wi;hbOS@OdQAC062Ch2089h,0*30", now=1500)
    assert f.snapshot()["rf"]["kinds_at"] == {"other": 1000, "sar": 1500}


def test_filters_in_the_page():
    html, m, v = ((STATIC / p).read_text("utf-8") for p in ("index.html", "js/10-kartat.js", "js/02-valvonta.js"))
    for k in ('id="aisOwn"', 'id="adsbOwn"', 'id="adsbNet"', 'id="vlOwn"'):
        assert k in html
    assert "(!c.own_only || s.rf)" in m and "kinds_at" in v
