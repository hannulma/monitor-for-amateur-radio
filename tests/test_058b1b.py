"""0.58.0b1: lentoyhtiön nimi, viestit tiedostoon (väliaikainen), viestirivit APRS-kartalla ja autonäkymän vieritys."""
import asyncio
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from bmmonitor import acars
from bmmonitor.adsb import DEFAULT_ADSB, normalize_adsb
from bmmonitor.app import normalize_car
from test_056b8 import feed, msg

STATIC = Path(__file__).resolve().parents[1] / "bmmonitor" / "static"
HELP, VALV, TULKKI = ((STATIC / "js" / f).read_text("utf-8") for f in ("27-viestiapu.js", "02-valvonta.js", "23-tulkki.js"))
AIRLINES = json.loads((STATIC / "vendor" / "acars" / "airlines.json").read_text("utf-8"))
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
CREW = "M,30NOV26,RAM900X ,GMMN,EFHK,2105,VIRTANEN,10001,PF,AAA,DE LA CRUZ,10002,PM,DDA,,,ARA,,,DUA,KORHONEN,,MMA,NIEMI, 10004,NNA,, ,NNA,XPN:  NONE,,0231,0526."


def js(expr, tulkkaa="m => m.ok || null"):
    part = HELP[:HELP.index("function acBar()")] + HELP[HELP.index("function acMask("):HELP.index('$("acDumpBtn")')]
    pre = ("const T=s=>s,esc=s=>String(s),S={version:'9'},acKindOk=()=>true,TK_ROUTE=/^x/,tkOpened=m=>m.open||'';" + TULKKI[TULKKI.index("function tkReadable("):TULKKI.index("function tkCut(")]
           + VALV[VALV.index("const acSame"):VALV.index("function renderAcars")] + f"const tulkkaa={tulkkaa};" + part + f"tkAirl={json.dumps(AIRLINES)};")
    r = subprocess.run(["node", "-"], input=pre + f"(async()=>console.log(JSON.stringify(await ({expr}))))()", capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# ---------------------------------------------------------------- lentoyhtiö
def test_airline_list():
    i = AIRLINES["iata"]
    assert (i["AY"], i["BT"], i["CA"], i["MU"], i["LH"], i["AT"]) == ("Finnair", "airBaltic", "Air China", "China Eastern Airlines", "Lufthansa", "Royal Air Maroc")
    assert AIRLINES["icao"]["FIN"] == "Finnair" and AIRLINES["icao"]["GEC"] == "Lufthansa Cargo"
    assert "M7" not in i and all(re.fullmatch(r"[A-Z0-9]{2}", k) and v for k, v in i.items())          # kolmen yhtiön tunnus: ei arvata
    assert "CC0" in (STATIC / "vendor" / "acars" / "LICENSE.txt").read_text("utf-8")


@needs_node
def test_airline_from_flight():
    x = js('[["AY0123"],["BT4GL "],["FIN1AB"],["CCA789"],["U21234"],["3U8021"],["GS0000"],["M70123"],["ZZZ123"],["AYABC"],["AY"],[""],[null],["N123AB","N123AB"],["4XABC","4X-ABC"]].map(a=>tkAirline(...a))')
    assert x == ["Finnair", "airBaltic", "Finnair", "Air China", "easyJet", "Sichuan Airlines"] + [""] * 9
    assert js('tkFlightCell({flight:"AY0123"})').startswith('AY0123<div class="muted acal"') and js('tkFlightCell({flight:"XX0000"})') == "XX0000"


# ---------------------------------------------------------------- viestit tiedostoon
def test_log_keeps_messages_dropped_from_list():
    t = int(time.time()) - 7200
    f = feed(*(msg(t + i, f"TEXT {i}", num=f"M{i % 90 + 10}") for i in range(acars.KEEP + 30)), msg(t + 900, "", num="A01"))
    d = f.dump(3)
    assert len(f.messages(True)) == 300 and len(d) == acars.KEEP + 30 and d[0]["text"] == f"TEXT {acars.KEEP + 29}" and d[-1]["text"] == "TEXT 0"
    assert all(not {"bits", "end", "last"} & set(m) for m in d) and f.dump(1) == []
    f.old[0]["t"] = time.time() - 25 * 3600          # vuorokautta vanhemmat poistuvat, kun uusi viesti tulee
    n = len(f.old)
    f.feed_bytes(msg(int(time.time()), "NEW", num="Z01"), "x")
    assert len(f.old) == n and f.old[0]["text"] == "TEXT 1" and f.old.maxlen == acars.LOG_MAX


def test_dump_api(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer
    from bmmonitor.app import Monitor, make_app

    async def go():
        cfg = tmp_path / "config.json"
        cfg.write_text(json.dumps({"acars": {"enabled": True, "udp": "", "tcp": ""}}), "utf-8")
        mon = Monitor(cfg)
        mon.acars.feed_bytes(msg(int(time.time()) - 60, "HELLO"), "x")
        async with TestClient(TestServer(make_app(mon))) as c:
            j = await (await c.get("/api/acars/dump?hours=99")).json()
            assert j["hours"] == 24 and [m["text"] for m in j["msgs"]] == ["HELLO"]
            assert (await (await c.get("/api/acars/dump?hours=roskaa")).json())["hours"] == 3
            assert (await c.get("/api/acars/dump/file")).status == 404 and (await c.post("/api/acars/dump", json={"text": 5})).status == 400
            assert (await (await c.post("/api/acars/dump", json={"text": "ääkköset"})).json())["ok"]
            r = await c.get("/api/acars/dump/file")
            assert await r.text() == "ääkköset" and re.search(r'filename="acars-vdl2-\d{8}-\d{4}\.json"', r.headers["Content-Disposition"])
            assert (await c.get("/api/acars/dump/file")).status == 404          # haetaan kerran, ei jää muistiin
        mon.aprsrx.close()
        mon.qso.close()
    asyncio.run(go())


@needs_node
def test_names_are_masked():
    a, b, c, d = js(f"{json.dumps([CREW, 'POS N6012,E02454,12000,-41.2', 'PLEASE CALL CAPT: MATTI MEIKÄLÄINEN, GATE TWENTY THANKS +358 40 123 4567 OR a.b@example.com', '5035 1101 +0012345678'])}.map(acMask)")
    assert not re.search(r"VIRTANEN|CRUZ|KORHONEN|NIEMI|1000\d", a) and a.count(",") == CREW.count(",") and len(a) == len(CREW)
    assert "XXXXXXXX,99999,PF,AAA,XX XX XXXX,99999,PM,DDA,,,ARA,,,DUA,XXXXXXXX,,MMA,XXXXX, 99999,NNA" in a and a.startswith("M,30NOV26,RAM900X ,GMMN,EFHK,2105,")
    assert b == "POS N6012,E02454,12000,-41.2" and d == "5035 1101 +0012345678"
    assert "MATTI" not in c and "MEIK" not in c and "123 4567" not in c and "example" not in c and "GATE TWENTY" in c


@needs_node
def test_dump_file():
    full, title = {"title": "A", "sum": ["B", "C"], "rows": [], "eng": []}, {"title": "A", "sum": [], "rows": [], "eng": []}
    base = {"hex": "461F99", "reg": "OH-XXX", "flight": "AY0001", "kind": "VDL2", "label": "H1", "up": False, "msgno": "M01A"}
    rows = [{**base, "t": 2000, "text": "A1", "ok": full}, {**base, "t": 1900, "text": "B2"}, {**base, "t": 1000, "text": "B2"}, {**base, "t": 900, "text": "C3", "label": "80", "ok": title}, {**base, "t": 800, "text": "D", "part": 1, "ok": title},
            {**base, "t": 700, "text": "THE WEATHER LOOKS GOOD TODAY"}, {**base, "t": 600, "text": "E5", "ok": {**full, "maybe": True}}, {**base, "t": 500, "text": "Zk9x", "open": CREW, "ok": full}]
    d, o = js(f"Promise.all([acDump({json.dumps(rows)}, false, 3), acDump({json.dumps(rows)}, true, 3)])")
    j, only = json.loads(d["text"]), json.loads(o["text"])
    assert [(m["ok"], m.get("n")) for m in j["msgs"]] == [("yes", None), ("no", 2), ("title", None), ("part", None), ("text", None), ("probable", None), ("yes", None)]
    assert j["msgs"][1]["first"] == "1970-01-01T00:16:40Z" and j["msgs"][0]["sum"] == "B · C" and j["msgs"][0]["airline"] == "Finnair"
    assert (j["messages"], j["rows"], j["not_interpreted"], j["not_interpreted_labels"], j["hours"]) == (8, 7, 2, {"H1": 1, "80": 1}, 3)
    assert [m["ok"] for m in only["msgs"]] == ["no", "title", "part", "text"] and (o["n"], o["no"]) == (8, 2)
    assert "VIRTANEN" not in d["text"] and "Zk9x" not in d["text"]          # pakatun viestin nimet eivät jää pakattuun tekstiin
    assert "do not publish" in j["about"] and not re.search(r'"(lat|lon|home)"', d["text"])


# ---------------------------------------------------------------- viestirivit kartalla
@needs_node
def test_map_rows():
    m = lambda t, **k: {"t": t, "hex": "461F99", "label": "H1", "text": f"X{t}", **k}
    rows = [m(99, link={}), m(98, part=1), m(97, text=" "), m(96), m(95, text="X96"), m(94, text="", atc=1), m(93, ack=True), m(92), m(91)]
    assert js(f"[1,2,3].map(n=>acBarRows({json.dumps(rows)},n).map(x=>x.t))") == [[96], [96, 94], [96, 94, 92]]


def test_map_rows_setting():
    assert DEFAULT_ADSB["msg_rows"] == 0 and normalize_adsb({"msg_rows": 3}, {})["msg_rows"] == 3 and normalize_adsb({}, {"msg_rows": 2})["msg_rows"] == 2
    for bad in (4, -1, "2", True, None):
        with pytest.raises(ValueError):
            normalize_adsb({"msg_rows": bad}, {})
    css = (STATIC / "app.css").read_text("utf-8")
    assert "#covMap .leaflet-bottom { bottom: var(--acbar, 0px); }" in css          # lähdemerkintä näkyy kentän yläpuolella
    assert "covMap.getContainer().appendChild(el)" in HELP          # kartan sisällä: näkyy myös koko ruudulla


# ---------------------------------------------------------------- autonäkymä
def test_car_scroll_and_size():
    css, html = (STATIC / "app.css").read_text("utf-8"), (STATIC / "index.html").read_text("utf-8")
    assert re.search(r"\.cside \{[^}]*overflow-y: auto", css) and re.search(r"\.cbtns \{[^}]*position: sticky; bottom: 0", css) and ".cside > .cmsgs { flex: 1 0 auto; }" in css
    assert normalize_car({"size": "xs"}, {})["size"] == "xs" and normalize_car({}, {"size": "xs"})["size"] == "xs"
    assert '<option value="xs">Erittäin pieni</option>' in html and '["xs", "s", "m", "l"].includes(c.size)' in (STATIC / "js" / "07-winlink.js").read_text("utf-8")
