"""0.51.1: kartta ei saa hidastua uudelleen. Merkkien piirto (markSync) ajetaan Nodella ilman selainta: lasketaan työ, ei aikaa.
Asemien sijaintihaut käyttävät hakemistoa, ja radiopaneeli
kestää hitaan radion eikä muuta sen tehoa."""
import asyncio
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from bmmonitor import rigctl
from bmmonitor.aprsrx import DEFAULT_APRSRX, AprsRx, normalize_aprsrx
from bmmonitor.i18n import set_lang
from bmmonitor.rigdesk import RigDesk
from bmmonitor.txroute import TxRoutes

JS = Path(__file__).resolve().parent.parent / "bmmonitor" / "static" / "js"
KARTAT = (JS / "10-kartat.js").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _finnish():
    set_lang("fi")
    yield
    set_lang("fi")


HARNESS = r"""
const work = {marker: 0, icon: 0, move: 0, label: 0, tip: 0, popup: 0, icons: 0};
class Tooltip { constructor(o) { this.options = o; } setContent(h) { this.h = h; return this; }
  static extend(p) { const C = class extends Tooltip {}; Object.assign(C.prototype, p); return C; } }
class Marker {
  constructor(at, o) { this.at = at; this.options = o; work.marker++; }
  bindTooltip(t) { this.t = t; work.tip++; return this; } unbindTooltip() { this.t = null; return this; }
  bindPopup(f) { this.p = {f, options: {autoPan: true}, update: () => { work.popup++; this.html = f(); }}; return this; }
  getPopup() { return this.p; } isPopupOpen() { return !!this.open; }
  setLatLng(a) { this.at = a; work.move++; } setIcon() { work.icon++; } setZIndexOffset() {} setTooltipContent(h) { this.t.h = h; work.label++; }
}
const L = {Tooltip, marker: (a, o) => new Marker(a, o), polyline: pts => ({pts}), point: a => a,
  divIcon: o => { work.icons++; return {options: o}; }, DomUtil: {setPosition() {}}};
let view = [60, 61, 24, 26], shown = true, size = {x: 800, y: 500};
const box = (a, b, c, d) => ({contains: p => p[0] >= a && p[0] <= b && p[1] >= c && p[1] <= d,
  pad: k => box(a - (b - a) * k, b + (b - a) * k, c - (d - c) * k, d + (d - c) * k)});
const map = {hasLayer: () => shown, getSize: () => size, getBounds: () => box(...view)};
const group = {m: new Set(), addLayer(x) { this.m.add(x); }, removeLayer(x) { this.m.delete(x); }};
//CODE//
const item = (i, more) => ({id: "S" + i, at: [59 + (i % 40) / 10, 20 + (i % 97) / 10], label: "S" + i, perm: true, cls: "covlbl",
  icon: () => L.divIcon({className: "a", iconSize: [12, 12], html: "x"}), popup: () => "kortti " + i, ...more});
const N = 1500, list = more => Array.from({length: N}, (_, i) => item(i, more && more[i]));
const take = () => { const w = {...work}; Object.keys(work).forEach(k => { work[k] = 0; }); return w; };
const out = {};
markSync(map, group, list()); out.first = take(); out.on = group.m.size;
markSync(map, group, list()); out.same = take();
const id = [...group._marks.on.keys()][0], n = +id.slice(1), mk = group._marks.on.get(id);
markSync(map, group, list({[n]: {label: "uusi"}})); out.label = take();
mk.open = true; view = [40, 41, 0, 1]; markDraw(map, group); out.far = take(); out.farOn = group.m.size; out.farOpen = group.m.has(mk);
markSync(map, group, list({[n]: {at: [59.5, 21]}})); out.moved = take(); out.html = mk.html; out.pan = mk.p.options.autoPan;
mk.open = false; view = [60, 61, 24, 26]; markDraw(map, group); out.back = group.m.size; take();
size = {x: 0, y: 0}; markSync(map, group, []); out.hidden = group.m.size; size = {x: 800, y: 500};
markDraw(map, group); out.empty = group.m.size;
markSync(map, group, list(), [markTrail("a", [[1, 2], [3, 4]], "red")]); const l1 = group._marks.lineOn.get("a");
markSync(map, group, list(), [markTrail("a", [[1, 2], [3, 4]], "red")]); out.lineKept = group._marks.lineOn.get("a") === l1;
shown = false; markDraw(map, group); out.off = group.m.size;
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    node = shutil.which("node")
    if not node:
        pytest.skip("node puuttuu")
    code = KARTAT[KARTAT.index("let MapLabel = null;"):KARTAT.index("const covMarkGroups")]
    code += "\n" + re.search(r"^const trailPoly = .*$", KARTAT, re.M).group(0)
    f = tmp_path_factory.mktemp("js") / "t.js"
    f.write_text(HARNESS.replace("//CODE//", code), encoding="utf-8")
    r = subprocess.run([node, str(f)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_only_visible_area_is_drawn(drawn):
    assert 0 < drawn["on"] < 500                       # 1500 asemasta vain näkyvä alue ympäristöineen
    assert drawn["first"]["marker"] == drawn["first"]["icons"] == drawn["on"]     # muista ei tehdä edes kuvaketta
    assert drawn["back"] == drawn["on"] - 1            # yksi asema siirtyi välillä alueen ulkopuolelle


def test_refresh_without_changes_does_nothing(drawn):
    assert {k: v for k, v in drawn["same"].items() if k != "icons" and v} == {}
    assert {k: v for k, v in drawn["label"].items() if k != "icons" and v} == {"label": 1}


def test_open_card_survives_and_updates(drawn):
    assert drawn["farOn"] == 1 and drawn["farOpen"]     # avoin kortti jää, vaikka merkki on alueen ulkopuolella
    assert drawn["moved"]["move"] == 1 and drawn["moved"]["popup"] == 1 and drawn["html"].startswith("kortti")
    assert drawn["pan"] is True                        # kortin päivitys ei siirrä karttaa eikä muuta asetusta


def test_hidden_map_and_layers(drawn):
    assert drawn["hidden"] == drawn["back"] > 0        # kartta piilossa: ei tyhjennetä, piirretään vasta näkyvissä
    assert drawn["empty"] == 0 and drawn["off"] == 0 and drawn["lineKept"]


def test_permanent_labels_do_not_measure():
    """Leafletin oma pysyvä nimilappu mittaa itsensä joka merkillä: satojen merkkien kartoilla käytetään mapLabel-lappua."""
    for name in ("06-autonakyma.js", "09-palvelut-ja-aktivoinnit.js", "10-kartat.js"):
        for line in (JS / name).read_text(encoding="utf-8").splitlines():
            if "bindTooltip(" in line and re.search(r"permanent: (true|cov|perm)", line):
                assert "mslbl" in line, f"{name}: {line.strip()[:120]}"          # mittatyökalu: muutama lappu


@pytest.fixture
def rx(tmp_path):
    cfg = normalize_aprsrx({"enabled": True, "auto_digis": True, "min_heard": 1}, DEFAULT_APRSRX)
    r = AprsRx(NS(cfg={"aprsrx": cfg, "services": {}, "messaging": {}}, touch=lambda: None, hub=None, watcher=NS(seq=0, alerts=[])), tmp_path / "rx.sqlite")
    now = time.time()
    for src, via, direct, lat, ago in (("OH2AAA", "OH2DIG", 0, 60.1, 50), ("OH2DIG", "", 1, 60.4, 20 * 86400), ("OH2DIG", "", 1, 60.5, 10 * 86400),
                                       ("OH2DIG", "", 1, None, 30), ("OH2WXA", "", 1, 60.3, 5 * 86400)):
        r.db.execute("INSERT INTO packets (ts, src, via, direct, path, lat, lon) VALUES (?,?,?,?,'',?,?)", (now - ago, src, via, direct, lat, lat and 25.0))
    r.db.execute("INSERT INTO extra VALUES ('wx', 'OH2WXA', 'rf', ?, NULL, NULL, NULL, '', '', 1, '{\"temp\": 1.5}', 1)", (now - 40,))
    r.db.commit()
    yield r
    r.db.close()


def test_latest_position_of_given_stations(rx):
    db = rx._reader()
    try:
        assert rx.positions(db, ["OH2DIG", "OH2XXX"]) == {"OH2DIG": (60.5, 25.0)}
        plan = " ".join(str(r) for r in db.execute("EXPLAIN QUERY PLAN SELECT lat, lon FROM packets WHERE src = ? AND lat IS NOT NULL AND ts > ? "
                                                   "ORDER BY ts DESC LIMIT 1", ("A", 0)))
        assert "packets_pos" in plan
    finally:
        db.close()
    digi = next(d for d in rx.summary("24h", (60.0, 25.0))["digis"] if d["call"] == "OH2DIG")
    assert digi["lat"] == 60.5 and digi["packets"] == 1                    # sijainti jakson ulkopuolelta
    wx = rx.extra("wx", "24h", None)["items"]
    assert [(w["name"], w["lat"]) for w in wx] == [("OH2WXA", 60.3)]       # säätieto ilman sijaintia


def test_period_queries_use_the_time_index(rx):
    """Aseman mukaan järjestetty hakemisto on jaksokyselyissä hitaampi: "+lat" pitää ne aikahakemistossa."""
    src = (Path(__file__).resolve().parent.parent / "bmmonitor" / "aprsrx.py").read_text(encoding="utf-8")
    body = src[src.index("    def tropo_meter"):]
    assert not re.search(r"AND lat IS NOT NULL", body)


# ---------- radiopaneeli: tehon lukeminen ei saa muuttaa radion tehoa, eikä hidas tai outo vastaus jumittaa paneelia ----------
KENWOOD = """dump_caps:
Model name:	TS-2000
Mfg name:	Kenwood
PTT type:	Rig capable
CTCSS: 67.0 88.5 Hz, 2 tones
Set functions: TONE TSQL
Get level: RFPOWER(0.05..1/0.01) SQL(0..1/0.01) STRENGTH(0..0/0)
Set level: RFPOWER(0.05..1/0.01) SQL(0..1/0.01)
Mode list: FM USB
Can set Frequency:	Y
Can set Mode:	Y
Can set Repeater Duplex:	N
Can set Split Freq:	Y
Can set Split VFO:	Y
Can set CTCSS:	Y
"""


class Rig:
    """rigctld, jonka vastauksia voi muuttaa: {komento: (rivit, koodi)}; None = ei vastaa ollenkaan."""

    def __init__(self, caps=KENWOOD, **over):
        self.caps, self.asked, self.over, self.delay = caps, [], over, 0.0

    async def start(self):
        self.srv = await asyncio.start_server(self._client, "127.0.0.1", 0)
        return f"127.0.0.1:{self.srv.sockets[0].getsockname()[1]}"

    async def _client(self, r, w):
        base = {"f": (["Frequency: 144800000"], 0), "m": (["Mode: FM"], 0), "t": (["PTT: 0"], 0), "l STRENGTH": (["-12"], 0), "l SQL": (["0.1"], 0),
                "l RFPOWER": (["0.5"], 0), "u TONE": (["0"], 0), "c": (["CTCSS Tone: 0"], 0), "s": (["Split: 0"], 0), "i": (["TX Frequency: 145500000"], 0),
                "\\dump_caps": (self.caps.splitlines()[1:], 0)}
        while ln := await r.readline():
            c = ln.decode().strip().lstrip("+")
            self.asked.append(c)
            await asyncio.sleep(self.delay)
            res = {**base, **self.over}.get(c, ([], 0))
            if res is not None:
                w.write(("\n".join([c + ":", *res[0], f"RPRT {res[1]}"]) + "\n").encode())
        w.close()


async def _desk(rig):
    addr = await rig.start()
    r = {"id": "a", "name": "A", "type": "dw_audio", "enabled": True, "tx": True, "band": "vhf", "rig": {"kind": "rigctld", "addr": addr}}
    rx = NS(cfg={"enabled": True, "radios": [r]}, mon=NS(touch=lambda: None, act=NS(home_cc=lambda: "FI")), links={}, rig_busy=set(),
            rig_state={"a": {"ok": True, "hz": 144_800_000, "mode": "FM", "at": time.time()}}, _rigs=lambda: [{"id": "a", **r["rig"]}], rig_addr=lambda rid: addr)
    rx.desk, rx.routes = RigDesk(rx), None
    rx.routes = TxRoutes(rx)
    await rx.desk.load_caps("a", addr, "x")
    return rx.desk


async def _poll(d):
    d.vals.setdefault("a", {}).update(t=0, slow=0)
    await d.live()
    await asyncio.gather(*d.reads.values())
    return d.all()[0]["rig"]


def test_power_is_not_read_where_hamlib_would_change_it():
    async def run():
        rig = Rig()
        d = await _desk(rig)
        await d.live()
        s = d.all()[0]["rig"]
        assert "l RFPOWER" not in rig.asked and "l SQL" in rig.asked and s["pwr"] is None and s["can"]["pwr"]     # säätää voi, lukea ei
        assert "i" not in rig.asked                                       # lähetystaajuutta kysytään vain splitillä
        assert (await d.set("a", "level", {"k": "pwr", "v": 0.4}))["rig"]["pwr"] == 0.4 and "L RFPOWER 0.400" in rig.asked
        rig.over["L RFPOWER 1.000"] = ([], -5)
        with pytest.raises(ValueError, match="Tarkista teho radiosta"):
            await d.set("a", "level", {"k": "pwr", "v": 1})
        s = d.all()[0]["rig"]
        assert s["pwr"] is None and not s["can"]["pwr"]                   # epäonnistunutta säätöä ei tarjota uudelleen
        for mfg, ok in (("Icom", True), ("Yaesu", True), ("Elecraft", False), ("QRPLabs", False), ("Hamlib", False)):
            assert rigctl.parse_caps(KENWOOD.replace("Mfg name:	Kenwood", "Mfg name:	" + mfg).splitlines()[1:])["pwr_read"] is ok
    asyncio.run(run())


def test_infinite_or_missing_values_stay_valid_json():
    async def run():
        rig = Rig(KENWOOD.replace("Kenwood", "Icom"), **{"l RFPOWER": (["inf"], 0), "l STRENGTH": (["nan"], 0), "l SQL": (["-inf"], 0)})
        d = await _desk(rig)
        await d.live()
        s = json.loads(json.dumps(d.all(), allow_nan=False))[0]["rig"]     # selain ei hyväksy arvoa Infinity
        assert s["pwr"] is None and s["s"] is None and s["sql"] is None and s["ok"]
    asyncio.run(run())


def test_slow_radio_does_not_hold_the_panel():
    async def run():
        rig = Rig()
        d = await _desk(rig)
        rig.delay = 0.3
        t = time.time()
        await d.live()
        assert time.time() - t < 1.5 and d.all()[0]["rig"]["hz"] == 144_800_000 and not d.reads["a"].done()
        task = d.reads["a"]
        await d.live()
        assert d.reads["a"] is task                                       # ei toista lukemista samaan aikaan
        await task
        assert d.all()[0]["rig"]["s"] == -12
    asyncio.run(run())


def test_unsupported_query_is_dropped_and_its_key_hidden():
    async def run():
        rig = Rig(**{"u TONE": ([], -9)})
        d = await _desk(rig)
        for _ in range(4):
            s = await _poll(d)
        assert rig.asked.count("u TONE") == 2 and rig.asked.count("s") == 4 and not s["can"]["tone"] and s["can"]["split"]
        d.bad["a"]["u TONE"][1] = 0                                       # myöhempi yritys: nyt radio osaa
        del rig.over["u TONE"]
        assert (await _poll(d))["can"]["tone"]
        rig.over["f"] = ([], -5)                                          # radio pois päältä: kyselyjä ei merkitä puuttuviksi
        rig.over["l SQL"] = ([], -5)
        for _ in range(3):
            s = await _poll(d)
        assert s["can"]["sql"]
    asyncio.run(run())


def test_car_view_period_is_one_hour(rx):
    now = time.time()
    for src, ago in (("OH2NEW", 1800), ("OH2OLD", 7200)):
        rx.db.execute("INSERT INTO packets (ts, src, via, direct, path, lat, lon) VALUES (?,?,'',1,'',60.2,25.0)", (now - ago, src))
    rx.db.commit()
    calls = lambda p: {s["call"] for s in rx.stations(p, "all", None, None)["stations"]}      # noqa: E731
    assert "OH2NEW" in calls("1h") and "OH2OLD" not in calls("1h") and "OH2OLD" in calls("24h")
