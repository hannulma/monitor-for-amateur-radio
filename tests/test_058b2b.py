"""0.58.0b2: lentokoneiden viestien lajit – käyttäjä valitsee, mitä kartalla ja luettelossa näkyy."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from bmmonitor.acars import KINDS, normalize_acars
from bmmonitor.adsb import DEFAULT_ADSB, normalize_adsb

STATIC = Path(__file__).resolve().parents[1] / "bmmonitor" / "static"
KINDS_JS, HELP, TULKKI, FORMATS, VALV = ((STATIC / "js" / f).read_text("utf-8") for f in ("28-viestilajit.js", "27-viestiapu.js", "23-tulkki.js", "26-viestimuodot.js", "02-valvonta.js"))
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node puuttuu")
TABLE = KINDS_JS[KINDS_JS.index("const TK_KINDS"):KINDS_JS.index("let tkKindBy")]


def js(expr, extra=""):
    pre = ("const T=s=>s,LOC=()=>'fi',tkState=2,tkKey=m=>m.id,S={config:{acars:{hide:[]}}},C={msg_hide:['ack']},adsbCfg=()=>C;" + TULKKI[TULKKI.index("function tkReadable("):TULKKI.index("function tkCut(")]
           + KINDS_JS[KINDS_JS.index("const TK_KINDS"):KINDS_JS.index("const acKindName")] + VALV[VALV.index("const acSame"):VALV.index("function renderAcars")].replace("TK_ROUTE.test(m.text)", "false")
           + HELP[HELP.index("function acBarRows("):HELP.index("function acBar()")] + "const tulkkaa=m=>m.x||null;" + extra)
    r = subprocess.run(["node", "-"], input=pre + f"console.log(JSON.stringify({expr}))", capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_every_title_has_a_kind():
    table = js("TK_KINDS")
    assert tuple(table) == KINDS and len(table) == 9
    known = [t for v in table.values() for t in v[1]]
    assert len(known) == len(set(known))
    titles = set(re.findall(r': "([^"]+)"', TULKKI[TULKKI.index("const TK_TITLE"):TULKKI.index("const TK_EVENT")]))
    titles |= set(re.findall(r'title: T\("([^"]+)"', TULKKI + FORMATS)) | set(re.findall(r'"([^"]+)"', re.search(r"const TK_MOVE = .*", TULKKI)[0] + re.search(r"const TK_ATR = .*", TULKKI)[0]))
    titles |= {"Vikailmoitus", "Koneen varoitus", "Koneen ilmoitus", "Huoltojärjestelmän viesti", "Lennonjohto koneelle", "Kone lennonjohdolle", "Lennon yhteenveto"}
    assert len(titles) > 70 and titles - set(known) == set()


@needs_node
def test_translated_titles_do_not_mix_kinds():
    """Laji luetaan käännetystä otsikosta: sama käännös ei saa kuulua kahteen lajiin millään kielellä."""
    pairs = [(t, k) for k, v in js("TK_KINDS").items() for t in v[1]]
    en = dict(re.findall(r'"((?:[^"\\]|\\.)*)": "((?:[^"\\]|\\.)*)"', (STATIC / "i18n.js").read_text("utf-8")))
    assert not [t for t, _ in pairs if t not in en] and not [v[0] for v in js("TK_KINDS").values() if v[0] not in en]
    for lang in ("en", "de", "es", "fr", "it", "sv", "nb", "da", "is"):
        tr = {} if lang == "en" else dict(re.findall(r'"((?:[^"\\]|\\.)*)": "((?:[^"\\]|\\.)*)"', (STATIC / f"i18n.{lang}.js").read_text("utf-8")))
        by = {}
        for t, k in pairs:
            by.setdefault(tr.get(en[t], en[t]), set()).add(k)
        assert {t: k for t, k in by.items() if len(k) > 1} == {}, lang


@needs_node
def test_kind_of_a_message():
    x = lambda title, **k: {"title": title, "sum": ["a"], "rows": [], "eng": [], **k}
    msgs = [{"text": "A", "x": x("Sijaintiraportti")}, {"text": "A", "x": x("Koneen kuittaus", ack=True)}, {"text": "A", "x": x("Pyyntö: Säätiedot")}, {"text": "A", "x": x("Vastaus: Säätiedot")}, {"text": "A", "x": x("Some New Report")},
            {"text": "PLEASE CALL THE GATE WHEN READY", "atc": None}, {"text": "METAR EFHK 011650Z 20010KT CAVOK NOSIG"}, {"text": "#DFB1234/5678 99"}, {"text": "PLEASE CALL THE GATE", "part": True}, {"text": "", "atc": [1]}, {"text": " "}, {"text": "", "link": {}}]
    assert js(f"{json.dumps([{'id': str(i), **m} for i, m in enumerate(msgs)])}.map(tkKind)") == ["pos", "ack", "wx", "ack", "other", "text", "wx", "other", "other", "atc", "ack", "ack"]


@needs_node
def test_map_rows_follow_the_choice():
    x = lambda title, **k: {"title": title, "sum": ["a"], "rows": [], "eng": [], **k}
    m = lambda i, **k: {"id": str(i), "t": 100 - i, "hex": "461F99", "label": "H1", "text": f"X{i}", **k}
    rows = [m(0, x=x("Koneen kuittaus", ack=True)), m(1, x=x("Sijaintiraportti")), m(2, x=x("Sijaintiraportti"), text="X1"), m(3, part=True), m(4, part=True, x=x("Moottoriraportti")), m(5, x=x("Vikailmoitus")), m(6)]
    pick = lambda hide, n=3: js(f"acBarRows({json.dumps(rows)},{n}).map(r=>+r.id)", f"C.msg_hide={json.dumps(hide)};")
    assert pick(["ack"]) == [1, 4, 5] and pick(["ack"], 1) == [1] and pick([]) == [0, 1, 4]          # toistettu viesti kerran, vajaa vain tulkittuna
    assert pick(["pos", "ack", "tech"]) == [5, 6] and pick(list(KINDS)) == []


def test_settings():
    assert DEFAULT_ADSB["msg_hide"] == ["ack"] and normalize_adsb({}, {"msg_rows": 1})["msg_hide"] == ["ack"]          # vanhat asetukset: kuittaukset piilossa kartalta
    assert normalize_adsb({"msg_hide": ["other", "pos", "x", "pos"]}, {})["msg_hide"] == ["pos", "other"] and normalize_adsb({"msg_hide": []}, {})["msg_hide"] == []
    assert normalize_acars({}, {"enabled": True})["hide"] == [] and normalize_acars({"hide": ["tech"]}, {})["hide"] == ["tech"] and normalize_acars({"hide": "tech"}, {})["hide"] == []
    assert normalize_acars({"text_only": False}, {"hide": ["ack"]})["hide"] == ["ack"]


def test_page():
    html, css = (STATIC / "index.html").read_text("utf-8"), (STATIC / "app.css").read_text("utf-8")
    for w in ("map", "list"):
        assert f'data-kinds="{w}"' in html and f'data-kindpanel="{w}"' in html
    assert html.index('id="covMsgs"') < html.index('data-kinds="map"') < html.index('id="covMsgRows"')          # valinta kentässä itsessään: toimii koko ruudulla
    assert ".acbar:has(.kindpanel:not([hidden])) { z-index: 1100; }" in css and 'acKindOk("list", m)' in VALV
