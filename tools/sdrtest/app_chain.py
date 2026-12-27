"""Ohjelman oma SDR-osa simuloiduilla tikuilla ja oikeilla purkuohjelmilla: tunnistus, APRS (Direwolf), lentokoneet (dump1090), testi,
irrotus, paluu ja lopetus. Ajetaan kaikilla alustoilla (.github/workflows/sdr.yml), koska prosessit ja putket toimivat eri tavoin.

python tools/sdrtest/app_chain.py <kansio: build_sdr.sh … fake> <Direwolf-kansio>
"""
import asyncio
import json
import os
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
from bmmonitor import app  # noqa: E402
from bmmonitor.sdr import stick_id  # noqa: E402


def signals():
    subprocess.run([sys.executable, str(HERE / "make_signals.py"), "adsb", str(tmp / "a.iq"), "3"], check=True)
    (tmp / "m.txt").write_bytes(b"OH2BEA-9>APDW18,WIDE1-1:!6010.00N/02456.00E>Testi\n")
    subprocess.run([str(dw / f"gen_packets{EXE}"), "-r", "48000", "-o", str(tmp / "t.wav"), str(tmp / "m.txt")], check=True, cwd=str(dw), stdout=subprocess.DEVNULL)
    with wave.open(str(tmp / "t.wav")) as w:
        (tmp / "t.raw").write_bytes(w.readframes(w.getnframes()) + b"\0" * 96000)


STICKS = ("stick Realtek|RTL2838UHIDIR|00000001\n", "stick Nooelec|NESDR|00000001\n")


def setup(sticks=STICKS, extra=""):
    (tmp / "sdr.txt").write_text("".join(sticks) + f"iq 1090000000 {tmp / 'a.iq'}\nfm 144800000 {tmp / 't.raw'}\n{extra}", "utf-8")


async def until(what, fn, secs=40):
    t0 = time.time()
    while time.time() - t0 < secs:
        if fn():
            print(f"ok  {what} ({time.time() - t0:.1f} s)", flush=True)
            return
        await asyncio.sleep(0.1)
    raise SystemExit(f"VIRHE: {what}")


async def main():
    signals()
    setup()
    (tmp / "c.json").write_text(json.dumps({"onboarded": True, "services": {"location": {"lat": 60.2, "lon": 24.9}}}), "utf-8")
    mon = app.Monitor(tmp / "c.json")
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
    old = [rx.links[a].stick, hub.adsb["stick"]]
    procs = [rx.links[a].stick.proc, rx.links[a].dwp.proc, hub.adsb["stick"].proc, hub.adsb["dump"]]
    setup(sticks=())                                     # molemmat irti: simuloitu tikku huomaa sen vasta seuraavassa avauksessa
    for s in old:
        s.proc.kill()
    await until("irrotus huomattiin", lambda: snap(a)["st"] == "bad" and snap(b)["st"] == "bad", 60)
    print(snap(a)["error"], "/", snap(b)["error"])
    setup()
    await until("APRS palasi itsestään", lambda: snap(a)["st"] == "ok", 60)
    await until("lentokoneet palasivat itsestään", lambda: snap(b)["st"] == "ok", 60)
    procs += [rx.links[a].stick.proc, rx.links[a].dwp.proc, hub.adsb["stick"].proc, hub.adsb["dump"]]
    mon.update_config({"sdr": {"sticks": []}})
    await until("kaikki ohjelmat sulkeutuivat", lambda: all(p.returncode is not None for p in procs), 20)
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    print("SDR-osa toimii")


asyncio.run(main())
