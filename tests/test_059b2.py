"""0.59.0b2: Turkishin, AJetin ja Pegasusin viestit, kiinalaisten yhtiöiden sijaintiraportit, koneen väärä kello, Boeing 787:n vikaluettelo, jatkolentojen portit ja C-koodin varoitus. Tunnukset ja luvut keksittyjä, rakenne kuten oikeissa viesteissä."""
import json
import re
from pathlib import Path

from test_058b3 import A02, STATIC, needs_node, tulkkaa

DAY = 1798848000          # 2.1.2027 00.00 UTC
TK = {"flight": "TK0999", "reg": "XX-ABC"}


@needs_node
def test_turnaround_at_the_airport():
    def one(label, text, **k):
        x, = tulkkaa({"label": label, "text": text, **TK, **k}); return x and (x["title"], x["sum"], x["maybe"])
    place = "Helsinki (EFHK)"
    assert one("27", "/270201/0110/EFHK/00460/+05/") == ("Apuvoimalaite käynnistettiin", [place, "01:10"], True)
    assert one("26", "/270201/0115/09000/EFHK/") == ("Saapuminen portille", [place, "01:15"], True)
    assert one("28", "/273101/0130/EFHK/") == ("Apuvoimalaite sammutettiin", [place, "01:30"], True)          # päivä on muodossa vvppkk: myös 31. kelpaa
    assert one("25", "/270201/0220/120/EFHK/")[:2] == ("Moottorit käynnistettiin", [place, "02:20"])
    assert one("31", "CDO/0201/0116")[:2] == ("Ovet avattu", ["matkustamon ovi", "01:16"]) and one("31", "LCC/0201/0200")[:2] == ("Ovet suljettu", ["ruuman ovi", "02:00"])
    assert one("31", "/270201/THY9XX/0212")[:2] == ("Ovet suljettu", ["kaikki ovet", "02:12"])
    assert one("26", "/270201/0115/EFHK") is not None and one("29", "0404") is None and one("27", "/270201/0110/09000/EFHK/") is None
    x, y = tulkkaa({"label": "27", "text": "/270201/0110/EFHK/460/  99/", **TK}, {"label": "26", "text": "/270201/0115/09000/EFHK/", "flight": "QQ0999"})
    assert x["more"] == [["Unknown field", "460 / 99"]] and "yksikkö ei tiedossa" in dict(y["rows"])["Polttoainetta jäljellä"]


@needs_node
def test_departure_and_arrival_fuel():
    msgs = [("QP", "EFHKLTFM03001200     /270201/0300/THY9XX/12003/70000/"), ("QQ", "EFHKLTFJ0315/270201/0315/0999/700/119/OT 0300/0700/"), ("QR", "LTFJEFHK0100/270201/0100/0999/126/600/10R/"),
            ("QS", "LTFMEFHK01100950  /270201/0112/MT/S/09500/ON 0105/0110/")]
    qp, qq, qr, qs, other = (dict(x["rows"]) for x in tulkkaa(*[{"label": a, "text": b, **TK} for a, b in msgs], {"label": "QP", "text": "EFHKESSA03000120", "flight": "QQ0999"}))
    assert (qp["Polttoainetta jäljellä"], qp["Koneen paino"]) == ("12,0 t", "70,0 t")          # kirjasto lukisi "1200" satoina: 120 000
    assert (qq["Polttoainetta jäljellä"], qq["Koneen paino"], qq["Lähti portilta"], qq["Arvioitu saapuminen"]) == ("11,9 t", "70,0 t", "03:00", "07:00")
    assert (qr["Polttoainetta jäljellä"], qr["Koneen paino"], qr["Laskukiitotie"]) == ("12,6 t", "60,0 t", "10R")
    assert qs["Polttoainetta jäljellä"] == "9,5 t" and "Koneen paino" not in qs
    assert "yksikkö ei tiedossa" in other.get("Polttoainetta jäljellä", "yksikkö ei tiedossa")


@needs_node
def test_climb_descent_and_missing_position():
    up, down, lost = ({"label": "23", "text": " /270201/0400/0999/36010/N 59.000/E 27.000/114/", **TK}, {"label": "24", "text": "/270201/0030/0999/32000/N 58.500/E 27.500/12500/0100/", **TK}, {"label": "16", "text": "/V/V/21000/0201/0021/11600/0256/", **TK})
    a, b, c = tulkkaa(up, down, lost)
    assert a["sum"][:2] == ["nousu päättyi 04:00", "36 010 ft"] and dict(a["rows"])["Polttoainetta jäljellä"] == "11,4 t"
    assert b["sum"][:3] == ["lasku alkoi 00:30", "Arvioitu saapuminen 01:00", "32 000 ft"]
    assert dict(c["rows"])["Sijainti"] == "kone ei ilmoittanut" and "21 000 ft" in c["sum"]
    p = tulkkaa(up, down, lost, expr="tkPos"); assert (p[0]["lat"], p[0]["lon"], p[0]["at"]) == (59, 27, 4 * 3600) and p[1]["alt"] == 32000 and p[2] is None


@needs_node
def test_crew_report_shows_no_names():
    t = "/270101/0210/LTFJ/0999/P/100000,TESTI/200000,KOE,3/,,3/CM1/     NO/NO,NO,NO/2220/0158/205/123 /,/,/   /"
    x, y = tulkkaa({"label": "33", "text": t, **TK}, {"label": "33", "text": "/270201/0356/0999/EFHK/", **TK})
    assert x["title"] == "Miehistön raportti" and dict(x["rows"])["Polttoainetta lähtiessä"] == "20,5 t" and dict(x["rows"])["Saapui portille"] == "01:58"
    assert not re.search("TESTI|KOE|100000|200000", json.dumps(x, ensure_ascii=False)) and y["sum"][-1] == "merkitystä ei tiedetä"


@needs_node
def test_boeing_737_reports_of_turkish():
    to = "TKOXX-ABC010227010000680023016002907000504400008800088100940094074074511912003400034100703069855560670670505007009"
    crz = "CRZ\r\n??????0101271200N300N5603700077560009055000\r\n086000861009100910630640021\r\n110011206176174545092094\r\n"
    a, b, bad, st, fls, no = tulkkaa({"text": to, "reg": "XX-NEW"}, {"text": crz}, {"text": to.replace("00680023", "01680023")}, {"text": "STRXX-ABC010201000040004000450150000000000000MAX0200060045000030025050"},
                                     {"text": "FLSXX-ABC0102014500500050004501506000000000000000000000000000NORMNORMFAILNORM030000000"}, {"text": "STRXX-ABC010201000040004000450150000000000000"})
    assert a["title"] == "Moottorien lentoonlähtöraportti" and a["sum"] == ["N1 88,0 / 88,1 %", "1 600 ft"] and dict(a["rows"])["Tunnus viestissä"] == "XX-ABC" and dict(a["rows"])["Koneen paino"] == "70,0 t"
    assert {e[0]: e[1:] for e in a["eng"]}["Polttoaineen kulutus"] == ["3 400 kg/h", "3 410 kg/h"] and bad is None
    assert b["title"] == "Moottorien matkalentoraportti" and dict(b["rows"])["Mach-luku"] == "0,775" and "Tunnus viestissä" not in dict(b["rows"]) and {e[0]: e[1:] for e in b["eng"]}["Polttoaineen kulutus"] == ["1 100 kg/h", "1 120 kg/h"]
    assert st["title"] == "Moottorien käynnistysraportti" and st["sum"] == ["01:00", "enintään 450 °C"] and no is None
    assert fls["sum"] == ["Laskeutuminen 01:45", "60,0 t"] and fls["more"] == [["Systems", "NORM × 3, FAIL × 1"]]


@needs_node
def test_pegasus_events_are_not_guessed():
    a, b = tulkkaa({"label": "24", "text": "PC0999/01JAN27 12:24:54,1224"}, {"label": "27", "text": "TOFB PC0999/01JAN27 12:32:06,160/TIFB 280"})
    assert a["title"] == "Yhtiön oma viesti" and a["sum"] == ["PC0999", "12:24", "merkitystä ei tiedetä"] and b["more"] == [["TOFB", "160"], ["TIFB", "280"]]


@needs_node
def test_more_position_reports():
    msgs = [{"label": "14", "text": "POS\r\n01022704000048.037000 59.20  27.00-150.0045.0 200"}, {"label": "17", "text": "POS020400/N 60.000/E 23.500/32000/A32000"}, {"label": "16", "text": "POSA1N59150E 26500,AAAAA  ,033600,319,BBBBB  ,040400,-57, 41, 280,830"},
            {"label": "18", "text": "POX,CZ0999,02JAN27,034000,ZGGG,EGKK, 59.200,  26.40,36000, 22800,  .85,-120.0,-150.0,  40.0,-57.00,023300,  120,", "t": DAY + 3 * 3600 + 40 * 60}, {"text": "PO70201270150 40000N 5930.0E02730.0 200000400"},
            {"label": "10", "text": "POS020300,N 59.500,E 29.500,0510,420000,,,38000,40000"}, {"label": "11", "text": "POS\r\nCAS 254,LAT N 59.200,LON E 27.200,ALT 39999,FOB 44000,UTC 041300,PD 245.0,WD 200.4,WS   45.1,TAT -27.1"}]
    r = [dict(x["rows"]) for x in tulkkaa(*msgs)]; fob = [x.get("Polttoainetta jäljellä") for x in r]
    assert fob == ["48,0 t", "14,5 t (32 000 lb)", "28,0 t", "22,8 t", None, "18,1 t (40 000 lb)", "20,0 t (44 000 lb)"]
    assert r[0]["Tuuli"] == "210° / 45 kt" and r[3]["Tuuli"] == "210° / 40 kt" and r[6]["Tuuli"] == "200° / 45 kt" and r[6]["Lämpötila"] == "-27,1 °C"
    assert r[2]["Edellinen reittipiste"] == "AAAAA 03:36" and r[2]["Seuraava reittipiste"] == "BBBBB 04:04" and r[2]["Mach-luku"] == "0,83"
    assert r[3]["Arvioitu saapuminen"] == "06:13" and "Koneen paino" not in r[5]
    p = tulkkaa(*msgs, expr="tkPos"); assert [(round(x["lat"], 3), round(x["lon"], 3), x["alt"]) for x in p] == [(59.2, 27, 37000), (60, 23.5, 32000), (59.15, 26.5, 31900), (59.2, 26.4, 36000), (59.5, 27.5, 40000), (59.5, 29.5, 38000), (59.2, 27.2, 39999)]


@needs_node
def test_wrong_aircraft_clock():
    t, x = DAY + 2 * 3600 + 22 * 60, "POX,CZ0999,31MAY26,001700,ZGGG,EDDF, 58.800,  26.30,38000, 22500,  .84,-140.0,-150.0,  48.0,-58.50,021200,  130,"
    a, b = tulkkaa({"label": "18", "text": x, "t": t}, {"label": "18", "text": x.replace("31MAY26,001700", "02JAN27,022150"), "t": t})
    assert a["sum"][-1] == "koneen kello väärässä" and "2026" in dict(a["rows"])["Koneen kello"] and dict(a["rows"])["Arvioitu saapuminen"] == "04:34" and "Aika viestissä" not in dict(a["rows"])
    assert "koneen kello väärässä" not in b["sum"] and "Koneen kello" not in dict(b["rows"])
    assert tulkkaa({"label": "18", "text": x, "t": t}, expr="(m => m.t - tkPosTime(m, tkPos(m)))") == [0]          # väärä kello ei saa tehdä paikasta vanhaa
    atc, = tulkkaa({"text": "ERROR insufficientResources\nUPLINK TIMESTAMP INDICATES FUTURE TIME", "atc": [{"l": "?", "v": []}, {"l": "?", "v": []}]})
    assert atc["sum"] == ["Virheilmoitus (insufficientResources)", "viestin aikaleima on koneen kellon mukaan tulevaisuudessa"]


@needs_node
def test_faults_and_plain_reports():
    rte = "RTE 1 02JAN27 0218 XXX-9999 CSN999 ZGGG/LFPG 3000-AAA-00A-00 R 1653 01JAN27\r\nFDE 34500000 A 0216 02JAN27\r\nMSG 3450000 A 0205 02JAN27 ER H PL\r\nDB MULTI-MODE RECEIVER (RIGHT)\r\nEOR\r\n"
    sf = "STABLE CRUISE REPORT\r\n\r\nAID:XX-999 DA:03/01    GMT:00:46    FNO:2711\r\nTAT:-26.5  SAT: -53.5  ALT: 32000   MACH:0.787    FCNT:   76\r\nGW:360000  FLT:0001-1\r\n\r\n            ENG L     ENG R\r\nN1           90.0      90.1\r\nN2           95.0      95.0\r\nEGT           620       615\r\nFF           5800      5700\r\n"
    multi = "344C14  02Jan2027 03:39:04 CRUISE   0\r\n314A02  02Jan2027 03:39:03 CRUISE   0\r\n"
    a, tail, b, e, c = tulkkaa({"text": rte}, {"part": True, "text": "…L\r\nDB MULTI-MODE RECEIVER (LEFT)\r\nEOR\r\n"}, {"text": sf}, {"text": "EICAS MSG REPORT\r\n\r\nAID:XX-999 DA:03/01/27\r\nTAT:  4.37 SAT: -0.3   ALT:   2100\r\n\r\nREASON:CTR R FUEL PUMP \r\n"}, {"text": multi})
    assert a["title"] == tail["title"] == "Vikailmoitus" and a["sum"] == ["Guangzhou → Paris", "Suunnistuslaitteet", "GPS- ja ILS-vastaanotin"] and tail["sum"] == ["GPS- ja ILS-vastaanotin"]
    assert b["title"] == "Moottorien matkalentoraportti" and b["sum"] == ["N1 90,0 / 90,1 %", "32 000 ft"] and len(b["eng"]) == 4 and not b["maybe"]
    assert e["title"] == "Koneen ilmoitus" and e["sum"][0] == "CTR R FUEL PUMP"
    assert c["title"] == "Koneen varoitus" and c["sum"][:2] == ["2 ilmoitusta", "ADS-B-lähetys ei toimi"] and [r[0] for r in c["rows"]] == ["344C14", "314A02"]


@needs_node
def test_gates_squitter_alternates_and_free_text():
    gates = "H1 MBB - #T1GC0000.0000\r\nGC(\r\nAI(\r\nBT999,,E,B2,,,1,06:20,\r\nRIGA\r\nAI)\r\nDI(\r\nBT998,,B,B16,07:15,\r\nBERLIN,\r\nBT997,,B,B9,07:40,\r\nTAL"
    g, sq, alt, free, wx = tulkkaa({"label": "HX", "text": gates}, {"label": "SQ", "text": "02XSHELEFHK06019N02457EV136975/"}, {"text": "ALT/WRLTFJ.EETN.EFHK/SP0000"}, {"label": "81", "text": "FTR\r\nTEST TEXT\r\n\r\n"}, {"label": "5U", "text": "EPWA EFHK-FS"})
    assert g["sum"] == ["BT999 → Riga", "portti B2", "2 jatkolentoa"] and g["more"] == [["BT998 Berlin", "07:15 · portti B16"], ["BT997", "07:40 · portti B9"]]          # katkennut kaupungin nimi jätetään pois
    assert sq["sum"] == ["Helsinki (EFHK)", "VDL2 136,975 MHz"] and sq["more"] == [["Network", "SITA"]]
    assert alt["title"] == "Varakenttien tietojen pyyntö" and alt["sum"][0].endswith("Tallinn, Helsinki") and free["sum"] == ["TEST TEXT"] and wx["sum"] == ["Warsaw, Helsinki"]


@needs_node
def test_incomplete_report_keeps_route():
    x, ss = tulkkaa({"part": True, "text": A02.split("/T1")[0] + " … 0000,0000/X50000,0000/X60280,E0240,N600,038,254,N030,0800/X70280,E0240,N600,038,253,N043,XXXX,/"}, {"part": True, "text": "SS0340F_ 63\r\nX-9999  CKK999ZUCKEDDF020127034421ER\r\n30400032001834-2730000003000BSM00000A00\r\n  65901856 2501020127 034413\r\n".replace("30400032001", "30432001")})
    assert x["sum"][0] == "Rovaniemi → Helsinki" and dict(x["rows"])["Tuuli"] == "254° / 38 kt" and x["title"] == "Matkalennon suoritusarvot"
    assert ss["sum"] == ["Chongqing → Frankfurt am Main", "32 001 ft"] and dict(ss["rows"])["Mach-luku"] == "0,834"


def test_ajet_and_old_browsers():
    d = json.loads((STATIC / "vendor" / "acars" / "airlines.json").read_text("utf-8")); assert d["iata"]["VF"] == "AJet" and d["icao"]["TKJ"] == "AJet"
    for f in (STATIC / "js").glob("*.js"):
        assert "(?<" not in f.read_text("utf-8"), f.name          # Safari ennen versiota 16.4 ei tunne lookbehindia: koko skripti jäisi lataamatta


def test_c_code_multiplies_in_double():
    s = (Path(__file__).resolve().parents[1] / "tools" / "hfdec" / "hfdec.c").read_text("utf-8"); assert "nz += (double)z * z;" in s and "pw += re * re" not in s          # CodeQL-varoitus 24
