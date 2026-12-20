"""0.42.0b1: openSPOT3:n APRS-viestit, POCSAG, DAPNET-tila ja profiilin palautus; DAPNET-lähetys; ACARS/VDL2."""
import asyncio
import hashlib
import json
import zlib
from types import SimpleNamespace

import bmmonitor  # noqa: F401  (asettaa AIOHTTP_NOSENDFILE ennen aiohttp:n tuontia)
from aiohttp import web  # noqa: E402

from bmmonitor import acars as A
from bmmonitor import dapnet as DN
from bmmonitor import openspot as O


def test_openspot3_aprs_pocsag_restore():
    got = []
    imported = {}

    def app():
        a = web.Application()
        tok = "abcd0001"

        async def check(r):
            return web.json_response({"product": "SRF-OSB-1.0"})

        async def gettok(r):
            return web.json_response({"token": tok})

        async def login(r):
            b = await r.json()
            assert b["digest"] == hashlib.sha256((tok + "pw").encode()).hexdigest()
            return web.json_response({"jwt": "J"})

        async def ws_h(r):
            ws = web.WebSocketResponse(protocols=("openspot3",))
            await ws.prepare(r)
            for m in ({"type": "aprsmsgqueue", "queue": [{"is_outbound": 0, "is_unconfirmed": 0, "callsign": "OH3XYZ-7",
                                                           "msg": "moi", "id": "5", "ts": 1000}]},
                      {"type": "pocsagstate", "state": 0, "sec": 0}, {"type": "dapnetbgstate", "state": 3}):
                await ws.send_json(m)
            async for msg in ws:
                q = json.loads(msg.data)
                data = json.loads(q["data"] or "{}")
                got.append((q["cgi"], data))
                resp = {}
                if q["cgi"] == "cpsettings":
                    resp = {"active_cp": 0, "cp_names": ["BM", "FCS", "", "", ""]}
                elif q["cgi"] == "aprssettings":
                    resp = {"callsign": "oh2abc-5", "server_host": "rotate.aprs2.net"}
                elif q["cgi"] == "aprsmsgsend":
                    resp = {"id": 77}
                    await ws.send_json({"type": "aprstxmsgwaitack", "msg": {"is_outbound": 1, "callsign": data["addressee"],
                                                                             "msg": data["msg"], "id": "77", "ts": 1001}, "remaining_sec": 15})
                    await ws.send_json({"type": "aprstxmsggotack", "id": "77"})
                elif q["cgi"] == "pocsagmsg":
                    resp = {"add_result": 1, "empty_result": 0}
                    await ws.send_json({"type": "pocsagqueuedmsg", "msg": {"msg": data["msg"], "ric": data["dst_ric"], "alert": 0,
                                                                           "ts": 1002, "id": "p1"}})
                    await ws.send_json({"type": "pocsagmsgsent", "id": "p1"})
                elif q["cgi"] == "config-import":
                    if not data:
                        resp = {"chunk_size": 4, "chunk_count": 0, "status": 0}
                    else:
                        imported.setdefault("chunks", []).append(data["chunk"])
                        imported["meta"] = (data["profile_nr"], data["config_size"], data["config_crc"])
                        done = len("".join(imported["chunks"])) >= data["config_size"] * 2
                        resp = {"chunk_size": 4, "status": 2 if done else 1}
                await ws.send_json({"type": "resp", "cgi": q["cgi"], "id": q["id"], "resp": resp, "code": 200})
            return ws
        a.router.add_get("/check", check)
        a.router.add_get("/gettok", gettok)
        a.router.add_post("/login", login)
        a.router.add_get("/{jwt}", ws_h)
        return a

    async def wait(cond, secs=6):
        for _ in range(int(secs * 20)):
            if cond():
                return True
            await asyncio.sleep(0.05)
        return False

    async def main():
        runner = web.AppRunner(app())
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        mon = SimpleNamespace(cfg={"openspot": {"devices": []}}, dirty=False, save_config=lambda: None)
        O.secret_store.put = lambda n, v: False
        mgr = O.OpenSpot(mon)
        task = asyncio.create_task(mgr.run())
        await asyncio.sleep(0)
        did = mgr.save_device({"host": f"127.0.0.1:{port}", "password": "pw"})
        d = mgr.get(did)
        assert await wait(lambda: d.st["online"] and d.st["aprs_call"] and d.st["profiles"])
        assert d.st["aprs"][0]["call"] == "OH3XYZ-7" and d.st["dapnet"] == 3 and d.st["aprs_call"] == "OH2ABC-5"
        await d.send_aprs("oh3xyz-7", "kuuluu  hyvin")
        assert await wait(lambda: any(a["out"] and a["state"] == "ack" for a in d.st["aprs"]))
        assert ("aprsmsgsend", {"addressee": "OH3XYZ-7", "msg": "kuuluu hyvin", "send_unconfirmed": 0, "send_cancel": 0}) in got
        assert sum(1 for a in d.st["aprs"] if a["out"]) == 1          # lähetetty ja laitteen ilmoitus = sama viesti
        for bad in (("", "x"), ("OH3XYZ-7", ""), ("BAD CALL", "x"), ("OH3XYZ", "x" * 68)):
            try:
                await d.send_aprs(*bad)
                assert False, bad
            except ValueError:
                pass
        await d.send_pocsag(161005, "Hei")
        assert await wait(lambda: d.st["pocsag"] and d.st["pocsag"][0]["state"] == "sent")
        assert ("pocsagmsg", {"dst_ric": 161005, "msg": "Hei", "alert_type": 0}) in got
        for bad in ((0, "x"), (161005, ""), (161005, "x" * 81)):
            try:
                await d.send_pocsag(*bad)
                assert False, bad
            except ValueError:
                pass
        try:
            await d.restore(0, b"\x01\x02")            # aktiivinen profiili → kielletty
            assert False
        except ValueError:
            pass
        data = bytes(range(7))
        await d.restore(1, data)
        assert imported["meta"] == (1, 7, f"{zlib.crc32(data) & 0xFFFFFFFF:08x}")
        assert bytes.fromhex("".join(imported["chunks"])) == data and d.st["restore"] is None
        task.cancel()
        for dev in list(mgr.devices.values()):
            await dev.stop()
        await runner.cleanup()

    asyncio.run(main())


def test_dapnet_normalize_and_send_checks():
    assert DN.calls_list("OH2ABC, oh3xyz;bad call!, oh2abc") == ["oh2abc", "oh3xyz", "bad"]
    c = DN.normalize(None, {"user": "OH2BEA", "group": "OH-All "})
    assert c["user"] == "oh2bea" and c["group"] == "oh-all"
    mon = SimpleNamespace(cfg={}, save_config=lambda: None)
    d = DN.Dapnet(mon, demo=True)

    async def run():
        try:
            await d.send("oh2abc", "x")
            assert False
        except ValueError:
            pass
        mon.cfg["dapnet"] = {"user": "oh2bea", "group": "oh-all", "password": "p"}
        r = await d.send("oh2abc", "Testi")
        assert r["to"] == "oh2abc" and r["group"] == "oh-all"
        try:
            await d.send("oh2abc", "Toinen")      # alle 10 s edellisestä
            assert False
        except ValueError:
            pass
        d.last = 0
        try:
            await d.send("oh2abc", "x" * 81)
            assert False
        except ValueError:
            pass
    asyncio.run(run())
    assert d.public()["has_password"] and d.public()["sent"][0]["text"] == "Testi"


def test_acars_parse_and_feed():
    m = A.parse({"timestamp": 1.7e9, "freq": 131.725, "channel": 0, "level": -19, "mode": "2", "label": "H1", "block_id": "5",
                 "tail": ".OH-LZA", "flight": "AY1331", "msgno": "D01A", "text": "HELLO", "icao": 4595242})
    assert m["kind"] == "ACARS" and m["reg"] == "OH-LZA" and m["hex"] == "461E2A" and not m["up"]
    assert A.parse({"timestamp": 1, "freq": 131.725, "label": "_d", "block_id": "A", "tail": ".OH-LZA", "text": ""})["up"]
    v = A.parse({"vdl2": {"t": {"sec": 1700000000}, "freq": 136975000, "avlc": {"src": {"addr": "461E2A", "type": "Aircraft"},
                 "dst": {"addr": "1141B8", "type": "Ground station"}, "acars": {"reg": ".OH-LZA", "flight": "AY1331", "label": "H1",
                 "msg_text": "X"}}}})
    assert v["kind"] == "VDL2" and v["freq"] == 136.975 and v["hex"] == "461E2A"
    h = A.parse({"hfdl": {"t": {"sec": 1}, "freq": 8977000, "lpdu": {"src": {"type": "Aircraft", "ac_info": {"icao": "461E2A"}},
                 "hfnpdu": {"acars": {"reg": ".OH-LZA", "label": "H1", "msg_text": "Y"}}}}})
    assert h["kind"] == "HFDL" and h["freq"] == 8.977 and h["text"] == "Y"
    assert A.parse({"foo": 1}) is None and A.parse({"vdl2": {"avlc": {}}}) is None
    c = A.normalize_acars({"udp": "5550, 80, abc, 5555, 5550", "tcp": "hub.local:15550, bad, [::1]:15555", "enabled": 1})
    assert c["udp"] == "5550, 5555" and c["tcp"] == "hub.local:15550, [::1]:15555" and c["enabled"] is True
    mon = SimpleNamespace(cfg={"acars": dict(c)}, dirty=False)
    f = A.AcarsFeed(mon)
    line = json.dumps({"timestamp": 1.7e9, "freq": 131.725, "label": "H1", "tail": ".OH-LZA", "text": "HELLO", "msgno": "M1"})
    f.feed_bytes((line + "\n" + line + "\nnot json\n").encode(), "udp:x")
    f.feed_bytes(json.dumps({"timestamp": 1.7e9, "freq": 131.725, "label": "SA", "tail": ".OH-ABC", "text": ""}).encode(), "udp:x")
    assert f.count == 2 and len(f.messages()) == 1 and len(f.messages(False)) == 2
    assert f.messages(False, {"461E2A"}) == []
