"""0.53.0b1: HF-välilehti – DX-klusteri, "kuka kuuluu nyt" -lista, tarvitsen vielä, viritys spotista ja oma spotti."""
import asyncio
import time
from types import SimpleNamespace as NS

import pytest
from bmmonitor import app, dxcluster as dc
from bmmonitor.hfspots import DEFAULT_HF, HfSpots, normalize_hf
from bmmonitor.i18n import set_lang
from bmmonitor.lan import ADDRESS_FIELDS
from bmmonitor.qso import DEFAULT_LOG, QsoLog
from bmmonitor.rigdesk import RigDesk, rig_mode
from bmmonitor.webpush import alert_target

NOW = 1798299300        # 26.12.2026 15.35 UTC


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


# ---------------------------------------------------------------- rivit
def test_spot_lines():
    s = dc.parse_spot("DX de OH2XX:     14205.0  K1ABC        5-9 in Finland UP 5            1534Z KP20\x07\x07", NOW)
    assert (s["by"], s["call"], s["khz"], s["cmt"], s["grid"], s["skimmer"], s["old"]) == ("OH2XX", "K1ABC", 14205.0, "5-9 in Finland UP 5", "KP20", False, False)
    assert NOW - s["t"] == 60
    s = dc.parse_spot("DX de DF7GB-#:    14027.0  F5VHQ        CW   9dB Q:9 Z:14,15,20 5    1534Z", NOW)
    assert s["skimmer"] and s["by"] == "DF7GB"
    assert dc.parse_spot("DX de K1TTT-2-#:  7012.3  OH0/DL1ABC   CW 1533Z", NOW)["call"] == "OH0/DL1ABC"
    s = dc.parse_spot("  14205.0  3Y0K        26-Dec-2026 1534Z  loud                <OH2XX-1>", NOW)
    assert s["old"] and s["by"] == "OH2XX" and s["cmt"] == "loud"
    # puolenyön yli: 23.59Z on eilistä
    mid = NOW - NOW % 86400 + 120
    assert mid - dc.parse_spot("DX de OH2XX: 7100.0 K1ABC 2359Z", mid)["t"] == 180


@pytest.mark.parametrize("line", ["", "WWV de VE7CC <18Z> : SFI=150", "To ALL de K1TTT: 14205.0 hello 1534Z", "DX de OH2XX: 14205.0 K1ABC no time", "DX de OH2XX: 14205.0 K1ABC 2577Z",
                                  "  14205.0  K1ABC  99-Xyz-2026 1534Z x <OH2XX>", "DX de ABC: 14205.0 TEST 1534Z", "DX de OH2XX: 14205.0 K1ABC " + " " * 5000 + "x"])
def test_other_lines_are_not_spots(line):
    assert dc.parse_spot(line, NOW) is None


def test_mode_from_comment_or_frequency():
    m = lambda k, t="": dc.mode_of(k, t)      # noqa: E731
    assert m(14205) == ("SSB", "PH") and m(14020) == ("CW", "CW") and m(14074) == ("FT8", "DG") and m(14080) == ("FT4", "DG") and m(7130) == ("SSB", "PH")
    assert m(7012, "SSB test")[1] == "PH" and m(14205, "CW 599") == ("CW", "CW") and m(14090, "FT8 F/H") == ("FT8", "DG") and m(29600) == ("FM", "PH")
    assert m(14236, "FreeDV RADE") == ("FREEDV", "PH") and m(3730, "usb") == ("SSB", "PH")


@pytest.mark.parametrize("khz,text,tx", [(14195, "up 5-10", 14200), (14195, "5 up", 14200), (7005, "UP", 7006), (3795, "DN 5", 3790), (14195, "QSX 14.205", 14205), (14195, "qsx 205", 14205),
                                         (14195, "QSX 14210", 14210), (14195, "up 59 in italy", None), (14195, "wake up", None), (14195, "tnx 73", None), (14195, "QSX 7100", None)])
def test_split(khz, text, tx):
    assert dc.split_khz(khz, text, "CW" if khz < 7040 and khz > 7000 else "PH") == tx


def test_digital_dial():
    assert dc.dial_khz(14075.3, "FT8", True) == 14074 and dc.dial_khz(14091.5, "FT8", True) == 14090 and dc.dial_khz(14090, "FT8") == 14090 and dc.dial_khz(7048.9, "FT4", True) == 7047.5


# ---------------------------------------------------------------- lista
@pytest.fixture
def hf(tmp_path):
    cfg = {"hf": {**DEFAULT_HF, "enabled": True}, "log": {**DEFAULT_LOG, "my_call": "OH2BEA"}, "services": {"location": {"lat": 60.2, "lon": 25.0}}, "propagation": {"enabled": True, "rbn": True},
           "watch": {"list": ["SM5EFG"]}, "activations": {"enabled": True}, "messaging": {"login": ""}}
    w = NS(seq=0, alerts=type("A", (list,), {"appendleft": lambda s, a: s.insert(0, a)})())
    mon = NS(cfg=cfg, dirty=False, watcher=w, touch=lambda: None, hub=NS(announce=lambda *a, **k: sms.append(a[1])), act=NS(spots=[]))
    sms = mon.sms = []
    mon.qso = QsoLog(mon, tmp_path / "log.sqlite")
    h = mon.hf = HfSpots(mon)
    yield h
    mon.qso.db.close()


def line(h, call="K1ABC", khz=14205.0, cmt="", by="OH2XX", ago=60):
    h._on_line(f"DX de {by}: {khz} {call} {cmt} {time.strftime('%H%M', time.gmtime(time.time() - ago))}Z")


def calls(r):
    return [x["call"] for x in r["rows"]]


def test_near_and_far(hf):
    line(hf, "K1ABC", by="OH6BG")
    line(hf, "JA1XYZ", by="K3LR")
    line(hf, "OH2BEA", by="SM5ABC")                  # oma kutsu ei kuulu listaan
    line(hf, "DL1ABC", khz=145500.0)                 # ei HF
    r = hf.query()
    assert calls(r) == ["K1ABC"] and r["all"] == 2 and r["matrix"]["20m"]["PH"] == 1
    x = r["rows"][0]
    assert x["by"]["call"] == "OH6BG" and x["by"]["km"] < 500 and x["name"].startswith("United States") and 5500 < x["km"] < 7500 and 280 < x["az"] < 320
    r = hf.query(near=False)
    assert set(calls(r)) == {"K1ABC", "JA1XYZ"} and next(x for x in r["rows"] if x["call"] == "JA1XYZ")["near"] == 0
    hf.cfg["near_km"] = 0
    assert len(hf.query()["rows"]) == 2


def test_filters_and_merge(hf):
    line(hf, "K1ABC", 14205.0, "UP 5", "OH6BG", 300)
    line(hf, "K1ABC", 14205.0, "", "SM5EFG", 60)
    hf.rbn({"dx": "K1ABC", "khz": 14020.1, "md": "CW", "skimmer": "OH6BG", "t": time.time(), "rp": 12})
    hf.heard({"sc": "HL1ZAB", "f": 14075300, "md": "FT8", "rc": "OH2XA", "t": time.time(), "src": "pskr", "r": (60.3, 25.1), "rp": -9, "sl": "PM37"})
    r = hf.query()
    assert len(r["rows"]) == 3 and r["matrix"]["20m"] == {"PH": 1, "CW": 1, "DG": 1, "need": 0}
    ph = hf.query(cls=["PH"])["rows"][0]
    assert ph["n"] == 2 and ph["cmt"] == "UP 5" and ph["split"] == 14210 and ph["tune"] == {"hz": 14205000, "m": "SSB", "tx": 14210000}
    dg = hf.query(cls=["DG"])["rows"][0]
    assert dg["tune"] == {"hz": 14074000, "m": "FT8"} and dg["exact"] and dg["by"]["snr"] == -9 and dg["by"]["km"] < 30
    assert calls(hf.query(text="hl1")) == ["HL1ZAB"] and calls(hf.query(text="korea")) == ["HL1ZAB"] and not hf.query(bands=["40m"])["rows"]
    line(hf, "K1ABC", 14240.0, "", "OH6BG", 0)       # uusi taajuus: vanha split ei enää päde
    assert hf.query(cls=["PH"])["rows"][0]["split"] is None


def test_old_spots_go_away(hf):
    line(hf, "K1ABC", ago=50 * 60)
    assert not hf.query(30)["rows"] and len(hf.query(60)["rows"]) == 1
    hf.prune(time.time() + 1200)
    assert not hf.spots


def test_cluster_skimmers_only_without_own_rbn(hf):
    t = time.strftime("%H%MZ", time.gmtime())
    hf._on_line(f"DX de OH6BG-#: 14020.0 W1AW CW 20 dB 25 WPM CQ {t}")
    assert not hf.spots
    hf.mon.cfg["propagation"]["enabled"] = False
    hf._on_line(f"DX de OH6BG-#: 14020.0 W1AW CW 20 dB 25 WPM CQ {t}")
    assert calls(hf.query()) == ["W1AW"] and hf.query()["rows"][0]["cmt"] == ""


def test_activations_in_list(hf):
    hf.mon.act.spots = [{"prog": "pota", "call": "SM5ABC", "ref": "SE-0101", "name": "Tyresta", "khz": 14285.0, "band": "20m", "mode": "SSB", "time": time.time() - 60, "spotter": "SM5ABC"},
                        {"prog": "wwff", "call": "ES1XYZ", "ref": "ESFF-0050", "name": "Lahemaa", "khz": 7130.0, "band": "40m", "mode": "", "time": time.time() - 60, "spotter": "OH2XX-1"},
                        {"prog": "pota", "call": "OH2XYZ", "ref": "FI-0012", "name": "Nuuksio", "khz": 433500.0, "band": "70cm", "mode": "FM", "time": time.time(), "spotter": "X"}]
    r = hf.query()
    assert calls(r) == ["ES1XYZ"] and r["rows"][0]["ref"]["ref"] == "ESFF-0050"
    own = next(x for x in hf.query(near=False)["rows"] if x["call"] == "SM5ABC")
    assert own["by"] is None and own["n"] == 0                # oma ilmoitus ei kerro, että asema kuuluu jossakin
    line(hf, "SM5ABC", 14285.0, by="OH6BG", ago=0)
    assert next(x for x in hf.query()["rows"] if x["call"] == "SM5ABC")["ref"]["ref"] == "SE-0101"


def qso(h, call, band="20m", mode="SSB", **kw):
    h.mon.qso.add({"call": call, "start": time.time() - 86400, "band": band, "mode": mode, **kw})


def test_needs(hf):
    line(hf, "K1ABC")
    assert hf.query()["rows"][0]["need"] == "" and hf.query()["log"] == 0       # tyhjä loki: kaikkea ei merkitä uudeksi
    qso(hf, "DL1AAA")
    assert hf.query()["rows"][0]["need"] == "dxcc"
    qso(hf, "W1AW", "40m", "CW")
    assert hf.query()["rows"][0]["need"] == "band"
    qso(hf, "W2AA", "20m", "CW")
    assert hf.query()["rows"][0]["need"] == "mode" and hf.query(need=True)["total"] == 1
    qso(hf, "K1ABC", "20m", "SSB")
    x = hf.query()["rows"][0]
    assert x["need"] == "" and x["dupe"] and not hf.query(need=True)["rows"]
    hf.cfg["need_by"] = "confirmed"
    assert hf.query()["rows"][0]["need"] == "dxcc"
    hf.cfg["need_by"] = "worked"
    line(hf, "JA1XYZ", 21295.0)
    qso(hf, "JA1XYZ", "15m", "SSB", prop_mode="INTERNET")         # internetin kautta pidetty ei täytä tarvetta
    assert next(x for x in hf.query()["rows"] if x["call"] == "JA1XYZ")["need"] == "dxcc"


def test_alerts(hf):
    qso(hf, "DL1AAA")
    line(hf, "K1ABC")
    assert not hf.mon.watcher.alerts
    hf.cfg.update(alert_dxcc=True, sms=True)
    line(hf, "JA1XYZ", by="K3LR")                     # ei kuulu lähialueella
    line(hf, "VK2AA", ago=20 * 60)                    # vanha
    assert not hf.mon.watcher.alerts
    line(hf, "K1ABC", ago=0)
    line(hf, "W5XYZ", 21295.0, ago=0)
    a = hf.mon.watcher.alerts
    assert len(a) == 1 and "K1ABC" in a[0]["title"] and a[0]["service"] == "hf" and "14,205 MHz SSB" in a[0]["body"] and len(hf.mon.sms) == 1
    assert alert_target(a[0]) == {"tab": "hf", "go": "hf-list"}
    line(hf, "DL2BB", 21295.0, ago=0)
    assert len(a) == 1
    hf.cfg["alert_band"] = True
    line(hf, "DL2BB", 21295.0, by="OH6BG", ago=0)
    assert len(a) == 2 and "15m" in a[0]["title"]


# ---------------------------------------------------------------- asetukset
def test_config():
    c = normalize_hf({"enabled": 1, "node": "own", "host": "cluster.example.com", "port": "7373", "call": "oh2bea-2", "near_km": "500"}, {})
    assert c["enabled"] is True and c["port"] == 7373 and c["call"] == "OH2BEA-2" and c["near_km"] == 500
    for bad in ({"node": "xx"}, {"node": "own"}, {"host": "a b"}, {"host": "http://x/"}, {"port": 0}, {"near_km": 123}, {"call": "hello"}, {"need_by": "x"}):
        with pytest.raises(ValueError):
            normalize_hf(bad, {})
    assert ("hf", "host") in ADDRESS_FIELDS and "hf" in app.HIDEABLE_TABS
    assert dc.default_node((60, 25)) == "g6nhu" and dc.default_node((40, -75)) == "w3lpl" and dc.default_node((-35, 150)) == "zl2arn" and dc.default_node((3, 101)) == "9m2pju" and dc.default_node(None)
    assert len({n[0] for n in dc.NODES}) == len(dc.NODES)


# ---------------------------------------------------------------- yhteys
class Node:
    """Pieni klusterisolmu: telnet-neuvottelu, kehote, sh/dx ja spottien vastaanotto."""

    def __init__(self, mode="ok"):
        self.mode, self.got = mode, []

    async def __aenter__(self):
        self.srv = await asyncio.start_server(self.client, "127.0.0.1", 0)
        self.port = self.srv.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *a):
        self.srv.close()

    async def client(self, r, w):
        w.write(b"\xff\xfb\x01\xff\xfd\x03Welcome to TEST-1\r\nlogin: ")
        self.got.append((await r.readline()).decode().strip())
        if self.mode == "password":
            w.write(b"\xff\xfb\x01password: ")
        elif self.mode == "busy":
            w.write(b"Sorry, OH2BEA is already connected\r\n")
        else:
            w.write(b"Hello OH2BEA, this is TEST-1\r\nOH2BEA de TEST-1 >\r\n")
        while True:
            ln = (await r.readline()).decode().strip()
            if not ln:
                break
            self.got.append(ln)
            t = time.gmtime()
            if ln.startswith("sh/dx"):
                w.write(time.strftime(" 14205.0  K1ABC  %d-%b-%Y %H%MZ  loud  <OH6BG>\r\n", t).encode())
            elif ln.startswith("DX "):
                _, f, call, *cmt = ln.split()
                w.write((f"DX de OH2BEA: {f} {call} {' '.join(cmt)} {time.strftime('%H%MZ', t)}\r\n" if self.mode == "ok" else "You must be registered to send spots\r\n").encode())


async def until(f, s=8.0):
    for _ in range(int(s / 0.05)):
        if f():
            return True
        await asyncio.sleep(0.05)
    return False


def own_node(hf, port):
    hf.mon.cfg["hf"].update(node="own", host="127.0.0.1", port=port)


@pytest.mark.parametrize("mode", ["ok", "unregistered"])
def test_connection_and_own_spot(hf, mode):
    async def go():
        async with Node(mode) as n:
            own_node(hf, n.port)
            t = asyncio.create_task(hf.run())
            assert await until(lambda: hf.cluster.state["connected"] and hf.spots)
            assert n.got == ["OH2BEA", "sh/dx/30"] and calls(hf.query()) == ["K1ABC"]
            await asyncio.sleep(0.3)
            assert len(n.got) == 2                       # mitään muuta ei lähde itsestään
            for bad in ((14205, "OH2BEA"), (14205, "HELLO"), (145500, "K1ABC")):
                with pytest.raises(ValueError):
                    await hf.send_spot(*bad)
            r = await hf.send_spot(21295.04, "ja1xyz", "SSB\r\nBYE ä up 5")
            assert n.got[-1] == "DX 21295.0 JA1XYZ SSBBYE up 5"
            assert r == "OK" if mode == "ok" else "registered" in r
            with pytest.raises(ValueError):
                await hf.send_spot(21295, "JA1XYZ")      # liian pian
            hf.mon.cfg["hf"]["enabled"] = False
            hf.reconfigure()
            assert await until(lambda: hf.cluster.state["ok"] is None) and not hf.spots
            with pytest.raises(ValueError):
                await hf.send_spot(21295, "JA1XYZ")
            t.cancel()
    asyncio.run(go())


@pytest.mark.parametrize("mode,text", [("password", "salasanan"), ("busy", "OH2BEA-2")])
def test_refused(hf, mode, text):
    async def go():
        async with Node(mode) as n:
            own_node(hf, n.port)
            t = asyncio.create_task(hf.run())
            assert await until(lambda: hf.cluster.state["error"])
            assert text in hf.snapshot()["error"] and not hf.snapshot()["connected"]
            await asyncio.sleep(0.3)
            assert len([x for x in n.got if x == "OH2BEA"]) == 1      # ei uutta yritystä heti
            t.cancel()
    asyncio.run(go())


def test_no_call_no_connection(hf):
    async def go():
        hf.mon.cfg["log"]["my_call"] = ""
        t = asyncio.create_task(hf.run())
        assert await until(lambda: hf.cluster.state["error"])
        assert "kutsu" in hf.cluster.state["error"]
        t.cancel()
    asyncio.run(go())


# ---------------------------------------------------------------- radio
def test_rig_mode():
    md = ["USB", "LSB", "CW", "PKTUSB", "RTTY", "FM"]
    assert [rig_mode("SSB", f, md) for f in (3_700_000, 5_354_000, 7_130_000, 14_205_000)] == ["LSB", "USB", "LSB", "USB"]
    assert rig_mode("FT8", 7_074_000, md) == "PKTUSB" and rig_mode("FT8", 7_074_000, ["USB"]) == "USB" and rig_mode("CW", 7_010_000, md) == "CW" and rig_mode("RTTY", 14_085_000, ["USB", "LSB"]) == "LSB"
    assert rig_mode("FREEDV", 14_236_000, md) == "USB" and rig_mode("FM", 29_600_000, md) == "FM"


def desk_for(monkeypatch, split="0", can=True):
    sent = []

    async def ext(addr, cmds, t=0):
        sent.extend(cmds)
        return [(0, [f"Split: {split}"] if c == "s" else []) for c in cmds]
    from bmmonitor import rigctl
    monkeypatch.setattr(rigctl, "ext", ext)
    monkeypatch.setattr(rigctl, "ext_value", lambda r, lab="": r[1][0].split(": ")[1] if r[1] else None)
    rx = NS(cfg={"radios": [{"id": "r1", "type": "rig", "band": "hf", "rig": {"kind": "rigctld"}}]}, rig_state={}, mon=NS(touch=lambda: None, act=None), links={})
    d = RigDesk(rx)
    d.caps["r1"] = {"known": True, "modes": ["USB", "LSB", "CW", "PKTUSB"], "ranges": [(100_000, 30_000_000)], "split": can, "freq": True, "tone": False, "shift": False}
    return d, sent


def test_tune_from_spot(monkeypatch):
    d, sent = desk_for(monkeypatch)
    asyncio.run(d._spot("r1", "x", {"hz": 14195000, "m": "SSB", "tx": 14200000}))
    assert sent == ["F 14195000", "M USB -1", "S 1 VFOB", "I 14200000", "X USB -1"]
    d, sent = desk_for(monkeypatch, split="1")
    asyncio.run(d._spot("r1", "x", {"hz": 7130000, "m": "SSB"}))
    assert sent == ["F 7130000", "M LSB -1", "s", "S 0 VFOA"]            # edellisen aseman split ei jää päälle
    d, sent = desk_for(monkeypatch, can=False)
    asyncio.run(d._spot("r1", "x", {"hz": 14195000, "m": "SSB", "tx": 14200000}))
    assert sent == ["F 14195000", "M USB -1"]
    with pytest.raises(ValueError):
        asyncio.run(d._spot("r1", "x", {"hz": 50110000, "m": "SSB"}))
    assert not any(x.startswith("T ") for x in sent)                      # lähetintä ei avata


def test_alert_limit_and_dead_node(hf):
    qso(hf, "DL1AAA")
    hf.cfg["alert_dxcc"] = True
    for c in ("K1ABC", "JA1XYZ", "VK2AA", "ZL1AA", "PY2AA", "LU1AA", "ZS6AA", "VE3AA", "G4AA"):
        line(hf, c, ago=0)
    assert len(hf.mon.watcher.alerts) == 6

    async def go():
        own_node(hf, 1)
        t = asyncio.create_task(hf.run())
        assert await until(lambda: hf.cluster.state["error"], 25)
        assert hf.cluster.state["error"] == "Solmu ei vastaa"
        t.cancel()
    asyncio.run(go())
