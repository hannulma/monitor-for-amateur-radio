"""0.58.0b2: tulkinnat käyttäjän viestitiedostosta – label 14, lentoonlähtöraportit, LOT:n paikkaluettelo, Airbusin vika, kuittaukset ja vajaat viestit, joiden alku on kuultu."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "bmmonitor" / "static"
JS, COMPANY, TULKKI = ((STATIC / "js" / f).read_text("utf-8") for f in ("26-viestimuodot.js", "29-yhtioviestit.js", "23-tulkki.js"))
JS += "\n" + COMPANY
LIB = STATIC / "vendor" / "acars"
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
# tunnukset ja luvut keksittyjä; rakenne kuten oikeissa viesteissä
POS_JD = "POS\r\n02JAN,1420,255,38001,N 59.100,E 26.200,20150,  70,201"
POS_ZH = "POS\r\nUTC 142010,DEP ZGSZ,DES EGLL,N 59100E 26200,CAS 255,WD 20150,WS   70,GS   405,ALT 38001,FOB 201,FF1 02500,FF2 02600,TAS ----"
TKO = "TKO000061 6400000FHK EMG 010214101500   6.5   1.8  17000.292 70000\r\n85000TOFFA02 02  0  0  0  0 92.0 92.1 95.0 95.1760755 3900 3910  73.1\r\n  73.1 0110LO LO 0111100"
COLS = "00061010227141002" + " " * 9 + "000722920170760755\r\n" + " " * 16 + "0920109211" + " " * 10 + "09500951        11              0\r\n0\r\n"
LOT = "…1401,38000,-59.3,202,048,ER,00000,0,\r\nN6050.0,E02420.0,021404,38000,-58.8,206,049,ER,00000,0,\r\nN6030.0,E02415.0,021407,38010,-58.5,200,045,ER,00000,0,\r\n:\r\n"
FLR = ".1/FLR/FR4608181410  34363106ATC1   1,ATC2,,,,,,MMR1X2(40RT1X2)/ATC1(1SH1),HARD"


def js(expr, extra=""):
    need = "\n".join(re.search(rf"^{k}[\s\S]*?;(?:\s*//.*)?$", TULKKI, re.M)[0] for k in ("const TK_ENGINE = ", "const tkMin = ", "const TK_ATA = ", "const TK_PHASE = "))
    pre = ("const T=(s,p)=>Object.entries(p||{}).reduce((x,[k,v])=>x.replace('{'+k+'}',v),s),LOC=()=>'fi',dec=s=>s.replace('.',','),tkNum=v=>dec(String(v)),tkPlace=c=>'<'+c+'>',covHome=()=>null,tkFar=()=>'',"
           "tkPlaces={icao:{EFHK:'Helsinki',LEMG:'Málaga',EGKK:'London',SGKK:'X',ZGSZ:'Shenzhen',EGLL:'London'}},tkCity=c=>tkPlaces.icao[c]||c,tkClock=v=>new Date(Math.round(v)*1000).toISOString().slice(11,16);\n")
    r = subprocess.run(["node", "-"], input=pre + need + "\n" + JS + extra + f"\nconsole.log(JSON.stringify({expr}))", capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_label_14_positions():
    a, b, bad = js(f"{json.dumps([POS_JD, POS_ZH, POS_ZH.replace('DEP', 'XXX').replace('N 59100E', 'N 591E')])}.map(tkAirPosText)")
    assert a["maybe"] and dict(a["rows"]) == {"Aika viestissä": "14:20", "Sijainti": "59,100 N, 26,200 E", "Korkeus": "38001 ft", "Mittarinopeus": "255 kt", "Tuuli": "202° / 70 kt", "Polttoainetta jäljellä": "20,1 t"}
    assert b["sum"] == ["Shenzhen → London", "38001 ft"] and dict(b["rows"])["Sijainti"] == "≈ 59,1 N, 26,2 E" and dict(b["rows"])["Maanopeus"] == "405 kt" and b["eng"] == [["Polttoaineen kulutus", "2500 kg/h", "2600 kg/h"]]
    assert bad is None and js(f"tkAirPos({json.dumps(POS_ZH)}).rough") is True and "if (o && o.rough) return null" in TULKKI          # epävarma paikka ei mene kartalle


@needs_node
def test_take_off_reports():
    a, b, gkk = js(f"{json.dumps([TKO, COLS, TKO.replace('EMG', 'GKK')])}.map(t => tkCruise(t))")
    assert a["title"] == b["title"] == "Moottorien lentoonlähtöraportti" and a["sum"] == ["Helsinki → Málaga", "N1 92,0 / 92,1 %", "1700 ft"]
    assert dict(a["rows"])["Koneen paino"] == "70,0 t" and dict(a["rows"])["Ulkolämpötila"] == "1,8 °C" and ["Pakokaasun lämpötila", "760 °C", "755 °C"] in a["eng"]
    assert "Ulkolämpötila" not in dict(b["rows"]) and dict(b["rows"])["Lämpötila anturissa"] == "7 °C"          # puuttuva lämpötila on viestissä 0
    assert gkk["sum"][0] == "Helsinki → London"          # kaksi kenttää päättyy KK:hon: Euroopan kenttä
    assert js(f"{json.dumps([TKO.replace('   1.8', ' -20.0'), COLS.replace('760755', '100755'), COLS.replace('0920109211', '0920106211')])}.map(t => tkCruise(t))") == [None] * 3


@needs_node
def test_position_list():
    t = 1798812000 + 14 * 3600 + 8 * 60 - 1798812000 % 86400
    x, late, txt = js(f"[tkTrack({{text:{json.dumps(LOT)},t:{t}}}),tkTrack({{text:{json.dumps(LOT)},t:{t + 9000}}}),tkTrackText({{text:{json.dumps(LOT)},t:{t}}})]")
    assert [round(t - p["t"]) for p in x] == [240, 60] and round(x[1]["lat"], 3) == 60.5 and round(x[1]["lon"], 3) == 24.25 and x[1]["alt"] == 38010
    assert late is None and txt["sum"] == ["14:07", "38010 ft"] and dict(txt["rows"])["Paikkoja viestissä"] == "2 (14:04–14:07)"


@needs_node
def test_fault_and_acknowledgements():
    f, no = js(f"{json.dumps([FLR, 'FLR/FR4608181410 TEXT'])}.map(tkFlr)")
    assert f["sum"] == ["Suunnistuslaitteet", "GPS- ja ILS-vastaanotin (MMR1X2)", "14:10"] and no is None
    assert dict(f["rows"])["Vian huomasi"] == "ATC1, ATC2" and dict(f["rows"])["Vian laatu"] == "pysyvä" and dict(f["rows"])["Järjestelmä"].endswith("(ATA 34-36-31)")
    r = js('["RESREQ/AK,1158AF6","RESPWI/AC,085/TS160724,010127E6DE","RESPWI/RJ,089/TS161813,010127FFD2","RESXXX/AK,115","RESREQ/ZZ,115"].map(tkRes)')
    assert [x and x["sum"][0] for x in r] == ["Pyyntö: vastaanotettu", "Tuulitiedot reitille: hyväksytty", "Tuulitiedot reitille: hylätty", None, None] and all(x["ack"] for x in r[:3])


@needs_node
def test_incomplete_messages():
    fake = ";const tkState=2,tkPartial=()=>null,tulkkaa=m=>({title:m.text,sum:['x'],rows:[],part:m.part});"
    x = js("""[{label:'H1',text:'A320,000001,1,1/REP004,01/CC01234,1 … 2,3/V4'},{label:'H1',text:'…A320,000001,1,1/REP004'},{label:'MA',text:'T02!packed/data packed … more'},{label:'H1',text:'41F8'}].map(m=>tkPart({...m,part:true}))""", fake)
    assert x[0]["title"] == "A320,000001,1,1/REP004,01" and x[0]["part"] is False and x[1] is None and x[2]["title"] == "T02!packed/data packed" and x[3] is None


@needs_node
def test_report_details():
    d10 = "/D10,+00775,+00775,0191,0190,+079,274000,+06,07967/"
    a, b, c, d = js(f"""[tkReport({{family:'airbus_acms',report:'REP004',aircraft_type:'A350'}},{{message_timestamp:3600}},'{d10}'),tkReport({{family:'fde',faults:[1,2]}},{{}},''),
        tkReport({{family:'acmf_snapshot',phase:'TAKEOFF'}},{{}},''),tkReport({{family:'airbus_acms',report:'REP004',aircraft_type:'A320'}},{{}},'{d10}')]""")
    assert a["title"] == "Lentoonlähtöraportti" and a["sum"] == ["274,0 t", "01:00"] and a["maybe"] and b["sum"][0] == "2 ilmoitusta" and c["sum"][0] == "lentoonlähdössä" and d["sum"] == []


def test_wiring():
    for name in ("tkRes(m.text)", "tkFlr(m.text)", "tkTrackText(m)", "return tkPart(m)", "tkReport(mt, w,"):
        assert name in TULKKI
    assert "tkTrack(m)" in (STATIC / "js" / "24-viestikoneet.js").read_text("utf-8")
    en = (STATIC / "i18n.js").read_text("utf-8")
    for s in re.findall(r'"([^"]+)"', re.search(r"const TK_RES = .*", JS)[0] + re.search(r"const TK_LRU = .*", JS)[0]) + ["Epäilty laite", "Vian huomasi", "Vian laatu", "pysyvä", "ajoittainen", "Ohjaamon ilmoitukset"]:
        assert f'"{s}":' in en, s
