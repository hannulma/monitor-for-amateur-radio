"""0.59.0b4: varma tallennus, varmuuskopiot, kuuluvuus suunnittain ja GPS-häiriöiden kooste. Tunnukset ja luvut keksitty."""
import asyncio
import json
import os
import subprocess
import time
import zipfile
from types import SimpleNamespace

import pytest
from test_058b3 import STATIC, needs_node

from bmmonitor import backups, lan, ranges, safefile, secret_store
from bmmonitor.app import Monitor, make_app
from bmmonitor.gpswatch import GpsWatch, accuracy, clock_off, fault

HOME = (60.0, 25.0)


# ---------------- varma tallennus ----------------
def test_settings_survive_an_interrupted_write(tmp_path, monkeypatch):
    p = tmp_path / "config.json"
    safefile.write_config(p, {"a": 1})
    safefile.write_config(p, {"a": 2})
    assert safefile.read_dict(p) == {"a": 2} and safefile.read_dict(safefile.bak_path(p)) == {"a": 1}
    safefile.write_config(p, {"a": 2})                      # sama sisältö: edellinen versio ei katoa
    assert safefile.read_dict(safefile.bak_path(p)) == {"a": 1}

    def full(*_):
        raise OSError("levy täynnä")
    monkeypatch.setattr(safefile.os, "fsync", full)
    with pytest.raises(OSError):
        safefile.write_config(p, {"a": 3})
    assert safefile.read_dict(p) == {"a": 2} and [x.name for x in tmp_path.iterdir() if x.suffix == ".tmp"] == []


def test_removed_password_does_not_stay_in_old_copy(tmp_path):
    p = tmp_path / "config.json"
    safefile.write_config(p, {"bm_api_key": "salainen", "dapnet": {"user": "OH0AAA", "password": "toinen"}, "n": 1})
    safefile.write_config(p, {"bm_api_key": "", "dapnet": {"user": "OH0AAA", "password": "toinen"}, "n": 2})
    old = safefile.read_dict(safefile.bak_path(p))
    assert old == {"bm_api_key": "", "dapnet": {"user": "OH0AAA", "password": "toinen"}, "n": 1}
    cfg = {"ais": {"key": "x"}, "list": [{"password": "y", "key": "ei salainen"}], "checkin": {"sheet": {"key": "z"}}, "symbol": {"key": "k"}}
    assert secret_store.scrub(cfg) == {"ais": {"key": ""}, "list": [{"password": "", "key": "ei salainen"}], "checkin": {"sheet": {"key": ""}}, "symbol": {"key": "k"}}


def test_program_recovers_broken_files(tmp_path):
    p, db = tmp_path / "config.json", tmp_path / "qso_log.sqlite"

    async def first():
        mon = Monitor(p)
        mon.update_config({"calls_limit": 50})
        mon.update_config({"calls_limit": 25})
        mon.qso.db.execute("INSERT INTO qsos (call, start, mode) VALUES ('OH0AAA', 1798848000, 'FM')")
        await mon.backups.make()
        close(mon)
    asyncio.run(first())
    p.write_bytes(p.read_bytes()[:40])                      # virta katkesi kesken kirjoituksen
    db.write_bytes(b"roskaa" * 900)
    (tmp_path / "aprs_rx.sqlite").write_bytes(b"roskaa" * 900)
    for ext in ("-wal", "-shm"):
        (tmp_path / ("aprs_rx.sqlite" + ext)).unlink(missing_ok=True)
    mon = Monitor(p)
    r = mon.cfg["rescued"]
    assert mon.cfg["calls_limit"] == 50 and r["cfg"]["from"] == "bak" and mon.qso.count() == 1 and r["log"]["qsos"] == 1 and r["rx"]["broken"]
    assert (tmp_path / r["cfg"]["broken"]).exists() and (tmp_path / r["log"]["broken"]).read_bytes()[:6] == b"roskaa"
    close(mon)
    p.write_text("")                                        # tyhjä tiedosto, eikä edellistäkään versiota voi lukea
    safefile.bak_path(p).write_text("[")
    mon = Monitor(p)
    assert mon.cfg["calls_limit"] == 25 and mon.cfg["rescued"]["cfg"]["from"] == "backup"
    close(mon)
    p.unlink()                                              # käyttäjä poisti asetukset itse: aloitetaan alusta
    mon = Monitor(p)
    assert mon.cfg["calls_limit"] == 10 and "rescued" not in mon.cfg
    close(mon)


def test_broken_history_is_closed(tmp_path):
    """Windows ei siirrä avoinna olevaa tiedostoa: epäonnistunut avaus ei saa jättää tietokantaa auki, vaikka poikkeus olisi vielä tallessa."""
    import sqlite3
    from bmmonitor.aprsrx import AprsRx
    p = tmp_path / "aprs_rx.sqlite"
    p.write_bytes(b"roskaa" * 900)
    with pytest.raises(sqlite3.DatabaseError) as e:
        AprsRx(None, p)
    rx = next(f.frame.f_locals["self"] for f in e.traceback if f.name == "__init__")
    with pytest.raises(sqlite3.ProgrammingError):
        rx.db.execute("SELECT 1")


def close(mon):
    mon.aprsrx.close()
    mon.qso.close()
    mon.ranges.close()


# ---------------- varmuuskopiot ----------------
def test_backup_restore_and_contents(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer
    out = tmp_path / "toinen levy"
    out.mkdir()

    async def go():
        mon = Monitor(tmp_path / "config.json")
        mon.cfg["dapnet"] = {"user": "OH0AAA", "password": "salasana1", "group": ""}
        mon.update_config({"backup": {"dir": str(out)}})
        with pytest.raises(ValueError):
            mon.update_config({"backup": {"dir": str(tmp_path / "ei ole")}})
        mon.qso.db.execute("INSERT INTO qsos (call, start, mode) VALUES ('OH0AAA', 1798848000, 'FM')")
        a = await mon.backups.make()
        assert a and await mon.backups.make() is None       # mikään ei muuttunut
        mon.qso.db.execute("INSERT INTO qsos (call, start, mode) VALUES ('OH0AAB', 1798848060, 'FM')")
        async with TestClient(TestServer(make_app(mon))) as c:
            j = await (await c.get("/api/backup")).json()
            assert [(i["name"], i["qsos"]) for i in j["items"]] == [(a.name, 1)] and j["now"] == 2
            raw = await (await c.get("/api/backup/file", params={"name": a.name})).read()
            assert (await c.get("/api/backup/file", params={"name": "../config.json"})).status == 404
            r = await (await c.post("/api/backup", json={"op": "log", "name": a.name})).json()
            assert r == {"ok": True, "qsos": 1} and mon.qso.count() == 1
            j = await (await c.get("/api/backup")).json()
            assert [i["qsos"] for i in j["items"]] == [2, 1]          # nykyinen loki talletettiin ennen palautusta
            mon.update_config({"calls_limit": 100})
            r = await (await c.post("/api/backup", json={"op": "settings", "name": a.name})).json()
            assert r["ok"] and mon.cfg["calls_limit"] == 10
            r = await (await c.post("/api/backup/import", data=raw)).json()
            assert r["ok"] and len(backups.files(mon.backups.dir)) == 3
            assert (await c.post("/api/backup/import", data=b"PK roskaa")).status == 400
        (tmp_path / "k.zip").write_bytes(raw)
        z = zipfile.ZipFile(tmp_path / "k.zip")
        assert sorted(z.namelist()) == ["info.json", "log.adi", "qso_log.sqlite", "settings.json"] and "OH0AAA" in z.read("log.adi").decode()
        for f in [*out.iterdir(), *mon.backups.dir.iterdir(), tmp_path / "k.zip"]:
            assert all(b"salasana1" not in zipfile.ZipFile(f).read(n) for n in zipfile.ZipFile(f).namelist())
        assert a.name in {f.name for f in out.iterdir()} and "lan" not in json.loads(z.read("settings.json"))["config"]
        close(mon)
    asyncio.run(go())
    assert {("/api/backup", "GET"), ("/api/backup", "POST"), ("/api/backup/file", "GET"), ("/api/backup/import", "POST")} <= lan.REMOTE_DENY
    assert lan.has_address_change({"backup": {"dir": "/x"}}, {"backup": {"dir": ""}})


def test_old_backups_are_thinned(tmp_path):
    for m in range(1, 13):
        for d in (5, 20):
            (tmp_path / f"monitor-2026{m:02d}{d:02d}-120000.zip").write_bytes(b"")
    (tmp_path / "oma.zip").write_bytes(b"")
    backups.prune(tmp_path)
    left = [p.name[8:16] for p in backups.files(tmp_path)]
    assert left[:7] == ["20261220", "20261205", "20261120", "20261105", "20261020", "20261005", "20260920"]
    assert left[7:] == ["20260905", "20260820", "20260720", "20260620", "20260520", "20260420"] and (tmp_path / "oma.zip").exists()


# ---------------- kuuluvuus suunnittain ----------------
def store(tmp_path, home=HOME):
    mon = SimpleNamespace(_home_latlon=lambda: mon.home, home=home, cfg={"aprsrx": {"enabled": False, "radios": []}}, aprsrx=None)
    mon.ranges = ranges.RangeStore(mon, tmp_path / "range.sqlite")
    return mon


def view(mon, src):
    mon.ranges.flush()
    mon.ranges._aprs = lambda *_: []
    return mon.ranges.view(src, "7d")


def test_range_sectors_and_impossible_positions(tmp_path):
    mon, now = store(tmp_path), time.time()
    R = mon.ranges
    assert [ranges.sector(b) for b in (0, 14, 16, 90, 344, 346)] == [0, 0, 1, 3, 11, 0]
    assert R.add("msg", "AAAAAA", 62.0, 25.0, now, 11000) and not R.add("msg", "BBBBBB", 62.0, 25.0, now, 300)          # matala kone ei kuulu 220 km:n päästä
    assert not R.add("msg", "CCCCCC", 70.0, 25.0, now)
    assert not R.add("adsb", "DDDDDD", 60.0, 27.0, now - 20, 9000) and R.add("adsb", "DDDDDD", 60.0, 27.05, now - 10, 9000)          # vasta toinen paikka kelpaa
    assert not R.add("adsb", "DDDDDD", 58.0, 25.0, now, 9000)                                        # 300 km kymmenessä sekunnissa
    assert ranges.heard(SimpleNamespace(), "msg", "X", 60, 25) is False
    v = view(mon, "msg")
    assert v["sectors"][0] == {"km": pytest.approx(222.4, abs=.5), "n": 1} and v["n"] == 1 and v["counts"]["adsb"] == 1
    assert view(mon, "adsb")["sectors"][3]["km"] == pytest.approx(114, abs=2)
    mon.home = (60.5, 25.0)
    assert view(mon, "msg")["n"] == 0                       # uusi koti: kuvio alkaa alusta
    mon.home = HOME
    assert view(mon, "msg")["n"] == 1
    R.close()
    assert b"AAAAAA" not in (tmp_path / "range.sqlite").read_bytes()
    (tmp_path / "range.sqlite").write_bytes(b"roskaa" * 900)
    m2 = store(tmp_path)
    assert view(m2, "msg")["n"] == 0
    m2.ranges.close()


def test_range_from_direct_aprs_packets(tmp_path):
    mon = Monitor(tmp_path / "config.json")
    mon.cfg["services"]["location"].update(lat=60.0, lon=25.0)
    now, db = time.time(), mon.aprsrx.db
    for src, direct, lat, obj in (("OH0AAA", 1, 60.5, None), ("OH0AAB", 0, 61.5, None), ("OH0AAC", 1, 61.0, "OBJEKTI"), ("OH0AAD", 1, 0.0, None)):
        db.execute("INSERT INTO packets (ts, src, via, direct, path, lat, lon, obj, radios) VALUES (?,?,?,?,?,?,?,?,?)", (now, src, src, direct, "", lat, 25.0, obj, ",r1,"))
    db.commit()
    v = mon.ranges.view("aprs", "24h")
    assert v["n"] == 1 and v["sectors"][0] == {"km": pytest.approx(55.6, abs=.2), "n": 1}
    assert mon.ranges.view("aprs", "24h", "r2")["n"] == 0
    close(mon)


def test_browser_reports_positions_once(tmp_path):
    mon, now = Monitor(tmp_path / "config.json"), time.time()
    mon.cfg["services"]["location"].update(lat=60.0, lon=25.0)
    A = mon.acars
    base = {"kind": "VDL2", "freq": 136.975, "reg": "", "flight": "", "label": "H1", "msgno": "", "up": False, "part": None, "ack": False}
    for i, t in enumerate((now - 3000, now - 60, now)):
        A.add({**base, "hex": f"AAAA0{i}", "text": f"POS {i}", "t": t})
    A.add({**base, "hex": "AAAA09", "text": "UP", "up": True, "t": now})
    f = A.fresh()
    assert [m["id"] for m in f["msgs"]] == [1, 2, 3] and f["upto"] == 4
    pos = [{"id": 1, "lat": 61, "lon": 25, "alt": 36000, "t": now - 4700}, {"id": 2, "lat": 61, "lon": 25, "alt": 36000, "t": now - 70}, {"id": 3, "lat": "x", "lon": 25, "t": now},
           {"id": 77, "lat": 61, "lon": 25, "t": now}]
    assert A.derive({"upto": 4, "pos": pos}) == 1 and A.derive({"upto": 4, "pos": pos}) == 0          # toinen selain ei laske samoja uudelleen
    assert A.fresh()["msgs"] == [] and "AAAA00" in mon.gpswatch.places
    close(mon)


@needs_node
def test_polar_chart_is_drawn():
    js = (STATIC / "js" / "31-kuuluvuus.js").read_text("utf-8")
    js = js[:js.index("async function rangeLoad")]
    code = """const KM_PER_MI=1.609344,T=(s,v)=>s.replace(/\\{(\\w)\\}/g,(m,k)=>v[k]),LOC=()=>"fi",esc=x=>String(x),DIRS8=()=>["P","KO","I","KA","E","LO","L","LU"];let imp=false;const IMPERIAL=()=>imp,D=(k,d=0)=>(k/(imp?KM_PER_MI:1)).toFixed(d)+(imp?" mi":" km");
""" + js + """
RG={src:"msg",sectors:[220,240,0,370,270,236,240,257,123,238,60,35].map(km=>({km,n:km?3:0}))};
const a=rangeSvg(RG.sectors,540); imp=true; const b=rangeSvg(RG.sectors,340); RG.sectors=RG.sectors.map((s,i)=>({km:i===5?3.2:0,n:1})); imp=false; const c=rangeSvg(RG.sectors,540);
console.log(JSON.stringify([a,b,c]));"""
    a, b, c = json.loads(subprocess.run(["node", "-"], input=code, capture_output=True, encoding="utf-8", check=True).stdout)
    assert a.count("<path") == 11 and "NaN" not in a + b + c and "400 km" in a and "370 km" in a and "ei havaintoja" in a and "Pohjoinen" in a
    assert " mi" in b and c.count("<path") == 1 and "3.2 km" in c


# ---------------- GPS-häiriöt ----------------
def watch():
    mon = SimpleNamespace(cfg={"gpswatch": {"alert": True}}, dirty=False, _home_latlon=lambda: HOME, touch=lambda: None, adsb=SimpleNamespace(planes={}),
                          acars=SimpleNamespace(links=SimpleNamespace(air={})), gps=SimpleNamespace(cfg={"enabled": False}, fix=None))
    mon.gpswatch = GpsWatch(mon)
    return mon.gpswatch


def test_accuracy_reported_by_aircraft():
    assert accuracy({"type": "adsb_icao", "version": 2, "nac_p": 9, "nic": 8}) == {"nacp": 9, "nic": 8} and accuracy({"version": 2, "nac_p": 3, "mlat": []}) == {"nacp": 3, "nic": None}
    assert accuracy({"type": "mlat", "version": 2, "nac_p": 0, "nic": 0}) == {} and accuracy({"version": 0, "nac_p": 0}) == {} and accuracy({"version": 2, "nac_p": 0, "mlat": ["lat", "lon"]}) == {}
    w, now = watch(), time.time()

    def see(hx, nacp, t, **kw):
        return w.aircraft({"hex": hx, "ts": t, "lat": 60.5, "lon": 25.5, "nacp": nacp, "nic": 8 if nacp > 7 else 0, "call": "XX" + hx[-2:], **kw}, t)
    for t in (0, 10, 20):
        assert see("aaaa01", 10, now - 100 + t) == "" and see("aaaa03", 2, now - 100 + t, ground=True) == ""
    assert see("aaaa01", 0, now - 60) == "" and see("aaaa01", 0, now - 50) == "" and see("aaaa01", 0, now - 30) == "worse" and see("aaaa01", 0, now - 20) == "worse"
    assert [e["who"] for e in w.events] == ["XX01"]
    for t in (-60, -40, -20):
        r = see("aaaa02", 0, now + t)                       # heikko alusta asti: voi olla koneen oma vika, ei tapahtumaa
    assert r == "poor" and len(w.events) == 1
    s = w.summary(now)
    assert (s["air"], s["poor"], s["pct"], s["level"]) == (2, 2, None, "some")          # kahdesta koneesta ei lasketa osuutta
    for i in range(10, 20):
        see(f"aaaa{i}", 10, now - 5)
    assert w.summary(now)["pct"] == 8.3 and see("aaaa01", 10, now) == ""


def test_fault_messages_and_wrong_clock():
    assert fault("WRN/WN27010208000034000006NAV ADS-B RPTG 1 FAULT") == "ADS-B RPTG FAULT" and fault("NAV GPS2 FAULT") == fault("GPS L FAULT") == fault(".1/WRN/WN2701020800  345800506NAV GPS 1 FAULT") == "GPS FAULT"
    assert fault("FLR/FR27010208000034363106MMR1-GPSSU1(40RT1-1SN1)") == "GPS (MMR)" and fault("GPS PRIMARY LOST") and fault("GNSS JAMMING NEAR")
    assert fault("WRN/WN27010208000034580002NAV GPS 1 FAULT") == "" and fault("GPS POSITION N60000E025000") == "" and fault("FLT LOSTWITHIEL GPS") == "" and fault(None) == ""
    t = 1798876800                                          # 2.1.2027 08.00 UTC
    assert clock_off("REQPWI/TS080010,020127", t) is None and clock_off("REQPWI/TS080000,010127", t) == -86400 and clock_off("POX,XX,02JAN27,100000,", t) == 7200
    assert clock_off("/TS996199,999999", t) is None
    w, now = watch(), time.time()
    m = {"hex": "AAAA01", "reg": "XX-ABC", "flight": "XX123", "text": "WRN/WN27010208000034000006NAV ADS-B RPTG 1 FAULT", "t": now - 600, "up": False}
    for x in (m, {**m, "text": "WRN/WN27010208000034580006NAV GPS2 FAULT", "t": now - 580}, {**m, "up": True, "hex": "AAAA02"}):
        w.message(x)
    e, = w.events
    assert e["texts"] == ["ADS-B RPTG FAULT", "GPS FAULT"] and e["n"] == 2 and w.view()["events"][0].get("km") is None
    w.place("AAAA01", 61.0, 25.0, now - 500)
    assert w.view()["events"][0]["km"] == pytest.approx(111, abs=1) and w.summary(now)["level"] == "some"
    w.message({**m, "hex": "AAAA03", "kind": "HFDL"})
    w.message({**m, "hex": "AAAA04", "text": "REQPWI/TS010000,010120"})
    assert w.summary(now)["hits"] == 1                      # kaukainen kone ja väärä kello eivät kerro lähialueesta
    for h in ("AAAA05", "AAAA06"):
        w.message({**m, "hex": h})
    assert w.summary(now)["level"] == "many"


def test_ships_without_positioning_and_jumps():
    w, now = watch(), time.time()

    def see(mmsi, t, sec=30, lat=60.0):
        w.ship({"mmsi": mmsi, "name": "TESTI", "lat": lat, "lon": 25.0, "ts": now + t, "sec": sec}, now)
    for t, s in ((-300, 20), (-240, 63), (-180, 63), (-120, 63)):
        see(230000001, t, s)
    see(230000002, -300, 63)
    see(230000002, -200, 63)                                # ei koskaan toiminut: laitteen oma vika
    assert [(e["kind"], e["key"]) for e in w.events] == [("lost", "230000001")] and w.summary(now)["lost"] == 1
    see(230000003, -300)
    see(230000003, -240, lat=60.9)
    assert w.events[0]["kind"] == "jump" and w.events[0]["jump"] == 100
    for i in range(5):                                      # kaksi laivaa samalla tunnuksella
        see(230000003, -230 + i * 10, lat=60.0 if i % 2 == 0 else 60.9)
    assert all(e["kind"] != "jump" for e in w.events)


def test_own_gps_signal_drop():
    from bmmonitor.gps import Fix

    def nmea(body):
        x = 0
        for c in body:
            x ^= ord(c)
        return f"${body}*{x:02X}"
    f, w, now = Fix(), watch(), time.time()
    w.mon.gps = SimpleNamespace(cfg={"enabled": True}, fix=f)

    def second(t, snr, ok=True):
        f.feed(nmea("GPRMC,080000,%s,6000.000,N,02500.000,E,0.0,,020127,," % ("A" if ok else "V")), t)
        f.feed(nmea(f"GPGSV,2,1,05,01,40,083,{snr},02,17,308,{snr},12,07,344,{snr - 2},14,22,228,{snr}"), t)
        f.feed(nmea(f"GPGSV,2,2,05,15,10,100,{snr - 9},1"), t)          # lopussa signaalin numero (NMEA 4.1)
        w.own(t)
    for i in range(45):
        second(now + i * 10, 44)
    assert f.level() == 43.5 and not w.events
    for i in range(45, 60):
        second(now + i * 10, 28, ok=False)
    assert sorted(e["kind"] for e in w.events) == ["lost", "weak"] and next(e for e in w.events if e["kind"] == "weak")["drop"] == 16
    f.feed_gpsd({"class": "SKY", "satellites": [{"ss": 40, "used": True}] * 4}, now)
    assert f.snr["gpsd"][1] == [40.0] * 4


def test_ais_second_field_and_digitraffic():
    from bmmonitor.ais import AisFeed
    from bmmonitor.aisdec import decode_bits
    bits = f"{1:06b}{0:02b}{230000001:030b}{0:04b}" + "0" * 95 + f"{63:06b}" + "0" * 25
    assert len(bits) == 168 and decode_bits(bits)["sec"] == 63
    f = {"features": [{"mmsi": 230000001, "geometry": {"coordinates": [25.0, 60.0]}, "properties": {"timestamp": 62, "timestampExternal": 1798876800000}}]}
    assert AisFeed.parse_locations(f)[0]["sec"] == 62


@pytest.mark.skipif(os.name == "nt", reason="tiedoston oikeudet")
def test_backup_is_readable_only_by_the_user(tmp_path):
    async def go():
        mon = Monitor(tmp_path / "config.json")
        p = await mon.backups.make()
        assert p.stat().st_mode & 0o077 == 0
        close(mon)
    asyncio.run(go())


def test_receivers_feed_the_chart(tmp_path, monkeypatch):
    mon, now = Monitor(tmp_path / "config.json"), time.time()
    mon.cfg["services"]["location"].update(lat=60.0, lon=25.0)
    mon.cfg["adsb"].update(enabled=True, km=50)

    def rows(t, lat):
        from bmmonitor.adsb import parse_list
        return [{**a, "rf": True} for a in parse_list({"aircraft": [{"hex": "aaaa01", "lat": lat, "lon": 25.0, "alt_baro": 36000, "gs": 450, "seen": 0, "seen_pos": 0, "version": 2, "nac_p": 9, "nic": 8}]}, t)]
    for t, lat in ((now - 10, 62.0), (now - 5, 62.01)):
        mon.adsb.apply(rows(t, lat), (60.0, 25.0), t)
    assert mon.adsb.planes == {} and mon.gpswatch.summary()["air"] == 1          # kartan säteen ulkopuolella, mutta kuultu
    from bmmonitor import aisdec
    msgs = iter([{"type": 1, "mmsi": 230000001, "kind": "pos", "lat": 59.7, "lon": 25.0, "sec": 10}, {"type": 1, "mmsi": 230000001, "kind": "pos", "lat": 59.7, "lon": 25.001, "sec": 20}])
    monkeypatch.setattr(aisdec.Assembler, "feed", lambda self, s, now=None: next(msgs))
    mon.ais.feed_nmea("!", now=now - 20)
    mon.ais.feed_nmea("!", now=now - 10)
    mon.ranges.flush()
    assert mon.ranges.view("adsb", "24h")["sectors"][0]["km"] == pytest.approx(223.5, abs=1) and mon.ranges.view("ais", "24h")["sectors"][6] == {"km": pytest.approx(33.4, abs=.2), "n": 1}
    close(mon)
