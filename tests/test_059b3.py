"""0.59.0b3: Sichuanin, Longhaon, Rossijan ja Belavian viestit, pitkä reitti sijaintiraportissa, paunat tonneiksi, ATR:n moottoriraportti, eilinen vika ja tutut kenttien nimet. Tunnukset ja luvut keksittyjä, rakenne kuten oikeissa viesteissä."""
import json
import subprocess

from test_058b3 import STATIC, needs_node, tulkkaa
from test_059b1 import crc

DAY = 1798848000          # 2.1.2027 00.00 UTC


@needs_node
def test_position_reports_of_chinese_airlines():
    sichuan = "PRESENT POSITION REPORT \r\nDMY 02JAN27,UTC 090000,LAT N 60.000,LON E 25.000,CAS 262,WD 24010,WS\r\n   50,ALT 35000,FOB 20000,ETA 1200"
    cargo = "ADSB-00000999ZHCCEBLG010127080000\r\n10001XX   1ABCD0001\r\nPN60 00E 25  808000033000-55240 50 900004000++++"
    msgs = [{"label": "14", "text": sichuan, "t": DAY + 32430}, {"label": "16", "t": DAY + 28830, "text": "POSGI0999/020800,ALT 33000,ETA ,FOB 400,N 60.000 E 25.000,WS   50,WD 24045,CAS ,HED ------"}, {"text": cargo, "t": DAY + 28830}]
    a, b, c = tulkkaa(*msgs); ra, rb, rc = dict(a["rows"]), dict(b["rows"]), dict(c["rows"])
    assert a["title"] == b["title"] == c["title"] == "Sijaintiraportti" and a["sum"][:2] == ["Arvioitu saapuminen 12:00", "35 000 ft"]
    assert (ra["Tuuli"], ra["Polttoainetta jäljellä"], ra["Aika viestissä"]) == ("240° / 50 kt", "20,0 t", "09:00") and (rb["Tuuli"], rb["Polttoainetta jäljellä"]) == ("240° / 50 kt", "40,0 t")
    assert c["sum"][0] == "Zhengzhou → Liège" and rc["Ulkolämpötila"] == "-55 °C" and rc["Tuuli"] == "240° / 50 kt" and c["more"] == [["Unknown field", "900 / 004000"]]
    p = tulkkaa(*msgs, expr="tkPos"); assert [(x["lat"], x["lon"], x["alt"], x["at"]) for x in p] == [(60, 25, 35000, 32400), (60, 25, 33000, 28800), (60, 25.008, 33000, 28800)]          # välilyönti = nolla


@needs_node
def test_route_after_destination_and_pounds():
    t = crc("POSN60000E025000,AB999,080000,70,ABCDE,081000,FGHIJ,M8,24050,300/DTGCTS,07,70,140000,70/PR1600,150,360,360,,40,30,240050,M60,50,P10,P0/RP:DA:EFHK:AA:GCTS(07)..ABCDE.Z999.FGHIJ..KLMNO:A:PQRST1A")
    x, = tulkkaa({"text": t, "flight": "XX0999", "t": DAY + 28830}); r = dict(x["rows"])
    assert x["sum"][0] == "Helsinki → Tenerife" and r["Määränpää"] == "Tenerife (GCTS)" and [k for k, _ in x["rows"]].count("Määränpää") == 1
    assert r["Lentoreitti"] == "ABCDE Z999 FGHIJ KLMNO" and r["Koneen paino"] == "72,6 t (160 000 lb)" and r["Polttoainetta perillä"] == "3,2 t (7 000 lb)"
    assert [k for k, _ in x["rows"]].count("Tuuli") == 1 and "Cruise Wind" in dict(x["more"])


@needs_node
def test_wind_request_without_waypoints_and_padded_codes():
    w, f = tulkkaa({"text": crc("REQPWI/TS060000,020127/WQ390.350.310"), "t": DAY + 21600}, {"text": "MM0600000102ACA\n05555514 127  30\n05555526 1282828\n05555606 206  33\n"})
    assert w["title"] == "Tuulitietojen pyyntö" and w["sum"] == ["lentopinta 390, 350, 310"] and dict(w["rows"])["Lentopinta"] == "390, 350, 310"
    assert f["sum"][0] == "3 ilmoitusta" and [k for k, _ in f["rows"]] == ["Koodi 127-30", "Koodi 128-2828", "Koodi 206-33"]


@needs_node
def test_atr_engine_report_and_yesterdays_fault():
    eng = "A02/ATR7250002,1,1/A1ATR72,PW127F,REPORT02/B1RT,RC,RV,MODE,AC/B2.ENG,SCR,A,2,009/C1FLT,DATE,GMT,TYP/C20999,020127,0600,09/E1IAS,ALT,TAT/E2220,.16000,-010/F1TORQ,NP,NL/F2080.0,082.0,090.0/F3081.0,082.0,090.0/G1NH,ITT,FF,IG/G2093.0,0650.0,400,0080/G3093.0,0640.0,410,0080/I1WGT/I219.00/**.,EOT,...,/"
    fault = "A24/ATR7250024,1,1/A1INSTANT,FLIGHT,CMC,REPORT/B1DATE,GMT,FLT/B2JAN01,1900,0999/C1/C218.55.10,MC/C318.55.10,ANTI,ICING/C4ICE,DETECTED/C5MFC/C6ICE,DETECTED,WHILE/C7D.ICE,SYSTEM,IS,OFF/"
    a, b, c = tulkkaa({"text": eng, "t": DAY + 6 * 3600}, {"text": fault, "t": DAY + 6 * 3600}, {"text": fault, "t": DAY - 3600})
    assert a["title"] == "Moottoriraportti" and a["sum"] == ["Vääntömomentti 80,0 / 81,0 %", "16 000 ft"] and dict(a["rows"])["Koneen paino"] == "19,0 t" and {e[0]: e[1:] for e in a["eng"]}["Turbiinin lämpötila (ITT)"] == ["650 °C", "640 °C"]
    assert b["sum"][-1] == "1.1. 18:55" and dict(b["rows"])["Raportin aika"] == "1.1. 19:00" and c["sum"][-1] == "18:55"


@needs_node
def test_partial_takeoff_report():
    iae = "…00200,23/S11450,5000,0870,0900,4400,1600,1470/S21450,5200,0875,0900,4500,1600,1470/T14000,5000,030,15000,0070,22000/"
    a, bad = tulkkaa({"part": True, "text": iae}, {"part": True, "text": "…/S11450,0100,0870,0900,4400,1600,1470/"})
    assert a["title"] == "Moottorien lentoonlähtöraportti" and a["maybe"] and a["sum"][0] == "N1 87,0 / 87,5 %" and {e[0]: e[1:] for e in a["eng"]}["Pakokaasun lämpötila"] == ["500 °C", "520 °C"] and bad is None


@needs_node
def test_belavia_engine_values():
    f = lambda n1, egt: f" {n1}# {egt}# 92.0# 1200#  45#  90#" + "#".join(["0.10"] * 13)
    t = "*VALUES\r\nTC ABC#CRUISE#02-JAN-2027\r\n08:00:00#1#1#0#0#0#35000#-27.3#-54.0#266#0.780#1# 60000#\r\n" + f("88.0", 650) + "#\r\n" + f("88.1", 640) + "\r\n"
    to = "TKOTC ABC 9999999ULLIUMMS020108000000   4.0   0.0  12700.260 60000\r\nXX999TOFFA01 9F000001000000 92.0 92.1 95.0 95.1790780 4000 4010  74.7\r\n"
    x, y = tulkkaa({"text": t, "reg": "XX-999"}, {"text": to, "reg": "XX-999"}); e = {k[0]: k[1:] for k in x["eng"]}
    assert x["title"] == "Moottorien matkalentoraportti" and x["sum"] == ["N1 88,0 / 88,1 %", "35 000 ft"] and dict(x["rows"])["Tunnus viestissä"] == "TC-ABC" and dict(x["rows"])["Koneen paino"] == "60,0 t" and e["Pakokaasun lämpötila"] == ["650 °C", "640 °C"]
    assert y["title"] == "Moottorien lentoonlähtöraportti" and y["sum"][0] == "St. Petersburg → Minsk" and dict(y["rows"])["Korkeus"] == "1 270 ft"


@needs_node
def test_small_messages():
    b7 = "B07A\r\nRTM1LOWXX-ABC  10999EYEFHKLIMECL0201101000\r\n  33 1\r\n"
    msgs = [{"text": b7}, {"text": "B44C\r\nXX-ABC 10000999EFHKGCTSTO020127101500\r\n286\r\n"}, {"label": "82", "text": "V09XX000/LSCONF/SK0999/EFHK/ESSA/11111/--/"}, {"label": "80", "text": "TXT\r\nXX999 FL380,\r\nFOB/20.0T\r\n"}, {"label": "81", "text": "/ABCDEFG.TEST TEXT\r\n"},
            {"label": "39", "text": "ADC01SDM0999   /01010900ULLIUWPP\r\n090000\r\nFOB   80\r\nLATN 60.000\r\nLONE 30.000\r\n", "t": DAY + 8 * 3600}]
    a, b, ls, t80, t81, adc = tulkkaa(*msgs)
    assert a["sum"] == ["Helsinki → Milan Bergamo", "nousussa", "10:10"] and b["sum"] == ["Helsinki → Tenerife", "lentoonlähdössä", "10:15"]
    assert ls["title"] == "Kuormauslaskelma vahvistettu" and ls["sum"] == ["Helsinki → Stockholm"] and t80["sum"] == ["XX999 FL380 · FOB/20.0T"] and t81["sum"] == ["TEST TEXT"]
    assert adc["sum"] == ["St. Petersburg → Penza", "1.1. 09:00"] and dict(adc["rows"])["Polttoainetta jäljellä"] == "8,0 t" and tulkkaa(msgs[-1], expr="tkPos") == [None]          # eilinen paikka: ei kartalle


@needs_node
def test_repeated_link_rows_stay_on_one_row():
    va = (STATIC / "js" / "02-valvonta.js").read_text("utf-8"); t0 = DAY
    rows = [{"t": t0 - i * 180, "label": "SA", "reg": "XX999", "hex": "", "text": f"0EV{90000 - i * 300:06d}V"} for i in range(8)] + [{"t": t0 - 1500, "label": "SA", "reg": "XX999", "hex": "", "text": "0LV081500V"}, {"t": t0 - 9000, "label": "SA", "reg": "XX999", "hex": "", "text": "0EV063000V"}]
    code = "const TK_ROUTE=/^(?!)/;" + va[va.index("const acSame"):va.index("function renderAcars")] + f"\nconsole.log(JSON.stringify(acFold({json.dumps(rows)}).map(m=>[m.text.slice(0,3),m.n])))"
    r = subprocess.run(["node", "-"], input=code, capture_output=True, encoding="utf-8", timeout=30); assert r.returncode == 0, r.stderr[:1500]
    assert json.loads(r.stdout) == [["0EV", 8], ["0LV", 1], ["0EV", 1]]          # yhteys avattu kolmen minuutin välein: yksi rivi, katkennut yhteys ja tunteja vanhempi omillaan


def test_airport_names_people_know():
    d = json.loads((STATIC / "vendor" / "acars" / "airports.json").read_text("utf-8"))["icao"]
    assert {k: d[k] for k in ("LIMC", "LIME", "LIMF", "EPKK", "LTFJ", "EDDF", "EBBR", "EBLG", "LFMN", "EFHK")} == {"LIMC": "Milan Malpensa", "LIME": "Milan Bergamo", "LIMF": "Turin", "EPKK": "Kraków", "LTFJ": "Istanbul Sabiha Gökçen", "EDDF": "Frankfurt", "EBBR": "Brussels", "EBLG": "Liège", "LFMN": "Nice", "EFHK": "Helsinki"}
    assert json.loads((STATIC / "vendor" / "acars" / "airlines.json").read_text("utf-8"))["iata"]["GI"] == "Longhao Airlines"
