"""0.59.0b1: myöhässä lähetetyt sijainnit, Air Chinan, Turkishin ja Jettimen viestit, lentoonlähtöraportti yhtenä rivinä ja suoritusarvojen loppuosa. Tunnukset ja luvut keksittyjä, rakenne kuten oikeissa viesteissä."""
import json

from test_058b3 import A02, STATIC, needs_node, tulkkaa

DAY = 1798761600          # 1.1.2027 00.00 UTC
POS10 = "POS012015, N 5950,E 2550,---,280,20515,  65,35000, 480,-286,-574,7"
TKO = "TKO106X-XABC010110200025N0300350032048002900000090009000940094172071012013031003080656555590720680280380300360030040030043331403"


def crc(s):
    """Viestin lopun tarkiste: CRC-16/X-25, heksanumerot takaperin."""
    c = 0xFFFF
    for b in s.encode():
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ 0x8408 if c & 1 else c >> 1
    return s + f"{c ^ 0xFFFF:04X}"[::-1]


@needs_node
def test_late_position():
    old, now, h1 = {"label": "16", "text": "/N 59.500/E 29.500/02900/0101/1209/08000/1210/", "flight": "TK0999"}, {"label": "16", "text": "/N 59.500/E 29.500/02900/0101/1359/08000/1410/"}, {"text": crc("POSN60100E025000,AAAAA,135900,118,BBBBB,140300,CCCCC,M21,20032,80")}
    t = DAY + 14 * 3600
    assert tulkkaa(*[{**m, "t": t} for m in (old, now, h1)], expr="(m => m.t - tkPosTime(m, tkPos(m)))") == [111 * 60, 0, 0]          # alle minuutin ero on lähetysviivettä
    assert tulkkaa({"t": DAY + 120, "text": crc(h1["text"][:-4].replace("135900", "235800"))}, expr="(m => m.t - tkPosTime(m, tkPos(m)))") == [240]          # vuorokausi vaihtui välissä
    assert tulkkaa({"t": t, "text": crc(h1["text"][:-4].replace("135900", "140300"))}, expr="(m => m.t - tkPosTime(m, tkPos(m)))") == [0]          # koneen kello edellä: aika ei mene tulevaisuuteen
    assert tulkkaa({**h1, "t": t}, expr="(m => tkPos(m).at)") == [13 * 3600 + 59 * 60]
    a, b = tulkkaa({**old, "t": t}, {**now, "t": t})
    assert a["sum"][0] == "mitattu 12:09" and not any("mitattu" in s for s in b["sum"])
    assert dict(a["rows"])["Polttoainetta jäljellä"] == "8,0 t" and "yksikkö ei tiedossa" in dict(b["rows"])["Polttoainetta jäljellä"]


@needs_node
def test_position_with_speed_and_temperatures():
    x, bad = tulkkaa({"label": "10", "text": POS10}, {"label": "10", "text": POS10.replace("-286", "-486")})
    r = dict(x["rows"])
    assert (r["Sijainti"], r["Korkeus"], r["Mittarinopeus"], r["Tuuli"]) == ("59,500 N, 25,500 E", "35 000 ft", "280 kt", "205° / 65 kt")
    assert (r["Ulkolämpötila"], r["Lämpötila anturissa"], r["Polttoainetta jäljellä"]) == ("-57,4 °C", "-28,6 °C", "48,0 t")
    assert "Mittarinopeus" not in dict(bad["rows"])          # lämpötilat eivät sovi nopeuteen: kenttiä ei arvata
    p, = tulkkaa({"label": "10", "text": POS10}, expr="tkPos"); assert (p["lat"], p["lon"], p["alt"], p["at"]) == (59.5, 25.5, 35000, (20 * 60 + 15) * 60)
    m, n = tulkkaa({}, {}, expr="(m => [tkMach(297, 33000), tkMach(250, 10000), tkMach(260, 39000)].map(v => +v.toFixed(3)))"); assert m == n and abs(m[0] - .833) < .005 and abs(m[1] - .452) < .005 and abs(m[2] - .84) < .02


@needs_node
def test_boeing_787_reports():
    wx, ss = tulkkaa({"text": "SB0122BA_X-1234  EFHKZBAA999\r\n 59500 0255002150 35003-574205065098YY,020031"},
                     {"text": "SS0340C_154\r\nX-1234  CCA999EFHKZBAA010127120000ER\r\n28035000816-2862001053000BCG00A00A\r\n800000000 270010127 120000"})
    assert wx["sum"][1].startswith("205° / 65 kt · -57")
    assert dict(wx["rows"])["Tuuli"] == "205° / 65 kt" and wx["more"] == []
    r = dict(ss["rows"]); assert r["Mach-luku"] == "0,816" and r["Koneen paino"] == "200,1 t" and r["Lämpötila anturissa"] == "-28,6 °C" and ss["maybe"]


@needs_node
def test_takeoff_report_on_one_line():
    x, bad = tulkkaa({"text": TKO, "reg": "XX-NEW"}, {"text": TKO.replace("0025N030", "0125N030")})
    r, e = dict(x["rows"]), {i[0]: i[1:] for i in x["eng"]}
    assert x["title"] == "Moottorien lentoonlähtöraportti" and x["sum"] == ["N1 90,0 / 90,0 %", "3 500 ft"] and x["maybe"]
    assert (r["Tunnus viestissä"], r["Mittausaika"], r["Ulkolämpötila"], r["Koneen paino"]) == ("X-XABC", "10:20", "-3 °C", "48,0 t")
    assert e["Polttoaineen kulutus"] == ["3 100 kg/h", "3 080 kg/h"] and e["Pakokaasun lämpötila"] == ["720 °C", "710 °C"]
    assert bad is None


@needs_node
def test_arrival_and_progress():
    a, b, no, prg, jt = tulkkaa({"label": "27", "text": "/270101/1222/EFHK/", "flight": "TK0999"}, {"label": "26", "text": "/270101/1225/08000/EFHK/", "flight": "TK0999"}, {"label": "27", "text": "/270101/1222/QQQQ/"},
                                {"text": crc("PRG/FNFIN99X/DTEFHK,15O,60,120000,29"), "flight": "JP0999"}, {"label": "16", "text": "120000,14000,1330, 100,MMMM.MMM MMMM.MMM", "flight": "JP0999"})
    assert a["title"] == b["title"] == "Saapumistiedot" and a["maybe"] and a["sum"] == ["Helsinki (EFHK)", "12:22"] and dict(b["rows"])["Polttoainetta jäljellä"] == "8,0 t" and no is None
    r = dict(prg["rows"]); assert r["Lento"] == "FIN99X" and r["Laskukiitotie"] == "15" and r["Polttoainetta perillä"] == "2,7 t (6 000 lb)"
    r = dict(jt["rows"]); assert r["Polttoainetta jäljellä"] == "4,5 t (10 000 lb)" and r["Sijainti"] == "kone ei ilmoittanut"


@needs_node
def test_performance_report_on_request_and_tail():
    tail = "/X60280,E0240,N600,038,254,N030,0800/X70280,E0240,N600,038,253,N043,XXXX,/"
    low = A02.replace("/C106,07201,5000,", "/C171,00000,8100,") + tail
    cruise, req, part, other = tulkkaa({"text": A02 + tail}, {"text": low}, {"part": True, "text": "…,1200/X70700,E0240,N600,030,225,N170,0300,/"}, {"part": True, "text": "…ABC/X70699 TEXT"})
    assert cruise["title"] == "Matkalennon suoritusarvot" and req["title"] == "Lennon suoritusarvot"
    assert dict(req["rows"])["Sijainti"] == "≈ 60,0 N, 24,0 E" and dict(req["rows"])["Tuuli"] == "254° / 38 kt"
    assert part["title"] == "Lennon suoritusarvot" and part["sum"] == ["≈ 60,0 N, 24,0 E", "225° / 30 kt"] and part["maybe"] and other is None
    assert tulkkaa({"text": low}, expr="tkPos") == [None]          # paikka 0,1 asteen tarkkuudella: ei kartalle


@needs_node
def test_cleared_fault_without_start():
    x, = tulkkaa({"text": "MM1202000101ACA\n12002903  111222\n"})
    assert x["rows"] == [["Koodi 111-222", "poistui 12:00"]]


def test_jettime_has_its_own_code():
    d = json.loads((STATIC / "vendor" / "acars" / "airlines.json").read_text("utf-8"))
    assert d["iata"]["JP"] == "Jettime" and d["icao"]["JTD"] == "Jettime" and d["icao"]["ADR"] == "Adria Airways"


def test_map_uses_the_time_of_the_position():
    s = (STATIC / "js" / "24-viestikoneet.js").read_text("utf-8"); assert "t: tkPosTime(m, p)" in s and "{...p, t: m.t}" not in s
