"""Digi: useampi UDP-ohjelma yhtä aikaa, JS8Call ja FreeDV lokiin, asemien korostus WSJT-X:ssä ja CQ-merkintä HF-listassa."""
import asyncio
import socket
import struct
import time
from types import SimpleNamespace as NS

import pytest
from bmmonitor import wsjtx as W
from bmmonitor.hfspots import DEFAULT_HF, HfSpots
from bmmonitor.propagation import DEFAULT_PROP, PropFeed
from bmmonitor.qso import DEFAULT_LOG, QsoLog


def s(v):
    e = v.encode()
    return struct.pack(">I", len(e)) + e


def hdr(t, cid="WSJT-X", schema=3):
    return struct.pack(">III", 0xADBCCBDA, schema, t) + s(cid)


def status(hz=14074000, mode="FT8", cid="WSJT-X", df=1500):
    return hdr(1, cid) + struct.pack(">Q", hz) + s(mode) + s("") + s("") + s(mode) + b"\0\0\1" + struct.pack(">II", df, df) + s("OH2BEA") + s("KP20LE") + s("")


def decode(msg, cid="WSJT-X", snr=-10, df=1200):
    return hdr(2, cid) + b"\1" + struct.pack(">Iid", 43200000, snr, 0.1) + struct.pack(">I", df) + s("~") + s(msg) + b"\0\0"


def qdt(ts):
    return struct.pack(">qIB", int(ts // 86400) + 2440588, int((ts % 86400) * 1000), 1)


def logged(call, mode, on, off, cid, hz=14078000, rst="+05"):
    return hdr(5, cid) + qdt(off) + s(call) + s("") + struct.pack(">Q", hz) + s(mode) + s(rst) + s("-07") + s("") + s("") + s("") + qdt(on) + s("") + s("OH2BEA") + s("KP20") + s("") + s("") + s("")


def adif(call, t, cid, extra):
    d, h = time.strftime("%Y%m%d", time.gmtime(t)), time.strftime("%H%M%S", time.gmtime(t))
    f = {"call": call, "qso_date": d, "time_on": h, "band": "20m", "freq": "14.078000", **extra}
    return hdr(12, cid) + s("\n<adif_ver:5>3.1.0\n<EOH>\n" + " ".join(f"<{k}:{len(v)}>{v}" for k, v in f.items()) + " <EOR>")


def parse_hl(data):
    """Highlight Callsign -viesti takaisin osiin, kuten Qt sen lukee."""
    magic, schema, typ = struct.unpack(">III", data[:12])
    i, out = 12, []
    for _ in range(2):
        n = struct.unpack(">I", data[i:i + 4])[0]
        out.append(data[i + 4:i + 4 + n].decode())
        i += 4 + n
    bg, fg = struct.unpack(">bHHHHH", data[i:i + 11]), struct.unpack(">bHHHHH", data[i + 11:i + 22])
    assert (magic, typ, len(data)) == (0xADBCCBDA, 13, i + 23)
    return {"schema": schema, "id": out[0], "call": out[1], "bg": bg, "fg": fg}


@pytest.fixture
def mon(tmp_path):
    m = NS(cfg={"log": {**DEFAULT_LOG, "my_call": "OH2BEA"}, "messaging": {"login": ""}, "propagation": {**DEFAULT_PROP, "enabled": False}, "hf": {**DEFAULT_HF, "enabled": True}, "watch": {"list": []},
                "services": {"location": {"lat": 60.2, "lon": 25.0}}, "activations": {}, "wsjtx": {**W.DEFAULT_WSJTX, "enabled": True, "highlight": True}}, dirty=False, touch=lambda: None, act=None)
    m.qso = QsoLog(m, tmp_path / "log.sqlite")
    m.prop, m.hf, m.wsjtx = PropFeed(m), HfSpots(m), W.WsjtxFeed(m)
    m.sent = []
    m.wsjtx.transport = NS(sendto=lambda d, a: m.sent.append((parse_hl(d), a)), close=lambda: None)
    yield m
    m.qso.db.close()


ADDR = ("127.0.0.1", 50123)


def feed(m, *msgs):
    for x in msgs:
        m.wsjtx.datagram(x, ADDR)


def qso(m, call, band="20m", mode="CW"):
    m.qso.add({"call": call, "start": time.time() - 86400, "band": band, "mode": mode})


def test_js8_sender_and_frequency(mon):
    assert W.sender_of("OH2ABC: HEARTBEAT KP20") == ("OH2ABC", "KP20") and W.sender_of("SM5XX: OH2BEA SNR -12") == ("SM5XX", "") and W.sender_of("HELLO: WORLD") == ("", "")
    feed(mon, status(7079500, "JS8", "JS8Call", 1500), decode("SM5XX: CQ CQ CQ JO89", "JS8Call"))
    assert mon.wsjtx.clients["JS8Call"]["dial"] == 7078000          # näyttö + siirtymä → näyttö
    r = mon.hf.query()["rows"][0]
    assert r["call"] == "SM5XX" and r["md"] == "JS8" and abs(r["khz"] - 7079.2) < 0.01 and r["cq"] and r["own"] and r["by"]["snr"] == -10


def test_programs_do_not_mix(mon):
    feed(mon, status(14074000, "FT8"), status(14236000, "DIGITALVOICE", "FreeDV"), decode("CQ K1ABC FN42"))
    assert abs(mon.hf.query()["rows"][0]["khz"] - 14075.2) < 0.01     # FreeDV:n taajuus ei sotke WSJT-X:n vastaanottoja
    sn = mon.wsjtx.snapshot()
    assert {c["id"]: c["dial"] for c in sn["clients"]} == {"WSJT-X": 14074000, "FreeDV": 14236000}
    feed(mon, *[status(cid=f"X{i}") for i in range(30)])
    assert len(mon.wsjtx.clients) <= 8


def test_cq_flag_ends(mon):
    feed(mon, status(), decode("CQ K1ABC FN42"))
    assert mon.hf.query()["rows"][0]["cq"]
    mon.hf.spots[("K1ABC", "20m", "DG")]["cq"] -= 300
    assert not mon.hf.query()["rows"][0]["cq"]


def test_highlight(mon):
    feed(mon, status(), decode("CQ K1ABC FN42"))
    assert not mon.sent                                           # tyhjä loki: ei väritetä kaikkea
    qso(mon, "DL1AAA")
    feed(mon, decode("CQ K1ABC FN42"), decode("OH2BEA DL1BB JO62"), decode("DL1BB OH2BEA -10"), decode("CQ K1ABC FN42"))
    assert [(x["call"], x["bg"][0]) for x, _ in mon.sent] == [("K1ABC", 1), ("DL1BB", 1)] and mon.sent[0][1] == ADDR        # vain kerran, ei omaa kutsua
    a = mon.sent[0][0]
    assert a["id"] == "WSJT-X" and a["schema"] == 3 and a["bg"] == (1, 65535, 255 * 257, 160 * 257, 40 * 257, 0) and a["fg"] == (1, 65535, 0, 0, 0, 0)
    assert mon.sent[1][0]["bg"][4] == 255 * 257                   # DL: bandi pidetty CW:llä, digi puuttuu
    mon.sent.clear()
    feed(mon, status(21074000))                                   # bandi vaihtui: vanhat pois
    assert sorted((x["call"], x["bg"][0]) for x, _ in mon.sent) == [("DL1BB", 0), ("K1ABC", 0)]
    mon.sent.clear()
    feed(mon, decode("CQ DL1BB JO62"))
    assert mon.sent[0][0]["bg"][4] == 120 * 257                   # uusi bandi
    qso(mon, "DL2CC", "15m", "FT8")
    feed(mon, decode("CQ DL1BB JO62"))
    assert mon.sent[-1][0]["bg"][0] == 0 and not mon.wsjtx.clients["WSJT-X"]["hl"]


def test_highlight_limits_and_off(mon):
    qso(mon, "DL1AAA")
    feed(mon, status())
    feed(mon, *[decode(f"CQ K{i % 10}{chr(65 + i // 26)}{chr(65 + i % 26)} FN42") for i in range(200)])
    assert len(mon.wsjtx.clients["WSJT-X"]["hl"]) == W.HL_MAX == mon.wsjtx.snapshot()["marked"]
    mon.sent.clear()
    mon.wsjtx.unmark()
    assert len(mon.sent) == W.HL_MAX and all(x["bg"][0] == 0 for x, _ in mon.sent)
    mon.sent.clear()
    mon.cfg["wsjtx"]["highlight"] = False
    feed(mon, decode("CQ W1AW FN31"))
    assert not mon.sent
    assert W.normalize_wsjtx({"highlight": 1})["highlight"] is True and W.DEFAULT_WSJTX["highlight"] is False


def rows(m):
    return m.qso.list(0)


def test_freedv_and_js8_are_logged_once(mon, monkeypatch):
    monkeypatch.setattr(W, "ADIF_WAIT", 0.2)
    t = time.time() - 1800

    async def go():
        feed(mon, status(14236000, "DIGITALVOICE", "FreeDV"), logged("DL1ABC", "DIGITALVOICE", t, t, "FreeDV", 14236000),
             adif("DL1ABC", t, "FreeDV", {"mode": "DIGITALVOICE", "submode": "FREEDV", "freq": "14.236000"}))
        # JS8Call: QSO Logged -viestin alkuaika on lopetusaika (20 min myöhemmin), ADIF-tietueessa oikea
        feed(mon, logged("SM5XX", "JS8", t + 1200, t + 1200, "JS8Call"), adif("SM5XX", t, "JS8Call", {"mode": "MFSK", "submode": "JS8"}))
        # vain QSO Logged (vanha versio)
        feed(mon, logged("LA1AA", "DIGITALVOICE", t, t, "FreeDV", 14236000))
        assert len(rows(mon)) == 2
        await asyncio.sleep(0.5)
    asyncio.run(go())
    r = {x["call"]: x for x in rows(mon)}
    assert sorted(r) == ["DL1ABC", "LA1AA", "SM5XX"] and len(rows(mon)) == 3 and mon.wsjtx.state["logged"] == 3
    assert r["DL1ABC"]["mode_label"] == r["LA1AA"]["mode_label"] == "FREEDV" and r["SM5XX"]["mode_label"] == "JS8"
    assert abs(r["SM5XX"]["start"] - t) < 2 and r["SM5XX"]["rst_rcvd"] == "-07"


def test_real_udp_round_trip(mon):
    async def go():
        k = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        k.bind(("127.0.0.1", 0))
        port = k.getsockname()[1]
        k.close()
        mon.cfg["wsjtx"]["port"] = port
        qso(mon, "DL1AAA")
        mon.wsjtx.transport = None
        task = asyncio.create_task(mon.wsjtx.run())
        for _ in range(100):
            if mon.wsjtx.state["listening"]:
                break
            await asyncio.sleep(0.05)
        x = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        x.bind(("127.0.0.1", 0))
        x.setblocking(False)
        for d in (status(), decode("CQ K1ABC FN42")):
            x.sendto(d, ("127.0.0.1", port))
        got = parse_hl(await asyncio.wait_for(asyncio.get_running_loop().sock_recv(x, 500), 5))
        assert got["call"] == "K1ABC" and got["bg"][0] == 1
        mon.cfg["wsjtx"]["highlight"] = False                 # asetus pois → väri poistuu
        mon.wsjtx.reconfigure()
        got = parse_hl(await asyncio.wait_for(asyncio.get_running_loop().sock_recv(x, 500), 5))
        assert got["call"] == "K1ABC" and got["bg"][0] == 0
        task.cancel()
        x.close()
    asyncio.run(go())


# ---------------------------------------------------------------- vastaaminen
def parse_out(data):
    magic, schema, typ, n = struct.unpack(">IIII", data[:16])
    assert magic == 0xADBCCBDA
    cid, r = data[16:16 + n].decode(), data[16 + n:]
    if typ == 8:
        return {"typ": 8, "id": cid, "auto": r[0], "len": len(r)}
    t, snr, dt, df, k = struct.unpack(">IidII", r[:24])
    mode, r = r[24:24 + k].decode(), r[24 + k:]
    k = struct.unpack(">I", r[:4])[0]
    return {"typ": typ, "id": cid, "schema": schema, "time": t, "snr": snr, "dt": dt, "df": df, "mode": mode, "message": r[4:4 + k].decode(), "tail": r[4 + k:]}


def st_reply(dx="", tx=False, now=False, hz=14074000):
    return hdr(1) + struct.pack(">Q", hz) + s("FT8") + s(dx) + s("") + s("FT8") + bytes([tx, now, 1]) + struct.pack(">II", 1500, 1500) + s("OH2BEA") + s("KP20LE") + s("")


@pytest.fixture
def rep(mon, monkeypatch):
    mon.cfg["wsjtx"].update(highlight=False, reply=True)
    monkeypatch.setattr(W, "REPLY_GAP", 0)
    mon.out, mon.answer = [], None

    def sendto(d, a):
        mon.out.append(parse_out(d))
        if mon.answer:
            feed(mon, mon.answer)
    mon.wsjtx.transport.sendto = sendto
    return mon


def row(m, call="K1ABC"):
    return next(x for x in m.hf.query()["rows"] if x["call"] == call)


def test_reply_is_off_by_default(rep):
    assert W.DEFAULT_WSJTX["reply"] is False and W.normalize_wsjtx({"reply": 1})["reply"] is True
    rep.cfg["wsjtx"]["reply"] = False
    feed(rep, st_reply(), decode("CQ K1ABC FN42"))
    assert not row(rep)["reply"]
    with pytest.raises(ValueError):
        asyncio.run(rep.wsjtx.reply("K1ABC"))
    assert not rep.out


def test_reply_echoes_the_decode(rep):
    feed(rep, st_reply(), decode("CQ DX K1ABC FN42", snr=-7, df=1234))
    assert row(rep)["reply"] and not rep.out                      # mitään ei lähde ennen painallusta
    rep.answer = st_reply("K1ABC", True)
    assert asyncio.run(rep.wsjtx.reply("k1abc")) == {"accepted": True, "tx": True}
    p = rep.out[0]
    assert len(rep.out) == 1 and (p["typ"], p["id"], p["schema"], p["time"], p["snr"], p["df"], p["mode"], p["message"], p["tail"]) == (4, "WSJT-X", 3, 43200000, -7, 1234, "~", "CQ DX K1ABC FN42", b"\0\0")
    assert abs(p["dt"] - 0.1) < 1e-9
    rep.answer = None
    feed(rep, st_reply())
    assert asyncio.run(rep.wsjtx.reply("K1ABC"))["accepted"] is False      # WSJT-X ei reagoi (Accept UDP requests pois)


def test_reply_only_to_a_fresh_cq_on_the_same_frequency(rep):
    def refused(call="K1ABC"):
        with pytest.raises(ValueError):
            asyncio.run(rep.wsjtx.reply(call))
        assert not rep.out
    feed(rep, st_reply(), decode("OH2XX K1ABC FN42"))
    assert not row(rep)["reply"]
    refused()
    refused("W1AW")
    feed(rep, decode("CQ K1ABC FN42"), decode("OH2XX K1ABC R-10"))         # sai jo vastauksen joltakulta
    assert not row(rep)["reply"]
    refused()
    feed(rep, decode("CQ K1ABC FN42"))
    rep.wsjtx.cqs[("WSJT-X", "K1ABC")]["at"] -= 120                        # vanha CQ
    refused()
    feed(rep, decode("CQ K1ABC FN42"), st_reply(now=True))                 # oma lähetys käynnissä
    refused()
    feed(rep, st_reply(), decode("CQ K1ABC FN42"), st_reply(hz=21074000))  # bandi vaihtui
    refused()
    feed(rep, status(7079500, "JS8", "JS8Call"), decode("SM5XX: CQ CQ CQ JO89", "JS8Call"))
    refused("SM5XX")                                                       # JS8Call ei tue vastaamista


def test_halt(rep):
    with pytest.raises(ValueError):
        rep.wsjtx.halt()
    feed(rep, st_reply("K1ABC", True, True), status(14236000, "DIGITALVOICE", "FreeDV"))
    rep.cfg["wsjtx"]["reply"] = False
    assert rep.wsjtx.halt() == 1 and rep.out == [{"typ": 8, "id": "WSJT-X", "auto": 0, "len": 1}]


def test_reply_api_needs_confirmation():
    from pathlib import Path
    src = Path(W.__file__).with_name("app.py").read_text("utf-8")
    body = src[src.index("async def wsjtx_reply"):src.index("async def wsjtx_halt")]
    assert 'b.get("confirm") is not True' in body and body.index("confirm") < body.index("wsjtx.reply(")
    js = Path(W.__file__).with_name("static").joinpath("js", "20-hf.js").read_text("utf-8")
    assert js.count('"/api/wsjtx/reply"') == 1 and js.index("data-wsgo") < js.index('"/api/wsjtx/reply"')
