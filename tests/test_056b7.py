"""0.56.0b7: koneet kartalle viesteistä, maa-asemat, osiin jaetut pakatut tiedostot ja Airbusin huoltoviestit."""
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from bmmonitor import acars, vdl2link
from bmmonitor.adsb import DEFAULT_ADSB, normalize_adsb

ROOT = Path(__file__).parent.parent
STATIC = Path(acars.__file__).parent / "static"
JS = (STATIC / "js" / "23-tulkki.js").read_text("utf-8")
MUODOT = "\n".join((STATIC / "js" / f).read_text("utf-8") for f in ("26-viestimuodot.js", "29-yhtioviestit.js"))          # tulkin lisämuodot (0.58)
MAP = (STATIC / "js" / "24-viestikoneet.js").read_text("utf-8")
AIR, GS = {"addr": "461e2a", "type": "Aircraft", "status": "Airborne"}, {"addr": "10AB20", "type": "Ground station"}


def feed():
    return acars.AcarsFeed(SimpleNamespace(cfg={"acars": {"enabled": True, "text_only": True}}, dirty=False))


def xid(t, src, dst, **par):
    return {"t": {"sec": t}, "freq": 136975000, "avlc": {"src": src, "dst": dst, "xid": {"err": False, "vdl_params": [{"name": k, "value": v} for k, v in par.items()]}}}


def msg(t, text, num="M01", label="MA", **a):
    return json.dumps({"vdl2": {"t": {"sec": t}, "freq": 136975000, "avlc": {"src": AIR, "dst": GS,
                       "acars": {"reg": ".OH-XXX", "label": label, "flight": "AY0001", "msg_num": num, "msg_num_seq": "A", "reassembly": "skipped", "more": False, "msg_text": text, **a}}}}).encode()


def test_position_and_destination_from_link_establishment():
    f = feed()
    f.feed_bytes(json.dumps({"vdl2": xid(1000, AIR, GS, ac_location={"loc": {"lat": 60.799999, "lon": 23.9}, "alt": 21000}, dst_airport="EGLL")}).encode(), "x")
    f.feed_bytes(msg(1001, "MOI", label="10"), "x")
    a = f.links.aircraft(f.names, 1010)
    assert len(a) == 1 and {k: a[0][k] for k in ("hex", "lat", "lon", "alt", "pt", "dst", "gs", "reg", "flight", "gnd")} == {
        "hex": "461E2A", "lat": 60.8, "lon": 23.9, "alt": 21000, "pt": 1000.0, "dst": "EGLL", "gs": "10AB20", "reg": "OH-XXX", "flight": "AY0001", "gnd": False}
    assert f.news == 1 and f.count == 1 and f.snapshot()["news"] == 1          # pelkkä tekstiviesti ei tuo uutta paikkaa
    assert f.links.aircraft(f.names, 1000 + 4 * 3600) == []


def test_unknown_positions_are_ignored():
    links = vdl2link.Links()
    for loc in ({"lat": 0, "lon": 0}, {"lat": -204.8, "lon": 10}, {"lat": 60}, None, "x"):
        links.add(xid(1, AIR, GS, ac_location={"loc": loc, "alt": 1000}, dst_airport="???"))
    links.add({"avlc": None})
    links.add({"avlc": {"src": {"addr": "zz"}}})
    assert links.aircraft({}, 2) == [] and links.air["461E2A"]["gs"] == "10AB20"


def test_ground_stations():
    links = vdl2link.Links()
    assert links.add(xid(5, GS, {}, nearest_airport_id="EFHK", airport_coverage="EFHKEFTU", gs_location={"lat": 60.3, "lon": 24.9}))
    assert not links.add(xid(9, GS, {}))                                        # tavallinen kehys päivittää vain ajan
    g = links.ground(10)
    assert g == [{"id": "10AB20", "t": 9.0, "apt": "EFHK", "cover": ["EFHK", "EFTU"], "lat": 60.3, "lon": 24.9}]
    for i in range(vdl2link.MAX_GROUND + 5):
        links.add(xid(20, {**GS, "addr": f"{i:06X}"}, {}))
    assert len(links.gs) == vdl2link.MAX_GROUND


def test_atn_logon_gives_the_route():
    links = vdl2link.Links()
    cm = {"clnp": {"cotp": {"x225_spdu": {"context_mgmt": {"cm_aircraft_message": {"choice": "cmLogonRequest", "data": {"atn_context_mgmt_logon_request": {
        "flight_id": "FIN7KL", "departure_airport": "EFHK", "destination_airport": "EDDB"}}}}}}}}
    assert links.add({"t": {"sec": 1}, "avlc": {"src": AIR, "dst": GS, "x25": cm}})
    a = links.aircraft({}, 2)[0]
    assert (a["flight"], a["dep"], a["dst"]) == ("FIN7KL", "EFHK", "EDDB") and "pt" not in a


def test_split_file_is_one_row_and_opens_when_complete():
    f = feed()
    f.feed_bytes(msg(1, "F007000020261231235900", "M11", miam={"file_transfer_request": {"file_id": 7, "file_size": 20}}), "x")
    assert f.messages() == []
    f.feed_bytes(msg(2, "S007001AAAA", "M12", miam={"file_segment": {"file_id": 7, "segment_id": 1}}), "x")
    f.feed_bytes(msg(3, "S007003CCCC", "M14", miam={"file_segment": {"file_id": 7, "segment_id": 3}}), "x")
    f.feed_bytes(msg(3, "S008001ZZZZ", "M15", miam={"file_segment": {"file_id": 8, "segment_id": 1}}), "x")
    rows = f.messages()
    assert [(m["text"], m["part"]) for m in rows] == [("ZZZZ", True), ("AAAA … CCCC", True)]
    core = {"version": 1, "data": {"acars": {"label": "H1", "sublabel": "DF", "message": {"text": "A350,VALMIS"}}}}
    f.feed_bytes(msg(4, "S007002BBBB", "M13", miam={"file_segment": {"file_id": 7, "segment_id": 2, "miam_core": core}}), "x")
    rows = f.messages()
    assert [(m["text"], m["part"], m.get("inner")) for m in rows] == [("A350,VALMIS", False, {"l": "H1", "s": "DF"}), ("ZZZZ", True, None)] and rows[0]["k"].startswith("F7@")


def test_setting():
    assert DEFAULT_ADSB["msg_pos"] is True and normalize_adsb({"msg_pos": False}, {})["msg_pos"] is False
    html = (STATIC / "index.html").read_text("utf-8")
    assert 'id="adsbMsg"' in html and 'id="acGround"' in html


@pytest.mark.skipif(not (ROOT / "tools" / "build_sdr.sh").exists(), reason="työkalut puuttuvat")
def test_decoder_is_built_with_zlib():
    s = (ROOT / "tools" / "build_sdr.sh").read_text("utf-8")
    assert "-DZLIB=ON" in s and "-lbmmz" in s and "LICENSE-zlib.txt" in s and "define WITH_ZLIB" in s


def node(expr: str):
    """Tulkin ja kartan puhtaat funktiot Nodessa ilman selainta."""
    cut = MUODOT + JS[JS.index("const TK_ATA"):JS.index("function tkLoad")] + MAP[MAP.index("const MSG_POS_S"):]
    stub = ("const T=(s,p)=>Object.entries(p||{}).reduce((x,[k,v])=>x.replace('{'+k+'}',v),s),tkClock=v=>'t'+v,tkPlace=c=>c,tkCity=c=>c,now=()=>10000,trailMin=()=>TR,D=(k,d)=>k.toFixed(d)+' km',aisAge=t=>'('+t+')';"
            "let TR=0,ACARS=[],ACAIR=[],ACGS=[],C={},tkState=2;const S={acars:{enabled:true}},adsbCfg=()=>C,covHome=()=>[60,25],tkRaw=m=>m.r?{raw:m.r}:null;"
            "const kmFrom=(h,a,b)=>Math.hypot((a-h[0])*111,(b-h[1])*55.5);")
    r = subprocess.run(["node", "-"], input=stub + cut + f"console.log(JSON.stringify({expr}))", capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
XML = ('<RTR><HEAD><IDCMS pn="X" vers="4.0"/><DA>2026/12/31 10:52:13</DA><ACD MSN="0001" tail="OH-XXX" type="A350-900"/><TID>C1</TID></HEAD><HEADRTR><FROM>EFHK</FROM><TO>ZBAA</TO><FNBR>AY1 </FNBR></HEADRTR>'
       '<ITD><CB>A</CB><NFDE><MC>4640E004</MC><MD>INFO SYSTEM-Message service &amp; test</MD></NFDE><MM hdi="y"><MC>2328F65D</MC><MD>UNIT-1(1FP1)</MD><DA>2026/12/31 10:42:09</DA><ATA>2328</ATA><PRIO>low</PRIO><SYS name="SATCOM1" side="1"/></MM></ITD>')


@needs_node
def test_airbus_maintenance_message():
    x = node(f"tkCms({json.dumps(XML + '</RTR>')})")
    assert x["title"] == "Vikailmoitus" and x["sum"] == ["Viestintälaitteet", "INFO SYSTEM-Message service & test", "EFHK → ZBAA", "t38529"]
    rows = dict(x["rows"])
    assert rows["Koneen tyyppi"] == "A350-900" and rows["Järjestelmä"] == "Viestintälaitteet (ATA 23-28)" and rows["Laite"] == "SATCOM1" and rows["Tärkeys"] == "matala" and rows["Vian koodi"] == "2328F65D"
    two = node(f"tkCms({json.dumps(XML + XML[XML.index('<ITD>'):] + '</RTR>')})")
    assert two["sum"][-1] == "yhteensä 2 vikaa" and [r[1] for r in two["rows"] if not r[0]] == ["Vika 1", "Vika 2"]
    assert node(f"tkCms({json.dumps(XML[:XML.index('<ITD>')])}).title") == "Huoltojärjestelmän viesti"
    assert node(f"tkCms({json.dumps(XML[:-60])}).title") == "Vikailmoitus"                                   # loppu puuttuu: alku luetaan silti
    assert node("[tkCms('MOI'),tkCms('<A>x</A>'),tkCms('')]") == [None, None, None]


@needs_node
def test_aircraft_from_messages():
    m = lambda t, lat, lon, **k: {"t": t, "hex": "461F9A", "reg": "OH-LZE", "flight": "AY1", "text": "x", "kind": "VDL2", "r": {"position": {"latitude": lat, "longitude": lon}, "altitude": 15000}, **k}      # noqa: E731
    run = lambda ms, known=(), air=(), cfg=None, trail=0: node(f"(TR={trail},C={json.dumps(cfg or {})},ACARS={json.dumps(ms)},ACAIR={json.dumps(list(air))},msgPlanes({json.dumps(list(known))}))")      # noqa: E731
    a = run([m(9900, 60.5, 25), m(9300, 61, 25)])
    assert len(a) == 1 and (a[0]["lat"], a[0]["ts"], a[0]["track"], a[0]["alt_m"], a[0]["fl"], a[0]["kind"], a[0]["hex"]) == (60.5, 9900, 180, 4572, 150, "jet", "461f9a")
    assert len(run([m(9900, 60.5, 25), m(9300, 61, 25)], trail=60)[0]["trail"]) == 1
    assert run([m(8000, 60.5, 25)]) == [] and run([m(9900, 10, 25)]) == [] and len(run([m(9900, 10, 25, kind="HFDL")])) == 1          # vanha, liian kaukana, HF kantaa
    assert run([m(9900, 60.5, 25)], known=[{"hex": "461f9a"}]) == [] and run([m(9900, 60.5, 25)], cfg={"msg_pos": False}) == []
    assert run([m(9900, 60.5, 25, up=True)]) == [] and run([m(9900, 60.5, 25, part=True)]) == [] and run([m(9900, 0, 0)]) == []
    assert run([m(9900, 60.5, 25)], cfg={"alt": "lt3000"}) == [] and len(run([m(9900, 60.5, 25)], cfg={"alt": "lt3000", "hide_ground": True}, air=[])) == 0
    rough = {"hex": "461F9A", "reg": "", "flight": "", "lat": 60.4, "lon": 25.1, "alt": 12000, "pt": 9950, "t": 9950, "gnd": False}
    assert run([m(9900, 60.5, 25)], air=[rough])[0]["rough"] is False and run([m(9000, 60.5, 25)], air=[rough])[0]["rough"] is True      # tarkka paikka voittaa, ellei se ole paljon vanhempi
    assert run([], air=[{**rough, "gnd": True}]) == [] and run([], air=[{**rough, "gnd": True}], cfg={"hide_ground": False})[0]["ground"] is True


@needs_node
def test_ground_station_line():
    g = '[{id:"A",apt:"EFHK",lat:60.3,lon:25,t:9990},{id:"B",apt:"EFHK",t:9000},{id:"C",t:9990}]'
    assert node(f"(ACGS={g},msgGround())") == "Kuullut maa-asemat: EFHK 33 km(9990) · 1 ilman nimeä" and node("msgGround()") == ""


def test_positions_stay_in_the_app():
    assert "fetch" not in MAP and "http" not in MAP and "sendBeacon" not in MAP
