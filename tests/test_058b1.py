"""0.58.0b1: sijaintiraportit (label 10 ja 11), Boeing 737:n matkalentoraportti, GEnx-moottoriraportit, label 80:n vapaa teksti ja matkustajien avustuskoodit."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "bmmonitor" / "static"
JS = "\n".join((STATIC / "js" / f).read_text("utf-8") for f in ("26-viestimuodot.js", "29-yhtioviestit.js"))
TULKKI = (STATIC / "js" / "23-tulkki.js").read_text("utf-8")
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
# tunnukset ja luvut keksittyjä; rakenne kuten oikeissa viesteissä
CRZ = "CRZ00005912153196IME FHK 010111001788 -28.1-54.9 370070.780 601111\r\n5035SCR2A02 02  0  0  0  0 87.1 87.2 90.5 90.6640631 1101 1085  62.6 1"
CRZ2 = "00059010127110003060224" + "1-55-2827803700640631      0007900123\r\n11011085        0871108721          09050906         0000    0001    0 "
TOFF = "00060010127100002" + " " * 9 + "000472750150701699\r\n" + " " * 16 + "0851108522" + " " * 10 + "09310932        11              0\r\n0\r\n"          # puuttuvat arvot tyhjinä
B737 = ("41102XX-ABCB737-800010127JX0001EDDFEFHK2418FZ5802\r\n110217CR600037012250770-549-289N56300E019300125594\r\n08511085220905090461062000060002\r\n22002210006200624150089091\r\n")
PRM = ("A350,000001,1,1,TBR00038/PRM;DS1,1,104300;PAALT,9100;PALAT,6.022000E+01;PALONG,2.490000E+01;PASAT,-1.100000E+01;PAFOB,7000;PAWS,1.690000E+01;PAWD,-1.480000E+02;PAFMSAWID,ABCDE  ;"
       "PAMN,4.400000E-01;PATHDG,-1.000000E+01;PACG,2.990000E+01;PAGWTFQMS,160000;:")
GE = "/ILNGE7X.<102>HEG8   2\r\n A7-XXXQTR99X    EFHKOTHH 418TA010127103832  919\r\nBSM123\r\nL111111 2447M85P04GEC42-2124\r\nR222222 2447M85P04GEC42-2124\r\n"


def js(expr):
    pre = ("const T=(s,p)=>Object.entries(p||{}).reduce((x,[k,v])=>x.replace('{'+k+'}',v),s),LOC=()=>'fi',dec=s=>s.replace('.',','),tkNum=v=>dec(String(v)),tkPlace=c=>'<'+c+'>',covHome=()=>null,tkFar=()=>'',"
           "tkPlaces={icao:{LIME:'Bergamo',EFHK:'Helsinki',OTHH:'Doha'}},tkCity=c=>tkPlaces.icao[c]||c,tkClock=v=>new Date(Math.round(v)*1000).toISOString().slice(11,16);\n"
           + re.search(r"^const TK_ENGINE = .*", TULKKI, re.M)[0] + "\n" + re.search(r"^const tkMin = .*", TULKKI, re.M)[0] + "\n" + JS)
    r = subprocess.run(["node", "-"], input=pre + f"\nconsole.log(JSON.stringify({expr}))", capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def call(fn, *texts):
    return js(f"{json.dumps(texts)}.map(x => {fn}(x))")


@needs_node
def test_position_reports():
    a, b, c, d = call("tkAirPos", "POS011145,N58.700,E027.100,2013,  970000,37000,120000", "POS011146, N 5914,E 2660,1351,410000,38000,40000", "POS011146, S 5914,W11660,----,,38000,-----",
                      "POS\r\nCAS 265,LAT N058.70,LON W127.30,ALT 39005,FOB 110000,UTC 113140,PD   58.71,WD -152,WS 79,TAT -58")
    assert (a["lat"], a["lon"], a["alt"], a["eta"], a["fuel"], a["at"]) == (58.7, 27.1, 37000, 20 * 60 + 13, 120000, 11 * 3600 + 45 * 60)
    assert (b["lat"], b["lon"]) == (59.14, 26.6)                          # asteen sadasosia, ei minuutteja: 2660 ei voi olla 26° 60'
    assert (c["lat"], c["lon"], c["eta"], c["fuel"]) == (-59.14, -116.6, None, 0)
    assert (d["lat"], d["lon"], d["cas"], d["wind"], d["temp"], d["at"]) == (58.7, -127.3, 265, [208, 79], -58, 11 * 3600 + 31 * 60 + 40)
    old = call("tkAirPos", "POS\r CAS 261,LAT N 58.698,LON E 23.968,ALT 37998,FOB 52200,UTC 121847,PD ----.--,WD 263,WS   29,TAT - 28")[0]          # muoto Airframesin dokumentaatiosta
    assert (old["lat"], old["lon"], old["wind"], old["temp"], old["other"]) == (58.698, 23.968, [263, 29], -28, [])
    x = call("tkAirPosText", "POS011145,N58.700,E027.100,2013,  970000,37000,120000")[0]
    assert x["title"] == "Sijaintiraportti" and x["sum"] == ["Arvioitu saapuminen 20:13", "37000 ft"] and ["Polttoainetta jäljellä", "54,4 t (120000 lb)"] in x["rows"] and x["more"] == [["Unknown field", "970000"]]


@needs_node
def test_other_pos_messages_are_left_to_the_library():
    assert call("tkAirPos", "POS N59123E025456,ABC", "POS011145,N58.700", "POS019945,N58.700,E027.100,2013,1,37000,120000", "POS011145,N98.700,E027.100,2013,1,37000,120000", "POSRPT", "") == [None] * 6


@needs_node
def test_cruise_report_in_two_forms():
    a, b = call("tkCruise", CRZ, CRZ2)
    eng = [["Puhaltimen kierrosluku (N1)", "87,1 %", "87,2 %"], ["Ytimen kierrosluku (N2)", "90,5 %", "90,6 %"], ["Pakokaasun lämpötila", "640 °C", "631 °C"], ["Polttoaineen kulutus", "1101 kg/h", "1085 kg/h"]]
    assert a["eng"] == eng and b["eng"] == eng and a["maybe"] and a["title"] == "Moottorien matkalentoraportti"
    assert a["sum"] == ["Bergamo → Helsinki", "N1 87,1 / 87,2 %", "37007 ft"] and b["sum"] == ["N1 87,1 / 87,2 %", "37000 ft"]
    assert ["Mittausaika", "11:00"] in a["rows"] and ["Ulkolämpötila", "-54,9 °C"] in a["rows"] and ["Lämpötila anturissa", "-28 °C"] in b["rows"]
    assert ["Koneen paino", "60,1 t"] in a["rows"] and ["Koneen paino", "60,2 t"] in b["rows"] and ["Mittarinopeus", "241 kt"] in b["rows"]
    # lämpötilat eivät sovi Mach-lukuun tai kenttä puuttuu: ei tulkintaa
    assert call("tkCruise", CRZ.replace("-28.1", "-10.1"), CRZ2.replace("-55-28", "-55-50"), CRZ[:70], "CRZ", CRZ.replace("01011100", "01019900")) == [None] * 5


@needs_node
def test_takeoff_report_with_empty_columns_and_the_b737_form():
    a, b = js(f"[tkCruise({json.dumps(TOFF)}),tkCruise({json.dumps(B737)},'YY-DEF')]")
    assert a["title"] == "Moottorien lentoonlähtöraportti" and a["sum"] == ["N1 85,1 / 85,2 %", "1500 ft"] and [r[0][:5] for r in a["eng"]] == ["Puhal", "Ytime", "Pakok"]          # kulutus puuttuu viestistä
    assert not [r for r in a["rows"] if r[0] in ("Koneen paino", "Mittarinopeus", "Ulkolämpötila")]          # lämpötilan 0 on puuttuva arvo (0.58.0b2)
    assert b["title"] == "Moottorien matkalentoraportti" and b["sum"] == ["EDDF → Helsinki", "N1 85,1 / 85,2 %", "37012 ft"] and b["rows"][0] == ["Tunnus viestissä", "XX-ABC"]
    assert ["Sijainti", "56,500 N, 19,500 E"] in b["rows"] and ["Koneen paino", "60,0 t"] in b["rows"] and b["eng"][3][1:] == ["998 kg/h (2200 lb/h)", "1002 kg/h (2210 lb/h)"]
    same, bad = js(f"[tkCruise({json.dumps(B737)},'XXABC'),tkCruise({json.dumps(B737.replace('-549-289', '-549-549'))})]")
    assert same["rows"][0][0] == "Lähtöpaikka" and bad is None


@needs_node
def test_a350_status_from_a_packed_message():
    o, x = js(f"[tkPrm({json.dumps(PRM)}),tkPrmText({json.dumps(PRM)})]")
    assert (o["pos"], o["alt"], o["hdg"], o["wd"], o["next"], o["at"]) == ({"lat": 60.22, "lon": 24.9}, 9100, 350, 212, "ABCDE", 10 * 3600 + 43 * 60)
    assert x["sum"] == ["9100 ft", "→ ABCDE"] and dict(x["rows"])["Tuuli"] == "212° / 17 kt" and dict(x["rows"])["Koneen paino"] == "160,0 t" and dict(x["rows"])["Painopiste"] == "29,9 % MAC"
    assert call("tkPrm", "A350,1/PRM;X", "", PRM.replace("PALAT,6.022000E+01;", ""))[:2] == [None, None] and call("tkPrm", PRM.replace("PALAT,6.022000E+01;", ""))[0]["pos"] is None


@needs_node
def test_opened_text_is_shown_instead_of_the_packed_one():
    raw = TULKKI[TULKKI.index("const tkClean"):TULKKI.index("// Airbusin varoitus")] + TULKKI[TULKKI.index("function tkRaw(m)"):TULKKI.index("function tulkkaa(m)")]
    code = ("(()=>{class D{decode(m){if(m.label==='MA')this.decode({label:'H1',text:" + json.dumps(PRM) + "});return {decoded:true,raw:{},formatted:{description:'Airbus ACMS Report',items:[]}}}}"
            "tkDec=new D();const m={label:'MA',text:'T02!packed',hex:'1'},first=tkOpened(m);return [first,tkOpened(m),tkPos(m),Object.keys(tkDec),tkOpened({label:'H1',text:'T02!x'}),[tkOpened({...m,part:true}),tkOpened({...m,part:true,text:'…T02!x'})]]})()")
    pre = "let tkDec=null;const tkState=2,tkCache=new Map();" + raw
    global JS
    old, JS = JS, JS + "\n" + pre
    try:
        first, second, pos, own, h1, part = js(code)
    finally:
        JS = old
    assert first == second == PRM and pos == {"lat": 60.22, "lon": 24.9, "alt": 9100, "track": 350, "at": 38580} and own == [] and h1 == "" and part == [PRM, ""]          # vajaastakin näkyy se osa, joka avautuu


@needs_node
def test_wind_request():
    a, b, c = call("tkWindReq", "REQPWI/WQ340:ABCDE.FGHIJ.KLMNO/DQ340/SPB9C6", "REQPWI/CQ360:AB/WQ340.360:ABCDE/DQ340", "REQPOS037B")
    assert a == {"sum": ["lentopinta 340", "reittipisteitä 3: ABCDE → KLMNO"], "rows": [["Lentopinta", "340"]]} and b["sum"] == ["lentopinta 340, 360", "reittipisteitä 1"] and c is None


def test_every_library_title_has_a_translation():
    """Kirjaston uusi otsikko näkyisi englanniksi: lisää se TK_TITLE-luetteloon."""
    lib = (STATIC / "vendor" / "acars" / "acars-decoder.js").read_text("utf-8")
    titles = set(re.findall(r'formatted\.description ?= ?"([^"]+)"', lib))
    known = TULKKI[TULKKI.index("const TK_TITLE"):TULKKI.index("const TK_EVENT")]
    en = (STATIC / "i18n.js").read_text("utf-8")
    assert len(titles) > 40 and sorted(x for x in titles if f'"{x}": "' not in known and not re.match("Unknown|Not Decoded", x)) == []
    assert sorted({v for v in re.findall(r'": "([^"]+)"', known) if f'"{v}":' not in en}) == []


@needs_node
def test_genx_reports_also_from_a_part():
    a, v, both, none = call("tkGenx", GE, "134143\r\n2 91  37  32 507 561RGLTRGLTRGLT\r\n4149  13  12 453 554CLSDCLSDCLSD", GE + "RGLTRGLT", "/ILNGE7X.TOF005UA N120211UAL945    261201081716EDDFKORD")
    assert a["sum"] == ["Helsinki → Doha", "10:38"] and a["eng"] == [["Sarjanumero", "111111", "222222"]] and ["Lento", "QTR99X"] in a["rows"] and a["maybe"]
    assert v["sum"] == ["venttiilien tilat"] and v["rows"] == [["Venttiilien tilat", "RGLT = säätää, CLSD = kiinni"]] and v["eng"] == []
    assert both["rows"][-1] == ["Venttiilien tilat", "RGLT = säätää"] and none is None


@needs_node
def test_passenger_assistance_codes_and_free_text():
    assert call("tkSsr", "HEI. 1 WCH S\r\nREQ AMBULIFT FOR S", "2 WCHR 1 WCHC", "WCHS WCHS", "WCHX BLNDER 1234", None) == [
        [["WCHS", "1 × pyörätuoliapu, ei kulje portaita"], ["AMBULIFT", "nostoauto liikuntarajoitteisille"]],
        [["WCHR", "2 × pyörätuoliapu pitkille matkoille kentällä"], ["WCHC", "1 × pyörätuoliapu koneen paikalle asti"]], [["WCHS", "pyörätuoliapu, ei kulje portaita"]], [], []]
    assert call("tkFree", "3401 ETA    8503/01 LIME/EFHK .XX-XXX\r\n/ETA 1340/FOB 0299\r\nHEI.\r\n\r\nTERVE", "3401 ETA") == ["HEI. · TERVE", ""]


def test_texts_are_translated_and_connected():
    en = (STATIC / "i18n.js").read_text("utf-8")
    labels = set(re.findall(r'\[+"([A-ZÄÖ][^"]+)", ', JS)) | set(re.findall(r'T\("([^"]+)"', JS)) | set(re.findall(r'[A-Z]{4,}: "([^"]+)"', JS)) | {"säätää", "kiinni", "Polttoainetta jäljellä (päätelty)", "Vapaa teksti"}
    missing = [x for x in labels - {"Unknown field", "Uplink reference", "PD", "TOFB", "TIFB", "Code", "Network", "Systems", "RGLT", "CLSD", "FF", "N1", "N2", "EGT"} if f'"{x}":' not in en]
    assert len(labels) >= 25 and missing == []
    for name in ("tkAirPosText(m.text, m)", "tkCruise(m.text, m.reg)", "tkPrm(tkOpened(m))", "tkWindReq(m.text)", "tkGenx(m.text)", "tkAirPos(m.text)", "tkSsr(m.text)", "tkFree(m.text)"):
        assert name in TULKKI, name
