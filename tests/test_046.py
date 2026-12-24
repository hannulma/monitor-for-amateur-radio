"""0.46: Linux ARM64 -paketti päivittäjässä ja lähiverkkolaitteen yhdistäminen hyväksymällä."""
import asyncio
import socket
import time

import pytest

from bmmonitor import lan as L
from bmmonitor import updater


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_linux_arm64_asset(monkeypatch):
    assert updater.ASSET_NAMES["linux-arm64"].format(v="1.0").endswith("-linux-arm64.tar.gz")
    import platform
    assert updater.find_asset({"assets": [{"name": "MonitorForBrandMeister-1.0-linux-x86_64.tar.gz", "browser_download_url": "a"},
                                          {"name": "MonitorForBrandMeister-1.0-linux-arm64.tar.gz", "browser_download_url": "b"}]},
                              "linux-arm64")["name"].endswith("arm64.tar.gz")
    monkeypatch.setattr(updater.sys, "platform", "linux")
    monkeypatch.setattr(updater.sys, "frozen", True, raising=False)
    monkeypatch.setattr(platform, "machine", lambda: "aarch64")
    assert updater.install_kind() == "linux-arm64"
    monkeypatch.setattr(platform, "machine", lambda: "x86_64")
    assert updater.install_kind() == "linux"


def test_pair_requests(monkeypatch):
    p = L.PairRequests()
    r = p.create("10.0.0.2", "iPad <script>")
    assert len(r["code"]) == 4 and r["code"].isdigit() and "<" not in r["name"]
    with pytest.raises(PermissionError):
        p.create("10.0.0.2", "toinen")                    # sama osoite odottaa jo
    pend = p.pending()
    assert len(pend) == 1 and pend[0]["key"] == r["id"][:8] and "id" not in pend[0]
    assert p.poll(r["id"]) == "pending" and p.poll("väärä") == "expired"
    assert not p.decide("xxxxxxxx", True)
    assert p.decide(pend[0]["key"], True) and p.pending() == []
    assert p.poll(r["id"]) == "allowed" and p.poll(r["id"]) == "expired"   # istunto vain kerran
    r2 = p.create("10.0.0.3", "")
    p.decide(r2["id"][:8], False)
    assert p.poll(r2["id"]) == "denied"
    r3 = p.create("10.0.0.4", "")
    p.reqs[r3["id"]]["t"] -= L.PAIR_TTL + 1                 # vanhentunut
    assert p.pending() == [] and p.poll(r3["id"]) == "expired"
    q = L.PairRequests()
    for i in range(L.PAIR_RATE[0]):
        rr = q.create("10.0.0.9", "")
        q.decide(rr["id"][:8], False)
    with pytest.raises(PermissionError):
        q.create("10.0.0.9", "")                            # nopeusraja
    m = L.PairRequests()
    for i in range(L.PAIR_MAX):
        m.create(f"10.1.0.{i}", "")
    with pytest.raises(PermissionError):
        m.create("10.1.0.99", "")                           # liikaa odottavia
    assert ("/api/lan/pair/decide", "POST") in L.REMOTE_DENY and "/api/lan/pair" in L.REMOTE_PUBLIC


def test_pair_flow(tmp_path, monkeypatch):
    import aiohttp
    from aiohttp import web
    from bmmonitor import secret_store
    from bmmonitor.app import Monitor, make_app
    store = {}
    monkeypatch.setattr(secret_store, "put", lambda n, v: store.__setitem__(n, v) or True)
    monkeypatch.setattr(secret_store, "get", lambda n: store.get(n))
    monkeypatch.setattr(secret_store, "delete", lambda n: store.pop(n, None))

    async def run():
        mon = Monitor(tmp_path / "config.json")
        p1, p2 = _free_port(), _free_port()
        runner = web.AppRunner(make_app(mon))
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", p1).start()
        mon.runner, mon.local_port = runner, p1
        loc, rem = f"http://127.0.0.1:{p1}", f"http://127.0.0.1:{p2}"
        try:
            async with aiohttp.ClientSession() as s:
                assert (await s.post(loc + "/api/lan/pair", json={})).status == 400     # vain etälaitteelta
                r = await s.post(loc + "/api/lan", json={"enabled": True, "port": p2, "password": "salasana1"})
                assert (await r.json())["ok"]
            async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as s:
                page = await (await s.get(rem + "/login")).text()
                assert 'id="pair"' in page and "/api/lan/pair" in page
                j = await (await s.post(rem + "/api/lan/pair", json={"name": "Puhelin"})).json()
                assert j["ok"] and len(j["code"]) == 4
                st = await (await s.get(rem + "/api/lan/pair", params={"id": j["id"]})).json()
                assert st["state"] == "pending" and (await s.get(rem + "/api/config")).status == 401
                key = mon.lan_pair.pending()[0]["key"]
                assert mon.snapshot()["lan_pair"][0]["code"] == j["code"]
                assert (await s.post(rem + "/api/lan/pair/decide", json={"key": key, "allow": True})).status in (401, 403)
                async with aiohttp.ClientSession() as ls:                              # oma kone hyväksyy
                    d = await (await ls.post(loc + "/api/lan/pair/decide", json={"key": key, "allow": True})).json()
                    assert d["ok"] and d["pending"] == []
                st = await (await s.get(rem + "/api/lan/pair", params={"id": j["id"]})).json()
                assert st["state"] == "allowed"
                assert (await s.get(rem + "/api/config")).status == 200                # eväste saatu
                assert (await s.post(rem + "/api/lan/pair/decide", json={"key": key, "allow": True})).status == 403
            async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as s:
                st = await (await s.get(rem + "/api/lan/pair", params={"id": j["id"]})).json()
                assert st["state"] == "expired" and (await s.get(rem + "/api/config")).status == 401   # ei toista kertaa
        finally:
            await mon.lan_stop() if hasattr(mon, "lan_stop") else None
            await runner.cleanup()

    asyncio.run(run())
