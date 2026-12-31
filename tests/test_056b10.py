"""0.56.0b10: ATR 42/72:n vikaraportit ja hälytykset selkokielellä. Näytteiden lento, päivä ja ajat ovat keksittyjä."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from bmmonitor import acars

JS = (Path(acars.__file__).parent / "static" / "js" / "23-tulkki.js").read_text("utf-8")
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
ICE = ("A24/ATR7250024,1,1/A1INSTANT,FLIGHT,CMC,REPORT/B1DATE,GMT,FLT/B2JAN05,1012,0007/C1/C210.07.24,MC/C310.07.24,ANTI,ICING/C4ICE,DETECTED/C5MFC1B.2B.1UA1.2."
       "/C6ICE,DETECTED,WHILE/C7D.ICE,SYSTEM,IS,OFF/")


def atr(text: str):
    ata, a = JS.index("const TK_ATA"), JS.index("const TK_CAP")
    code = ("const T=(s,p)=>Object.entries(p||{}).reduce((x,[k,v])=>x.replace('{'+k+'}',v),s),tkClock=v=>'t'+v;" + JS[ata:JS.index("};", ata) + 2] + "\n"
            + JS[a:JS.index("// pitkä viesti näytetään lyhennettynä")] + f"\nconsole.log(JSON.stringify(tkAtr({json.dumps(text)})))")
    r = subprocess.run(["node", "-"], input=code, capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_alert_in_flight():
    x = atr(ICE)
    assert x["title"] == "Koneen varoitus" and x["sum"] == ["Jäänesto", "Jäätä havaittu, kun jäänpoisto on pois päältä", f"t{10 * 3600 + 7 * 60 + 24}"]
    assert dict(x["rows"]) == {
        "Koneen tyyppi": "ATR 72-500", "Lento": "0007", "Hälytyksen aika": "t36444", "Varoitusvalo": "Master Caution (keltainen huomiovalo)", "Järjestelmä": "Jäänesto (ANTI ICING)",
        "Varoitus": "Jäätä havaittu (ICE DETECTED)", "Selitys": "Jäätä havaittu, kun jäänpoisto on pois päältä (ICE DETECTED WHILE D.ICE SYSTEM IS OFF)", "Ilmoittava tietokone": "MFC 1B, 2B", "Raportin aika": "t36720"}


@needs_node
def test_several_faults_and_unknown_texts():
    x = atr("A22/ATR4260022,1,1/A1FLIGHT,CMC,REPORT/B1DATE,GMT,FLT/B2JAN05,1112,0008/C1/C210.07.24,MW/C310.07.24,ENG,1/C4OIL,LOW,PRESS/C5MFC1A./C6SOMETHING,NEW/C7/C811.00.00,MC/C911.00.00,LOWER,PANEL/C10ABC,DEF/")
    rows = [r for r in x["rows"] if r[0] != "Koneen tyyppi"]
    assert x["title"] == "Lennon vikaraportti" and x["sum"] == ["Moottorit", "SOMETHING NEW", "yhteensä 2 vikaa"]
    assert ["", "Vika 2"] in rows and ["Järjestelmä", "Moottorit (ENG 1)"] in rows and ["Järjestelmä", "LOWER PANEL"] in rows and ["Varoitus", "ABC DEF"] in rows and ["Varoitusvalo", "Master Warning (punainen varoitusvalo)"] in rows


@needs_node
def test_other_reports_and_other_messages():
    assert atr("A15/ATR7250015,1,1/A1G,METER,REPORT/C1123/") == {"title": "Koneen tekninen raportti", "sum": ["ATR 72-500"], "rows": [], "eng": [], "more": []}
    x = atr("A22/ATR7250022,1,1/A1FLIGHT,CMC,REPORT/B1DATE,GMT,FLT/B2JAN05,1112,0008/")
    assert x["sum"] == ["ATR 72-500", "t40320"] and x["title"] == "Lennon vikaraportti"
    for t in ("", "MOI", "A24/A3500024,1,1/A1X/", "A24/ATR72", ICE.replace("A24/", "ZZ/")):
        assert atr(t) is None
    assert atr("A24/ATR7250024,1,1/")["sum"] == ["ATR 72-500"]


def test_used_before_the_library_is_loaded():
    f = JS[JS.index("function tulkkaa"):]
    assert f.index("tkAtr(") < f.index("tkState !== 2")


def test_row_labels_are_translated():
    """Taulukon otsikot käännetään vasta map-kutsussa, joten tavallinen T("…")-vahti ei näe niitä (Varoitus puuttui 0.56.0b9:stä)."""
    en = (Path(acars.__file__).parent / "static" / "i18n.js").read_text("utf-8")
    labels = set(re.findall(r'\["([A-ZÅÄÖ][a-zåäö]+(?: [a-zåäö]+)*)", ', JS)) | set(re.findall(r'\[\w+ \? "([^"]+)" : "([^"]+)", ', JS)[0])
    assert {"Varoitus", "Selitys", "Järjestelmä", "Raportin aika"} <= labels
    assert [x for x in sorted(labels - {"Reported event", "Message type", "Code"}) if f'"{x}":' not in en] == []          # nämä ovat kohdassa Muut tiedot (englanniksi)


def fault(*texts):
    code = ("const T=(s,p)=>s,tkClock=v=>'t'+v;" + JS[JS.index("const TK_ATA"):JS.index("// Airbusin huoltojärjestelmän viesti (A350)")]
            + f"\nconsole.log(JSON.stringify({json.dumps(texts)}.map(text=>tkFault({{text}}))))")
    r = subprocess.run(["node", "-"], input=code, capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_a220_cockpit_messages():
    adsb, ice, unknown, info = fault("344C12  05Jan2027 10:00:05 CRUISE   0", "308A01  05Jan2027 10:00:06 CLIMB   0", "242C77 05Jan2027 10:00:07 DESCENT 0", "301N19 05Jan2027 10:00:07 DESCENT 0")
    assert adsb["title"] == "Koneen varoitus" and adsb["sum"] == ["ADS-B-lähetys 1 ei toimi", "matkalennolla", "t36005"] and not adsb["maybe"]
    assert dict(adsb["rows"]) == {"Viesti ohjaamossa": "ADS-B-lähetys 1 ei toimi (ADS-B 1 OUT FAIL)", "Taso": "Huomio (keltainen)", "Järjestelmä": "Suunnistuslaitteet (ATA 34-40)", "Viestin koodi": "344C12",
                                  "Lennon vaihe": "matkalennolla", "Kellonaika": "t36005"}
    assert ice["title"] == "Koneen ilmoitus" and ice["sum"][0] == "Jäätä havaittu, jäänesto toimii" and ice["maybe"]                # koodin nimi on päätelty
    assert unknown["title"] == "Koneen varoitus" and unknown["sum"][0] == "Sähköjärjestelmä" and "Viesti ohjaamossa" not in dict(unknown["rows"])
    assert info["title"] == "Koneen ilmoitus" and dict(info["rows"])["Taso"] == "Lisätieto"
    assert fault("344X12 05Jan2027 10:00:05 CRUISE 0", "344C1 05Jan2027 10:00:05 CRUISE 0", "344C12") == [None, None, None]
