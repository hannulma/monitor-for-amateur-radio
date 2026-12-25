"""0.51.0b2: Laitteet-välilehden osiot BrandMeister- ja Winlink-välilehdille, majakan odotus ja paluu APRS-taajuudelle, Hamlibin tarkistus."""
import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from bmmonitor import doctor, rigctl, station as stmod
from bmmonitor.i18n import set_lang
from bmmonitor.webpush import alert_target
from test_051 import FakeRig, _link, _rx

STATIC = Path(__file__).parent.parent / "bmmonitor" / "static"


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


def _radio(rid="r1", band="vhf", **kw):
    return {"id": rid, "name": rid, "type": "kiss_tcp", "enabled": True, "tx": True, "band": band, "rig": {"kind": "rigctld", "addr": "x:1"}, **kw}


def _at(rx, rid, hz, mode="FM", **kw):
    rx.rig_state[rid] = {"ok": True, "hz": hz, "mode": mode, "at": time.time(), **kw}
    rx.desk.caps.setdefault(rid, {"known": True, "freq": True, "spec": "", "n": 0, "at": 0})


def test_beacon_waits_only_when_nobody_else_sends():
    rx = _rx([_radio()])
    rx.links["r1"] = _link("r1")
    _at(rx, "r1", 144_800_000)
    assert rx.routes.waiting() == []
    _at(rx, "r1", 145_500_000)
    w = rx.routes.waiting()
    assert w == [{"id": "r1", "name": "r1", "sat": False, "hz": 145_500_000, "to": {"n": "APRS", "hz": 144_800_000}}]
    _at(rx, "r1", 145_825_000)
    assert rx.routes.waiting()[0]["sat"] and rx.routes.waiting()[0]["to"]["hz"] == 144_800_000
    _at(rx, "r1", 145_500_000, no_set=True)                       # ohjaus ei salli vaihtoa: ei paluupainiketta
    assert rx.routes.waiting()[0]["to"] is None
    # toinen saman kaistan radio on APRS-taajuudella: majakka lähtee sillä
    rx.cfg["radios"].append(_radio("r2"))
    rx.links["r2"] = _link("r2")
    _at(rx, "r2", 144_800_000)
    assert rx.routes.waiting() == []
    # eri kaistat: ilman valintaa majakka lähtee toisella kaistalla, valinnan kanssa puuttuva kaista odottaa
    rx.cfg["radios"][1]["band"] = "uhf"
    _at(rx, "r2", 432_500_000)
    assert rx.routes.waiting() == []
    rx.cfg["bands"] = {"vhf": {"beacon": True}, "uhf": {"beacon": True}}
    assert [w["id"] for w in rx.routes.waiting()] == ["r1"]
    # molemmat sivussa ilman valintaa: vain pääkaistan radio
    rx.cfg["bands"] = {}
    _at(rx, "r2", 433_500_000)
    assert [w["id"] for w in rx.routes.waiting()] == ["r1"]
    rx.cfg["main_band"] = "uhf"
    assert [w["id"] for w in rx.routes.waiting()] == ["r2"]


def test_return_goes_to_the_last_used_aprs_channel():
    rx = _rx([_radio("hf", "hf")])
    r = rx.cfg["radios"][0]
    _at(rx, "hf", 14_200_000, "USB")
    mem = rx.desk.mem(r)
    assert mem[rx.desk.home(r)]["hz"] == 14_103_000                # sama bandi, kun APRS:ää ei ole vielä käytetty
    _at(rx, "hf", 3_700_000, "LSB")
    assert mem[rx.desk.home(r)]["hz"] == 7_047_600                 # muuten listan ensimmäinen
    _at(rx, "hf", 10_151_000, "LSB")                               # sama kanava kuin 10,1476 USB
    rx.desk.note("hf")
    _at(rx, "hf", 14_200_000, "USB")
    rx.desk.note("hf")
    assert mem[rx.desk.home(r)]["hz"] == 10_147_600
    r["mem"] = []
    assert rx.desk.home(r) is None and rx.desk.back("hf") is None


def test_return_button_tunes_the_radio():
    async def go():
        rig = FakeRig()
        addr = await rig.start()
        rx = _rx([_radio(rig={"kind": "rigctld", "addr": addr})])
        rx._rigs, rx.rig_addr = (lambda: [{"id": "r1", "kind": "rigctld", "addr": addr}]), (lambda rid: addr)
        rx.links["r1"] = _link("r1")
        _at(rx, "r1", 145_500_000)
        await rx.desk.load_caps("r1", addr, "s")
        assert rx.routes.waiting()
        rig.log.clear()
        st = await rx.desk.set("r1", "aprs")
        assert rig.log[0] == "F 144800000" and st["rig"]["hz"] == 144_800_000 and st["rig"]["aprs"] is True
        assert rx.routes.waiting() == []
        rx.cfg["radios"][0]["mem"] = []
        with pytest.raises(ValueError):
            await rx.desk.set("r1", "aprs")
        rig.srv.close()
    asyncio.run(go())


def _station(route="rf", sent=None):
    rx = _rx([_radio()])
    rx.links["r1"] = _link("r1")
    rx.transmit_on = lambda ln, c, d, p, i: sent.append((c, i))
    rx.cfg.update(beacon={**stmod.DEFAULT_BEACON, "enabled": True, "call": "OH2ABC-10", "route": route}, igate={"enabled": False})
    queue = asyncio.Queue()
    mon = NS(cfg={"aprsrx": rx.cfg, "messaging": {"login": "OH2ABC-10"}, "services": {"location": {"lat": 60.2, "lon": 24.9}}},
             hub=NS(aprs=NS(connected=route != "rf", verified=route != "rf", queue=queue)), touch=lambda: None, aprsrx=rx)
    return rx, stmod.Station(mon), queue


def test_waiting_beacon_is_not_an_error_and_goes_out_after_return(monkeypatch):
    async def go():
        real = asyncio.sleep
        monkeypatch.setattr(stmod.asyncio, "sleep", lambda s, *a: real(min(s, 0.01)))
        monkeypatch.setattr(stmod, "BACK_WAIT", 0)
        sent = []
        rx, st, _ = _station(sent=sent)
        _at(rx, "r1", 145_500_000)
        task = asyncio.create_task(st.run())
        await real(0.1)
        assert not sent and st.held and st.status["beacon_error"] is None and st.status["beacon_next"] is None
        assert st.snapshot()["beacon_wait"][0]["id"] == "r1"
        with pytest.raises(ConnectionError, match="APRS-taajuudella"):       # Lähetä nyt kertoo syyn
            st.send_beacon()
        assert st.status["beacon_error"] is None
        _at(rx, "r1", 144_800_000)
        st.wake.set()
        await real(0.1)
        assert len(sent) == 1 and not st.held and st.snapshot()["beacon_wait"] == []
        task.cancel()
    asyncio.run(go())


def test_beacon_to_internet_does_not_wait():
    async def go():
        sent = []
        rx, st, q = _station("both", sent)
        _at(rx, "r1", 145_500_000)
        st.send_beacon()
        assert not sent and q.qsize() == 1 and st.status["beacon_error"] is None and st.beacon_wait()
        rx.cfg["beacon"]["route"] = "is"
        assert st.beacon_wait() == []
        rx.cfg["beacon"].update(route="rf", enabled=False)
        assert st.beacon_wait() == []
    asyncio.run(go())


@pytest.mark.parametrize("old, hidden", [
    ({"hidden_tabs": ["laitteet", "tilastot"]}, ["tilastot"]),
    ({"hidden_tabs": ["seuranta"], "watch": {"list": ["OH2ABC"]}}, []),
    ({"hidden_tabs": ["seuranta"], "devices": {"list": [{"id": 244207, "note": ""}]}}, []),
    ({"hidden_tabs": ["seuranta"]}, ["seuranta"]),
    ({"hidden_tabs": ["seuranta", "laitteet"], "watch": {"list": ["OH2ABC"]}}, ["seuranta"]),
    ({"hidden_tabs": ["winlink"], "winlink": {"gw_calls": ["OH2ABC-10"]}}, []),
    ({"hidden_tabs": ["seuranta"], "watch": {"list": ["OH2ABC"]}, "devices_moved": True}, ["seuranta"]),
])
def test_devices_tab_moves_once(tmp_path, old, hidden):
    from bmmonitor.app import Monitor
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"onboarded": True, "winlink": {}, **old}), encoding="utf-8")
    mon = Monitor(p, demo=True)
    assert mon.cfg["hidden_tabs"] == hidden and mon.cfg["devices_moved"] is True
    assert mon.cfg["watch"]["list"] == (old.get("watch") or {}).get("list", [])
    mon.update_config({"hidden_tabs": ["laitteet", "checkin"]})               # vanha varmuuskopio tai avoin vanha sivu
    assert mon.cfg["hidden_tabs"] == ["checkin"]


def test_notifications_open_the_new_places():
    assert alert_target({"kind": "kaveri"}) == {"tab": "seuranta", "go": "bm-friends"}
    assert alert_target({"kind": "laite_pois"}) == {"tab": "seuranta", "go": "bm-devices"}
    assert alert_target({"kind": "palvelu", "service": "winlink-gw"}) == {"tab": "winlink", "go": "dev-wlgw"}
    assert alert_target({"kind": "palvelu", "service": "warnings"}) == {"tab": ""}


def test_sections_are_before_settings():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    def at(key):
        assert html.count(f'data-fold="{key}"') == 1, key
        return html.index(f'data-fold="{key}"')
    assert at("bm-nets") < at("bm-devices") < at("bm-friends") < at("bm-settings") < at("cfg-monitor") < at("cfg-friends") < at("cfg-apikey")
    assert at("wl-compose") < at("dev-wlgw") < at("wl-settings")
    for key in ("bm-devices", "bm-friends", "dev-wlgw"):                      # oletuksena suljettuina
        tag = html[html.rindex("<section", 0, at(key)):html.index(">", at(key))]
        assert 'data-fold-default="closed"' in tag, key
    js = "".join(p.read_text(encoding="utf-8") for p in sorted((STATIC / "js").glob("*.js")))
    assert '"laitteet"' not in html + js and "tab:laitteet" not in js


def test_missing_hamlib_is_reported_for_every_controlled_radio(monkeypatch):
    def rx(*radios):
        return NS(cfg={"radios": list(radios)}, _rigs=lambda: [{"id": r["id"], **r["rig"]} for r in radios])
    own, ext = {"kind": "start", "model": 1, "port": "COM5"}, {"kind": "rigctld", "addr": "x:1"}
    aprs, only = {"id": "a", "type": "kiss_tcp", "rig": own}, {"id": "b", "type": "rig", "rig": own}
    monkeypatch.setattr(rigctl, "find_rigctld", lambda: "")
    assert [(x["area"], x["go"], x["ok"]) for x in doctor._no_rigctld(rx(aprs, only), True)] == [("aprs", "radio:a", False)]
    assert [(x["area"], x["go"]) for x in doctor._no_rigctld(rx(only), False)] == [("dev", "radio:b")]
    assert [(x["area"], x["go"]) for x in doctor._no_rigctld(rx({**aprs, "rig": ext}), True)] == [("winlink", "wl-radiocfg")]
    assert doctor._no_rigctld(rx({**aprs, "rig": ext}), False) == [] and doctor._no_rigctld(None, False) == []
    monkeypatch.setattr(rigctl, "find_rigctld", lambda: "/usr/bin/rigctld")
    assert doctor._no_rigctld(rx(aprs), True) == []
