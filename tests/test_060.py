"""0.60: antennien vertailu kuuluvuuskuviossa ja vastaanoton vahti. Tunnukset ja luvut keksitty."""
import asyncio
import json
import subprocess
import time

import pytest
from test_058b3 import STATIC, needs_node
from test_059b4 import close, store

from bmmonitor.app import Monitor, make_app
from bmmonitor.rxwatch import RxWatch, judge

H = 480012                                                  # tunti klo 12 UTC


# ---------------- antennien vertailu ----------------
def fill(mon, hour, src, kms, k="A"):
    """Tunnin havainnot suoraan tietokantaan: kms = {sektori: km}."""
    mon.ranges.db.executemany("INSERT OR REPLACE INTO obs VALUES (?,?,?,?,?,?,?)",
                              [(mon.ranges.home_key(mon.home), hour, src, s, f"{k}{s}", km, hour * 3600 + 60) for s, km in kms.items()])


def rate(mon, hour, src, n, mins=60, sig=""):
    mon.ranges.db.execute("INSERT OR REPLACE INTO rate VALUES (?,?,?,?,0,?)", (hour, src, sig, n, mins))


def test_antennas_are_compared_at_the_same_hours(tmp_path):
    mon = store(tmp_path)
    RxWatch(mon, mon.ranges)
    mon.ranges._aprs = lambda *_: []
    R, h = mon.ranges, int(time.time() // 3600)
    for i in range(1, 60):                                  # vaihto kymmenen tuntia sitten; ennen sitä kaksi vuorokautta
        new = i < 10
        fill(mon, h - i, "msg", {0: 200 if new else 100, 3: 300 if new else 200}, "N" if new else "V")
        rate(mon, h - i, "msg", 90 if new else 60)
    fill(mon, h - 15, "msg", {6: 400}, "X")                 # yksittäinen kaukainen kone hiljaisena tuntina, jolle ei ole paria
    mid = R.add_mark("  Uusi   antenni ", (h - 10) * 3600 + 1800, "msg", "Vanha")
    c = R.view("msg", "7d", mark=mid)["cmp"]
    assert c["fair"] and c["before"]["hours"] == c["after"]["hours"] == 9 and (c["before"]["name"], c["after"]["name"]) == ("Vanha", "Uusi antenni")
    assert {(h - i) % 24 for i in range(1, 10)} == {(t // 3600 + k) % 24 for t, k in ((int(c["after"]["from"]), i) for i in range(9))}
    assert c["before"]["sectors"][0]["km"] == 100 and c["after"]["sectors"][0]["km"] == 200 and c["before"]["sectors"][6]["km"] == 0
    assert (c["before"]["rate"], c["after"]["rate"]) == (60, 90)
    assert R.view("ais", "7d", mark=mid)["cmp"] is None and R.view("ais", "7d")["marks"] == []          # merkintä koskee vain viestejä
    R.close()


def test_comparison_without_common_hours_and_between_changes(tmp_path):
    mon = store(tmp_path)
    RxWatch(mon, mon.ranges)
    R, h = mon.ranges, int(time.time() // 3600)
    for i, km in ((9, 50), (8, 60), (6, 70), (5, 80), (3, 90), (2, 95)):
        fill(mon, h - i, "ais", {1: km})
    rate(mon, h - 5, "ais", 5, mins=20)                     # vastaanotin kuunteli vain osan tunnista: ei kelpaa
    a, b = R.add_mark("A2", (h - 7) * 3600 + 5), R.add_mark("A3", (h - 4) * 3600 + 5)
    c = R.compare("ais", a)
    assert not c["fair"] and c["before"]["sectors"][1]["km"] == 60 and c["after"]["sectors"][1]["km"] == 70 and c["before"]["name"] == ""
    c = R.compare("ais", b)
    assert c["before"]["name"] == "A2" and c["before"]["sectors"][1]["km"] == 70 and c["after"]["sectors"][1]["km"] == 95
    assert R.last_mark("ais", time.time())["id"] == b and R.last_mark("aprs:r1", time.time())["id"] == b
    R.del_mark(b)
    assert [m["name"] for m in R.marks("ais")] == ["A2"] and R.compare("ais", b) is None
    for bad in (("", time.time(), ""), ("X", time.time() + 7200, ""), ("X", 5.0, ""), ("X", time.time(), "aprs:olematon"), ("X", time.time(), "hf")):
        with pytest.raises(ValueError):
            R.add_mark(*bad)
    R.close()


def test_antenna_change_over_the_api_and_aprs_by_radio(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def go():
        mon = Monitor(tmp_path / "config.json")
        mon.cfg["services"]["location"].update(lat=60.0, lon=25.0)
        h, db = int(time.time() // 3600), mon.aprsrx.db
        for i, lat in ((26, 60.3), (2, 60.6)):
            for src in ("OH0AAA", "OH0AAB"):
                db.execute("INSERT INTO packets (ts, src, via, direct, path, lat, lon, radios) VALUES (?,?,?,?,?,?,?,?)", ((h - i) * 3600 + 9, src, src, 1, "", lat, 25.0, ",r1,"))
        db.commit()
        async with TestClient(TestServer(make_app(mon))) as c:
            r = await (await c.post("/api/range/mark", json={"op": "add", "name": "Uusi", "t": (h - 12) * 3600})).json()
            v = await (await c.get("/api/range", params={"src": "aprs", "mark": r["id"]})).json()
            assert v["cmp"]["fair"] and v["cmp"]["before"]["sectors"][0]["km"] == pytest.approx(33.4, abs=.2) and v["cmp"]["after"]["sectors"][0] == {"km": pytest.approx(66.7, abs=.2), "n": 2}
            assert (await c.post("/api/range/mark", json={"op": "add", "name": ""})).status == 400
            assert (await (await c.post("/api/range/mark", json={"op": "del", "id": r["id"]})).json())["ok"]
            assert (await (await c.get("/api/range", params={"src": "aprs"})).json())["marks"] == []
        close(mon)
    asyncio.run(go())


@needs_node
def test_comparison_is_drawn_with_both_antennas():
    js = (STATIC / "js" / "31-kuuluvuus.js").read_text("utf-8")
    js = js[:js.index("async function rangeLoad")]
    code = """const KM_PER_MI=1.609344,T=(s,v)=>s.replace(/\\{(\\w)\\}/g,(m,k)=>v[k]),LOC=()=>"fi",esc=x=>String(x),DIRS8=()=>["P","KO","I","KA","E","LO","L","LU"],IMPERIAL=()=>false,D=(k,d=0)=>k.toFixed(d)+" km";
""" + js + """
const S=a=>a.map(km=>({km,n:km?3:0})); const a=S([100,0,0,200,0,0,0,0,0,50,0,0]), b=S([150,0,0,100,0,0,80,0,0,0,0,0]);
RG={src:"msg",sectors:b,cmp:{before:{n:9,sectors:a},after:{n:9,sectors:b}}};
console.log(JSON.stringify([rangeSvg(b,540,a),rgText(0),rgText(3),rgText(6),rgPct(200,100)]));"""
    svg, n, e, s, pct = json.loads(subprocess.run(["node", "-"], input=code, capture_output=True, encoding="utf-8", check=True).stdout)
    assert "NaN" not in svg and svg.count("<path data-i") == 3 and svg.split('class="ghost"')[1].count("<path") == 3
    assert n.endswith("100 km → 150 km (+50 %)") and e.endswith("200 km → 100 km (−50 %)") and s.endswith("– → 80 km") and pct == "−50 %"


# ---------------- vastaanoton vahti ----------------
def hours(days, n, fix=0):
    """Tasainen liikenne: n(h) viestiä tunnissa."""
    return [(H - i, n((H - i) % 24), fix, 60) for i in range(days * 24, -1, -1)]


def test_watch_compares_with_the_same_time_of_day():
    day = lambda h: 300 if 6 <= h < 22 else 20                                      # noqa: E731
    r = hours(6, day)
    assert judge(r, H)["st"] == "ok" and judge(r[-30:], H) == {"st": "learn"} and judge([], H) == {"st": "learn"}
    assert judge([*r[:-2], (H - 1, 2, 0, 60), (H, 1, 0, 60)], H)["st"] == "low"
    assert judge([*r[:-2], (H - 1, 0, 0, 60), (H, 0, 0, 60)], H)["st"] == "silent"
    night = H - H % 24 + 2                                  # yöllä on aina hiljaista: se ei ole heikennys
    assert judge([x for x in r if x[0] <= night], night)["st"] == "ok"
    assert judge([(h, 1, 0, m) for h, _, _, m in r], H)["st"] == "few"          # yksi viesti tunnissa: ei voi päätellä
    assert judge([*r[:-2], (H, 300, 0, 30)], H) == {"st": "learn"}          # ohjelma on juuri käynnistetty
    assert judge(r, H, since_h=H - 30) == {"st": "learn"}                  # uusi antenni: vertailu alkaa alusta


def test_watch_trusts_fixed_stations_more_than_traffic():
    r = [(h, n, 240, 60) for h, n, _, _ in hours(4, lambda h: 300)]
    quiet_day = [*r[:-2], (H - 1, 20, 240, 60), (H, 15, 235, 60)]          # pyhäpäivä: liikennettä vähän, tukiasema kuuluu kuten ennen
    s = judge(quiet_day, H)
    assert s["st"] == "ok" and s["fix"] and s["base"] == 240
    s = judge([*r[:-2], (H - 1, 200, 40, 60), (H, 200, 30, 60)], H)
    assert s["st"] == "low" and s["now"] == 35
    shaky = [(h, n, 240 if h % 3 else 0, 60) for h, n, _, _ in r]          # tukiasema kuuluu vain välillä: ei kelpaa mittariksi
    assert judge(shaky, H)["fix"] is False


def test_watch_counts_hours_and_alerts_once(tmp_path, monkeypatch):
    mon = Monitor(tmp_path / "config.json")
    W, now = mon.rxwatch, H * 3600 + 600.0
    mon.cfg["rxwatch"]["alert"] = True
    monkeypatch.setattr(W, "active", lambda t: {"ais": "ais:x"})
    W.hit("ais", True)
    W.hit("ais")
    W.hit("aprs:poissa")                                    # radio ei ole enää käytössä: ei riviä
    W.tick(now)
    W.tick(now + 60)
    assert mon.ranges.db.execute("SELECT * FROM rate").fetchall() == [(H, "ais", "ais:x", 1, 1, 2)]
    mon.ranges.db.execute("DELETE FROM rate")
    for h, n, f, m in [*hours(4, lambda h: 300, 240)[:-2], (H - 1, 5, 10, 60), (H, 5, 10, 50)]:
        mon.ranges.db.execute("INSERT INTO rate VALUES (?,?,?,?,?,?)", (h, "ais", "ais:x", n, f, m))
    W.check(now)
    assert W.state["ais"]["st"] == "maybe" and not mon.watcher.alerts
    for i in range(4):
        W.check(now + 600 * (i + 1))
    assert W.state["ais"]["st"] == "low" and W.state["ais"]["since"] == now and len(mon.watcher.alerts) == 1
    a = mon.watcher.alerts[0]
    assert a["service"] == "rx" and "Laivat" in a["title"] and "5 %" in a["body"] and "liikenne" not in a["body"]
    mon.ranges.db.execute("UPDATE rate SET fix = 240 WHERE hour >= ?", (H - 1,))
    W.check(now + 2400)
    assert W.state["ais"]["st"] == "ok" and not W.bad and mon.snapshot()["rxwatch"]["ais"]["st"] == "ok"
    close(mon)


def test_receivers_are_counted(tmp_path, monkeypatch):
    mon = Monitor(tmp_path / "config.json")
    W, now = mon.rxwatch, time.time()
    mon.acars.feed_bytes(json.dumps({"vdl2": {"freq": 136975000, "t": {"sec": int(now)}, "avlc": {"src": {"addr": "10AAAA", "type": "Ground station"}, "dst": {"addr": "FFFFFF"}, "xid": {"type": "GSIF", "vdl_params": []}}}}).encode(), "udp")
    assert W.hits == {"msg": [0, 1]}
    mon.cfg["acars"]["enabled"] = True
    assert W.active(now)["msg"] == "net"
    monkeypatch.setattr(mon.sdr, "sticks", lambda: [{"id": "a", "use": "both"}, {"id": "b", "use": "ais"}, {"id": "c", "use": "hf"}])
    mon.sdr.state.update(a={"st": "ok"}, b={"st": "bad"}, c={"st": "ok"})
    assert W.active(now) == {"adsb": "both:a", "msg": "both:a"}          # viallinen tikku ei kuuntele, joten sitä ei arvioida
    W.plane("aaaa01", now - 5)
    W.plane("aaaa02", now - 90)
    W.tick(now)
    assert sorted(mon.ranges.db.execute("SELECT src, n, fix, mins FROM rate").fetchall()) == [("adsb", 1, 0, 1), ("msg", 0, 1, 1)]
    close(mon)


def test_hidden_controls_stay_hidden():
    """.form label ja .fld saavat tyyleistä display-arvon, joka ohittaisi hidden-määreen."""
    css, html = (STATIC / "app.css").read_text("utf-8"), (STATIC / "index.html").read_text("utf-8")
    assert ".rgbar [hidden], #rgMarkForm[hidden], #rgMarkForm [hidden] { display: none !important; }" in css
    bar = html[html.index('class="frow rgbar"'):html.index('id="rgCmpBox"')]
    assert all(f'id="{i}"' in bar for i in ("rgCmpL", "rgRadio", "rgPeriod", "rgMarkBtn", "rgMarkForm", "rgMkPrevL"))
