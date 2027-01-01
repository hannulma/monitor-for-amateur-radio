"""0.58.0b5: tikku kuulee myös HF-kuuntelun jälkeen, tikun testi huomaa mykän tikun, ja samanlaiset tikut pitävät omat asetuksensa."""
import asyncio
import os
import random
import re
import sys
import time
from pathlib import Path

import pytest

from bmmonitor import sdr
from test_054b1 import mon  # noqa: F401  (kiinnike)

ROOT = Path(__file__).resolve().parents[1]
posix = pytest.mark.skipif(sys.platform == "win32", reason="simuloitu ohjelma on Python-skripti")


def samples(i: float, q: float, n: int = 40_000) -> bytes:
    r = random.Random(1)
    return bytes(min(255, max(0, round(127.5 + r.gauss(0, s)))) for _ in range(n) for s in (i, q))


def test_levels_tell_a_dead_branch():
    good, half, none = (sdr.iq_levels(x) for x in (samples(12, 11), samples(12, 0), b"\x80" * 80_000))
    assert 11 < good[0] < 13 and 10 < good[1] < 12 and not sdr.dead(*good)
    assert half[1] == 0 and sdr.dead(*half) and none == (0, 0) and sdr.dead(*none)
    assert not sdr.dead(*sdr.iq_levels(samples(0.6, 0.6))) and not sdr.dead(0.3, 0.1)          # hiljainen mutta ehjä tikku: ei väärää hälytystä
    assert sdr.iq_levels(b"") == (0, 0)


@posix
@pytest.mark.parametrize("out,want", [("bytes(range(100, 150)) * 20000", True), ("bytes([90, 128, 160, 128]) * 200000", False), ("b'x' * 100", None)])
def test_stick_test_reads_samples(tmp_path, monkeypatch, out, want):
    exe = tmp_path / "rtl_sdr"
    exe.write_text(f"#!{sys.executable}\nimport sys\nopen({str(tmp_path / 'args')!r}, 'w').write(' '.join(sys.argv[1:]))\ntry:\n    sys.stdout.buffer.write({out}); sys.stdout.buffer.flush()\nexcept BrokenPipeError:\n    pass\n")
    exe.chmod(0o755)
    monkeypatch.setattr(sdr, "find_tool", lambda n: str(exe) if n == "rtl_sdr" else "")
    lv = sdr.run_levels(1)
    assert (lv is None) if want is None else (sdr.dead(*lv) is not want)
    assert (tmp_path / "args").read_text().startswith("-d 1 -f 162000000 ") and (tmp_path / "args").read_text().endswith(" -")
    monkeypatch.setattr(sdr, "find_tool", lambda n: "")
    assert sdr.run_levels(0) is None


def test_driver_turns_both_inputs_on():
    """Suora näytteenotto sammuttaa toisen AD-muuntimen, eikä librtlsdr 2.0.3 kytke sitä takaisin kuin R820T:llä ja R828D:llä."""
    patch, build = ((ROOT / "tools" / f).read_text("utf-8") for f in ("rtl_sdr.patch", "build_sdr.sh"))
    lib = patch[patch.index("--- librtlsdr.c"):]
    added = [x for x in lib.splitlines() if x.startswith("+") and "0, 0x08, 0xcd, 1" in x]
    assert len(added) == 2 and "case RTLSDR_TUNER_UNKNOWN" not in lib and "default:" in lib and "if (dev->direct_sampling)" in lib
    assert "sdrtest/regs.c" in build and "librtlsdr.c: muutos puuttuu" in build and "both ADC inputs on after direct sampling, USB port in the device list" in build
    regs = (ROOT / "tools" / "sdrtest" / "regs.c").read_text("utf-8")
    assert all(f'"{t}"' in regs for t in ("E4000", "FC0012", "FC0013", "FC2580", "R820T", "R828D"))


def test_report_and_translations():
    src = (ROOT / "bmmonitor" / "sdr.py").read_text("utf-8")
    assert 'f"samples at {AIS_HZ // 1_000_000} MHz: I ' in src
    fi, en = "Tikku lähettää näytteitä, mutta ei kuule mitään. Irrota tikku ja kytke se takaisin.", "The dongle sends samples but hears nothing. Unplug the dongle and plug it back in."
    assert f'"{fi}": "{en}"' in (ROOT / "bmmonitor" / "i18n.py").read_text("utf-8")
    for lang in ("de", "es", "fr", "it", "sv", "nb", "da", "is"):
        assert re.search(re.escape(f'"{en}": "') + r"[^\"]{40,}", (ROOT / "bmmonitor" / f"i18n_{lang}.py").read_text("utf-8")), lang


# ---------------------------------------------------------------- samanlaiset tikut
R, F = "Rafael Micro R828D", "Fitipower FC0013"
TWO = "Found 2 device(s):\n  0:  Realtek, RTL2838UHIDIR, SN: 00000001\n      USB port {}\n  1:  Realtek, RTL2838UHIDIR, SN: 00000001\n      USB port {}\n"
ONE = "Found 1 device(s):\n  0:  Realtek, RTL2838UHIDIR, SN: 00000001\n      USB port {}\n"
A, B = (sdr.stick_id("Realtek", "RTL2838UHIDIR", "00000001", n) for n in (0, 1))


def rows(*x):
    return [{"port": p, "tuner": t} for p, t in x]


@pytest.mark.parametrize("now,known,taken,want", [
    ([("1", R), ("2", F)], {}, (), [0, 1]),                                                        # ensimmäinen kerta: listan järjestys
    ([("2", F), ("1", R)], {0: ("1", R), 1: ("2", F)}, (), [1, 0]),                                # lista toisin päin
    ([("2", F)], {0: ("1", R), 1: ("2", F)}, (), [1]),                                             # ensimmäinen ei ole kiinni
    ([("1", F)], {0: ("1", R), 1: ("2", F)}, (), [1]),                                             # ja toinen on siirretty sen porttiin
    ([("1", F), ("2", R)], {0: ("1", R), 1: ("2", F)}, (), [1, 0]),                                # portit ristiin
    ([("2", R), ("1", R)], {0: ("1", R), 1: ("2", R)}, (), [1, 0]),                                # sama viritin: portti ratkaisee
    ([("3", R)], {0: ("1", F), 1: ("2", R)}, (), [1]),                                             # uusi portti: viritin ratkaisee
    ([("3", "E4000")], {0: ("1", R), 1: ("2", F)}, (), [2]),                                       # kolmas, ennen näkemätön tikku ei saa kenenkään asetuksia
    ([("2", "")], {0: ("1", R), 1: ("2", F)}, (), [1]),                                            # viritintä ei saatu luettua: portti
    ([("1", R), ("2", F)], {0: (None, None), 1: (None, F)}, (), [0, 1]),                           # päivitys vanhasta versiosta: portteja ei tunneta
    ([("5", F)], {0: ("1", R)}, (0,), [1]),                                                        # toinen on jo käytössä
    ([(str(i), R) for i in range(8)], {}, (), list(range(8))),
])
def test_tell_apart(now, known, taken, want):
    assert sdr.tell_apart(rows(*now), {n: {"port": p, "tuner": t} for n, (p, t) in known.items()}, set(taken)) == want


def test_port_in_the_list():
    a, b = sdr.parse_list(TWO.format("1-1.2@7", "2-4@11"))
    assert (a["port"], a["addr"], b["port"], b["addr"], b["n"]) == ("1-1.2", "7", "2-4", "11", 1)
    assert "port" not in sdr.parse_list("  0:  Realtek, RTL2838UHIDIR, SN: 00000001\n")[0]


@pytest.fixture
def hub(mon, monkeypatch):
    """Simuloidut tikut: usb = {portti@osoite: viritin} listan järjestyksessä."""
    h = mon.sdr
    h.usb, h.probed = {}, []

    def listing():
        text = (ONE if len(h.usb) == 1 else TWO).format(*h.usb) if h.usb else "No supported devices found.\n"
        return sdr.parse_list(text), text

    def tuner(index):
        h.probed.append(list(h.usb)[index])
        return h.usb[h.probed[-1]]
    monkeypatch.setattr(sdr, "run_list", listing)
    monkeypatch.setattr(sdr, "run_tuner", tuner)
    return h


def ids(h):
    return {f"{f['port']}@{f['addr']}": f["id"] for f in asyncio.run(h.scan())}


def test_settings_stay_with_the_right_stick(hub):
    hub.usb = {"1-1@5": R, "1-2@6": F}
    assert ids(hub) == {"1-1@5": A, "1-2@6": B} and hub.probed == ["1-1@5", "1-2@6"]
    ids(hub)
    assert len(hub.probed) == 2                                                                    # kiinni olevaa tikkua ei avata uudelleen
    hub.usb = {"1-2@6": F}
    assert ids(hub) == {"1-2@6": B} and len(hub.probed) == 2
    hub.usb = {"1-2@6": F, "1-1@9": R}                                                             # takaisin, lista toisin päin
    assert ids(hub) == {"1-2@6": B, "1-1@9": A} and hub.probed[2:] == ["1-1@9"]
    names = {r["id"]: (r["name"], r["port"], r["alike"]) for r in hub.snapshot()["sticks"]}
    assert names == {A: ("Realtek RTL2838UHIDIR (R828D)", "1-1", False), B: ("Realtek RTL2838UHIDIR (FC0013)", "1-2", False)}
    again = sdr.SdrHub(hub.mon, hub.workdir)                                                       # ohjelma käynnistyy uudelleen, vain toinen on kiinni ja uudessa portissa
    assert again.ports == {A: "1-1", B: "1-2"} and again.tuners == {A: R, B: F}
    again.usb, again.probed = hub.usb, hub.probed
    hub.usb.clear()
    hub.usb["1-4@3"] = F
    assert ids(again) == {"1-4@3": B} and again.ports[B] == "1-4"


def test_one_stick_is_not_opened_for_nothing(hub):
    hub.usb = {"1-1@5": R}
    assert ids(hub) == {"1-1@5": A} and hub.probed == []
    hub.know(A, R)
    hub.usb = {"1-1@6": R}
    assert ids(hub) == {"1-1@6": A} and hub.probed == []
    hub.usb = {"1-3@7": F}                                                                         # eri tikku eri portissa: ei peri asetuksia
    assert ids(hub) == {"1-3@7": B} and hub.probed == ["1-3@7"]
    assert "port" not in hub.snapshot()["sticks"][0]


def test_unreadable_tuner_is_tried_again(hub):
    hub.usb = {"1-1@5": "", "1-2@6": F}
    assert ids(hub) == {"1-1@5": A, "1-2@6": B}
    hub.usb["1-1@5"] = R
    assert ids(hub) == {"1-1@5": A, "1-2@6": B} and hub.probed == ["1-1@5", "1-2@6", "1-1@5"] and hub.tuners == {A: R, B: F}


def test_opened_stick_is_not_probed(hub, monkeypatch):
    """Viritintä ei saatu luettua, mutta tikku käynnistyi: sitä ei yritetä avata uudelleen kesken kuuntelun."""
    hub.usb = {"1-1@5": "", "1-2@6": F}

    class Proc:
        def __init__(self, name):
            pass

        async def start(self, tool, args, w):
            self.on_tuner(R)
    monkeypatch.setattr(sdr, "StickProc", Proc)

    async def go():
        _, r = await hub.open({"id": A, "use": "ais", "gain": None, "vendor": "Realtek"}, "ais")
        os.close(r)
    asyncio.run(go())
    n = len(hub.probed)
    assert hub.tuners == {A: R, B: F} and ids(hub) == {"1-1@5": A, "1-2@6": B} and len(hub.probed) == n


def test_stick_in_use_is_found_by_port(hub, monkeypatch):
    """Windowsissa käytössä olevaa tikkua ei voi avata, joten sen nimi on listassa tyhjä."""
    hub.usb = {"1-1@5": R, "1-2@6": F}
    ids(hub)
    monkeypatch.setattr(hub, "running_ids", lambda: {B})
    monkeypatch.setattr(sdr, "run_list", lambda: (sdr.parse_list("  0:  , , SN: \n      USB port 1-2@6\n  1:  Realtek, RTL2838UHIDIR, SN: 00000001\n      USB port 1-1@5\n"), ""))
    assert ids(hub) == {"1-2@6": B, "1-1@5": A} and len(hub.probed) == 2 and all(f["open"] for f in hub.found)


@posix
@pytest.mark.parametrize("name,ends", [(F, True), ("Elonics E4000", False)])
def test_tuner_is_read_and_stick_released(tmp_path, monkeypatch, name, ends):
    exe = tmp_path / "rtl_test"
    exe.write_text(f"#!{sys.executable}\nimport sys, time\nsys.stderr.write('Found 1 device(s):\\nFound {name} tuner\\nSupported gain values (23)\\n'); sys.stderr.flush()\nassert sys.argv[1:] == ['-d', '1', '-t']\n" + ("" if ends else "time.sleep(60)\n"))
    exe.chmod(0o755)
    monkeypatch.setattr(sdr, "find_tool", lambda n: str(exe))
    t = time.time()
    assert sdr.run_tuner(1) == name and time.time() - t < 4
