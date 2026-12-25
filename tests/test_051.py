"""0.51: radiopaneeli – ominaisuudet Hamlibilta, muistipaikat, bandit ja majakan suojaus."""
import asyncio
import json
import time
from types import SimpleNamespace as NS

import pytest

from bmmonitor import rigctl
from bmmonitor.i18n import set_lang
from bmmonitor.radios import normalize_radios, rts_shared
from bmmonitor.rigdesk import BANDS, RigDesk, band_of, default_mem, normalize_mem, region, same_channel
from bmmonitor.txroute import TxRoutes

CAPS = """dump_caps:
Caps dump for model: 1
Model name:	Dummy
Mfg name:	Hamlib
PTT type:	Rig capable
CTCSS: 67.0 88.5 118.8 Hz, 3 tones
Get functions: TONE TSQL
Set functions: NB TONE TSQL
Get level: AF(0..0/0) RFPOWER(0.05..1/0.01) SQL(0..1/0.01) STRENGTH(0..0/0)
Set level: AF(0..0/0) RFPOWER(0.05..1/0.01) SQL(0..1/0.01)
Mode list: CW USB LSB FM PKTUSB
TX ranges #1 for TBD:
	144000000 Hz - 148000000 Hz
RX ranges #1 for TBD:
	100000 Hz - 60000000 Hz
		Mode list: CW USB
	144000000 Hz - 148000000 Hz
TX ranges #1 status for TBD:	OK (0)
Can set Frequency:	Y
Can set Mode:	Y
Can set Repeater Duplex:	Y
Can set Repeater Offset:	N
Can set Split Freq:	E
Can set Split VFO:	Y
Can set CTCSS:	Y"""


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


class FakeRig:
    """Pieni rigctld: laajennettu protokolla (+komento) ja perusmuotoiset f, m, F ja M."""

    def __init__(self, caps=CAPS, plain_only=False, fixed=False):
        self.v = {"f": "144800000", "m": "FM", "t": "0", "RFPOWER": "0.5", "SQL": "0.1", "STRENGTH": "-12", "TONE": "0", "c": "0", "r": "None",
                  "s": "0", "i": "0"}
        self.log, self.caps, self.plain_only, self.fixed = [], caps, plain_only, fixed

    async def start(self):
        self.srv = await asyncio.start_server(self._client, "127.0.0.1", 0)
        return f"127.0.0.1:{self.srv.sockets[0].getsockname()[1]}"

    def _run(self, c):
        a = c.split()
        k = a[0]
        if k == "\\dump_caps":
            return self.caps.splitlines()[1:], 0
        if k in ("F", "M", "L", "U", "C", "R", "S", "I", "X"):
            self.log.append(c)
            if k == "F" and self.fixed:
                return [], -11
            if k == "F":
                self.v["f"] = a[1]
            elif k == "M":
                self.v["m"] = a[1]
            elif k in ("L", "U"):
                self.v[a[1]] = a[2]
            elif k in ("C", "R", "S", "I"):
                self.v[k.lower()] = a[1]
            return [], 0
        lab = {"f": "Frequency", "m": "Mode", "t": "PTT", "c": "CTCSS Tone", "r": "Rptr Shift", "s": "Split", "i": "TX Frequency"}
        return ([f"{lab[k]}: {self.v[k]}"] if k in lab else [self.v[a[1]]]), 0

    async def _client(self, r, w):
        while ln := await r.readline():
            c = ln.decode().strip()
            if c.startswith("+"):
                if self.plain_only:
                    continue
                out, code = self._run(c[1:])
                w.write(("\n".join([c[1:] + ":", *out, f"RPRT {code}"]) + "\n").encode())
            elif c in ("f", "m"):
                w.write((self.v[c] + ("\n15000" if c == "m" else "") + "\n").encode())
            else:
                w.write(f"RPRT {self._run(c)[1]}\n".encode())
        w.close()


def _rx(radios, cc="FI", **cfg):
    rx = NS(cfg={"enabled": True, "radios": radios, **cfg}, mon=NS(touch=lambda: None, act=NS(home_cc=lambda: cc)), links={}, rig_state={}, rig_busy=set())
    rx.desk = RigDesk(rx)
    rx.routes = TxRoutes(rx)
    return rx


def _link(rid, tx=True, tx_at=0):
    return NS(id=rid, name=rid, can_tx=lambda: tx, status={"connected": True, "tx_at": tx_at, "count": 3, "last": 1})


def test_caps_from_hamlib():
    c = rigctl.parse_caps(CAPS.splitlines()[1:])
    assert c["model"] == "Hamlib Dummy" and c["known"] and c["freq"] and c["mode"] and c["ptt"]
    assert c["modes"] == ["CW", "USB", "LSB", "FM", "PKTUSB"] and c["tones"] == [670, 885, 1188] and c["tone"]
    assert c["set"] == ["RFPOWER", "SQL"] and "STRENGTH" in c["get"] and c["steps"]["RFPOWER"] == 0.05
    assert c["shift"] and not c["offs"] and c["split"]                      # E = Hamlib tekee sen VFO:ta vaihtamalla
    assert c["ranges"] == [[100000, 60000000], [144000000, 148000000]]
    assert not rigctl.parse_caps([])["known"]


def test_default_channels_follow_country():
    def aprs(use, cc):
        return [e["hz"] for e in default_mem(use, cc) if e["aprs"]]
    assert aprs("vhf", "FI") == [144_800_000] and aprs("vhf", "US") == [144_390_000] and aprs("vhf", "JP") == [144_660_000]
    assert aprs("vhf", "IN") == [] and aprs("uhf", "US") == [] and aprs("uhf", "DE") == [432_500_000]
    assert aprs("hf", "FI") == [7_047_600, 10_147_600, 14_103_000] and aprs("hf", "AU") == [10_147_600, 14_096_600] and aprs("hf", "US") == [10_147_600]
    assert aprs("sat", "") == [145_825_000] and region("") == 0
    assert band_of(10_147_600) == "30m" and band_of(144_800_000) == "2m" and band_of(200e6) == "" and len({b[0] for b in BANDS}) == len(BANDS)


def test_same_hf_channel_on_both_sidebands():
    e = default_mem("hf", "US")[0]
    assert same_channel(10_147_600, "USB", e) and same_channel(10_147_600, "PKTUSB", e) and same_channel(10_151_000, "LSB", e)
    assert not same_channel(10_147_600, "LSB", e) and not same_channel(10_136_000, "USB", e)
    v = default_mem("vhf", "FI")[0]
    assert same_channel(144_800_000, "FM", v) and not same_channel(144_812_500, "FM", v)


def test_memory_is_checked():
    m = normalize_mem([{"n": " Kerho\x07 ", "hz": 145_650_000, "m": "fm", "sh": "-", "of": 600000, "tone": 1188, "aprs": 0}, {"hz": 14_074_000, "m": "USB"}])
    assert m[0] == {"n": "Kerho", "hz": 145_650_000, "m": "FM", "aprs": False, "tone": 1188, "sh": "-", "of": 600000} and m[1]["n"] == "14.0740"
    for bad in ([{"hz": 5}], [{"hz": 14e6, "m": "U SB"}], [{"hz": 14e6, "sh": "x"}], [{"hz": 14e6, "tone": 5}], "x", [{"hz": 14e6}] * 101, [None]):
        with pytest.raises(ValueError):
            normalize_mem(bad)


def test_beacon_waits_off_the_aprs_channel():
    a, b = {"id": "a", "type": "kiss_tcp", "band": "vhf", "tx": True, "enabled": True}, {"id": "b", "type": "kiss_tcp", "band": "vhf", "tx": True, "enabled": True}
    rx = _rx([a, b])
    rx.links = {"a": _link("a"), "b": _link("b")}
    R, now = rx.routes, time.time()
    assert R.link("vhf").id == "a" and rx.desk.aprs("a") is None                 # ei radion ohjausta: kuten ennen
    rx.rig_state["a"] = {"ok": True, "hz": 144_800_000, "mode": "FM", "at": now}
    assert rx.desk.aprs("a") is True and R.link("vhf").id == "a"
    rx.rig_state["a"]["hz"] = 145_500_000                                        # QSO: toinen radio ottaa majakan ja digin
    assert R.off_aprs("a") and R.link("vhf").id == "b" and [x.id for _, x in R.for_beacon()] == ["b"] and R.snapshot()["off"] == ["a"]
    rx.links.pop("b")
    assert R.for_beacon() == [] and R.for_digi("vhf") == [] and R.for_message() is None and R.for_gate() is None
    assert "ei ole APRS-taajuudella" in R.why_no_beacon()
    rx.rig_state["a"].update(ok=False, at=now - 60)                              # ohjaus katkesi: viimeisin taajuus ratkaisee vielä
    assert R.off_aprs("a")
    rx.rig_state["a"]["at"] = now - 3600
    assert not R.off_aprs("a")
    rx.rig_state["a"] = {"ok": True, "hz": 145_825_000, "mode": "FM", "at": now}  # satelliittitaajuus: omat säännöt (0.50)
    assert not R.off_aprs("a") and R.tuned_sat("a")
    rx.rig_state["a"]["hz"] = 145_500_000
    a["mem"] = normalize_mem([{"n": "Oma", "hz": 145_500_000, "m": "FM", "aprs": True}])
    assert rx.desk.aprs("a") is True                                             # käyttäjä lisäsi oman APRS-taajuuden
    a["mem"] = []
    assert rx.desk.aprs("a") is None                                             # ei APRS-taajuuksia: ei suojausta
    a.pop("mem")
    rx.mon.act = NS(home_cc=lambda: "")
    assert rx.desk.aprs("a") is None                                             # sijaintia ei tiedetä: ei arvata


def _desk(rig, radio=None, **kw):
    async def make():
        addr = await rig.start()
        r = {"id": "a", "type": "rig", "band": "vhf", "enabled": True, "rig": {"kind": "rigctld", "addr": addr}, **(radio or {})}
        rx = _rx([r], **kw)
        rx.rig_addr = lambda rid: addr if rid == "a" else ""
        rx._rigs = lambda: [{"id": "a", **r["rig"]}]
        q = await rigctl.query(addr)
        rx.rig_state["a"] = {"ok": True, "hz": q["hz"], "mode": q["mode"], "at": time.time()}
        await rx.desk.load_caps("a", addr, "x")
        return rx, r
    return make()


def test_panel_controls():
    async def run():
        rig = FakeRig()
        rx, r = await _desk(rig)
        d = rx.desk
        await d.live()
        s = d.all()[0]["rig"]
        assert s["ok"] and s["hz"] == 144_800_000 and s["s"] == -12 and s["pwr"] == 0.5 and s["can"]["split"] and s["aprs"] is True
        assert s["bands"][0] == "160m" and s["bands"][-1] == "2m" and "70cm" not in s["bands"] and s["vm"] == "V"
        s = (await d.set("a", "mem", 2))["rig"]                                  # FM-kutsutaajuus
        assert s["hz"] == 145_500_000 and s["vm"] == "M" and s["mi"] == 2 and s["aprs"] is False and "U TONE 0" in rig.log and "R None" in rig.log
        s = (await d.set("a", "ab"))["rig"]                                      # toinen taajuus on aluksi APRS
        assert s["hz"] == 144_800_000 and s["act"] == "B" and s["other"][0] == 145_500_000 and s["vm"] == "V"
        s = (await d.set("a", "ab"))["rig"]
        assert s["hz"] == 145_500_000 and s["act"] == "A"
        s = (await d.set("a", "band", "20m"))["rig"]
        assert s["hz"] == 14_200_000 and s["mode"] == "USB"
        await d.set("a", "freq", 14_074_000)
        await d.set("a", "band", "2m")
        s = (await d.set("a", "band", "20m"))["rig"]
        assert s["hz"] == 14_074_000                                             # bandin viimeisin taajuus
        assert (await d.set("a", "mode", "PKTUSB"))["rig"]["mode"] == "PKTUSB"
        assert (await d.set("a", "level", {"k": "pwr", "v": 0}))["rig"]["pwr"] == 0.05        # radion pienin teho
        assert (await d.set("a", "tone", 1188))["rig"]["tone"] == 1188 and (await d.set("a", "tone", 0))["rig"]["tone"] == 0
        assert (await d.set("a", "shift", "-"))["rig"]["sh"] == "-"
        s = (await d.set("a", "split", True))["rig"]
        assert s["split"] and s["tx_hz"] == s["other"][0]
        assert not (await d.set("a", "split", False))["rig"]["split"]
        await d.set("a", "freq", 145_600_000)
        await d.set("a", "mode", "FM")
        await d.set("a", "shift", "-")
        await d.set("a", "split", True)
        rig.log.clear()
        s = (await d.set("a", "freq", 144_800_000))["rig"]                       # APRS-taajuudelle ilman toistinväliä ja splitiä
        assert s["aprs"] and s["sh"] == "" and not s["split"] and rig.log[0] == "S 0 VFOA"
        for op, v in (("shift", "+"), ("split", True)):
            with pytest.raises(ValueError, match="APRS-taajuudella"):
                await d.set("a", op, v)
        for op, v in (("mode", "AM"), ("band", "70cm"), ("freq", 433_500_000), ("mem", 99), ("tone", 1000), ("shift", "x"), ("level", {"k": "af", "v": 1}), ("ptt", 1)):
            with pytest.raises(ValueError):
                await d.set("a", op, v)
        assert not any(x.startswith("T") for x in rig.log)                       # paneeli ei koskaan avaa lähetintä
        rig.v["t"] = "1"                                                         # toinen ohjelma lähettää
        with pytest.raises(ValueError, match="lähettää"):
            await d.set("a", "freq", 14_100_000)
        rig.v["t"] = "0"
        rx.links["a"] = _link("a", tx_at=time.time())
        with pytest.raises(ValueError, match="lähettää"):
            await d.set("a", "band", "2m")
    asyncio.run(run())


def test_hand_tuned_radio_leaves_memory():
    async def run():
        rig = FakeRig()
        rx, r = await _desk(rig)
        d = rx.desk
        await d.set("a", "mem", 0)
        rig.v["f"] = "145600000"
        d.vals["a"]["t"] = 0
        await d.live("a")
        assert d.all()[0]["rig"]["vm"] == "V" and d.last["a"]["bands"]["2m"][0] == 145_600_000
        s = d.set_mem("a", [*d.mem(r), {"n": "Oma", "hz": 145_600_000, "m": "FM"}])["rig"]
        assert s["mem_own"] and s["mem"][-1]["n"] == "Oma" and r["mem"][0]["aprs"]
        out = normalize_radios([{**r, "mem": [], "name": "Uusi"}], [r])          # asetuslomake ei hävitä muistipaikkoja
        assert out[0]["mem"] == r["mem"] and out[0]["tx"] is False
        assert not d.set_mem("a", None)["rig"]["mem_own"] and "mem" not in r
    asyncio.run(run())


def test_hf_aprs_uses_data_mode_when_radio_has_it():
    async def run():
        rig = FakeRig()
        rx, _ = await _desk(rig, {"band": "hf"})
        s = (await rx.desk.set("a", "mem", 1))["rig"]
        assert s["hz"] == 10_147_600 and s["mode"] == "PKTUSB" and s["aprs"] is True
        assert (await rx.desk.set("a", "mem", 2))["rig"]["mode"] == "LSB"        # ei PKTLSB:tä: tavallinen LSB
    asyncio.run(run())


def test_other_rigctld_servers_and_fixed_frequency():
    async def run():
        rig = FakeRig(plain_only=True)
        rx, _ = await _desk(rig)
        s = (await rx.desk.set("a", "freq", 145_000_000))["rig"]
        assert s["hz"] == 145_000_000 and not s["can"]["pwr"] and not s["can"]["tone"] and s["can"]["freq"] and not s["no_set"]
        rig = FakeRig(fixed=True)
        rx, _ = await _desk(rig)
        with pytest.raises(ValueError, match="ei salli"):
            await rx.desk.set("a", "freq", 145_000_000)
        assert rx.desk.all()[0]["rig"]["no_set"]
    import bmmonitor.rigdesk as rd
    old = rd.rigctl.ext

    async def quick(addr, cmds, timeout=3.0):
        return await old(addr, cmds, 0.3)
    rd.rigctl.ext = quick
    try:
        asyncio.run(run())
    finally:
        rd.rigctl.ext = old


def test_digirig_shares_cat_port_with_rts(tmp_path, monkeypatch):
    r = normalize_radios([{"id": "d", "type": "dw_audio", "tx": True, "dw": {"adev_in": "plughw:1,0", "adev_out": "plughw:1,0", "ptt": "rts", "ptt_dev": "/dev/ttyUSB0"},
                           "rig": {"kind": "start", "model": 1022, "port": "/dev/ttyUSB0", "speed": 4800}}])[0]
    assert rts_shared(r) and "rts" not in r["rig"]
    r2 = normalize_radios([{**r, "dw": {**r["dw"], "ptt_dev": "/dev/ttyUSB1"}}])[0]
    assert not rts_shared(r2)
    assert rigctl.rig_spec({**r["rig"], "rts": True})["rts"] is True
    seen = []
    monkeypatch.setattr(rigctl, "find_rigctld", lambda: "rigctld")
    monkeypatch.setattr(rigctl.subprocess, "Popen", lambda cmd, **kw: seen.append(cmd) or NS(pid=1, poll=lambda: None, terminate=lambda: None, wait=lambda t: 0))
    p = rigctl.RigProcesses(tmp_path)
    p.ensure([{"id": "d", **r["rig"], "rts": True}])
    assert seen[0][-4:] == ["-P", "RTS", "-p", "/dev/ttyUSB0"]
    p.ensure([{"id": "x", **r["rig"]}])
    assert "-P" not in seen[1]


def test_state_is_saved(tmp_path):
    rx = _rx([{"id": "a", "type": "rig", "enabled": True, "rig": {"kind": "rigctld", "addr": "localhost:1"}}])
    d = RigDesk(rx, tmp_path / "rigdesk.json")
    rx.rig_state["a"] = {"ok": True, "hz": 14_074_000, "mode": "USB", "at": time.time()}
    d.last["poistettu"] = {"bands": {}}
    d.note("a")
    d.save()
    assert json.loads((tmp_path / "rigdesk.json").read_text(encoding="utf-8")) == {"a": {"bands": {"20m": [14_074_000, "USB"]}}}
    assert RigDesk(rx, tmp_path / "rigdesk.json").last["a"]["bands"]["20m"][0] == 14_074_000
    (tmp_path / "rigdesk.json").write_text("{rikki", encoding="utf-8")
    assert RigDesk(rx, tmp_path / "rigdesk.json").last == {}
