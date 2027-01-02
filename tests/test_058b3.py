"""0.58.0b3: koko tulkki oikealla kirjastolla – luvut ja yksiköt, suoritusarvot, Airbusin viat, yhteyden tila, Embraerin ilmoitukset ja A330:n säähavainto. Tunnukset ja luvut keksittyjä, rakenne kuten oikeissa viesteissä."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "bmmonitor" / "static"
TULKKI, FORMATS, COMPANY = ((STATIC / "js" / f).read_text("utf-8") for f in ("23-tulkki.js", "26-viestimuodot.js", "29-yhtioviestit.js"))
FORMATS += "\n" + COMPANY
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
A02 = ("A02/A32002,1,1/CCOH-LXX,JAN01,164038,EFRO,EFHK,0001/C106,07201,5000,42,0010,0,0100,42,X/CEN341,37006,259,799,6331,320,C31091/CNN341,37026,259,801,6332,320"
       "/EC123456,01479,10065,00909,73,32,31/EE123465,54466,12288,29492,73/N10839,0839,0919,6120,1251,XXXXX/N20841,0839,0921,6150,1253,06277/S1XXXXX,0543,1242,4138,XXXX,015,N00"
       "/S212688,0547,1254,4172,4030,013,N00/T1100,095,027,41,051,04809,0222/T2100,093,020,43,066,04841,0165/")
FDE = "FDE1702380101ACA\n17003814301   0   0\n17003814308   0   0\n17013804296   0   0\n17021405301   0   0\n17021405308   0   0\n17030615310   0   0\n170"
WX81 = "281018900101010066248\r\nR81/A33081,1,1\r\n/WX02EN01EFHKLTFM\r\nN60180E02448017280397M0352070170XXXX2400ZOA-P\r\n"


def tulkkaa(*msgs, expr="tulkkaa"):
    """Ajaa koko tulkin selaimen ulkopuolella: kirjasto, kenttien nimet ja molemmat tiedostot."""
    pre = ("const T=(s,p)=>Object.entries(p||{}).reduce((x,[k,v])=>x.replace('{'+k+'}',v),s),LOC=()=>'fi',dec=s=>String(s).replace('.',','),covHome=()=>null,kmFrom=()=>0,now=()=>1798824000,S={config:{acars:{}}},TAB='';"
           "const hmTime=t=>new Date(t*1000).toTimeString().slice(0,5);const document={};const window={};")
    run = ("const fs=require('fs');const A=new Function(fs.readFileSync(" + json.dumps(str(STATIC / "vendor" / "acars" / "acars-decoder.js")) + ",'utf8')+';return AcarsDecoder')();"
           "tkDec=new A.MessageDecoder();tkPlaces=JSON.parse(fs.readFileSync(" + json.dumps(str(STATIC / "vendor" / "acars" / "airports.json")) + ",'utf8'));tkState=2;"
           f"console.log(JSON.stringify({json.dumps([{'id': i, 't': 1798824000 + i, 'label': 'H1', 'hex': '', 'flight': '', 'reg': '', **m} for i, m in enumerate(msgs)])}.map(m => {expr}(m))))")
    src = TULKKI[:TULKKI.index('$("acBody").addEventListener')]
    r = subprocess.run(["node", "-"], input=pre + src + "\n" + FORMATS + "\n" + run, capture_output=True, encoding="utf-8", timeout=60, env={**os.environ, "TZ": "UTC"})
    assert r.returncode == 0, r.stderr[:2000]
    return json.loads(r.stdout)


@needs_node
def test_cruise_performance_report():
    x, = tulkkaa({"text": A02})
    rows, eng = dict(x["rows"]), {e[0]: e[1:] for e in x["eng"]}
    assert x["title"] == "Matkalennon suoritusarvot" and x["sum"] == ["Rovaniemi → Helsinki", "N1 83,9 / 84,1 %", "37 006 ft"]
    assert rows["Korkeus"] == "37 006 ft / 37 026 ft" and rows["Koneen paino"] == "63,3 t" and rows["Mittausaika"] == "16:40" and rows["Mach-luku"] == "0,799 / 0,801"
    assert eng["Sarjanumero"] == ["123456", "123465"] and eng["Pakokaasun lämpötila"] == ["612,0 °C", "615,0 °C"] and eng["Polttoaineen kulutus"][0].endswith("251 kg/h")
    more = " ".join(v for _, v in x["more"])
    assert "01479" in more and "01 479" not in more and "5 000" not in more          # laskurit ja koodit ilman tuhaterotinta
    assert tulkkaa({"text": A02}, expr="tkPos") == [None]          # paikka 0,1 asteen tarkkuudella ja vanha: ei kartalle


@needs_node
def test_numbers_and_fuel():
    num = tulkkaa(*[{"text": v} for v in ("37006", "-1200", "0.4465", "01479", "461F5A", "1234567", "999")], expr="(m => tkNum(m.text))")
    assert num == ["37 006", "-1 200", "0,4465", "01479", "461F5A", "1 234 567", "999"]
    pos = "POSN61000E025000,N61200E025000,165724,169,LUSEP,165847,NAPUN,M29,18527,712CA5"
    fob = "Polttoainetta jäljellä"
    own, other, lab = tulkkaa({"text": pos, "flight": "AY0999", "reg": "OH-LXX"}, {"text": pos, "flight": "XX0999", "reg": "XX-ABC"}, {"label": "38", "text": "/AY0999/010127/E 24.499/N 60.057/11914/LUTAL  /      /- 18/19374/ 31\r\n/535/"})
    for x in (own, other):
        assert not re.search(r"\d\d :", json.dumps(x, ensure_ascii=False))          # ennen kellonaika näkyi muodossa "17 :33:49"
    assert dict(own["rows"])[fob].startswith("3,2 t") and dict(other["rows"])[fob] == "7 100 (yksikkö ei tiedossa)" and dict(own["rows"])["Tuuli"] == "185° / 27 kt" and dict(own["rows"])["Lentoreitti"] == "(61,333 N, 25,000 E) 16:57 → LUSEP 16:58 → NAPUN"
    r = dict(lab["rows"])
    assert r[fob] == "53,5 t" and r["Seuraava reittipiste"] == "LUTAL" and r["Tuuli"] == "194° / 31 kt"


@needs_node
def test_airbus_faults():
    w, ads, mt, ant, ice, ack = tulkkaa(
        {"text": ".1/WRN/WN2701011735  345800506NAV GPS 1 FAULT"}, {"text": ".1/WRN/WN2701011734  345204506NAV ADS-B RPTG 2 FAULT"}, {"text": ".1/WRN/WN2701011729  732102006MAINTENANCE STATUS      EEC 2B"},
        {"text": "FLR/FR27010117020034361606GPS ANTENNA2(43RT2)/    COAX CABLE/MMR2(40RT2)/IDMMR 2\r"}, {"text": "FLR/FR27010117020030811606ICE DET 1(1DA1)/IDECAM 1\r"},
        {"text": "ACK/A33000,1,1\r\n17AUG46,165254,LSW?6.\r\nREPORT REQUEST ACKNOWLEDGE\r\n:"})
    assert w["title"] == "Koneen varoitus" and w["sum"] == ["Suunnistuslaitteet", "GPS-vastaanotin 1 ei toimi", "17:35"]
    assert ads["sum"][1] == "ADS-B-lähetys 2 ei toimi" and "NAV ADS-B RPTG 2 FAULT" in dict(ads["rows"])["Varoitus"]
    assert mt["title"] == "Koneen ilmoitus" and mt["sum"][1] == "huoltotarve: EEC 2B"          # huoltotieto ei ole varoitus ohjaajille
    assert ant["sum"][1] == "GPS-antenni (GPS ANTENNA2)" and dict(ant["rows"])["Vian huomasi"] == "MMR 2" and "COAX CABLE / MMR2" in dict(ant["rows"])["Vian kuvaus"]
    assert ice["sum"][1].startswith("jäänilmaisin") and ack["ack"] and ack["sum"] == ["Raporttipyyntö: vastaanotettu"]


@needs_node
def test_link_state_and_embraer_codes():
    a, b, no = tulkkaa({"label": "SA", "text": "0LS170440V"}, {"label": "SA", "text": "0EV120000V2S/"}, {"label": "SA", "text": "0LS990440V"})
    assert a["title"] == "Tietoyhteyden tila" and a["sum"] == ["satelliitti: yhteys katkesi", "17:04", "käytössä VHF (ACARS)"] and b["sum"][0] == "VHF (ACARS): yhteys avattu" and not (no and no["title"] == "Tietoyhteyden tila" and "satelliitti" in no["sum"][0])
    f, m = tulkkaa({"text": FDE}, {"text": "MM1707260101ACA\n17060215 1282826\n17060505 1282826\n"})
    r = dict(f["rows"])
    assert f["title"] == "Ohjaamon ilmoitukset" and f["maybe"] and f["sum"] == ["4 ilmoitusta", "voimassa 1", "17:02"]
    assert r == {"Koodi 301": "17:00–17:02", "Koodi 308": "17:00–17:02", "Koodi 296": "poistui 17:01", "Koodi 310": "17:03–"}
    assert m["title"] == "Vikaluettelo" and m["sum"] == ["1 ilmoitus", "17:07"] and m["rows"] == [["Koodi 128-2826", "17:06"]]          # alku ja loppu samalla minuutilla: aika kerran


@needs_node
def test_a330_weather():
    x, = tulkkaa({"text": WX81}); pos, = tulkkaa({"text": WX81}, expr="tkPos")
    assert x["title"] == "Säätiedot" and x["sum"] == ["Helsinki → Istanbul", "1 havainto"] and x["maybe"]
    assert dict(x["rows"])["Tuuli"].endswith("3 970 ft · 60,300 N, 24,800 E · 207° / 17 kt · -3,5 °C")
    assert pos == {"lat": 60.3, "lon": 24.8, "alt": 3970, "track": None, "at": 62880}


@needs_node
def test_route_without_a_first_point():
    a, b = tulkkaa({"text": "@17:06:55 > (60.1 N, 24.5 E) > OBUPU"}, {"text": "HK902@17:06:55 > OBUPU"}, expr="(m => tkNice('ROUTE', m.text))")
    assert a == "17:06 → (60,1 N, 24,5 E) → OBUPU" and b == "HK902 17:06 → OBUPU"


def test_new_texts_are_translated():
    en = (STATIC / "i18n.js").read_text("utf-8")
    for s in ("Nokan suunta", "GPS-antenni", "jäänilmaisin", "GPS- ja ILS-vastaanotin", "transponderi", "satelliitti", "yhteys katkesi", "yhteys avattu", "ei tietoja", "huoltotarve: {n}", "GPS-vastaanotin {n} ei toimi", "ADS-B-lähetys 2 ei toimi",
              "Raporttipyyntö", "voimassa {n}", "kaikki poistuneet", "Koodi {n}", "yksikkö ei tiedossa", "käytössä {n}", "1 havainto", "{n} havaintoa", "Tietoyhteyden tila", "Viesti ohjaamossa"):
        assert f'"{s}":' in en, s
