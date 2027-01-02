"""0.60.0b1: koko 2 metriä yhdellä tikulla – kaista, kaksi pakettikanavaa radioina, äänen kulku Direwolfille ja käyttöliittymä."""
import asyncio
import json
import shutil
import struct
import subprocess
from pathlib import Path

import pytest
from bmmonitor import hfrx, sdr
from test_054b1 import _finnish, mon, stick  # noqa: F401  (kiinnikkeet)
from test_054b3 import frame, run_frames

STATIC = Path(__file__).resolve().parents[1] / "bmmonitor" / "static"
SID = sdr.stick_id("Realtek", "RTL2838UHIDIR", "00000001")


def put(mon, **kw):      # noqa: F811
    mon.update_config({"sdr": {"sticks": [{**stick(), "use": "v2", **kw}]}})
    return mon.sdr


def at(mon, lat, lon):      # noqa: F811
    mon.cfg["services"]["location"] = {"lat": lat, "lon": lon}


# ---------------------------------------------------------------- kaista
@pytest.mark.parametrize("aprs", [144_800_000, 144_390_000, 144_575_000, 144_640_000, 144_660_000, 144_930_000, 145_175_000, 145_570_000])
def test_packets_always_fit_in_the_window(aprs):
    lo, hi = hfrx.v2_limits(aprs)
    assert lo == 144_000_000 and hi >= 146_500_000
    c = 0
    for hz in (*range(lo, hi + 1, 12_500), *range(hi, lo - 1, -50_000)):
        was, c = c, hfrx.v2_window(hz, aprs, c)
        for x in (hz, aprs, hfrx.SAT_HZ):                    # kuunneltava taajuus ja molemmat pakettikanavat ovat aina kaistassa
            assert abs(x - c) <= hfrx.V2_SPAN + 30_000, (aprs, hz, c, x)
        assert min(abs(aprs - c), abs(hfrx.SAT_HZ - c)) >= 15_000          # virittimen oma piikki kaistan keskellä ei osu paketteihin
        assert c == was or not was or abs(hz - was) > hfrx.V2_SPAN          # tikkua ei viritetä turhaan


def test_european_band_needs_no_retuning():
    c = hfrx.v2_window(145_500_000, 144_800_000)
    assert c == hfrx.V2_MID and all(hfrx.v2_window(hz, 144_800_000, c) == c for hz in range(144_000_000, 146_000_001, 12_500))


def test_aprs_frequency_by_country(mon):      # noqa: F811
    mon.update_config({"sdr": {"sticks": [{**stick(), "use": "aprs", "hz": 432_500_000}]}})          # edellisen käytön taajuus ei kelpaa 2 metrillä
    mon.update_config({"sdr": {"sticks": [{"id": SID, "use": "v2"}]}})
    h = mon.sdr
    f = lambda: [r["sdr"]["hz"] for r in h.radios()]      # noqa: E731
    at(mon, 60.2, 24.9)
    assert f() == [144_800_000, 145_825_000] and h.hf.snapshot()["hz"] == 145_500_000
    at(mon, 40.7, -74.0)
    assert f() == [144_390_000, 145_825_000] and h.hf.snapshot()["hz"] == 146_520_000          # kutsutaajuuskin mahtuu
    at(mon, -33.9, 151.2)
    assert f() == [145_175_000, 145_825_000]


# ---------------------------------------------------------------- asetukset
def test_listening_frequency_has_its_own_memory(mon):      # noqa: F811
    at(mon, 60.2, 24.9)
    mon.update_config({"sdr": {"sticks": [{**stick(), "use": "hf", "hf": {"hz": 7_100_000, "m": "LSB"}}]}})
    mon.update_config({"sdr": {"sticks": [{"id": SID, "use": "v2"}]}})
    rx = mon.sdr.hf
    assert (rx.snapshot()["hz"], rx.snapshot()["m"], rx.snapshot()["v2"]) == (145_500_000, "FM", True)

    async def go():
        await rx.tune(144_300_000, "USB")
        for bad in (7_100_000, 433_500_000, 147_500_000, 143_900_000):
            with pytest.raises(ValueError, match="144–146.96 MHz"):
                await rx.tune(bad)
        rx.save_at.cancel()
        rx._save()
    asyncio.run(go())
    s = json.loads(mon.cfg_path.read_text("utf-8"))["sdr"]["sticks"][0]
    assert s["v2"] == {"hz": 144_300_000, "m": "USB", "sq": 3} and s["hf"]["hz"] == 7_100_000
    mon.update_config({"sdr": {"sticks": [{"id": SID, "use": "hf"}]}})
    assert rx.snapshot()["hz"] == 7_100_000 and "v2" not in rx.snapshot()
    mon.update_config({"sdr": {"sticks": [{"id": SID, "use": "v2"}]}})
    assert rx.snapshot()["hz"] == 144_300_000


def test_rules(mon):      # noqa: F811
    h = put(mon)
    other = {**stick(1), "use": "hf"}
    with pytest.raises(ValueError):                           # kuuntelussa on yksi tikku kerrallaan
        mon.update_config({"sdr": {"sticks": [*h.sticks(), other]}})
    for hz in (432_500_000, 145_825_000, 50_000_000):
        with pytest.raises(ValueError):
            mon.update_config({"sdr": {"sticks": [{"id": SID, "hz": hz}]}})
    mon.update_config({"sdr": {"sticks": [{"id": SID, "hz": 144_812_500}]}})
    assert h.radios()[0]["sdr"]["hz"] == 144_812_500
    mon.update_config({"sdr": {"sticks": [{"id": SID, "use": "aprs", "hz": 432_500_000}]}})
    assert [r["band"] for r in h.radios()] == ["uhf"]
    mon.update_config({"sdr": {"sticks": [{"id": SID, "use": "v2"}]}})          # edellisen käytön 70 cm:n taajuus ei estä vaihtoa
    assert h.radios()[0]["sdr"]["hz"] == 144_800_000


def test_reception_turns_on_and_off_with_the_stick(mon):      # noqa: F811
    mon.cfg["aprsrx"].update(enabled=False, radios=[])
    put(mon)
    assert mon.cfg["aprsrx"]["enabled"]
    mon.update_config({"sdr": {"sticks": [{"id": SID, "use": "aprs"}]}})
    assert mon.cfg["aprsrx"]["enabled"]
    mon.update_config({"sdr": {"sticks": [{"id": SID, "use": "off"}]}})
    assert not mon.cfg["aprsrx"]["enabled"]


# ---------------------------------------------------------------- ohjelmat
def test_commands(mon):      # noqa: F811
    at(mon, 60.2, 24.9)
    h = put(mon, gain=29.7)
    s = h._listen("hf", h.stick(SID))
    tool, a = sdr.rx_cmd("hf", s, 0)
    assert tool == "rtl_sdr" and a[a.index("-s") + 1] == "2400000" and a[a.index("-f") + 1] == "145006250" and not {"-D", "-I"} & set(a)
    assert h.hf.dec_args(s) == ["--rate", "2400000", "--fmt", "u8", "--pkt", "-206250,6000", "--pkt", "818750,6000"]
    assert h.want(h.stick(SID), 0)[0] == "hf"
    sig = h._sig("hf", h.stick(SID))
    mon.update_config({"sdr": {"sticks": [{"id": SID, "use": "hf", "hf": {"hz": 145_500_000, "m": "FM"}}]}})
    assert h._sig("hf", h.stick(SID)) != sig                 # käytön vaihto käynnistää ohjelmat uudelleen
    air = {**s, "vendor": sdr.AIRSPY, "gain": None, "rate": "low"}
    assert sdr.rx_cmd("hf", air, "35AC")[1][4:6] == ["-o", "acars"]          # Airspyltä sama 2,4 MS/s kuin ACARSilla


def test_two_receive_only_radios(mon):      # noqa: F811
    from bmmonitor.radios import SdrLink
    at(mon, 60.2, 24.9)
    h = put(mon)
    a, b = h.radios()
    assert [a["id"], b["id"]] == [SID, SID + "s"] and [a["band"], b["band"]] == ["vhf", "sat"] and not a["tx"] and not b["tx"] and a["name"] != b["name"]
    mk = lambda r: SdrLink(r, lambda *x: None, lambda: None, hub=h, workdir=mon.cfg_path.parent)      # noqa: E731
    sig = mk(a).signature()
    assert sig != mk(b).signature()
    h.stick(SID).update(gain=10.0, v2={"hz": 145_700_000, "m": "FM", "sq": 5})
    assert mk(h.radios()[0]).signature() == sig              # vahvistus ja kuuntelutaajuus eivät katkaise Direwolfia
    h.busy.add(SID)
    assert h.radios() == []                                   # testin ajaksi tikku vapautuu


class Pipe:
    def __init__(self):
        self.got, self.size, self.shut, self.transport = b"", 0, False, self

    def get_write_buffer_size(self):
        return self.size

    def is_closing(self):
        return self.shut

    def write(self, x):
        self.got += x


def test_packet_audio_goes_to_the_right_decoder(mon):      # noqa: F811
    h = put(mon)
    a, b = sdr.BandFeed(h, SID, 0), sdr.BandFeed(h, SID, 1)
    h.feeds.update({(SID, 0): a, (SID, 1): b})
    a.w, b.w = Pipe(), Pipe()
    s = h.hf.placed(h.stick(SID))
    run_frames(h.hf, s, frame("P", b"\0\1\2") + frame("P", b"\1\3\4") + frame("P", b"\5xx") + frame("A", b"\1\2") + frame("P", b"\0\5\6") + frame("J", {"load": 12.5, "lost": 0.0}))
    assert (a.w.got, b.w.got, h.hf.load) == (b"\1\2\5\6", b"\3\4", {"load": 12.5, "lost": 0.0})
    b.w.size = 300_000                                        # jumissa oleva Direwolf ei kasvata muistia
    b.write(b"zz")
    b.w.size, b.w.shut = 0, True
    b.write(b"zz")
    assert b.w.got == b"\3\4"
    b.stop()
    a.stop()
    b.write(b"zz")
    assert h.feeds == {} and "12.5 % of one core" in h.report(SID, "", {"ok": True, "error": "", "tuner": "x", "lost": 0.0, "text": ""})


def test_feed_waits_for_the_stick(mon, monkeypatch):      # noqa: F811
    from types import SimpleNamespace
    h = put(mon)
    real = asyncio.sleep
    monkeypatch.setattr(sdr.asyncio, "sleep", lambda s: real(0))
    r = h.radios()[1]["sdr"]

    async def go():
        h.state[SID] = {"st": "bad", "error": "Tikku ei ole kiinni tietokoneessa"}
        with pytest.raises(RuntimeError, match="ei ole kiinni"):
            await h.feed(r)
        assert h.feeds == {}
        h.jobs[SID] = {"stick": SimpleNamespace(running=True)}
        f = await h.feed(r)
        assert f.n == 1 and f.running
        h.jobs.clear()
        assert not f.running
    asyncio.run(go())


def test_row_shows_both_channels(mon):      # noqa: F811
    from types import SimpleNamespace
    at(mon, 60.2, 24.9)
    h = put(mon)
    h.found = [{**{k: h.stick(SID)[k] for k in ("id", "vendor", "product", "serial", "n")}, "index": 0, "open": True}]
    link = lambda n, err="": SimpleNamespace(status={"connected": not err, "error": err, "count": n, "last": 100.0 + n}, stick=None)      # noqa: E731
    mon.aprsrx.links = {SID: link(12), SID + "s": link(0, "Direwolf ei käynnistynyt")}
    r = h.snapshot()["sticks"][0]
    assert r["ch"] == [[144_800_000, 12, 112.0, ""], [145_825_000, 0, 100.0, "Direwolf ei käynnistynyt"]] and r["count"] == 12 and r["last"] == 112.0
    mon.aprsrx.links = {}


def test_tuner_that_does_not_reach_two_metres(mon):      # noqa: F811
    h = put(mon)
    assert "v2" in h._limits("FCI 2580", h.stick(SID))["far"] and "v2" not in (h._limits("Fitipower FC0013", h.stick(SID)).get("far") or [])


# ---------------------------------------------------------------- käyttöliittymä
@pytest.mark.skipif(not shutil.which("node"), reason="node puuttuu")
def test_waterfall_shows_the_whole_band():
    src = (STATIC / "js" / "25-vesiputous.js").read_text("utf-8")
    need = "\n".join(x for x in src.splitlines() if x.startswith(("const WF_ZOOM", "const WF_2M", "const WF_DEF", "const WF_PASS", "const wfV2", "const wfKey", "const wfKind")))
    f = src[src.index("function wfZoom()"):src.index("const wfWant")] + src[src.index("function wfView()"):src.index("function wfRow(")]
    js = """
const WF = {z: null, mid: 0}, store = {}; let H = {v2: true, c: 145006250, span: 1080000, hz: 145500000, m: "FM"};
const localStorage = {getItem: k => store[k] || null, setItem: (k, v) => { store[k] = v; }}, hrSt = () => H, hrCur = () => H;
""" + need + "\n" + f + """
const out = [], v = () => { const x = wfView(); out.push([x.a, x.b, x.ty]); };
v(); WF.z = {v2FM: "1000"}; v(); H = {...H, hz: 144010000}; v(); H = {...H, hz: 145990000}; v();
H = {c: 145500000, span: 480000, hz: 145600000, m: "FM"}; WF.z = {v2FM: "2000"}; v();
console.log(JSON.stringify([out, wfZooms().length]));
"""
    r = subprocess.run(["node", "-"], input=js, capture_output=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    (a, b, c, d, e), n = json.loads(r.stdout)
    assert a[0] < 144_000_000 and a[1] > 146_000_000                     # oletus: koko alue
    assert b == [145_000_000, 146_000_000, "W"]
    lo, hi = 145_006_250 - 1_080_000, 145_006_250 + 1_080_000
    assert lo <= c[0] <= 144_010_000 - 7000 and c[1] - c[0] == 1e6 and hi >= d[1] >= 145_990_000 + 7000          # näkymä pysyy kaistan sisällä
    assert e == [145_000_000, 146_000_000, "W"] and n == 4              # tavallinen kuuntelu ennallaan


def test_interface_offers_the_use():
    html = (STATIC / "index.html").read_text("utf-8")
    assert 'data-sdrat="hf,v2"' in html
    hf = (STATIC / "js" / "20-hf.js").read_text("utf-8")
    assert "hrSt()" not in hf and "hrHf()" in hf             # 2 metriä kuunteleva tikku ei tarjoudu HF-listan radioksi


def test_helper_reads_what_the_program_sends():
    c = (Path(__file__).resolve().parents[1] / "tools" / "hfdec" / "hfdec.c").read_text("utf-8")
    assert '"--pkt"' in c and "#define PKT_RATE 24000" in c and sdr.FM_RATE == 24000 and "frame_out('P'" in c
    assert struct.calcsize("<cxHfd") == 16
