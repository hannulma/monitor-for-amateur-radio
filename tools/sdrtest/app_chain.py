"""Ohjelman oma SDR-osa simuloiduilla tikuilla ja oikeilla purkuohjelmilla: tunnistus, APRS (Direwolf), lentokoneet (dump1090), testi,
irrotus, paluu, viestit (dumpvdl2 ja acarsdec), vuorottelu, kuuntelu (hfdec: FT8, FT4, FM, kohinasalpa, vesiputous, ääni ja verkkoradio), viritin FC0013, laivat (AIS-catcher), Airspy (airspyrx) samoissa käytöissä ja lopetus. Ajetaan kaikilla alustoilla (.github/workflows/sdr.yml), koska prosessit ja putket toimivat eri tavoin.

python tools/sdrtest/app_chain.py <kansio: build_sdr.sh … fake> <Direwolf-kansio>
"""
import asyncio
import json
import logging
import math
import os
import struct
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXE = ".exe" if sys.platform == "win32" else ""
fake, dw = (Path(p).resolve() for p in sys.argv[1:3])
tmp = Path(tempfile.mkdtemp())
os.environ.update(BMM_SDR_DIR=str(fake), BMM_DIREWOLF=str(dw / f"direwolf{EXE}"), FAKE_SDR=str(tmp / "sdr.txt"))
sys.path.insert(0, str(HERE.parent.parent))
from bmmonitor import app, sdr  # noqa: E402
from bmmonitor.hfrx import Listener  # noqa: E402
from bmmonitor.sdr import stick_id  # noqa: E402


def signals():
    subprocess.run([sys.executable, str(HERE / "make_signals.py"), "adsb", str(tmp / "a.iq"), "3"], check=True)
    (tmp / "m.txt").write_bytes(b"OH2BEA-9>APDW18,WIDE1-1:!6010.00N/02456.00E>Testi\n")
    subprocess.run([str(dw / f"gen_packets{EXE}"), "-r", "48000", "-o", str(tmp / "t.wav"), str(tmp / "m.txt")], check=True, cwd=str(dw), stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, str(HERE / "make_signals.py"), "vdl2", str(tmp / "v.iq"), "125", "-75"], check=True)
    subprocess.run([sys.executable, str(HERE / "make_signals.py"), "vdl2more", str(tmp / "v2.iq")], check=True)
    with open(tmp / "v.iq", "ab") as f:
        f.write((tmp / "v2.iq").read_bytes())
    subprocess.run([sys.executable, str(HERE / "make_signals.py"), "acars", str(tmp / "c.iq"), "-162.5", "37.5"], check=True)          # 131,525 ja 131,725 MHz
    subprocess.run([sys.executable, str(HERE / "make_signals.py"), "ais", str(tmp / "s.iq"), "6"], check=True)
    (tmp / "k.txt").write_bytes(b"OH2BEA-7>APDW18,RS0ISS*:!6020.00N/02500.00E[Testi ISS:n kautta\n")
    subprocess.run([str(dw / f"gen_packets{EXE}"), "-r", "48000", "-o", str(tmp / "k.wav"), str(tmp / "k.txt")], check=True, cwd=str(dw), stdout=subprocess.DEVNULL)
    for k in ("ft8", "ft4"):
        subprocess.run([sys.executable, str(HERE / "make_signals.py"), k, str(tmp / f"{k}.raw")], check=True)
    for k in "tk":
        with wave.open(str(tmp / f"{k}.wav")) as w:
            (tmp / f"{k}.raw").write_bytes(w.readframes(w.getnframes()) + b"\0" * 96000)
    (tmp / "p.raw").write_bytes(b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * 1000 * i / 48000))) for i in range(48000)))          # puhetta esittävä ääni 145,500 MHz:llä


MON = None
SPY = "35AC63DC2D8C7A4F"
STICKS = ("stick Realtek|RTL2838UHIDIR|00000001\n", "stick Nooelec|NESDR|00000001\n")


def setup(sticks=STICKS, extra=""):
    (tmp / "sdr.txt").write_text("".join(sticks) + f"iq 1090000000 {tmp / 'a.iq'}\niq 136850000 {tmp / 'v.iq'}\niq 162000000 {tmp / 's.iq'}\niq 131687500 {tmp / 'c.iq'}\nfm 144800000 {tmp / 't.raw'}\nfm 145825000 {tmp / 'k.raw'}\nfm 145500000 {tmp / 'p.raw'}\nutc 1\nssb 14074000 {tmp / 'ft8.raw'}\nssb 14080000 {tmp / 'ft4.raw'}\nssb 134074000 {tmp / 'ft8.raw'}\n{extra}", "utf-8")


async def until(what, fn, secs=40):
    t0 = time.time()
    while time.time() - t0 < secs:
        if fn():
            print(f"ok  {what} ({time.time() - t0:.1f} s)", flush=True)
            return
        await asyncio.sleep(0.1)
    print(f"VIRHE: {what}", hub_state(), sep="\n", flush=True)
    for t in asyncio.all_tasks():
        t.cancel()
    os._exit(1)                                           # heti: jumissa oleva säie ei saa pitää testiä käynnissä


def hub_state() -> str:
    out = [json.dumps(MON.sdr.snapshot(), default=str)]
    for sid, j in MON.sdr.jobs.items():
        out += [f"--- {sid} {j['kind']} {j['dec'].returncode}", *j["stick"].lines]
    for rid, ln in MON.aprsrx.links.items():
        out += [f"--- {rid} {ln.status} {ln.dwp.state} {ln.dwp.proc and ln.dwp.proc.returncode}", *(ln.stick.lines if ln.stick else []), "Direwolf:", *ln.dwp.lines]
    return "\n".join(out)


async def fm_and_waterfall(hub, sid: str):
    hf, w = hub.hf, Listener(True, "W")
    hf.listeners.add(w)
    await hf.tune(144_800_000, "FM")
    rows, loud = [], []

    def got():
        while not w.q.empty():
            x = w.q.get_nowait()
            if isinstance(x, bytes) and x[:1] == b"W":
                rows.append(x)
            elif isinstance(x, bytes):
                loud.append(max(abs(v) for v in struct.unpack(f"<{len(x) // 2 - 1}h", x[2:])))
        return hf.open and rows and loud and loud[-1] > 3000
    await until("FM: signaali avaa kohinasalvan", got)
    pid = hub.jobs[sid]["stick"].proc.pid
    _, n, bin_hz, mid = struct.unpack("<cxHfd", rows[-1][:16])
    best = max(range(n), key=lambda i: rows[-1][16 + i])
    peak = mid + (best - n / 2) * bin_hz
    assert abs(peak - 144_800_000) < 6000, (peak, mid, bin_hz)
    await hf.tune(144_900_000)
    await until("tyhjä kanava: kohinasalpa kiinni", lambda: hf.open is False)
    loud.clear()
    await until("hiljaista", lambda: got() or len(loud) > 5 and not max(loud[-5:]))
    await hf.tune(144_800_000)
    await until("takaisin signaalille", got)
    assert hub.jobs[sid]["stick"].proc.pid == pid                    # tikku ei käynnistynyt uudelleen
    hf.listeners.discard(w)


async def whole_2m(mon, hub, rx, sid: str, snap):
    """Koko 2 m yhdellä tikulla: APRS, satelliitit ja kuunneltava kanava yhtä aikaa samasta näytekaistasta."""
    hf, s2 = hub.hf, sid + "s"
    mon.update_config({"sdr": {"sticks": [{"id": sid, "use": "off"}]}})
    await until("tikku vapaa", lambda: sid not in hub.jobs and not {sid, s2} & set(rx.links))
    mon.update_config({"sdr": {"sticks": [{"id": sid, "use": "v2", "v2": {"hz": 145_500_000, "m": "FM"}}]}})
    await until("koko 2 m: APRS ja satelliitti yhtä aikaa", lambda: all(k in rx.links and rx.links[k].status["count"] for k in (sid, s2)))
    assert rx.routes.band(sid) == "vhf" and rx.routes.band(s2) == "sat", snap(sid)
    w = Listener(True, "W")
    hf.listeners.add(w)
    hf.control()                                          # tekee sivulla /ws/hfrx: joku katsoo vesiputousta
    rows, loud = [], []

    def got():
        while not w.q.empty():
            x = w.q.get_nowait()
            if isinstance(x, bytes) and x[:1] == b"W":
                rows.append(x)
            elif isinstance(x, bytes):
                loud.append(max(abs(v) for v in struct.unpack(f"<{len(x) // 2 - 1}h", x[2:])))
        return hf.open and rows and loud and loud[-1] > 3000
    await until("koko 2 m: FM-ääni 145,500 MHz:ltä", got)
    _, n, bin_hz, mid = struct.unpack("<cxHfd", rows[-1][:16])
    assert mid - n / 2 * bin_hz < 144_000_000 and mid + n / 2 * bin_hz > 146_000_000, (mid, bin_hz)
    pid, c = hub.jobs[sid]["stick"].proc.pid, [rx.links[k].status["count"] for k in (sid, s2)]
    for hz in (145_990_000, 144_010_000):                 # alueen reunat: tikku ei käynnisty uudelleen, ja paketit tulevat koko ajan
        await hf.tune(hz)
        await until(f"tyhjä kanava {hz / 1e6:.3f}: kohinasalpa kiinni", lambda: hf.open is False)
    await until("paketit jatkuvat kuuntelun rinnalla", lambda: all(rx.links[k].status["count"] > x for k, x in zip((sid, s2), c)))
    assert hub.jobs[sid]["stick"].proc.pid == pid
    try:
        await hf.tune(433_500_000)
        raise AssertionError("taajuus kaistan ulkopuolelta")
    except ValueError as e:
        print(e)
    await until("kuorma", lambda: hf.load, 20)
    print("hfdec:", hf.load, snap(sid)["ch"])
    assert hf.load["lost"] < 1, hf.load
    hf.listeners.discard(w)
    return [hub.jobs[sid]["stick"].proc, hub.jobs[sid]["dec"], rx.links[sid].dwp.proc, rx.links[s2].dwp.proc]


async def main():
    signals()
    setup()
    logging.basicConfig(level=logging.INFO, format="%(relativeCreated)d %(name)s %(message)s", stream=sys.stdout)
    (tmp / "c.json").write_text(json.dumps({"onboarded": True, "services": {"location": {"lat": 60.2, "lon": 24.9}}}), "utf-8")
    global MON
    MON = mon = app.Monitor(tmp / "c.json")
    hub, rx = mon.sdr, mon.aprsrx
    tasks = [asyncio.create_task(x) for x in (hub.run(), rx.run(), mon.adsb.run())]
    await until("tikut löytyivät", lambda: len(hub.found) == 2)
    a, b = stick_id("Realtek", "RTL2838UHIDIR", "00000001"), stick_id("Nooelec", "NESDR", "00000001")
    row = {f["id"]: {k: f[k] for k in ("id", "vendor", "product", "serial", "n")} for f in hub.found}
    mon.update_config({"sdr": {"sticks": [{**row[a], "use": "aprs"}, {**row[b], "use": "adsb"}]}})
    snap = lambda sid: next(r for r in hub.snapshot()["sticks"] if r["id"] == sid)      # noqa: E731
    await until("APRS-paketti Direwolfilta", lambda: snap(a).get("count"))
    await until("lentokoneet kartalle", lambda: len(mon.adsb.planes) == 3)
    print(snap(a), snap(b), sep="\n")
    r = await hub.test(a)
    assert r["ok"] and r["tuner"], r
    print(r["report"])
    n = rx.links[a].status["count"] if a in rx.links else 0
    await until("APRS jatkuu testin jälkeen", lambda: a in rx.links and rx.links[a].status["count"] > n)
    old = [rx.links[a].stick, hub.jobs[b]["stick"]]
    procs = [rx.links[a].stick.proc, rx.links[a].dwp.proc, hub.jobs[b]["stick"].proc, hub.jobs[b]["dec"]]
    setup(sticks=())                                     # molemmat irti: simuloitu tikku huomaa sen vasta seuraavassa avauksessa
    for s in old:
        s.proc.kill()
    await until("irrotus huomattiin", lambda: snap(a)["st"] == "bad" and snap(b)["st"] == "bad", 60)
    print(snap(a)["error"], "/", snap(b)["error"])
    setup()
    await until("APRS palasi itsestään", lambda: snap(a)["st"] == "ok", 60)
    await until("lentokoneet palasivat itsestään", lambda: snap(b)["st"] == "ok", 60)
    procs += [rx.links[a].stick.proc, rx.links[a].dwp.proc, hub.jobs[b]["stick"].proc, hub.jobs[b]["dec"]]
    n = mon.acars.count
    mon.update_config({"sdr": {"sticks": [{"id": a, "use": "vdl2"}, {"id": b, "use": "adsb"}]}})
    await until("lentokoneen viesti dumpvdl2:lta", lambda: mon.acars.count > n)
    m = mon.acars.msgs[0]
    assert m["reg"] in ("OH-LWA", "SE-RKA") and m["kind"] == "VDL2" and m["freq"] in (136.975, 136.775), m
    print(m)
    await until("kahteen osaan jaettu pakattu viesti aukesi", lambda: any("TOO MUCH WASTE" in x["text"] and x.get("inner") == {"l": "H1", "s": "DF"} for x in mon.acars.msgs))
    await until("koneen paikka yhteydenavauksesta ja maa-asema", lambda: any(x["hex"] == "461E2A" and x.get("pt") and x["dst"] == "EGLL" for x in mon.acars.links.aircraft(mon.acars.names))
                and any(g.get("apt") == "EFHK" for g in mon.acars.links.ground()))
    assert {"LE", "GSIF"} <= {x["link"]["k"] for x in mon.acars.messages(False) if "link" in x}          # yhteysliikenne omina riveinään
    procs += [hub.jobs[x][k] if k == "dec" else hub.jobs[x][k].proc for x in (a, b) for k in ("stick", "dec")]
    classic = lambda: {x["reg"]: x["freq"] for x in mon.acars.msgs if x["kind"] == "ACARS"}      # noqa: E731
    mon.update_config({"sdr": {"sticks": [{"id": a, "use": "vdl2"}, {"id": b, "use": "acars"}]}})          # kaksi tikkua, molemmat lähetystavat yhtä aikaa
    await until("perinteinen ACARS acarsdecilta", lambda: classic() == {"OH-LVA": 131.525, "SE-RKB": 131.725})
    assert snap(b)["msgs"] >= 2 and [c[1] > 0 for c in snap(b)["achan"]] == [True, False, True, False, False] and hub.jobs[a]["kind"] == "vdl2", snap(b)
    print(snap(b)["achan"])
    procs += [hub.jobs[x][k] if k == "dec" else hub.jobs[x][k].proc for x in (a, b) for k in ("stick", "dec")]
    sdr.SLOT.update(adsb=8, vdl2=5, acars=5)
    mon.acars.seen.clear()
    mon.acars.msgs.clear()
    mon.update_config({"sdr": {"sticks": [{"id": a, "use": "msgs"}, {"id": b, "use": "off"}]}})
    await until("VDL2 ja ACARS samalla tikulla vuorotellen", lambda: {"VDL2", "ACARS"} <= {x["kind"] for x in mon.acars.msgs}, 60)
    procs += [hub.jobs[a]["stick"].proc, hub.jobs[a]["dec"]]
    mon.update_config({"sdr": {"sticks": [{"id": a, "use": "both"}, {"id": b, "use": "off"}]}})
    heard = lambda: sum(1 for p in mon.adsb.planes.values() if p.get("rf"))      # noqa: E731 – listalla voi olla hetken myös verkosta haettuja koneita
    await until("vuorottelu: lentokoneet", lambda: (hub.jobs.get(a) or {}).get("kind") == "adsb" and heard() == 3, 40)
    n = mon.acars.count
    mon.acars.seen.clear()
    await until("vuorottelu: viestit", lambda: (hub.jobs.get(a) or {}).get("kind") == "vdl2" and mon.acars.count > n, 60)
    assert heard() == 3                                   # koneet pysyvät kartalla viestien vuoron ajan
    await until("vuoro vaihtuu takaisin", lambda: (hub.jobs.get(a) or {}).get("kind") == "adsb", 30)
    procs += [hub.jobs[a]["stick"].proc, hub.jobs[a]["dec"]]
    hf = hub.hf
    mon.update_config({"sdr": {"sticks": [{"id": a, "use": "hf"}, {"id": b, "use": "off"}], "wsjtx": {"on": True, "port": 4599}}})
    me = Listener(True)
    hf.listeners.add(me)
    await until("FT8-viestit HF:ltä", lambda: {"OH2BEA", "SM0ABC", "DL1XYZ"} <= {d["call"] for d in hf.decodes}, 60)
    print(*hf.decodes, sep="\n")
    assert all(abs(d["dt"]) < 0.6 for d in hf.decodes), "kello"
    sound = 0
    while not me.q.empty():
        x = me.q.get_nowait()
        sound += len(x) if isinstance(x, bytes) else 0
    assert sound > 20000, sound
    procs += [hub.jobs[a]["stick"].proc, hub.jobs[a]["dec"]]
    r, w = await asyncio.open_connection("127.0.0.1", 4599)      # kuten WSJT-X: Hamlib NET rigctl
    w.write(b"f\nF 14080000.000000\nf\nT 1\n")
    assert [(await r.readline()).decode().strip() for _ in range(4)] == ["14074000", "RPRT 0", "14080000", "RPRT -11"]
    w.close()
    await hf.tune(m="FT4")
    await until("FT4-viestit toiselta taajuudelta", lambda: any(d["m"] == "FT4" and d["call"] == "OH2BEA" for d in hf.decodes), 60)
    procs += [hub.jobs[a]["stick"].proc, hub.jobs[a]["dec"]]
    # FM ja vesiputous: sama tikkuohjelma, kun taajuus vaihtuu kaistan sisällä
    await fm_and_waterfall(hub, a)
    procs += [hub.jobs[a]["stick"].proc, hub.jobs[a]["dec"]]
    procs += await whole_2m(mon, hub, rx, a, snap)
    hub.jobs[a]["stick"].proc.kill()                      # tikun ohjelma kaatuu: Direwolfit odottavat, ja paketit jatkuvat samoilla yhteyksillä
    kept, c = rx.links[a].dwp.proc, rx.links[a].status["count"]
    await until("koko 2 m: tikku palasi", lambda: rx.links[a].status["count"] > c, 60)
    assert rx.links[a].dwp.proc.returncode is None, (kept.pid, rx.links[a].dwp.proc.pid)
    procs += [hub.jobs[a]["stick"].proc, hub.jobs[a]["dec"], rx.links[a].dwp.proc, rx.links[a + "s"].dwp.proc]
    # Kaksi tikkua, joilla on sama nimi ja sarjanumero: asetukset seuraavat oikeaa tikkua, kun toinen irrotetaan ja lista vaihtaa järjestystä
    one, two = "stick Realtek|RTL2838UHIDIR|00000001|R828D|1-1.2@7\n", "stick Realtek|RTL2838UHIDIR|00000001|FC0013|1-3@8\n"
    mon.update_config({"sdr": {"sticks": [], "wsjtx": {"on": False}}})
    hub.tuners.clear()
    hub.ports.clear()
    setup(sticks=(one, two))
    await hub.scan()
    a, b = (stick_id("Realtek", "RTL2838UHIDIR", "00000001", n) for n in (0, 1))
    assert {f["id"]: f["port"] for f in hub.found} == {a: "1-1.2", b: "1-3"} and "R828D" in hub.tuners[a] and "FC0013" in hub.tuners[b], (hub.found, hub.tuners)
    dev = {f["id"]: {k: f[k] for k in ("id", "vendor", "product", "serial", "n")} for f in hub.found}
    mon.ais.rf_ships.clear()
    mon.update_config({"sdr": {"sticks": [{**dev[a], "use": "adsb"}, {**dev[b], "use": "ais"}]}})
    await until("samanlaiset tikut: lentokoneet ja laivat", lambda: snap(a)["st"] == snap(b)["st"] == "ok" and mon.ais.rf_ships)
    twins = [hub.jobs[a]["stick"].proc, hub.jobs[b]["stick"].proc]
    assert "FC0013" in hub.jobs[b]["stick"].tuner and "R828D" in hub.jobs[a]["stick"].tuner and "FC0013" in snap(b)["name"] and not snap(b)["alike"]
    procs += [*twins, hub.jobs[a]["dec"], hub.jobs[b]["dec"]]
    setup(sticks=(two,))                                  # ensimmäinen irti: toinen on nyt listan ainoa
    for x in twins:
        x.kill()
    await until("toinen tikku jatkaa omilla asetuksillaan", lambda: snap(a)["st"] == "bad" and not snap(a)["here"] and snap(b)["st"] == "ok" and hub.jobs[b]["stick"].proc not in twins, 60)
    assert "FC0013" in hub.jobs[b]["stick"].tuner and hub.jobs[b]["kind"] == "ais", snap(b)
    setup(sticks=(two, one.replace("@7", "@9")))          # takaisin, lista toisin päin
    await until("ensimmäinen palaa omilla asetuksillaan", lambda: snap(a)["st"] == "ok" and snap(b)["st"] == "ok", 60)
    assert "R828D" in hub.jobs[a]["stick"].tuner and hub.jobs[a]["kind"] == "adsb" and hub.jobs[b]["kind"] == "ais", (snap(a), snap(b))
    procs += [hub.jobs[x][k] if k == "dec" else hub.jobs[x][k].proc for x in (a, b) for k in ("stick", "dec")]
    mon.ais.rf_ships.clear()
    mon.update_config({"sdr": {"sticks": []}, "ais": {"enabled": False}})
    # Vanhempi tikku, jossa on viritin FC0013: samat ohjelmat, omat vahvistukset ja raja 1100 MHz:ssä
    old = ("stick Realtek|RTL2838UHIDIR|00000013|FC0013\n",)
    setup(sticks=old)
    mon.update_config({"sdr": {"sticks": [], "wsjtx": {"on": False}}})
    await hub.scan()
    o = stick_id("Realtek", "RTL2838UHIDIR", "00000013")
    r = await hub.test(o)
    assert r["ok"] and "FC0013" in r["tuner"], r
    dev = {k: hub.found[0][k] for k in ("id", "vendor", "product", "serial", "n")}
    hub.air.update(n=0, pos=0, total=None)
    mon.update_config({"sdr": {"sticks": [{**dev, "use": "adsb", "bias": True}]}})
    await until("FC0013: lentokoneet, syöttöjännite päällä", lambda: hub.air["pos"] == 3)
    assert "fake: bias 1" in hub.jobs[o]["stick"].lines, list(hub.jobs[o]["stick"].lines)
    assert "fake: gain 19.7" in hub.jobs[o]["stick"].lines and snap(o)["edge"] and snap(o)["gains"][0] == 19.7, snap(o)
    procs += [hub.jobs[o]["stick"].proc, hub.jobs[o]["dec"]]
    mon.update_config({"sdr": {"sticks": [{**dev, "use": "aprs", "gain": -9.9, "bias": False}]}})
    await until("FC0013: APRS-paketti", lambda: snap(o).get("count"))
    assert "fake: gain -9.9" in rx.links[o].stick.lines, list(rx.links[o].stick.lines)
    procs += [rx.links[o].stick.proc, rx.links[o].dwp.proc]
    # Laivat: molemmat AIS-kanavat, A- ja B-luokan sijainnit ja nimet. Verkkohaku ei ollut päällä, joten laivataso näyttää vain tikun laivat
    ships = lambda: {x["mmsi"]: x.get("name") for x in mon.ais.ship_list() if x.get("rf") and x.get("lat") and x.get("name")}      # noqa: E731
    mon.update_config({"sdr": {"sticks": [{"id": o, "use": "ais"}]}})
    assert mon.cfg["ais"]["enabled"] and mon.cfg["ais"]["source"] == "none", mon.cfg["ais"]
    await until("laivat AIS-catcherilta", lambda: len(ships()) == 3)
    print(ships(), snap(o)["msgs"], "viestiä")
    assert ships()[230123250] == "FINLANDIA TEST" and snap(o)["ships"] in (3, 4), mon.ais.ship_list()
    await until("laivojen tekstiviestit", lambda: len(mon.ais.rf_texts) == 3)
    print({x["name"] or x["mmsi"]: (x["text"], x["to_name"], x["n"]) for x in mon.ais.snapshot()["rf_texts"]}, mon.ais.rf["kinds"])
    assert {x["text"] for x in mon.ais.rf_texts} == {"GALE WARNING GULF OF FINLAND", "PASSING ON YOUR PORT SIDE", "HELLO FROM MERI"}
    await until("turvalaitteet, pelastushelikopteri ja sää", lambda: len(mon.ais.rf_atons) == 2 and 111230001 in mon.ais.rf_ships
                and {"met", "base", "slots"} <= {x["what"] for x in mon.ais.other_list()})
    print(mon.ais.aton_list(), mon.ais.other_list())
    assert [a["name"] for a in mon.ais.aton_list() if a["bad"]] == ["POIJU 12 TEST"] and mon.ais.snapshot()["rf"]["aton_bad"] == 1
    assert next(x for x in mon.ais.other_list() if x["what"] == "met")["data"]["temp"] == -3.5
    procs += [hub.jobs[o]["stick"].proc, hub.jobs[o]["dec"]]
    mon.ais.rf_ships.clear()
    # Airspy R2: samat käytöt, näytteet airspyrx-ohjelmalta
    setup(sticks=(f"airspy {SPY}\n",))
    mon.update_config({"sdr": {"sticks": [], "wsjtx": {"on": False}}})
    await hub.scan()
    c = stick_id(sdr.AIRSPY, sdr.AIRSPY_MODEL, SPY)
    assert [(f["id"], f["open"]) for f in hub.found] == [(c, True)], hub.found
    r = await hub.test(c)
    print(r["report"])
    assert r["ok"] and "R820T2" in r["tuner"], r
    sdr.SLOT.update(adsb=120, vdl2=60, acars=60)
    hub.air.update(n=0, pos=0, total=None)
    air = {k: hub.found[0][k] for k in ("id", "vendor", "product", "serial", "n")}
    keep = lambda: procs.extend([hub.jobs[c]["stick"].proc, hub.jobs[c]["dec"]])      # noqa: E731
    mon.update_config({"sdr": {"sticks": [{**air, "use": "adsb"}]}})
    await until("Airspy: lentokoneet", lambda: hub.air["pos"] == 3)
    keep()
    mon.acars.seen.clear()
    n = mon.acars.count
    mon.update_config({"sdr": {"sticks": [{"id": c, "use": "vdl2", "rate": "high"}]}})
    await until("Airspy: lentokoneen viesti suurimmalla nopeudella", lambda: mon.acars.count > n)
    keep()
    for rate in ("low", "high"):
        mon.acars.seen.clear()
        mon.acars.msgs.clear()
        mon.update_config({"sdr": {"sticks": [{"id": c, "use": "acars", "rate": rate}]}})
        await until(f"Airspy: perinteinen ACARS ({rate})", lambda: classic() == {"OH-LVA": 131.525, "SE-RKB": 131.725})
        keep()
    for rate in ("low", "high"):
        mon.ais.rf_ships.clear()
        mon.update_config({"sdr": {"sticks": [{"id": c, "use": "ais", "rate": rate}]}})
        await until(f"Airspy: laivat ({rate})", lambda: len(ships()) == 3)
        keep()
    mon.update_config({"sdr": {"sticks": [{"id": c, "use": "aprs", "rate": "low"}]}})
    await until("Airspy: APRS-paketti", lambda: snap(c).get("count"))
    procs += [rx.links[c].stick.proc, rx.links[c].dwp.proc]
    hf.decodes.clear()
    mon.update_config({"sdr": {"sticks": [{"id": c, "use": "hf", "hf": {"hz": 14074000, "m": "FT8"}}]}})
    await until("Airspy ja SpyVerter: FT8-viestit", lambda: {"OH2BEA", "SM0ABC", "DL1XYZ"} <= {d["call"] for d in hf.decodes}, 60)
    keep()
    await fm_and_waterfall(hub, c)
    keep()
    for rate in ("low", "high"):
        mon.update_config({"sdr": {"sticks": [{"id": c, "rate": rate}]}})
        print("Airspy,", rate)
        procs += await whole_2m(mon, hub, rx, c, snap)
    keep()
    setup(sticks=())
    procs[-2].kill()
    await until("Airspyn irrotus huomattiin", lambda: snap(c)["st"] == "bad", 60)
    print(snap(c)["error"])
    setup(sticks=(f"airspy {SPY}\n",))
    await until("Airspy palasi itsestään", lambda: snap(c)["st"] == "ok", 60)
    keep()
    mon.update_config({"sdr": {"sticks": []}})
    await until("kaikki ohjelmat sulkeutuivat", lambda: all(p.returncode is not None for p in procs), 20)
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    print("SDR-osa toimii")


asyncio.run(main())
