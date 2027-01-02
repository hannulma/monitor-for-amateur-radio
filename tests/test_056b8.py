"""0.56.0b8: ADS-C (versio 2), yhteysliikenteen rivit, vajaat viestit ja //-alkuiset sijaintiviestit."""
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from bmmonitor import acars, vdl2link

STATIC = Path(acars.__file__).parent / "static"
JS = (STATIC / "js" / "23-tulkki.js").read_text("utf-8")
MUODOT = "\n".join((STATIC / "js" / f).read_text("utf-8") for f in ("26-viestimuodot.js", "29-yhtioviestit.js"))          # tulkin lisämuodot (0.58)
MAP = (STATIC / "js" / "24-viestikoneet.js").read_text("utf-8")
SAMPLES = [json.loads(x) for x in (Path(__file__).parent / "data" / "adsc_v2.jsonl").read_text("utf-8").splitlines()]      # dumpvdl2 2.7.0:n tulostuskoodilla
AIR, GS = {"addr": "461E2C", "type": "Aircraft", "status": "Airborne"}, {"addr": "10AB20", "type": "Ground station"}
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")


def feed(*frames):
    f = acars.AcarsFeed(SimpleNamespace(cfg={"acars": {"enabled": True, "text_only": True}}, dirty=False))
    for x in frames:
        f.feed_bytes(x, "x")
    return f


def fr(t, src=AIR, dst=GS, **k):
    return json.dumps({"vdl2": {"t": {"sec": t}, "freq": 136975000, "avlc": {"src": src, "dst": dst, **k}}}).encode()


def x25(o):
    return {"clnp": {"cotp": {"x225_spdu": o}}}


def msg(t, text, num="M01", seq="A", label="H1", st="skipped", more=False):
    return fr(t, acars={"reg": ".OH-XXX", "label": label, "flight": "AY0001", "msg_num": num, "msg_num_seq": seq, "reassembly": st, "more": more, "msg_text": text})


def test_adsc_report():
    f = feed(msg(999, "MOI"), fr(1000, x25=x25(SAMPLES[0])))
    m = f.messages(True)[0]
    assert (m["label"], m["reg"], m["hex"], m["up"], m["gs"]) == ("ADS-C", "OH-XXX", "461E2C", False, "10AB20")
    assert m["text"] == "ADS-C 19:55:10Z, 60.2096N 23.6861E, 35000 ft, 225° 452 kt, TEVRU EDDB"
    assert m["adsc"] == {"lat": 60.20958, "lon": 23.68611, "alt": 35000.0, "at": "19:55:10", "trk": 225.0, "gs": 452.0, "vr": -640.0, "wdir": 270.0, "wspd": 62.0, "wunit": "kts",
                         "temp": -56.5, "c": 1, "route": [["TEVRU", "20:01:00"], ["EDDB", "21:24:00"]]}
    west = vdl2link.adsc(x25(SAMPLES[1]))
    assert west["lon"] < 0 and "alt" not in west and west["event"] == "way-point-change" and vdl2link.adsc_text(west).startswith("ADS-C 19:55:10Z, 60.2096N 23.6861W, 225°")
    assert vdl2link.adsc(x25(SAMPLES[2]))["alt"] == 35000 and vdl2link.adsc(x25(SAMPLES[3])) == {"request": "periodic", "every": "5 min"} and vdl2link.adsc(x25(SAMPLES[5])) is None


def test_broken_reports_do_not_stop_the_feed():
    bad = json.loads(json.dumps(SAMPLES[0]))
    bad["adsc_v2"]["adsc_report"]["data"]["periodic_report"]["report_data"]["position"] = {"lat": {"deg": "x"}}
    f = feed(fr(1, x25=x25(bad)), fr(2, x25=x25({"adsc_v2": {}})), fr(3, x25=x25({"adsc_v2": {"adsc_report": None}})), fr(4, xid={"type": None, "vdl_params": None}), msg(5, "MOI"))
    assert [m["text"] for m in f.messages(True)] == ["MOI"]


def test_connection_rows_only_with_all_messages():
    P = lambda **k: [{"name": a, "value": b} for a, b in k.items()]      # noqa: E731
    f = feed(msg(1, "MOI"), fr(10, xid={"type": "XID_CMD_LE", "vdl_params": P(dst_airport="EGLL", ac_location={"loc": {"lat": 60.8, "lon": 23.9}, "alt": 21000})}),
             fr(12, xid={"type": "XID_CMD_LE", "vdl_params": P(dst_airport="EGLL")}), fr(13, GS, AIR, xid={"type": "XID_RSP_LE", "vdl_params": []}),
             fr(14, frame_type="S", cmd="Receive Ready"), fr(15, GS, AIR, x25=x25(SAMPLES[3])), fr(16, GS, AIR, x25=x25(SAMPLES[5])),
             *[fr(20 + i, GS, {"addr": "FFFFFF", "type": "All stations"}, xid={"type": "GSIF", "vdl_params": P(nearest_airport_id="EFHK", airport_coverage="EFHKEFTU")}) for i in range(3)])
    assert [m["text"] for m in f.messages(True)] == ["MOI"] and f.count == 1
    rows = f.messages(False)
    assert [(m["link"]["k"] if "link" in m else m["text"], m["up"]) for m in rows] == [("GSIF", True), ("LOGON_R", True), ("ADSC", True), ("LE_R", True), ("LE", False), ("MOI", False)]
    le, gsif = rows[4], rows[0]
    assert le["link"] == {"k": "LE", "gs": "10AB20", "dst": "EGLL", "lat": 60.8, "lon": 23.9, "alt": 21000, "n": 2} and (le["t"], le["reg"], le["freq"]) == (12, "OH-XXX", 136.975)
    assert gsif["link"]["n"] == 3 and gsif["link"]["cover"] == ["EFHK", "EFTU"] and gsif["t"] == 22 and rows[2]["link"]["every"] == "5 min"
    assert len(f.messages(None, {"461E2C"})) == 1                          # koneen kortti: vain viestit
    assert set(f.links.ground(30)[0]) == {"id", "t", "apt", "cover"}


def test_connection_rows_never_push_out_messages():
    f = feed(*[msg(i, f"VIESTI {i}", f"M{i % 100:02d}") for i in range(1, 301)])
    for i in range(400):
        f.feed_bytes(fr(1000 + i, {**AIR, "addr": f"{i:06X}"}, xid={"type": "XID_CMD_LE", "vdl_params": []}), "x")
    rows = f.messages(False)
    assert len(f.links.events) == vdl2link.MAX_ROWS and sum(1 for m in rows if m["text"]) == 300 and len(rows) == 300 + vdl2link.MAX_ROWS


def test_partial_row_tells_the_number_and_the_parts():
    f = feed(msg(1, "LOPPU", "D55", "D"), msg(35, "KESKI", "D56", "B", more=True), msg(36, "KESKI2", "D56", "C"))
    assert [(m["num"], m["blk"]) for m in f.messages()] == [("D56", ["B", "C"]), ("D55", ["D"])]
    f = feed(msg(1, "LOPPU", "D55", "D"), msg(35, "KESKI", "D55", "B", more=True))                    # sama numero yhdistyy, vaikka loppu kuultiin ensin
    assert [(m["text"], m["blk"]) for m in f.messages()] == [("…KESKI … LOPPU", ["B", "D"])]


def node(expr: str):
    """Tulkin puhtaat funktiot Nodessa; tkDec tuntee vain siivotun viestin."""
    cut = MUODOT + JS[JS.index("const tkCache"):JS.index("function tkLoad")] + JS[JS.index("const tkNum"):JS.index("const tkShort")] + MAP[MAP.index("const airInfo"):MAP.index("function msgPlanes")] + MAP[MAP.index("function msgBearing"):MAP.index("function msgPopup")]
    stub = ("let ACAIR=[],ACGS=[{id:'10AB20',apt:'EFHK'}],tkState=2;const ACARS_LABEL={Q0:'yhteyskoe'},T=(s,p)=>Object.entries(p||{}).reduce((x,[k,v])=>x.replace('{'+k+'}',v),s),dec=s=>s.replace('.',','),esc=s=>String(s),LOC=()=>'fi',"
            "tkClock=v=>'t'+v,tkPlace=c=>c,tkCity=c=>c==='EDDB'?'Berlin':c,covHome=()=>[60,25],D=(k,d)=>k.toFixed(d)+' km',DIRS8=()=>['P','KO','I','KA','E','LO','L','LU'],kmFrom=(h,a,b)=>Math.hypot((a-h[0])*111,(b-h[1])*55.5),"
            "tkDec={decode:m=>m.text==='194524,34973,2124,   7.2,N 59.891 E 25.630'?{decoded:true,formatted:{description:'Position Report',items:[]},raw:{position:{latitude:59.891,longitude:25.63},altitude:34973,eta_time:77040}}:{decoded:false,formatted:{description:'Not Decoded'}}};")
    r = subprocess.run(["node", "-"], input=stub + cut + f"console.log(JSON.stringify({expr}))", capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_position_message_with_slashes():
    m = '{label:"16",text:"//194524,34973,2124,   7.2,N 59.891 E 25.630,"}'
    x = node(f"[tulkkaa({m}).title,tulkkaa({m}).sum,tkPos({m})]")
    assert x[0] == "Sijaintiraportti" and x[1] == ["Arvioitu saapuminen t77040", "34 973 ft", "37 km I"] and x[2]["lat"] == 59.891
    assert node('[tkClean("//12,A,"),tkClean("A//12"),tkClean("//ABC")]') == ["12,A", "A//12", "//ABC"]


@needs_node
def test_engine_values_from_a_partial_report():
    x = node('tulkkaa({part:true,label:"H1",text:"…33004,73/N10800,0800,0900,5863,0898,05037/N20800,0801,0902,5714,0913,XXXXX/S1"})')
    assert x["title"] == "Moottoriraportti" and x["maybe"] and [r[1:] for r in x["eng"]] == [["80,0 %", "80,1 %"], ["90,0 %", "90,2 %"], ["586 °C", "571 °C"]]
    assert node('[tulkkaa({part:true,text:"/N101,00,00,00,01,00"}),tulkkaa({part:true,text:"/N19999,9999,9999,9999,"}),tulkkaa({part:true,text:"MOI"})]') == [None, None, None]
    assert node('[tkBlocks(["B","C","E"]),tkBlocks(["D"]),tkBlocks(["1","2","3","9","10"])]') == ["B–C, E", "D", "1–3, 9–10"]


@needs_node
def test_adsc_and_connection_rows_in_plain_language():
    m = feed(fr(1000, x25=x25(SAMPLES[0]))).messages(True)[0]
    x = node(f"[tulkkaa({json.dumps(m)}),tkPos({json.dumps(m)})]")
    rows = dict(x[0]["rows"])
    assert x[0]["title"] == "Sijaintiraportti lennonjohdolle" and x[0]["sum"][0] == "35 000 ft" and x[0]["sum"][-1] == "→ Berlin" and x[1] == {"lat": 60.20958, "lon": 23.68611, "alt": 35000, "track": 225, "at": 71710}
    assert rows["Tuuli"] == "270° 62 kt" and rows["Ulkolämpötila"] == "−56,5 °C" and rows["Lentoreitti"] == "TEVRU t72060 → EDDB t77040" and rows["Maa-asema"] == "EFHK"
    link = lambda **k: node(f"tulkkaa({json.dumps({'text': '', 'label': '', 'link': k})})")      # noqa: E731
    assert link(k="LE", gs="10AB20", dst="EDDB", lat=61, lon=25, alt=21000, n=2) == {"title": "Kone avaa yhteyden maa-asemaan", "sum": ["EFHK", "→ Berlin", "21 000 ft", "≈ 111 km P", "×2"], "rows": [], "eng": [], "more": []}
    assert link(k="ADSC", gs="10AB29", every="30 sec")["sum"] == ["Maa-asema 10AB29", "30 s välein"]
    assert "yhteyskoe, ei tekstiä" in node('tkCell({label:"Q0",text:""},"k")')
