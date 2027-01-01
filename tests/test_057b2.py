"""0.57.0b2: osissa saapuva viesti yhdelle riville, Royal Air Marocin lähtö- ja saapumisviestit ja lennon yhteenveto, A220:n turbiinin lämpötila;
viestin illan UTC-aika ilman väärää päivämäärää."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_056b8 import feed, msg

STATIC = Path(__file__).resolve().parents[1] / "bmmonitor" / "static"
JS = (STATIC / "js" / "23-tulkki.js").read_text("utf-8")
ALKU = (STATIC / "js" / "00-alku.js").read_text("utf-8")
HM = (STATIC / "js" / "15-kuulunko-mina.js").read_text("utf-8")
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
# tunnukset, nimet ja luvut keksittyjä; rakenne kuten oikeissa viesteissä
CREW = "AAAA,10001,PF,AAA,BBBB,10002,PM,DDA,,,ARA,,,DUA,CCCC,10003,MMA,DDDD,10004,NNA,EEEE,10005,NNA,, ,NNA,XPN:  NONE,,XPN,,,XPN,SUP:,,,,,      ,      , "
SUMMARY = "M,30NOV26,RAM900X ,GMMN,EFHK,2105,2120,0220,0231,0500,0526,00,0526," + CREW + "15000,0800,  190,  188,   75,   72,115,   72,Y,Y,N,,,... .,...,, NONE,,2105,0231,0526."


def node(code: str, tz: str = "UTC"):
    r = subprocess.run(["node", "-"], input=code, capture_output=True, encoding="utf-8", timeout=60, env={**os.environ, "TZ": tz})
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def move(*texts):
    code = ("const T=(s,p)=>Object.entries(p||{}).reduce((x,[k,v])=>x.replace('{'+k+'}',v),s),LOC=()=>'fi',dec=s=>s.replace('.',','),tkNum=v=>String(v),tkPlace=c=>'<'+c+'>',"
            "tkCity=c=>({GMMN:'Casablanca',EFHK:'Helsinki'})[c]||c,tkClock=v=>new Date(v*1000).toISOString().slice(11,16);"
            + JS[JS.index("const TK_MOVE"):JS.index("// ATR 42/72:n raportti")] + f"console.log(JSON.stringify({json.dumps(texts)}.map(tkMove)))")
    return node(code)


@needs_node
def test_gate_takeoff_and_door_messages():
    ot, on, in_, cls, opn = move("OT,EFHK,GMMN,RAM901X,0112,0402,0921,  176,", "ON,GMMN,EFHK,RAM900X,0112,0220,   75,DLY:  :  ,  :  ,", "IN,GMMN,EFHK,RAM900X ,0112,0220,0231,   72,",
                                 "CLS,EFHK,GMMN,035510", "OPN,EFHK,EFHK,023305")
    assert ot["title"] == "Lähtö portilta" and ot["sum"] == ["Helsinki → Casablanca", "04:02", "arvioitu saapuminen 09:21", "polttoainetta 17,6 t"]
    assert ot["rows"] == [["Lento", "RAM901X"], ["Lähtöpaikka", "<EFHK>"], ["Määränpää", "<GMMN>"], ["Lähti portilta", "04:02"], ["Arvioitu saapuminen", "09:21"], ["Polttoainetta jäljellä", "17,6 t"]]
    assert on["title"] == "Laskeutuminen" and on["sum"] == ["Casablanca → Helsinki", "02:20", "polttoainetta 7,5 t"]
    assert in_["title"] == "Saapuminen portille" and in_["sum"] == ["Casablanca → Helsinki", "02:31", "polttoainetta 7,2 t"] and ["Laskeutui", "02:20"] in in_["rows"]
    assert cls["title"] == "Ovet suljettu" and cls["sum"] == ["Helsinki → Casablanca", "03:55"]
    assert opn["title"] == "Ovet avattu" and opn["sum"] == ["Helsinki", "02:33"] and opn["rows"][0] == ["Lentokenttä", "<EFHK>"]


@needs_node
def test_flight_summary():
    x = move(SUMMARY)[0]
    rows = dict(x["rows"])
    assert x["title"] == "Lennon yhteenveto" and x["sum"] == ["Casablanca → Helsinki", "lentoaika 5 h 0 min", "polttoainetta kului 11,5 t"]
    assert (rows["Lähti portilta"], rows["Nousi ilmaan"], rows["Laskeutui"], rows["Saapui portille"]) == ("21:05", "21:20", "02:20", "02:31")
    assert rows["Portilta portille"] == "5 h 26 min" and rows["Päivämäärä"] == "30.11.2026"
    assert (rows["Tankattu (päätelty)"], rows["Polttoaine lähtiessä"], rows["Polttoaine perillä"], rows["Polttoainetta kului"]) == ("15000 l", "19,0 t", "7,2 t", "11,5 t")
    assert rows["Miehistö"] == "ohjaajia 2, matkustamossa 3"
    assert not re.search("AAAA|BBBB|CCCC|1000[1-5]", json.dumps(x))          # miehistön nimiä ja numeroita ei nosteta esiin


@needs_node
def test_only_what_adds_up_is_shown():
    other, nofuel, badsum, badtime, cut, xx, door = move(
        "OT,EFHK,GMMN,XYZ901,0112,0402,0921,  176,", SUMMARY.replace("15000,0800,", "  ,  ,"), SUMMARY.replace(",115,", ",140,"), SUMMARY.replace(",0500,0526,00", ",0600,0526,00"),
        SUMMARY[:130], "OT,EFHK,GMMN,RAM901X,0112,2560,0921,  176,", "CLS,EFHK,GMMN,995510")
    assert other["sum"] == ["Helsinki → Casablanca", "04:02", "arvioitu saapuminen 09:21"]          # muun yhtiön polttoaineen yksikköä ei tiedetä
    assert "Tankattu (päätelty)" not in dict(nofuel["rows"]) and dict(nofuel["rows"])["Polttoainetta kului"] == "11,5 t"
    assert not [r for r in badsum["rows"] if "oltto" in r[0] or "Tankattu" in r[0]] and len(badsum["sum"]) == 2
    assert badtime is None and xx is None and door is None
    assert cut["title"] == "Lennon yhteenveto" and len(cut["sum"]) == 2


@needs_node
@pytest.mark.parametrize("tz", ["Europe/Helsinki", "America/Los_Angeles", "Asia/Tokyo", "UTC"])
def test_evening_utc_time_has_no_date(tz):
    code = ("const LOC=()=>'fi',now=()=>Date.now()/1000;" + ALKU[ALKU.index("const HM_FMT"):ALKU.index("function ago(")] + re.search(r"const hmTime = .*", HM)[0] + "\n"
            + JS[JS.index("function tkClock("):JS.index("const tkNum")] + "console.log(JSON.stringify([...Array(24).keys()].map(h=>tkClock(h*3600+60))))")
    out = node(code, tz)
    assert all(re.fullmatch(r"\d\d\.\d\d", x) for x in out) and len(set(out)) == 24


def test_row_labels_are_translated():
    part = JS[JS.index("const TK_MOVE"):JS.index("// ATR 42/72:n raportti")]
    en = (STATIC / "i18n.js").read_text("utf-8")
    labels = set(re.findall(r'\["([A-ZÄÖ][^"]+)", ', part)) | set(re.findall(r'T\("([^"]+)"', part)) | set(re.findall(r'[A-Z]{2,3}: "([^"]+)"', part)) | {"Lennon yhteenveto"}
    assert len(labels) >= 20 and [x for x in labels if f'"{x}":' not in en] == []


# ---------------------------------------------------------------- viesti osissa
PARTS = ["R641V0106,180000,, YL-XXX,", "AAA,1,2,3,", "BBB,4,5,6,", "CCC:"]


def parts(num="809", order="ABCD", t=1000, st="in progress", last="complete"):
    out = []
    for i, c in enumerate(order):
        end = c == "ABCD"[len(PARTS) - 1]
        text = "".join(PARTS) if end and last == "complete" else PARTS["ABCD".index(c)]
        out.append(msg(t + i * 2, text, num, c, st=last if end else st, more=not end))
    return out


@pytest.mark.parametrize("num", ["809", "D56", "M01"])
def test_parts_stay_on_one_row_and_the_whole_message_replaces_them(num):
    f = feed()
    for n, x in enumerate(parts(num)[:3], 1):
        f.feed_bytes(x, "x")
        rows = f.messages()
        assert len(rows) == 1 and rows[0]["part"] and (rows[0]["num"], rows[0]["blk"]) == (num, list("ABC")[:n]) and rows[0]["text"] == "".join(PARTS[:n])
    k = rows[0]["k"]
    f.feed_bytes(parts(num)[3], "x")
    rows = f.messages()
    assert len(rows) == 1 and not rows[0]["part"] and rows[0]["text"] == "".join(PARTS) and rows[0]["k"] == k          # auki oleva rivi pysyy auki
    assert not {"bits", "end", "last"} & set(rows[0])
    for c in "BD":                                            # kone toistaa osan, jonka maa-asema jäi kuulematta: ei uutta riviä
        f.feed_bytes(msg(1030, PARTS["ABCD".index(c)], num, c, st="skipped" if c == "D" else "out of sequence", more=c != "D"), "x")
    f.feed_bytes(msg(1032, PARTS[2] + "x", num, "C", st="duplicate", more=True), "x")
    assert [bool(m["part"]) for m in f.messages()] == [True, False]                      # eri sisältö: ei kuulu tuohon viestiin


def test_parts_in_wrong_order_make_a_whole_message():
    f = feed(*parts(order="ABDC", st="out of sequence", last="out of sequence"))
    assert [(m["text"], m["part"]) for m in f.messages()] == [("".join(PARTS), False)]
    f = feed(*parts(order="BCD", st="out of sequence", last="out of sequence"))          # alku puuttuu
    assert [(m["text"], m["part"], m["blk"]) for m in f.messages()] == [("…" + "".join(PARTS[1:]), True, ["B", "C", "D"])]
    f = feed(*parts(order="ABD", st="in progress", last="out of sequence"))                # keskeltä puuttuu osa
    assert f.messages()[0]["part"] and " … " in f.messages()[0]["text"]


def test_two_messages_and_two_aircraft_do_not_mix():
    other = msg(1003, "MUU", "809", "B", st="out of sequence", more=True).replace(b"OH-XXX", b"OH-YYY")
    f = feed(*parts("808", "AB"), *parts("809", "AB", 1002), other)
    assert sorted((m["reg"], m["num"], m["blk"]) for m in f.messages()) == [("OH-XXX", "808", ["A", "B"]), ("OH-XXX", "809", ["A", "B"]), ("OH-YYY", "809", ["B"])]


def test_hfdl_parts_share_a_row():
    def hf(t, text, seq, st):
        return json.dumps({"hfdl": {"t": {"sec": t}, "freq": 8912000, "lpdu": {"src": {"type": "Aircraft", "ac_info": {"icao": "ABCDEF"}}, "dst": {"type": "Ground station"},
                                    "hfnpdu": {"acars": {"reg": ".OH-XXX", "label": "H1", "flight": "AY0001", "msg_num": "D12", "msg_num_seq": seq, "reassembly": st, "more": st != "complete", "msg_text": text}}}}}).encode()
    f = feed(hf(1000, "AAA", "A", "in progress"), hf(1005, "BBB", "B", "in progress"))
    assert [(m["text"], m["blk"]) for m in f.messages()] == [("AAABBB", ["A", "B"])]


# ---------------------------------------------------------------- A220: turbiinin lämpötila
@needs_node
def test_turbine_temperature_report():
    sec = "/S,,,,,4.94,4.87,920,1800d,/A,59.867,59.688,5282.5,5448.5,503.0,506.0,4935.2,4870.3,89.13,89.13,811.2,815.7,81.76,81.78,5263.8,5433.2,5.042,1950,0.23172,83.58,TH,T,"
    full = "R641V0106,180000,, YL-XXX,5318410-07,700001,700002,07159,EFHK,EVRA,10:58:01,2027:01:01,BT999   ,000004,100207,ITT_#10100(10:58:36),/P,811.2,30.0," + sec + "ITT_#20100(10:58:36),/P,815.8,29.0," + sec + ":"
    code = ("const T=(s,p)=>s.replace('{n}',(p||{}).n),dec=s=>s.replace('.',','),tkNum=v=>String(v),tkClock=v=>'t'+v;" + re.search(r"const tkUtc = .*", JS)[0] + "\n" + JS[JS.index("function tkItt("):JS.index("// yhteysliikenne, jossa ei ole")]
            + f"console.log(JSON.stringify({json.dumps([full, full[:150], 'R640' + full[4:], full.replace('1950,0.23172', '1950,0.9')])}.map(tkItt)))")
    a, short, other, nomach = node(code)
    assert a["sum"] == ["turbiinin lämpötila 811 / 816 °C", "1950 ft"] and a["eng"] == [["Turbiinin lämpötila (ITT)", "811,2 °C", "815,8 °C"]]
    assert a["rows"] == [["Mitattu", "t39516"], ["Korkeus", "1950 ft"], ["Mach-luku", "0,232"]]
    assert short["sum"] == ["turbiinin lämpötila 811 °C"] and short["eng"][0][1:] == ["811,2 °C", ""] and other is None and nomach["sum"] == ["turbiinin lämpötila 811 / 816 °C"]
