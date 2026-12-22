"""RepeaterBook-haku CHIRP-tiedostoa varten (hyväksytyn käyttötavan ehdot)."""
import asyncio
import csv
import io
from types import SimpleNamespace

import bmmonitor  # noqa: F401  (AIOHTTP_NOSENDFILE ennen aiohttp:n tuontia)
from aiohttp import web  # noqa: E402

from bmmonitor import repeaterbook as RB  # noqa: E402

ROW = {"State ID": "FI", "Rptr ID": "7", "Frequency": "145.6250", "Input Freq": "145.0250", "PL": "118.8", "TSQ": "",
       "Nearest City": "Espoo", "Landmark": "Kolmperä", "Country": "Finland", "Lat": "60.2", "Long": "24.6",
       "Callsign": "OH2RAA", "Use": "OPEN", "Operational Status": "On-air", "FM Analog": "Yes", "FM Bandwidth": "12.5 kHz",
       "DMR": "No", "DMR Color Code": ""}


def test_parse_query_and_chirp():
    r = RB.parse_results({"count": 2, "results": [ROW, {**ROW, "Rptr ID": "8", "FM Analog": "No", "DMR": "Yes", "DMR Color Code": "1"},
                                                  {"Frequency": "x"}]})
    assert len(r) == 2 and r[0]["id"] == "FI-7" and r[0]["modes"] == ["FM"] and r[1]["modes"] == ["DMR"]
    assert "lat" not in r[0] and "lon" not in r[0]           # ei koordinaatteja: ei karttaa eikä läheisyyttä
    rows = RB.chirp_rows(r)
    assert len(rows) == 1 and rows[0][3] == "-" and rows[0][4] == "0.600000" and rows[0][5] == "Tone" and rows[0][10] == "NFM"
    out = list(csv.reader(io.StringIO(RB.chirp_csv(rows))))
    assert out[0][0] == "Location" and out[1][1] == "OH2RAA"
    assert RB.clean_query({"country": "finland", "city": "Espoo"}) == {"country": "Finland", "city": "Espoo"}
    assert RB.clean_query({"country": "United States", "state_id": "06", "region": "x"}) == {"state_id": "06"}
    assert RB.clean_query({"country": "Finland", "region": "Uusimaa"}) == {"country": "Finland"}     # maa = yksi alue
    for bad in ({}, {"country": "United States"}, {"country": "Canada"}, {"country": "Finland", "frequency": "abc"},
                {"country": "United States", "state_id": "99"}, {"country": "Finland", "city": "<script>"}):
        try:
            RB.clean_query(bad)
            assert False, bad
        except ValueError:
            pass


def test_search_rules_against_fake_server():
    seen = []
    mode = {"m": "ok"}

    async def handler(r):
        seen.append((dict(r.query), r.headers.get("X-RB-App-Token"), r.headers.get("User-Agent")))
        m = mode["m"]
        if m == "ok":
            return web.json_response({"count": 1, "results": [ROW]})
        if m == "429":
            return web.json_response({"status": "error", "code": "rate_limited"}, status=429, headers={"Retry-After": "120"})
        if m == "redirect":
            return web.Response(status=302, headers={"Location": "https://example.invalid/"})
        if m == "geo":
            return web.json_response({"ok": False, "error_code": "response_geography_outside_agreement",
                                      "message": "This export is outside the application's approved agreement."}, status=403)
        if m == "agree":
            return web.json_response({"ok": False, "error_code": "agreement_acceptance_required",
                                      "message": "The application owner must accept the current export agreement."}, status=403)
        if m == "ua":
            return web.json_response({"ok": False, "error_code": "ua_mismatch", "message": "User-Agent not approved."}, status=403)

    async def main():
        app = web.Application()
        app.router.add_get("/api/exportROW.php", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        RB.API_ROW = f"http://127.0.0.1:{port}/api/exportROW.php"
        RB.secret_store.put = lambda n, v: False
        mon = SimpleNamespace(cfg={}, save_config=lambda: None)
        rb = RB.RepeaterBook(mon)
        try:
            await rb.search({"country": "Finland", "city": "Espoo"})
            assert False
        except ValueError:
            pass                                             # ei tunnusta
        try:
            rb.set_token("abc")
            assert False
        except ValueError:
            pass
        rb.set_token("rbuapp_testtoken123")
        r = await rb.search({"country": "Finland", "city": "Espoo"})
        assert not r["cached"] and r["results"][0]["call"] == "OH2RAA"
        q, tok, ua = seen[-1]
        assert q == {"country": "Finland", "city": "Espoo"} and tok == "rbuapp_testtoken123"
        assert ua.startswith(RB.UA_APPROVED)                   # hyväksytty alkuosa (prefix-tila)
        r2 = await rb.search({"country": "Finland", "city": "Espoo"})
        assert r2["cached"] and len(seen) == 1                # sama haku muistista
        assert rb.resolve(["FI-7", "nope"])[0]["call"] == "OH2RAA"
        try:
            await rb.search({"country": "Finland", "city": "Vantaa"})
            assert False
        except ValueError:
            pass                                             # alle 10 s edellisestä
        rb.last = 0
        mode["m"] = "429"
        try:
            await rb.search({"country": "Finland", "city": "Vantaa"})
            assert False
        except ValueError:
            pass
        assert rb.block_until > 0 and rb.public()["wait"] > 100
        rb.block_until = rb.last = 0
        mode["m"] = "redirect"
        try:
            await rb.search({"country": "Finland", "city": "Lahti"})
            assert False
        except ValueError:
            pass
        assert rb.stopped and len(seen) == 3
        rb.set_token("rbuapp_testtoken456")                  # tunnuksen vaihto nollaa pysäytyksen ja välimuistin
        assert not rb.stopped and rb.resolve(["FI-7"]) == []
        rb.last = 0
        mode["m"] = "agree"
        try:
            await rb.search({"country": "Finland", "city": "Lahti"})
            assert False
        except ValueError:
            pass
        assert not rb.stopped                                # sopimus: ei pysäytä, uusi yritys sallittu
        rb.last = 0
        mode["m"] = "geo"
        try:
            await rb.search({"country": "Finland", "callsign": "OH2XYZ"})
            assert False
        except ValueError as e:
            assert "response_geography_outside_agreement" in str(e) and "Tunnuksesi on kunnossa" in str(e)
        assert not rb.stopped                                # hakukohtainen rajoitus ei pysäytä
        rb.last = 0
        mode["m"] = "ua"
        try:
            await rb.search({"country": "Finland", "city": "Lahti"})
            assert False
        except ValueError as e:
            assert "ua_mismatch" in str(e) and "not approved" in str(e)
        rb.day = (rb.day[0], RB.DAY_MAX)
        rb.stopped = None
        rb.last = 0
        try:
            await rb.search({"country": "Finland", "city": "Turku"})
            assert False
        except ValueError:
            pass                                             # päivän raja täynnä
        assert len(seen) == 6
        await runner.cleanup()

    asyncio.run(main())


def test_classify():
    assert RB.classify("auth_invalid", 401) == "token" and RB.classify("", 401) == "token"
    assert RB.classify("ua_mismatch", 403) == "ua"
    assert RB.classify("agreement_acceptance_required", 403) == "agreement"
    assert RB.classify("response_geography_outside_agreement", 403) == "scope"
    assert RB.classify("auth_scope_denied", 403) == "scope"
    assert RB.classify("unique_listing_limit_exceeded", 403) == "limit"
    assert RB.classify("something_new", 403) == "other" and RB.classify("", 200) == ""


def test_reads_whole_chunked_response():
    """Suuri vastaus tulee paloina: koko runko luetaan ennen jäsentämistä (Georgia, 518 listausta)."""
    rows = [{**ROW, "Rptr ID": str(i), "Callsign": f"W{i:04d}"} for i in range(600)]

    async def handler(r):
        resp = web.StreamResponse(headers={"Content-Type": "application/json"})
        await resp.prepare(r)
        raw = RB.json.dumps({"count": len(rows), "results": rows}).encode()
        for i in range(0, len(raw), 4096):
            await resp.write(raw[i:i + 4096])
            await asyncio.sleep(0)
        await resp.write_eof()
        return resp

    async def main():
        app = web.Application()
        app.router.add_get("/api/export.php", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        RB.API_NA = f"http://127.0.0.1:{port}/api/export.php"
        RB.secret_store.put = lambda n, v: False
        rb = RB.RepeaterBook(SimpleNamespace(cfg={}, save_config=lambda: None))
        rb.set_token("rbuapp_testtoken789")
        r = await rb.search({"country": "United States", "state_id": "13"})
        assert len(r["results"]) == 600
        await runner.cleanup()

    asyncio.run(main())
