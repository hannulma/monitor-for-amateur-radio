"""0.44: Winlink-radiokomento (WL), Winlink-yhteydet lokiin Patin tapahtumalokista."""
import asyncio
import json
from types import SimpleNamespace

import bmmonitor  # noqa: F401  (AIOHTTP_NOSENDFILE ennen aiohttp:tä)
from bmmonitor import winlink
from bmmonitor.features import Commands
from bmmonitor.messaging import DEFAULT_MESSAGING

EV = [
    {"what": "connect", "operation": "connect telnet", "success": True, "network": "tcp", "log_time": "x"},
    {"what": "exchange", "mycall": "OH2BEA", "targetcall": "CMS", "network": "tcp", "start": 1796100000,
     "end": 1796100030, "sent": [], "received": ["A"], "success": True},
    {"what": "connect", "operation": "connect varahf:///OH8XYZ?freq=3593.5", "success": True,
     "freq": {"hz": 3593500, "khz": 3593.5, "desc": "3.593.50 MHz"}, "network": "vara"},
    {"what": "exchange", "mycall": "OH2BEA", "targetcall": "OH8XYZ-10", "network": "vara", "start": 1796101000,
     "end": 1796101400, "sent": ["M1", "M2"], "received": [], "success": True},
    {"what": "connect", "operation": "connect rms-2m", "success": True, "freq": {"hz": 144800000}},
    {"what": "exchange", "mycall": "OH2BEA", "targetcall": "OH2RMS-10", "network": "AX.25", "start": 1796102000,
     "end": 1796102100, "sent": 0, "received": 3, "success": True},
    {"what": "connect", "operation": "connect hf-ardop", "success": False, "error": "busy"},
    {"what": "exchange", "mycall": "OH2BEA", "targetcall": "OH9ZZZ", "network": "ardop", "start": 1796103000,
     "end": 1796103100, "success": False, "error": "x"},
]


def test_parse_eventlog():
    lines = [json.dumps(e) for e in EV] + ["not json", "[]"]
    xs = winlink.parse_eventlog(lines, {"rms-2m": "ax25-agwpe", "hf-ardop": "ardop"})
    assert [x["call"] for x in xs] == ["OH8XYZ", "OH2RMS"]           # telnet ja epäonnistunut pois
    v, p = xs
    assert (v["mode"], v["submode"], v["hz"], v["sent"], v["received"]) == ("DYNAMIC", "VARA HF", 3593500, 2, 0)
    assert (p["mode"], p["submode"], p["received"]) == ("PKT", "", 3)
    rec = winlink.session_adif(v)
    assert rec["CALL"] == "OH8XYZ" and rec["FREQ"] == "3.593500" and rec["SUBMODE"] == "VARA HF"
    assert rec["TIME_ON"] and rec["TIME_OFF"] and "OH8XYZ-10" in rec["COMMENT"]
    # VARA ilman osoitetta: taajuudesta FM/HF
    assert winlink.session_mode("vara", "", 145e6) == ("DYNAMIC", "VARA FM 1200")
    assert winlink.session_mode("tcp", "telnet", None) is None


def test_log_sessions(tmp_path):
    f = tmp_path / "eventlog.json"
    f.write_text(json.dumps(EV[0]) + "\n", "utf-8")
    added = []
    mon = SimpleNamespace(cfg={"winlink": dict(winlink.DEFAULT_WINLINK)}, touch=lambda: None,
                          qso=SimpleNamespace(add_adif=lambda rec, src: added.append((rec, src)) or len(added)))
    w = winlink.Winlink(mon, tmp_path / "wl.json")
    w.aliases = {"rms-2m": "ax25-agwpe"}
    w.log_sessions(f)                               # ensimmäinen kerta: vanhat ohitetaan
    assert added == []
    with open(f, "a", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(e) + "\n" for e in EV[2:6]))
        fh.write('{"what": "connect"')               # kesken jäänyt rivi
    w.log_sessions(f)
    assert [r["CALL"] for r, _ in added] == ["OH8XYZ", "OH2RMS"] and {s for _, s in added} == {"winlink"}
    assert w.logged == 2 and w.last_logged["call"] == "OH2RMS"
    w.log_sessions(f)                               # ei uutta: ei uudelleen
    assert len(added) == 2
    w2 = winlink.Winlink(mon, tmp_path / "wl.json")  # kohta säilyy uudelleenkäynnistyksen yli
    w2.log_sessions(f)
    assert len(added) == 2
    f.write_text("", "utf-8")                       # uusi loki: alusta
    w2.log_sessions(f)
    assert w2.ev_pos[str(f)] == 0


def _mon(tmp_path, demo=True):
    cfg = {**DEFAULT_MESSAGING, "login": "OH2BEA-10", "recipients": ["OH9ABC-7"], "commands_enabled": True}
    sent = []
    hub = SimpleNamespace(cmd_route="rf", _send_reply=lambda src, txt, route: sent.append((src, txt, route)))
    mon = SimpleNamespace(cfg={"messaging": cfg, "winlink": dict(winlink.DEFAULT_WINLINK)}, hub=hub,
                          touch=lambda: None)
    mon.winlink = winlink.Winlink(mon, tmp_path / "wl.json", demo=demo)
    mon.winlink._alert = lambda m: None
    return mon, sent


def test_wl_command(tmp_path):
    mon, sent = _mon(tmp_path)
    c = Commands(mon)
    st = c.handle("OH2BEA-7", "wl")
    assert st.startswith("WL: ") and "lukematonta" in st and len(st) <= 67
    assert "WL" in c.handle("OH2BEA-7", "OHJE")
    assert c.handle("OH9ABC-7", "WL") == "WL: vain oma kutsu"          # vastaanottaja, ei oma kutsu
    assert "WL" not in c.handle("OH9ABC-7", "OHJE").split(", ")[-1]
    assert "WL HAE" in c.handle("OH2BEA", "WL KISSA")
    co = c.handle("OH2BEA-7", "WL HAE")
    assert sent and sent[0][0] == "OH2BEA-7" and "haku" in sent[0][1] and sent[0][2] == "rf"
    res = asyncio.run(co)
    assert res.startswith("WL: ") and mon.winlink.last_fetch
    mon.winlink.busy = True
    assert "jo" in c.handle("OH2BEA-7", "WL HAE")


def test_wl_without_pat(tmp_path):
    mon, _ = _mon(tmp_path, demo=False)
    c = Commands(mon)
    assert "Pat" in c.handle("OH2BEA-7", "WL")
    assert "WL" not in c.handle("OH2BEA-7", "OHJE")


def test_log_qso_setting():
    out = winlink.normalize_winlink({"log_qso": False}, {})
    assert out["log_qso"] is False
    assert winlink.normalize_winlink({}, {})["log_qso"] is True


def test_doctor_system_checks(tmp_path, monkeypatch):
    from bmmonitor import doctor, secret_store
    monkeypatch.setattr(secret_store, "available", lambda: False)
    monkeypatch.setattr(doctor.direwolf, "find_binary", lambda: "")
    cfg = {"aprsrx": {"enabled": True, "radios": [{"id": "r1", "type": "dw_audio"}]},
           "winlink": {**winlink.DEFAULT_WINLINK, "enabled": True,
                       "radio": {"rigs": [{"id": "x", "kind": "start"}], "modems": {}, "links": []}}}
    mon = SimpleNamespace(cfg=cfg, touch=lambda: None)
    mon.winlink = winlink.Winlink(mon, tmp_path / "wl.json")
    mon.winlink.pat_path, mon.winlink.running = "", False
    monkeypatch.setattr("bmmonitor.rigctl.find_rigctld", lambda: "")
    items = {i["id"]: i for i in doctor.system_checks(mon, tmp_path)}
    assert items["secrets"]["ok"] is None and items["direwolf"]["ok"] is False
    assert items["pat"]["ok"] is False and items["rigctld"]["ok"] is False
    assert all(set(i) >= {"id", "area", "ok", "t", "fix", "go", "p"} for i in items.values())
    mon.winlink.running, mon.winlink.version = True, "v1.0"
    items = {i["id"]: i for i in doctor.system_checks(mon, tmp_path)}
    assert items["pat"]["ok"] is True and items["pat"]["p"]["v"] == "v1.0"


def test_doctor_clock(monkeypatch):
    from bmmonitor import doctor

    async def fake(force=False):
        return {"offset": -12.0, "at": 0}
    monkeypatch.setattr(doctor, "clock_offset", fake)
    mon = SimpleNamespace(cfg={}, winlink=None)
    import tempfile
    from pathlib import Path
    res = asyncio.run(doctor.run(mon, Path(tempfile.gettempdir())))
    it = {i["id"]: i for i in res["items"]}
    assert it["clock"]["ok"] is False and it["clock"]["p"]["s"] == "-12" and it["net"]["ok"] is True


FTM310 = __import__("pathlib").Path(__file__).parent / "data" / "ftm310_packet.txt"


def test_yaesu_ftm_decoder():
    """Yaesu FTM-310DE (COM PORT: OUTPUT PACKET, 9600): otsake + [aika] <UI R>: ja tieto seuraavalla rivillä."""
    from bmmonitor.aprsrx import parse_ax25
    from bmmonitor.radios import Tnc2Decoder, classify
    data = FTM310.read_bytes().replace(b"\n", b"\r\n")
    d, out = Tnc2Decoder(), []
    for i in range(0, len(data), 23):                 # paloina kuten sarjaportista
        out += d.feed(data[i:i + 23])
    out += d.feed(b"\r\n")
    ps = [parse_ax25(f) for f in out]
    assert len(ps) == 38 and all(ps)
    assert (ps[0]["src"], ps[0]["dest"], ps[0]["info"]) == ("OH2PU-9", "APOTC1", b"!/0&o'Tbwa>y!GQRV D-STAR 144.650MHz")
    assert ps[1]["path"] == [("OH2RDU", True), ("WIDE2-1", False)]
    assert ps[2]["path"] == [("OH2RDK-7", True), ("WIDE2", True)]
    mic = [p for p in ps if p["src"] == "OH2HCB"]
    assert len(mic) == 3 and mic[0]["dest"] == "V0RW28" and mic[0]["info"].startswith(b"'5\\El ")
    assert classify(data[:800]) == "yaesu"
    # otsake ilman tietoa ennen seuraavaa otsaketta: ensimmäinen ohitetaan, toinen puretaan
    d2 = Tnc2Decoder()
    out2 = d2.feed(b"OH1AA>APRS,WIDE1-1 [22/12/26 20:00:00] <UI>:\r\n\r\nOH1BB>APRS [22/12/26 20:00:01] <UI R>:\r\n>status\r\n")
    assert [parse_ax25(f)["src"] for f in out2] == ["OH1BB"]


def test_yaesu_rx_only(monkeypatch):
    """Yaesu FTM -tyyppi ei lähetä radiolle mitään: ei alustuskäskyjä, ei paketteja; RTS/DTR alhaalla."""
    import sys
    import types
    from bmmonitor import radios
    r = radios.normalize_radios([{"type": "yaesu_rx", "serial": "/dev/ttyUSB0", "baud": 9600, "tx": True}])[0]
    assert r["tx"] is False and "yaesu_rx" in radios.RX_ONLY
    writes, opened = [], []
    chunks = [FTM310.read_bytes()[:400], b""]

    class FakeSerial:
        def __init__(self, *a, **kw):
            if a:
                raise AssertionError("vain vastaanotto avataan ilman suoraa avausta")
            self.port = self.baudrate = self.timeout = None
            self.rts = self.dtr = True

        def open(self):
            opened.append((self.port, self.baudrate, self.rts, self.dtr))

        def write(self, b):
            writes.append(b)

        def read(self, n):
            if chunks:
                return chunks.pop(0)
            raise OSError("loppu")

        def reset_input_buffer(self):
            pass

        def close(self):
            pass
    monkeypatch.setitem(sys.modules, "serial", types.SimpleNamespace(Serial=FakeSerial))
    got = []
    link = radios.KissSerialLink(r, lambda fr, ln: got.append(fr), lambda: None)
    try:
        asyncio.run(link.session())
    except OSError:
        pass
    assert opened == [("/dev/ttyUSB0", 9600, False, False)] and writes == [] and len(got) >= 3
    link.status["connected"] = True
    try:
        link.transmit(b"x")
        raise AssertionError("lähetys ei saa onnistua")
    except ConnectionError:
        pass
    assert writes == [] and not link.can_tx()


def test_snapshot_delta_messages():
    """0.45: selaimelle ensin koko tila, sitten vain muuttuneet osat; ei muutoksia → ei viestiä."""
    import json as _j
    from bmmonitor.app import snapshot_message, snapshot_parts
    s1 = {"type": "snapshot", "now": 1.0, "config": {"a": 1}, "calls": [1, 2], "status": {"connected": True}}
    m, sent = snapshot_message(snapshot_parts(s1), None)
    assert _j.loads(m) == s1
    s2 = {**s1, "now": 2.0}
    m, sent2 = snapshot_message(snapshot_parts(s2), sent)
    assert m is None and sent2 is sent                  # vain kello muuttui
    s3 = {**s1, "now": 3.0, "calls": [3]}
    m, sent3 = snapshot_message(snapshot_parts(s3), sent2)
    assert _j.loads(m) == {"type": "delta", "now": 3.0, "calls": [3]}
    merged = {**_j.loads(_j.dumps(s1)), **{k: v for k, v in _j.loads(m).items() if k != "type"}}
    assert merged == {**s3, "type": "snapshot"}
    assert snapshot_message(snapshot_parts(s3), sent3)[0] is None


def test_is_packet_with_alias_source(tmp_path):
    """Rikkinäisen iGaten paketti, jonka lähettäjänä on polun osa (WIDE2-1), ei tule kartalle asemaksi;
    aiemmin tallentuneet poistetaan käynnistyksessä."""
    import sqlite3
    from bmmonitor.aprsrx import AprsRx, valid_source
    assert not valid_source("WIDE2-1") and not valid_source("TCPIP") and valid_source("OH2BEA-10")
    db = tmp_path / "aprs_rx.sqlite"
    mon = SimpleNamespace(cfg={"aprsrx": {"radios": []}, "services": {"location": {}}}, touch=lambda: None)
    rx = AprsRx(mon, db)
    rx.handle_is_line("OH2BEA-10>APZBMM,TCPIP*,qAC,T2SYDNEY:!6011.00NL02459.00E&RX-iGate")
    rx.handle_is_line("OH7JHF-1>APRS,qAR,OH7JHF-1:}WIDE2-1>APZBMM,TCPIP,OH7JHF-1*:!6011.00NR02459.00E&x")
    rx.db.commit()
    names = {n for (n,) in rx.db.execute("SELECT name FROM extra WHERE kind='sta'")}
    assert names == {"OH2BEA-10"}
    rx.db.execute("INSERT INTO extra (kind, name, source, ts, lat, lon) VALUES ('sta','WIDE2-1','is',1,60.1,24.9)")
    rx.db.commit()
    rx.db.close()
    rx2 = AprsRx(mon, db)
    assert {n for (n,) in rx2.db.execute("SELECT name FROM extra WHERE kind='sta'")} == {"OH2BEA-10"}
    rx2.db.close()


def test_clock_offset_estimate():
    """Kellon ero: yhteyden avaus ei saa näkyä erona; Date-otsakkeen sekunnin katkaisu huomioidaan."""
    from bmmonitor.doctor import estimate_offset
    # oikea kello, palvelin vastaa 1000,7 → Date 1000; kiertoaika 0,1 s
    assert estimate_offset([(1000.65, 1000.75, 1000.0)]) == 0.0
    assert estimate_offset([(1000.95, 1001.05, 1000.0), (1001.95, 1002.05, 1002.0)]) == 0.0
    # kone 5 s edellä
    assert round(estimate_offset([(1005.65, 1005.75, 1000.0)]), 2) == 4.65
    # kone 5 s jäljessä
    assert round(estimate_offset([(995.65, 995.75, 1000.0)]), 2) == -4.25
    # pitkä kiertoaika ei näytä virheeltä
    assert estimate_offset([(998.0, 1003.0, 1000.0)]) == 0.0


def test_ntp_parse():
    import struct
    from bmmonitor.doctor import NTP_DELTA, ntp_parse

    def ts(t):
        return struct.pack("!II", int(t) + NTP_DELTA, int((t % 1) * 2 ** 32))
    # kone 3 s edellä: lähetys koneen aikaa 1003,0, palvelin vastaanotti 1000,05 ja lähetti 1000,06, vastaus 1003,1
    pkt = bytes([0x24, 2]) + b"\0" * 30 + ts(1000.05) + ts(1000.06)
    assert abs(ntp_parse(pkt, 1003.0, 1003.1) - 2.995) < 0.001
    try:
        ntp_parse(b"\x1b" + b"\0" * 47, 0, 0)          # oma pyyntö (tila 3) ei kelpaa vastaukseksi
        raise AssertionError
    except ValueError:
        pass


def test_heard_via_tracing_digi(tmp_path):
    """Jäljittävä digi "OH2RDK-7*,WIDE2*": välittäjä OH2RDK-7 (ei WIDE2); ilman kutsua välittäjä ei tiedossa."""
    from bmmonitor.aprsrx import AprsRx, heard_via
    P = lambda *a: [(c.rstrip("*"), c.endswith("*")) for c in a]     # noqa: E731
    assert heard_via("X", P("WIDE1*", "OH2RDK-7*", "WIDE2*")) == ("OH2RDK-7", False)
    assert heard_via("X", P("OH2RDK-7*", "WIDE2*")) == ("OH2RDK-7", False)
    assert heard_via("X", P("OH2RDG*", "TRACE1*")) == ("OH2RDG", False)
    assert heard_via("X", P("OH2RDU*", "WIDE2-1")) == ("OH2RDU", False)
    assert heard_via("X", P("WIDE2*")) == ("WIDE2", False)
    assert heard_via("X", P("WIDE1*", "WIDE2*")) == ("WIDE2", False)
    assert heard_via("X", P("WIDE1*", "WIDE2-1")) == ("WIDE1", False)
    assert heard_via("X", P("WIDE2-1")) == ("X", True)
    # vanhat tallennetut paketit korjataan kerran käynnistyksessä
    import sqlite3
    db = tmp_path / "aprs_rx.sqlite"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE packets (ts REAL, src TEXT, via TEXT, direct INTEGER, path TEXT, lat REAL, lon REAL)")
    c.executemany("INSERT INTO packets VALUES (1, ?, ?, 0, ?, NULL, NULL)", [
        ("A", "WIDE2", "WIDE1*,OH2RDK-7*,WIDE2*"), ("B", "WIDE2", "WIDE2*"), ("C", "OH2RDU", "OH2RDU*,WIDE2-1")])
    c.commit()
    c.close()
    mon = SimpleNamespace(cfg={"aprsrx": {"radios": []}, "services": {"location": {}}}, touch=lambda: None)
    rx = AprsRx(mon, db)
    assert dict(rx.db.execute("SELECT src, via FROM packets")) == {"A": "OH2RDK-7", "B": "WIDE2", "C": "OH2RDU"}
    assert rx.db.execute("PRAGMA user_version").fetchone()[0] == 1
    rx.db.close()
